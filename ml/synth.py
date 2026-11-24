"""합성 이상 주입: 정상 항적에 소실·이탈·배회·접선 패턴을 넣고 정답(라벨) 구간을 남긴다.

모든 주입은 원본 항해(trip)를 복사해 바꾸며, 주입 지점은 항만·정박지 밖·움직이는 구간에서 고른다.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

NM_PER_DEG_LAT = 60.0


def _offset(lat, lon, east_nm, north_nm):
    return lat + north_nm / NM_PER_DEG_LAT, lon + east_nm / (NM_PER_DEG_LAT * np.cos(np.radians(lat)))


def _course(t: pd.DataFrame, i: int) -> float:
    c = t["cog"].iloc[i]
    if pd.notna(c):
        return float(c)
    j = max(i - 1, 0)
    dy = (t["lat"].iloc[i] - t["lat"].iloc[j]) * 60
    dx = (t["lon"].iloc[i] - t["lon"].iloc[j]) * 60 * np.cos(np.radians(t["lat"].iloc[i]))
    return float((np.degrees(np.arctan2(dx, dy)) + 360) % 360)


def pick_start(t: pd.DataFrame, rng, need_after_min: float, in_anchorage=None, min_sog: float = 5.0):
    """주입 시작 인덱스: 움직이는 중, 정박지 밖, 뒤로 need_after_min 이상 남은 지점."""
    end = t["ts"].iloc[-1] - pd.Timedelta(minutes=need_after_min)
    ok = (t["sog"] >= min_sog) & (t["ts"] <= end) & (t["ts"] >= t["ts"].iloc[0] + pd.Timedelta(minutes=30))
    if in_anchorage is not None:
        ok &= ~in_anchorage(t["lat"].to_numpy(), t["lon"].to_numpy())
    cand = np.flatnonzero(ok.to_numpy())
    return int(rng.choice(cand)) if len(cand) else None


def inject_dark(t, i, rng, cfg):
    """소실 직전 감속 → gap 동안 보고 삭제 → 진행 방향 옆으로 offset만큼 벗어난 곳에서 재수신."""
    gap = rng.uniform(*cfg["gap_min"])
    off = rng.uniform(*cfg["offset_nm"]) * rng.choice([-1, 1])
    t0 = t["ts"].iloc[i]
    t = t.copy()
    pre = t["ts"].between(t0 - pd.Timedelta(minutes=15), t0)
    t.loc[pre, "sog"] = np.minimum(t.loc[pre, "sog"], rng.uniform(1.5, 4.0))
    t = t[~t["ts"].between(t0, t0 + pd.Timedelta(minutes=gap), inclusive="right")]
    after = t["ts"] > t0
    crs = np.radians(_course(t, min(i, len(t) - 1)) + 90)
    t.loc[after, "lat"], t.loc[after, "lon"] = _offset(t.loc[after, "lat"], t.loc[after, "lon"],
                                                       off * np.sin(crs), off * np.cos(crs))
    return t, (t0, t0 + pd.Timedelta(minutes=gap)), {"gap_min": gap, "offset_nm": abs(off)}


def inject_deviation(t, i, rng, cfg):
    """15분에 걸쳐 옆으로 벗어나 dur 동안 유지한 뒤 복귀."""
    dur = rng.uniform(*cfg["dur_min"])
    off = rng.uniform(*cfg["offset_nm"]) * rng.choice([-1, 1])
    t0 = t["ts"].iloc[i]
    ramp = 15.0
    t = t.copy()
    m = (t["ts"] - t0).dt.total_seconds() / 60
    w = np.clip(np.minimum(m / ramp, (dur + 2 * ramp - m) / ramp), 0, 1)
    w = np.where((m >= 0) & (m <= dur + 2 * ramp), w, 0.0)
    crs = np.radians(_course(t, i) + 90)
    t["lat"], t["lon"] = _offset(t["lat"], t["lon"], w * off * np.sin(crs), w * off * np.cos(crs))
    return t, (t0 + pd.Timedelta(minutes=ramp), t0 + pd.Timedelta(minutes=ramp + dur)), {"offset_nm": abs(off), "dur_min": dur}


def _hold(t, i, dur, positions_fn, sog_fn, step_min=2.0):
    """i 시점에 dur분 동안 positions_fn(분)으로 만든 점을 끼워 넣고, 이후 항적은 dur만큼 뒤로 민다."""
    t0 = t["ts"].iloc[i]
    base = t.iloc[i]
    mins = np.arange(step_min, dur, step_min)
    lat, lon = positions_fn(mins, base)
    ins = pd.DataFrame([base] * len(mins)).reset_index(drop=True)
    ins["ts"] = [t0 + pd.Timedelta(minutes=float(x)) for x in mins]
    ins["lat"], ins["lon"] = lat, lon
    ins["sog"] = sog_fn(mins)
    ins["cog"] = np.nan
    rest = t[t["ts"] > t0].copy()
    rest["ts"] = rest["ts"] + pd.Timedelta(minutes=dur)
    parts = [x for x in (t[t["ts"] <= t0], ins, rest) if len(x)]
    return pd.concat(parts, ignore_index=True), (t0, t0 + pd.Timedelta(minutes=dur))


def inject_loitering(t, i, rng, cfg):
    dur = rng.uniform(*cfg["dur_min"])
    r = rng.uniform(*cfg["radius_nm"])
    sog = rng.uniform(*cfg["sog_kn"])
    period = 2 * np.pi * r / sog * 60
    phase = rng.uniform(0, 2 * np.pi)

    def pos(mins, base):
        a = phase + 2 * np.pi * mins / period
        wob = 1 + 0.25 * np.sin(mins / 37.0)  # 완전한 원이 아닌 선회
        return _offset(base["lat"], base["lon"], r * wob * np.cos(a) - r * np.cos(phase), r * wob * np.sin(a) - r * np.sin(phase))

    t, span = _hold(t, i, dur, pos, lambda m: np.full(len(m), sog) + rng.normal(0, 0.3, len(m)))
    return t, span, {"dur_min": dur, "radius_nm": r}


def inject_rendezvous(t, i, rng, cfg, partner_id: str):
    """선박이 dur 동안 표류 수준으로 멈추고, 가상의 상대 선박이 dist_m 안에 함께 머문다."""
    dur = rng.uniform(*cfg["dur_min"])
    dist = rng.uniform(*cfg["dist_m"]) / 1852.0
    ang = rng.uniform(0, 2 * np.pi)

    def drift(mins, base):
        return _offset(base["lat"], base["lon"], 0.05 * np.sin(mins / 23.0), 0.05 * np.cos(mins / 29.0))

    t, span = _hold(t, i, dur, drift, lambda m: rng.uniform(0.2, 1.5, len(m)))
    me = t[t["ts"].between(*span)]
    partner = me.copy()
    partner["lat"], partner["lon"] = _offset(me["lat"], me["lon"], dist * np.cos(ang), dist * np.sin(ang))
    partner["masked_id"] = partner_id
    partner["sog"] = rng.uniform(0.2, 1.5, len(partner))
    partner["vessel_type"] = 30.0
    partner["length"] = 25.0
    return t, span, {"dur_min": dur, "dist_m": dist * 1852, "partner": partner_id}, partner


INJECTORS = {"dark": inject_dark, "deviation": inject_deviation, "loitering": inject_loitering,
             "rendezvous": inject_rendezvous}
NEED_AFTER = {"dark": 120, "deviation": 120, "loitering": 45, "rendezvous": 45}
ELIGIBLE = {"dark": None, "deviation": ["C", "T"], "loitering": None, "rendezvous": None}


def build_synthetic(tracks: pd.DataFrame, n_per_type: int, cfg: dict, rng, groups: list[str],
                    in_anchorage=None, trip_offset: int = 10_000_000) -> tuple[pd.DataFrame, pd.DataFrame]:
    """tracks(검증·시험 기간) 중 일부 항해에 이상을 넣는다. 유형을 번갈아 한 건씩 넣어 고르게 배분.
    반환: (주입이 반영된 전체 항적, 라벨)."""
    trips = tracks.groupby("trip_id")
    sizes = trips.size()
    order = [tid for tid in sizes.index if sizes[tid] >= 40]
    rng.shuffle(order)
    first = {tid: trips.get_group(tid)["masked_id"].iloc[0][0] for tid in order}
    queue = {k: [tid for tid in order if first[tid] in (ELIGIBLE[k] or groups)] for k in INJECTORS}
    used: set = set()
    count = {k: 0 for k in INJECTORS}
    labels, replaced, extra = [], {}, []
    pid = 0
    progress = True
    while progress:
        progress = False
        for kind in INJECTORS:
            if count[kind] >= n_per_type:
                continue
            while queue[kind]:
                tid = queue[kind].pop()
                if tid in used:
                    continue
                t = trips.get_group(tid).sort_values("ts").reset_index(drop=True)
                i = pick_start(t, rng, NEED_AFTER[kind], in_anchorage, min_sog=3.0)
                if i is None:
                    used.add(tid)
                    continue
                if kind == "rendezvous":
                    pid += 1
                    partner_id = f"F-9{pid:03d}"
                    new, span, info, partner = INJECTORS[kind](t, i, rng, cfg[kind], partner_id)
                    partner["trip_id"] = trip_offset + pid
                    extra.append(partner)
                    labels.append({"masked_id": partner_id, "trip_id": trip_offset + pid, "type": kind,
                                   "start_ts": span[0], "end_ts": span[1], **info})
                else:
                    new, span, info = INJECTORS[kind](t, i, rng, cfg[kind])
                used.add(tid)
                replaced[tid] = new
                labels.append({"masked_id": t["masked_id"].iloc[0], "trip_id": tid, "type": kind,
                               "start_ts": span[0], "end_ts": span[1], **info})
                count[kind] += 1
                progress = True
                break
    keep = tracks[~tracks["trip_id"].isin(replaced)]
    out = pd.concat([keep, *replaced.values(), *extra], ignore_index=True).sort_values(["trip_id", "ts"])
    return out.reset_index(drop=True), pd.DataFrame(labels)


def label_windows(meta: pd.DataFrame, labels: pd.DataFrame, min_overlap_min: float = 20.0) -> tuple[pd.Series, pd.Series]:
    """윈도우 라벨: 1 이상(주입 구간과 충분히 겹침), 0 정상, -1 애매(조금만 겹침 → 평가 제외)."""
    y = pd.Series(0, index=meta.index, dtype=int)
    kind = pd.Series("", index=meta.index, dtype=object)
    if labels.empty:
        return y, kind
    for lab in labels.itertuples():
        m = meta["trip_id"] == lab.trip_id
        if not m.any():
            continue
        w = meta[m]
        ov = (np.minimum(w["end_ts"], lab.end_ts) - np.maximum(w["start_ts"], lab.start_ts)).dt.total_seconds() / 60
        dur = (lab.end_ts - lab.start_ts).total_seconds() / 60
        need = min(min_overlap_min, 0.5 * dur)
        pos = ov >= need
        amb = (ov > 0) & ~pos
        y[w.index[pos]] = 1
        kind[w.index[pos]] = lab.type
        y[w.index[amb & (y[w.index] != 1)]] = -1
    return y, kind
