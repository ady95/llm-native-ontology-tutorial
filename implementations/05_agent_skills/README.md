# 05_agent_skills

B5. Agent Skills + Agent (10장)

B3 에이전트(03_agentic_rag)와 같은 도구 4개에 [Agent Skills](https://agentskills.io/specification) 형식의 스킬 4개를 더한 구성입니다. B3와 B5의 차이는 스킬뿐입니다.

## 구성

```text
skills/
  equipment-identity/       설비 ID ↔ ERP 자산번호, 공장 코드 대응, 교체 이력 (R-10)
    SKILL.md
    scripts/resolve.py
  quality-metrics/          공식 불량률(v2), 구 기준(v1), 현장 불량률 (R-01~R-03)
    SKILL.md
    scripts/defect_rate.py
    references/metric-differences.md
  maintenance-request/      정비 요청 등록 전 절차와 사전 점검 (R-04, R-06~R-08)
    SKILL.md
    scripts/precheck.py
  maintenance-compliance/   승인 규정 위반 점검, 예방정비 주기 초과 (R-04~R-06, R-09)
    SKILL.md
    scripts/audit.py
skills_runtime.py           스킬 발견·검사·카탈로그·활성화·스크립트 실행
agent.py                    SkillsAgent (B3 Agent + load_skill, read_skill_file, run_skill_script)
experiments.py              10-3 보조 실험 (vague, bypass, dup)
results/                    보조 실험 결과
```

## 점진적 공개 구현

| 단계 | 구현 |
|---|---|
| 1. 메타데이터 | 시스템 프롬프트의 available_skills 블록에 name과 description만 넣음 |
| 2. 지침 | load_skill 도구가 SKILL.md 본문과 파일 목록을 돌려줌 |
| 3. 자원 | read_skill_file은 참고 파일 내용을, run_skill_script는 스크립트 출력만 돌려줌 |

스크립트는 저장소 루트를 PYTHONPATH로 해서 별도 프로세스로 실행합니다(60초 제한). 스킬 폴더 밖의 파일은 읽거나 실행할 수 없습니다.

## 실행

```bash
pip install -e ".[agent]"
python implementations/05_agent_skills/skills_runtime.py validate
python implementations/05_agent_skills/agent.py "지난달 공장별 불량률은?"
python benchmark/runners/run_seed.py --system b5 --runs 3
python implementations/05_agent_skills/experiments.py dup
python implementations/05_agent_skills/experiments.py vague --runs 3
python implementations/05_agent_skills/experiments.py bypass --runs 3
```

스크립트만 따로 실행할 수도 있습니다.

```bash
export PYTHONPATH=$(pwd)
python implementations/05_agent_skills/skills/equipment-identity/scripts/resolve.py E-305
python implementations/05_agent_skills/skills/quality-metrics/scripts/defect_rate.py --month 2026-11 --by equipment --top 5
python implementations/05_agent_skills/skills/maintenance-compliance/scripts/audit.py approvals --since 2026-10-01
```

## 공정성 메모

스킬은 데이터셋의 규정 문서(generated/documents/policies, business_rules/rules.yaml)를 보고 작성했습니다. 평가 질문과 정답 파일은 스킬에 넣지 않았습니다. 다만 작성자가 평가 질문을 알고 있었다는 한계가 있습니다. 실제 기업에서는 스킬 작성자가 앞으로 들어올 질문을 모두 알 수 없습니다. 10-3에서 이 한계를 다룹니다.
