# ontology_core

경량 Ontology Core (PART 6). MVO 단계별 정의를 YAML로 두고 코드처럼 검증·버전 관리합니다.

| 위치 | 단계 | 장 | 상태 |
|---|---|---|---|
| `concepts/` | MVO-1 개념 | 29장 | 28개 |
| `relationships/` | MVO-2 관계 | 29장 | 24개 |
| `mappings/` | MVO-3 매핑 | 30장 | 개념 23개, 관계 24개, 코드 대응표 1개 |
| `metrics/`, `rules/` | MVO-4 지표·규칙 | 31장, 35장 | 지표 3개(버전 4개), 규칙 8개(버전 10개). 35장에 실행자 권한 규칙 R-11·R-12 추가 |
| `actions/` | MVO-5 행동 | 32장, 35장 | 행동 4개. 32장 등록 1개, 35장 승인·반려·내용 추가 3개 |
| `workflows/` | 흐름(상태 전이) | 36장 | 흐름 1개: 정비 요청의 상태 4개, 전이 5개, 할 일 1개(R-04 → 공장장 승인) |
| `functions/` | Function Registry | 35장 | 별도 정의 파일 없음. `registry.py`가 정의에서 만든다 |
| `governance/` | 트랜잭션·감사 기록·멱등 키·할 일 | 36장 | 실행기 코드와 `ops` 스키마(`schema.sql`). 정의 파일이 아니다 |

| 파일 | 내용 |
|---|---|
| `ontology.yaml` | 이름과 버전. 버전은 git 태그 `mvo-vX.Y.Z`로도 남깁니다 |
| `model.py` | Pydantic 모델. 정의 형식의 유일한 원본 |
| `schema/*.schema.json` | `model.py`에서 생성한 JSON Schema (편집기용) |
| `loader.py` | 작업 트리나 git 태그 시점의 정의를 읽어 `Ontology` 객체로 만듭니다 |
| `validate.py` | 형식·참조·이름 충돌·순환 검사와 스키마 최신 여부 확인 |
| `diff.py` | 두 버전의 변경을 MAJOR·MINOR·PATCH로 분류하고 버전 올림을 검사. `coverage()`는 분류표에 없는 모델 필드를 찾는다 (40장) |
| `impact.py` | 변경 영향 분석: 바뀐 sem 뷰, 결과가 바뀔 수 있는 정의, 바뀐 도구(함수 지문), 다시 잴 질문, 리뷰·통보 부서 (40장) |
| `release.py` | 릴리스 검사: validate, tests, version, impact, 데이터 위 검사, 지난 결과 비교, 승인. 통과하면 배포·태그 (40장) |
| `drift.py` | 원천 변화 감지: 원천 카탈로그·분류 열 값을 스냅숏(`source_snapshot.json`)과 정의에 비교 (40장) |
| `source_snapshot.json` | 정의를 배포할 때의 원천 모습. `drift.py --snapshot`이나 `release.py --deploy`가 만든다 |
| `lookup.py` | 정의를 글로 바꿉니다. 에이전트의 `lookup_ontology` 도구가 씁니다 |
| `semantic.py` | 매핑으로 의미 계층(`sem` 스키마 뷰)을 만들고, 데이터 위에서 검사하고, 식별자를 해석합니다 (30장) |
| `metric.py` | 지표 정의를 sem 뷰 위의 SQL로 바꿔 계산하고, 공식 보고서 수치와 대조합니다 (31장) |
| `rule.py` | 규칙 정의로 기록과 등록 전 요청을 판정하고, 규칙에 붙은 경계값 예제를 돌립니다 (31장) |
| `action.py` | 행동 정의대로 입력을 확인하고 규칙을 판정한 뒤 기록합니다. 막는 규칙을 어기면 기록하지 않습니다 (32장). 있는 기록을 바꾸는 행동, 상태 전제 조건, 검증만 하는 호출 (35장) |
| `mcp_server.py` | 함수 등록부의 함수를 MCP 서버(stdio)로 내보냅니다. 실행자는 서버를 띄울 때 정합니다 (32장). `--profile mvo5`는 32장 도구만 (35장) |
| `objects.py` | 객체 API. 정의와 sem 뷰에서 객체 유형·속성·링크를 만들고 get, search, aggregate, linked 조회만 허용합니다 (34장). 집계는 링크 경로로도 묶습니다 (35장) |
| `registry.py` | 함수 등록부. 정의에서 함수(조회·행동)를 만들고 입력 형식, 버전, 지문을 붙입니다. 에이전트 도구와 MCP 도구를 같은 목록에서 만듭니다 (35장). 프로필 `b9-gov`는 행동을 거버넌스 실행기로 실행합니다 (36장) |
| `governance/` | 거버넌스 실행기. 행동 하나를 트랜잭션 하나로 실행하고(잠금, 판정, 기록), 감사 기록(`ops.action_log`)과 할 일(`ops.task`)을 남기고, 같은 멱등 키는 한 번만 실행합니다 (36장) |

```bash
python -m ontology_core.validate                     # 검증 (오류 시 종료 코드 1)
python -m ontology_core.validate --export-schema     # model.py를 고친 뒤 스키마 다시 생성
python -m ontology_core.diff mvo-v0.1.0 mvo-v0.2.0   # 버전 비교
python -m ontology_core.semantic --apply             # sem 뷰 생성 (DB 필요)
python -m ontology_core.semantic --check             # 키 중복, 관계 개수, 끊긴 참조, 출처 대조
python -m ontology_core.metric OfficialDefectRate --period 2026-11 --by equipment --top 5
python -m ontology_core.metric --reconcile           # 지표 정의를 공식 보고서 수치와 대조
python -m ontology_core.rule MaintenanceOrder --since 2026-10-01
python -m ontology_core.rule --test                  # 규칙 경계값 예제
python -m ontology_core.action CreateMaintenanceRequest --actor EMP-0027 --params '{"asset_id": "EQ-000412", "reason": "소음", "estimated_cost_krw": 1200000}'
python -m ontology_core.mcp_server --actor EMP-0014 --list   # MCP로 내보낼 도구
python -m ontology_core.objects --check                       # 객체 API 링크 검사 (34장)
python -m ontology_core.registry --list                       # 함수 등록부 (35장)
python -m ontology_core.action ApproveMaintenanceRequest --actor EMP-0014 --params '{"request_id": "RQ-0006"}' --validate
python -m ontology_core.governance --apply                    # ops 스키마 (36장, DB 필요)
python -m ontology_core.governance AddToMaintenanceRequest --actor EMP-0014 --params '{"request_id": "RQ-0006", "reason": "베어링 교체 추가", "estimated_cost_krw": 3500000}' --key demo-2
python -m ontology_core.governance --history RQ-0006          # 감사 기록과 할 일
python -m pytest tests/test_ontology_core.py -q
python -m ontology_core.impact mvo-v0.7.0                     # 변경 영향 분석 (40장, DB 불필요)
python -m ontology_core.release mvo-v0.7.0 --approved-by 품질관리부 --out report.json   # 릴리스 검사 (40장)
python -m ontology_core.drift                                  # 원천 변화 감지 (40장, DB 필요)
```

버전 규칙: 개념·관계 삭제, 상위 개념 변경, 관계의 방향·개수 변경은 MAJOR / 추가, 이름 변경, 동의어 삭제는 MINOR /
정의·근거 수정과 동의어 추가는 PATCH.
매핑은 sem 뷰의 키·열 이름 변경과 열 삭제가 MAJOR, 결과가 달라지는 SQL·조건 변경과 매핑 추가가 MINOR, 규칙 설명 수정이 PATCH.
지표·규칙은 이미 낸 결과(지난 기간의 지표 값, 지난 기록의 판정)가 바뀌는 변경이 MAJOR, 규정 개정(새 버전 추가와 현재 버전 종료일 지정)이 MINOR,
설명·근거·예제 수정이 PATCH.
행동은 입력·실행자가 채우는 값·막는 규칙의 변경이 MAJOR(부르는 쪽이 깨지거나 같은 입력의 결과가 바뀐다), 알리는 규칙 변경과 행동 추가가 MINOR,
설명 수정이 PATCH. 바꾸는 행동의 상태 조건 변경은 MAJOR(35장).
흐름은 상태·전이 변경이 MAJOR(어제 허용되던 행동이 막힐 수 있다), 흐름 추가와 할 일 변경이 MINOR, 설명 수정이 PATCH(36장).
매핑의 rename(원천 열 이름) 변경은 MINOR(40장. 39장에 필드를 더하면서 분류표에서 빠졌던 것을 바로잡음).

릴리스 검사의 승인 규칙(40장): 바뀐 정의의 소유 부서는 항상, MAJOR면 결과가 바뀔 수 있는 정의의 소유 부서도, 지난 결과가 실제로 바뀌면 그 지표·규칙의 소유 부서도 승인한다.
