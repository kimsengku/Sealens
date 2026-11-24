"""화면·보고서용 한글 표기."""

FEATURE_LABELS = {
    "sog_mean": "평균 속력", "sog_std": "속력 변동", "sog_min": "최저 속력", "sog_max": "최고 속력",
    "turn_mean": "평균 침로 변화", "turn_max": "최대 침로 변화", "dsog_absmax": "급가속·급감속",
    "missing_ratio": "신호 공백 비율", "max_gap_min": "최장 신호 공백", "dev_mean": "평균 항로 편차",
    "dev_max": "최대 항로 편차", "straightness": "직진성", "extent_nm": "활동 범위", "path_nm": "이동 거리",
    "anch_ratio": "정박지 체류 비율", "speed_jump": "위치 급변 속도",
    "rule_dark": "신호 소실 규칙 점수", "rule_rendezvous": "접선 규칙 점수", "rule_deviation": "항로 이탈 규칙 점수",
    "rule_loitering": "배회 규칙 점수", "ecdf_tae": "딥러닝 재구성 오차(TAE)", "ecdf_if": "Isolation Forest 이상도",
}
FEATURE_UNITS = {
    "sog_mean": "kn", "sog_std": "kn", "sog_min": "kn", "sog_max": "kn", "turn_mean": "°", "turn_max": "°",
    "dsog_absmax": "kn", "max_gap_min": "분", "dev_mean": "NM", "dev_max": "NM", "extent_nm": "NM", "path_nm": "NM",
    "speed_jump": "kn",
}
PERCENT_FEATURES = {"missing_ratio", "anch_ratio", "ecdf_tae", "ecdf_if"}

LEVEL_NAMES = {"very_high": "매우 높음", "high": "높음", "caution": "주의", "low": "낮음"}
GROUP_NAMES = {"F": "어선", "G": "예인·작업선", "Y": "요트·레저", "P": "여객선", "C": "화물선", "T": "유조선", "X": "기타·미상"}
GROUP_NAMES_EN = {"F": "Fishing", "G": "Tug/Service", "Y": "Pleasure", "P": "Passenger", "C": "Cargo", "T": "Tanker",
                  "X": "Other"}

# MMSI 앞 3자리(MID) → 국적. 자주 보이는 것만 (나머지는 '기타')
MID_COUNTRY = {
    **{str(m): "미국" for m in (303, 338, 366, 367, 368, 369)}, "316": "캐나다", "345": "멕시코",
    **{str(m): "파나마 (편의치적)" for m in (351, 352, 353, 354, 355, 356, 357, 370, 371, 372, 373, 374)},
    "636": "라이베리아 (편의치적)", "637": "라이베리아 (편의치적)", "538": "마셜제도 (편의치적)",
    "311": "바하마 (편의치적)", "308": "바하마 (편의치적)", "309": "바하마 (편의치적)",
    **{str(m): "몰타 (편의치적)" for m in (215, 229, 248, 249, 256)}, **{str(m): "키프로스" for m in (209, 210, 212)},
    "477": "홍콩", **{str(m): "중국" for m in (412, 413, 414)}, "440": "대한민국", "441": "대한민국",
    "431": "일본", "432": "일본", **{str(m): "싱가포르" for m in (563, 564, 565, 566)},
    "240": "그리스", "241": "그리스", "235": "영국", "232": "영국", "244": "네덜란드", "245": "네덜란드",
    "211": "독일", "218": "독일", "219": "덴마크", "220": "덴마크", "257": "노르웨이", "258": "노르웨이", "259": "노르웨이",
}


def country(mid: str | None) -> str:
    return MID_COUNTRY.get(str(mid), "기타") if mid else "미상"


def level_of(risk: int, levels: dict) -> str:
    if risk >= levels["very_high"]:
        return "very_high"
    if risk >= levels["high"]:
        return "high"
    if risk >= levels["caution"]:
        return "caution"
    return "low"


def feature_text(key: str, value: float) -> str:
    if key in PERCENT_FEATURES:
        return f"{value * 100:.0f}%"
    if key.startswith("rule_"):
        return f"{value * 100:.0f}점"
    if key == "straightness":
        return f"{value:.2f}"
    return f"{value:.1f}{FEATURE_UNITS.get(key, '')}"
