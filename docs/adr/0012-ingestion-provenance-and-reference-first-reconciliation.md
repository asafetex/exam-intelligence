# ADR 0012 — Immutable observations, verified keys and reference-first reconciliation

**Status:** Accepted for the isolated Phase A branch  
**Date:** 2026-12-04

## Context

The Builder contains source identifiers, parsed answer labels, media locators and exam metadata with uneven provenance. Treating an external ID as an exam number, a `final` label as an official key, or a C/E label pair as proof of item semantics can silently corrupt identity, occurrence and attempt scoring. The recovered RC4 material also requires an immutable source envelope and candidate reconciliation that does not silently promote legacy links.

## Decision

- Keep Exam Intelligence as the sole canonical question, occurrence, key and candidate-attempt store; Builder remains an acquisition/normalization adapter.
- Add `question_batch_v1` without removing API support for v0. Keep source ID, exam number, canonical identity and occurrence as separate concepts.
- Persist the exact inbound request bytes, SHA-256 and timestamp in append-only Bronze `source_observation` rows. Repeated requests can share an idempotent import batch while producing distinct observations.
- Keep declared legacy/platform/community answer labels out of scoring. A candidate official key needs a document locator, SHA-256, timezone-aware publication time, and audited human review. Preserve changed/annulled versions and predecessor links.
- Version question identity separately from contract schema. Preserve case for identity; do not hash media URLs as media content. Unresolved media and ambiguous C/E semantics remain in review.
- Normalize cited-key publication timestamps to UTC before ordering; enforce append-only triggers for key versions, review decisions and candidate attempts.
- HRE is deterministic, local-only, budgeted and cached. It may suggest candidates or abstain; every suggestion remains subject to human review and cannot create a canonical link or promote a record.
- Scoring policy is resolved from the selected target exam or, when absent, the selected occurrence's exam.

## Consequences

The local data can be retained losslessly and replayed. Imported answer labels may require additional review before they can score an attempt. PDF adapters preserve printed item numbers and form codes; exam role/date are taken only from explicit source metadata or operator-supplied CLI values. Missing values remain quarantined instead of being invented. Reviewer names are declared local labels, not authenticated identities. M001 real-corpus acceptance remains pending rights, source documents and owner evidence.

## Rejected alternatives

- Reusing an external question ID as the exam question number.
- Trusting a source status string or a matching document hash without a reviewer record.
- Automatically linking a high-scoring HRE candidate or importing answer automation.
- Hashing source media locators as if they represented media content.
- Rewriting migrations 1–5 or replacing the RC2/BQC snapshot with another catalog.
