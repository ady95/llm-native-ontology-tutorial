# incremental_ontology

연구 5. Incremental Ontology Reference Architecture (PART 8)

| 장 | 내용 | 경로 |
|---|---|---|
| 37 | 데이터 준비도 진단과 합의 대장 | `readiness/` |
| 38 | IOE 단계 게이트 | `ioe/` |

## 37장 — 데이터 준비도 진단과 합의 대장

온톨로지를 만들기 전에 데이터와 정의가 무엇을 말해 주는지 단계별로 확인합니다. LLM은 쓰지 않습니다.

```bash
# 데이터 준비도 (PostgreSQL 필요). 이상 목록은 읽지 않는다
python experiments/incremental_ontology/readiness/diagnose.py --out experiments/incremental_ontology/results/readiness.json
# 데이터셋의 이상 목록(anomalies.json)과 대조
python experiments/incremental_ontology/readiness/score.py experiments/incremental_ontology/results/readiness.json
# 합의 대장 (DB 불필요). 태그별 변화를 함께 센다
python experiments/incremental_ontology/readiness/agreement.py --history ch29,ch30,ch31,ch32,ch35,ch36
```

| 파일 | 내용 |
|---|---|
| `readiness/links.yaml` | 연결 선언. 열이 어디를 가리키는지와 묶음 가정만 적는다 (규칙, 매핑, 이상 목록은 보지 않음) |
| `readiness/diagnose.py` | S0 카탈로그, S1 연결 선언, S2 규칙 문서, S3 실행 시점, S1m 매핑 이후 |
| `readiness/score.py` | 검사별로 찾은 이상과 그 밖의 발견을 센다 |
| `readiness/agreement.py` | 정의 근거 분류(문서, 문서+데이터, 해석, 스키마, 설계 가정), 부서를 넘는 의존, 같은 이름 |
| `results/` | 측정 결과 (readiness.json, readiness_score.json, agreement.json) |

### 결과 요약 (manufacturing-v0.1, ontology_core 0.7.0)

| 단계 | 찾은 이상 (16건 중) | 그 밖 |
|---|---|---|
| S0 카탈로그 | 0 (시스템을 넘는 외래 키 0, 열 주석 0) | 빈 값이 있는 열 8 |
| S1 연결 선언 | 식별자 6, 부품 관계 4 (의심) | 공장 코드 체계 불일치 1 |
| S1m 매핑 이후 | 부품 관계 5 (의심) | 0 |
| S2 규칙 v1 문서만 | 승인 3 | 0 |
| S2 규칙 v2 문서만 | 승인 4 | 44 (10월 이전 300만~500만 원, 당시 승인 불필요) |
| S2 규칙 버전대로 | 승인 4 | 5 (R-06 사후 승인 24시간 초과, 14-2와 같음) |
| S3 실행 시점 | 중복 요청 함정 1 (결함이 아니라 상태) | 열린·승인된 요청 4 |

합의 대장: 정의 95개 중 문서 59, 문서+데이터 2, 해석 3, 스키마 25, 설계 가정 6. 해석 3개는 모두 35장(바꾸는 행동)에서 생겼습니다.

## 38장 — IOE 단계 게이트

Level 0~5의 완료 조건을 실행할 수 있는 검사로 적고(`ioe/gates.yaml`), 한 시점의 코드와 정의에서 돌립니다.
예전 태그는 git worktree로 꺼내 `--root`로 넘깁니다. 게이트 정의는 지금 것을 쓰므로 "지금의 완료 조건으로 본 그때의 상태"입니다.

```bash
python experiments/incremental_ontology/ioe/gates.py --prev ch36                       # 작업 트리 (PostgreSQL 필요)
git worktree add --detach ../wt-ch31 ch31
python experiments/incremental_ontology/ioe/gates.py --root ../wt-ch31 --label ch31 --prev ch30 \
    --out experiments/incremental_ontology/results/gates/ch31.json
python -m ontology_core.semantic --apply                                                # 예전 태그를 잰 뒤 sem 스키마 되돌리기
```

| 태그 | ch23 | ch29 | ch30 | ch31 | ch32 | ch34 | ch35 | ch36 | ch37 |
|---|---|---|---|---|---|---|---|---|---|
| 연속으로 완료한 Level | 0 | 1 | 2 | 3 | 3 | 3 | 3 | 5 | 5 |
| Level 5 게이트 | - | 버전 | 버전 | 버전 | 버전, MCP | 버전, MCP | 모두 | 모두 | 모두 |

ch29의 비교 대상은 `mvo-v0.1.0`입니다. 게이트 전체 실행 시간은 ch37 기준 약 31초(권한 전수 검사 23.5초)입니다.
