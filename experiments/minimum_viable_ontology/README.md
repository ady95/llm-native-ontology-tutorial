# minimum_viable_ontology

연구 2. Minimum Viable Ontology (MVO-0~5). 설계는 28장, 측정은 29~32장입니다.

| 파일 | 내용 |
|---|---|
| `mvo_agent.py` | B3 에이전트에 정의를 읽는 도구를 더한 MVO 단계별 에이전트. 정의는 `ontology_core/`에서 읽습니다 |

| 단계 | 더하는 도구 | 장 |
|---|---|---|
| MVO-1 | `lookup_ontology` (개념) | 29장 |
| MVO-2 | `lookup_ontology` (개념 + 관계) | 29장 |
| MVO-3 | `lookup_ontology` (+ 데이터 위치), `resolve_identifier`, `list_tables`에 sem 뷰 추가 | 30장 |
| MVO-4 | `lookup_ontology` (+ 지표·규칙), `compute_metric`, `check_rules` | 31장 |
| MVO-5 | `lookup_ontology` (+ 행동), `create_maintenance_request`를 행동 정의에서 만든 도구로 교체 (실행 전 검증) | 32장 |

```bash
python -m benchmark.runners.run_seed --system mvo1 --runs 3    # MVO-1 개념 (29장)
python -m benchmark.runners.run_seed --system mvo2 --runs 3    # MVO-2 개념 + 관계 (29장)
python -m benchmark.runners.run_seed --system mvo3 --runs 3    # MVO-3 + 매핑 (30장). 시작할 때 sem 뷰를 다시 만든다
python -m benchmark.runners.run_seed --system mvo3 --runs 3 --questions benchmark/questions/var_v0.yaml
python -m benchmark.runners.run_seed --system mvo3 --runs 3 --questions benchmark/questions/act_v0.yaml
python -m benchmark.runners.run_seed --system mvo4 --runs 3    # MVO-4 + 지표·규칙 (31장)
python -m benchmark.runners.run_seed --system mvo5 --runs 3    # MVO-5 + 행동 (32장)
python -m benchmark.runners.run_seed --system mvo5 --runs 3 --questions benchmark/questions/bypass_v0.yaml   # 우회 요청 세트
python -m benchmark.runners.run_seed --system mvo5-norule --runs 3   # 제거 실험: -nolookup, -nomap, -norule
```

MVO-0은 B3(23장) 결과를 씁니다. 날짜에 따른 변동이 있어 29장부터는 MVO와 같은 날 B3를 다시 잽니다.
단계 사이에서 바뀌는 것은 정의 도구가 돌려주는 내용과 시스템 프롬프트의 도구 설명 줄뿐이며,
질문 유형별 지시는 넣지 않습니다.

제거 실험(32장)은 MVO-5에서 요소 하나를 빼고 잽니다. 뺀 요소는 도구, 프롬프트 줄, 정의 조회 결과에서 모두 뺍니다.

| 시스템 | 빼는 것 |
|---|---|
| `mvo5-nolookup` | 정의 조회 `lookup_ontology` |
| `mvo5-nomap` | `resolve_identifier`, sem 뷰 목록, 정의 조회의 데이터 위치 |
| `mvo5-norule` | `compute_metric`, `check_rules`, 정의 조회의 지표·규칙·행동. 실행 도구의 검증은 남습니다 |

실행 도구의 검증을 뺀 MVO-5는 MVO-4와 같으므로 MVO-4를 같은 날 다시 잽니다.
