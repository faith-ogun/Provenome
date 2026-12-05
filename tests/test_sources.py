"""The source readers follow redirects: a GitHub repository that was renamed or moved, or a Hugging Face model that was,
answers 301, and without following it the paper's issues or checkpoints come back empty (DNABERT-2's repository did,
5 Dec 2026). No network: httpx.get is replaced."""

from __future__ import annotations

from provenome.sources import github, huggingface


class Reply:
    status_code = 200

    def raise_for_status(self):
        pass

    def json(self):
        return {"ok": True}


def test_github_and_hugging_face_follow_redirects(monkeypatch, tmp_path):
    seen = []

    def fake_get(url, **kw):
        seen.append(kw.get("follow_redirects"))
        return Reply()

    monkeypatch.setattr(github.httpx, "get", fake_get)
    monkeypatch.setattr(huggingface.httpx, "get", fake_get)
    assert github._api("/repos/someone/moved", tmp_path) == {"ok": True}
    assert huggingface._get("/api/models/someone/moved", tmp_path) == {"ok": True}
    assert seen == [True, True]
