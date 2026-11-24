"""자동 요약 보고 (템플릿 기반 한국어 문장). 수치는 이벤트·SHAP 결과에서만 가져온다."""
from __future__ import annotations

from .labels import GROUP_NAMES, LEVEL_NAMES


def _josa(word: str, pair: tuple[str, str]) -> str:
    """받침 유무로 조사 선택 (이/가, 은/는, 과/와). 숫자·영문은 끝 발음 근사."""
    last = word[-1]
    if "가" <= last <= "힣":
        has = (ord(last) - 0xAC00) % 28 != 0
    else:
        has = last in "013678LMNlmn"
    return word + (pair[0] if has else pair[1])


def summarize(event: dict, risk: int, level: str, shap_top: list[dict], context: dict) -> str:
    """event: Phase 4 이벤트(dict), context: nearby(list), night(bool), history(dict), vessel(dict)."""
    t, d = event["type"], event.get("details", {}) or {}
    vs = event["vessels"]
    v = vs[0]
    parts: list[str] = []
    if t == "dark":
        cov = {"good": "수신 상태가 양호한", "poor": "수신 상태가 불량한", "unknown": "수신 상태를 판단하기 어려운"}[d.get("coverage", "unknown")]
        decel = ""
        if d.get("max_sog_before", 0) - d.get("sog_before", 0) >= 5:
            decel = f"{d['max_sog_before']:.0f}→{d['sog_before']:.0f}kn 감속 직후 "
        method = "AI(LSTM)" if d.get("pred_method") == "lstm" else "등속"
        parts.append(f"{_josa(v, ('은', '는'))} {cov} 해역에서 {decel}{d.get('gap_min', 0):.0f}분간 AIS가 끊겼고, "
                     f"재수신 위치가 {method} 예측 위치와 {d.get('pred_error_nm', 0):.1f}NM 달랐습니다.")
        if risk >= 70:
            parts.append("의도적 신호 차단 가능성이 높습니다." if d.get("coverage") == "good"
                         else "의도적 신호 차단 가능성이 있습니다.")
        elif d.get("coverage") == "poor":
            parts.append("수신 음영에 의한 자연 소실 가능성도 있습니다.")
        if context.get("nearby"):
            ids = ", ".join(context["nearby"][:3])
            parts.append(f"공백 구간 인근에 저속 선박 {_josa(ids, ('이', '가'))} 확인되어 해상 접선 가능성도 함께 검토가 필요합니다.")
    elif t == "rendezvous":
        a, b = vs[0], vs[1]
        parts.append(f"{_josa(a, ('과', '와'))} {_josa(b, ('이', '가'))} 항만·정박지 밖 해상에서 최소 {d.get('min_distance_m', 0):.0f}m까지 "
                     f"접근해 {event['duration_min']:.0f}분간 저속(평균 {d.get('mean_sog_a', 0):.1f}·{d.get('mean_sog_b', 0):.1f}kn)으로 머물렀습니다.")
        ga, gb = a[0], b[0]
        if ga != gb:
            parts.append(f"{GROUP_NAMES.get(ga, ga)}-{GROUP_NAMES.get(gb, gb)} 조합으로 환적 가능성 확인이 필요합니다.")
    elif t == "deviation":
        parts.append(f"{_josa(v, ('이', '가'))} 학습된 정상 항로 대비 최대 {d.get('max_deviation_nm', 0):.1f}NM"
                     f"(차선 폭의 {d.get('max_width_ratio', 0):.1f}배) 벗어난 상태로 {event['duration_min']:.0f}분간 운항했습니다.")
    elif t == "loitering":
        dur = event["duration_min"]
        parts.append(f"{_josa(v, ('이', '가'))} 항만·정박지 밖 약 {d.get('extent_nm', 0) / 2:.1f}NM 반경 안에서 "
                     f"{int(dur // 60)}시간 {int(dur % 60)}분 동안 저속(중앙값 {d.get('median_sog', 0):.1f}kn)으로 선회했습니다.")
    else:
        parts.append(f"{v}: " + " / ".join(event.get("reasons", [])) + ".")

    if context.get("night"):
        parts.append("야간 시간대에 발생했습니다.")
    hist = context.get("history") or {}
    if hist.get("same_type", 0) > 0:
        parts.append(f"같은 선박의 최근 {hist['days']}일 같은 유형 이력이 {hist['same_type']}회 더 있습니다.")
    if shap_top:
        top = ", ".join(f"{x['label']}({x['value_text']})" for x in shap_top[:2])
        parts.append(f"AI 판단의 주요 근거는 {top}입니다.")
    parts.append(f"종합 위험도 {risk}점({LEVEL_NAMES[level]}).")
    return " ".join(parts)
