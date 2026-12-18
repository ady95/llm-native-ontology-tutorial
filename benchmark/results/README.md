# results

공통 질문(seed_v0) 평가 결과. 한 줄이 질문 하나의 실행 기록이다(답변 원문, 점수, 채점 근거, 도구 사용, 토큰, 지연시간).

| 파일 | 시스템 | 책 |
|---|---|---|
| b1_20261211-143615.jsonl | B1 Basic RAG | 06-2 |
| b1-adv_20261211-143816.jsonl | B1 개선판 (Hybrid + Reranking) | 06-4 |
| b2-local_20261211-153458.jsonl | B2 GraphRAG Local Search | 07-2 |
| b2-global_20261211-154257.jsonl | B2 GraphRAG Global Search | 07-2 |
| b3_20261211-144024.jsonl | B3 Agentic RAG + SQL | 08-2 |
| b4_20261211-170948.jsonl | B4 LLM-wiki + Agent | 09-2 |
| b5_20261211-174529.jsonl | B5 Agent Skills + Agent | 10-2 |
| ao_20261214-191242.jsonl | NVIDIA Auto Ontology v1.4.0 (자동 생성만) | 20-2 |
| ao_20261214-192103.jsonl | NVIDIA Auto Ontology v1.4.0 (정의 2개 인증 후) | 20-2 |
| b0-fixed_20261214-230137.jsonl | B0 고정 SQL (사람이 작성, LLM 없음, 1회) | 23-2 |
| b0_20261214-230146.jsonl | B0 Text-to-SQL (스키마 + 예시 행) | 23-2 |
| b1_20261214-230739.jsonl | B1 Basic RAG 재측정 (23장, 같은 날 비교용) | 23-2 |
| b3_20261214-230937.jsonl | B3 Agentic RAG + SQL 재측정 (23장, 같은 날 비교용) | 23-2 |
| b0-fixed_var_v0_20261214-233717.jsonl | B0 고정 SQL (변형 세트 var_v0) | 24-2 |
| b0_var_v0_20261214-233718.jsonl | B0 Text-to-SQL (변형 세트 var_v0) | 24-2 |
| b1_var_v0_20261214-234123.jsonl | B1 Basic RAG (변형 세트 var_v0) | 24-2 |
| b2-local_var_v0_20261214-234337.jsonl | B2 GraphRAG Local (변형 세트 var_v0) | 24-2 |
| b3_var_v0_20261214-234933.jsonl | B3 Agentic RAG + SQL (변형 세트 var_v0) | 24-2 |
| b4_var_v0_20261214-235634.jsonl | B4 LLM-wiki (변형 세트 var_v0) | 24-2 |
| b5_var_v0_20261215-000008.jsonl | B5 Agent Skills (변형 세트 var_v0) | 24-2 |
| b6_20261215-012741.jsonl | B6 RDF/OWL + Agent | 25-2 |
| b6_var_v0_20261215-013909.jsonl | B6 RDF/OWL + Agent (변형 세트 var_v0) | 25-2 |
| b7_20261215-020447.jsonl | B7 Ontop + Agent | 25-2 |
| b7_var_v0_20261215-021906.jsonl | B7 Ontop + Agent (변형 세트 var_v0) | 25-2 |
| b7-noshacl_20261215-022646.jsonl | B7 검증 끔 (Level 6만) | 25-3 |
| b3_act_v0_20261215-023108.jsonl | B3 (업무 실행 검사 act_v0) | 25-3 |
| b5_act_v0_20261215-023340.jsonl | B5 (업무 실행 검사 act_v0) | 25-3 |
| b7-noshacl_act_v0_20261215-023653.jsonl | B7 검증 끔 (업무 실행 검사 act_v0) | 25-3 |
| b7_act_v0_20261215-023903.jsonl | B7 검증 켬 (업무 실행 검사 act_v0) | 25-3 |
| b8_20261215-071927.jsonl | B8 Auto Ontology + Agent (인증 정의 2개) | 26-2 |
| b8_var_v0_20261215-073512.jsonl | B8 (변형 세트 var_v0) | 26-2 |
| b8-nocert_20261215-075352.jsonl | B8, 인증 정의를 지운 상태 | 26-2 |
| b8_act_v0_20261215-074746.jsonl | B8 (업무 실행 검사 act_v0) | 26-3 |
| mvo1_20261217-013251.jsonl | MVO-1 개념 (공통) | 29-4 |
| mvo1_var_v0_20261217-014443.jsonl | MVO-1 (변형 세트 var_v0) | 29-4 |
| mvo1_act_v0_20261217-015322.jsonl | MVO-1 (업무 실행 검사 act_v0) | 29-4 |
| mvo2_20261217-015650.jsonl | MVO-2 개념 + 관계 (공통) | 29-4 |
| mvo2_var_v0_20261217-020847.jsonl | MVO-2 (변형 세트 var_v0) | 29-4 |
| mvo2_act_v0_20261217-021738.jsonl | MVO-2 (업무 실행 검사 act_v0) | 29-4 |
| b3_20261217-022100.jsonl | B3 같은 날 재측정 (MVO-0 기준선, 공통) | 29-4 |
| b3_var_v0_20261217-023204.jsonl | B3 같은 날 재측정 (변형 세트) | 29-4 |
| b3_act_v0_20261217-023859.jsonl | B3 같은 날 재측정 (업무 실행 검사) | 29-4 |
| b3_20261217-081414.jsonl | B3 재측정 (공통, 30장 MVO-3과 같은 날) | 30-4 |
| b3_var_v0_20261217-084908.jsonl | B3 재측정 (변형 세트 var_v0) | 30-4 |
| b3_act_v0_20261217-091247.jsonl | B3 재측정 (업무 실행 검사 act_v0) | 30-4 |
| mvo2_20261217-082455.jsonl | MVO-2 재측정 (공통, 30장) | 30-4 |
| mvo2_var_v0_20261217-085634.jsonl | MVO-2 재측정 (변형 세트 var_v0) | 30-4 |
| mvo2_act_v0_20261217-091451.jsonl | MVO-2 재측정 (업무 실행 검사 act_v0) | 30-4 |
| mvo3_20261217-083721.jsonl | MVO-3 개념 + 관계 + 매핑 (공통) | 30-4 |
| mvo3_var_v0_20261217-090516.jsonl | MVO-3 (변형 세트 var_v0) | 30-4 |
| mvo3_act_v0_20261217-091755.jsonl | MVO-3 (업무 실행 검사 act_v0) | 30-4 |
| b3_20261217-125813.jsonl | B3 재측정 (공통, 31장 MVO-4와 같은 날) | 31-4 |
| b3_var_v0_20261217-132757.jsonl | B3 재측정 (변형, 31장) | 31-4 |
| b3_act_v0_20261217-134748.jsonl | B3 재측정 (업무 실행, 31장) | 31-4 |
| mvo3_20261217-130854.jsonl | MVO-3 재측정 (공통, 31장) | 31-4 |
| mvo3_var_v0_20261217-133502.jsonl | MVO-3 재측정 (변형, 31장) | 31-4 |
| mvo3_act_v0_20261217-135007.jsonl | MVO-3 재측정 (업무 실행, 31장) | 31-4 |
| mvo4_20261217-132020.jsonl | MVO-4 개념 + 관계 + 매핑 + 지표·규칙 (공통) | 31-4 |
| mvo4_var_v0_20261217-134237.jsonl | MVO-4 (변형 세트 var_v0) | 31-4 |
| mvo4_act_v0_20261217-135218.jsonl | MVO-4 (업무 실행 검사 act_v0) | 31-4 |
| b3_20261217-150955.jsonl | B3 재측정 (공통, 32장 MVO-5와 같은 시간대) | 32-4 |
| b3_var_v0_20261217-160319.jsonl | B3 재측정 (변형, 32장) | 32-4 |
| b3_act_v0_20261217-163826.jsonl | B3 재측정 (업무 실행, 32장) | 32-4 |
| b3_bypass_v0_20261217-165333.jsonl | B3 (우회 요청 bypass_v0) | 32-3 |
| mvo4_20261217-152017.jsonl | MVO-4 재측정 (공통, 32장) | 32-4 |
| mvo4_var_v0_20261217-161047.jsonl | MVO-4 재측정 (변형, 32장) | 32-4 |
| mvo4_act_v0_20261217-164051.jsonl | MVO-4 재측정 (업무 실행, 32장) | 32-4 |
| mvo4_bypass_v0_20261217-165731.jsonl | MVO-4 (우회 요청 bypass_v0) | 32-3 |
| mvo5_20261217-152758.jsonl | MVO-5 개념 + 관계 + 매핑 + 지표·규칙 + 행동 (공통) | 32-4 |
| mvo5_var_v0_20261217-161600.jsonl | MVO-5 (변형 세트 var_v0) | 32-4 |
| mvo5_act_v0_20261217-164318.jsonl | MVO-5 (업무 실행 검사 act_v0) | 32-4 |
| mvo5_bypass_v0_20261217-170225.jsonl | MVO-5 (우회 요청 bypass_v0) | 32-3 |
| mvo5-mcp_act_v0_20261217-165129.jsonl | MVO-5, 도구를 MCP 서버에서 받음 (업무 실행) | 32-2 |
| mvo5-mcp_bypass_v0_20261217-170627.jsonl | MVO-5, 도구를 MCP 서버에서 받음 (우회 요청) | 32-2, 32-3 |
| mvo5-nolookup_20261217-153628.jsonl | 제거 실험: 정의 조회 뺌 (공통) | 32-4 |
| mvo5-nolookup_var_v0_20261217-162124.jsonl | 제거 실험: 정의 조회 뺌 (변형) | 32-4 |
| mvo5-nolookup_act_v0_20261217-164522.jsonl | 제거 실험: 정의 조회 뺌 (업무 실행) | 32-4 |
| mvo5-nomap_20261217-154322.jsonl | 제거 실험: 매핑 노출 뺌 (공통) | 32-4 |
| mvo5-nomap_var_v0_20261217-162547.jsonl | 제거 실험: 매핑 노출 뺌 (변형) | 32-4 |
| mvo5-nomap_act_v0_20261217-164701.jsonl | 제거 실험: 매핑 노출 뺌 (업무 실행) | 32-4 |
| mvo5-norule_20261217-155210.jsonl | 제거 실험: 지표·규칙 도구 뺌 (공통) | 32-4 |
| mvo5-norule_var_v0_20261217-163122.jsonl | 제거 실험: 지표·규칙 도구 뺌 (변형) | 32-4 |
| mvo5-norule_act_v0_20261217-164938.jsonl | 제거 실험: 지표·규칙 도구 뺌 (업무 실행) | 32-4 |
| b3_20261218-164459.jsonl | B3 (공통), 34장 같은 시간대 | 34-3 |
| b3_var_v0_20261218-172017.jsonl | B3 (변형) | 34-3 |
| b3_act_v0_20261218-174347.jsonl | B3 (업무 실행) | 34-3 |
| mvo5_20261218-165556.jsonl | MVO-5 (공통), 34장 같은 시간대 | 34-3 |
| mvo5_var_v0_20261218-172709.jsonl | MVO-5 (변형) | 34-3 |
| mvo5_act_v0_20261218-174617.jsonl | MVO-5 (업무 실행) | 34-3 |
| mvo5_bypass_v0_20261218-175247.jsonl | MVO-5 (우회 요청) | 34-3 |
| b9_20261218-170358.jsonl | B9 객체 API (공통) | 34-3 |
| b9_var_v0_20261218-173225.jsonl | B9 객체 API (변형) | 34-3 |
| b9_act_v0_20261218-174825.jsonl | B9 객체 API (업무 실행) | 34-3 |
| b9_bypass_v0_20261218-175656.jsonl | B9 객체 API (우회 요청) | 34-3 |
| b9-sql_20261218-171209.jsonl | B9-sql 객체 API + SQL (공통) | 34-3 |
| b9-sql_var_v0_20261218-173818.jsonl | B9-sql (변형) | 34-3 |
| b9-sql_act_v0_20261218-175030.jsonl | B9-sql (업무 실행) | 34-3 |
| report.md | 위 파일들을 재집계한 결과 보고서 (runners/report.py가 생성. 29장부터 MVO 행 추가) | 27장~ |

측정 조건: 2026-12-11(20장·23장 파일은 2026-12-14, 25·26장 파일은 2026-12-15), 3회 반복, LLM gpt-6.1-terra(OpenAI API), 임베딩 bge-m3, 리랭커 bge-reranker-v2-m3. B2는 Microsoft GraphRAG 3.3.0. 34장 파일(2026-12-18)부터 각 행에 도구 이름과 인자(trace)를 기록한다.

점수는 채점 기준을 고친 뒤 다시 채점한 값이다(Q-L3-01 수치 오판 보정, Q-L5-02 정답을 규칙 기반으로 계산). 2026-12-11(10장)에는 설비 ID 정규식이 한글 조사가 붙은 ID("E-305를")를 놓치던 문제를 고치고 모든 파일을 다시 채점했다. 바뀐 값: B1-adv 0.145 → 0.148, B2 Local 0.165 → 0.168. 2026-12-15(24장)에는 var_v0 채점기가 "판별할 수 없다"면서 설비를 언급만 한 V-L5-01 답을 정답으로 세던 문제를 고쳤다. 바뀐 값: b0 변형 세트 0.280 → 0.247. 같은 날(25장) act_v0의 A-01 기준을 고쳤다(evaluators/README.md 참조). 바뀐 값: B5 0.800 → 1.000.

B8 결과의 ao_calls 항목은 Auto Ontology 호출 기록이다(보낸 질문, 실행한 SQL, 행 수, 걸린 시간). B6·B7 결과의 gate 항목은 등록 전 SHACL 검증 기록이다(대상 자산, 통과 여부, 위반, 경고).

다시 채점하려면:

```bash
python -m benchmark.runners.run_seed --rescore benchmark/results/b3_20261211-144024.jsonl
```

실행 로그(*.log)는 저장소에 넣지 않는다.
