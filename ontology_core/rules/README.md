# rules

MVO-4 업무 규칙 (31장). 규정 문장을 sem 뷰 위의 조건(SQL)으로 적고, 규정 버전, 경계값, 예외, 예제를 함께 둡니다.
원문은 `datasets/manufacturing/generated/documents/policies/`, 사람이 읽는 정리본은 `datasets/manufacturing/business_rules/rules.yaml`입니다.

| 파일 | 소유 부서 | 규칙 |
|---|---|---|
| `maintenance.yaml` | 설비관리팀 | R-04 승인 기준(v1.0은 정리본의 R-05), R-06 긴급 정비 예외, R-07 중복 요청 금지, R-08 요청 권한, R-09 예방정비 주기 |
| `production.yaml` | 생산기술부 | R-10 식별자 기준 (요청 자산은 설비의 현재 자산) |

R-01~R-03(불량률 산식과 순위 기준)은 지표 정의(`metrics/quality.yaml`)에 있습니다.

| 항목 | 쓰는 법 |
|---|---|
| `versions` | 규정 버전별 유효 기간과 값(`params`). 조건에 `{이름}`으로 넣습니다 |
| `checks[].applies_to` | 판정할 개념. YAML 1.1에서 `on`은 참·거짓으로 읽혀 쓰지 않습니다 |
| `checks[].basis` | 버전을 고를 날짜 열. 비우면 기준일(`as_of`)로 고르는 상태 규칙입니다 |
| `when`, `require` | 적용 조건과 지켜야 할 조건. 검사 대상 행은 `t`입니다 |
| `outcome` | `violation` 위반, `approval` 승인 필요(위반 아님), `due` 조치 대상 |
| `exception_of` | 예외 규칙. 원래 규칙의 `when`에 해당하는 행 중 자기 개념에 속하는 행에서 원래 조건을 대신합니다 |
| `examples` | 경계값 예제. `--test`가 가짜 행을 만들어 실제 DB에서 판정합니다 |

```bash
python -m ontology_core.rule --list
python -m ontology_core.rule MaintenanceOrder --since 2026-10-01
python -m ontology_core.rule Equipment --as-of 2026-11-30
python -m ontology_core.rule MaintenanceRequest --new '{"asset_id": "EQ-000305", "requested_by": "EMP-0014", "estimated_cost_krw": 1200000}'
python -m ontology_core.rule --test
```
