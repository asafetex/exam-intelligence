# Historical handoff reconciliation ? 2026-12-04

## Scope and isolation

Run `historical-handoff-staging-fa2b674f0d784f9f` read the extracted BQC RC2 SQLite, its five original CSVs, the QDP-RC4 legacy JSONL gzip, and inventoried/extracted QDP-RC3. Output was written to a new private SQLite staging database under the OS temporary directory. The database and source bytes are not in this repository. Neither original source databases nor source files were modified. Promotion was disabled.

The earlier **564-question** count in the project state was the local QC Dataset Builder subset found in the original Builder data directory. It did not describe the separate handoff archive and must not be added to the archive totals.

## Quantitative reconciliation

| Measure | Result | Meaning |
|---|---:|---|
| BQC RC2 SQLite question records | 24,357 | 23 tables; source DB integrity `ok`; 0 FK violations |
| Original CSV data rows | 24,357 | Five CSVs; Portuguese CSV has no header; physical start-line locators were corrected |
| QDP-RC4 JSONL question records | 24,357 | 24,357 distinct legacy IDs |
| Input question representations | 73,071 | Three projections of the same legacy question population; not 73,071 unique questions |
| BQC alternatives | 63,609 | Legacy labels/order preserved |
| QDP-RC4 alternatives | 63,609 | Legacy labels/order preserved |
| Records preserved in isolated staging | 73,071 | Raw projections, source locators, IDs, observations, alerts/gaps and answer claims retained |
| Records processed | 73,071 | Parsed, stored, inventoried and included in crosswalk comparison |
| Parse/processing quarantine | 0 | No record was dropped for a parser failure |
| Review/promotion quarantine | 73,071 | All are explicitly ineligible due to unverified rights, identity and key authenticity; human review required |
| Candidate crosswalk links | 48,714 | 24,357 CSV-to-BQC ordinal candidates + 24,357 exact BQC/RC4 ID candidates |
| Ambiguous/conflicting candidate links | 8,031 | Normalized statement content differed; candidates flagged for review, not auto-rejected |
| Projection conflict flags | 16,062 | Both sides of each conflicting pair are flagged |
| Duplicate identifier groups | 0 | Does not prove that the source questions are semantically unique |
| Eligible / homologated | 0 / 0 | No automatic acceptance or promotion |
| Unprocessed | 0 | No unprocessed reasons |
| Artifacts read and SHA-256 recorded | 277 | Includes source/code/contracts/document artifacts; not all are question records |
| Immutable source observations | 7 (178,979,233 bytes) | Full private source envelopes retained in the staging DB |
| Canonical EI questions / official answer keys created | 0 / 0 | Confirms no promotion |
| Staging DB checks | `integrity_check=ok`; 0 FK violations | Checked after the import and crosswalk repair |

BQC structural validation groups were `OK_ESTRUTURAL=15,151`, `REVISAR=9,199`, and `BLOQUEADA=7`. All 24,357 imported BQC answer claims were marked `LEGADO_NAO_AUTENTICADO` and status `IMPORTADO`; these are historical claims, not official answer keys. The source records include eight annulled/outdated labels, retained as legacy assertions only.

QDP-RC4 has no non-null comments, statistics, taxonomy or teacher fields in this legacy projection. Every RC4 record is missing verified booklet, contest, education, exam, exam date, question number, organization, role, year (six records), occurrence/key verification, current validity and context. Additional RC4 flags: 9,206 legacy-review-required, one missing statement and one repeated option text. No missing value was fabricated.

## Artifact integrity

- Outer transfer verification: 41 manifest members, no hash errors.
- Inner handoff verification: BQC 57, RC3 73 and RC4 102 files; cross-hashes for BQC/RC4 and the legacy JSONL matched.
- RC3 ZIP: `QDP_RC3/MANIFESTO.json`, 73 declared members; CRC check passed and all declared SHA-256 values matched after safe extraction.
- The importer rejects unsafe archive paths and manifest mismatches. Extracted files and source bytes remain outside Git.

## Official parser goldens

### CEBRASPE PF 2025 ? Delegado

The local files match the public official publisher documents by SHA-256. The current parser read 120 question items and 120 definitive-key items and retained six annulments. This is an independent parser golden pass for that CEBRASPE layout; it does not meet the VUNESP-specific M001 gate.

- Question booklet SHA-256: `f486b7d16c70981141660b3067c36ef96e5be23c9f00a2a8ef2922882981814d` ? [official CEBRASPE booklet](https://cdn.cebraspe.org.br/concursos/pf_25/arquivos/106_PF_001_01.pdf)
- Definitive key SHA-256: `677dacc04423c68867bd3e312bd6f4f36af9d531d1e8a46536ffabd0b593b162` ? [official definitive key](https://cdn.cebraspe.org.br/concursos/PF_25/arquivos/D202E48A0B1EBF5039E398F0B49D0186DD625DFF53498E36EE4D88DE4501E3A8.pdf)
- Official contest page: [PF 2025](https://www.cebraspe.org.br/concursos/PF_25)

### VUNESP PCSP2304 ? Investigador

A local caderno/key pair was catalogued and parsed, but the VUNESP page routes ?Provas e Gabaritos? to candidate login. The local byte pair therefore has not been independently matched to an accessible official download. The key parser read 80 items; the question parser validated only the first 17 questions against that key and then failed closed on the real two-column layout at question 18. This is partial parser evidence, not a successful official VUNESP golden run and not M001 completion.

- Local caderno SHA-256: `d260d5e8cb0cb1a6de964b29c67fb1ea412e2534424df7c56b09fe86bdafef1e`
- Local key SHA-256: `16a95c2c5d39198d7275546ce8e25a772c2162456053cbf38e4ff505c14995cc`
- [VUNESP PCSP2304 contest page](https://www.vunesp.com.br/PCSP2304)

Neither private PDF is included in this repository or the audit bundle. The unauthenticated legacy corpus was not used to manufacture M001 compliance.

## Final disposition

All historical content is preserved for future controlled review. Exact ID equality and ordinal links are candidates only. The full population remains quarantined from canonical use. Do not score attempts with these legacy keys or treat source labels as official truth. No production promotion, merge, deploy or GitHub push occurred. M001 remains open for an authorized 1,000+ eligible corpus, successful independently verifiable VUNESP question/key parsing and an owner-completed real Mini-QC attempt. A09 remains pending an independent audit and explicit owner acceptance.
