# 설비 불량률 산정 기준 v2.0

요약: POL-QA-001 v2.0은 2026-09-01부터 유효한 공식 불량률 산정 기준이다. (출처: policies/quality_metric_v2.md)

## 내용
- 문서 ID는 POL-QA-001이고 소유 부서는 품질관리부이며, 버전은 2.0, 시행일은 2026-09-01, 상태는 유효다. (출처: policies/quality_metric_v2.md)
- 이 기준은 설비별 품질 수준을 같은 기준으로 비교하기 위한 공식 불량률 산정 방법을 정하며, 경영 보고와 설비 평가에는 공식 불량률만 사용한다. (출처: policies/quality_metric_v2.md)
- 공식 불량률은 유효한 최초 검사 중 불합격 건수 / 유효한 최초 검사 건수다. 같은 LOT의 재검사는 분자와 분모에서 제외하고, 측정기 교정 기한 만료 등으로 무효 처리된 검사도 제외한다. (출처: policies/quality_metric_v2.md)
- 검사 기록을 생산 LOT 번호로 MES 생산 실적과 연결하여 설비를 판별한다. 월간 유효 최초 검사 건수가 5건 미만인 설비는 해당 월 순위에서 제외한다. (출처: policies/quality_metric_v2.md)
- v1.0은 2026-01-01 시행되어 재검사를 포함해 산정했으며, 2026-09-01 시행된 v2.0이 이를 대체했다. v2.0은 재검사와 무효 검사를 제외하여 재검사 반복으로 불량률이 부풀려지는 문제를 개선했다. (출처: policies/quality_metric_v2.md, policies/quality_metric_v1.md)
- 현장 불량률은 현장 집계 불량 수량 / 생산 수량으로 산정하는 공정 관리용 참고 지표이며 공식 불량률이 아니다. (출처: policies/quality_metric_v2.md)

## 관련 페이지
- [[sources/policies__quality_metric_v1.md]]
- [[entities/품질관리부.md]]
- [[concepts/불량률-산정-기준.md]]
- [[concepts/공식-불량률.md]]
- [[concepts/현장-불량률.md]]
- [[concepts/LOT.md]]
- [[concepts/최초-검사.md]]
- [[concepts/재검사.md]]
- [[concepts/무효-검사.md]]
