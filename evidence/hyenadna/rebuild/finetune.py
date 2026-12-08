"""Rebuild one HyenaDNA GenomicBenchmarks number on a laptop.

Fine-tunes the public LongSafari/hyenadna-tiny-1k-seqlen checkpoint on one
GenomicBenchmarks dataset, following the defaults in the HyenaDNA repository's
configs/experiment/hg38/genomic_benchmark.yaml (no per-dataset hyperparameters
were ever published: issue #37).

Writes one JSON line per epoch, with test accuracy over the whole test set, so
both the final-epoch number and the best-epoch number (what the repository's
checkpoint callback would keep, since its "val" split is the test split) can
be reported.

This is the script the runs in runs/ came from (24 November 2026). Only one line
changed for publication: the repository clone now sits beside this file
(fetch.py puts it there), where it used to sit in a private working folder.
"""

import argparse
import json
import math
import random
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F

HERE = Path(__file__).resolve().parent
CLONE = HERE / "hyena-dna"
sys.path.insert(0, str(CLONE))  # import the repository's own model code
from standalone_hyenadna import HyenaDNAModel  # noqa: E402

# The repository's CharacterTokenizer: special tokens 0..6, then the characters.
VOCAB = {"[CLS]": 0, "[SEP]": 1, "[BOS]": 2, "[MASK]": 3, "[PAD]": 4, "[RESERVED]": 5, "[UNK]": 6,
         "A": 7, "C": 8, "G": 9, "T": 10, "N": 11}
PAD, UNK = VOCAB["[PAD]"], VOCAB["[UNK]"]

# train_len values from configs/dataset/genomic_benchmark.yaml (these are the
# total sequence counts, not the train split; the scheduler uses them as given).
CONFIG_TRAIN_LEN = {"demo_coding_vs_intergenomic_seqs": 100_000, "human_enhancers_cohn": 27791}


def encode(seqs, max_length):
    """Left-pad, truncate on the right, map characters like the repo tokenizer."""
    lut = np.full(256, UNK, dtype=np.int64)
    for ch, i in VOCAB.items():
        if len(ch) == 1:
            lut[ord(ch)] = i
    out = np.full((len(seqs), max_length), PAD, dtype=np.int64)
    for r, s in enumerate(seqs):
        ids = lut[np.frombuffer(s[:max_length].encode("ascii"), dtype=np.uint8)]
        out[r, max_length - len(ids):] = ids
    return torch.from_numpy(out)


def set_seed(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def build_model(n_classes, device):
    cfg = json.load(open(HERE / "ckpt" / "config.json"))
    model = HyenaDNAModel(**cfg, use_head=True, n_classes=n_classes)
    ck = torch.load(HERE / "ckpt" / "weights.ckpt", map_location="cpu", weights_only=False)
    pre = ck["state_dict"]
    sd = model.state_dict()
    n = 0
    for k in sd:
        if "backbone" in k:
            sd[k] = pre["model." + k]  # same surgery as huggingface.py load_weights
            n += 1
    model.load_state_dict(sd)
    return model.to(device), n


def make_optimizer(model, lr, wd):
    """Mirror train.py configure_optimizers: params with an _optim dict (the
    Hyena filter params) get their own group; everything else uses lr, wd."""
    params = list(model.parameters())
    normal = [p for p in params if not hasattr(p, "_optim")]
    opt = torch.optim.AdamW(normal, lr=lr, weight_decay=wd, betas=(0.9, 0.999))
    hps = [dict(s) for s in sorted(dict.fromkeys(frozenset(p._optim.items()) for p in params if hasattr(p, "_optim")))]
    for hp in hps:
        group = [p for p in params if getattr(p, "_optim", None) == hp]
        opt.add_param_group({"params": group, "lr": lr, "weight_decay": wd, "betas": (0.9, 0.999), **hp})
    for g in opt.param_groups:
        g["base_lr"] = g["lr"]
    return opt, hps


def timm_cosine(step, t_initial, warmup_t, base_lr, warmup_lr_init=1e-6, lr_min_frac=0.1):
    """timm CosineLRScheduler, t_in_epochs=False, warmup_prefix=False, one cycle."""
    lr_min = lr_min_frac * base_lr
    if step < warmup_t:
        return warmup_lr_init + step * (base_lr - warmup_lr_init) / warmup_t
    if step >= t_initial:
        return lr_min
    return lr_min + 0.5 * (base_lr - lr_min) * (1 + math.cos(math.pi * step / t_initial))


@torch.no_grad()
def evaluate(model, x, y, device, bs=512):
    model.eval()
    correct, loss_sum = 0, 0.0
    for i in range(0, len(y), bs):
        xb, yb = x[i:i + bs].to(device), y[i:i + bs].to(device)
        logits = model(xb)
        loss_sum += F.cross_entropy(logits, yb, reduction="sum").item()
        correct += (logits.argmax(-1) == yb).sum().item()
    model.train()
    return correct / len(y), loss_sum / len(y)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="demo_coding_vs_intergenomic_seqs")
    ap.add_argument("--epochs", type=int, default=100)
    ap.add_argument("--seed", type=int, default=2222)
    ap.add_argument("--max-length", type=int, default=256)
    ap.add_argument("--batch-size", type=int, default=128)
    ap.add_argument("--lr", type=float, default=6e-4)
    ap.add_argument("--wd", type=float, default=0.1)
    ap.add_argument("--clip", type=float, default=1.0)
    ap.add_argument("--device", default="mps" if torch.backends.mps.is_available() else "cpu")
    ap.add_argument("--max-steps", type=int, default=0, help="stop early (timing test only)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    set_seed(a.seed)
    dev = torch.device(a.device)
    tr = pd.read_parquet(HERE / "data" / a.dataset / "train.parquet")
    te = pd.read_parquet(HERE / "data" / a.dataset / "test.parquet")
    xtr, ytr = encode(tr.seq.tolist(), a.max_length), torch.tensor(tr.label.values)
    xte, yte = encode(te.seq.tolist(), a.max_length), torch.tensor(te.label.values)
    n_classes = int(max(ytr.max(), yte.max())) + 1

    model, n_loaded = build_model(n_classes, dev)
    opt, hps = make_optimizer(model, a.lr, a.wd)
    steps_per_epoch = math.ceil(len(ytr) / a.batch_size)
    train_len = CONFIG_TRAIN_LEN.get(a.dataset, len(ytr))
    t_initial = math.ceil(train_len / a.batch_size) * a.epochs
    warmup_t = t_initial * 0.01

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = dict(vars(a), n_train=len(ytr), n_test=len(yte), n_classes=n_classes,
                n_backbone_tensors_loaded=n_loaded,
                n_params=sum(p.numel() for p in model.parameters()),
                special_hp_groups=hps, steps_per_epoch=steps_per_epoch,
                scheduler=dict(t_initial=t_initial, warmup_t=warmup_t, config_train_len=train_len),
                torch=torch.__version__, started=time.strftime("%Y-%m-%d %H:%M:%S"))
    acc0, _ = evaluate(model, xte, yte, dev)
    meta["test_acc_before_finetune"] = acc0
    with open(out, "w") as f:
        f.write(json.dumps({"meta": meta}) + "\n")
    print(json.dumps(meta), flush=True)

    step, t0 = 0, time.time()
    g = torch.Generator().manual_seed(a.seed)
    for epoch in range(a.epochs):
        perm = torch.randperm(len(ytr), generator=g)
        run_loss, n_seen = 0.0, 0
        for i in range(0, len(ytr), a.batch_size):
            idx = perm[i:i + a.batch_size]
            xb, yb = xtr[idx].to(dev), ytr[idx].to(dev)
            for grp in opt.param_groups:
                grp["lr"] = timm_cosine(step, t_initial, warmup_t, grp["base_lr"])
            loss = F.cross_entropy(model(xb), yb)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), a.clip)
            opt.step()
            run_loss += loss.item() * len(yb)
            n_seen += len(yb)
            step += 1
            if a.max_steps and step >= a.max_steps:
                if dev.type == "mps":
                    torch.mps.synchronize()
                print(json.dumps({"timing_steps": step, "seconds": round(time.time() - t0, 2)}), flush=True)
                return
        acc, tl = evaluate(model, xte, yte, dev)
        rec = {"epoch": epoch + 1, "step": step, "train_loss": run_loss / n_seen, "test_loss": tl,
               "test_acc": acc, "lr": opt.param_groups[0]["lr"], "elapsed_s": round(time.time() - t0, 1)}
        with open(out, "a") as f:
            f.write(json.dumps(rec) + "\n")
        print(json.dumps(rec), flush=True)


if __name__ == "__main__":
    main()
