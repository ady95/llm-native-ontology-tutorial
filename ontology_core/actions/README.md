# actions

MVO-5 행동 (32장). 상태를 바꾸는 일을 정의합니다. 실행 도구(`action.py`)가 기록하기 직전에 규칙을 판정해,
막는 규칙(`block`)을 어기면 기록하지 않고 이유를 돌려줍니다.

| 파일 | 소유 부서 | 행동 |
|---|---|---|
| `maintenance.yaml` | 설비관리팀 | CreateMaintenanceRequest 정비 요청 등록 (막는 규칙 R-10, R-08, R-07 / 알리는 규칙 R-04) |

| 항목 | 쓰는 법 |
|---|---|
| `creates` | 새 기록을 만드는 개념. 원천 테이블이 있는 매핑이어야 합니다 |
| `parameters` | 에이전트(사람)가 주는 입력. `concept`를 적으면 그 개념에 있는 키인지 DB에서 확인합니다 |
| `set` | 실행 환경이 채우는 값. `$actor` 실행자, `$now` 실행 시각. 입력이 아니므로 에이전트가 바꿀 수 없습니다 |
| `block` | 위반이면 기록하지 않는 규칙 |
| `notify` | 기록하고 결과를 알리는 규칙 (승인 필요 등) |

검증(`python -m ontology_core.validate`)은 `creates` 개념에 적용되는 규칙이 모두 `block`이나 `notify`에 있는지 확인합니다.
규칙을 새로 만들고 행동에 연결하지 않으면 검증이 실패합니다.

```bash
python -m ontology_core.action --list
python -m ontology_core.action CreateMaintenanceRequest --actor EMP-0027 --params '{"asset_id": "EQ-000412", "reason": "소음", "estimated_cost_krw": 1200000}'
python -m ontology_core.action CreateMaintenanceRequest --actor EMP-0014 --params '{...}' --commit   # 기록까지
```

함수 정의(Function Registry)와 서버 쪽 입력·권한 검증의 확장은 35장, 승인 흐름·감사 로그·중복 실행 방지는 36장에서 다룹니다.
