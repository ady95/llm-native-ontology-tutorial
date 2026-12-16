# concepts

MVO-1 개념 정의 (29장). 파일 하나를 소유 부서 하나가 관리합니다(`owner`).

| 파일 | 소유 | 내용 |
|---|---|---|
| `production.yaml` | 생산기술부 | 공장, 라인, 설비, 설비 교체, 제품, LOT, 교대조, 현장 불량률, 가동률 |
| `asset.yaml` | 생산기술부 | 자산, 부품 |
| `quality.yaml` | 품질관리부 | 검사(최초·재검사·무효), 불량, 불량 코드, 불량률, 공식 불량률 |
| `maintenance.yaml` | 설비관리팀 | 정비 작업(예방·사후·긴급), 정비 요청, 정비 승인 |
| `organization.yaml` | 생산기술부 | 부서, 직원, 공장장 |

형식은 `../model.py`(Pydantic)가 정하고, 편집기용 JSON Schema는 `../schema/concepts.schema.json`입니다.
근거는 22장의 도메인 모델과 용어집·규정 문서이며, 평가 질문을 보고 만들지 않았습니다.
테이블·컬럼 대응(MVO-3)과 산식(MVO-4)은 여기에 넣지 않습니다.
