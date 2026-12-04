# QC Dataset Builder Integration

**Status:** implementation present; local question data has not been synchronized.
**Contract:** `question_batch_v0`
**API:** local loopback only by default.

For the handoff to the Exam Intelligence structure built in another conversation, start at [`SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md`](SCRAPING_TO_EXAM_INTELLIGENCE_HANDOFF.md).

## One learning system

The QC Dataset Builder collects and normalizes question sources. Exam Intelligence owns the canonical question/occurrence/key model and the candidate session and learning telemetry. The integration is a versioned ingestion adapter plus API over the existing Exam Intelligence SQLite database; it does not introduce a second canonical bank.

```text
authorized local source → QC Builder ETL → question_batch_v0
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
| `question_id` | `source_question_link.external_id` | Preserve as a source identifier; never use as canonical question identity. |
| `content_hash` | `question.source_hash` in occurrence metadata + immutable staged JSON | Keep source version evidence. |
| `board`, organization, exam, year | `exam` and `exam_form` | Stable normalized identity; booklet/form remains distinct. |
| statement | `question.canonical_stem_md` and `question_occurrence.original_stem_md` | Canonical question content and presented occurrence are separate. |
| associated text | `stimulus` + `question_stimulus` | Shared context is retained independently. |
| alternatives | `question_option` + `occurrence_option` | Canonical option text is distinct from label and presentation order. |
| official answer/status | versioned `answer_key` | Only an official key is sent as an answer; community inference is never promoted as official. |
| discipline / topic path | `question_occurrence.metadata_json` | Retained as source taxonomy until mapped to a reviewed Atomic Tree. |
| source URL | `source_question_link.raw_locator` | Local file paths and image bytes are not sent. |
| source provider, rights status, redistribution flag | `source_provider` + `source_asset` | `unknown` rights and non-redistribution are the defaults. |
| local selected answer, comments, local attempts | Not transferred | Future candidate telemetry is written only by Exam Intelligence sessions/API. |

Canonical identity is derived from normalized stem/type/options. A changed presentation at the same exam/form/number is quarantined for review rather than overwriting prior evidence. Alternate forms remain distinct occurrences; exact recurrence across exams can point to one canonical question.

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
- `POST /api/v1/ingestion/qc-builder`: validate question batch v0, create immutable source/batch records and stage each question. Unknown rights, unresolved media or parser-review reasons remain `needs_review`.
- `GET /api/v1/ingestion/batches/{batch_id}`: batch status counts.
- `POST /api/v1/ingestion/batches/{batch_id}/review`: append an operator decision with reviewer and reason. Acceptance still requires confirmed rights and resolved media.
- `POST /api/v1/ingestion/batches/{batch_id}/promote` with `{"confirm": true}`: explicit promotion of review-ready records only. Rights must be `user_authorized`, `licensed` or `public_domain`; unresolved source/media and changed occurrence conflicts stay quarantined with a recorded reason.
- `GET /api/v1/question-bank/questions`: canonical questions/options, without answer keys.
- `POST /api/v1/sessions`: create `learn`, `validate` or `exam` session, optionally including lightweight `study_context`.
- `GET /api/v1/sessions/{session_id}/next`: retrieve the next question before feedback.
- `POST /api/v1/sessions/{session_id}/attempts`: persist first/final response, confidence 1–5, duration, key/version and scoring snapshot. Confidence is required before the endpoint returns correctness.
- `GET /api/v1/sessions/{session_id}/results`: read persisted outcomes and evidence snapshots.
- `GET /api/v1/sessions/{session_id}/diagnostics/topics`: summarize attempts, scored accuracy, confidence and response time by source topic for that session.
- `GET /mini-qc`: local practice screen backed by the same question-bank, session and attempt API.

Question identity includes stimulus text and media references. Session creation accepts `items` containing both `question_id` and `occurrence_id` when a question has multiple presentations. Repeated `next` requests return the currently shown item until its attempt is recorded.

## Validation and remaining M001 evidence

Integration tests cover schema validation, rights/media quarantine, audited review, idempotent promotion, question-bank retrieval, session context, confidence-before-feedback, versioned key/scoring snapshots and topic diagnostics. They do not demonstrate a 1,000-question import or an official exam/key load. Those M001 dataset acceptance criteria still require an authorized representative corpus and local run. The previous local Builder DB is private and is not copied into GitHub; it must be synced deliberately by the operator after reviewing rights.

The question_batch_v0 contract can represent media locators, but binary media remains local. Any question whose stimulus depends on a missing image is held for review until a supported local asset transfer path is designed.
