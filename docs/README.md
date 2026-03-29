# ENG Word Collector - 문서

이 폴더는 프로젝트의 핵심 설계, 운영, QA 문서를 포함합니다.

## 문서 구조

### 핵심 문서 (필독)
| 문서 | 내용 |
|------|------|
| `project_scope_and_goals.md` | 프로젝트 배경, 목적, 범위, 제약조건 |
| `storage_and_dedup.md` | 저장 구조, 중복 제거 알고리즘 |
| `workflow_and_states.md` | 전체 워크플로우, 상태 전이 |
| `implementation_structure.md` | 폴더 구조, 기술 스택 |

### 운영 문서
| 문서 | 내용 |
|------|------|
| `operations_runbook.md` | 운영 절차, 장애 대응 |
| `testing_and_qa.md` | QA 방식, 검증 패턴 |
| `source_strategy.md` | 데이터 소스 계층, 우선순위 |

### 상세 문서
| 문서 | 내용 |
|------|------|
| `tokenization_and_normalization.md` | 토큰화, 정규화, 티어링 정책 |
| `ai_and_script_role_split.md` | LLM/에이전트와 스크립트 역할 분리 |
| `omission_crosswalk.md` | 원본 설계서 대비 누락 0% 대조표 |

## QA 문서 (/qa)

`qa/` 폴더는 QA 검증 보고서와 관련 자료를 포함합니다.

- `QA_SUMMARY.md` - QA 검증 요약
- `QA_VERIFICATION_REPORT.md` - 상세 검증 보고서
- `QA_CODE_REFERENCES.md` - 코드 참조 가이드
- `PLAN_CODE_DIFFERENCE_REPORT.md` - PLAN-코드 차이 분석

## 사용 방식

1. 프로젝트를 시작할 때: `CLAUDE.md` 먼저 읽기
2. 세부 사항이 필요할 때: 해당 `docs/*.md` 참조
3. QA/검증 관련: `docs/qa/*.md` 참조

---

**참고**: `CLAUDE.md`가 프로젝트 루트에 있어야 합니다.
