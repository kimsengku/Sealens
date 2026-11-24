import pandas as pd

from app.scoring.labels import country, feature_text, level_of
from app.scoring.summary import _josa, summarize

LEVELS = {"very_high": 85, "high": 70, "caution": 50}
T0 = pd.Timestamp("2023-01-01 13:02", tz="UTC")


def test_level_boundaries():
    assert [level_of(r, LEVELS) for r in (92, 85, 84, 70, 50, 49)] == \
        ["very_high", "very_high", "high", "high", "caution", "low"]


def test_country_and_feature_text():
    assert country("351") == "파나마 (편의치적)"
    assert country("440") == "대한민국"
    assert country("999") == "기타"
    assert feature_text("max_gap_min", 47.0) == "47.0분"
    assert feature_text("ecdf_tae", 0.57) == "57%"
    assert feature_text("rule_dark", 0.77) == "77점"


def test_josa_by_final_consonant():
    assert _josa("C-0217", ("은", "는")) == "C-0217은"   # 7(칠) 받침
    assert _josa("T-0553", ("이", "가")) == "T-0553이"   # 3(삼) 받침
    assert _josa("P-0002", ("은", "는")) == "P-0002는"   # 2(이) 받침 없음


def test_dark_summary_matches_mockup_style():
    ev = {"type": "dark", "vessels": ["C-0217"], "duration_min": 47, "reasons": [],
          "details": {"coverage": "good", "gap_min": 47, "max_sog_before": 12, "sog_before": 3,
                      "pred_error_nm": 6.1, "pred_method": "dead_reckoning"}}
    shap = [{"label": "신호 소실 규칙 점수", "value_text": "90점"}, {"label": "최장 신호 공백", "value_text": "47.0분"}]
    text = summarize(ev, 92, "very_high", shap, {"nearby": ["T-0553"], "night": False,
                                                 "history": {"days": 7, "same_type": 3}})
    for part in ("C-0217은 수신 상태가 양호한 해역에서", "12→3kn 감속 직후 47분간", "6.1NM", "의도적 신호 차단 가능성이 높습니다",
                 "저속 선박 T-0553이 확인", "같은 유형 이력이 3회", "종합 위험도 92점(매우 높음)"):
        assert part in text, part


def test_rendezvous_and_static_summary():
    rv = {"type": "rendezvous", "vessels": ["F-1180", "T-0553"], "duration_min": 72, "reasons": [],
          "details": {"min_distance_m": 280, "mean_sog_a": 0.8, "mean_sog_b": 1.1}}
    t = summarize(rv, 85, "very_high", [], {"nearby": [], "night": True, "history": {}})
    assert "F-1180과 T-0553이" in t and "72분간" in t and "어선-유조선 조합" in t and "야간" in t
    st = {"type": "static_mismatch", "vessels": ["M-0310"], "duration_min": 0, "details": {},
          "reasons": ["화물선으로 신고했으나 길이 22m"]}
    assert "M-0310: 화물선으로 신고했으나 길이 22m." in summarize(st, 50, "caution", [], {})
