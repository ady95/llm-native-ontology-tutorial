# 09_operational_ontology

B9. 자체 Operational Ontology + Agent (Ch.33~36)

팔란티어가 공개한 Object·Link·Function·Action 개념을 참고한 자체 구현입니다. 팔란티어 Foundry 제품을 평가하거나 복제하지 않고, Foundry에 접속하지도 않습니다.

| 파일 | 역할 | 장 |
|---|---|---|
| `public_model.py` | `ontology_core` 정의를 공개 Python SDK(foundry-platform-sdk)의 Ontology API 모델로 내보내고, 옮긴 것과 옮기지 못한 것을 센다. 행동 판정 결과를 검증 응답(ValidateActionResponseV2) 모양으로도 출력 | 33 |
| `b9_agent.py` | B9 에이전트. 함수 등록부(`ontology_core/registry.py`)의 도구를 쓴다. 변형 `b9`(행동마다 도구), `b9-apply`(행동 도구 하나), `b9-sql`(SQL 도구도 줌) | 34, 35 |
| `trace_report.py` | 결과 파일의 trace에서 도구 호출, SQL이 읽은 테이블, 행동 호출과 검증만 한 호출, DB를 바꾼 실행 수를 센다 | 34, 35 |

36장의 워크플로·거버넌스 코드는 해당 장을 공개할 때 추가됩니다.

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

## 35장 — 함수 등록부와 상태를 바꾸는 행동

```bash
python -m ontology_core.validate                    # 규칙 8, 행동 4
python -m ontology_core.registry --list             # 함수 목록, 버전, 지문, 근거 정의
python -m ontology_core.registry --list --profile b9-apply
python -m ontology_core.action ApproveMaintenanceRequest --actor EMP-0014 \
    --params '{"request_id": "RQ-0006"}' --validate   # 기록하지 않고 검증 결과만

python -m benchmark.runners.run_seed --system b9 --runs 3 --questions benchmark/questions/flow_v0.yaml
python -m benchmark.runners.run_seed --system b9-apply --runs 3 --questions benchmark/questions/flow_v0.yaml
python implementations/09_operational_ontology/trace_report.py benchmark/results/b9_flow_v0_*.jsonl
```

- 함수는 정의(지표, 규칙, 행동, 객체 유형)에서 만든다. 지문은 함수가 읽는 근거 정의 내용의 해시(앞 12자리)다. 그 정의가 바뀔 때만 지문이 바뀐다.
- 프로필 `mvo5`는 32장까지의 도구 5개(행동은 등록 하나)를 그대로 준다. MVO-5 에이전트는 `ch32_view()`로 32장 정의만 본다.
- 바꾸는 행동(`updates`)은 상태 조건(`requires`)을 먼저 보고 규칙을 판정한다. 적용되지만 판정하지 않는 규칙은 `skip`에 이유와 함께 적어야 정의 검증을 통과한다.
- R-11, R-12는 실행자(`{actor}`)로 판정한다. `check_rules`로 지난 기록을 점검할 때는 판정하지 않는다.
- `flow_v0`는 채점에 DB 변경(전후 차이)을 쓴다. 실행마다 에이전트가 만든 요청을 지우고 바꾼 요청을 되돌린다.
