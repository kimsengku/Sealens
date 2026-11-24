"""이벤트 → 위험도(0~100) + SHAP 판단 근거 + 자동 요약 + 상세 화면 데이터.

위험도 = Phase 5 결합 모델(Gradient Boosting)의 이상 확률 × 100.
모델 입력은 이벤트 종료 30분 뒤까지의 2시간 윈도우: 윈도우 요약 특징 + 규칙 4종 점수 + TAE·IF 이상도.
정적정보 불일치는 결합 모델 학습 대상이 아니라 규칙 점수를 그대로 쓴다.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import load_thresholds
from ..rules.common import Context, haversine_nm
from .labels import FEATURE_LABELS, GROUP_NAMES, country, feature_text, level_of
from .summary import summarize

RULE_TYPES = ["dark", "rendezvous", "deviation", "loitering"]


class RiskScorer:
    def __init__(self, root: Path, ctx: Context, device: str = "cpu"):
        import joblib
        import shap
        import torch

        from ml.models import tae as tae_mod
        import yaml

        self.root, self.ctx, self.device = root, ctx, device
        self.th = load_thresholds()["risk"]
        self.mcfg = yaml.safe_load((root / "ml" / "config.yaml").read_text(encoding="utf-8"))["ml"]
        mdir = root / "ml" / "artifacts" / "models"
        bundle = joblib.load(mdir / "hybrid_gbm.joblib")
        self.gbm, self.columns = bundle["model"], bundle["columns"]
        self.iforest = joblib.load(mdir / "iforest.joblib")
        sc = json.loads((mdir / "scoring.json").read_text(encoding="utf-8"))
        self.ref_tae, self.ref_if = np.array(sc["ecdf_ref_tae"]), np.array(sc["ecdf_ref_if"])
        self.alert_threshold = float(sc["thresholds"]["hybrid_gbm(supervised)"])
        ck = torch.load(mdir / "tae.pt", map_location=device, weights_only=False)
        c = ck["cfg"]
        self.tae = tae_mod.TransformerAE(ck["n_feat"], ck["seq_len"], c["d_model"], c["heads"], c["layers"], c["latent"])
        self.tae.load_state_dict(ck["state"])
        self.tae.eval().to(device)
        self._tae_mod, self._torch = tae_mod, torch
        self.explainer = shap.TreeExplainer(self.gbm)

    # ---------- 윈도우 ----------
    def window(self, vtracks: pd.DataFrame, end: pd.Timestamp):
        """선박 항적에서 end로 끝나는 2시간(3분×40) 윈도우의 시퀀스·요약 특징."""
        from ml import features
        from ml.routes import group_of

        step_min, L = self.mcfg["step_min"], self.mcfg["window_steps"]
        step = pd.Timedelta(minutes=step_min)
        end = end.floor(step)
        start = end - step * L
        t = vtracks[vtracks["ts"].between(start - step * 10, end)]
        grid = pd.date_range(start, end - step, freq=step)
        if t.empty:
            return None
        ctx = self.ctx

        def dev(la, lo, c, p):
            return ctx.route_model.deviation(la, lo, c, group_of(p))["deviation_nm"].to_numpy()

        seq = features.resample(t.assign(trip_id=0), step_min)
        s = features.step_features(seq, step_min, dev, ctx.anchorage.contains).set_index("bin")
        s = s.reindex(grid)
        s["missing"] = s["missing"].fillna(1).astype(int)
        for c in ["lat", "lon", "sog", "cog", "dev", "anch", "sin_cog", "cos_cog"]:
            s[c] = s[c].ffill().bfill()
        for c in ["ve", "vn", "turn", "dsog", "elapsed_h"]:
            s[c] = s[c].fillna(0.0)
        s["masked_id"] = vtracks["masked_id"].iloc[0]
        s["trip_id"] = 0
        s = s.reset_index().rename(columns={"index": "bin"})
        if s["lat"].isna().all():
            return None
        X = features.normalized_matrix(s)
        agg = features.window_aggregates(s, step_min)
        return s, X, agg

    def _ecdf(self, ref, x):
        return float(np.searchsorted(ref, x, side="right") / len(ref))

    def model_features(self, vtracks, event_vessel: str, end, events_v: pd.DataFrame):
        w = self.window(vtracks, end)
        if w is None:
            return None
        s, X, agg = w
        tae_score, _ = self._tae_mod.score(self.tae, X[None].astype(np.float32), self.device)
        with self._torch.no_grad():
            rec = self.tae(self._torch.from_numpy(X[None].astype(np.float32)).to(self.device)).cpu().numpy()[0]
        step_err = ((rec - X) ** 2).mean(axis=1)
        if_score = -self.iforest.score_samples(pd.DataFrame([agg]).to_numpy())[0]
        start = s["bin"].iloc[0]
        rule = np.zeros(len(RULE_TYPES))
        ov = events_v[(events_v["start_ts"] < end) & (events_v["end_ts"] > start)]
        for e in ov.itertuples():
            if e.type in RULE_TYPES:
                j = RULE_TYPES.index(e.type)
                rule[j] = max(rule[j], e.score)
        vec = np.concatenate([np.array([agg[c] for c in self.columns[:len(agg)]]), rule / 100,
                              [self._ecdf(self.ref_tae, tae_score[0]), self._ecdf(self.ref_if, if_score)]])
        return {"vec": vec, "series": s, "step_err": step_err, "tae": float(tae_score[0])}

    # ---------- 이벤트 점수 ----------
    def score_event(self, ev: dict, tracks_by_vessel: dict, events_by_vessel: dict) -> dict:
        end = ev["end_ts"] + pd.Timedelta(minutes=self.th["window_after_end_min"])
        best = None
        if ev["type"] != "static_mismatch":
            for v in ev["vessels"]:
                vt = tracks_by_vessel.get(v)
                if vt is None:
                    continue
                mf = self.model_features(vt, v, end, events_by_vessel.get(v, pd.DataFrame(columns=["type", "start_ts", "end_ts", "score"])))
                if mf is None:
                    continue
                p = float(self.gbm.predict_proba(mf["vec"][None])[0, 1])
                if best is None or p > best["p"]:
                    best = {**mf, "p": p, "vessel": v}
        if best is not None:
            risk = int(round(100 * best["p"]))
            contrib = self.explainer.shap_values(best["vec"][None])[0]
            order = np.argsort(-contrib)
            shap_top = [{"feature": self.columns[i], "label": FEATURE_LABELS.get(self.columns[i], self.columns[i]),
                         "value": float(best["vec"][i]), "value_text": feature_text(self.columns[i], float(best["vec"][i])),
                         "contribution": round(float(contrib[i]), 4)}
                        for i in order[:5] if contrib[i] > 0]
            method = "hybrid_gbm"
        else:
            risk, shap_top, method = int(ev["score"]), [], "rule_only"
        level = level_of(risk, self.th["levels"])
        return {"risk": risk, "level": level, "alert": (best is not None and best["p"] >= self.alert_threshold)
                or (best is None and risk >= self.th["levels"]["high"]),
                "probability": None if best is None else round(best["p"], 4), "method": method,
                "shap": shap_top, "_best": best}

    # ---------- 상세 화면 데이터 ----------
    def detail(self, ev: dict, scored: dict, tracks: pd.DataFrame, tracks_by_vessel: dict, vessels: pd.DataFrame,
               events_all: pd.DataFrame) -> dict:
        th = self.th
        v = ev["vessels"][0]
        pad_before, pad_after = pd.Timedelta(hours=2), pd.Timedelta(hours=1)
        lo, hi = ev["start_ts"] - pad_before, ev["end_ts"] + pad_after

        def track(vid, max_points=300):
            vt = tracks_by_vessel.get(vid)
            if vt is None:
                return []
            seg = vt[vt["ts"].between(lo, hi)]
            if len(seg) > max_points:
                seg = seg.iloc[np.linspace(0, len(seg) - 1, max_points).astype(int)]
            return [[r.ts.isoformat(), round(r.lat, 5), round(r.lon, 5), None if pd.isna(r.sog) else round(float(r.sog), 1)]
                    for r in seg.itertuples()]

        d = ev.get("details", {}) or {}
        out: dict = {"tracks": {vid: track(vid) for vid in ev["vessels"]}}
        nearby = []
        if ev["type"] == "dark":
            nearby = self.nearby_slow(ev, tracks)
            out["tracks"].update({vid: track(vid, 120) for vid in nearby[:3]})
            out["points"] = {"lost": [ev["lat"], ev["lon"]], "reappear": [d["reappear_lat"], d["reappear_lon"]],
                             "predicted": [d["pred_lat"], d["pred_lon"]], "predicted_method": d.get("pred_method"),
                             "dead_reckoning": [d.get("dr_lat"), d.get("dr_lon")],
                             "lstm": [d.get("lstm_lat"), d.get("lstm_lon")]}
        route_id = d.get("route_id")
        if route_id is None and self.ctx.route_model is not None and ev["type"] in ("dark", "deviation"):
            from ml.routes import group_of
            r = self.ctx.route_model.deviation(np.array([ev["lat"]]), np.array([ev["lon"]]), np.array([np.nan]), group_of(v[0]))
            route_id = r["route_id"].iloc[0]
        if route_id:
            rt = next((r for r in self.ctx.route_model.routes if r.route_id == route_id), None)
            if rt is not None:
                la, lo_ = self.ctx.route_model.frame.to_latlon(rt.xy[:, 0], rt.xy[:, 1])
                out["route"] = {"route_id": route_id, "width_nm": rt.width_nm,
                                "coords": [[round(a, 5), round(b, 5)] for a, b in zip(la, lo_)]}
        best = scored.get("_best")
        if best is not None:
            s = best["series"]
            ref = float(np.quantile(self.ref_tae, 0.99))
            out["series"] = [{"ts": r.bin.isoformat(), "sog": None if r.missing else round(float(r.sog), 2),
                              "missing": int(r.missing), "anomaly": round(float(min(1.5, e / ref)), 3)}
                             for r, e in zip(s.itertuples(), best["step_err"])]
            out["series_anomaly_threshold"] = round(float(np.quantile(self.ref_tae, 0.95) / ref), 3)
        # 선박 정보
        info = vessels.set_index("masked_id").reindex([v]).iloc[0] if v in set(vessels["masked_id"]) else None
        out["vessel"] = {
            "masked_id": v, "type_group": GROUP_NAMES.get(v[0], v[0]),
            "vessel_type": None if info is None or pd.isna(info["vessel_type"]) else int(info["vessel_type"]),
            "length_m": None if info is None or pd.isna(info["length"]) else round(float(info["length"]), 0),
            "width_m": None if info is None or pd.isna(info["width"]) else round(float(info["width"]), 0),
            "flag": country(None if info is None else info["flag_mid"]), "mmsi": "비공개(가명 처리)",
        }
        hist = events_all[events_all["vessels"].map(lambda x: v in x)]
        out["history"] = {"days": th["history_note_days"],
                          "by_type": {k: int(n) for k, n in hist["type"].value_counts().items()}}
        out["timeline"] = self.timeline(ev, scored, tracks_by_vessel.get(v))
        out["nearby_slow"] = nearby
        return out

    def nearby_slow(self, ev: dict, tracks: pd.DataFrame) -> list[str]:
        """소실~재수신 구간 동안, 사라진 지점과 다시 나타난 지점 근처에 있던 저속 선박."""
        cfg = self.th["nearby_slow"]
        d = ev["details"]
        t = tracks[tracks["ts"].between(ev["start_ts"], ev["end_ts"]) & (tracks["sog"] <= cfg["max_sog_kn"])
                   & ~tracks["masked_id"].isin(ev["vessels"])]
        if t.empty:
            return []
        t = t[~self.ctx.in_anchorage(t["lat"].to_numpy(), t["lon"].to_numpy())]
        near = np.minimum(haversine_nm(t["lat"], t["lon"], ev["lat"], ev["lon"]),
                          haversine_nm(t["lat"], t["lon"], d["reappear_lat"], d["reappear_lon"]))
        return list(t.loc[near <= cfg["radius_nm"], "masked_id"].value_counts().index[:5])

    def timeline(self, ev: dict, scored: dict, vt: pd.DataFrame | None) -> list[dict]:
        tl = []
        d = ev.get("details", {}) or {}
        if vt is not None:
            before = vt[vt["ts"].between(ev["start_ts"] - pd.Timedelta(hours=1), ev["start_ts"])]
            if len(before):
                first = before.iloc[0]
                tl.append({"ts": first.ts.isoformat(), "level": "info",
                           "text": f"감시 구간 진입, {0 if pd.isna(first.sog) else first.sog:.0f}kn 운항"})
        if ev["type"] == "dark":
            if d.get("max_sog_before", 0) - d.get("sog_before", 0) >= 5 and vt is not None:
                w = vt[vt["ts"].between(ev["start_ts"] - pd.Timedelta(minutes=30), ev["start_ts"])]
                slow = w[w["sog"] <= d["sog_before"] + 1]
                ts = slow["ts"].iloc[0] if len(slow) else ev["start_ts"]
                tl.append({"ts": ts.isoformat(), "level": "warn",
                           "text": f"급감속 {d['max_sog_before']:.0f}→{d['sog_before']:.0f}kn"})
            tl.append({"ts": ev["start_ts"].isoformat(), "level": "danger", "text": "AIS 신호 소실"})
            tl.append({"ts": ev["end_ts"].isoformat(), "level": "danger",
                       "text": f"재수신 · 예측 대비 {d.get('pred_error_nm', 0):.1f}NM 이탈"})
        else:
            names = {"rendezvous": "접선 시작", "deviation": "항로 이탈 시작", "loitering": "배회 시작",
                     "static_mismatch": "정적정보 불일치 확인"}
            tl.append({"ts": ev["start_ts"].isoformat(), "level": "warn", "text": names[ev["type"]]})
            if ev["type"] != "static_mismatch":
                tl.append({"ts": ev["end_ts"].isoformat(), "level": "warn", "text": names[ev["type"]].replace("시작", "종료")})
        tl.append({"ts": (ev["end_ts"] + pd.Timedelta(minutes=1)).isoformat(),
                   "level": "danger" if scored["alert"] else "info",
                   "text": f"위험도 {scored['risk']} " + ("경보 발령 → 관제사·모바일 전송" if scored["alert"] else "참고 이벤트 기록")})
        return tl

    def context_for_summary(self, ev: dict, detail: dict) -> dict:
        th = self.th
        local_h = (ev["start_ts"] + pd.Timedelta(hours=th["utc_offset_hours"])).hour
        n0, n1 = th["night_hours"]
        night = local_h >= n0 or local_h < n1
        same = detail["history"]["by_type"].get(ev["type"], 0) - 1
        return {"nearby": detail.get("nearby_slow", []), "night": night,
                "history": {"days": th["history_note_days"], "same_type": max(0, same)}}

    def build_alert(self, ev: dict, tracks, tracks_by_vessel, events_by_vessel, vessels, events_all) -> dict:
        scored = self.score_event(ev, tracks_by_vessel, events_by_vessel)
        detail = self.detail(ev, scored, tracks, tracks_by_vessel, vessels, events_all)
        ctx = self.context_for_summary(ev, detail)
        detail["night"] = ctx["night"]
        summary = summarize(ev, scored["risk"], scored["level"], scored["shap"], ctx)
        return {"risk": scored["risk"], "level": scored["level"], "alert": bool(scored["alert"]),
                "probability": scored["probability"], "method": scored["method"], "shap": scored["shap"],
                "summary": summary, "details": detail}
