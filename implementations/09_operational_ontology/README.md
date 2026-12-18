# 09_operational_ontology

B9. 자체 Operational Ontology + Agent (Ch.33~36)

팔란티어가 공개한 Object·Link·Function·Action 개념을 참고한 자체 구현입니다. 팔란티어 Foundry 제품을 평가하거나 복제하지 않고, Foundry에 접속하지도 않습니다.

| 파일 | 역할 | 장 |
|---|---|---|
| `public_model.py` | `ontology_core` 정의를 공개 Python SDK(foundry-platform-sdk)의 Ontology API 모델로 내보내고, 옮긴 것과 옮기지 못한 것을 센다. 행동 판정 결과를 검증 응답(ValidateActionResponseV2) 모양으로도 출력 | 33 |

34~36장의 객체 API, 함수·행동, 워크플로·거버넌스 코드는 해당 장을 공개할 때 추가됩니다.

## 33장 — 공개 API 모델로 옮기기

```bash
pip install -e ".[foundry]"          # foundry-platform-sdk (Apache-2.0)
docker compose up -d postgres         # 열 자료형을 의미 계층 뷰(sem)에서 읽는다
python implementations/09_operational_ontology/public_model.py
python implementations/09_operational_ontology/public_model.py --validate --out implementations/09_operational_ontology/results/public_model.json
```

- 내보낸 메타데이터는 SDK의 `OntologyFullMetadata` 모델로 검증한다. SDK 모델은 모르는 필드를 허용하므로, 모르는 필드가 들어갔는지도 따로 센다(있으면 종료 코드 1).
- rid는 형식만 맞춘 가짜 값(`ri.tutorial.*`)이다.
- 모델 검증을 통과했다는 것은 "공개 API의 데이터 모양에 맞는다"는 뜻이지, Foundry 서버가 받아들인다는 뜻이 아니다.

## 34장 — 객체 API와 B9 에이전트

```bash
python -m ontology_core.semantic --apply          # sem 뷰 (30장)
python -m ontology_core.objects --types           # 객체 유형 23개, 속성 153개, 링크 76개
python -m ontology_core.objects --get Equipment E-101
python -m ontology_core.objects --links line L-10 equipment_on_line_inverse
python -m ontology_core.objects --check           # 링크 24개를 검사. 어긋나면 종료 코드 1

python -m benchmark.runners.run_seed --system b9 --runs 3
python -m benchmark.runners.run_seed --system b9 --runs 3 --questions benchmark/questions/var_v0.yaml
python -m benchmark.runners.run_seed --system b9-sql --runs 3
python implementations/09_operational_ontology/trace_report.py benchmark/results/b9_*.jsonl
```

- 객체 API는 자유 SQL을 받지 않는다. 유형·속성·링크 이름은 정의에 있는 것만 쓰고, 값은 바인딩 인자로 넘긴다.
- 링크는 관계 하나에 두 방향이다. 정방향은 관계 ID, 역방향은 관계 ID에 `_inverse`를 붙인 이름이다.
- 집계는 자기 속성으로만 묶는다. 링크를 건너는 집계(공장별 생산 수량 등)는 공식 지표(`compute_metric`)가 맡는다.
- 34장부터 결과 파일에 도구 이름과 인자(trace)를 기록한다(B3 에이전트를 상속한 모든 에이전트).
