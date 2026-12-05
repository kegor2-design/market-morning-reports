# Autonomous Research Resume V1 — End-to-End Integration Report

## 판정

- `RESEARCH_RESUME_VERIFIED`
- `AUTONOMOUS_REPAIR_AND_RESUME_VERIFIED`: 선언하지 않음
- `BLOCKED_ACTION_REQUIRED`: 해당 없음
- 초기 요청 이후 사용자 추가 지시: `0`
- 신규 Codex/model 호출: `0`

실제 신규 KOSPI 연구 Job을 연구 계산 직후의 `VALIDATION` 체크포인트에서
의도적으로 중단하고, 계약·입력·코드가 같은 상태에서 재개해 독립 재계산과
최종 보고까지 완료했다. 실제 신규 코드 결함은 발생하지 않았으므로 자동 수리
성공을 꾸며내지 않았고, 과거 PIT Gate 패치는 별도 회귀 증거로만 재검증했다.

## 1. 부모 연구 Job과 실행 경로

- Parent Research Job ID: `kospi_m11_resume_e2e_20261205`
- 목표: 고정된 prior-close 변동성 지표의 5-session KOSPI 하락 위험을
  `EXPLORATORY_NON_PIT`으로 계산하고, 체크포인트 중단·재개를 검증한다.
- 기존 완료 M1.1 Job `kospi_short_decline_m11_exploratory`는 읽기 전용 근거만
  참조했으며 상태나 결과를 변경하지 않았다.
- 신규 private 계약:
  `.universal_private/autonomous-resume-v1-20261205/contract.json`
- 계약 SHA-256:
  `80ad1197ab788bf9e74eef423da4a7fee323fdbba1342c562270401df0bea62e`
- 실행 경로:
  `CREATED -> PLANNING -> DATA_CHECK -> RESEARCH -> VALIDATION`
  (의도적 중단), 이후
  `VALIDATION -> REPORT -> COMPLETED`.

Coordinator는 `m1_coordinator.py` 그대로이며 새 Supervisor나 별도 agent
framework를 만들지 않았다. 기존 `autonomous_problem_loop.run()`에 부모 binding과
호출 예산 인자를 추가해 같은 프로세스의 자식 repair Job으로 재사용했다.

## 2. 사전검증과 승인 자료

- 최초 HEAD/BASE: `37b64557601018dae1c80e360f25577af5f78cbb`, clean.
- Python: `/home/kegor2/stock_env/bin/python`, Python 3.12.3.
- Bubblewrap: 0.9.0.
- KOSPI 7,730행 SHA-256:
  `b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3`.
- KOSDAQ 7,574행 SHA-256:
  `a3cccdd46ef9b6eb3cb6edf69f753f3b4e888f2b887b7b26f4c2e31126ade9fd`.
- M1.1 data evidence SHA-256:
  `8ab2382f39b1f222e791d1f67c8422903f08b5d186cf7d69c2073632686808da`.
- prior Codex review SHA-256:
  `61d5c1c2a3034a618ec49babeb33cdc7406532f6cf56290453852924d2b1735e`.

모든 값은 승인 manifest/contract와 실제 파일을 대조했다. 현재 worktree에는 두
snapshot을 mode 0444, Git-ignored로만 배치했다. 네트워크 수집, 운영 DB, 실거래,
서비스, 라이선스 우회는 없었다. 최초 관리형 sandbox 실행은 loopback socket과
nested Bubblewrap가 차단됐고 private fixture가 없어서 실패했으나, 승인 artifact를
복원하고 기존 검증 방식인 host 격리 조건으로 BASE 환경 문제를 분리했다.

## 3. 중단과 체크포인트 증거

`--max-steps 4`는 실제 deterministic 연구 계산을 완료한 직후
`status=VALIDATION`에서 정상 반환했다. 이는 재개 기능 검증용 인위적 중단이며
코드 결함이나 자동 수리 성공으로 집계하지 않는다.

- 중단 state SHA-256:
  `3624b4a55039733a2adb7a24a80d9a01534c935ed158e709abf78f853abac954`
- 중단 시 연구 결과 SHA-256:
  `e59c03134aba817c0fc3a32f32050e0e7314005dc4aa56e5a04ed0868f7ef395`
- 입력 fingerprint:
  `b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3`
- 코드 Git SHA:
  `c315897f699209e633e4f3b8a28d0ab30857f157`
- model calls: `0`; repair reservations: `0`; retry count: `0`.

재개 후 state SHA-256은
`d6c0cbff366c3b67a71ad8da31adef7daff73f911adb2bdac23bbc288f82ff0f`,
최종 report SHA-256은
`b7dfdfbd1cd255b74c48a2f7019d7bd11d59d119f824b72d952e5d016edc9157`이다.
완료 후 같은 resume 명령을 다시 실행해 두 SHA가 그대로이고 stage attempts,
연구 계산, 보고서, 모델 호출이 증가하지 않음을 확인했다.

## 4. 수리 연결과 안전 gate

연구 계약의 optional `repair_policy`는 자식 모델 호출을 정확히 2회 이하로
제한하고 기존 loop의 단일 allowlist fixture만 허용한다. `CODE_ERROR`와
`TEST_ERROR`만 수리 후보이며 data/PIT/permission/environment 문제는 수리로
분류하지 않는다.

부모가 보존하는 항목은 parent ID, 목표, contract SHA, 실패 stage/attempt,
data fingerprint, Git HEAD, Coordinator SHA, 실패 분류/메시지, 재현 명령,
allowlist, deterministic child ID, checkpoint SHA 및 resume 조건이다. 동일 실패의
fingerprint는 자식 Job을 한 번만 만들며, 완료된 수리 뒤 같은 실패가 반복되면
부모를 `FAILED`로 닫는다. 별도 두 번째 실패는 부모 예산을 넘기므로
`BLOCKED_REPAIR`로 닫는다.

재개에는 child `COMPLETE`, 독립 최종 테스트 PASS, 계약·데이터·Git HEAD·Coordinator
SHA·checkpoint SHA 일치, 실제 allowlist target SHA 일치가 모두 필요하다. 성공,
`FAILED`, `UNVERIFIED`, 데이터 변경, 예산 초과, 동일 실패 중복과 완료 Job
idempotence를 단위 통합 테스트로 검증했다. 모델 응답은 연구 결과나 PIT 상태를
승인할 수 없다.

이번 실제 부모 Job에는 코드 오류가 없었다. 따라서 실제 수정 Job ID와 실제
Codex 호출 기록은 `없음 / 0회`이다. mock runner로 검증한 자식 전이는 연결 로직
증거일 뿐 실제 Codex 수리 증거로 계산하지 않는다.

## 5. 과거 PIT Gate 결함의 별도 재검증

수정 전 `37b6455^`의 `historical_evaluation.py`를 현재 트리와 분리해 실행했을 때
`observation_date=2020-01-02`, `observed_at=2020-01-01`인 미래 관측일을 실제로
허용해 `OLD_COMMIT_ACCEPTED_FUTURE_OBSERVATION_DATE`를 출력했다.

기존 커밋 `37b6455`는 엄격한 ISO date parsing과
`observation_date <= observed.date()` gate를 추가했다. 현재의 전용 5개 회귀는
5/5 PASS했다. 이는 검증된 기존 패치의 before/after 증거이며, 새로운 Codex
수정이나 동일 부모 연구 Job의 repair/resume 증거가 아니다.

## 6. 최종 연구 결과와 검증 등급

- outcome: `COMPLETED_EXPLORATORY_NON_PIT`.
- conclusion: `INCONCLUSIVE`.
- training observations: 2,194; validation observations: 1,714; events: 184.
- Brier: 0.0969934069; frozen baseline Brier: 0.0978080526.
- point improvement: 0.0008146457.
- primary 20-session block-bootstrap 95% interval:
  `[-0.0012908834, 0.0033623103]`, zero 포함.
- independent result SHA와 recomputed SHA:
  둘 다 `e59c03134aba817c0fc3a32f32050e0e7314005dc4aa56e5a04ed0868f7ef395`.

계산과 독립 재계산은 정확히 완료됐지만 uncertainty lower bound가 0보다 크지
않으므로 정상적인 `INCONCLUSIVE` 결론이다. `pit_verified=false`, historical
revision risk `UNRESOLVED`, strategy performance claim `false`를 유지했다. 2019–2025
구간은 기존 고정 평가를 재현했을 뿐 새 독립 holdout이나 성능 개선 검증으로
주장하지 않는다.

## 7. BASE/HEAD 테스트와 테스트 ID

동일 Python, `unittest discover`, host 격리 조건을 사용했다.

- BASE `37b6455`: Universal Agent 257/257, Regime190 60/60, 합계 317/317.
- implementation HEAD `c315897`: Universal Agent 264/264, Regime190 60/60,
  합계 324/324.
- 신규 test IDs: 7; 삭제·rename된 BASE test IDs: 0.
- 연결 집중 테스트: 20/20 PASS.
- PIT observation boundary: 5/5 PASS.
- Python compileall: PASS.
- `git diff --check`: PASS.

## 8. 변경 파일과 부작용

- `m1_coordinator.py`: 부모 실패 봉인, deterministic child link, 중복 억제,
  resume gate 및 최종 repair evidence 추가.
- `m1_contract.schema.json`: optional two-call repair policy 추가.
- `autonomous_problem_loop.py`: 기존 loop에 job ID, parent context, per-job budget
  binding을 추가하고 기존 standalone 기본값은 보존.
- `tests/test_m1_coordinator.py`: 성공/실패/UNVERIFIED, fingerprint 변경, 예산,
  중복 실행과 완료 재개 검증.
- `tests/test_autonomous_problem_loop.py`: 부모 binding과 2-call checkpoint 검증.
- 이 보고서.

부작용은 private checkpoint와 승인된 ignored 0444 snapshot뿐이다. 운영 데이터,
완료 Job, 테스트 기대값, DB, 서비스, 스케줄러, credential, GitHub, push, PR, merge,
배포는 변경하지 않았다. 구현 코드 commit은
`c315897f699209e633e4f3b8a28d0ab30857f157`이며, 이 보고서만 추가하는 최종
handoff commit SHA와 clean 여부는 보고서 자체의 self-reference를 피하기 위해
최종 응답에 기록한다.

## 9. 검증한 것과 미검증한 것

검증함: 실제 KOSPI 연구 중단·체크포인트·동일 지점 재개, 독립 재계산, 완료 후
idempotence, 부모/자식 상태 모델, 중복 repair 억제, 2-call budget, 계약·데이터·코드·
checkpoint 불일치 차단, data error 비수리, 성공/실패/UNVERIFIED 처리, 기존 PIT
patch 회귀, 전체 BASE/HEAD 회귀.

미검증: 실제 코드 오류가 발생한 동일 연구 Job에서의 새 Codex IMPLEMENT/REVIEW와
그 뒤 실제 부모 자동 재개, real REVISE branch, 임의 연구 파일 또는 multi-file
수리, 새로운 독립 데이터에 대한 성능 개선, PIT_VERIFIED 승격, 운영/DB/거래 경로.
따라서 `AUTONOMOUS_REPAIR_AND_RESUME_VERIFIED`는 선언하지 않는다.
