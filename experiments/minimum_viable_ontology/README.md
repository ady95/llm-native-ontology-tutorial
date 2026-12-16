# minimum_viable_ontology

연구 2. Minimum Viable Ontology (MVO-0~5). 설계는 28장, 측정은 29~32장입니다.

| 파일 | 내용 |
|---|---|
| `mvo_agent.py` | B3 에이전트에 `lookup_ontology` 도구 하나를 더한 MVO 단계별 에이전트. 정의는 `ontology_core/`에서 읽습니다 |

```bash
python -m benchmark.runners.run_seed --system mvo1 --runs 3    # MVO-1 개념 (29장)
python -m benchmark.runners.run_seed --system mvo2 --runs 3    # MVO-2 개념 + 관계 (29장)
python -m benchmark.runners.run_seed --system mvo2 --runs 3 --questions benchmark/questions/var_v0.yaml
python -m benchmark.runners.run_seed --system mvo2 --runs 3 --questions benchmark/questions/act_v0.yaml
```

MVO-0은 B3(23장) 결과를 그대로 씁니다. 단계 사이에서 바뀌는 것은 `lookup_ontology`가 돌려주는 정의와
시스템 프롬프트의 그 도구 설명 한 줄뿐입니다.
