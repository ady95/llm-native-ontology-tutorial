# evaluators

결정적 채점기. 정답은 ground_truth.json, DB 조회, 업무 규칙으로 계산하고 답변에서 설비 ID·자산번호·작업 번호·백분율을 뽑아 비교합니다.

| 파일 | 질문 세트 | 책 |
|---|---|---|
| seed_v0.py | seed_v0 (Q-로 시작) | 06장~ |
| var_v0.py | var_v0 (V-로 시작) | 24장 |

평가 실행기(`benchmark/runners/run_seed.py`)는 질문 ID 접두어로 채점기를 고릅니다.
채점 기준을 고친 뒤에는 `--rescore`로 저장된 답변만 다시 채점합니다(LLM을 다시 부르지 않음).
