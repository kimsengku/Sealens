"""1. AIS 신호 의도적 소실(Dark Activity).

같은 선박의 연속 두 보고 사이 공백이 min_gap~max_gap이고, 소실 직전 움직이고 있었으며,
해역 가장자리·정박지가 아닌 곳에서 사라진 경우. 수신 양호 해역이면 '의도적 소실 의심' 가점.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .common import Context, Event, bearing_deg, clamp_score, dead_reckon, haversine_nm, prefix


def detect(tracks: pd.DataFrame, ctx: Context, th: dict) -> list[Event]:
    df = tracks[~prefix(tracks["masked_id"]).isin(th["exclude_groups"])]
    df = df.sort_values(["masked_id", "ts"]).reset_index(drop=True)
    if df.empty:
        return []
    g = df.groupby("masked_id", sort=False)
    nxt_ts, nxt_lat, nxt_lon = g["ts"].shift(-1), g["lat"].shift(-1), g["lon"].shift(-1)
    gap_min = (nxt_ts - df["ts"]).dt.total_seconds() / 60
    # 소실 직전 구간의 최대 속력 (급감속·움직임 판단)
    win = f"{th['decel_window_min']}min"
    max_sog_before = (df.set_index("ts").groupby("masked_id", sort=False)["sog"]
                      .rolling(win).max().reset_index(drop=True))

    cand = gap_min.between(th["min_gap_min"], th["max_gap_hours"] * 60) & \
        (max_sog_before >= th["min_sog_before_kn"])
    idx = np.flatnonzero(cand.to_numpy())
    if len(idx) == 0:
        return []
    b = df.iloc[idx]
    a_lat, a_lon = nxt_lat.iloc[idx].to_numpy(), nxt_lon.iloc[idx].to_numpy()
    keep = (ctx.edge_distance_nm(b["lat"], b["lon"]) >= th["edge_buffer_nm"]) & \
        (ctx.edge_distance_nm(a_lat, a_lon) >= th["edge_buffer_nm"]) & \
        ~ctx.in_anchorage(b["lat"].to_numpy(), b["lon"].to_numpy())
    idx, b, a_lat, a_lon = idx[keep], b[keep], a_lat[keep], a_lon[keep]
    if len(idx) == 0:
        return []

    prev_lat, prev_lon = g["lat"].shift(1).iloc[idx].to_numpy(), g["lon"].shift(1).iloc[idx].to_numpy()
    cog = b["cog"].to_numpy(dtype=float)
    fallback = bearing_deg(prev_lat, prev_lon, b["lat"].to_numpy(), b["lon"].to_numpy())
    cog = np.where(np.isnan(cog), fallback, cog)
    sog = np.nan_to_num(b["sog"].to_numpy(dtype=float))
    hours = gap_min.iloc[idx].to_numpy() / 60
    p_lat, p_lon = dead_reckon(b["lat"].to_numpy(), b["lon"].to_numpy(), sog, np.nan_to_num(cog), hours)
    dr_err = haversine_nm(p_lat, p_lon, a_lat, a_lon)
    # LSTM 예측은 항상 함께 계산해 상세 화면에 보여주고, 판정에 쓸 예측은 설정으로 고른다
    # (실제 소실 131건에서 등속 예측이 재수신 위치에 더 가까웠음 → 기본값 dead_reckoning, DECISIONS.md)
    l_lat, l_lon = np.full(len(idx), np.nan), np.full(len(idx), np.nan)
    if ctx.predictor is not None:
        for k, i in enumerate(idx):
            vid = df["masked_id"].iat[i]
            hist = df.iloc[max(0, i - 80):i + 1]
            pos = ctx.predictor.predict_position(hist[hist["masked_id"] == vid], float(hours[k] * 60))
            if pos is not None:
                l_lat[k], l_lon[k] = pos
    lstm_err = haversine_nm(l_lat, l_lon, a_lat, a_lon)
    use_lstm = (th.get("predictor", "dead_reckoning") == "lstm") & ~np.isnan(l_lat)
    method = np.where(use_lstm, "lstm", "dead_reckoning")
    pred_err = np.where(use_lstm, lstm_err, dr_err)
    moved = haversine_nm(b["lat"].to_numpy(), b["lon"].to_numpy(), a_lat, a_lon)
    decel = max_sog_before.iloc[idx].to_numpy() - sog
    cov = ctx.coverage_status(b["lat"].to_numpy(), b["lon"].to_numpy())

    s = th["score"]
    events = []
    for k in range(len(idx)):
        reasons, score = [], s["base"]
        gm = float(gap_min.iloc[idx[k]])
        reasons.append(f"AIS {gm:.0f}분 끊김")
        if cov[k] == "good":
            score += s["good_coverage"]
            reasons.append("수신 양호 해역에서 소실")
        elif cov[k] == "poor":
            score += s["poor_coverage"]
            reasons.append("수신 불량 해역(자연 음영 가능)")
        if decel[k] >= th["decel_drop_kn"]:
            score += s["decel"]
            reasons.append(f"소실 직전 감속 {max_sog_before.iloc[idx[k]]:.0f}→{sog[k]:.0f}kn")
        if pred_err[k] >= th["pred_error_flag_nm"]:
            score += s["pred_error"]
            reasons.append(f"재수신 위치가 예측 위치와 {pred_err[k]:.1f}NM 차이")
        score += min(s["long_gap_max"], s["long_gap_per_hour"] * max(0.0, gm / 60 - 1))
        row = b.iloc[k]
        events.append(Event(
            type="dark", vessels=[row["masked_id"]], start_ts=row["ts"],
            end_ts=row["ts"] + pd.Timedelta(minutes=gm), lat=float(row["lat"]), lon=float(row["lon"]),
            score=clamp_score(score), reasons=reasons,
            details={"gap_min": round(gm, 1), "coverage": str(cov[k]), "sog_before": round(float(sog[k]), 1),
                     "max_sog_before": round(float(max_sog_before.iloc[idx[k]]), 1),
                     "pred_error_nm": round(float(pred_err[k]), 2), "pred_method": str(method[k]),
                     "pred_error_dr_nm": round(float(dr_err[k]), 2), "moved_nm": round(float(moved[k]), 2),
                     "reappear_lat": float(a_lat[k]), "reappear_lon": float(a_lon[k]),
                     "pred_lat": float(l_lat[k] if use_lstm[k] else p_lat[k]),
                     "pred_lon": float(l_lon[k] if use_lstm[k] else p_lon[k]),
                     "dr_lat": float(p_lat[k]), "dr_lon": float(p_lon[k]),
                     "lstm_lat": None if np.isnan(l_lat[k]) else float(l_lat[k]),
                     "lstm_lon": None if np.isnan(l_lon[k]) else float(l_lon[k]),
                     "pred_error_lstm_nm": None if np.isnan(lstm_err[k]) else round(float(lstm_err[k]), 2)}))
    return events
