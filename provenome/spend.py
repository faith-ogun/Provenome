"""What the model costs, measured, and a cap that stops a run before it costs more.

Two meters, both in euros:
- Meter counts every model call this process makes, from each response's own usage (input, cached input, output and
  thinking tokens), prices it, and stops further calls once a cap set before the run is reached (OverBudget). An
  answer that uses tools makes several calls, each sending the conversation again; every one is counted.
- google_meter() reads Google's own meter for the project (Cloud Monitoring's Vertex AI token counts). It sees every
  call from every machine, including the hosted copy and anything this process did not make. Its euro figure prices
  all input at the full rate (the metric does not split out cached input), so it is an upper bound.

Prices: Google's Cloud Billing Catalog in euros, read 2 Dec 2026. Check them with `python -m provenome.spend prices`.
Today's and this month's use: `python -m provenome.spend`.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

# Euros per token, from the Cloud Billing Catalog (service Vertex AI, C7E2-9256-1C43), read 2 Dec 2026: "Gemini 4 Neon
# Global Text Input - Online Predictions", "... Text Input Caching Online" and "... Text Output - Online Predictions".
PRICES = {
    "gemini-4-neon": {"input": 2.731e-6, "cached": 0.136e-6, "output": 13.658e-6},
    "gemini-4-hydrogen": {"input": 1.365e-6, "cached": 0.068e-6, "output": 6.829e-6},
}
CATALOG_SKUS = {m: {"input": f"gemini 4 {n} global text input - online predictions",
                    "cached": f"gemini 4 {n} global text input caching online",
                    "output": f"gemini 4 {n} global text output - online predictions"}
                for m, n in (("gemini-4-neon", "neon"), ("gemini-4-hydrogen", "hydrogen"))}
ANSWER_CAP_EUR = float(os.environ.get("PROVENOME_MAX_EUR_PER_ANSWER", "0.5"))


class OverBudget(RuntimeError):
    """A run reached the cost cap it was started with; no further model calls are made."""


class Meter:
    """Counts model calls and what they cost. Thread-safe; shared by every worker of one run."""

    def __init__(self, cap: float | None = None, label: str = "this run"):
        self.cap, self.label = cap, label
        self.lock = threading.Lock()
        self.calls = self.input = self.cached = self.output = self.unpriced = 0
        self.eur = 0.0

    def add(self, model: str, input: int, cached: int = 0, output: int = 0) -> float:
        """Record one model call; returns its cost in euros (0 when the model has no known price)."""
        p = PRICES.get(model)
        cost = ((input - cached) * p["input"] + cached * p["cached"] + output * p["output"]) if p else 0.0
        with self.lock:
            self.calls += 1
            self.input += input
            self.cached += cached
            self.output += output
            self.eur += cost
            self.unpriced += p is None
        return cost

    @property
    def over(self) -> bool:
        return self.cap is not None and self.eur >= self.cap

    def check(self) -> None:
        """Raise OverBudget before a call that would go past the cap."""
        if self.over:
            raise OverBudget(f"{self.label} reached its cap: EUR {self.eur:.2f} of EUR {self.cap:.2f} spent "
                             f"over {self.calls} model calls")

    def summary(self) -> dict:
        return {"calls": self.calls, "input": self.input, "cached": self.cached, "output": self.output,
                "eur": round(self.eur, 4), "cap_eur": self.cap, "unpriced_calls": self.unpriced}


def count_gemini(meter_list: list[Meter | None], model: str, response) -> None:
    """Add one Gemini response's usage to each meter: prompt and tool-use prompt tokens are input (cached ones at the
    cached rate), response and thinking tokens are output."""
    u = getattr(response, "usage_metadata", None)
    if u is None:
        return
    g = lambda k: getattr(u, k, None) or 0
    inp = g("prompt_token_count") + g("tool_use_prompt_token_count")
    out = (g("response_token_count") or g("candidates_token_count")) + g("thoughts_token_count")
    for m in meter_list:
        if m is not None:
            m.add(model, inp, g("cached_content_token_count"), out)


# ------------------------------------------------------------------ Google's own meter

def _session(project: str | None = None):
    """Google's APIs with the machine's own sign-in, billed for quota to `project` (a local sign-in otherwise uses
    whichever project gcloud's application-default login names)."""
    import google.auth
    from google.auth.transport.requests import AuthorizedSession
    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    if project and hasattr(creds, "with_quota_project"):
        creds = creds.with_quota_project(project)
    return AuthorizedSession(creds)


def google_meter(project: str, start: datetime, end: datetime | None = None) -> dict:
    """Vertex AI tokens per model between two times, from Cloud Monitoring, with an upper-bound cost in euros.

    Hourly buckets on the hour, keeping only those that end after `start`: one bucket the length of the window also
    picked up use from before it (seen 2 Dec 2026)."""
    end = end or datetime.now(timezone.utc)
    end = end.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)  # the hour now under way, whole
    params = {"filter": 'metric.type="aiplatform.googleapis.com/publisher/online_serving/token_count"',
              "interval.startTime": start.strftime("%Y-%m-%dT%H:%M:%SZ"), "interval.endTime": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
              "aggregation.alignmentPeriod": "3600s", "aggregation.perSeriesAligner": "ALIGN_SUM",
              "aggregation.crossSeriesReducer": "REDUCE_SUM",
              "aggregation.groupByFields": ["metric.label.type", "resource.label.model_user_id"]}
    r = _session(project).get(f"https://monitoring.googleapis.com/v3/projects/{project}/timeSeries", params=params, timeout=20)
    r.raise_for_status()
    after = lambda p: datetime.fromisoformat(p["interval"]["endTime"].replace("Z", "+00:00")) > start
    models: dict[str, dict] = {}
    for s in r.json().get("timeSeries", []):
        m = models.setdefault(s["resource"]["labels"].get("model_user_id", "?"), {"input": 0, "output": 0})
        kind = s["metric"]["labels"].get("type")
        m[kind] = m.get(kind, 0) + sum(int(float(p["value"].get("int64Value", p["value"].get("doubleValue", 0))))
                                       for p in s["points"] if after(p))
    eur, unpriced = 0.0, []
    for name, m in models.items():
        p = PRICES.get(name)
        if p:
            m["eur_upper"] = round(m["input"] * p["input"] + m["output"] * p["output"], 2)
            eur += m["eur_upper"]
        else:
            unpriced.append(name)
    return {"project": project, "from": params["interval.startTime"], "to": params["interval.endTime"],
            "models": models, "eur_upper": round(eur, 2), "unpriced": unpriced}


def month_start(now: datetime | None = None) -> datetime:
    """Google bills by calendar month in Pacific time."""
    from zoneinfo import ZoneInfo
    la = (now or datetime.now(timezone.utc)).astimezone(ZoneInfo("America/Los_Angeles"))
    return la.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def day_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


_today = {"at": 0.0, "eur": None}


def today_eur(project: str, max_age: float = 60) -> float:
    """Google's meter for today (UTC), cached for a minute. Raises if the meter cannot be read."""
    if _today["eur"] is None or time.time() - _today["at"] > max_age:
        _today.update(eur=google_meter(project, day_start())["eur_upper"], at=time.time())
    return _today["eur"]


# ------------------------------------------------------------------ prices

def catalog_prices() -> dict:
    """The current euro prices for the models in CATALOG_SKUS, from the Cloud Billing Catalog API."""
    s = _session(os.environ.get("PROVENOME_GCP_PROJECT") or None)
    out: dict[str, dict] = {}
    token = None
    while True:
        params = {"currencyCode": "EUR", "pageSize": 5000, **({"pageToken": token} if token else {})}
        r = s.get("https://cloudbilling.googleapis.com/v1/services/C7E2-9256-1C43/skus", params=params, timeout=60)
        r.raise_for_status()
        d = r.json()
        for k in d.get("skus", []):
            desc = k["description"].lower()
            for model, kinds in CATALOG_SKUS.items():
                for kind, wanted in kinds.items():
                    if desc == wanted:
                        rate = k["pricingInfo"][0]["pricingExpression"]["tieredRates"][0]["unitPrice"]
                        out.setdefault(model, {})[kind] = int(rate.get("units", 0)) + rate.get("nanos", 0) / 1e9
        token = d.get("nextPageToken")
        if not token:
            return out


def main(argv: list[str] | None = None) -> int:
    from .ask import load_env
    load_env()
    argv = sys.argv[1:] if argv is None else argv
    project = os.environ.get("PROVENOME_GCP_PROJECT")
    if not project:
        print("Set PROVENOME_GCP_PROJECT (in .env) first.")
        return 1
    if argv[:1] == ["prices"]:
        now = catalog_prices()
        for model, kinds in now.items():
            for kind, eur in kinds.items():
                was = PRICES.get(model, {}).get(kind)
                flag = "" if was is not None and abs(was - eur) < 1e-12 else f"  (PRICES says {was}: update spend.py)"
                print(f"{model} {kind}: EUR {eur * 1e6:.3f} per million tokens{flag}")
        return 0
    for label, start in (("Today (UTC)", day_start()), ("This month (Pacific time, as Google bills)", month_start())):
        g = google_meter(project, start)
        print(f"{label}: up to EUR {g['eur_upper']:.2f} on Google's meter")
        for name, m in sorted(g["models"].items()):
            print(f"  {name}: {m['input']:,} input and {m['output']:,} output tokens" +
                  (f", up to EUR {m['eur_upper']:.2f}" if "eur_upper" in m else ", no price known"))
    print("Upper bound: input priced at the full rate; Google charges repeated (cached) input less.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
