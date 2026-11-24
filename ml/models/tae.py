"""Transformer AutoEncoder: 2시간 윈도우(60스텝×10특징)를 작은 잠재 벡터로 압축했다가 복원.

정상 항적으로만 학습하므로, 학습 때 보지 못한 패턴(소실·선회·급감속 등)은 복원 오차가 커진다.
점수 = 스텝별 복원 오차 상위 10% 평균 (짧은 이상 구간도 묻히지 않게).
"""
from __future__ import annotations

import numpy as np
import torch
from torch import nn


class TransformerAE(nn.Module):
    def __init__(self, n_feat: int, seq_len: int, d_model: int = 64, heads: int = 4, layers: int = 2, latent: int = 16):
        super().__init__()
        self.inp = nn.Linear(n_feat, d_model)
        self.pos = nn.Parameter(torch.randn(1, seq_len, d_model) * 0.02)
        enc_layer = nn.TransformerEncoderLayer(d_model, heads, d_model * 2, dropout=0.1, batch_first=True)
        self.encoder = nn.TransformerEncoder(enc_layer, layers)
        self.to_latent = nn.Linear(d_model, latent)
        self.from_latent = nn.Linear(latent, d_model)
        dec_layer = nn.TransformerEncoderLayer(d_model, heads, d_model * 2, dropout=0.1, batch_first=True)
        self.decoder = nn.TransformerEncoder(dec_layer, layers)
        self.out = nn.Linear(d_model, n_feat)

    def forward(self, x):
        h = self.encoder(self.inp(x) + self.pos)
        z = self.to_latent(h.mean(dim=1))                     # 병목: 윈도우 전체를 latent 차원으로
        d = self.from_latent(z).unsqueeze(1) + self.pos        # 위치 정보만으로 펼쳐 복원
        return self.out(self.decoder(d))


def train(model, X, epochs, batch, lr, device, log=print):
    model.to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    Xt = torch.from_numpy(X)
    n = len(Xt)
    for ep in range(epochs):
        model.train()
        perm = torch.randperm(n)
        total = 0.0
        for i in range(0, n, batch):
            xb = Xt[perm[i:i + batch]].to(device)
            loss = nn.functional.mse_loss(model(xb), xb)
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            total += loss.item() * len(xb)
        log(f"  TAE epoch {ep + 1}/{epochs} loss {total / n:.5f}")
    return model


@torch.no_grad()
def score(model, X, device, batch: int = 2048, top: float = 0.1) -> tuple[np.ndarray, np.ndarray]:
    """윈도우 점수와 특징별 평균 복원 오차(설명용)를 돌려준다."""
    model.eval()
    scores, per_feat = [], []
    k = max(1, int(round(X.shape[1] * top)))
    for i in range(0, len(X), batch):
        xb = torch.from_numpy(X[i:i + batch]).to(device)
        err = (model(xb) - xb) ** 2                      # (B, L, F)
        step_err = err.mean(dim=2)                        # (B, L)
        scores.append(step_err.topk(k, dim=1).values.mean(dim=1).cpu().numpy())
        per_feat.append(err.mean(dim=1).cpu().numpy())
    if not scores:
        return np.zeros(0), np.zeros((0, X.shape[2]))
    return np.concatenate(scores), np.concatenate(per_feat)
