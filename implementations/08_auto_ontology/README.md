# 08_auto_ontology

NVIDIA Auto Ontology v1.4.0을 22장 제조 DB에 연결한다. PART 4(17~21장).

공식 저장소를 `upstream/`에 내려받고, 공식 compose 파일은 고치지 않은 채 `compose.tutorial.yml`을 겹쳐 쓴다.

| 파일 | 역할 |
|---|---|
| `compose.tutorial.yml` | 프로젝트 이름·이미지 태그·포트를 바꾸는 덮어쓰기 파일. 웹 UI만 127.0.0.1에 공개 |
| `apply_patches.py` | OpenAI 호환 API용 수정 P1~P3. 환경 변수를 켤 때만 동작 |
| `make_env.py` | 튜토리얼 `.env`에서 `upstream/.env`를 만들고, 실습 DB에 읽기 전용 역할 `ao_reader`를 만든다 |
| `check_models.sh`, `ao_model_check.py` | Auto Ontology 이미지 안에서 LLM·임베딩·리랭커 연결 점검, 수정을 켜고 끈 경우 비교 |
| `extract_ontology.py` | 컴파일 결과(용어·속성·의미 FK·SQL 속성)를 AO 메타 DB에서 꺼내 JSON으로 저장하고, 정답 관계 11개로 채점 |
| `compile_runs.sh` | 의미 계층 reset과 재컴파일을 반복해 실행별 결과를 저장 |
| `ao_api.py` | 공개 API 클라이언트. 관리자 로그인으로 API 토큰 발급, 질문(SSE) 호출 |
| `curate.py` | 공식 불량률 v2와 라인의 ERP 공장 코드를 SQL 속성으로 검증·등록·인증 |
| `ao_system.py` | seed_v0 벤치마크 어댑터 (`run_seed.py --system ao`) |
| `mcp_check.py` | MCP 서버에 OAuth로 로그인하고 도구 호출 |
| `results/` | 실측 요약 |

## 18장 — 설치와 데이터 연결

```bash
docker compose up -d postgres                       # 22장 실습 DB
git clone --depth 1 --branch v1.4.0 https://github.com/NVIDIA/auto-ontology.git \
    implementations/08_auto_ontology/upstream
python implementations/08_auto_ontology/apply_patches.py
python implementations/08_auto_ontology/make_env.py            # 공식 OpenAI API
python implementations/08_auto_ontology/make_env.py --function-calling   # json_schema 미지원 서버

cd implementations/08_auto_ontology
docker compose -p ao-tutorial -f upstream/docker-compose.yml -f compose.tutorial.yml up -d --build --wait
bash check_models.sh
```

웹 UI는 `http://localhost:3110`(`AO_PORT`로 변경)이고, 관리자 비밀번호는 `upstream/.env`의 `AUTO_ONTOLOGY_ADMIN_PASSWORD`입니다.

### 수정 세 가지

| 수정 | 켜는 변수 | 없으면 생기는 일 (실측) |
|---|---|---|
| P1 모델 이름의 `openai/` 접두어를 떼고 보냄 | `OPENAI_STRIP_PROVIDER_PREFIX=true` | OpenAI 호환 API가 `openai/gpt-...` 모델 이름을 거부 |
| P2 구조화 출력을 tool calling으로 | `STRUCTURED_OUTPUT_METHOD=function_calling` | json_schema를 무시하는 서버에서 3회 시도 후 결과 없음 |
| P3 벡터 차원을 설정값으로 | `EMBED_VECTOR_SIZE=1024` | 2048 고정이라 bge-m3(1024) 임베딩 쓰기 실패 |

### 주의

- `sk-`로 시작하는 키는 Auto Ontology에서 NVIDIA 추론 API 키로 취급됩니다. 엔드포인트를 비워 두면 기본값(NVIDIA 주소)으로 키가 전송될 수 있으므로, `make_env.py`는 네 역할의 엔드포인트를 모두 명시합니다.
- 공식 compose는 백엔드(3001)·수집 서비스(3002)를 호스트에 공개합니다. 두 서비스는 인증이 없으므로 이 덮어쓰기 파일에서는 공개하지 않습니다.
- 실습 DB에 `pg_stat_statements`가 없어 질의 이력은 0건입니다. 질의 이력 기반 SQL 속성 제안은 19장에서 다룹니다.

## 19장 — 의미 모델 생성

```bash
python implementations/08_auto_ontology/make_env.py --function-calling --compile
cd implementations/08_auto_ontology
docker compose -p ao-tutorial -f upstream/docker-compose.yml -f compose.tutorial.yml up -d --wait
# 수집이 끝나면 컴파일이 자동으로 시작된다 (수집 서비스 로그의 "semantic: finished")
python extract_ontology.py --out results/ontology_run1.json
bash compile_runs.sh 2 3                  # reset 후 재컴파일 두 번, 실행별 채점표 출력

# 표 단위 지표 제안(기본값 꺼짐)을 켜고 새로 컴파일
python make_env.py --function-calling --compile --flag table_sql_attributes
docker compose -p ao-tutorial -f upstream/docker-compose.yml -f compose.tutorial.yml down -v
docker compose -p ao-tutorial -f upstream/docker-compose.yml -f compose.tutorial.yml up -d --wait
```

`down -v`는 실습 스택(ao-tutorial)의 AO 메타 DB 볼륨만 지웁니다. 원천 실습 DB는 건드리지 않습니다.

실측 요약은 `results/semantic_runs_20261214.json`입니다. 새로 설치한 직후의 컴파일(fresh)과 reset 후 재컴파일은 결과가 다릅니다. reset은 카탈로그 행(표본 값·고유성·설명 등)을 남기고, 이 값을 모두 지우고 reset하면 fresh와 같은 결과가 나왔습니다.

## 20장 — 검증과 활용

```bash
cd implementations/08_auto_ontology
python ao_api.py token                      # 관리자 로그인 → API 토큰 (upstream/.ao_api_token)
python ao_api.py ask "지난달 평택공장의 총 생산 수량은?"

cd ../..
python benchmark/runners/run_seed.py --system ao --runs 3     # 자동 생성만
python implementations/08_auto_ontology/curate.py              # 정의 2개 등록·인증
python benchmark/runners/run_seed.py --system ao --runs 3     # 인증 후
```

MCP 서버는 compose에 없으므로 공식 소스의 `mcp` 폴더에 따로 설치해 띄운다.

```bash
cd implementations/08_auto_ontology/upstream/mcp
python3 -m venv .venv && .venv/bin/pip install .
AUTO_ONTOLOGY_API_URL=http://localhost:3110 AUTO_ONTOLOGY_MCP_PUBLIC_URL=http://localhost:3003 \
  AUTO_ONTOLOGY_MCP_HOST=127.0.0.1 .venv/bin/auto-ontology-mcp
# 다른 터미널에서
cd implementations/08_auto_ontology
upstream/mcp/.venv/bin/python mcp_check.py "품질관리부의 공식 불량률 기준으로 지난달 불량률이 가장 높은 설비는?"
```

- API 토큰은 발급한 관리자의 권한으로 동작한다. 실습이 끝나면 웹 UI의 사용자 메뉴, API Tokens에서 지운다.
- `check_readiness`는 웹 UI에서 저장한 연결만 센다. 이 실습처럼 `CONNECTION_STRINGS`로 연결하면 질문은 되는데도 `can_execute_sql: false`로 나온다.
- 결과: `benchmark/results/ao_20261214-191242.jsonl`(자동 생성만, 0.349), `ao_20261214-192103.jsonl`(인증 후, 0.574), `results/mcp_check_20261214.json`

## 26장 — Auto Ontology 기반 구현 (B8)

`ao_agent.py`는 B3 에이전트에서 데이터 도구만 Auto Ontology로 바꾼 구성이다. 에이전트는 원천 DB를 직접 보지 않는다.

| 도구 | 내용 |
|---|---|
| search_documents | B3와 같은 문서 검색 |
| describe_semantic_layer | 용어(이름·설명)와 SQL 속성(인증 여부, 식). 공개 API /api/terms, /api/terms/{id}/sql-attributes |
| ask_data | 질문 API. 답, 실행한 SQL, 결과 행(최대 30행). 호출 기록은 결과 파일의 ao_calls |
| create_maintenance_request | B3와 같음. Auto Ontology가 읽기 전용이라 원천 DB에 직접 쓴다(검증 없음) |

```bash
python implementations/08_auto_ontology/ao_agent.py           # 에이전트가 보는 의미 계층 설명 출력
python benchmark/runners/run_seed.py --system b8 --runs 3
python benchmark/runners/run_seed.py --system b8 --runs 3 --questions benchmark/questions/var_v0.yaml
python benchmark/runners/run_seed.py --system b8 --runs 3 --questions benchmark/questions/act_v0.yaml

python implementations/08_auto_ontology/curate.py --undo      # 인증 정의를 지운 대조 실행
python benchmark/runners/run_seed.py --system b8-nocert --runs 3
python implementations/08_auto_ontology/curate.py             # 다시 등록·인증
```

### 실측 (gpt-6.1-terra, 3회 반복, 2026-12-15)

| 항목 | B8 인증 정의 2개 | B8 인증 정의 없음 |
|---|---|---|
| 공통 질문 Level 1~5 / Level 6 | 0.832 / 0.667 | 0.657 / 0.500 |
| Level 3 (정량) | 1.000 | 0.167 |
| 변형 질문 (var_v0) | 0.818 | - |
| 업무 실행 검사 (act_v0) | 0.733 | - |
| 질문당 입력 토큰, P50 | 6,037, 21.4초 | 5,792, 25.3초 |
| Auto Ontology 호출 | 질문당 0.94회, 1회 평균 15.7초 | 질문당 1.00회 |

- 입력 토큰에는 Auto Ontology 내부의 LLM 호출이 들어 있지 않다(공개 API가 돌려주지 않음).
- 프롬프트에 "기간은 날짜로 분명히 적으세요"를 더했다. Auto Ontology는 질문받은 날의 실제 날짜로 "지난달"을 해석하기 때문이다.
- b8-nocert는 코드가 B8과 같고 Auto Ontology 상태만 다르다. 실행 뒤 `curate.py`로 정의를 다시 등록한다.
