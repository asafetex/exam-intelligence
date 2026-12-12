# Project State

**Status:** Canonical V0 architecture frozen; Batismo 2.0 + Masterclass Neurociência + scientific learning corpus are core Learning OS inputs; Learning Alert & Remediation Engine is now a first-class component. M001 remains active.

**Current DB schema version:** 11

**Cross-project handoff:** [`SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md`](SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md) is the entrypoint for the complementary project built in the other ChatGPT conversation.

**Integration status (2026-12-04):** QC Dataset Builder 2.6 source is mirrored under `integrations/qc_dataset_builder/`. The question_batch_v1 adapter accepts v0 compatibility, preserves raw request bytes as append-only Bronze observations, and uses audited review/promotion. Answer-key provenance now requires an official-document citation and explicit human verification. Identity/presentation algorithms have independent versions. A deterministic HRE provides budgeted, cached local candidate ranking with abstention and no auto-linking. Mini-QC, attempt/context persistence and topic diagnostics remain integrated. The earlier 564-question inventory describes only the local Builder subset, not the handoff. The handoff was fully reconciled in private Bronze staging: 24,357 BQC SQLite questions, 24,357 CSV rows, and 24,357 RC4 JSONL questions (73,071 representations; 63,609 alternatives in each structured question projection). All remain ineligible because source rights, identity, and legacy answer claims are unverified. No canonical questions or official keys were created. M001 remains pending a rights-approved 1,000+ corpus, a successful independent official VUNESP exam/key run, and one real local attempt.

**CESPE/BQC reconstruction research (2026-12-05):** The private resumable queue snapshots all 24,357 individual BQC occurrences and preserves the complete raw record/hash and legacy claims. The latest queue snapshot is recorded in the continuation section below. Previously confirmed official occurrence candidates include TJ/AC Juiz Substituto 2012, question 58 (official key B); TRT 8, Cargo 2, 2013, question 46 (official key E); TRT 8, Cargo 11, 2013, question 2 (official key D); TRT 8, Cargo 14, 2016, question 7 (official key D); DPU 2007, item 24 (official key E); STJ 2008, Cargo 3, item 58 (official key E). A missing fifth alternative in a TRE/PI 2016 snapshot, form-dependent OAB answer-letter permutation, and one OAB official key/order mapping needing visual review are also recorded. No promotion or homologation occurred. See `BQC_CESPE_RECONCILIATION.md`; this remains active incomplete research, not corpus acceptance.

**CESPE/BQC pipeline continuation (2026-12-05, latest private queue snapshot):** 24,357 targets; 86 search attempts; 100 evidence sources; 152 field assertions; 49 official PDFs captured privately; statuses: 56 `evidence_found`, 2 `conflict`, 4 `searched`, 24,295 `queued`; 58 targets have evidence; 1 conflict remains open and 2 are resolved; 0 reviewed/promoted. Thirteen targets have both official booklet and definitive-key evidence, all unreviewed. Eight exact-phrase searches added Qconcursos discovery leads for PC/AL 2012, STM 2011 (occurrence still ambiguous), TCU 2007, STF 2008, Banco do Brasil 2002, PGE-CE 2008, one unresolved criminal-procedure item, and TCE-ES 2013. For PC/AL, the official booklet confirms Escrivão, item 18, and the definitive-key PDF confirms item 18 = E, matching the untrusted legacy E. An earlier HTML extraction incorrectly suggested C; visual inspection of the captured PDF and the coordinate-based item/key parser corrected that reading. This one matching key does not homologate the occurrence. Automated web discovery, full per-question reconstruction, human review, and canonical promotion remain incomplete. The active queue, not this historical prose, is the source for current counts.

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
- Migration chain is now designed through schema v11; migrations 1–5 remain unchanged.
- v3: `learning_intervention` + `study_context`.
- v4: `learning_alert` + append-oriented `learning_alert_event`.
- v5: append-only `ingestion_review_event` for reviewer decisions and reasons.
- v6: answer-key source-document hash, authority status, predecessor key, reviewer and verification reason.
- v7: append-only exact raw request envelope storage with SHA-256.
- v8: HRE candidate cache and append-only run snapshots.
- v9: SQLite update/delete guards enforce append-only candidate attempts, including FK cascades.
- v10: verified answer-key versions and reviewer decision history are append-only.
- v11: isolated historical artifacts, source projections and candidate crosswalks; legacy claims remain ineligible.
- Smoke tests cover migration idempotence, alert/review lifecycle, raw envelope integrity, explicit key verification, HRE budget/cache/abstention and integration behavior.
- A loopback-only API stages QC Builder batches, supports audited review and explicit promotion, then serves canonical questions to Mini-QC sessions. Attempts persist confidence, time, answer-key/scoring snapshots, and study context; question-bank responses omit answer keys.
- Current worktree suites passed on Python 3.13.12: 95 Exam Intelligence tests and 70 QC Builder tests after QA corrections. This is synthetic/offline evidence plus isolated legacy-staging reconciliation; it is not M001 real-corpus acceptance.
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

## BQC/CESPE reconciliation sprint continuation (2026-12-05)

Implemented a private official-PDF page index, hash/host validation, candidate-only batch matching with explicit abstention, quantitative conservation report, and append-only reconciliation dispositions/reopening. Search results cannot create official assertions or promotions. The 49-PDF / 536-page index and all queue clones/exports remain in `%TEMP%`.

The source research queue remains unchanged: 24,357 targets preserved, 86 attempts, 100 source rows, 152 assertions, 62 targets with a search attempt, 13 targets with both official booklet and definitive-key captures, one open conflict, and zero reviewed/eligible/homologated/promoted. A separate 100-target pilot clone processed all 100 prioritized occurrences, yielding 240 candidate pages for 30 targets; 18 top results were non-ambiguous under the initial threshold, 12 were ambiguous, 69 had no candidate, and one query was too short. The clone has 24,195 targets without a search/disposition; none of the candidate results were reviewed. Full details and the executable backlog are in `BQC_CESPE_RECONCILIATION.md` and `BQC_CESPE_RECONCILIATION_BACKLOG.md`.

Current status is **implementation pilot complete; full corpus reconciliation and independent audit incomplete**. No original database, canonical question, or production environment was modified. A09 remains pending independent audit and explicit acceptance.


## BQC/CESPE continuation status (2026-12-12)

The private official-index batch matcher now serializes runs that share a research queue, including calls with different output files, stores the selected target IDs and completed-target checkpoint in an atomic private manifest, stores each candidate-output snapshot in the append-only research ledger, and rebuilds JSONL output from ledger entries for the same index hash on resume. The fault-recovery test simulates the ledger commit succeeding while the output artifact is absent; retry restores one row without adding a second research attempt. A concurrent test also calls the same target through different output files and confirms a single ledger attempt. This change does not authenticate or accept candidate matches.

Validation on Python 3.13: Exam Intelligence tests 78 passed; QC Builder tests 70 passed; Ruff passed for the four changed Python files; `compileall` and `git diff --check` passed. Repository-wide Ruff still reports 61 existing findings outside those four files. The previous source queue and official PDFs were not modified. The 24,357 occurrence reconciliation remains incomplete, no row was homologated or promoted, and A09 remains pending independent audit and explicit owner acceptance.
