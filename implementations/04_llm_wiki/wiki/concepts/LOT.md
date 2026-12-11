# LOT

요약: LOT은 같은 설비에서 같은 제품을 연속 생산한 단위이며, 불량률 기준은 LOT 번호로 검사 기록과 생산 실적을 연결한다. (출처: glossary/production_glossary.md, policies/quality_metric_v1.md, policies/quality_metric_v2.md)

## 내용
- LOT은 같은 설비에서 같은 제품을 연속 생산한 단위이며, MES가 LOT 번호를 발급한다. (출처: glossary/production_glossary.md)
- 생산 수량은 LOT의 완성 수량이다. (출처: glossary/production_glossary.md)
- 이 정의가 수록된 생산 용어집의 버전은 1.2, 상태는 유효이며, 시행일은 원천에 명시되지 않았다. (출처: glossary/production_glossary.md)
- 검사는 LOT에서 표본을 추출해 합격·불합격을 판정하는 활동이며, 최초 검사는 LOT에 대한 첫 번째 검사다. (출처: glossary/quality_glossary.md)
- 재검사는 불합격 LOT을 수리·선별한 뒤 다시 검사하는 것이다. (출처: glossary/quality_glossary.md)
- 이 검사 정의들이 수록된 품질 용어집의 버전은 2.0, 상태는 유효이며 시행일은 원천에 명시되지 않았다. (출처: glossary/quality_glossary.md)
- POL-QA-001 v1.0은 생산 LOT 번호로 QMS 검사 기록과 MES 생산 실적을 연결하여 설비를 판별한다. v1.0의 시행 기간은 2026-01-01~2026-08-31이고 상태는 폐지이며, 2026-09-01부로 v2.0으로 대체되었다. (출처: policies/quality_metric_v1.md)
- POL-QA-001 v2.0은 생산 LOT 번호로 검사 기록과 MES 생산 실적을 연결하여 설비를 판별하고 같은 LOT의 재검사를 공식 불량률 산정의 분자와 분모에서 제외한다. v2.0은 2026-09-01부터 시행되며 상태는 유효다. (출처: policies/quality_metric_v2.md)

## 관련 페이지
- [[sources/glossary__production_glossary.md]]
- [[sources/glossary__quality_glossary.md]]
- [[sources/policies__quality_metric_v1.md]]
- [[sources/policies__quality_metric_v2.md]]
- [[entities/설비.md]]
- [[concepts/생산-수량.md]]
- [[concepts/검사.md]]
- [[concepts/최초-검사.md]]
- [[concepts/재검사.md]]
- [[concepts/불량률-산정-기준.md]]
