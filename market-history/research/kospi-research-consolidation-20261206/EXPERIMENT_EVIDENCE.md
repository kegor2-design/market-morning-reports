# EXPERIMENT_EVIDENCE

## Immutable artifact fingerprints

| Artifact | SHA-256 |
|---|---|
| Approved KOSPI CSV | `b243b958aae4ac360527f8d85e38c2696b8be4379bd77a0833ef977ec2595ae3` |
| M1.1 state | `d768c50a53a74184d7443d2ebe8f4609336304acdf522b50cd21109c897469f3` |
| M1.1 final report | `7dcb0b7138c5213da2de16a4c67e6bf9f9e6f5410ddcd1803b78a2566ccaace3` |
| Probability/rank state | `ab211b2e9736bca823d1897ce346fb48ec06f0a4922867812dcb87d145d9d84a` |
| Probability/rank final report | `a0d5a7e0d4ec5da3ba7068647d881701a584b404385c8f35cacca0b2c19948db` |
| Alert Utility state | `5dc43e798a73c65a5d791512a7c25c986625dd16f6acacb77422dfe838a732c8` |
| Alert Utility final report | `dcac6ab9f63b6747895ea52c8b9d94110eb5a767b9446e5eb9835e00441ffd7a` |

All private reports were mode 0600 and the approved CSV was mode 0444 during
this audit. No prior contract, state, report, prediction record or source file
was written.

## Independent recomputation

The M1.1 source rows were re-read under the revised fixed contract. The audit
recomputed 2,194 training origins, 1,714 validation origins, 184 endpoint labels,
698 high-volatility regimes, zero 0.5-cutoff alerts, Brier improvement 0.0008146,
and the 20-session interval `[-0.0012909, 0.0033623]`. Grouping positive origins
separated by no more than five sessions produced 55 event clusters.

The probability/rank verifier rechecked source indexes, prior-close features,
labels, purge boundaries, all five model score series and confusion matrices for
1,473 predictions and 73 events. The Alert Utility verifier independently
reconstructed 28 event clusters, both ranked subsets, block intervals and the
cooldown result. Both existing validation records remain `ok=true` with no
errors.

## Fingerprint mapping

| Study | Execution Git | Contract SHA | Coordinator SHA | Model calls |
|---|---|---|---|---:|
| Stored M1.1 | `1edc3656b7149385cc67227b70d6a40fe978ea54` | `e4ec89e3752d0021a6dd59b976e286f2073edf7089d1feb49ac7bc8b3a3786b6` | `58f3ae11f8b7c280b84716b7d0e81461a3e21597ea0ab535475c933035773c89` | 1 |
| Probability/rank | `3ef72a076fe2c5e85835a60a48210de8812fa4f8` | `e49a0d19d24875ed813a0b9f09d670b2f4417ac8946677e63262b34a4715e2f1` | `783bc75ac9e01c30bd1ddd8e78dd43665c75cc99db58756f9621d9c2365dd76f` | 0 |
| Alert Utility | `0f16d70308ac2065bf8840ead992a47e264d2a47` | `99eacaf7bb7db26600048b11eb17fb21a0c52762e32b11bd90a5cab3cb43c7a2` | `f4354e9c039288989637aecf463c96f11282808b237a0295afcd58eaa10cb2d4` | 0 |

The stored M1.1 contract identity and the later revised tracked contract identity
are deliberately not conflated. The corrected recomputation is used for the
current verdict, while the original state/report hashes remain historical facts.

## Regression scope

This consolidation adds reports only. Runtime code, schemas, contracts and tests
are unchanged from base `d5434202ac9abd56507f528070d9896893c3e773`, whose
complete regression passed 331/331. Test discovery remains 271 Universal Agent
IDs plus 60 Regime190 IDs; removed IDs: zero. A code-change BASE/HEAD rerun was
not required for report-only additions. The 22 focused M1, probability/rank and
Alert Utility tests passed during consolidation.
