# Data Quality Report

Generated: 2026-12-01 13:34:15 · Pipeline run #2

**Overall: ✅ PASSED** · Quality score **99.998%** (rows that passed every hard rule)

## Row counts

| Stage | Rows |
|---|---:|
| Raw rows read | 2,075,259 |
| Dropped (unparseable timestamp) | 0 |
| Clean rows after transform | 2,075,259 |
| Accepted into `readings` | 2,075,226 |
| Rejected into `rejected_readings` | 33 |
| Accepted rows flagged with nulls | 25,979 |

## Checks

| Check | Status | Rows affected | Detail |
|---|---|---:|---|
| Validity: voltage within 200-260 V | ✅ PASS | 0 | no violations |
| Validity: power and intensity >= 0 | ✅ PASS | 0 | no violations |
| Validity: sub-meter values >= 0 | ✅ PASS | 0 | no violations |
| Consistency: sub-meters <= total energy (+1 Wh) | ⚠️ WARN | 33 | 33 rows moved to rejected_readings |
| Uniqueness: one reading per timestamp | ✅ PASS | 0 | no violations |
| Completeness: null readings <= 5% per column | ✅ PASS | 25,979 | worst column 1.25% null; rows kept and flagged (has_nulls) |
| Completeness: continuous minute timeline | ✅ PASS | 0 | no gaps |
| Completeness: longest run of null-reading minutes | ⚠️ WARN | 7,226 | 7,226 min (~5.0 days) from 2010-08-17 21:02 to 2010-08-22 21:27 |
| Freshness: latest timestamp loaded | ✅ PASS | 0 | 2010-11-26 21:02 |
| Schema: pandera contract on accepted rows | ✅ PASS | 0 | types, ranges and uniqueness hold |
| Threshold: rejected rows <= 1% | ✅ PASS | 33 | 0.0016% rejected |

## Completeness: null % per column

| Column | Null % |
|---|---:|
| global_active_power | 1.252% |
| global_reactive_power | 1.252% |
| voltage | 1.252% |
| global_intensity | 1.252% |
| sub_metering_1 | 1.252% |
| sub_metering_2 | 1.252% |
| sub_metering_3 | 1.252% |

## Timeline gaps

- No missing timestamps: every minute in the range has a row.
- Longest run of null readings (meter outage): **7,226 minutes** (~5.0 days), from 2010-08-17 21:02 to 2010-08-22 21:27

Latest timestamp loaded (freshness): **2010-11-26 21:02:00**

## Rejected rows by reason

| Reason | Rows |
|---|---:|
| submeter_exceeds_total | 33 |

## Rules

- **Hard rules** move a row to `rejected_readings` with a `reason`; nothing is silently dropped.
- **Null readings** are kept in `readings` and flagged with `has_nulls = true`.
- **Missing minutes** are reported, not imputed.
- The run is marked **failed** if any check is FAIL (e.g. rejected rows above the threshold).
