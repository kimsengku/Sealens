"""LSTM Seq2Seq 항적 예측: 최근 in_steps(3분 간격)로 다음 out_steps 위치(상대 변위, NM)를 예측.

입력 특징: ve/20, vn/20, sog/20, sin(cog), cos(cog)
출력: 스텝별 변위(dx, dy NM)를 자기회귀로 생성 → 누적합이 예측 위치
"""
from __future__ import annotations

import numpy as np
import pandas as pd
import torch
from torch import nn

IN_FEATS = 5
TARGET_SCALE = 1.0  # 2분 변위는 대부분 1NM 이하라 그대로 사용


def make_samples(s: pd.DataFrame, in_steps: int, out_steps: int, stride: int = 3, min_sog: float = 2.0,
                 step_min: float = 3.0, max_fill: int = 2):
    """연속 구간에서 (입력, 목표 누적 변위, 등속 예측용 마지막 sog/cog) 표본을 만든다.
    보고 간격이 격자보다 조금 길어 생기는 짧은 빈칸(max_fill칸 이하)은 위치를 선형 보간한다."""
    X, Y, last = [], [], []
    L = in_steps + out_steps
    for _, idx in s.groupby("trip_id", sort=False).indices.items():
        t = s.iloc[idx]
        if len(t) < L:
            continue
        miss = t["missing"].to_numpy().astype(bool)
        lat = pd.Series(np.where(miss, np.nan, t["lat"].to_numpy())).interpolate(limit_area="inside").to_numpy()
        lon = pd.Series(np.where(miss, np.nan, t["lon"].to_numpy())).interpolate(limit_area="inside").to_numpy()
        sog = pd.Series(np.where(miss, np.nan, t["sog"].to_numpy(dtype=float))).interpolate(limit_area="inside").to_numpy()
        # 긴 빈칸(max_fill 초과)은 사용 불가로 표시
        run = np.zeros(len(miss), int)
        for i in range(len(miss)):
            run[i] = run[i - 1] + 1 if miss[i] and i > 0 else int(miss[i])
        bad = np.zeros(len(miss), bool)
        i = len(miss) - 1
        while i >= 0:
            if run[i] > max_fill:
                bad[i - run[i] + 1:i + 1] = True
                i -= run[i]
            else:
                i -= 1
        bad |= np.isnan(lat)
        x_nm = (lon - np.nanmean(lon)) * 60 * np.cos(np.radians(np.nanmean(lat)))
        y_nm = (lat - np.nanmean(lat)) * 60
        h = step_min / 60
        ve = np.diff(x_nm, prepend=np.nan) / h
        vn = np.diff(y_nm, prepend=np.nan) / h
        # 침로는 AIS 보고값(COG) 우선, 없으면 위치 변화 방향
        move_cog = (np.degrees(np.arctan2(ve, vn)) + 360) % 360
        rep_cog = pd.Series(np.where(miss, np.nan, t["cog"].to_numpy(dtype=float)))
        rep_cog = rep_cog.ffill().to_numpy()
        cog = np.where(np.isnan(rep_cog), move_cog, rep_cog)
        feat = np.column_stack([ve / 20, vn / 20, np.nan_to_num(sog) / 20,
                                np.sin(np.radians(cog)), np.cos(np.radians(cog))]).astype(np.float32)
        csum = np.concatenate([[0], np.cumsum(bad)])
        for a in range(1, len(t) - L + 1, stride):
            if csum[a + L] - csum[a - 1] > 0:
                continue
            if np.nanmean(sog[a:a + in_steps]) < min_sog:
                continue
            e = a + in_steps - 1
            if not np.isfinite(feat[a:a + in_steps]).all():
                continue
            X.append(feat[a:a + in_steps])
            Y.append(np.column_stack([x_nm[e + 1:a + L] - x_nm[e], y_nm[e + 1:a + L] - y_nm[e]]))
            last.append((sog[e], cog[e]))
    if not X:
        return np.zeros((0, in_steps, IN_FEATS), np.float32), np.zeros((0, out_steps, 2), np.float32), np.zeros((0, 2))
    return np.stack(X), np.stack(Y).astype(np.float32), np.array(last)


class TrajLSTM(nn.Module):
    def __init__(self, hidden: int = 128, layers: int = 2, out_steps: int = 10, step_min: float = 3.0):
        super().__init__()
        self.out_steps = out_steps
        self.step_min = step_min
        self.encoder = nn.LSTM(IN_FEATS, hidden, layers, batch_first=True, dropout=0.1)
        self.decoder = nn.LSTM(2, hidden, layers, batch_first=True, dropout=0.1)
        self.head = nn.Linear(hidden, 2)

    def forward(self, x, steps: int | None = None):
        steps = steps or self.out_steps
        _, (h, c) = self.encoder(x)
        # 첫 입력: 마지막 보고 속력·침로로 만든 한 스텝 변위 (등속 예측과 같은 출발점)
        sog = x[:, -1, 2] * 20.0
        prev = torch.stack([sog * x[:, -1, 3], sog * x[:, -1, 4]], dim=1).unsqueeze(1) * (self.step_min / 60)
        outs = []
        for _ in range(steps):
            o, (h, c) = self.decoder(prev, (h, c))
            d = self.head(o) + prev  # 직전 스텝 변위 + 보정량 (등속 가정을 기본으로 학습)
            outs.append(d)
            prev = d
        return torch.cumsum(torch.cat(outs, dim=1), dim=1)  # 누적 변위


def train(model, X, Y, epochs, batch, lr, device, log=print):
    model.to(device)
    opt = torch.optim.Adam(model.parameters(), lr=lr)
    Xt, Yt = torch.from_numpy(X), torch.from_numpy(Y)
    n = len(Xt)
    for ep in range(epochs):
        model.train()
        perm = torch.randperm(n)
        total = 0.0
        for i in range(0, n, batch):
            b = perm[i:i + batch]
            xb, yb = Xt[b].to(device), Yt[b].to(device)
            loss = nn.functional.smooth_l1_loss(model(xb), yb, beta=0.1)  # 위치 튐에 덜 민감
            opt.zero_grad()
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            total += loss.item() * len(b)
        log(f"  LSTM epoch {ep + 1}/{epochs} loss {total / n:.5f}")
    return model


@torch.no_grad()
def predict(model, X, device, steps: int | None = None, batch: int = 4096) -> np.ndarray:
    model.eval()
    out = []
    for i in range(0, len(X), batch):
        out.append(model(torch.from_numpy(X[i:i + batch]).to(device), steps).cpu().numpy())
    return np.concatenate(out) if out else np.zeros((0, steps or model.out_steps, 2))


def dead_reckoning(last: np.ndarray, steps: int, step_min: float = 3.0) -> np.ndarray:
    sog, cog = last[:, 0], np.radians(last[:, 1])
    k = np.arange(1, steps + 1) * step_min / 60
    return np.stack([np.outer(sog * np.sin(cog), k), np.outer(sog * np.cos(cog), k)], axis=-1)


def ade_fde(pred: np.ndarray, true: np.ndarray) -> tuple[float, float]:
    err = np.linalg.norm(pred - true, axis=-1)
    return float(err.mean()), float(err[:, -1].mean())


class Predictor:
    """저장된 LSTM으로 '마지막 보고 이후 N분 뒤 위치'를 예측한다 (신호 소실 재수신 위치 비교용)."""

    def __init__(self, path=None, device: str = "cpu"):
        from pathlib import Path
        path = Path(path) if path else Path(__file__).resolve().parents[1] / "artifacts" / "models" / "traj_lstm.pt"
        ck = torch.load(path, map_location=device, weights_only=False)
        c = ck["cfg"]
        self.in_steps = c["in_steps"]
        self.step_min = float(ck.get("step_min", 3.0))
        self.model = TrajLSTM(c["hidden"], c["layers"], c["out_steps"], self.step_min)
        self.model.load_state_dict(ck["state"])
        self.model.eval().to(device)
        self.device = device

    def predict_position(self, before: pd.DataFrame, minutes: float):
        """before: 같은 선박의 소실 직전 항적(ts, lat, lon, sog, cog). 부족하면 None."""
        step = pd.Timedelta(minutes=self.step_min)
        b = before.sort_values("ts")
        b = b[b["ts"] >= b["ts"].iloc[-1] - step * (self.in_steps + 2)]
        g = b.assign(bin=b["ts"].dt.floor(step)).drop_duplicates("bin", keep="last").set_index("bin")
        grid = pd.date_range(g.index.min(), g.index.max(), freq=step)
        if len(grid) < self.in_steps + 1:
            return None
        g = g.reindex(grid)
        lat = g["lat"].interpolate(limit_area="inside").to_numpy()
        lon = g["lon"].interpolate(limit_area="inside").to_numpy()
        sog = g["sog"].astype(float).interpolate(limit_area="inside").to_numpy()
        cog = g["cog"].astype(float).ffill().to_numpy()
        if np.isnan(lat).any():
            return None
        lat0, lon0 = lat[-1], lon[-1]
        k = 60 * np.cos(np.radians(lat0))
        x, y = (lon - lon0) * k, (lat - lat0) * 60
        h = self.step_min / 60
        ve, vn = np.diff(x, prepend=np.nan) / h, np.diff(y, prepend=np.nan) / h
        move = (np.degrees(np.arctan2(ve, vn)) + 360) % 360
        cog = np.where(np.isnan(cog), move, cog)
        feat = np.column_stack([ve / 20, vn / 20, np.nan_to_num(sog) / 20,
                                np.sin(np.radians(cog)), np.cos(np.radians(cog))]).astype(np.float32)[-self.in_steps:]
        if not np.isfinite(feat).all():
            return None
        steps = max(1, int(np.ceil(minutes / self.step_min)))
        with torch.no_grad():
            d = self.model(torch.from_numpy(feat[None]).to(self.device), steps).cpu().numpy()[0, -1]
        # 격자 마지막 칸 이후 실제 경과 시간만큼 비례 보정
        frac = minutes / (steps * self.step_min)
        return float(lat0 + d[1] * frac / 60), float(lon0 + d[0] * frac / k)
