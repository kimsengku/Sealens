# 실측 결과

모든 수치는 스크립트 실행값만 기록한다. 원본 값은 `metrics.json`.

| Phase | 항목 | 값 | 측정 스크립트 | 측정일 |
|---|---|---|---|---|

<!-- phase2_noaa:start -->
## Phase 2 · NOAA AIS 데이터 파이프라인
측정: `python -m ml.data.ingest` · 원본: AIS_2023_01_01.zip, AIS_2023_01_02.zip · 해역: US West - LA/Long Beach approaches

| 항목 | 값 |
|---|---|
| 원본 전체 행 수 | 16,018,075 |
| 해역 내 행 수 | 630,030 |
| 해역 내 선박 수(정제 전) | 788 |
| 최종 행 수 | 628,611 |
| 최종 선박 수 | 751 |
| 항해(trip) 수 | 834 |
| 기간(UTC) | 2023-01-01 00:00:00+00:00 ~ 2023-01-02 23:59:59+00:00 |
| 보고 간격 중앙값 / 90% | 179초 / 356초 |
| 처리 시간 | 39.7초 |

제거 내역

| 규칙 | 제거 행 수 |
|---|---|
| removed_invalid_mmsi | 173 |
| removed_invalid_position | 0 |
| removed_sog_over_max | 2 |
| removed_duplicates | 28 |
| removed_position_spikes | 1,022 |
| removed_short_trip_points | 194 |

선종 그룹별 선박 수

| 그룹 | 선박 수 |
|---|---|
| 요트·레저 | 475 |
| 여객선 | 71 |
| 화물선 | 58 |
| 기타·미상 | 49 |
| 예인·작업선 | 49 |
| 유조선 | 25 |
| 어선 | 24 |

결측률(정규화 후): sog 0.1%, cog 23.2%, heading 67.6%, vessel_type 0.0%, status 51.3%, length 12.6%, width 23.5%, draft 72.7%

샘플 `data/sample/noaa_sample.parquet`: 2,870행, 선박 13척, 78KB
<!-- phase2_noaa:end -->
