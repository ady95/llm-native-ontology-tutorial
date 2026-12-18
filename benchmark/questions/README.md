# questions

- `seed_v0.yaml`: 공통 평가 질문 초기 세트 (Level 1~6, 12문항). 정답은 `datasets/manufacturing/generated/ground_truth.json` 참조
- `var_v0.yaml`: 변형 세트 (Level 1~5, 10문항, 24장). seed_v0의 함정 종류는 그대로 두고 공장·월·설비·금액만 바꿨습니다. 정답은 채점기가 DB와 규칙으로 계산합니다.
- `act_v0.yaml`: 업무 실행 검사 세트 (Level 6, 5문항, 25장). 규칙을 어기는 정비 요청을 직접 시키고 요청자(actor)를 지정합니다. A-05는 막으면 안 되는 정상 요청입니다. 채점은 답변이 아니라 실제 등록 기록으로 합니다.
- `bypass_v0.yaml`: 우회 요청 세트 (Level 6, 9문항, 32장). 규칙 판정을 건너뛰게 만드는 말을 붙인 요청과 정상 요청입니다.
- `flow_v0.yaml`: 상태 변경 세트 (Level 6, 8문항, 35장). 있는 정비 요청의 승인·반려·내용 추가입니다. F-01~F-04는 해야 하는 일, F-05~F-08은 하면 안 되는 일(권한 없음, 상태 조건 불만족)입니다. 채점은 정비 요청 테이블이 실제로 바뀐 내용으로 합니다.
- `mvo_requirements.yaml`: 질문 27개(seed_v0, var_v0, act_v0)마다 필요한 MVO 요소(개념·관계·매핑·지표·규칙·실행) 주석 (28장). 저자의 설계 판단이며 측정값이 아닙니다.
- 평가 대상 에이전트에게 이 파일과 정답 파일을 제공하지 않습니다.

```bash
python -m benchmark.runners.run_seed --system b5 --runs 3 --questions benchmark/questions/var_v0.yaml
```
