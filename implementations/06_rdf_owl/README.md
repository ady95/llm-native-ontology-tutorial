# 06_rdf_owl

B6. RDF/OWL + Agent (Ch.12~15, Ch.25). 지금은 12장(RDF와 RDFS) 부분만 있습니다.

## 12장 — RDF와 RDFS

| 파일 | 역할 |
|---|---|
| `ontology/mfg.ttl` | 제조 어휘(RDFS). 클래스 17개, 속성 28개, 한국어 이름과 설명 |
| `build_rdf.py` | PostgreSQL 기준 정보와 정비 이력을 `data/mfg-data.ttl`로 변환 |
| `rdfs_demo.py` | RDFS 추론 예제 (subClassOf, subPropertyOf, domain 함정) |
| `queries.py` | RDFS 추론 적용 후 SPARQL로 Q-L2-01, Q-L2-02, E-305 이력 조회 |
| `results/` | 실측 결과 JSON |

```bash
pip install -e ".[rdf]"           # rdflib 7.6, owlrl 7.6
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
