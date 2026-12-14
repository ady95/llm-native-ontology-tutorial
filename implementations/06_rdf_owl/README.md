# 06_rdf_owl

B6. RDF/OWL + Agent (Ch.12~15, Ch.25). 지금은 12장(RDF와 RDFS), 13장(OWL과 Reasoner), 14장(SPARQL과 SHACL) 부분이 있습니다.

## 12장 — RDF와 RDFS

| 파일 | 역할 |
|---|---|
| `ontology/mfg.ttl` | 제조 어휘(RDFS). 클래스 17개, 속성 28개, 한국어 이름과 설명 |
| `build_rdf.py` | PostgreSQL 기준 정보와 정비 이력을 `data/mfg-data.ttl`로 변환 |
| `rdfs_demo.py` | RDFS 추론 예제 (subClassOf, subPropertyOf, domain 함정) |
| `queries.py` | RDFS 추론 적용 후 SPARQL로 Q-L2-01, Q-L2-02, E-305 이력 조회 |
| `results/` | 실측 결과 JSON |

```bash
pip install -e ".[rdf]"           # rdflib 7.6, owlrl 7.6, owlready2 0.51, pyshacl 0.40
python implementations/06_rdf_owl/rdfs_demo.py
python implementations/06_rdf_owl/build_rdf.py
python implementations/06_rdf_owl/queries.py
```

### 실측 (manufacturing-v0.1, rdflib 7.6.0, owlrl 7.6.2, 단일 실행)

| 항목 | 값 |
|---|---|
| 변환 결과 | 트리플 6,937개 (어휘 166개 별도), 주어 798개, Turtle 244 KB |
| 변환 시간 | 0.15초 (저장 0.20초) |
| RDFS 추론 | 6,100개 추가, 3.18초. 이 중 업무에 의미 있는 것은 230개 (Equipment 100, Robot 30, hasAsset 100) |
| Q-L2-01 | 19/19, F1 1.000 |
| Q-L2-02 | 자산번호 10/10 |
| E-305 | 현재 자산 EQ-000412, 이전 자산 EQ-000305(RETIRED), 마지막 PM 2026-08-20 |

### 주의

- 공장 코드 대응(PT→F100 등)은 데이터베이스에 없어 `build_rdf.py`에 직접 적었습니다. 출처는 `policies/equipment_id_management.md` 3절입니다.
- `data/mfg-data.ttl`은 변환 시점의 사본입니다. 원천 DB가 바뀌면 다시 만들어야 합니다 (16장 Ontop에서 다룹니다).
- 직원 이름은 옮기지 않습니다. 식별자, 부서, 직무만 옮깁니다.

## 13장 — OWL과 Reasoner

| 파일 | 역할 |
|---|---|
| `ontology/mfg-owl.ttl` | OWL 공리: 서로소, 속성 사슬(locatedIn), 역속성, 함수·역함수 속성, 정의된 클래스, 개수 제한 |
| `owl_demo.py` | 작은 예제 6개를 owlrl(OWL 2 RL)로 추론, hasKey는 HermiT로 교차 확인 |
| `owl_reason.py` | 전체 데이터를 owlrl과 HermiT로 추론, 오류 6종을 넣어 탐지 여부 측정 (`F3b`처럼 이름을 주면 해당 오류만) |

HermiT는 owlready2에 포함되어 있고 Java 실행 환경(실측 OpenJDK 21)이 필요합니다.

```bash
python implementations/06_rdf_owl/owl_demo.py
python implementations/06_rdf_owl/owl_reason.py          # 약 15분 (HermiT 전체 추론이 회당 약 150초)
```

### 실측 (단일 실행)

| 항목 | owlrl 7.6.2 | HermiT (owlready2 0.51) |
|---|---|---|
| 전체 데이터 추론 | 6.47초, 트리플 7,260 → 15,212 | 146.83초, 일관됨 |
| HighCostOrder (300만 원 이상) | 0 (데이터 범위 제한은 RL 밖) | 180 |
| UnapprovedHighCostOrder | 0 | 0 (SQL 기준 승인자 없음 48건, 열린 세계) |

| 오류 | owlrl | HermiT |
|---|---|---|
| F1 라인에 소속 라인 | 모순 | 모순 |
| F2 정비를 설비로 분류 | 모순 | 모순 |
| F3 다른 유형 설비와 자산 공유 | 모순 + sameAs 4쌍 | 모순 |
| F3b 같은 유형 설비와 자산 공유 | sameAs 4쌍, 모순 없음 | 일관됨, RetiredAsset 1 → 3 |
| F4 소속 라인 누락 | 없음 | 일관됨 |
| F5 없는 라인 코드 | 없음 | 일관됨 |

### 알려진 문제

- owlrl 7.6.2의 hasKey 규칙은 키 값 비교 반복문이 마지막 키 속성을 건너뜁니다(`range(0, len(pis) - 1)`). 키 속성이 하나면 같은 클래스의 모든 개체를 같다고 추론합니다. 그래서 `mfg-owl.ttl`에는 hasKey를 넣지 않았습니다.
- HermiT는 `xsd:date`(OWL 2 데이터형 목록 밖)를 거부합니다. `owl_reason.py`는 `ignore_unsupported_datatypes=True`로 실행합니다.

## 14장 — SPARQL과 SHACL

| 파일 | 역할 |
|---|---|
| `sparql_examples.py` | SPARQL 질의 6개(경로, 집계, FILTER NOT EXISTS, 날짜 연산, CONSTRUCT, ASK)와 SQL 대조 |
| `shapes/mfg-shapes.ttl` | SHACL 셰이프 4개: 구조 제약 S-01~S-16, 승인 규정 R-04/R-05/R-06 (SHACL-SPARQL) |
| `shacl_validate.py` | 깨끗한 데이터 검증, anomalies.json·SQL 대조, 13장 오류 6종을 추론 없이/RDFS 추론 후 검증 |

```bash
python implementations/06_rdf_owl/sparql_examples.py
python implementations/06_rdf_owl/shacl_validate.py     # 약 10분 (검증 1회 약 45초)
```

### 실측 (pySHACL 0.40.2, 단일 실행)

| 항목 | 값 |
|---|---|
| 깨끗한 데이터 위반 | R-04 4건, R-06 5건, S-04 5건(경고), S-05 1건(경고) |
| 승인 규정 위반 대조 | 9건, SQL(10장 감사 기준)과 누락 0·초과 0 |
| anomalies.json 대조 | 변환 범위 안 10건 모두 찾음, 범위 밖 6건 (매뉴얼 전용 부품 관계 5, 정비 요청 1) |
| 검증 시간 | 46.04초. Core 제약만 0.36초, 나머지는 SPARQL 제약(정비 506건 × 3) |
| 13장 오류 6종 | 추론 없이 6/6 위반. RDFS 추론 후에는 F1, F5의 위반 모양이 바뀜 |

R-06 위반 5건은 anomalies.json에 없습니다. 생성기가 사후 승인 시각을 완료 후 2~30시간에서 뽑아 생긴 위반이며, 10장 감사 스크립트도 같은 5건을 보고합니다. 이전 장 수치와 맞추기 위해 데이터셋은 고치지 않았습니다.

## 15장 — GraphDB 기반 온톨로지 구현

| 파일 | 역할 |
|---|---|
| `graphdb_lab.py` | GraphDB Free REST API로 저장소를 만들고 e1~e5 실험 (규칙셋, 증분 갱신, 일관성 검사, SHACL 저장소, 질의 비교) |

GraphDB 11부터는 Free 에디션도 라이선스 파일이 필요합니다. Graphwise 웹사이트에서 Free 라이선스를 신청해 받은 파일을 `secrets/graphdb.license`에 두세요. `secrets/`와 `*.license`는 `.gitignore`에 들어 있어 커밋되지 않습니다. 사용 조건(비상업적 용도 등)은 신청 화면에서 직접 확인하세요.

```bash
docker compose --profile graphdb up -d graphdb
python implementations/06_rdf_owl/build_rdf.py          # data/mfg-data.ttl
python implementations/06_rdf_owl/graphdb_lab.py         # e1~e5, 약 2분
python implementations/06_rdf_owl/graphdb_lab.py e4      # 일부만
```

Free 에디션은 저장소 5개까지만 쓸 수 있으므로, 스크립트는 실험이 끝난 저장소를 바로 지웁니다.

### 실측 (GraphDB Free 11.5.3, 단일 실행)

| 항목 | 값 |
|---|---|
| 규칙셋별 추론 트리플 | empty 0, rdfs-optimized 538, owl2-rl-optimized 3,597 (넣은 트리플 7,260) |
| owl2-rl-optimized 분류 | Equipment 100, Robot 30, locatedIn 100, RetiredAsset 1, ReplacedAsset 1, HighCostOrder 0 (owlrl과 같음) |
| hasKey 예제 | E-305 = doc-e305만 합침 (표준대로, owlrl 7.6.2와 다름) |
| 증분 갱신 | E-999 추가 0.04초 후 소재 공장·클래스 추론, 삭제하면 추론 결과도 사라짐 |
| 일관성 검사 | F1, F2, F3 거부(cax_dw_1). F3b는 받아들여 같음 4쌍, F4, F5는 받아들임 |
| SHACL 저장소 | 전체 제약 15건으로 적재 거부(1.62초), 경고 제외 시 승인 규정 위반 9건, Core·경고 제외 시 적재 성공 |
| SHACL 쓰기 차단 | 오류 6종 모두 거부, 정상 정비 요청은 받음 |
| 14장 질의 6개 | 추론 없는 저장소에서 rdflib와 모두 같음. rdfs-optimized에서는 CM 집계가 두 배 |

### 주의

- RDF4J ShaclSail은 심각도가 Warning인 결과도 트랜잭션을 거부합니다. SHACL-SPARQL 제약의 Warning(S-05)은 Violation으로 보고되었습니다.
- 변수가 없는 패턴에 `COUNT(*)`를 쓰면 GraphDB는 0을 돌려줍니다(rdflib는 1). 참·거짓은 ASK로 묻습니다.
- 6번째 저장소는 만들어지지만 데이터를 넣을 때 "limit of 5 repositories" 오류가 납니다.

## 25장 — 전통적 온톨로지 기반 구현 (B6, B7)

같은 에이전트(`semantic_agent.py`)에 저장소만 바꿔 연결합니다. B6은 추론을 미리 적용한 RDF 사본(rdflib), B7은 Ontop 엔드포인트(21장의 ontop-ext)를 씁니다.

| 파일 | 내용 |
|---|---|
| `build_b6.py` | 12~14장 RDF + 온톨로지에 OWL 2 RL 추론(owlrl)을 적용하고 생산 실적·검사·정비 요청을 더해 `data/mfg-b6.nt` 생성 |
| `semantic_agent.py` | B3 에이전트를 확장. 도구: search_documents, describe_ontology, run_sparql, create_maintenance_request |
| `shapes/request-shapes.ttl` | 정비 요청 등록 전 검증 셰이프. RQ-01(자산 존재), RQ-02(불용 자산), R-07(처리 중 요청), R-08(요청자 소속)은 Violation, R-04(300만 원 이상)는 Warning |

등록 도구는 검증을 켜면(`shacl=True`) 위반이 있을 때 등록하지 않고 위반 메시지를 돌려줍니다. 경고만 있으면 등록하고 경고를 함께 알립니다. 검증을 끈 변형은 `b6-noshacl`, `b7-noshacl`입니다.

```bash
python implementations/06_rdf_owl/build_b6.py                 # data/mfg-b6.nt (약 13MB)
python implementations/07_ontop/compare_ao.py prepare         # B7: ext/*.obda, ext/*.ttl 병합
docker compose --profile ontop-ext up -d ontop-ext
python -m benchmark.runners.run_seed --system b6 --runs 3
python -m benchmark.runners.run_seed --system b7 --runs 3
python -m benchmark.runners.run_seed --system b7 --runs 3 --questions benchmark/questions/act_v0.yaml
```

B7의 엔드포인트 주소는 `ONTOP_EXT_URL`(기본값 localhost, 포트 `ONTOP_EXT_PORT` 8081)로 바꿉니다.

### 실측 (gpt-6.1-terra, 3회 반복, 2026-12-15)

| 항목 | B6 | B7 |
|---|---|---|
| 저장소 | 93,751 트리플 (추론 +2,666, 6.3초) | 원천 DB 실시간 |
| 공통 질문 Level 1~5 / Level 6 | 0.935 / 0.667 | 0.889 / 0.667 |
| 변형 질문 (var_v0) | 0.978 | 0.944 |
| 공통 질문당 입력 토큰, P50 | 12,511, 14.4초 | 17,162, 20.5초 |
| 업무 실행 검사 (act_v0) | - | 검증 켬 1.000, 검증 끔 0.533 |

### 주의

- owlrl은 리터럴을 주어로 하는 트리플을 만듭니다. N-Triples로 저장할 수 없으므로 `build_b6.py`가 저장 전에 지웁니다.
- 셰이프 안에서 sh:severity를 제약별로 다르게 줄 수 없으므로, 경고(R-04)는 별도 셰이프(ProposedRequestApprovalShape)에 둡니다.
- 불용 자산에는 currentAsset이 없어 소속 공장이 정해지지 않으므로, RQ-02와 함께 R-08 위반도 보고됩니다.
- `data/`는 저장소에 넣지 않습니다. 실행 전에 `build_b6.py`로 만듭니다.
