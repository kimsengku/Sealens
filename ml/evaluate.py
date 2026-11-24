"""Phase 5 평가: 합성 이상 주입 → 규칙·AI 모델·하이브리드의 Precision/Recall/F1, LSTM ADE/FDE.

실행: python -m ml.evaluate --out docs/results/metrics.json
- 날짜 분할: 1~4일 학습, 5일 검증(임계값·결합 가중치), 6~7일 시험. 항로·커버리지·정박지도 학습 날짜로만 다시 만든다.
- 평가 단위: 2시간 윈도우. 주입 구간과 20분 이상 겹치면 이상(1), 조금만 겹치면 평가 제외, 나머지는 정상(0).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))  # app.rules
CONFIG = yaml.safe_load((ROOT / "ml" / "config.yaml").read_text(encoding="utf-8"))
MODELS = ROOT / "ml" / "artifacts" / "models"
RULE_TYPES = ["dark", "rendezvous", "deviation", "loitering"]  # 합성 주입 대상 (정적정보 불일치는 제외)


def log(*a):
    print(*a, flush=True)


# ---------- 학습 날짜 기준 컨텍스트 ----------
def build_context(train: pd.DataFrame):
    from app.rules import Context
    from ml.anchorage import AnchorageMap, build_zones
    from ml.coverage import CoverageMap, build_coverage
    from ml.geo import LocalFrame
    from ml.routes import RouteModel, fit_routes, prepare_points

    bbox = CONFIG["noaa"]["bbox"]
    rcfg, ccfg, acfg = CONFIG["routes"], CONFIG["coverage"], CONFIG["anchorage"]
    frame = LocalFrame.from_bbox(bbox)
    routes, _ = fit_routes(prepare_points(train, rcfg), frame, rcfg)
    rm = RouteModel(routes, frame, rcfg["max_heading_diff_deg"])
    cov = CoverageMap(build_coverage(train, bbox, ccfg), bbox, ccfg["cell_deg"])
    am = AnchorageMap(build_zones(train, bbox, acfg), bbox, acfg["cell_deg"])
    return Context(bbox=bbox, route_model=rm, coverage=cov, anchorage=am), len(routes)


def sequences(tracks, mcfg, ctx, with_dev=True):
    from ml import features
    from ml.routes import group_of
    t = tracks[tracks["masked_id"].str[0].isin(mcfg["groups"])]
    dev = None
    if with_dev:
        def dev(la, lo, c, p):
            return ctx.route_model.deviation(la, lo, c, group_of(p))["deviation_nm"].to_numpy()
    return features.step_features(features.resample(t, mcfg["step_min"]), mcfg["step_min"], dev, ctx.anchorage.contains)


def windows(s, mcfg):
    from ml import features
    return features.make_windows(s, mcfg["window_steps"], mcfg["stride_steps"], mcfg["min_observed_ratio"],
                                 mcfg["step_min"], mcfg.get("max_anchorage_ratio", 1.0))


# ---------- 규칙 점수 → 윈도우 ----------
def rule_window_scores(tracks, ctx, meta) -> tuple[np.ndarray, pd.DataFrame]:
    """윈도우별 규칙 유형별 최고 점수 (N, 4). 윈도우와 시간이 겹치는 같은 선박의 이벤트."""
    from app.rules import detect_all
    ev = detect_all(tracks, ctx, only=RULE_TYPES)
    score = np.zeros((len(meta), len(RULE_TYPES)))
    by_vessel = {v: g for v, g in meta.groupby("masked_id")}
    pos = {v: i for i, v in enumerate(meta.index)}
    for e in ev.itertuples():
        j = RULE_TYPES.index(e.type)
        for v in e.vessels:
            w = by_vessel.get(v)
            if w is None:
                continue
            hit = [pos[i] for i in w.index[(w["start_ts"] < e.end_ts) & (w["end_ts"] > e.start_ts)]]
            score[hit, j] = np.maximum(score[hit, j], e.score)
    return score, ev


# ---------- 지표 ----------
def ecdf(ref: np.ndarray):
    ref = np.sort(ref)
    return lambda x: np.searchsorted(ref, x, side="right") / len(ref)


def best_threshold(y, s):
    from sklearn.metrics import precision_recall_curve
    p, r, t = precision_recall_curve(y, s)
    f = 2 * p * r / np.maximum(p + r, 1e-12)
    i = int(np.nanargmax(f[:-1])) if len(t) else 0
    return float(t[i]) if len(t) else 0.5


def prf(y, pred):
    tp = int(((pred == 1) & (y == 1)).sum())
    fp = int(((pred == 1) & (y == 0)).sum())
    fn = int(((pred == 0) & (y == 1)).sum())
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4), "tp": tp, "fp": fp, "fn": fn}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "results" / "metrics.json"))
    ap.add_argument("--epochs-scale", type=float, default=1.0, help="빠른 확인용으로 학습 epoch 축소")
    ap.add_argument("--seed", type=int, default=None, help="재현성 확인용 시드 (결과는 phase5_seed_<n>에 기록)")
    args = ap.parse_args()

    import joblib
    import torch
    from sklearn.ensemble import IsolationForest
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import average_precision_score

    from ml import synth
    from ml.models import tae as tae_mod
    from ml.models import traj_lstm as lstm_mod
    from ml.report import update_metrics, update_results_section

    t_all = time.time()
    mcfg = dict(CONFIG["ml"])
    if args.seed is not None:
        mcfg["seed"] = args.seed
    rng = np.random.default_rng(mcfg["seed"])
    torch.manual_seed(mcfg["seed"])
    device = "cuda" if torch.cuda.is_available() else "cpu"
    log(f"장치: {device}")

    tracks = pd.read_parquet(ROOT / "data" / "processed" / "noaa_tracks.parquet")
    day = tracks["ts"].dt.normalize()
    days = sorted(day.unique())
    sp = mcfg["split"]
    tr_days, va_days, te_days = days[:sp["train_days"]], days[sp["train_days"]:sp["train_days"] + sp["val_days"]], days[-sp["test_days"]:]
    train, val, test = tracks[day.isin(tr_days)], tracks[day.isin(va_days)], tracks[day.isin(te_days)]
    log(f"분할: 학습 {len(tr_days)}일 {len(train):,}행 / 검증 {len(va_days)}일 / 시험 {len(te_days)}일")

    ctx, n_routes = build_context(train)
    log(f"학습 날짜 기준 항로 {n_routes}개")

    # 합성 이상 주입 → 윈도우·라벨·규칙 점수 (라운드마다 따로 처리: 같은 선박 복사본끼리 섞이지 않게)
    from ml.features import Windows
    scfg = mcfg["synth"]

    def prepare(base, n_per_type, rounds, offset):
        Ws, ys_, ks, rs, labs, n_ev = [], [], [], [], [], 0
        for r in range(rounds):
            inj, lab = synth.build_synthetic(base, n_per_type, scfg, rng, mcfg["groups"], ctx.anchorage.contains,
                                             trip_offset=offset + r * 1_000_000)
            W = windows(sequences(inj, mcfg, ctx), mcfg)
            y, k = synth.label_windows(W.meta, lab)
            rmat, ev = rule_window_scores(inj, ctx, W.meta)
            Ws.append(W); ys_.append(y.to_numpy()); ks.append(k.to_numpy()); rs.append(rmat)
            labs.append(lab.assign(round=r)); n_ev += len(ev)
        W = Windows(np.concatenate([w.X for w in Ws]), pd.concat([w.meta for w in Ws], ignore_index=True),
                    pd.concat([w.agg for w in Ws], ignore_index=True))
        return W, pd.Series(np.concatenate(ys_)), pd.Series(np.concatenate(ks)), np.concatenate(rs), \
            pd.concat(labs, ignore_index=True), n_ev

    t = time.time()
    s_tr = sequences(train, mcfg, ctx)
    W_tr = windows(s_tr, mcfg)
    W_va, y_va, k_va, rmat_va, val_lab, n_ev_va = prepare(val, scfg["per_type_val"], scfg["val_rounds"], 20_000_000)
    W_te, y_te, k_te, rmat_te, test_lab, n_ev_te = prepare(test, scfg["per_type_test"], 1, 40_000_000)
    W_trs, y_trs, _, rmat_trs, tr_lab, _ = prepare(train, scfg["per_type_train"], scfg["train_rounds"], 60_000_000)
    n_tr_lab = tr_lab["type"].value_counts().to_dict()
    log(f"주입: 학습 {n_tr_lab} / 검증 {val_lab['type'].value_counts().to_dict()} / 시험 {test_lab['type'].value_counts().to_dict()}")
    log(f"윈도우: 학습(정상) {len(W_tr.X):,} / 학습(주입) {len(W_trs.X):,} / 검증 {len(W_va.X):,} (이상 {(y_va == 1).sum()}) / "
        f"시험 {len(W_te.X):,} (이상 {(y_te == 1).sum()}) · 규칙 이벤트 검증 {n_ev_va} 시험 {n_ev_te} · {time.time() - t:.0f}초")

    # ---- 1) LSTM 항적 예측 ----
    lc = mcfg["lstm"]
    st = mcfg["step_min"]
    Xl, Yl, _ = lstm_mod.make_samples(s_tr, lc["in_steps"], lc["out_steps"], stride=lc.get("train_stride", 3), step_min=st)
    s_te_clean = sequences(test, mcfg, ctx, with_dev=False)
    Xt, Yt, last_t = lstm_mod.make_samples(s_te_clean, lc["in_steps"], lc["out_steps"], step_min=st)
    Xr, Yr, last_r = lstm_mod.make_samples(s_te_clean, lc["in_steps"], lc["rollout_steps"], step_min=st)
    log(f"LSTM 표본: 학습 {len(Xl):,} / 시험 {len(Xt):,} (장기 {len(Xr):,})")
    t = time.time()
    lstm = lstm_mod.TrajLSTM(lc["hidden"], lc["layers"], lc["out_steps"], st)
    lstm_mod.train(lstm, Xl, Yl, max(1, int(lc["epochs"] * args.epochs_scale)), lc["batch"], lc["lr"], device, log)
    lstm_train_sec = time.time() - t
    ade, fde = lstm_mod.ade_fde(lstm_mod.predict(lstm, Xt, device), Yt)
    ade_dr, fde_dr = lstm_mod.ade_fde(lstm_mod.dead_reckoning(last_t, lc["out_steps"], st), Yt)
    ade_l, fde_l = lstm_mod.ade_fde(lstm_mod.predict(lstm, Xr, device, lc["rollout_steps"]), Yr)
    ade_l_dr, fde_l_dr = lstm_mod.ade_fde(lstm_mod.dead_reckoning(last_r, lc["rollout_steps"], st), Yr)
    log(f"LSTM {lc['out_steps'] * st}분 ADE {ade:.3f} FDE {fde:.3f} NM (등속 {ade_dr:.3f}/{fde_dr:.3f}) · "
        f"{lc['rollout_steps'] * st}분 FDE {fde_l:.3f} (등속 {fde_l_dr:.3f})")

    # ---- 2) Transformer AutoEncoder ----
    tc = mcfg["tae"]
    t = time.time()
    tae = tae_mod.TransformerAE(W_tr.X.shape[2], W_tr.X.shape[1], tc["d_model"], tc["heads"], tc["layers"], tc["latent"])
    tae_mod.train(tae, W_tr.X, max(1, int(tc["epochs"] * args.epochs_scale)), tc["batch"], tc["lr"], device, log)
    tae_train_sec = time.time() - t
    tae_tr, _ = tae_mod.score(tae, W_tr.X, device)
    tae_va, _ = tae_mod.score(tae, W_va.X, device)
    tae_te, _ = tae_mod.score(tae, W_te.X, device)

    # ---- 3) Isolation Forest ----
    iforest = IsolationForest(n_estimators=mcfg["iforest"]["n_estimators"], random_state=mcfg["seed"], n_jobs=-1)
    iforest.fit(W_tr.agg.to_numpy())
    if_tr, if_va, if_te = (-iforest.score_samples(W.agg.to_numpy()) for W in (W_tr, W_va, W_te))

    # ---- 4) 규칙 (prepare에서 계산) ----
    rule_va, rule_te = rmat_va.max(axis=1), rmat_te.max(axis=1)

    # ---- 점수 결합 ----
    e_tae, e_if = ecdf(tae_tr), ecdf(if_tr)

    def feats(rule, tae_s, if_s):
        return np.column_stack([rule / 100, (rule > 0).astype(float), e_tae(tae_s), e_if(if_s)])

    F_va, F_te = feats(rule_va, tae_va, if_va), feats(rule_te, tae_te, if_te)

    # ---- 5) 지도학습 결합(GBM): 학습 날짜 합성 주입으로 학습 ----
    from sklearn.ensemble import HistGradientBoostingClassifier
    t = time.time()

    def sup_feats(W, rmat, tae_s, if_s):
        return np.column_stack([W.agg.to_numpy(), rmat / 100, e_tae(tae_s), e_if(if_s)])

    tae_trs, _ = tae_mod.score(tae, W_trs.X, device)
    if_trs = -iforest.score_samples(W_trs.agg.to_numpy())
    keep = y_trs.to_numpy() >= 0
    Xs, ys = sup_feats(W_trs, rmat_trs, tae_trs, if_trs)[keep], y_trs.to_numpy()[keep]
    gc = mcfg["gbm"]
    gbm = HistGradientBoostingClassifier(max_iter=gc["max_iter"], learning_rate=gc["learning_rate"],
                                         max_leaf_nodes=gc["max_leaf_nodes"], class_weight="balanced",
                                         random_state=mcfg["seed"]).fit(Xs, ys)
    G_va, G_te = sup_feats(W_va, rmat_va, tae_va, if_va), sup_feats(W_te, rmat_te, tae_te, if_te)
    log(f"GBM 학습: 윈도우 {len(ys):,} (이상 {int(ys.sum())}) · {time.time() - t:.0f}초")
    sup_cols = list(W_tr.agg.columns) + [f"rule_{k}" for k in RULE_TYPES] + ["ecdf_tae", "ecdf_if"]
    m_va, m_te = y_va.to_numpy() >= 0, y_te.to_numpy() >= 0
    yv, yt = y_va.to_numpy()[m_va], y_te.to_numpy()[m_te]
    lr = LogisticRegression(class_weight="balanced", max_iter=1000).fit(F_va[m_va], yv)

    methods = {
        "rules": (F_va[:, 0], F_te[:, 0]),
        "transformer_ae": (F_va[:, 2], F_te[:, 2]),
        "isolation_forest": (F_va[:, 3], F_te[:, 3]),
        "ai_mean(TAE+IF)": ((F_va[:, 2] + F_va[:, 3]) / 2, (F_te[:, 2] + F_te[:, 3]) / 2),
        "hybrid_max(rules,AI)": (np.maximum(F_va[:, 0], (F_va[:, 2] + F_va[:, 3]) / 2),
                                 np.maximum(F_te[:, 0], (F_te[:, 2] + F_te[:, 3]) / 2)),
        "hybrid_lr(stacked)": (lr.predict_proba(F_va)[:, 1], lr.predict_proba(F_te)[:, 1]),
        "hybrid_gbm(supervised)": (gbm.predict_proba(G_va)[:, 1], gbm.predict_proba(G_te)[:, 1]),
    }
    results, thresholds = {}, {}
    for name, (sv, sc) in methods.items():
        th = best_threshold(yv, sv[m_va])
        thresholds[name] = th
        r = prf(yt, (sc[m_te] >= th).astype(int))
        r["average_precision"] = round(float(average_precision_score(yt, sc[m_te])), 4)
        r["threshold"] = round(th, 4)
        results[name] = r
        log(f"{name:22s} P {r['precision']:.3f} R {r['recall']:.3f} F1 {r['f1']:.3f} AP {r['average_precision']:.3f}")

    best = max(results, key=lambda k: results[k]["f1"])
    sv, sc = methods[best]
    pred_te = (sc >= thresholds[best]).astype(int)
    per_type = {}
    for kind in RULE_TYPES:
        m = (k_te.to_numpy() == kind) & (y_te.to_numpy() == 1)
        per_type[kind] = {"windows": int(m.sum()), "recall": round(float(pred_te[m].mean()), 4) if m.any() else None,
                          "rules_recall": round(float((rule_te[m] > 0).mean()), 4) if m.any() else None,
                          "same_type_rule_recall": round(float((rmat_te[m, RULE_TYPES.index(kind)] > 0).mean()), 4) if m.any() else None}
    neg = y_te.to_numpy() == 0
    fp_rate = round(float(pred_te[neg].mean()), 4)

    if args.seed is not None:  # 시드 반복 실험: 요약만 기록하고 모델·본문 결과는 덮어쓰지 않음
        update_metrics(f"phase5_seed_{args.seed}", {"seed": args.seed, "best_method": best,
                                                    "detection": results, "lstm_ade_nm": round(ade, 4),
                                                    "lstm_fde_nm": round(fde, 4), "dr_ade_nm": round(ade_dr, 4),
                                                    "dr_fde_nm": round(fde_dr, 4)})
        log(f"시드 {args.seed}: {best} F1 {results[best]['f1']}")
        return

    # ---- 저장 ----
    MODELS.mkdir(parents=True, exist_ok=True)
    torch.save({"state": lstm.state_dict(), "cfg": lc, "step_min": st}, MODELS / "traj_lstm.pt")
    torch.save({"state": tae.state_dict(), "cfg": tc, "n_feat": W_tr.X.shape[2], "seq_len": W_tr.X.shape[1]}, MODELS / "tae.pt")
    joblib.dump(iforest, MODELS / "iforest.joblib")
    joblib.dump({"model": gbm, "columns": sup_cols}, MODELS / "hybrid_gbm.joblib")
    (MODELS / "scoring.json").write_text(json.dumps({
        "feature_order": ["rule_score/100", "rule_hit", "ecdf_tae", "ecdf_if"],
        "lr_coef": lr.coef_[0].tolist(), "lr_intercept": float(lr.intercept_[0]),
        "thresholds": thresholds, "best_method": best,
        "ecdf_ref_tae": np.quantile(tae_tr, np.linspace(0, 1, 1001)).tolist(),
        "ecdf_ref_if": np.quantile(if_tr, np.linspace(0, 1, 1001)).tolist(),
        "agg_columns": list(W_tr.agg.columns),
    }, ensure_ascii=False, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o)), encoding="utf-8")

    stats = {
        "device": device,
        "split_days": {"train": [str(d.date()) for d in tr_days], "val": [str(d.date()) for d in va_days],
                       "test": [str(d.date()) for d in te_days]},
        "routes_trained_on_train_days": n_routes,
        "injected": {"val": val_lab["type"].value_counts().to_dict(), "test": test_lab["type"].value_counts().to_dict()},
        "val_rounds": scfg["val_rounds"], "val_positive_windows": int((y_va == 1).sum()),
        "windows": {"train": int(len(W_tr.X)), "val": int(len(W_va.X)), "test": int(len(W_te.X)),
                    "test_positive": int((y_te == 1).sum()), "test_negative": int((y_te == 0).sum()),
                    "test_excluded_ambiguous": int((y_te == -1).sum()),
                    "test_positive_rate": round(float((y_te == 1).sum() / max(1, (y_te >= 0).sum())), 4)},
        "lstm": {"train_samples": int(len(Xl)), "test_samples": int(len(Xt)), "horizon_min": lc["out_steps"] * st,
                 "ade_nm": round(ade, 4), "fde_nm": round(fde, 4),
                 "dead_reckoning_ade_nm": round(ade_dr, 4), "dead_reckoning_fde_nm": round(fde_dr, 4),
                 "rollout_horizon_min": lc["rollout_steps"] * st, "rollout_samples": int(len(Xr)),
                 "rollout_ade_nm": round(ade_l, 4), "rollout_fde_nm": round(fde_l, 4),
                 "rollout_dead_reckoning_ade_nm": round(ade_l_dr, 4), "rollout_dead_reckoning_fde_nm": round(fde_l_dr, 4),
                 "train_sec": round(lstm_train_sec, 1)},
        "tae_train_sec": round(tae_train_sec, 1),
        "gbm_train_windows": int(len(ys)), "gbm_train_positive": int(ys.sum()),
        "injected_train": n_tr_lab,
        "detection": results, "best_method": best, "best_per_type": per_type,
        "best_false_positive_rate_on_normal_windows": fp_rate,
        "f1_target": 0.85, "f1_target_met": results[best]["f1"] >= 0.85,
        "elapsed_sec": round(time.time() - t_all, 1),
    }
    update_metrics("phase5_evaluation", stats)
    write_results(stats)
    log(f"완료: 최고 {best} F1 {results[best]['f1']} · {stats['elapsed_sec']}초")


def write_results(s: dict) -> None:
    from ml.report import update_results_section
    L, w = s["lstm"], s["windows"]
    rows = "\n".join(f"| {k} | {v['precision']:.3f} | {v['recall']:.3f} | **{v['f1']:.3f}** | {v['average_precision']:.3f} | "
                     f"{v['tp']} / {v['fp']} / {v['fn']} |" for k, v in s["detection"].items())
    names = {"dark": "신호 소실", "rendezvous": "접선", "deviation": "항로 이탈", "loitering": "배회"}
    pt = "\n".join(f"| {names[k]} | {v['windows']} | {v['recall']:.3f} | {v['rules_recall']:.3f} | {v['same_type_rule_recall']:.3f} |"
                   for k, v in s["best_per_type"].items() if v["windows"])
    md = f"""
## Phase 5 · AI 모델 + 합성 이상 평가
측정: `python -m ml.evaluate --out docs/results/metrics.json` · 장치 {s['device']} · 처리 {s['elapsed_sec']}초
분할: 학습 {', '.join(s['split_days']['train'])} / 검증 {', '.join(s['split_days']['val'])} / 시험 {', '.join(s['split_days']['test'])}
(항로·커버리지·정박지도 학습 날짜만으로 다시 학습: 항로 {s['routes_trained_on_train_days']}개)

### LSTM 항적 예측 (시험 기간 실제 항적)
| 예측 구간 | 표본 | LSTM ADE / FDE (NM) | 등속 예측 ADE / FDE (NM) |
|---|---|---|---|
| {L['horizon_min']}분 | {L['test_samples']:,} | {L['ade_nm']:.3f} / {L['fde_nm']:.3f} | {L['dead_reckoning_ade_nm']:.3f} / {L['dead_reckoning_fde_nm']:.3f} |
| {L['rollout_horizon_min']}분(자기회귀) | {L['rollout_samples']:,} | {L['rollout_ade_nm']:.3f} / {L['rollout_fde_nm']:.3f} | {L['rollout_dead_reckoning_ade_nm']:.3f} / {L['rollout_dead_reckoning_fde_nm']:.3f} |

### 이상 탐지 (시험 윈도우: 이상 {w['test_positive']:,} / 정상 {w['test_negative']:,}, 이상 비율 {w['test_positive_rate']:.1%}, 애매 {w['test_excluded_ambiguous']} 제외)
임계값은 검증 날짜에서 F1 최대가 되도록 정하고 시험 날짜에 그대로 적용

| 방법 | Precision | Recall | F1 | AP | TP / FP / FN |
|---|---|---|---|---|---|
{rows}

최고: **{s['best_method']}** (목표 F1 ≥ 0.85 {'달성' if s['f1_target_met'] else '미달'}) · 정상 윈도우 오탐률 {s['best_false_positive_rate_on_normal_windows']:.1%}

| 주입 유형 | 이상 윈도우 | 최고 방법 Recall | 규칙(아무 유형) Recall | 같은 유형 규칙 Recall |
|---|---|---|---|---|
{pt}

- 정상 윈도우에도 실제 이상이 섞여 있을 수 있어(라벨 없음) Precision은 보수적인 값이다
- 주입 수: 학습 {s['injected_train']} (2회) / 검증 {s['injected']['val']} ({s['val_rounds']}회, 이상 윈도우 {s['val_positive_windows']}) / 시험 {s['injected']['test']} (접선은 상대 선박 포함)
- hybrid_gbm: 학습 날짜에 합성 이상을 넣은 윈도우 {s['gbm_train_windows']:,}개(이상 {s['gbm_train_positive']})로 학습한 Gradient Boosting. 입력 = 윈도우 요약 특징 + 규칙 유형별 점수 + TAE·IF 이상 점수
"""
    update_results_section("phase5_evaluation", md)


if __name__ == "__main__":
    main()
