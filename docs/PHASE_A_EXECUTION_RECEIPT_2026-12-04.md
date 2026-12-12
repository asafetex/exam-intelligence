# Phase A execution receipt — 2026-12-04

## Execution identity

- Run ID: `PHASE-A-20261204-RUN-01`
- Repository worktree: `exam-intelligence-phase-a`
- Branch: `codex/handoff-phase-a`
- Base commit: `9081892df7fdfe72a8384785fdb3f7f08a5dcb3f`
- Implementation commit: `5e2fc7b` (`Implement Phase A ingestion provenance and HRE hardening`)
- Runtime: Python 3.13.12 on Windows; Python 3.11 was not available in this host.
- Isolation: all implementation ran on the named worktree; the original checkout, handoff archive and private corpus were not changed or copied into the repository.
- Handoff prompt SHA-256: `4533088C99C44E299719DCEF32704F58C2FE79DF511E38180659187D89194594`.
- Handoff ZIP SHA-256: `3203F650A23C70BF004C8C63441518E34C76E28A0763D1F1666EAD9DD0ADD1EA`.
- The handoff verifier and extracted-package readback completed successfully. Private material stayed in the temporary handoff area.

## Gate result

| Gate | Status | Evidence and limits |
|---|---|---|
| A00 — handoff/context and isolation | **PASS** | Prompt and package hashes recorded above; handoff verification/readback passed; work occurred on the isolated branch and preserved Fase B/private assets. |
| A01 — baseline and local inventory | **TESTED — synthetic/local inventory** | Baseline recorded before implementation: 73 Exam Intelligence and 64 Builder tests. The 564-question count described only the local Builder subset. The separate handoff was later fully inventoried: 24,357 BQC SQLite + 24,357 CSV + 24,357 RC4 JSONL representations (73,071 projections of 24,357 legacy IDs), all reconciled in isolated staging. Rights and source authenticity remain unestablished. |
| A02 — ingestion/API hardening | **IMPLEMENTED + TESTED — synthetic** | Added batch v1 while retaining v0 input, strict answer type/status combinations, explicit review resolutions, rights/provenance quarantine, UTC key timestamps, loopback checks, raw-byte SHA-256 observations, replay-safe staging/promotion and append-only review/key/attempt history. |
| A03 — authorized acquisition | **BLOCKED — external authorization/source evidence** | Existing local parsers and preview flows remain usable. No QConcursos acquisition was run; permission/API authorization was not supplied. No official source corpus was copied into this worktree. |
| A04 — Bronze/ELT/canonical crosswalk | **IMPLEMENTED + TESTED — synthetic** | Builder sends `question_batch_v1`; raw observations are immutable; source IDs, question numbers, exam/form identities, canonical questions and occurrences remain separate. Form variants share an exam identity. No canonical synchronization or promotion occurred. All 73,071 historical representations were ingested and processed in a private Bronze database; 0 parser failures, 73,071 held in review/promotion quarantine, 0 eligible, 0 homologated. |
| A05 — reconciliation/HRE and official-document references | **PARTIAL — HRE tested; official golden data blocked** | Local deterministic HRE ranks within a strict budget, prioritizes exact identity before truncation, fingerprints candidate evidence in cache keys, abstains for ambiguous/weak context or unresolved media, and never links/promotes. The handoff reported no materialized STJ PDFs and no official VUNESP golden sample; no authorized document bytes/hash were available for official golden tests. |
| A06 — Gold diagnostics | **TESTED — synthetic** | Existing persisted-attempt topic diagnostics are exercised by the API integration suite. This is descriptive fixture evidence only; no accepted real corpus or candidate dataset was available. |
| A07 — M001 real-data acceptance | **BLOCKED — acceptance evidence absent** | The available private inventory is below the required 1,000 questions. A CEBRASPE PF 2025 official question/key pair passed (120 items; 6 annulments), but the VUNESP PCSP2304 local pair could not be independently matched to a public download and the parser fails closed at question 18. No real Mini-QC attempt from an accepted dataset exists; historical staging is not eligible. API das Questões remains deferred as directed by the handoff. |
| A08 — local operation/security | **IMPLEMENTED + TESTED — synthetic/local** | App/API behavior exercised via FastAPI `TestClient`; CLI help checked for VUNESP/CEBRASPE date/role inputs; Python compilation and `git diff --check` run. The service was not exposed or deployed, no production bind/restore exercise ran, and local reviewer/rights fields remain operator declarations rather than authenticated evidence. |
| A09 — owner acceptance | **DEFERRED — explicit owner hold** | Not accepted on the owner’s behalf. The milestone/issue must remain open until the owner reviews and accepts the evidence. |

## Changes delivered

- Added additive SQLite migrations v6–v10 for key provenance, immutable raw source envelopes, HRE cache/runs, append-only attempts, and append-only verified keys/review history. Migrations v1–v5 were not rewritten.
- Added the v1 question-batch contract and Builder adapter, retaining API compatibility with v0.
- Added explicit identity/presentation versioning, conservative metadata quarantine, UTC answer-key ordering and safer promotion retry behavior.
- Added local-only HRE with deterministic ranking, a bounded candidate budget, exact-identity preselection, evidence-sensitive cache keys, abstention and no automatic crosswalk promotion.
- Extended Builder storage and PDF adapters for printed question number/form; VUNESP role/date and both PDF dates are supplied only when confirmed from the official source/CLI arguments.
- Added ADR 0012 and updated project state, M001, integration, README, Builder capability and backlog documentation.
- Phase B was not implemented, rewritten or imported into Git. No private corpus, PDF, database, export, browser profile or credential was added.

## Verification record

Commands ran sequentially in the isolated worktree with pytest temporary directories inside that worktree because the global Windows temp directory was denied by the sandbox:

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONPATH='src'
python -m pytest -q -p no:cacheprovider --basetemp='.pytest-tmp'
# 95 passed

$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONPATH='integrations/qc_dataset_builder/src'
python -m pytest -q -p no:cacheprovider --basetemp='.pytest-tmp-builder' integrations/qc_dataset_builder/tests
# 70 passed

$env:PYTHONPATH='src'; python -m compileall -q src
$env:PYTHONPATH='integrations/qc_dataset_builder/src'; python -m compileall -q integrations/qc_dataset_builder/src
git diff --check
```

The pytest suites use synthetic fixtures and local SQLite databases. They do not count as rights review, official-source validation, a 1,000-question acceptance load, production deployment, or owner acceptance. QA reviewed the active worktree after the fixes and found no blocker in the reviewed cases.

## Remaining work to close M001

1. Supply an authorized representative dataset of at least 1,000 questions; validate rights, source provenance and duplicate semantics before import.
2. Supply an independently verifiable official VUNESP exam PDF and final answer-key PDF with preserved bytes/hashes and enough metadata for a golden parse/reconciliation test.
3. Run the accepted corpus through local staging, review and promotion; record counts, quarantine reasons, `integrity_check` and `foreign_key_check` results without publishing source content.
4. Complete a real local Mini-QC attempt with confidence/context and verify its persisted scoring snapshot and topic diagnostic.
5. Have the owner review this receipt and explicitly accept or return A09 findings.

Fase B, external publication, GitHub push/merge, and issue closure remain deferred.


## Reconciliation implementation addendum: `PHASE-A-20261205-RUN-03`

This addendum records follow-on implementation for occurrence-level BQC/CESPE reconstruction. It does not accept A09, close M001, promote questions, modify the original/private source databases, or supersede the earlier gate evidence. The original 24,357-row research queue was read-only for the pilot; the 100-target batch ran in a separate SQLite backup.

| Gate | Updated status | Evidence / remaining limit |
|---|---|---|
| A00 | **PASS — isolation preserved** | Source database and captured PDFs remained under private temporary storage; index, manifest, pilot clone, and candidate export were outside Git. No merge, deploy, push, or promotion. |
| A01 | **PASS — conservation measured** | Source queue report: 24,357 inputs/preserved snapshots, 0 hash failures, 62 unique targets with a search attempt, 24,295 unprocessed, 238 repeated-stem candidate groups / 246 excess records, conservation total 24,357. The 24,357 are still untrusted legacy occurrences. |
| A02 | **PASS — tested workflow additions** | Added schema v6 append-only terminal disposition events, explicit reopen, canonical document-type aliases, deterministic target selection, report output, source-index candidate matching, and stricter field review guards. Focused suite passed after changes; see final verification record below. |
| A03 | **OPEN — no automated external acquisition** | This run indexed already captured official PDFs only. It did not access private cookies/sessions or acquire from Qconcursos. A public discovery connector and rights review remain backlog items. |
| A04 | **PASS — isolated discovery pilot; full reconciliation open** | Private index: 49 CEBRASPE PDFs / 536 pages, hash-verified. Clone pilot: 100 prioritized targets processed, 240 candidate pages across 30 targets; 18 non-ambiguous top candidates, 12 ambiguous, 69 without candidate, 1 query too short. Original queue unchanged. Pilot conservation passed; 24,195 remain unsearched/un-dispositioned in the clone. No result was accepted or promoted. |
| A05 | **PARTIAL — official references available; golden calibration incomplete** | Candidate ranking abstains on ties and short queries; index score was optimized to a bounded set of rare-token windows. Ten-query smoke took 0.986 seconds. No independently annotated precision/recall set or VUNESP golden run was created in this sprint. |
| A06 | **TESTED — conservation/report only** | Queue reports processing, dispositions, conflicts, official booklet/key coverage, eligibility, review/homologation and conservation. No accepted real corpus analytics/Gold claims. |
| A07 | **OPEN — M001 evidence still absent** | The legacy dataset remains ineligible; no real Mini-QC attempt on accepted data. User participation, rights-approved corpus and official VUNESP golden validation remain required. |
| A08 | **PASS — local implementation checks** | Focused reconciliation/index tests passed; full EI and QC Builder suites, lint, compile, and diff checks are recorded after the final validation below. No production restore/concurrency exercise. |
| A09 | **PENDING — independent audit + explicit owner acceptance** | Must remain open. |

New files include `BQC_CESPE_RECONCILIATION_BACKLOG.md`, `src/exam_intelligence/official_source_index.py`, and associated tests. All PDFs, extracted page text, hashes/manifest, queue backups and pilot exports remain private and are excluded from the repository. Candidate pages are discovery leads only, never homologation.

### RUN-03 final verification

```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
pytest -q -p no:cacheprovider
# 145 passed (Exam Intelligence)

$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONPATH='integrations/qc_dataset_builder/src'
pytest -q -p no:cacheprovider integrations/qc_dataset_builder/tests
# 70 passed (QC Builder)

$env:PYTHONPATH='src'; python -m compileall -q src
ruff check src/exam_intelligence/reconciliation_research.py `
  src/exam_intelligence/official_source_index.py `
  tests/test_reconciliation_research.py tests/test_official_source_index.py
# All checks passed

git diff --check
# passed; Git reported only a line-ending normalization warning for PROJECT_STATE.md
```

Pytest plugin autoload was disabled because a globally installed `anchorpy` plugin requires the unavailable `pytest_xprocess` package. The failed first invocation using an already-existing `.pytest-tmp` path hit a Windows permission error while pytest tried to clean that directory; the passing runs used pytest's fresh temporary directory. This did not require deleting or changing existing workspace data.


## Completeness audit addendum: `PHASE-A-20261204-RUN-02`

This addendum supersedes RUN-01 inventory and execution counts where they conflict. It preserves the three existing commits and records new work on `codex/handoff-phase-a`; no merge, deploy, promotion or push was performed.

| Gate | Updated status | Evidence / remaining limit |
|---|---|---|
| A00 | **PASS** | Outer 41-member and inner BQC/RC3/RC4 package verification passed; RC3 manifest CRC and 73 declared hashes passed. Fase B and private handoff assets stayed outside Git. |
| A01 | **PASS — complete inventory** | 277 artifacts hashed/read; full source counts and discrepancies are in `HISTORICAL_RECONCILIATION_2026-12-04.md`. The old 564 count is explicitly scoped to the local Builder subset. |
| A02 | **PASS — tests** | The full EI test suite validates schema v11, additive historical staging and prior ingestion/key/HRE behavior. |
| A03 | **OPEN — authorization** | No authorized QConcursos API/source acquisition was performed. |
| A04 | **PASS — isolated historical Bronze** | 73,071 projections preserved/processed; 0 parser failures; 73,071 quarantined from promotion for review; 48,714 candidate links; 8,031 conflicting/ambiguous links; 0 canonical questions/official keys. Staging DB `integrity_check=ok`, FK violations 0. |
| A05 | **PARTIAL — independent official goldens** | CEBRASPE PF25 parser passed 120 questions/120 key items with 6 annulments. VUNESP PCSP2304 key parser read 80 keys; only first 17 questions matched before the two-column parser failed closed. VUNESP document bytes could not be independently matched to an accessible official download. |
| A06 | **PARTIAL — synthetic Gold only** | Persisted-attempt topic diagnostics remain covered by API tests. Historical handoff has no accepted attempt dataset, so no historical analytics/Gold claims are made. |
| A07 | **OPEN — M001 evidence** | The staged legacy data is not eligible. Still required: rights-approved 1,000+ corpus, successful independent VUNESP golden run, real Mini-QC attempt/context/results/topic diagnostic. Exact operator procedure is in `M001_FOUNDATION.md`. |
| A08 | **PASS — local checks** | EI suite: 95 passed; QC Builder suite: 70 passed; `compileall` and `git diff --check` passed. No production deployment/restore or concurrent stress run. |
| A09 | **PENDING — independent audit + owner acceptance** | Must remain open until independent review and explicit owner acceptance. |

New implementation adds migration v11 and an isolated historical-intake utility. `HANDOFF_PARITY_AUDIT_2026-12-04.md` records per-capability implementation, evidence and gaps. `HISTORICAL_RECONCILIATION_2026-12-04.md` is the sanitized quantitative receipt. An audit bundle is prepared separately; it contains no database, licensed PDFs, raw corpus or personal telemetry.


## Continuation receipt: batch recovery hardening (2026-12-12)

This continuation preserves the existing commits and the `codex/handoff-phase-a` branch. The local official-index matcher now serializes batches per research queue, including calls with different output files, persists selected target IDs and completed-target checkpoints in an atomic private manifest, persists each result row with the append-only attempt, and regenerates the JSONL artifact from all ledger attempts tied to the same index SHA-256. Existing ledger entries without result snapshots can rebuild their candidate view from the immutable private index. An automated test deleted the output after the first completed attempt and confirmed that rerunning the same target restored the output, skipped the existing attempt, and kept the attempt count at one. A concurrency test also started two calls for the same queued target using different output files; only one call created the ledger attempt, and both artifacts were rebuilt.

Validation: Exam Intelligence suite **78 passed**; QC Builder suite **70 passed**; Ruff on `reconciliation_research.py`, `official_source_index.py`, and their two test modules **passed**; `python -m compileall -q src tests` and `git diff --check` **passed**. `ruff check .` was also run and reported 61 findings in other legacy files/integrations; none are in the four changed Python files. Pytest plugin autoload remained disabled because the globally installed AnchorPy plugin cannot import the absent `pytest_xprocess` package.

No large-corpus search was run in this continuation. Candidate ranking still needs an independently labeled precision/recall sample before scale; the 24,357-question source is still untrusted, human reviews and homologations remain zero, M001 acceptance is open, and A09 remains pending. No merge, push, deployment, canonical promotion, or source-database mutation occurred.
