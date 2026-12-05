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
| A01 — baseline and local inventory | **TESTED — synthetic/local inventory** | Baseline recorded before implementation: 73 Exam Intelligence and 64 Builder tests. The private local inventory reported 564 questions across 45 exam groups, 381 source-declared keys and 15 annulled items. CSV/JSONL/SQLite projections were treated as alternate representations of one corpus, not additive datasets. Rights and source authenticity were not established. |
| A02 — ingestion/API hardening | **IMPLEMENTED + TESTED — synthetic** | Added batch v1 while retaining v0 input, strict answer type/status combinations, explicit review resolutions, rights/provenance quarantine, UTC key timestamps, loopback checks, raw-byte SHA-256 observations, replay-safe staging/promotion and append-only review/key/attempt history. |
| A03 — authorized acquisition | **BLOCKED — external authorization/source evidence** | Existing local parsers and preview flows remain usable. No QConcursos acquisition was run; permission/API authorization was not supplied. No official source corpus was copied into this worktree. |
| A04 — Bronze/ELT/canonical crosswalk | **IMPLEMENTED + TESTED — synthetic** | Builder sends `question_batch_v1`; raw observations are immutable; source IDs, question numbers, exam/form identities, canonical questions and occurrences remain separate. Form variants share an exam identity. No real corpus synchronization occurred. |
| A05 — reconciliation/HRE and official-document references | **PARTIAL — HRE tested; official golden data blocked** | Local deterministic HRE ranks within a strict budget, prioritizes exact identity before truncation, fingerprints candidate evidence in cache keys, abstains for ambiguous/weak context or unresolved media, and never links/promotes. The handoff reported no materialized STJ PDFs and no official VUNESP golden sample; no authorized document bytes/hash were available for official golden tests. |
| A06 — Gold diagnostics | **TESTED — synthetic** | Existing persisted-attempt topic diagnostics are exercised by the API integration suite. This is descriptive fixture evidence only; no accepted real corpus or candidate dataset was available. |
| A07 — M001 real-data acceptance | **BLOCKED — acceptance evidence absent** | The available private inventory is below the required 1,000 questions. No independently verified official VUNESP exam/key pair and no real Mini-QC attempt from an accepted dataset were supplied. API das Questões remains deferred as directed by the handoff. |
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
# 90 passed

$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
$env:PYTHONPATH='integrations/qc_dataset_builder/src'
python -m pytest -q -p no:cacheprovider --basetemp='.pytest-tmp-builder' integrations/qc_dataset_builder/tests
# 67 passed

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
