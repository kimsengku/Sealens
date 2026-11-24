"""AIS 정제·항해 분할·마스킹. 모든 함수는 (DataFrame, 통계 dict)를 돌려준다."""
from __future__ import annotations

import hashlib

import numpy as np
import pandas as pd

EARTH_RADIUS_NM = 3440.065

RAW_COLUMNS = [
    "MMSI", "BaseDateTime", "LAT", "LON", "SOG", "COG", "Heading", "VesselName", "IMO",
    "CallSign", "VesselType", "Status", "Length", "Width", "Draft", "Cargo", "TransceiverClass",
]

# 화면 표시용 접두어 (선종 코드 → 그룹)
TYPE_GROUPS = [
    ("F", "어선", lambda t: t == 30),
    ("G", "예인·작업선", lambda t: t in (31, 32, 33, 50, 51, 52, 53, 54, 55, 58)),
    ("Y", "요트·레저", lambda t: t in (36, 37)),
    ("P", "여객선", lambda t: 60 <= t <= 69),
    ("C", "화물선", lambda t: 70 <= t <= 79),
    ("T", "유조선", lambda t: 80 <= t <= 89),
]


def type_group(vessel_type: float | None) -> tuple[str, str]:
    if vessel_type is None or pd.isna(vessel_type):
        return "X", "기타·미상"
    t = int(vessel_type)
    for prefix, name, rule in TYPE_GROUPS:
        if rule(t):
            return prefix, name
    return "X", "기타·미상"


def haversine_nm(lat1, lon1, lat2, lon2):
    lat1, lon1, lat2, lon2 = map(np.radians, (lat1, lon1, lat2, lon2))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * EARTH_RADIUS_NM * np.arcsin(np.sqrt(a))


def normalize(df: pd.DataFrame) -> pd.DataFrame:
    """컬럼명을 소문자로, 시각을 UTC로, AIS 'not available' 값을 NaN으로 바꾼다."""
    out = pd.DataFrame({
        "mmsi": df["MMSI"].astype("int64"),
        "ts": pd.to_datetime(df["BaseDateTime"], utc=True),
        "lat": df["LAT"].astype("float64"),
        "lon": df["LON"].astype("float64"),
        "sog": df["SOG"].astype("float32"),
        "cog": df["COG"].astype("float32"),
        "heading": df["Heading"].astype("float32"),
        "vessel_type": df["VesselType"].astype("float32"),
        "status": df["Status"].astype("float32"),
        "length": df["Length"].astype("float32"),
        "width": df["Width"].astype("float32"),
        "draft": df["Draft"].astype("float32"),
    })
    out.loc[out["heading"] >= 511, "heading"] = np.nan   # 511 = 미제공
    out.loc[out["cog"] >= 360, "cog"] = np.nan           # 360 = 미제공
    out.loc[out["sog"] >= 102.2, "sog"] = np.nan         # 102.3 = 미제공
    for col in ("length", "width"):
        out.loc[out[col] <= 0, col] = np.nan
    return out


def drop_invalid(df: pd.DataFrame, cfg: dict) -> tuple[pd.DataFrame, dict]:
    stats = {}
    m_mmsi = df["mmsi"].between(cfg["valid_mmsi_min"], cfg["valid_mmsi_max"])
    stats["removed_invalid_mmsi"] = int((~m_mmsi).sum())
    df = df[m_mmsi]
    m_pos = df["lat"].between(-90, 90) & df["lon"].between(-180, 180) & ~((df["lat"] == 0) & (df["lon"] == 0))
    stats["removed_invalid_position"] = int((~m_pos).sum())
    df = df[m_pos]
    m_sog = df["sog"].isna() | (df["sog"] <= cfg["max_sog_kn"])
    stats["removed_sog_over_max"] = int((~m_sog).sum())
    df = df[m_sog]
    before = len(df)
    df = df.drop_duplicates(subset=["mmsi", "ts"], keep="first")
    stats["removed_duplicates"] = before - len(df)
    return df.sort_values(["mmsi", "ts"]).reset_index(drop=True), stats


def remove_spikes(df: pd.DataFrame, max_speed_kn: float) -> tuple[pd.DataFrame, dict]:
    """앞뒤 점 모두와 비현실적인 속력으로 연결되는 단독 튐 점을 제거한다."""
    same_prev = df["mmsi"].eq(df["mmsi"].shift(1))
    same_next = df["mmsi"].eq(df["mmsi"].shift(-1))
    dt_prev = (df["ts"] - df["ts"].shift(1)).dt.total_seconds() / 3600
    dt_next = (df["ts"].shift(-1) - df["ts"]).dt.total_seconds() / 3600
    d_prev = haversine_nm(df["lat"].shift(1), df["lon"].shift(1), df["lat"], df["lon"])
    d_next = haversine_nm(df["lat"], df["lon"], df["lat"].shift(-1), df["lon"].shift(-1))
    # 시간 간격이 0에 가까우면 1초로 본다
    v_prev = d_prev / dt_prev.clip(lower=1 / 3600)
    v_next = d_next / dt_next.clip(lower=1 / 3600)
    spike = same_prev & same_next & (v_prev > max_speed_kn) & (v_next > max_speed_kn)
    return df[~spike].reset_index(drop=True), {"removed_position_spikes": int(spike.sum())}


def split_trips(df: pd.DataFrame, gap_hours: float, min_points: int) -> tuple[pd.DataFrame, dict]:
    new_vessel = ~df["mmsi"].eq(df["mmsi"].shift(1))
    gap = (df["ts"] - df["ts"].shift(1)).dt.total_seconds() / 3600 >= gap_hours
    df = df.assign(trip_id=(new_vessel | gap).cumsum().astype("int64"))
    sizes = df.groupby("trip_id")["trip_id"].transform("size")
    short = sizes < min_points
    stats = {
        "trips_before_min_points": int(df["trip_id"].nunique()),
        "removed_short_trip_points": int(short.sum()),
    }
    df = df[~short].copy()
    # trip_id를 0부터 다시 매김
    df["trip_id"] = pd.factorize(df["trip_id"])[0].astype("int64")
    stats["trips"] = int(df["trip_id"].nunique())
    return df.reset_index(drop=True), stats


def mmsi_hash(mmsi: int, salt: str) -> str:
    return hashlib.sha256(f"{salt}:{mmsi}".encode()).hexdigest()[:16]


def build_vessel_table(df: pd.DataFrame, salt: str) -> pd.DataFrame:
    """선박별 정적정보와 가상 ID(C-0217 형식)를 만든다. 원본 MMSI는 이 표에만 남는다."""
    def mode_or_nan(s: pd.Series):
        s = s.dropna()
        return s.mode().iloc[0] if len(s) else np.nan

    v = df.groupby("mmsi").agg(
        vessel_type=("vessel_type", mode_or_nan),
        length=("length", "median"),
        width=("width", "median"),
        n_points=("ts", "size"),
    ).reset_index()
    v["mmsi_hash"] = v["mmsi"].map(lambda m: mmsi_hash(m, salt))
    groups = v["vessel_type"].map(type_group)
    v["prefix"] = groups.map(lambda g: g[0])
    v["type_group"] = groups.map(lambda g: g[1])
    v["flag_mid"] = (v["mmsi"] // 1_000_000).astype(str)
    # 해시 순서로 번호를 매겨 MMSI 순서가 드러나지 않게 한다
    v = v.sort_values(["prefix", "mmsi_hash"]).reset_index(drop=True)
    v["seq"] = v.groupby("prefix").cumcount() + 1
    width = max(4, len(str(int(v["seq"].max()))) if len(v) else 4)
    v["masked_id"] = v["prefix"] + "-" + v["seq"].astype(str).str.zfill(width)
    return v.drop(columns=["seq"])


def apply_masking(df: pd.DataFrame, vessels: pd.DataFrame) -> pd.DataFrame:
    keep = vessels[["mmsi", "masked_id", "mmsi_hash", "type_group"]]
    out = df.merge(keep, on="mmsi", how="left").drop(columns=["mmsi"])
    cols = ["masked_id", "mmsi_hash", "trip_id", "ts", "lat", "lon", "sog", "cog", "heading",
            "vessel_type", "type_group", "status", "length", "width", "draft"]
    return out[cols]
