# 설비 불량률 산정 기준 v1.0 원천 요약

요약: POL-QA-001 v1.0은 2026-01-01부터 2026-08-31까지 적용된 설비 불량률 산정 기준이며 v2.0으로 대체되어 폐지되었다. (출처: policies/quality_metric_v1.md)

## 내용
- 문서 ID는 POL-QA-001, 소유 부서는 품질관리부, 버전은 1.0, 시행 기간은 2026-01-01~2026-08-31, 상태는 폐지다. 2026-09-01부로 v2.0으로 대체되었다. (출처: policies/quality_metric_v1.md)
- 설비별 품질 수준을 같은 기준으로 비교하기 위한 산식은 해당 기간 불합격 판정 검사 건수 / 해당 기간 전체 검사 건수다. (출처: policies/quality_metric_v1.md)
- QMS 검사 기록을 기준으로 하며, 생산 LOT 번호로 MES 생산 실적과 연결해 설비를 판별한다. 재검사도 하나의 검사로 집계한다. (출처: policies/quality_metric_v1.md)
- 월간 검사 건수가 5건 미만인 설비는 해당 월 순위 산정에서 제외한다. (출처: policies/quality_metric_v1.md)

## 관련 페이지
- [[concepts/불량률-산정-기준.md]]
- [[concepts/공식-불량률.md]]
- [[concepts/검사.md]]
- [[concepts/재검사.md]]
- [[concepts/LOT.md]]
- [[entities/품질관리부.md]]
