# mappings

MVO-3 매핑 (30장). 개념과 관계가 실제 데이터의 어디에 있는지 적습니다. 이 정의로 `sem` 스키마의 뷰를 만듭니다.

| 파일 | 소유 부서 | 내용 |
|---|---|---|
| `production.yaml` | 생산기술부 | 공장 코드 대응표, 공장·라인·설비·제품·LOT·설비 교체, 설비-자산 식별자 규칙 |
| `asset.yaml` | 생산기술부 | 자산, 부품 |
| `quality.yaml` | 품질관리부 | 검사(최초·재검사·무효), 불량, 불량 코드 |
| `maintenance.yaml` | 설비관리팀 | 정비 작업(예방·사후·긴급), 정비 요청, 승인 |
| `organization.yaml` | 생산기술부 | 부서, 직원, 공장장 |

| 항목 | 쓰는 법 |
|---|---|
| `code_maps` | 시스템마다 다른 코드의 대응표 (MES PT = ERP F100). `sem.code_<id>` 뷰가 됩니다 |
| `concepts` | 개념의 원천 테이블, 키, 내보낼 열, 행 조건. 하위 개념은 `table` 없이 `filter`로 상위 개념 뷰를 거릅니다. 원천 열 이름이 바뀌면 `rename: {의미 계층 열: 원천 열}`로 적어 규칙·지표가 쓰는 이름은 그대로 둡니다 (39장) |
| `relationships` | N:1·1:1은 `column`으로 출발 개념 뷰에 붙이고, 1:N·N:M은 `sem.<관계 ID>` 짝 목록 뷰가 됩니다. `fk`(같은 테이블의 열) 또는 `sql`(source, target을 돌려주는 SELECT) 중 하나로 적습니다 |
| `evidence` | 같은 사실을 담은 다른 출처. `--check`가 공식 매핑과 대조해 다른 값과 빈 값을 보여 줍니다 |

매핑이 없는 개념 중 공식 불량률과 현장 불량률은 MVO-4(31장)의 지표 정의(`metrics/`)로 계산합니다. 교대와 가동률은 아직 정의가 없습니다.

```bash
python -m ontology_core.semantic --sql              # 만들 SQL 확인 (DB 불필요)
python -m ontology_core.semantic --apply            # sem 뷰 생성
python -m ontology_core.semantic --check            # 데이터 위 검사
python -m ontology_core.semantic --resolve E-305    # 식별자 해석
```
