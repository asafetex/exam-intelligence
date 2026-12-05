# M001 — Corpus In → First Attempt Out

## Mission

Prove the complete vertical slice from real source ingestion to real candidate telemetry without expanding product scope.

M001 is still the data/assessment foundation. It must ensure the first candidate evidence is **Learning-OS-ready and Alert-Engine-ready** rather than contextless.

## Why M001 comes first

Before advanced Atomic Tree, Bank DNA, adaptive recommendations or automatic remediation, the project must prove that it can ingest thousands of questions, preserve identity/provenance, execute a question locally and persist reproducible evidence.

We already know future decisions depend on phase/readiness/intervention context and on a closed alert→remediation→retest lifecycle. Schema v5 added the original minimal hooks; follow-up migrations v6–v10 add key provenance, immutable source observations, HRE candidate-run records and append-only guards for attempts, verified keys and review history without changing merged migrations. M001 does **not** implement automatic alert detection or remediation.

## Scope

### A. Database/migrations
- run ordered migrations programmatically through schema v11; migrations 1–5 remain unchanged;
- verify idempotent startup;
- preserve foreign keys/WAL/busy timeout;
- no destructive rewrite of merged migration history;
- verify `learning_intervention`, `study_context`, `learning_alert` and `learning_alert_event` constraints/FKs.

### B. Structured ingestion
Support JSON/JSONL, CSV and XLSX with smart mapping, preview, validation and quarantine.

Acceptance dataset: **≥1,000 structured questions**.

### C. Quest API adapter
- credentials via environment only;
- adapter output conforms to staging contract;
- provider/external IDs/provenance preserved;
- no architecture dependency on Quest API availability.

### D. Official PDF path
Ingest at least one real VUNESP exam PDF and its final answer-key PDF independently.

Requirements:
- immutable source/hash;
- native extraction first, OCR fallback only where needed;
- preserve shared stimulus/media or quarantine incomplete item;
- validate question/key counts;
- answer-key updates versioned, not destructive.

### E. Identity/load
- normalize canonical question/options;
- version identity algorithm;
- prevent source duplicates and alternate cadernos from inflating recurrence;
- preserve legitimate exact cross-exam recurrence;
- load canonical entities into SQLite.

### F. Mini-QC
Local FastAPI/Jinja/HTMX page with:
- one question at a time;
- progress;
- timer;
- answer controls appropriate to type;
- confidence 1–5 committed before feedback;
- submit/next;
- minimal learn/validate semantics.

### G. Candidate persistence
Persist session/item, response/blank/skip, first/final response where supported, answer-change state, time, confidence, correctness/score, key/scoring snapshot, timestamps and exposure metadata where available.

### H. Minimal Learning OS context hook
For at least one session, persist/read optional `study_context` with:
- session goal;
- optional/provisional Batismo phase;
- one readiness/context field;
- one task-context field;
- completion/next action;
- optional intervention reference.

Do not add a long mandatory questionnaire.

### I. Alert Engine schema hook
Prove the alert lifecycle storage can be created and read without implementing the detector.

Synthetic test/demo only:
- create one `learning_alert` linked to a taxonomy node when available or without node during schema test;
- append at least `detected` and one subsequent lifecycle event;
- validate severity/status constraints and intervention/session/attempt FKs where used.

No user-facing alert detector is required in M001.

### J. First diagnostic
Show at least one basic topic-level result from persisted attempts. Descriptive only; no advanced mastery/alert model in M001.

## Required tests

- migrations through v5 + idempotence;
- Learning OS context constraints/FKs;
- Learning Alert lifecycle constraints/FKs;
- staging v0/v1 schema validation and v1 provenance constraints;
- raw-envelope SHA integrity and append-only observation constraint;
- HRE exact candidate, cache replay, ambiguity/media abstention and no-auto-link behavior;
- CSV/XLSX/JSON mapping cases;
- source duplicate vs cross-exam recurrence fixture;
- alternate option-order/caderno fixture;
- answer-key version fixture;
- quarantine fixture for missing image/stimulus;
- scoring fixture;
- end-to-end session persistence;
- session context persistence/retrieval.

## Explicit non-goals

No:
- automatic alert detection/severity calculation;
- alert-driven D1 reprioritization;
- remediation assignment/retest scheduler;
- automatic Batismo phase inference;
- adaptive readiness scheduler;
- full OQF engine;
- semantic family clustering;
- Bank Trap DNA;
- FSRS UI;
- adaptive Today;
- IRT/TRI;
- auth/React/cloud DB/gamification.

## Definition of done

A developer can clone the repo, install dependencies, import a 1,000+ question corpus plus one official VUNESP exam/key, run Mini-QC, persist a reproducible attempt, attach minimal optional study context, validate the alert-lifecycle schema hook, and inspect a basic topic result.

The resulting evidence can later feed Candidate Intelligence → Learning Alert Engine → Intervention → Retest without destructive redesign.

## Local real-attempt procedure (owner action required)

The staging-only legacy handoff does not satisfy the rights or homologation gates. Use a separate disposable database and a corpus whose ingestion rights and source identity have been reviewed before promotion.

1. In PowerShell, from the repository root, select a new local database path and start the loopback service:

   ```powershell
   $env:EI_DB_PATH = "$PWD\data\m001-local.sqlite"
   $env:PYTHONPATH = "src"
   python -m exam_intelligence
   ```

2. Import the reviewed dataset through the supported `question_batch_v1`/QC Builder adapter. Inspect `GET /api/v1/ingestion/batches/{batch_id}`. Resolve rights, source, key, form/occurrence and media review items. Record the human reviewer and evidence; do not use the historical BQC/RC4 staging database as a source of accepted keys.
3. Promote only records that have explicit authorized rights, verified occurrence metadata, a reviewed key and resolved required media. Confirm `GET /api/v1/question-bank/questions?limit=1000` returns at least 1,000 eligible questions and that an official VUNESP exam has a matching definitive key.
4. Open `http://127.0.0.1:8000/mini-qc`, start a session and complete at least one item. Select confidence from 1 to 5 before submitting the answer. The page creates a session context with `session_goal=Prática de questões`.
5. Find the session ID in the local SQLite database and read `GET /api/v1/sessions/{session_id}/results` and `GET /api/v1/sessions/{session_id}/diagnostics/topics`. Verify the persisted attempt has its confidence, response time, occurrence, answer-key version and scoring snapshot, and that topic diagnostics include the attempt.
6. Save only sanitized counts, hashes, schema/integrity results and the attempt/session identifiers in the gate receipt. Keep PDFs, source databases, user answers and telemetry in the local data directory.

This procedure requires the owner to complete one real attempt; until that evidence is supplied and independently checked, A07 and A09 remain open.
