import torch
import torch.nn as nn


class TransformerPolicy(nn.Module):
    def __init__(self, d=64, layers=2, heads=4, tokens=13, feats=7, n_types=3):
        super().__init__()
        self.proj = nn.Linear(feats, d)
        self.kind = nn.Embedding(n_types, d)
        self.pos = nn.Parameter(torch.zeros(1, tokens, d))
        nn.init.normal_(self.pos, std=0.02)
        layer = nn.TransformerEncoderLayer(
            d, heads, 4 * d, dropout=0.1, batch_first=True, norm_first=True, activation="gelu"
        )
        self.enc = nn.TransformerEncoder(layer, layers)
        self.norm = nn.LayerNorm(d)
        self.head = nn.Sequential(nn.Linear(d, d), nn.GELU(), nn.Linear(d, 4))

    def forward(self, x, types):
        h = self.proj(x) + self.kind(types) + self.pos[:, : x.size(1)]
        h = self.enc(h)
        return self.head(self.norm(h[:, 0]))


class MLPPolicy(nn.Module):
    def __init__(self, n_in, h=256):
        super().__init__()
        self.net = nn.Sequential(
            nn.Linear(n_in, h), nn.GELU(), nn.Dropout(0.1),
            nn.Linear(h, h // 2), nn.GELU(), nn.Linear(h // 2, 4),
        )

    def forward(self, x, types=None):
        return self.net(x)