# 07_ontop

B7. Ontop + Agent (Ch.16, Ch.25). 지금은 16장(가상 지식 그래프) 부분이 있습니다.

## 16장 — GraphDB 없는 온톨로지, Ontop

| 파일 | 역할 |
|---|---|
| `input/mfg.obda` | Ontop 매핑 21개. 12장 `build_rdf.py`와 같은 IRI·술어가 나오도록 작성 |
| `input/ontop.properties` | JDBC 드라이버 이름만. 접속 정보는 `docker-compose.yml`의 `ONTOP_DB_*` 환경 변수 |
| `prepare.py` | PostgreSQL JDBC 드라이버(42.7.15) 다운로드, 12·13장 온톨로지를 합쳐 `input/ontology.ttl` 생성 |
| `ontop_lab.py` | 같은 SPARQL을 Ontop과 Turtle 사본(추론 없음/RDFS 추론)에 보내 비교, 추론 반영, 생성 SQL, 실시간성 |
| `results/` | 실측 결과 JSON |

```bash
pip install -e ".[rdf]"
python implementations/07_ontop/prepare.py
docker compose --profile ontop up -d ontop          # http://localhost:8080/sparql
python implementations/06_rdf_owl/build_rdf.py      # 비교용 Turtle 사본
python implementations/07_ontop/ontop_lab.py
```

`ONTOP_DEV_MODE`를 켜 두었으므로 `/ontop/reformulate`로 SPARQL이 바뀐 SQL을 볼 수 있습니다. 운영에서는 끄십시오.

### 실측 (Ontop 5.5.0, PostgreSQL 16)

| 항목 | 값 |
|---|---|
| 시작 | 5.3초. OWL 2 QL 밖의 공리(속성 사슬, 정의된 클래스, 개수 제한, xsd:boolean range)는 경고 후 무시 |
| 추론 반영 | Equipment 100, Robot 30, hasAsset 101, replaces 1 / locatedIn 0, RetiredAsset 0, HighCostOrder 0 |
| 질의 11개 | RDFS 추론을 적용한 사본과 9개 일치. 경로 반복(`replacedBy*`)은 오류, 날짜 연산 FILTER는 오류 없이 0건 |
| 집계 함정 | 추론이 있으면 `(currentAsset|hasAsset)` 경로가 같은 행을 두 번 셈 (F100 CM 109 → 218) |
| 실시간성 | PostgreSQL에 PM 기록 1행을 넣자 Ontop은 즉시 반영(응답 0.028초), 사본은 재변환 전까지 E-305를 PM 초과로 답함. 실험 행은 삭제 |

### 주의

- `ontop_lab.py`는 실시간성 실험을 위해 `cmms.maintenance_order`에 `MO-LIVE-TEST` 행을 넣었다가 지웁니다.
- 매핑의 정규식 조인(자산명 → 설비 ID)은 SQL에 그대로 들어가므로 데이터가 커지면 성능에 영향을 줍니다.

## 21장 — Ontop과 Auto Ontology 비교

16장 매핑에 품질 확장(`ext/quality.ttl`, `ext/quality.obda`)을 더한 별도 엔드포인트(`ontop-ext`, 포트 8081)를 띄우고, 같은 질문 5개를 Auto Ontology(08_auto_ontology) 결과와 비교합니다.

```bash
python implementations/07_ontop/compare_ao.py prepare     # input/에 병합 매핑·온톨로지 생성
docker compose --profile ontop-ext up -d ontop-ext
python implementations/07_ontop/compare_ao.py run         # results/compare_ao_<시각>.json
python implementations/07_ontop/schema_change.py          # 스키마 변경 실험 (Auto Ontology 스택 필요)
```

### 실측 (Ontop 5.5.0, Auto Ontology v1.4.0)

| 항목 | Ontop | Auto Ontology |
|---|---|---|
| 질문 5개 정답 | 5/5 (SPARQL을 사람이 작성) | 인증 전 2개 전원 정답, 인증 후 4개 전원 정답(Q-L3-01은 3회 중 2회) |
| 응답 | 9.7~85.0ms | 6~17초 |
| plant_code 이름 변경 직후 | HTTP 500으로 실패, 같은 연결의 다음 질의도 트랜잭션 중단 오류 | 오류 없이 오답 328,610 (재수집 전) |
| 대응 | 매핑 수정 필요 (재시작만으로는 계속 실패) | 재수집 7.5초 후 정답. 인증된 SQL 정의는 옛 열 이름 그대로 남음 |

### 주의

- `schema_change.py`는 `mes.line.plant_code`를 `plant_cd`로 잠시 바꿨다가 `finally`에서 되돌립니다. 중간에 강제 종료했다면 열 이름을 직접 확인하십시오.
- 실험 중 Auto Ontology 재수집을 두 번 실행합니다.

## 25장 — 정비 요청 매핑 추가 (B7)

B7이 처리 중인 정비 요청(R-07)을 검증할 수 있도록 `cmms.maintenance_request`를 매핑했습니다.

| 파일 | 내용 |
|---|---|
| `ext/request.ttl` | mfg:MaintenanceRequest 클래스, requestStatus, estimatedCostKrw, reason 속성 |
| `ext/request.obda` | maintenance-request 매핑 (IRI id:request/{request_id}) |

`compare_ao.py prepare`는 이제 `ext/` 아래의 모든 .obda와 .ttl을 합쳐 `input/`에 씁니다. 매핑을 추가한 뒤에는 prepare를 다시 실행하고 ontop-ext를 재시작합니다.
