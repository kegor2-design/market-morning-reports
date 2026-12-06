# RESEARCH_REPORT — KOSPI alert utility

## Verdict

`AUTONOMOUS_RESEARCH_COMPLETED / INCONCLUSIVE / EXPLORATORY_NON_PIT`

The sealed unweighted-logistic score showed a higher point event rate in its
upper tail, but not enough stable evidence to establish useful decline-alert
value. The top 5% contained 6 positive endpoint labels among 74 alerts (8.11%)
and the top 10% contained 11 among 148 (7.43%), versus the 4.96% population
event rate. Their 20-session moving-block intervals for precision minus event
rate were `[-5.63pp, +16.33pp]` and `[-3.49pp, +10.34pp]`. Both include zero.

The parent score's AUPRC was 0.05940 versus the 0.04956 event-rate baseline,
while AUROC was 0.50613 and Brier score was 0.04734. These point metrics do not
demonstrate stable ranking utility.

## Sealed evidence and scope

The analysis reused the prior study's 1,473 purged walk-forward predictions from
2013–2018, including 73 positive five-session endpoint labels. It verified the
parent report, parent contract, price input, prediction population, dates,
endpoint labels and calculation artifact by SHA-256 and independent arithmetic.
No 2019–2025 outcome was used as a new evaluation or selection interval.

This is a follow-up analysis of already observed exploratory predictions, not a
new holdout. Top-tail boundaries are retrospective descriptions and are not
approved deployment thresholds. Observation-level publication timestamps and
revision vintages remain unavailable, so PIT status remains unverified.

## Alert utility

| Ranking slice | Alerts | Positive labels | False alerts | Precision | Label recall | Unique clusters | Cluster recall | Rate lift |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Top 5% | 74 | 6 | 68 | 8.11% | 8.22% | 1/28 | 3.57% | 1.64x |
| Top 10% | 148 | 11 | 137 | 7.43% | 15.07% | 4/28 | 14.29% | 1.50x |

The top 5% was concentrated in 13 months; July 2016 alone contained 16 of 74
alerts (21.62%). The top 10% covered 26 months, with the same maximum of 16
alerts in July 2016 (10.81%). Among positive top-decile alerts, the median first
crossing of the -3% decline threshold was five sessions; this is not evidence of
an earlier warning horizon than the fixed endpoint label.

## Overlap and event duplication

The 73 positive labels collapsed to 28 event clusters when positive origins no
more than five sessions apart were grouped. In the top 10%, 11 positive labels
represented only four clusters, leaving seven duplicate positive labels. This
shows that raw label-level precision and recall overstate independent event
coverage.

## Time stability

Per-year top-decile precision was 12% (2013), 0% (2014), 8% (2015), 0% (2016),
4% (2017, only one event in the entire year), and 24% (2018). The corresponding
event rates also varied sharply, from 0.41% in 2017 to 11.89% in 2018. The score
therefore did not provide stable segment-level evidence.

## Autonomous follow-up experiment

The contract predeclared a five-session cooldown experiment when more than 20%
of positive top-decile alerts were duplicated. The observed duplicate fraction
was 63.64%, so the Coordinator selected and ran it. Cooldown reduced alerts from
148 to 37 and removed all duplicate positive labels, but it retained only three
positive labels and three of the four previously captured event clusters.
Precision was 8.11%, with 34 false alerts and 10.71% total cluster recall.

Cooldown improved operational sparsity and monthly concentration, but it did
not create predictive evidence and lost one captured event cluster. It is not
accepted as a demonstrated signal improvement.

## Final conclusion

The score contains a weak upper-tail point signal, but the dependence-aware
intervals cross zero, independent-event coverage is low, and performance is
unstable across years. Current evidence is insufficient to call the signal a
useful KOSPI decline alert. The correct conclusion is `INCONCLUSIVE`, not
`ALERT_UTILITY_SUPPORTED`.
