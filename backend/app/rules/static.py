"""5. 정적정보 불일치: 신고 선종·제원과 실제 운항 패턴이 맞지 않는 선박."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import Context, Event, clamp_score

GROUP_NAMES = {"F": "어선", "G": "예인·작업선", "Y": "요트·레저", "P": "여객선", "C": "화물선", "T": "유조선", "X": "기타"}


def fishing_like_ratio(v: pd.DataFrame, ctx: Context, th: dict) -> tuple[float, pd.DataFrame]:
    """10분 간격으로 줄인 항적에서 '저속 + 큰 침로 변화' 비율 (정박지 밖, 움직인 시간 기준)."""
    v = v.assign(bin=v["ts"].dt.floor("10min")).drop_duplicates("bin", keep="last")
    v = v[~ctx.in_anchorage(v["lat"].to_numpy(), v["lon"].to_numpy())]
    moving = v[v["sog"] >= th["fishing_like_sog_kn"][0]]
    if len(moving) < 6:
        return 0.0, moving.iloc[0:0]
    turn = np.abs((moving["cog"].diff() + 180) % 360 - 180)
    like = moving["sog"].between(*th["fishing_like_sog_kn"]) & (turn >= th["fishing_like_turn_deg"])
    return float(like.mean()), moving[like]


def detect(tracks: pd.DataFrame, ctx: Context, th: dict) -> list[Event]:
    s = th["score"]
    events = []
    for vid, v in tracks.sort_values("ts").groupby("masked_id"):
        if len(v) < th["min_points"]:
            continue
        group = vid[0]
        reasons, details = [], {}
        types = v["vessel_type"].dropna().unique()
        if len(types) > 1:
            reasons.append(f"운항 중 신고 선종 코드 변경 {sorted(int(t) for t in types)}")
            details["vessel_types"] = [int(t) for t in types]
        length = v["length"].median()
        if group in th["large_ship_groups"] and not np.isnan(length) and length < th["large_ship_min_length_m"]:
            reasons.append(f"{GROUP_NAMES[group]}으로 신고했으나 길이 {length:.0f}m")
            details["length_m"] = float(length)
        where = v
        if group in th["large_ship_groups"]:
            ratio, like = fishing_like_ratio(v, ctx, th)
            details["fishing_like_ratio"] = round(ratio, 3)
            if ratio >= th["fishing_like_min_ratio"]:
                reasons.append(f"{GROUP_NAMES[group]}인데 조업 같은 저속 선회 비율 {ratio:.0%}")
                where = like
        limit = th["max_sog_by_group"].get(group)
        if limit is not None:
            moving = v.loc[v["sog"] >= 1.0, "sog"]
            if len(moving) >= th["min_points"] and moving.median() > limit:
                reasons.append(f"{GROUP_NAMES[group]} 신고 대비 빠른 속력(중앙값 {moving.median():.1f}kn)")
                details["median_moving_sog"] = round(float(moving.median()), 2)
        if not reasons:
            continue
        events.append(Event(
            type="static_mismatch", vessels=[vid], start_ts=v["ts"].min(), end_ts=v["ts"].max(),
            lat=float(where["lat"].median()), lon=float(where["lon"].median()),
            score=clamp_score(min(s["max"], s["base"] + s["per_reason"] * len(reasons))),
            reasons=reasons, details=details))
    return events
