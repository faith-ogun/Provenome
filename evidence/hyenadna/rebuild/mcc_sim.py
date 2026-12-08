"""How far a batch-averaged MCC (the repo's way) sits from the whole-set MCC.
Simulated classifier, balanced binary labels, 80% or 90% accuracy, batch 128."""
import numpy as np
from sklearn.metrics import matthews_corrcoef as mcc
rng = np.random.default_rng(0)
def batch_mean(y, p, bs):
    vals, w = [], []
    for i in range(0, len(y), bs):
        vals.append(mcc(y[i:i+bs], p[i:i+bs])); w.append(len(y[i:i+bs]))
    return np.average(vals, weights=w)
for acc in (0.8, 0.9):
    y = np.repeat([0, 1], 5000)                      # grouped by class, like a file read class by class
    p = np.where(rng.random(len(y)) < acc, y, 1 - y)
    whole = mcc(y, p)
    grouped = batch_mean(y, p, 128)
    shuf = []
    for s in range(20):
        idx = np.random.default_rng(s).permutation(len(y)); shuf.append(batch_mean(y[idx], p[idx], 128))
    print(f"acc {acc}: whole-set MCC {whole:.3f} | batch mean, grouped {grouped:.3f} | batch mean, shuffled {np.mean(shuf):.3f} (range {min(shuf):.3f} to {max(shuf):.3f} over 20 shuffles)")
