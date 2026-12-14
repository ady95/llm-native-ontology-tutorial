# 08_auto_ontology

NVIDIA Auto Ontology v1.4.0을 22장 제조 DB에 연결한다. PART 4(17~21장).

공식 저장소를 `upstream/`에 내려받고, 공식 compose 파일은 고치지 않은 채 `compose.tutorial.yml`을 겹쳐 쓴다.

| 파일 | 역할 |
|---|---|
| `compose.tutorial.yml` | 프로젝트 이름·이미지 태그·포트를 바꾸는 덮어쓰기 파일. 웹 UI만 127.0.0.1에 공개 |
| `apply_patches.py` | OpenAI 호환 API용 수정 P1~P3. 환경 변수를 켤 때만 동작 |
| `make_env.py` | 튜토리얼 `.env`에서 `upstream/.env`를 만들고, 실습 DB에 읽기 전용 역할 `ao_reader`를 만든다 |
| `check_models.sh`, `ao_model_check.py` | Auto Ontology 이미지 안에서 LLM·임베딩·리랭커 연결 점검, 수정을 켜고 끈 경우 비교 |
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
