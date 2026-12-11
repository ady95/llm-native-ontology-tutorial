# 공통 실습 데이터셋 — AI Manufacturing Corp.

책 22장에서 설계한 가상 제조업 기업의 데이터셋입니다. 모든 비교 실습(B0~B9)이 이 데이터를 공유합니다.
실제 기업 데이터가 아니라 고정 seed로 만든 synthetic dataset이며, 같은 seed와 scale이면 어느 환경에서나 같은 데이터가 나옵니다.

## 빠른 시작

```bash
# 저장소 루트에서
cp .env.example .env            # POSTGRES_PASSWORD 등 입력
docker compose up -d
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

python -m datasets.manufacturing.data_generator.generate --scale 0.1 --seed 20261130
python -m datasets.manufacturing.load --check
pytest -q
```

## 구성

| 경로 | 내용 |
|---|---|
| `sql/schema.sql` | erp, mes, qms, cmms 네 스키마의 테이블 정의 |
| `data_generator/` | 생성기 (`model.py` 고정 마스터 데이터와 파라미터, `generate.py` 시뮬레이션, `documents.py` 문서) |
| `business_rules/rules.yaml` | 비즈니스 규칙 정리본 (R-01~R-10) |
| `load.py` | PostgreSQL 적재와 검증 |
| `generated/` | 생성 결과 (git에 올리지 않음) |

## 생성 결과 (`generated/`)

| 파일 | 용도 | 에이전트에게 제공 |
|---|---|---|
| `csv/` | DB 적재용 데이터 | DB를 통해 제공 |
| `documents/` | 규정, 용어집, 설비 매뉴얼, 월간 보고서, 공지 | 제공 (RAG 등의 지식 원천) |
| `business_rules.yaml` | 규칙 정리본 | 실험 조건에 따라 |
| `anomalies.json` | 의도적으로 심은 의미 불일치·오류 목록 | **제공하지 않음 (평가용)** |
| `ground_truth.json` | 공통 질문의 정답 | **제공하지 않음 (평가용)** |
| `manifest.json` | 버전, seed, 기준 일시, 테이블별 건수와 해시 | 기록용 |

## 규모

마스터 데이터(공장 3, 라인 10, 설비 100, 제품 50, 부품 20)는 고정입니다.
이력 데이터는 `--scale`로 조절합니다. 기본 실습은 `0.1`(생산 이력 약 1만 건)이고, 최종 목표는 `1.0`(약 10만 건)입니다.
