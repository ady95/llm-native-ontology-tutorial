# metrics

MVO-4 공식 지표 (31장). 산식을 sem 뷰 위의 SQL로 적고, 규정 버전과 집계 기간 기준을 함께 둡니다.

| 파일 | 소유 부서 | 지표 |
|---|---|---|
| `quality.yaml` | 품질관리부 | 공식 불량률 (v1.0 재검사 포함, v2.0 재검사·무효 검사 제외) |
| `production.yaml` | 생산기술부 | 생산 수량, 현장 불량률 |

| 항목 | 쓰는 법 |
|---|---|
| `period`, `period_basis` | 기간을 거를 시각 열과 그 열을 고른 근거. 문서가 정하지 않으면 공식 보고서와 대조해 정합니다 |
| `dimensions` | 나눌 차원과 관계 경로(N:1 관계 ID 목록). 예: 검사 → LOT → 설비 → 라인 → 공장 |
| `ranking` | 순위를 매길 때 뺄 최소 분모와 근거 규칙 (R-03) |
| `versions` | 규정 버전별 유효 기간과 산식(`over` 개념, `where`, `numerator`, `denominator`). 기간에 맞는 버전을 자동으로 고릅니다 |
| `reconcile` | 공식 보고서 수치. `--reconcile`이 정의로 다시 계산해 대조합니다 |

```bash
python -m ontology_core.metric --list
python -m ontology_core.metric OfficialDefectRate --period 2026-11 --by equipment --top 5
python -m ontology_core.metric ProductionQuantity --period 2026-11 --by factory --sql
python -m ontology_core.metric --reconcile
```
