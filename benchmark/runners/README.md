# runners

| 파일 | 용도 | 책 |
|---|---|---|
| run_seed.py | 시스템 하나를 질문 세트로 실행하고 채점해 results/에 저장. `--rescore`로 저장된 답만 다시 채점 | 06장~ |
| report.py | results/의 지정 파일을 같은 규칙으로 재집계해 results/report.md 생성 (새 측정 없음) | 27장 (29장부터 MVO 행 추가) |
| mvo_coverage.py | questions/mvo_requirements.yaml을 집계해 요소별·필요 단계별 질문 수 출력 | 28장 |

```bash
python benchmark/runners/run_seed.py --system b3 --runs 3
python benchmark/runners/run_seed.py --system b3 --runs 3 --questions benchmark/questions/var_v0.yaml
python benchmark/runners/report.py
```

- 지연시간 P50·P95는 정렬한 값에서 round(q×(n-1))번째 값을 쓴다. 값이 짝수 개면 중앙값과 0.1초 안팎 다를 수 있다.
- report.py의 RESULTS가 보고서에 들어가는 결과 파일 목록이다. 다시 측정했다면 이 목록의 파일 이름을 바꾼다.
- report.py의 ARTIFACTS는 시스템별로 사람이 쓴 지식 파일 목록이다(27-3).
