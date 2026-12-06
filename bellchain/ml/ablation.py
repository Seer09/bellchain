"""Does the neighbour half of the architecture earn its keep on hard rows?"""
import json, sys
from pathlib import Path
import numpy as np, torch
sys.path.insert(0, str(Path(__file__).parent))
import data as D
from model import TransformerPolicy

ROOT = Path(__file__).resolve().parents[1]
ck = torch.load(ROOT / "ml" / "policy.pt", weights_only=False)
net = TransformerPolicy(); net.load_state_dict(ck["state"]); net.eval()
mu, sd = np.array(ck["mu"], np.float32), np.array(ck["sd"], np.float32)
z = np.load(ROOT / "data" / "mix" / "tokens.npz")
X, y = z["X5"], z["y5"]
x = torch.tensor((X - mu) / sd)
T = torch.tensor(D.TYPES)

def preds(xx):
    with torch.no_grad():
        return net(xx, T).argmax(-1).numpy()

p_full = preds(x)
x_drop = x.clone(); x_drop[:, 1 + D.W:, :] = 0.0
p_drop = preds(x_drop)

def f1s(y, p):
    out = []
    for c in range(4):
        tp = int(((p == c) & (y == c)).sum()); fp = int(((p == c) & (y != c)).sum()); fn = int(((p != c) & (y == c)).sum())
        pr = tp / (tp + fp) if tp + fp else 0; rc = tp / (tp + fn) if tp + fn else 0
        out.append(round(2 * pr * rc / (pr + rc) if pr + rc else 0, 4))
    return out

atk = np.isin(y, [2, 3])
# camouflage: this link looks like its neighbours on detection rate
nb_det = X[:, 1 + D.W:, 2].mean(1)
det = X[:, 0, 2]
ratio = np.where(nb_det > 1e-6, det / np.maximum(nb_det, 1e-6), 1.0)
hard = atk & (ratio > 0.85) & (ratio < 1.15)
easy = atk & ~hard

def recall(mask, p):
    return round(float((p[mask] > 1).mean()), 4) if mask.sum() else None

out = {
  "n_hard_attack": int(hard.sum()), "n_easy_attack": int(easy.sum()),
  "macro_with_nb": round(float(np.mean(f1s(y, p_full))), 4),
  "macro_without_nb": round(float(np.mean(f1s(y, p_drop))), 4),
  "attack_recall_hard_with_nb": recall(hard, p_full),
  "attack_recall_hard_without_nb": recall(hard, p_drop),
  "attack_recall_easy_with_nb": recall(easy, p_full),
  "attack_recall_easy_without_nb": recall(easy, p_drop),
}
print(json.dumps(out, indent=2))
(ROOT / "ml" / "ablation.json").write_text(json.dumps(out, indent=2))