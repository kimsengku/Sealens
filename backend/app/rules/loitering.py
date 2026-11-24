"""4. 장시간 배회.

항만·정박지 밖에서 window_min 동안 가로·세로 max_extent_nm 안에 머물면서, 저속(중앙값 기준)으로
min_path_nm 이상 움직인 경우 (멈춰 있는 정박과 구분).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import Context, Event, clamp_score, haversine_nm, prefix


def detect(tracks: pd.DataFrame, ctx: Context, th: dict) -> list[Event]:
    df = tracks[prefix(tracks["masked_id"]).isin(th["target_groups"])]
    if df.empty:
        return []
    df = df[~ctx.in_anchorage(df["lat"].to_numpy(), df["lon"].to_numpy())]
    if df.empty:
        return []
    step = pd.Timedelta(minutes=th["resample_min"])
    df = (df.assign(bin=df["ts"].dt.floor(step)).sort_values("ts")
          .drop_duplicates(["masked_id", "bin"], keep="last").sort_values(["masked_id", "ts"]).reset_index(drop=True))
    g = df.groupby("masked_id", sort=False)
    k = 60.0 * np.cos(np.radians(df["lat"].mean()))
    df["x"], df["y"] = df["lon"] * k, df["lat"] * 60.0
    same = df["masked_id"].eq(df["masked_id"].shift(1))
    step_nm = haversine_nm(df["lat"].shift(1), df["lon"].shift(1), df["lat"], df["lon"])
    df["step_nm"] = np.where(same, np.nan_to_num(step_nm), 0.0)

    win = f"{th['window_min']}min"
    r = df.set_index("ts").groupby("masked_id", sort=False)
    roll = pd.DataFrame({
        "x_rng": r["x"].rolling(win).max().to_numpy() - r["x"].rolling(win).min().to_numpy(),
        "y_rng": r["y"].rolling(win).max().to_numpy() - r["y"].rolling(win).min().to_numpy(),
        "path": r["step_nm"].rolling(win).sum().to_numpy(),
        "sog_med": r["sog"].rolling(win).median().to_numpy(),
        "n": r["sog"].rolling(win).count().to_numpy(),
        "t0": r["x"].rolling(win).count().to_numpy(),
    })
    # 창 안에 충분한 점이 있어야 함 (기대 점 수의 60%)
    need = 0.6 * th["window_min"] / th["resample_min"]
    span_ok = (df["ts"] - g["ts"].transform("min")) >= pd.Timedelta(minutes=th["window_min"]) - step
    flag = (roll["x_rng"] <= th["max_extent_nm"]) & (roll["y_rng"] <= th["max_extent_nm"]) & \
        (roll["path"] >= th["min_path_nm"]) & roll["sog_med"].between(th["min_median_sog_kn"], th["max_median_sog_kn"]) & \
        (roll["n"] >= need) & span_ok.to_numpy()
    df["flag"] = flag.to_numpy()

    s = th["score"]
    window = pd.Timedelta(minutes=th["window_min"])
    events = []
    for vid, v in df[df["flag"]].groupby("masked_id"):
        # 창 끝 시각들 → 겹치는 구간끼리 묶기
        ends = v["ts"]
        episode = (ends.diff() > window).cumsum()
        for _, e in v.groupby(episode):
            start, end = e["ts"].min() - window, e["ts"].max()
            seg = df[(df["masked_id"] == vid) & df["ts"].between(start, end)]
            dur = (end - start).total_seconds() / 60
            path = float(seg["step_nm"].iloc[1:].sum())
            extent = float(max(seg["x"].max() - seg["x"].min(), seg["y"].max() - seg["y"].min()))
            score = s["base"] + min(s["duration_max"], s["per_30min_over"] * (dur - th["window_min"]) / 30) + \
                min(s["path_max"], s["path_per_nm"] * path)
            reasons = [f"반경 {extent / 2:.1f}NM 안에서 {dur / 60:.0f}시간 {dur % 60:.0f}분 저속 선회",
                       "항만·정박지 밖"]
            if vid[0] == "F":
                score += s["fishing"]
                reasons.append("어선(조업 가능성 고려해 감점)")
            events.append(Event(
                type="loitering", vessels=[vid], start_ts=start, end_ts=end,
                lat=float(seg["lat"].mean()), lon=float(seg["lon"].mean()), score=clamp_score(score), reasons=reasons,
                details={"extent_nm": round(extent, 2), "path_nm": round(path, 2),
                         "median_sog": round(float(seg["sog"].median()), 2), "points": int(len(seg))}))
    return events
