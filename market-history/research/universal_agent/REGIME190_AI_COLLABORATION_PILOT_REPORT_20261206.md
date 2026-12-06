# Regime190 AI Research Collaboration Pilot — Final Report

## 1. 범위와 결론

- Job: `regime190_ai_collaboration_pilot_20261206`
- BASE: `7a20fef931ed6f3370604b69eb611d255521a95b`
- 분류: `EXPLORATORY_NON_PIT`
- 실제 Codex CLI 호출: 6/6, 모두 기존 인증 CLI, 호출당 상한 90초
- 실행 실험: 1/2
- 사용자 추가 지시: 승인 뒤 0회

첫 가설인 `momentum20`과 `relative_kosdaq20`의 공동 하위 3분위 신호는 사전
정의한 폴드별 조건을 충족하지 못해 `REJECTED_EXPLORATORY`다. fold 1의 높은
행 단위 lift는 독립 급락 사건 1개에 집중됐고 fold 2에서는 선택 셀 양성이 0건이었다.
따라서 예측 신호의 가치, 일반화 또는 전환 탐지 성과는 입증되지 않았다.

프로세스 판정은 다음과 같다.

- `AI_COLLABORATION_VERIFIED`: **YES**. 별도 Researcher/Reviewer 호출이 있었고
  Reviewer 비판이 모집단, purge, 사건 군집, 성공 판정과 후속 중단에 반영됐다.
- `AUTONOMOUS_RESEARCH_COMPLETED`: **YES, bounded workflow only**. 승인된 범위의
  실험, 격리 실행, 독립 재계산 및 최종 비판을 완료했다. 과학적 성공을 뜻하지 않는다.
- `ADAPTIVE_RESEARCH_VERIFIED`: **NO**. 결과에 따른 후속 판단은 수행했으나 두 번째
  실험은 실행하지 않았다.
- `BLOCKED_ACTION_REQUIRED`: 현재 pilot 완료 판정에는 **NO**. 다만 confirmatory
  연구는 PIT 검증 자료와 untouched holdout 없이는 진행할 수 없다.

## 2. 데이터와 고정 계약

승인된 로컬 KOSPI/KOSDAQ 종가 snapshot에서 기존 Agent 4.3의 다섯 특징
`momentum5`, `momentum20`, `volatility20`, `drawdown60`,
`relative_kosdaq20`만 허용했다. 연구 가설은 이 중 `momentum20`과
`relative_kosdaq20`만 사용했다. target은 기존 `crash20`이며 재라벨하지 않았다.

- fold 1: train 2005–2011, validation 2012–2014
- fold 2: train 2005–2014, validation 2015–2017
- 각 경계: 20 session horizon trim/embargo
- 과거 구간은 이미 조사됐으므로 독립 holdout이 아니다.
- 190개 지표 중 PIT verified/공식 backtest eligible은 모두 0이다.
- Indicator 116은 4,204개 paired date 증거가 있지만 공개 시각·vintage와 실행
  원천 계약이 부족해 실험 입력에서 제외했다.

경계 재계산에서 fold 1/2의 마지막 train 목표창은 각각 2011-12-29와
2014-12-30에 끝났고 첫 validation은 각각 2012-01-02와 2015-01-02였다.
두 경계 모두 정확히 20개 session이 분리됐다. staged 행 수는 각 날짜 구간의 전체
관측치에서 horizon 20행을 뺀 수와 정확히 같아 사후 Regime190 membership 필터가
없었음도 확인했다.

## 3. 실제 AI 호출과 역할

| # | 역할 | 결과 | 응답 SHA-256 |
|---:|---|---|---|
| 1 | Researcher 가설 제안 | verified | `88dad9497f2f546a59e245abbe63fdbebd79c69d5c3a767b577da736c5e60d54` |
| 2 | 독립 Reviewer 비판 | `REVIEW_REQUIRED` | `fd25f84eda3e9409cbac026c4f799709293d2240036c67b27046b590172eb05c` |
| 3 | Reviewer 반영 계획 | 최초 host gate mismatch, 동일 응답 결정적 재검증 verified | `4ea7f9fc0320e0bc76eb4a4fa313d18bc534585e2784cedc7bf4e51e0ced74ef` |
| 4 | 실험 코드 구현 | verified | `05bd5eb8aa687dc7a1c2f322c014410859d7b412fd1756c79da23626c5dfcfc5` |
| 5 | 결과 분석·후속 판단 | `NEW_HYPOTHESIS_REQUIRED` | `491b25341590fec22b40dec638c26d64b8bfaf20a85d6ee9d9ccf6afac06c4d0` |
| 6 | 독립 최종 Reviewer | `EXPLORATORY_ONLY` | `00068c1a499ec2544851ec80ab98755ec565914e59d71d73e6f5dd448e6b63b9` |

모든 request는 외부 호출 전에 예약됐고 입력·schema·응답 hash를 private Job에
보존했다. 실패하거나 종료가 불확실한 호출의 재실행은 없었다. 3번 호출은 정상
응답을 반환했으나, 계획이 “no logistic regression”이라고 명시한 부정문을 기존
gate가 logistic 사용 제안으로 오인했다. 응답을 재호출하지 않고 오탐 판정만
수정해 대상 회귀 테스트를 추가했으며, 동일한 보존 응답이 이후 host gate를 통과했다.

## 4. AI 간 의견 차이와 계획 변경

초기 Researcher는 두 특징의 공동 하위 3분위가 각 validation의 무조건 발생률보다
높고, 각 셀 30행 이상 및 pooled lift > 1.25이면 지지된다는 행 단위 기준을 냈다.
Reviewer는 20-session 중첩 라벨에서 30행이 독립 증거 30개가 아니며, 사후
Regime190 membership, 목표창 경계, 탐색 다중성 및 pooled 결과가 폴드 이질성을
가릴 수 있다고 비판했다.

이에 실행 전에 다음을 변경·동결했다.

1. 사후 Regime190 필터를 제거하고 모든 eligible 관측치를 모집단으로 고정했다.
2. 목표창과 validation 경계가 닿는 train 행을 제거하고 20-session 경계를 검증했다.
3. 결측, nearest-rank tertile, 동률·경계·범위 밖 값 처리 규칙을 고정했다.
4. 각 fold의 셀 행/양성, 무조건 발생률, risk difference, lift를 따로 보고했다.
5. 겹치거나 맞닿는 양성 forward window를 하나의 사건으로 군집화했다.
6. 선택 셀의 독립 사건이 fold당 10개 미만이면 성공이 아니라 `INSUFFICIENT`로 했다.
7. pooled lift가 개별 fold 실패를 덮지 못하게 했다.
8. 모든 결과를 descriptive `EXPLORATORY_NON_PIT`로 제한했다.

## 5. 실험과 독립 재계산

생성 코드는 Bubblewrap의 no-network/no-home 환경에서 두 fold 모두 exit 0이었고,
validation label은 코드에서 봉인됐다. 출력은 `date,probability` 계약을 모두
통과했다. 별도 재계산의 예측 확률 최대 절대차는 두 fold 모두 0이었다.

| 지표 | fold 1 | fold 2 |
|---|---:|---:|
| validation 행 | 720 | 717 |
| 전체 양성 행 | 12 | 4 |
| 공동 하위 셀 행 | 43 | 48 |
| 공동 하위 셀 양성 행 | 4 | 0 |
| 셀 발생률 | 9.3023% | 0.0000% |
| 전체 발생률 | 1.6667% | 0.5579% |
| risk difference | +7.6357%p | -0.5579%p |
| lift | 5.5814 | 0.0000 |
| 선택 셀 독립 사건 | 1 | 0 |
| 전체 독립 사건 | 2 | 1 |
| 후보 Brier - baseline Brier | +0.0057421 | +0.0022508 |

pooled 선택 셀은 91행 중 4양성으로 4.3956%, 전체는 1,437행 중 16양성으로
1.1134%, lift 3.9478이었다. 그러나 fold 2가 명시적으로 실패했고 선택 셀의 사건
수도 1/0이므로 pooled lift는 가설을 구제하지 않는다. 기존 엔진의 Brier 비교도
두 fold 모두 baseline보다 악화됐다. Brier는 원래 셀 발생률 기각 조건의 보조 증거일
뿐이며, 정식 기각 근거는 fold 2 셀 발생률이 전체 발생률보다 높지 않았다는 점이다.

## 6. 후속 실험 판단

호출 5 Researcher는 코드 수리가 아니라 새 가설이 필요하다고 판단했다. 남은 호출은
1회였고, 별도 가설의 사전등록, 구현, 독립 검증을 모두 한 호출로 충족할 수 없었다.
같은 희소 사건에서 임계값·bin을 다시 찾는 것은 결과 후 적응 및 과적합이므로 두 번째
실험을 실행하지 않았다. 호출 6 Reviewer도 이 중단을 승인했다.

향후 별도 승인 Job은 untouched chronological holdout과 PIT-audited 입력을 먼저
확보하고, 평가 결과를 보기 전에 genuinely distinct 가설과 사건 단위 기준을 봉인해야
한다. 현재 데이터에서 추가 post-hoc 탐색을 독립 성능으로 승격해서는 안 된다.

## 7. 검증, 회귀와 불변성

- HEAD: Universal Agent 271/271, Regime190 60/60, 합계 331/331 PASS.
- BASE `7a20fef`: 동일 환경에서 271/271 + 60/60, 합계 331/331 PASS.
- BASE/HEAD test ID: Universal 271개와 Regime190 60개 모두 집합 hash 동일,
  삭제·rename·누락 0.
- targeted adapter regression: PASS.
- `git diff --check`: PASS.
- 기존 완료 Job 변경: 0. 연구 시작 뒤 `.universal_private` 변경 파일은 신규 Job
  경로에만 존재했다.
- 운영 DB, 실거래, 외부 데이터 수집, 유료 API, 인증 변경, push/PR/merge/deploy: 0.

tracked 변경은 계약, 본 보고서, Adapter 부정문 오탐 수정, 회귀 assertion으로
한정했다. 최종 commit SHA와 clean 상태는 보고서 self-reference를 피하기 위해 최종
handoff에 기록한다.

## 8. 최종 과학적 판단

실행 재현성은 확인했지만 신호의 유용성은 확인하지 못했다. 첫 가설은 사전 조건상
기각됐고 독립 사건 증거도 부족하다. PIT 등급은 승격하지 않으며, 독립 예측 성능,
전환 선행성, 운영 가치 또는 투자 성과를 주장하지 않는다.
