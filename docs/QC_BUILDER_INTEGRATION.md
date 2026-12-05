# QC Dataset Builder Integration

**Status:** implementation present; local question data has not been synchronized.
**Contract:** `question_batch_v1` (the API continues to accept v0)
**API:** local loopback only by default.

For the handoff to the Exam Intelligence structure built in another conversation, start at [`SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md`](SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md).

## One learning system

The QC Dataset Builder collects and normalizes question sources. Exam Intelligence owns the canonical question/occurrence/key model and the candidate session and learning telemetry. The integration is a versioned ingestion adapter plus API over the existing Exam Intelligence SQLite database; it does not introduce a second canonical bank.

```text
authorized local source → QC Builder ETL → question_batch_v1
                                         ↓
                         append-only raw observation
                                         ↓
                               Exam Intelligence API
                                         ↓
                         import_batch / ingestion_record
                                         ↓ explicit review
             source_asset → exam/form → question/occurrence/key
                                         ↓
                question-bank API → practice session → attempt
                                         ↓
                      confidence, time, correctness, context
```

## Field mapping

| QC Builder field | Exam Intelligence destination | Rule |
|---|---|---|
| `question_id` | `source_question_link.external_id` | Preserve as a source identifier; never use as canonical question identity or exam number. |
| `exam_question_number` | `question_occurrence.question_number` | Preserve only when supplied by the source; otherwise assign a staging ordinal and hold the item for review. |
| `content_hash` | `question.source_hash` in occurrence metadata + immutable staged JSON | Keep source version evidence. |
| `board`, organization, exam, year | `exam` and `exam_form` | Stable normalized identity; booklet/form remains distinct. |
| statement | `question.canonical_stem_md` and `question_occurrence.original_stem_md` | Canonical question content and presented occurrence are separate. |
| associated text | `stimulus` + `question_stimulus` | Shared context is retained independently. |
| alternatives | `question_option` + `occurrence_option` | Canonical option text is distinct from label and presentation order. |
| declared answer/status | staged envelope | Legacy/platform labels remain claims. Scoring eligibility requires an official-document locator/hash and an audited human verification event. |
| discipline / topic path | `question_occurrence.metadata_json` | Retained as source taxonomy until mapped to a reviewed Atomic Tree. |
| source URL | `source_question_link.raw_locator` | Local file paths and image bytes are not sent. |
| source provider, rights status, redistribution flag | `source_provider` + `source_asset` | `unknown` rights and non-redistribution are the defaults. |
| local selected answer, comments, local attempts | Not transferred | Future candidate telemetry is written only by Exam Intelligence sessions/API. |

Canonical identity uses version `qc-question-identity-v2`: Unicode NFC and whitespace normalization preserve lexical case; type, stem, stimulus and option text contribute to identity, option labels/order do not, and media locators do not masquerade as media content. Media hashes are normalized to lowercase; any media locator/hash without a supported resolved-asset path stays in review. Presentation identity has its own version and retains option order/labels and occurrence media references. A changed presentation at the same exam/form/number is quarantined rather than overwritten. Alternate forms remain distinct occurrences under one exam; exact recurrence across exams may share a canonical question.

The local HRE endpoint `POST /api/v1/ingestion/records/{record_id}/hre-rank` scores at most 500 canonical candidates per run. It caches the deterministic result, records each run, and returns either `manual_review` or `abstain`; it never writes a crosswalk or promotes a record. Tied candidates, weak evidence, missing exam context and unresolved media lead to abstention or human review.

## Local setup

Install the root project in editable mode, then run from the repository root:

```powershell
python -m pip install -e .
python -m exam_intelligence
```

The service binds to `127.0.0.1:8000`. Set `EI_DB_PATH` to select a different local SQLite file and `EI_PORT` to select a port. The API has no authentication because V0 is single-user/local-first; do not expose or reverse-proxy it to a network.

From the QC Builder subproject, export and post one batch per exam:

```powershell
python qc_dataset.py sync-exam-intelligence http://127.0.0.1:8000
```

The default rights status is `unknown`. A user may provide a reviewed status explicitly, for example `--rights-status user_authorized`; redistribution remains false unless deliberately declared. This is metadata supplied by the operator, not independent legal verification.

## API flow

- `GET /api/v1/health`: schema readiness.
- `POST /api/v1/ingestion/qc-builder`: validate question batch v0/v1, retain the exact request bytes and SHA-256 in append-only `source_observation`, and stage each question. Unknown rights, unresolved media, missing source question number, ambiguous type and unverified answer claims remain in review.
- `GET /api/v1/ingestion/batches/{batch_id}`: batch status counts.
- `POST /api/v1/ingestion/batches/{batch_id}/review`: append an operator decision with reviewer, reason and explicitly resolved review reasons. Protected rights, identity, number, media and provenance gaps cannot be cleared by a generic acceptance.
- `POST /api/v1/ingestion/batches/{batch_id}/promote` with `{"confirm": true}`: explicit promotion of review-ready records only. Rights must be `user_authorized`, `licensed` or `public_domain`; unresolved source/media and changed occurrence conflicts stay quarantined with a recorded reason.
- `POST /api/v1/ingestion/records/{record_id}/hre-rank`: budgeted local candidate suggestions, cache and append-only run record; no automatic linkage.
- `GET /api/v1/question-bank/questions`: canonical questions/options, without answer keys.
- `POST /api/v1/sessions`: create `learn`, `validate` or `exam` session, optionally including lightweight `study_context`.
- `GET /api/v1/sessions/{session_id}/next`: retrieve the next question before feedback.
- `POST /api/v1/sessions/{session_id}/attempts`: persist first/final response, confidence 1–5, duration, key/version and scoring snapshot. Confidence is required before the endpoint returns correctness.
- `GET /api/v1/sessions/{session_id}/results`: read persisted outcomes and evidence snapshots.
- `GET /api/v1/sessions/{session_id}/diagnostics/topics`: summarize attempts, scored accuracy, confidence and response time by source topic for that session.
- `GET /mini-qc`: local practice screen backed by the same question-bank, session and attempt API.

Question identity includes stimulus text and media references. Session creation accepts `items` containing both `question_id` and `occurrence_id` when a question has multiple presentations. Repeated `next` requests return the currently shown item until its attempt is recorded.

## Validation and remaining M001 evidence

Integration tests cover v0/v1 schema validation, exact raw-envelope hashes, rights/media quarantine, audited key verification, idempotent promotion, identity/occurrence, cached HRE ranking and abstention, question-bank retrieval, session context, confidence-before-feedback, occurrence scoring policy and topic diagnostics. They do not demonstrate a 1,000-question import or official exam/key load. Those M001 dataset acceptance criteria still require an authorized representative corpus and local run. The previous local Builder DB and handoff package remain private and are not copied into the repository.

The v1 contract can represent media locators and content hashes, but binary media remains local. A question whose stimulus depends on an unresolved image is held for review until a supported local asset transfer path is designed. HRE cache keys fingerprint the evidence used from each candidate; candidate evidence is discovery only, and the review event and explicit promotion remain separate gates. The reviewer field is a declared local operator label, not authenticated identity; this single-user API does not prove who supplied it. Publication timestamps for cited keys are normalized to UTC before version ordering.
