"""항적 → 2분 격자 시퀀스 → 2시간 윈도우 특징.

시퀀스 특징(스텝마다, 고정 스케일로 정규화):
  0 ve, 1 vn   위치 변화로 계산한 동·북 속도(kn)/20
  2 sog/20, 3 sin(cog), 4 cos(cog)
  5 turn       침로 변화(도)/180
  6 dsog       속력 변화(kn)/10
  7 missing    이 스텝에 보고 없음(1)
  8 dev        같은 방향 차선 중심선까지 거리(NM, 0~10)/10
  9 anch       항만·정박지 안(1)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ml.geo import angle_diff

MAX_SPEED_KN = 60.0
SEQ_FEATURES = ["ve", "vn", "sog", "sin_cog", "cos_cog", "turn", "dsog", "missing", "dev", "anch"]


def resample(tracks: pd.DataFrame, step_min: int) -> pd.DataFrame:
    """항해별로 step_min 격자를 만들고, 칸마다 마지막 보고를 둔다. 보고가 없는 칸은 missing=1."""
    step = pd.Timedelta(minutes=step_min)
    df = tracks.assign(bin=tracks["ts"].dt.floor(step)).sort_values("ts")
    obs = df.drop_duplicates(["trip_id", "bin"], keep="last")
    out = []
    for trip, t in obs.groupby("trip_id", sort=False):
        grid = pd.date_range(t["bin"].min(), t["bin"].max(), freq=step)
        g = t.set_index("bin").reindex(grid)
        g.index.name = "bin"
        g["missing"] = g["lat"].isna().astype(np.int8)
        g["trip_id"] = trip
        g["masked_id"] = t["masked_id"].iloc[0]
        out.append(g.reset_index())
    if not out:
        return pd.DataFrame()
    return pd.concat(out, ignore_index=True)


def step_features(seq: pd.DataFrame, step_min: int, deviation=None, anchorage=None) -> pd.DataFrame:
    """resample 결과에 스텝 특징을 붙인다. deviation(lat, lon, cog, prefix)->NM 배열, anchorage(lat, lon)->bool."""
    s = seq.copy()
    obs = s["missing"] == 0
    # 관측된 점끼리의 속도 (공백을 건너뛴 평균 속도)
    o = s[obs]
    same = o["trip_id"].eq(o["trip_id"].shift(1))
    dt_h = (o["bin"] - o["bin"].shift(1)).dt.total_seconds() / 3600
    lat0 = np.radians(o["lat"].to_numpy())
    dy = (o["lat"] - o["lat"].shift(1)).to_numpy() * 60.0
    dx = (o["lon"] - o["lon"].shift(1)).to_numpy() * 60.0 * np.cos(lat0)
    ve = np.where(same, dx / dt_h.to_numpy(), 0.0)
    vn = np.where(same, dy / dt_h.to_numpy(), 0.0)
    spd = np.hypot(ve, vn)
    scale = np.where(spd > MAX_SPEED_KN, MAX_SPEED_KN / np.maximum(spd, 1e-9), 1.0)  # 위치 튐 상한
    s.loc[obs, "ve"] = np.nan_to_num(ve * scale)
    s.loc[obs, "vn"] = np.nan_to_num(vn * scale)
    s.loc[obs, "elapsed_h"] = np.where(same, np.nan_to_num(dt_h.to_numpy()), 0.0)
    # 침로가 없으면 이동 방향으로 대체
    move_cog = (np.degrees(np.arctan2(s["ve"], s["vn"])) + 360) % 360
    s["cog"] = s["cog"].where(s["cog"].notna(), move_cog)
    s["sog"] = s["sog"].where(s["sog"].notna(), np.hypot(s["ve"].fillna(0), s["vn"].fillna(0)))
    if deviation is not None:
        d = np.full(len(s), np.nan)
        for p, idx in s[obs].groupby(s.loc[obs, "masked_id"].str[0]).groups.items():
            part = s.loc[idx]
            d[s.index.get_indexer(idx)] = deviation(part["lat"].to_numpy(), part["lon"].to_numpy(),
                                                    part["cog"].to_numpy(dtype=float), p)
        s["dev"] = np.clip(np.nan_to_num(d, nan=10.0, posinf=10.0), 0, 10)
    else:
        s["dev"] = 0.0
    s["anch"] = np.nan
    if anchorage is not None:
        s.loc[obs, "anch"] = anchorage(s.loc[obs, "lat"].to_numpy(), s.loc[obs, "lon"].to_numpy()).astype(float)
    else:
        s.loc[obs, "anch"] = 0.0
    s.loc[~obs, ["dev", "anch"]] = np.nan
    s["elapsed_h"] = s["elapsed_h"].fillna(0.0)
    # 관측 없는 칸은 직전 값 유지, 속도 변화량은 0
    g = s.groupby("trip_id", sort=False)
    for c in ["lat", "lon", "sog", "cog", "dev", "anch"]:
        s[c] = g[c].ffill()
    s[["ve", "vn"]] = s[["ve", "vn"]].fillna(0.0)
    s.loc[~obs, ["ve", "vn"]] = 0.0
    prev_cog = g["cog"].shift(1)
    s["turn"] = np.where(s["trip_id"].eq(s["trip_id"].shift(1)), angle_diff(s["cog"], prev_cog.fillna(s["cog"])), 0.0)
    s["dsog"] = (s["sog"] - g["sog"].shift(1)).fillna(0.0)
    s["sin_cog"], s["cos_cog"] = np.sin(np.radians(s["cog"])), np.cos(np.radians(s["cog"]))
    return s


def normalized_matrix(s: pd.DataFrame) -> np.ndarray:
    m = np.column_stack([
        s["ve"] / 20, s["vn"] / 20, s["sog"].fillna(0) / 20, s["sin_cog"].fillna(0), s["cos_cog"].fillna(0),
        s["turn"].fillna(0) / 180, s["dsog"].clip(-20, 20) / 10, s["missing"], s["dev"].fillna(1.0) / 10,
        s["anch"].fillna(0)]).astype(np.float32)
    return np.clip(m, -3, 3)


@dataclass
class Windows:
    X: np.ndarray             # (N, L, F) 정규화된 시퀀스
    meta: pd.DataFrame        # masked_id, trip_id, start_ts, end_ts, observed_ratio
    agg: pd.DataFrame         # IsolationForest용 윈도우 요약 특징


def make_windows(s: pd.DataFrame, L: int, stride: int, min_obs: float, step_min: int,
                 max_anch: float = 1.0) -> Windows:
    mat = normalized_matrix(s)
    Xs, metas, aggs = [], [], []
    for trip, idx in s.groupby("trip_id", sort=False).indices.items():
        if len(idx) < L:
            continue
        t = s.iloc[idx]
        m = mat[idx]
        for a in range(0, len(idx) - L + 1, stride):
            w = t.iloc[a:a + L]
            obs = 1.0 - w["missing"].mean()
            if obs < min_obs or w["anch"].fillna(0).mean() > max_anch:
                continue
            Xs.append(m[a:a + L])
            metas.append((w["masked_id"].iloc[0], trip, w["bin"].iloc[0], w["bin"].iloc[-1] + pd.Timedelta(minutes=step_min), obs))
            aggs.append(window_aggregates(w, step_min))
    meta = pd.DataFrame(metas, columns=["masked_id", "trip_id", "start_ts", "end_ts", "observed_ratio"])
    X = np.stack(Xs) if Xs else np.zeros((0, L, len(SEQ_FEATURES)), np.float32)
    return Windows(X, meta, pd.DataFrame(aggs))


def window_aggregates(w: pd.DataFrame, step_min: int) -> dict:
    miss = w["missing"].to_numpy()
    runs, cur = 0, 0
    for v in miss:
        cur = cur + 1 if v else 0
        runs = max(runs, cur)
    o = w[w["missing"] == 0]
    path = float((np.hypot(w["ve"], w["vn"]) * w["elapsed_h"]).sum())
    if len(o) >= 2:
        net = float(np.hypot((o["lat"].iloc[-1] - o["lat"].iloc[0]) * 60,
                             (o["lon"].iloc[-1] - o["lon"].iloc[0]) * 60 * np.cos(np.radians(o["lat"].iloc[0]))))
        ext = float(max((o["lat"].max() - o["lat"].min()) * 60,
                        (o["lon"].max() - o["lon"].min()) * 60 * np.cos(np.radians(o["lat"].mean()))))
    else:
        net, ext = 0.0, 0.0
    sog = w["sog"].fillna(0)
    return {
        "sog_mean": float(sog.mean()), "sog_std": float(sog.std()), "sog_min": float(sog.min()), "sog_max": float(sog.max()),
        "turn_mean": float(w["turn"].mean()), "turn_max": float(w["turn"].max()),
        "dsog_absmax": float(w["dsog"].abs().max()), "missing_ratio": float(miss.mean()),
        "max_gap_min": float(runs * step_min), "dev_mean": float(w["dev"].fillna(10).mean()),
        "dev_max": float(w["dev"].fillna(10).max()), "straightness": min(net / path, 1.0) if path > 0.1 else 1.0,
        "extent_nm": ext, "path_nm": path, "anch_ratio": float(w["anch"].fillna(0).mean()),
        "speed_jump": float(np.hypot(w["ve"], w["vn"]).max()),
    }


def build(tracks: pd.DataFrame, cfg: dict, deviation=None, anchorage=None) -> Windows:
    t = tracks[tracks["masked_id"].str[0].isin(cfg["groups"])]
    seq = resample(t, cfg["step_min"])
    if seq.empty:
        return Windows(np.zeros((0, cfg["window_steps"], len(SEQ_FEATURES)), np.float32), pd.DataFrame(), pd.DataFrame())
    s = step_features(seq, cfg["step_min"], deviation, anchorage)
    return make_windows(s, cfg["window_steps"], cfg["stride_steps"], cfg["min_observed_ratio"], cfg["step_min"],
                        cfg.get("max_anchorage_ratio", 1.0))
