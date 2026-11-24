"""2. 선박 간 해상 접선(환적 의심).

항만·정박지 밖에서 두 선박이 max_distance 이내, 둘 다 저속으로 min_duration 이상 머문 경우.
시간을 bin_min 단위로 나누고, 격자 해시로 가까운 선박 쌍만 비교한다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import Context, Event, clamp_score, haversine_nm, prefix


def close_pairs(df: pd.DataFrame, max_m: float) -> pd.DataFrame:
    """같은 bin 안에서 max_m 이내인 선박 쌍."""
    cell = max_m / 1852.0 / 60.0  # 위도 기준 격자 크기(도)
    lat0 = float(df["lat"].mean())
    d = df.assign(ci=np.floor(df["lat"] / cell).astype("int64"),
                  cj=np.floor(df["lon"] * np.cos(np.radians(lat0)) / cell).astype("int64"))
    left = d[["bin", "ci", "cj", "masked_id", "lat", "lon", "sog"]]
    parts = []
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            r = d[["bin", "ci", "cj", "masked_id", "lat", "lon", "sog"]].copy()
            r["ci"] += di
            r["cj"] += dj
            m = left.merge(r, on=["bin", "ci", "cj"], suffixes=("_a", "_b"))
            parts.append(m[m["masked_id_a"] < m["masked_id_b"]])
    if not parts:
        return pd.DataFrame()
    p = pd.concat(parts, ignore_index=True).drop_duplicates(["bin", "masked_id_a", "masked_id_b"])
    p["dist_m"] = haversine_nm(p["lat_a"], p["lon_a"], p["lat_b"], p["lon_b"]) * 1852.0
    return p[p["dist_m"] <= max_m]


def detect(tracks: pd.DataFrame, ctx: Context, th: dict) -> list[Event]:
    df = tracks[(tracks["sog"] <= th["max_sog_kn"]) & ~prefix(tracks["masked_id"]).isin(th["exclude_groups"])]
    if df.empty:
        return []
    df = df[~ctx.in_anchorage(df["lat"].to_numpy(), df["lon"].to_numpy())]
    if df.empty:
        return []
    bin_td = pd.Timedelta(minutes=th["bin_min"])
    df = df.assign(bin=df["ts"].dt.floor(bin_td)).sort_values("ts").drop_duplicates(["masked_id", "bin"], keep="last")
    pairs = close_pairs(df, th["max_distance_m"])
    if pairs.empty:
        return []

    s = th["score"]
    events = []
    for (va, vb), p in pairs.sort_values("bin").groupby(["masked_id_a", "masked_id_b"]):
        steps = (p["bin"].diff() / bin_td).fillna(1)
        episode = (steps > 1 + th["max_gap_bins"]).cumsum()
        for _, e in p.groupby(episode):
            start, end = e["bin"].min(), e["bin"].max() + bin_td
            dur = (end - start).total_seconds() / 60
            if dur < th["min_duration_min"]:
                continue
            ga, gb = va[0], vb[0]
            score = s["base"] + min(s["duration_max"], s["per_10min_over"] * (dur - th["min_duration_min"]) / 10)
            reasons = [f"항만 밖 두 선박 {e['dist_m'].min():.0f}m 이내 {dur:.0f}분 저속 체류"]
            if ga != gb:
                score += s["mixed_type"]
                reasons.append("서로 다른 선종 조합")
            if {"F"} & {ga, gb} and {"C", "T"} & {ga, gb}:
                score += s["fishing_with_cargo"]
                reasons.append("어선-화물/유조선 조합")
            events.append(Event(
                type="rendezvous", vessels=[va, vb], start_ts=start, end_ts=end,
                lat=float(e[["lat_a", "lat_b"]].to_numpy().mean()), lon=float(e[["lon_a", "lon_b"]].to_numpy().mean()),
                score=clamp_score(score), reasons=reasons,
                details={"min_distance_m": round(float(e["dist_m"].min()), 1),
                         "mean_distance_m": round(float(e["dist_m"].mean()), 1),
                         "mean_sog_a": round(float(e["sog_a"].mean()), 2), "mean_sog_b": round(float(e["sog_b"].mean()), 2),
                         "bins": int(len(e))}))
    return events
