"""Pick tree depth on a validation split, then report held-out AUC once."""
import json
import numpy as np
from exp2_attention import make_data, auc, build_tree, tree_predict

xtr, ytr = make_data(12000, seed=1)
xva, yva = make_data(3000, seed=9)
xte, yte = make_data(3000, seed=2)

best, best_d = -1, None
scores = {}
for depth in (3, 4, 5, 6, 7):
    t = build_tree(xtr, ytr, max_depth=depth)
    v = auc(yva, tree_predict(t, xva))
    scores[depth] = round(v, 4)
    if v > best:
        best, best_d = v, depth
t = build_tree(xtr, ytr, max_depth=best_d)
out = {"val_auc_by_depth": scores, "chosen_depth": best_d,
       "test_auc": round(auc(yte, tree_predict(t, xte)), 4)}
print(json.dumps(out, indent=2))
with open("lab/results/exp2b_tree.json", "w") as f:
    json.dump(out, f, indent=2)