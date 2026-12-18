# governance

거버넌스 실행기 (36장). 행동 정의를 실행하는 방식만 바꾼다. 규칙과 행동 정의는 `rules/`, `actions/`, `workflows/`에 있다.

| 파일 | 내용 |
|---|---|
| `__init__.py` | `run()`: 멱등 키 확인 → 실행자 확인 → 잠금 → 판정·기록(`action.execute`, 같은 연결) → 감사 기록 → 할 일 → 커밋 |
| `__main__.py` | CLI. `--apply`, `--history KEY`, `--log N`, `--reset`(실습용), 행동 실행(`--key`, `--validate`) |
| `schema.sql` | `ops.action_log`(감사 기록, 덧붙이기만), `ops.task`(할 일). 원천 스키마와 `sem`은 건드리지 않는다 |

```bash
python -m ontology_core.governance --apply
python -m ontology_core.governance ApproveMaintenanceRequest --actor EMP-0018 --params '{"request_id": "RQ-0006"}' --key demo-3
python -m ontology_core.governance --history RQ-0006
```

- 잠금: 바꾸는 행동은 대상 행(`SELECT ... FOR UPDATE`), 만드는 행동은 개념 입력 값(예: 자산번호)의 자문 잠금.
- 멱등 키: 같은 키는 한 번만 실행하고 그때 결과를 돌려준다. 에이전트는 실행 환경이 세션·행동·입력으로 키를 만든다(`registry.idem_key`).
- 감사 기록은 UPDATE·DELETE를 트리거로 막는다. `--reset`은 실습 초기화용 TRUNCATE다.
- `lock=False`, `fail_at`, `hold`는 시험용 인자다(`implementations/09_operational_ontology/governance_check.py`).
