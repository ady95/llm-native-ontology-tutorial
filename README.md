# LLM Native 온톨로지 따라하기 — 예제코드

위키독스 도서 **「LLM Native 온톨로지 따라하기 (AI 에이전트 시대의 실용적 기업 온톨로지 설계 및 구축 전략)」**의 실습 코드 저장소입니다.

<p align="center"><a href="https://wikidocs.net/book/22567"><img src="docs/assets/book-cover.jpg" alt="LLM Native 온톨로지 따라하기 표지" width="300"></a></p>

- 도서: https://wikidocs.net/book/22567
- 본문은 원리·설계 판단·실습 결과를 다루고, 이 저장소에는 전체 소스코드를 둡니다.

> 각 장을 공개할 때 해당 코드를 추가하고, Chapter별 태그(`ch22` 등)로 실습 버전을 고정합니다. 공개된 태그: `ch22`, `ch07`, `ch08`(06장 포함), `ch09`, `ch10`, `ch12`, `ch13`, `ch14`, `ch15`, `ch16`, `ch18`, `ch19`, `ch20`, `ch21`, `ch23`, `ch24`, `ch25`, `ch26`, `ch27`, `ch28`, `ch29`, `ch30`, `ch31`, `ch32`, `ch33`, `ch34`, `ch35`, `ch36`, `ch37`, `ch38`, `ch39`, `ch40`. 정의 버전 태그: `mvo-v0.1.0`, `mvo-v0.2.0`, `mvo-v0.3.0`, `mvo-v0.4.0`, `mvo-v0.5.0`, `mvo-v0.6.0`, `mvo-v0.7.0`(40장에서 35·36장 커밋에 붙임).

## 무엇을 하는가

가상 제조업 기업 **AI Manufacturing Corp.**의 공통 데이터셋(ERP·MES·품질·정비 데이터와 문서)에 10가지 방식을 적용합니다. 같은 질문과 같은 평가 조건으로 결과를 비교합니다.

| ID | 시스템 | 디렉터리 |
|---|---|---|
| B0 | Direct SQL / Text-to-SQL | `implementations/00_text_to_sql` |
| B1 | Basic RAG | `implementations/01_basic_rag` |
| B2 | GraphRAG | `implementations/02_graphrag` |
| B3 | Agentic RAG + SQL | `implementations/03_agentic_rag` |
| B4 | LLM-wiki + Agent | `implementations/04_llm_wiki` |
| B5 | Agent Skills + Agent | `implementations/05_agent_skills` |
| B6 | RDF/OWL + Agent | `implementations/06_rdf_owl` |
| B7 | Ontop + Agent | `implementations/07_ontop` |
| B8 | NVIDIA Auto Ontology + Agent | `implementations/08_auto_ontology` |
| B9 | 자체 Operational Ontology + Agent | `implementations/09_operational_ontology` |

B9는 공개된 Object·Link·Function·Action 개념을 참고한 자체 구현입니다. 팔란티어 Foundry 제품을 평가하거나 복제하지 않습니다.

## 저장소 구조

```text
datasets/manufacturing/   공통 데이터셋, 문서, 비즈니스 규칙, 데이터 생성기
common/                   LLM·DB·Agent·도구 공통 모듈
implementations/          비교 구현 10종 (B0~B9)
ontology_core/            경량 Ontology Core (개념·관계·매핑·지표·규칙·함수·행동·거버넌스, 29장~)
benchmark/                평가 질문, 정답, 평가기, 실행기, 결과
experiments/              연구 과제 5종 실험, 벤치마크·ROI(benchmark_roi, 39장), 운영(ontology_operations, 40장)
tests/                    회귀 테스트
docs/                     아키텍처, 실험 보고서, 의사결정 기록
```

## 실행 환경

- Python 3.12, Docker Compose
- Windows + WSL2 또는 Ubuntu, RAM 16~32GB 권장
- GPU 없이 외부 LLM API로 핵심 실습을 진행할 수 있습니다.

```bash
cp .env.example .env   # API 키와 DB 비밀번호를 입력
docker compose up -d   # PostgreSQL + pgvector
```

## 원칙

- 데이터는 고정 시드로 만든 synthetic dataset입니다. 실제 기업 데이터는 포함하지 않습니다.
- API 키와 `.env`는 커밋하지 않습니다.
- 실험 결과에는 모델·프롬프트·의존성 버전과 Git commit을 함께 기록합니다.
- 성공 결과뿐 아니라 실패 로그와 지원하지 않는 기능도 공개합니다.

## 라이선스

[MIT](LICENSE)
