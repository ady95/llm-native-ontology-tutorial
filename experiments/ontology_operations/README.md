# ontology_operations

기업용 온톨로지 운영 실험 (40장). 정의 변경 관리, 릴리스 검사, 원천 변화 감지를 잰다.
도구는 `ontology_core`의 `diff.py`(coverage), `impact.py`, `release.py`, `drift.py`이고, 이 폴더에는 실험 스크립트와 결과만 둔다.

| 파일 | 내용 | DB | LLM |
|---|---|---|---|
| `history.py` | mvo-v0.1.0 ~ v0.7.0 릴리스 여섯 번을 영향 분석으로 다시 본다 | 불필요 | 불필요 |
| `cases.yaml` | 릴리스 검사 사례 22개 (내보내도 되는 변경 4, 잘못된 변경 18). 실행 전에 예상 단계를 적었다 | | |
| `run_cases.py` | 사례를 하나씩 작업 트리에 넣고 `ontology_core.release`로 검사 | 복사본 | 불필요 |
| `drift_drill.py` | 원천 DB를 바꾸고(7개 시나리오) → 감지 → LLM 수정 제안 → 릴리스 검사 | 복사본 | 제안만 |
| `results/` | history.json, cases.json, drift.json | | |

## 준비

원본 DB와 작업 트리는 건드리지 않는다. 스크립트는 DB 이름이 `manufacturing`이면 실행을 거부한다.

```bash
docker compose exec -T postgres createdb -U ontology manufacturing_drill
docker compose exec -T postgres sh -c "pg_dump -U ontology manufacturing | psql -q -U ontology manufacturing_drill"
git worktree add /tmp/ops-copy HEAD               # 기준 태그 mvo-v0.7.0이 있는 저장소의 작업 트리
cd /tmp/ops-copy && cp /path/to/.env .env          # DB·LLM 설정
POSTGRES_DB=manufacturing_drill python -m ontology_core.drift --snapshot   # 원천 스냅숏 (저장소의 것과 같아야 한다)
```

## 실행

```bash
python experiments/ontology_operations/history.py
POSTGRES_DB=manufacturing_drill python experiments/ontology_operations/run_cases.py --workdir /tmp/ops-copy
POSTGRES_DB=manufacturing_drill python experiments/ontology_operations/drift_drill.py --workdir /tmp/ops-copy --runs 3
POSTGRES_DB=manufacturing_drill python experiments/ontology_operations/drift_drill.py --workdir /tmp/ops-copy --runs 6 --only S1
```

## 결과 요약 (2026-12-19, 정의 v0.7.0, gpt-6.1-terra)

### 릴리스 이력 (history.json)

여섯 번 모두 추가뿐인 MINOR였다(삭제 0, MAJOR 0). v0.6.0과 v0.7.0은 버전만 올리고 태그가 없어 40장에서 ch35, ch36 커밋에 태그를 붙였다.

### 릴리스 검사 (cases.json, 각 1회)

| 묶음 | 결과 |
|---|---|
| 내보내도 되는 변경 4 (G1~G4) | 4개 모두 통과. G1·G2는 결과가 바뀌어 '확인 필요' → 소유 부서 승인으로 통과 |
| 잘못된 변경 18 (F1~F18) | 16개 막음. validate 5, version 3(F3은 reconcile도), apply 1, sem-check 1, reconcile 2, rule-test 2, approval 2 |
| 빠져나감 | F12(승인 기준 v2 값을 소급 변경, MAJOR, 모든 부서 승인), F16(정의 문장만 틀림, PATCH) |

한 사례 약 10초(validate에서 멈추면 약 5초). 첫 실행에서는 정상 변경 3개가 막혔다. 테스트가 지금 정의의 값을 기대값으로 썼고(G1, G2, G3), 기준 결과를 저장할 때 기준 뷰를 다시 만들어 원천이 바뀐 G3에서 실패했다.
고친 뒤: 테스트는 기준 태그의 정의로 돌고(ONTOLOGY_TEST_REF), 기준 결과는 배포된 뷰로 계산한다.

### 원천 변화 훈련 (drift.json)

| 시나리오 | drift | semantic --check | LLM 제안 |
|---|---|---|---|
| S1 원천 열 이름 변경 | 끊김 | 오류(원천 열) | 6회: rename 1(검사 통과, 결과 변화 0), 질문만 5 |
| S2 새 열 | 후보 | 통과 | (제안 안 함) |
| S3 새 테이블 | 후보 | 통과 | (제안 안 함) |
| S4 흐름에 없는 상태 ON_HOLD | 끊김 | 통과 | 3회: 질문만 2, 상태만 추가 1(MINOR로 표기 → version이 MAJOR 요구로 막음). 전이를 지어낸 제안 0 |
| S5 새 공장 코드 HS | 끊김 | 오류(필수 관계) | 3회 모두 HS → F400과 관계 설명 수정, 검사 통과, 감지 해소. 확인 질문 1회 |
| S6 열 형식 변경 | (적용 안 됨) | | PostgreSQL이 거부: sem 뷰가 쓰는 열 |
| S7 새 작업 유형 PREDICTIVE | 주의 | 통과 | 3회 모두 질문만 |

- S4는 제안과 상관없이 릴리스 검사의 rule-test가 실패했다. R-07(중복 요청 금지)의 경계값 예제가 처리 중인 요청 RQ-0001을 쓰는데, 그 요청이 ON_HOLD가 되자 '처리 중'으로 세지 않아 같은 자산의 새 요청이 허용되었다.
- 제안 한 번에 입력 약 1,300~2,200 토큰, 출력 약 100~300 토큰, 3~6초.
- 결과 파일을 남기지 못한 첫 실행(S6에서 중단)에서는 S1 3회 중 2회가 rename을 제안했다. 같은 입력에서도 편집할지 물을지가 실행마다 달랐다.
