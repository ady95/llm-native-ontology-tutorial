# benchmark_roi — 벤치마크 집계, 유지보수 훈련, ROI (39장)

23장부터 쌓은 측정을 하나의 벤치마크로 점검하고, 정의 변경 비용과 ROI를 계산합니다.

| 파일 | 하는 일 | 책 |
|---|---|---|
| `scorecard.py` | 저장된 결과로 시스템별 평균, 질문 단위 부트스트랩 95% 구간, 짝지은 비교, 묶음별 평균 계산 (LLM 없음) | 39-1, 39-2 |
| `drill.py` | 정의 변경 시나리오(C1 지표 산식, C2 원천 열 이름, C3 승인 기준)를 복사본 저장소·복사본 DB에 적용하고 시스템마다 무엇이 깨지고 무엇이 잡는지 기록 | 39-3 |
| `changes/*.patch` | 시나리오별로 B5 Skills(`-b5`)와 온톨로지(`-ioe`)를 고치는 최소 수정 | 39-3 |
| `roi.py`, `roi_assumptions.yaml` | 측정값(결과 파일·저장소)과 가정값(YAML)을 나눠 ROI, 손익분기, 민감도 계산 | 39-4 |

질문 세트 `benchmark/questions/bench_v1.yaml`(템플릿 확장 39문항)은 `benchmark/questions/gen_bench_v1.py`가 만들고, 채점기는 `benchmark/evaluators/bench_v1.py`입니다.

## 실행

```bash
# 39-2 템플릿 확장 세트
python -m benchmark.questions.gen_bench_v1
python -m benchmark.runners.run_seed --system b3 --runs 3 --questions benchmark/questions/bench_v1.yaml   # b5, b9도 같게
python experiments/benchmark_roi/scorecard.py

# 39-3 유지보수 훈련 (원본 DB와 작업 트리를 건드리지 않는다)
docker compose exec -T postgres createdb -U ontology manufacturing_drill
docker compose exec -T postgres sh -c "pg_dump -U ontology manufacturing | psql -q -U ontology manufacturing_drill"
git worktree add /tmp/drill-copy HEAD
POSTGRES_DB=manufacturing_drill python experiments/benchmark_roi/drill.py --workdir /tmp/drill-copy

# 39-4 ROI
python experiments/benchmark_roi/roi.py
python experiments/benchmark_roi/roi.py --accuracy seed_v0 --out experiments/benchmark_roi/results/roi_seed_v0.json
python experiments/benchmark_roi/roi.py --set engine_share=0.2 --out experiments/benchmark_roi/results/roi_engine02.json
```

`drill.py`는 DB 이름이 `manufacturing`이면 실행을 거부합니다. 끝나면 `dropdb manufacturing_drill`과 `git worktree remove`로 정리합니다.

## 결과 (2026-12-19)

| 파일 | 내용 |
|---|---|
| `results/scorecard.json` | bench_v1: B3 0.974 (95% 0.940~1.000), B5 1.000, B9 1.000. 차이는 식별자 함정 설비 묶음에서만(B3 0.875). seed_v0(12문항)의 B9-B3 차이 +0.167은 구간 0.000~+0.333 |
| `results/drill.json` | C1·C3는 두 시스템 모두 독립 SQL 정답과 같음. C3에서 Skills의 사전 점검 스크립트를 빠뜨리면 점검(위반 14건)과 사전 점검(250만 원 승인 불필요)이 어긋남. C2는 sem 뷰가 이름 변경을 따라가 계속 동작하고, 원천 열 검사가 오류로 잡음 |
| `results/drill_agents/*.jsonl` | C2 고치기 전·후 에이전트 13문항 1회. 고치기 전 B3 12/13, B5 13/13(스크립트 실패 후 SQL로 우회), B9 0/13(시작 시 의미 계층 재생성 실패). 고친 뒤 B3 12/13, B5 13/13, B9 13/13 |
| `results/roi.json` | 기본 가정 3년: B5 대 B3 ROI 1475%, B9 대 B3 95%, B9 대 B5 -64%(회수 8.4년). B9 대 B5의 손익분기는 정의 변경 연 약 30회 |
| `results/roi_seed_v0.json`, `results/roi_engine02.json` | 정답률을 seed_v0로 바꾼 경우, 도구 코드의 80%를 기성 도구로 대신한 경우 |

업무 실행이 없는 에이전트(`--set actions_per_year=0`)로 계산하면 B9 대 B3는 3년 순편익 -908만 원(ROI -36%), B5 대 B3는 ROI 214%입니다.

가정값은 모두 측정하지 않은 값입니다. 회사의 숫자로 바꿔 다시 계산하십시오.

이 장에서 함께 고친 것: 매핑에 `rename`(의미 계층 열 이름과 원천 열 이름 분리)을 추가하고, `ontology_core.semantic --check`에 원천 열 검사를 추가했습니다. 이 검사는 38장 단계 게이트의 Level 2에도 그대로 적용됩니다.
