# Project State

**Status:** Canonical V0 architecture frozen; Batismo 2.0 + Masterclass Neurociência + scientific learning corpus are core Learning OS inputs; Learning Alert & Remediation Engine is now a first-class component. M001 remains active.

**Current DB schema version:** 5

**Cross-project handoff:** [`SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md`](SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md) is the entrypoint for the complementary project built in the other ChatGPT conversation.

**Integration status (2026-12-04):** QC Dataset Builder 2.6 source is mirrored under `integrations/qc_dataset_builder/`. The question_batch_v0 adapter, loopback API, audited review/promotion, Mini-QC, attempt/context persistence and session topic diagnostic are implemented. A local-only dry run found 564 questions in 45 exam groups, including 381 official keys and 15 annulled items; no corpus records were synchronized. M001 remains active until an authorized 1,000+ corpus, official VUNESP exam/key and real local attempt are evidenced.

**Active milestone:** M001 — Corpus In → First Attempt Out
- GitHub issue: `#1`
- integration landed on `main`; follow-up implementation branch, if used: `codex/m001-foundation`
- canonical milestone spec: `docs/M001_FOUNDATION.md`

## Current truth

### Repository / context
- Root README and `docs/README.md` are canonical entrypoints.
- `docs/PROJECT_CONTEXT_CANON.md` preserves conversation-level rationale and examples.
- `docs/CONTEXT_PARITY_AUDIT.md` records conversation + recovered-learning-corpus → repository parity.
- `docs/CODEX_CONTEXT_HANDOFF.md` defines fresh-session recovery.

### Exam/corpus foundation
- Source-agnostic ingestion, provenance, staging/quarantine and rights rules are frozen.
- Question identity / occurrence / exam-form / source-duplicate semantics are frozen.
- Legitimate cross-exam exact recurrence is preserved as predictive evidence.
- Official bank keys are versioned and separate from universal/legal truth.
- Atomic Tree / source-faithful syllabus model is frozen conceptually.
- Scoring policy is separate from question type and reproducible.
- Mini-QC modes and core candidate attempt telemetry are defined.

### Learning Operating System
- Batismo 2.0: 11 transcript-derived lessons recovered into strategic phase/allocation doctrine.
- Masterclass Neurociência: 6 transcript-derived lessons recovered into readiness/focus/challenge/feedback/habit/recovery doctrine.
- OQF is represented as a measurable behavioral/performance cycle.
- 19-document Masterclass scientific pack was audited; public-safe synthesis exists.
- `LEARNING_OPERATING_SYSTEM.md` is normative for learning behavior.
- ADR 0009 promotes Batismo/Masterclass to core design authority.
- ADR 0010 separates method efficacy/outcome evidence from mechanism truth.

### Learning Alert & Remediation Engine
- `LEARNING_ALERT_ENGINE.md` is canonical for alert detection, severity, lifecycle, remediation, retest and resolution.
- ADR 0011 makes the engine a first-class architecture component between Diagnosis and Intervention/Decision.
- Alert types include knowledge gap, misconception, concept confusion, retention decay, coverage gap, source gap, bank trap, time/fluency and attention/execution.
- Alerts are evidence objects, not notification counters.
- Severity: `WATCH | MEDIUM | HIGH | CRITICAL`.
- Lifecycle: `DETECTED → remediation → RETEST → RESOLVED | ESCALATED | OBSERVE`.
- Raw thresholds such as `errors >= N` are explicitly rejected without evidence sufficiency/novelty/coverage context.
- Open high-leverage alerts may later alter D1…Dn and Today priority.
- Resolution requires appropriate evidence, preferably delayed unseen/equivalent validation.

### Schema/runtime readiness
- Migration chain is now designed through schema v5.
- v3: `learning_intervention` + `study_context`.
- v4: `learning_alert` + append-oriented `learning_alert_event`.
- v5: append-only `ingestion_review_event` for reviewer decisions and reasons.
- Smoke tests now expect v5 and include synthetic alert and ingestion-review lifecycle/constraint checks.
- A loopback-only API stages QC Builder batches, supports audited review and explicit promotion, then serves canonical questions to Mini-QC sessions. Attempts persist confidence, time, answer-key/scoring snapshots, and study context; question-bank responses omit answer keys.
- Full checkout test suites passed on 2026-12-04: 73 Exam Intelligence tests and 64 QC Builder tests in both the local source and repository mirror.
- Session topic diagnostics summarize attempt accuracy, confidence and response time.

## Immediate next action

Next M001 execution, after selecting a corpus with confirmed ingestion rights:
1. start the Exam Intelligence loopback API with a local `EI_DB_PATH`;
2. run `sync-exam-intelligence` against the selected Builder corpus and review staging counts/reasons;
3. promote only records with confirmed rights and resolved required media;
4. evidence at least 1,000 questions and one official VUNESP exam with independently verified final key;
5. run Mini-QC with the real corpus, persist one candidate attempt and `study_context`, then read session results and topic diagnostics;
6. attach run counts and schema version to issue #1 without uploading private source files.

## Post-M001 priority

1. **M002** — Atomic Tree/current edital;
2. **M003** — Candidate Intelligence + Learning Telemetry + interpretable Alert Detection v0;
3. **M004** — executable Batismo/Masterclass Learning OS + Alert Remediation/Retest lifecycle;
4. **M005** — retention, FSRS/memory and intervention outcomes;
5. **M006** — deeper Question/Bank Intelligence + Bank Trap alerts;
6. **M007** — Today Decision Engine using phase/readiness/open-alert/remediation evidence.

## Still deferred from M001

Automatic alert detection/severity, alert-driven D1 reprioritization, remediation scheduler, phase inference, full OQF orchestration, adaptive readiness scheduling, semantic families, Bank Trap DNA, FSRS UI, deep packets, advanced mastery/IRT/TRI and cloud/multi-user productization.
