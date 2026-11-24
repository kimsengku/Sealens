"""3. 정상 항로 이탈.

화물·유조선이 같은 진행 방향 차선 중심선에서 min_deviation_nm 이상, 차선 폭의 min_width_ratio배 이상
벗어난 상태가 min_duration 이상 이어진 경우. 주변 max_route_distance_nm 안에 항로가 없으면 판정하지 않는다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import Context, Event, clamp_score, prefix

CHUNK = 20_000


def detect(tracks: pd.DataFrame, ctx: Context, th: dict) -> list[Event]:
    if ctx.route_model is None:
        return []
    from ml.routes import group_of

    df = tracks[prefix(tracks["masked_id"]).isin(th["target_groups"]) & (tracks["sog"] >= th["min_sog_kn"])]
    if th.get("exclude_anchorage") and len(df):
        df = df[~ctx.in_anchorage(df["lat"].to_numpy(), df["lon"].to_numpy())]
    df = df.sort_values(["masked_id", "ts"]).reset_index(drop=True)
    if df.empty:
        return []
    devs = []
    for p, part in df.groupby(prefix(df["masked_id"])):
        group = group_of(p)
        for i in range(0, len(part), CHUNK):
            c = part.iloc[i:i + CHUNK]
            d = ctx.route_model.deviation(c["lat"].to_numpy(), c["lon"].to_numpy(), c["cog"].to_numpy(dtype=float), group)
            d.index = c.index
            devs.append(d)
    dev = pd.concat(devs).sort_index()
    df = df.join(dev)
    flag = (df["deviation_nm"] >= th["min_deviation_nm"]) & (df["width_ratio"] >= th["min_width_ratio"]) & \
        (df["deviation_nm"] <= th["max_route_distance_nm"])

    s = th["score"]
    events = []
    for vid, v in df[flag].groupby("masked_id"):
        gap = v["ts"].diff().dt.total_seconds().div(60).fillna(0)
        for _, e in v.groupby((gap > th["max_point_gap_min"]).cumsum()):
            dur = (e["ts"].max() - e["ts"].min()).total_seconds() / 60
            if dur < th["min_duration_min"]:
                continue
            k = e["deviation_nm"].idxmax()
            worst = e.loc[k]
            score = s["base"] + min(s["deviation_max"], s["per_nm"] * worst["deviation_nm"]) + \
                min(s["duration_max"], s["per_10min"] * dur / 10)
            events.append(Event(
                type="deviation", vessels=[vid], start_ts=e["ts"].min(), end_ts=e["ts"].max(),
                lat=float(worst["lat"]), lon=float(worst["lon"]), score=clamp_score(score),
                reasons=[f"학습된 정상 항로 대비 {worst['deviation_nm']:.1f}NM 편차",
                         f"차선 폭의 {worst['width_ratio']:.1f}배", f"{dur:.0f}분 지속"],
                details={"max_deviation_nm": round(float(worst["deviation_nm"]), 2),
                         "mean_deviation_nm": round(float(e["deviation_nm"].mean()), 2),
                         "max_width_ratio": round(float(worst["width_ratio"]), 2),
                         "route_id": worst["route_id"], "points": int(len(e))}))
    return events
