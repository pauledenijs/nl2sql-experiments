# Decision log

## 2026-08-26 - Environment and data strategy

**Database runs in Docker rather than installed natively.**

Because anyone cloning the repo gets a consistent environment with one command, and because pgvector normally requires compiling.

**pgvector/pgvector:pg17 image from day one, not vanilla postgres:17.**

Because Phase 2 needs vector search for schema retrieval, and swapping the image later means a fresh volume plus a data migration. Baking the extension in now is free.

**Host port 5433, not 5432.**

Because 5432 is already spoken for by any native Postgres on the dev box. One less "port already in use" fight.

**Init scripts numbered `01_schema`/`02_grants`.**

Because they run in filename order, and you can't grant SELECT on tables that don't exist yet.

**Credentials via .env, not in the compose file.**

Because `docker-compose.yml` is public and `.env` is gitignored, so secrets stay out of the repo while `.env.example` still documents the required variables.

**Synthetic participant data, real stimuli.**

Because the eval harness needs a ground-truth answer for every one of the 50 questions, and with generated effects the truth is known by construction. Against a real corpus you'd be comparing the agent's query to your own, and a shared bug silently agrees with itself.

## 2026-08-28 - Design normalized schema

**Grain.**

A table's row is a claim about what one instance represents. `responses` is one row per participant per word. Getting this wrong is expensive to discover after data collection.

**Normalization.**

Surprisal is stored once per word in `stimuli`, not repeated on every participant's row. Otherwise a correction is a correction x100, and a database that disagrees with itself doesn't warn you.

**Aggregates remain queries for this benchmark.**

No stored averages, no materialized means. Roughly half the golden set is aggregation questions; if the answer is a column, the thing tested no longer exists. The query *is* the test.

**Composite key on `responses`: `participant_id` + `stimulus_id`.**

Chosen over a surrogate `id` because nothing else references `responses`. The usual cost of composite keys (every foreign key drags both columns along) never comes due.

**Self-paced reading over picture matching.**

Word-level grain gives three levels of nesting and makes spillover a `LAG()` window function, arising from a real psycholinguistic construct rather than a forced exercise.

**Derived `condition` added to `stimuli`.**

A departure from Natural Stories. It exists so tier-3 questions can write condition contrasts directly, and so tier-4 has a column to plant the 2% mislabeled rows in.

**Sessions table dropped.**

One session per participant means the table would be exactly one row per participant. A table needs to *vary* independently of the entity it's attached to.

**Codebook is context, not constraint.**

Postgres can enforce the acceptable values of a column (CHECK (l2_status IN (0,1,9))) but that doesn't ensure a query uses them correctly. WHERE l2_status > 0 will happily run but silently count the unknowns as L2 speakers. The constraint is enforced by the engine; the meaning has to be read by whoever writes the query. Traditionally, that's the human with the codebook open, here it's the agent.

Column comments could carry these definitions, but the codebook is a table so the retrieval layer gets a consistent structure across tables: one row per column value.

This is why "how many L2 participants" is a diagnostic tier-4 item: it doesn't test SQL, it tests whether retrieval put the right context in the prompt. 

## 2026-09-01 - Write tables

**Reading times stored as INTEGER.**

Millisecond-level readings are inherently discrete whole-number values, so an integer type is the natural fit. The float tolerance present in the evaluation harness governs how computed aggregates such as `AVG(rt)` are compared at query time. It is a concern at the analysis layer, not a storage con                  cern. Conflating the two would be a category error.

**Surprisal and frequency stored as DOUBLE PRECISION.**

Both are continuous measurements rather than discrete counts, so a floating-point type is appropriate. `NUMERIC` is designed for exact fixed-point decimal arithmetic (e.g., currency) and offers no advantage here. `REAL` would truncate precision earlier than necessary, and for no corresponding saving in space or speed.

**ON DELETE RESTRICT applied to all foreign keys.**

Research datasets are expensive to reconstruct and should never be silently reduced by an unrelated `DELETE` on a parent table. `ON DELETE CASCADE` is a common mechanism by which a routine cleanup on one table cascades into unintended mass loss across related tables. `SET NULL` was considered but is not viable on the `responses` table: `participant_id` forms half of the composite primary key, and primary key columns are not nullable.

**Condition stored as unconstrained TEXT.**

A `CHECK` constraint restricting the allowed values would be the conventional choice, but doing so would undermine the benchmark itself. Tier 4 deliberately includes approximately 2% rows with mislabeled condition values to verify whether the agent notices fragmentation. A `CHECK` constraint would reject those rows at insert time, making the tier untestable. The constraint is therefore intentionally omitted to preserve the diagnostic integrity of the benchmark.

**rt declared NOT NULL.**

The schema treats absence of a reading time as the absence of a row, not as a row containing a `NULL`. This keeps the representation of missing data unambiguous. The deliberately planted 12000 ms outlier is a genuine data value that tier 4's "longest reading time" query depends on being present and queryable. Allowing `NULL` in `rt` would introduce a second, competing representation of "no reading time" alongside sentinel values, complicating downstream analysis.

**Foreign key column types must exactly match the referenced column type.**

`responses.stimulus_id` was initially declared as `SMALLINT` while the referenced `stimuli.stimulus_id` primary key is `INTEGER`. The mismatch does not surface at small scale (under 10,000 rows) but will fail silently once identifiers exceed the 32,767 upper bound of `SMALLINT`. The constraint doesn't require identity, which is why the mismatch survives creation and fails later.

## 2026-09-05 - Postgres-only build; read-only role and grants

**Postgres from the start.**

Postgres 17 + pgvector in Docker, no DuckDB stage, no later engine port.

Starting with DuckDB would have built a temporary path that couldn't demonstrate the role boundary, per-role session settings, or the final grant model, then required a dialect and infrastructure port before production. Starting with Postgres keeps the database engine and the SQL surface aligned across phases.

Docker Postgres and managed Postgres are not the same environment. Provisioning, authentication, extensions, networking, backups, and operational permissions will differ. But they are the same engine, which removes an otherwise unnecessary application and schema migration.

DuckDB's strongest benefit here was faster local schema iteration. The schema had already been designed before implementation, so that benefit wasn't large enough to justify the temporary path.

**The read-only role and its controls.**

Role creation and grants live in `sql/02_grants.sh`, not a .sql file.

A shell file is not required to keep the password out of source control. A psql-driven .sql file could read `NL2SQL_RO_PASSWORD` with `\getenv`, branch with `\if`, and fail on errors. The official image already runs .sql files with `ON_ERROR_STOP`.

The shell file is an organizational choice. It is the clearer place to validate that the environment variable exists, invoke psql, and keep credential-dependent bootstrap work separate from schema DDL. The extension tells a reader that this is environmental setup rather than another part of the data model.

The password is safe only if the shell passes it to psql as a variable and SQL uses psql's literal quoting, `:'variable'`. Expanding it directly into a heredoc would mishandle quotes and turn the environment value into SQL text. The password stays out of git only while `.env` remains ignored and uncommitted. Compose environment variables are acceptable for local development, not the Phase 5 secret-management design.

The mixed extensions in the init directory are deliberate. One line in the `README` will record that fact so nobody has to infer whether it was intentional.

**All five capability-bearing negative attributes stated explicitly: NOSUPERUSER, NOCREATEROLE, NOREPLICATION, NOBYPASSRLS, NOCREATEDB.**

Because the grants file is a document as much as it is code. A reviewer can read the intended role boundary directly instead of reconstructing it from PostgreSQL defaults. 

All five are currently defaults, so spelling them out does not add a new enforcement layer. It records the contract and prevents role creation from depending silently on those defaults. `LOGIN` is also explicit because this is a connection identity, not only a group role.

**Separate controls for table writes and object creation.**

The SELECT-only grant is the durable object-level control on the application tables. `nl2sql_ro` has `SELECT`, not `INSERT`, `UPDATE`, `DELETE`, `TRUNCATE`, `REFERENCES`, `TRIGGER`, or `MAINTAIN`. Turning off the read-only transaction default does not grant any of those privileges. 

That grant is irrelevant to `CREATE TABLE`. Two separate controls currently stand between `nl2sql_ro` and a regular table in public:

1. `default_transaction_read_only = on` rejects `CREATE TABLE` because PostgreSQL disallows `CREATE` in a read-only transaction. 

2. If a role turns that setting off, it still has `USAGE` but not `CREATE` on schema `public`. PostgreSQL removed `CREATE` on public from `PUBLIC` for new databases in version 15. Upgraded or restored databases can retain the older permission, so the test suite must assert the actual schema privilege rather than rely only on the server version. 

Tested with the default active: `CREATE TABLE` as `nl2sql_ro` returns `ERROR: cannot execute CREATE TABLE in a read-only transaction`.

The second layer still needs its own test:

Set `default_transaction_read_only = off` as `nl2sql_ro`. Attempt to create a regular table in `public`. Confirm that it fails for lack of schema `CREATE`.

Temporary tables are a separate privilege surface. PostgreSQL grants database `TEMPORARY` to `PUBLIC` by default. Once the role turns off its read-only default, it may still be able to create and write temporary tables. That is acceptable only if the boundary means "cannot change application data or persistent schema." If the boundary means "cannot perform any write," database `TEMPORARY` also has to be addressed.

Executable functions and role memberships are separate surfaces as well. SELECT-only table grants are the hard control on direct access to those tables, not a complete proof that every callable database operation is read-only.

**statement_timeout and default_transaction_read_only set on the role, not only in the client.**

Because the default belongs to the identity, not to one caller. Every session that logs in directly as `nl2sql_ro` receives both settings: agent, psql, a notebook, or a future second service.

A client-side setting would require every caller to remember it. A role default gives new direct-login sessions the intended starting state automatically.

The boundary is narrower than "every session using the role." PostgreSQL applies role settings at login. A connection authenticated as another identity and followed by `SET ROLE nl2sql_ro` does not receive them.

Both settings are `USERSET`. The session can turn them off, and the role can change its own future session defaults. `statement_timeout` is therefore a resource guardrail, and `default_transaction_read_only` is a write-safety guardrail. Neither is an authorization boundary. The grants underneath them are what protect application objects after deliberate override.

**Both GRANT SELECT ON ALL TABLES and ALTER DEFAULT PRIVILEGES.**

Because default privileges aren't retroactive. They govern objects created after the command runs. The seven existing tables therefore need the snapshot grant, while default privileges cover tables created later. 

Neither command alone covers both existing and future objects.

Default privileges attach to the role that creates the object, in the current database. They are not inherited from roles that the creator happens to belong to. The command should therefore name the intended owner with `FOR ROLE` rather than leave that relationship implicit.

A table created by any other owner role will not automatically become visible to `nl2sql_ro`. That is a silent omission rather than a creation error. Phase 5 needs this in its runbook if a second owner role appears.

**Open item (not yet resolved)**

Role creation currently lives in the local environment layer, not the portable database-provisioning layer.

`02_grants.sh` depends on the Docker entrypoint. Managed Postgres has no Compose file and no `/docker-entrypoint-initdb.d`. Docker init scripts also run only against an empty data directory, so changing this file does not update an existing local cluster.

The role is reproducible anywhere the Docker project is initialized from an empty volume with the required environment, but there is no artifact that provisions or reconciles it on a managed instance.

Phase 5 owes a provider-compatible bootstrap script, infrastructure definition, or documented runbook step. Due before Phase 5 exits development.

**TCP authentication verified; password enforced.**

Closed 2026-09-05.

The container's `pg_hba.conf` has trust for local Unix-socket connections and an entrypoint-appended `scram-sha-256` catch-all for TCP connections.

A host connection to the published container port does not originate from the container's `127.0.0.1/32`. It therefore does not match the loopback trust rule. It falls through to the TCP catch-all, where the `nl2sql_ro` password is enforced rather than bypassed.

Verified on 5 September 2026 over TCP as `nl2sql_ro`: an incorrect password was rejected with `FATAL: password authentication failed`; the configured password authenticated successfully.

Rejected: leaving the password untested until Phase 2. That would have carried a known authentication gap forward for no benefit and made the first psycopg connection responsible for discovering bootstrap errors. 

Accepted: publish PostgreSQL as `127.0.0.1:5433:5432` and verify the final connection path now. The loopback-only binding gives host-side psycopg and evaluation code access on port 5433 without exposing PostgreSQL on every host interface. Loopback binding and `scram` are independent controls: the binding limits who can reach PostgreSQL while `scram` makes reachability insufficient without a password.

## 2026-09-07 - Phase 1 schema closure

**rt removed, superseding the 1 September decision.**

Because rt is exactly `offset_ms` - `onset_ms` when both timestamps use the same session clock. Storing all three creates two sources of truth and permits rt to disagree with the timestamps. Queries calculate it when needed. The 1 September entry remains in the log as the record of the earlier decision.

**Singleton dataset versioning, not per-row versioning.**

Because only one generated dataset needs to be loaded at a time. Per-row versioning would add `dataset_version_id` to fact-table keys and require a version predicate in all golden-set questions; one omitted predicate could silently mix versions. The dataset_versions manifest keeps the seed, generator version, parameters, timestamp, aggregates, and validation history without putting a version foreign key on every fact row.

**03_codebook.sql is the source of truth; docs/codebook.md is generated from it.**

Because the SQL codebook is what the agent queries and what can be validated against the live schema. Maintaining an independently editable Markdown copy would allow meanings to drift. If the files disagree, 03_codebook.sql wins and docs/codebook.md is regenerated.

**stimuli.condition stays stored even though its canonical value is derivable from surprisal.**

Because `condition` is a semantic classification produced by generator policy, not a lossless arithmetic identity. It freezes the surprisal constrast used by tier-3 questions and preserves the deliberately noncanonical labels emitted for 2 percent of rows. Recomputing `condition` in every query would duplicate the threshold rule, allow the golden questions to define the contrast differently, and erase the label-normalization problem those rows are intended to test.

This is the asymmetry with rt: rt has one exact formula and should never disagres with its inputs. `condition` represents a versioned analytical decision and its stored surface label is deliberately allowed to differ from the canonical label. `surprisal` remains the numeric source used to validate the classification; `condition` remains the generated categorical value used for contrasts and normalization tests.

## 2026-09-09 - Stimulus ingestion and loading

### Decided

**Natural Stories text will be committed to the repository and not fetched at build time.**

Because downloading it during the build would create an external build dependency and could undermine reproducibility if the upstream corpus changed.

**The repository will use separate licenses for code and data.**

Because separate licensing keeps the applicable terms for corpus-derived data distinct from independently written code; a single repo-wide license would either over-restrict the code or misrepresent the data.

**Natural Stories `item` maps to story and `zone` to word.**

Because preserving the corpus coordinates provides a stable source mapping.

**`word_position` will be numbered within each sentence.**

Because its meaning must remain stable and unambiguous across stories and sentences.

**`word` will preserve corpus punctuation with normalization performed only for lexical lookup.**

Because the stored stimulus preserves the punctuated form required as input to surprisal computation.

**Word length will be derived rather than stored.**

Because it is a deterministic property of the stored word and should not become a second value that can drift out of agreement.

**`condition` will be stored on `responses`, not `stimuli`, superseding the 2026-09-01 decision.**

Because condition is generated contamination rather than a Natural Stories annotation and therefore belongs with the generated observations.

**Zipf frequency will come from SUBTLEX and remain nullable.**

Because proper nouns and rare forms may have no SUBTLEX match, and absence is not equivalent to zero frequency. 

**Surprisal will be stored in nats.**

Because the unit must be explicit and consistent across generation, storage, and analysis.

**Tables will load in a topological ordering of the foreign-key graph.**

Because every referenced parent row must exist before its dependent rows are loaded.

**The generator, not PostgreSQL, will assign keys shared across generated TSVs.**

Because files such as `stimuli.tsv` and `responses.tsv` must agree on `stimulus_id` before loading, and `stimuli.stimulus_id` is `NOT NULL` with no default. The same inputs and generation seed must produce the same keys.

**Generated tab-separated files will use `\N` for NULL and load with `HEADER MATCH`.**

Because the writer and PostgreSQL must share an explicit missing-value marker, while header validation prevents column-name and ordering drift.

**The dataset manifest will begin with `validation_status = 'pending'` and change to `valid` only after all validation and loading operations succeed.** 

Because an incomplete or partially loaded dataset version must never be exposed as valid.

**The repository's `./data/source` directory will be mounted read-only inside the database container at `/data`.**

Because the loader needs a stable in-container path but must not modify committed source data.

### Open

**Surprisal provenance remains open and must be decided before the stub is replaced with the full Natural Stories file.**

Because the storage unit is fixed as nats, but the source model, model version, tokenizer, and subword-to-word aggregation method have not yet been selected.

**The `responses` schema must gain a `condition` column before the generator writes `responses.tsv`.**

Because `condition` must be materialized, but the current table has no column to store it.

**The unit at which noncanonical condition labels are planted remains open and must be decided before response generation.**

Because planting per response allows two participants to receive different labels for the same stimulus, while planting once per stimulus and copying the label to every response produces consistent stimulus-level dirt.

**Whether punctuation counts toward analytical word length remains open and must be decided before word-length questions are finalized.**

Because the current default is `length(word)`, which counts the characters in the stored punctuated form, while punctuation-stripped character counting has not been implemented.

### Verified today

**`\N` and `HEADER MATCH` load successfully.**

Observed output: `COPY 50`.

**An empty string in a numeric field is rejected rather than silently converted to zero.**

Observed output: `ERROR: invalid input syntax for type double precision`.

**A nullable Zipf frequency survives the TSV-to-PostgreSQL round trip as SQL NULL.**

Observed output: `SELECT count(*) FROM stimuli WHERE zipf_frequency IS NULL;` returned `1`.

**A quoted stimulus survives CSV parsing correctly.**

Observed output: the TSV field `"""If"` loaded as `"If`, and PostgreSQL returned a character length of `3`.

## 2026-09-10 - Manifest loading

**Insert a pending manifest before loading**

Decided to commit the dataset manifest as `pending` before data loading begins, then update it to `valid` only in the transaction that commits the complete dataset because the manifest is intended to distinguish a load in progress from a completed load, and partial data must never be labeled valid.

## 2026-09-14 - Manifest loading

**The loader will insert only the final valid manifest.**

Changed the 2026-09-10 decision: `load.py` will not create a `pending` manifest; it inserts with  `validation_status=valid` only after every table has copied and passed all row-count assertions.

This changed because `pending` status has no consumer and could not be observed by other sessions: the manifest insert, table copies, and status update all occur in a single transaction. 

A manifest row should therefore exist only for a complete dataset. By keeping the insert inside the transaction, either the data and manifest commit together or neither does.

The `validation_status` column is retained despite `valid` being the only permitted value today, as it explicitly states the current contract and provides a clear migration point should a later phase need to persist invalid datasets.

## 2026-09-15 - Project structure

**The Phase 1 loader implementation remains flat in `src/load.py`.**

Because the immediate goal is to prove the loader against known fixtures rather than to design the final package structure. Packaging (e.g., `__init__.py`, `pyproject.toml`, and `pip install -e .`) is deferred until the loader contract is stable. Shared connection code will move to `db.py` only when more than one implemented module requires it.

## 2026-09-16 - Testing strategy

**Hand-written TSV fixtures will be used as stand-ins for generator output.**

Because they provide known outcomes now: the valid stub must load, while each malformed fixture must fail without leaving rows or a manifest. The generator will later produce files against this already-tested loader contract.

## 2026-09-17 - Database versioning

**Only one active dataset version will be kept per database.**

Because mixing old and new rows could create a partial or mixed-version dataset, while automatic truncation could destroy data without an explicit operator decision. The emptiness check covers all ordinary tables in public schema (excluding `codebook`, which is static reference data).

This decision makes the absence of version foreign keys in `stories` and `stimuli` deliberate: `dataset_versions.dataset_version` is the primary key of the manifest and the label for the one active dataset. It is not a foreign key carried by every generated row. Evaluation results must record the dataset-version label used for each run to support cross-version comparison.

Consequences:

* A second load into a populated database fails before `COPY`.
* Replacing a dataset requires an explicit reset.
* Ordinary and golden SQL do not need a dataset-version predicate.
* Raw cross-version SQL analysis is not supported.
* Supporting coexisting raw versions later will require a new decision and a migration to versioned keys/foreign keys.

During development, `docker compose down -v` will be used as a deliberate reset before a successful load. The loader itself never truncates or replaces data implicitly.

## 2026-09-18 - Loader contract and fixtures

**The loader contract will be independent and atomic.**

Because the TSV header must be checked against an independent expectation rather than a list derived from the header itself. The loader follows a strict sequence:
1. Require declared input tables.
2. Preflight check of TSV headers and row counts.
3. Open one transaction.
4. Refuse if non-static public tables contain rows.
5. Topologically sort supplied tables via PostgreSQL foreign keys.
6. Stream TSVs through `COPY`.
7. Assert copied row counts.
8. Insert the final manifest as valid.
9. Commit only on success.

The current `REQUIRED_TABLES` and `COLUMNS` contract contains only `stories` and `stimuli`. Contracts for later generator tables will be added only when those files exist and can be tested.

**Each malformed fixture will contain exactly one defect.**

Because multiple defects in one file allow the first error to mask the second. This isolates specific failure modes: `stimuli_empty_frequency.tsv` isolates numeric type conversion (`InvalidTextRepresentation`), and `stimuli_unterminated_quote.tsv` isolates CSV structure (`BadCopyFileFormat`).

### Verified Behaviors (2026-09-18)

**Observed Results:**

| Test | Outcome | `stories` | `stimuli` | dataset_versions |
| :--- | :--- | :--- | :--- | :--- |
| Valid stub load | Committed; valid manifest inserted | 10 | 50 | 1 |
| Second load | Refused before copying (`RuntimeError`) | 10 | 50 | 1 |
| Header mismatch | Rejected by Python before connecting (`ValueError`) | 0 | 0 | 0 |
| Empty `zipf_frequency` | PostgreSQL rejected (`InvalidTextRepresentation`); transaction rolled back | 0 | 0 | 0 |
| Unterminated quote | PostgreSQL raised `BadCopyFileFormat`; rolled back | 0 | 0 | 0 |

**Key Observations:**

* **Transactional Atomicity:** After a malformed stimulus load, `stories` count is 0. Since stories are copied first in the transaction, this proves that a later failure in the same transaction successfully rolls back previous copies.
* **Manifest Integrity:** No partial data or false manifests survive a failed load.
* **Preflight Validation:** Header mismatches are caught before a database connection is ever opened.

## 2026-09-23 - Repeatable local commands

**Add a root-level Makefile for common Compose and stub-loading commands.**

Because loading .env and reconstructing the long loader invocation each session is easy to get wrong. named Make targets make the workflow repeatable. Keep the scratch database reset as an explicit target because it removes stored data.

## 2026-09-28 - Repeatable loader validation

**Dedicated test database.**

Run loader tests against `nl2sql_test` and verify its name before clearing tables. Because the loader requires an empty database, tests need a clean starting point without removing experimental data.

**Schema-driven cleanup.**

Discover the public tables before each reset and truncate them except for `codebook`. Because tables may be added to the schema and codebook is static reference data, cleanup must adapt without deleting reference values. `01_schema.sql` creates `codebook` but does not populate it, so the fixture's before and after comparison is provisional until codebook rows are added.

**Make-managed test workflow.**

Keep `make test-db` separate from `make test`. Because `test-db` drops and recreates the test database, routine test runs should load `.env` and run pytest without rebuilding it. `make reset` destroys the PostgreSQL volume, including `nl2sql_test`, so run `make test-db` again after a reset. The valid-stub test checks for 10 stories, 50 stimuli, and one dataset version.

**Grant coverage.** `make test-db` applies `sql/01_schema.sql` but does not run `02_grants.sh`. Because those grants are not applied to the test database, these loader tests do not verify read-only permissions.

### Verified Behaviors (2026-09-28)

**Observed Results:**

The valid-stub load is now automated in `tests/test_load.py`. The remaining manual checks are pending migration.

## 2026-10-06 - Automate loader failure checks

**Move the remaining verified loader behaviors into pytest.**

Because the September 18 checks were manual observations, the loader test suite now reruns the remaining four against `nl2sql_test`: a second load is refused without changing the 10/50/1 counts; a mismatched header raises `ValueError` before the loader connects; and empty frequency and unterminated quote fixtures raise their expected PostgreSQL errors. Both PostgreSQL failures leave zero stories, zero stimuli, and zero dataset versions, verifying transaction rollback.

## 2026-10-20 - Verify Natural Stories source positions and wordforms

**Use the downloaded corpus counts.** 

`all_stories.tok` contains 10,256 word rows. The paper reports 10,245. Stories 6 and 10 account for the differences in the per-story counts. Because the cause remains unknown, retain the downloaded rows rather than removing eleven to match the paper.

| Story | Downloaded rows | Published words | Difference |
| --- | ---: | ---: | ---: |
| 1 | 1,073 | 1,073 | 0 |
| 2 | 990 | 990 | 0 |
| 3 | 1,040 | 1,040 | 0 |
| 4 | 1,085 | 1,085 | 0 |
| 5 | 1,013 | 1,013 | 0 |
| 6 | 1,099 | 1,089 | +10 |
| 7 | 999 | 999 | 0 |
| 8 | 980 | 980 | 0 |
| 9 | 1,038 | 1,038 | 0 |
| 10 | 939 | 938 | +1 |
| **Total** | **10,256** | **10,245** | **+11** |

**Join the files by story and posiotion.**

`all_stories.tok` and the `.shole` rows of `words.tsv` each contain 10,256 positions, with zero positions unique to either file. Because the position sets match, story and position form the alignment key.

**Use `all_stories.tok` for `stimuli.word'.**

The files disagree on exactly one wordform: at story 2, position 749, `all_stories.tok` has `peaked` and `words.tsv` has `peeked`. The repository notes that wordform differences reflect typos in the SPR experiment as run, and its history shows this `.tok` row changing from `peeked` to `peaked`. Use the `.tok` form for the stimulus and the shared position for annotations from `words.tsv`. Because spelling differs at this position do not require wordform equality when joining the files.

## 2026-10-21 - Verify surprisal alignment and scoring

**Use one constructed text for alignment and scoring.**

Join the `all_stories.tok` wordforms with single spaces, separately for each story. Because `.tok` records word order but not interword whitespace, this makes the model input explicit and ensures alignment and scoring use identical text.

**Use the Llama 3.2 3B tokenizer's verified word groups.**

With special tokens disable, its subtokens reconstruct all 10,256 corpus words exactly: zero word failures and zero story failures. Because each group also respects the word boundaries, the group sizes can identify which subtoken surprisals belong to each word.

**Score each token from the preceding position.** 

The scoring tokenizer places BOS at position 0. A five-ID example produced four surprisal values; the value for the first text token agreed with an independent lookiup from the BOS logits. Because the causal logits predict the next token, pair `logits[:-1]` with `input_ids[1:]`. 

**Transfer alignment groups to the scoring sequence.**

For story 1, scoring IDs after BOS exactly matched the IDs used for alignment. Its 1,073 words formed groups containing 1,291 subtokens, and scoring produced 1,291 surprisal values. Because the IDs match and the lengths agree, these groups refer to the values produced by the scoring path.

**Record the verified runtime.**

The working model run used `meta-llama/Llama-3.2-3B`, `torch 2.14.1+cu130`, an RTX 5090, and fp32 model weights. Because model output depends on the runtime and checkpoint, retain these details with the eventual generated dataset.

**Record gated model access.**

Reproducing the Llama 3.2 3B run requires a Hugging Face account with access to [meta-llama/Llama-3.2-3B](https://huggingface.co/meta-llama/Llama-3.2-3B), acceptance of its access terms, and local authentication with a user token (`hf auth login`). Because a new machine can otherwise receive a 403 before scoring starts, document this requirement alongside the runtime versions. Do not commit the token.

## 2026-11-03 - Load the first real surprisal slice

**Build one story end to end expanding the generator.**

The story 1 builder read `all_stories.tok`, joins its words with single spaces, tokenizes, scores, sums subtoken surprisals by word, and writes a loader-compatible TSV. Because this checks the interfaces between generation and loading, keep the first implementation scoped to one story.

**Use explicit placeholders for deferred fields.** 

Emit `sentence_num=1` for every row and '\N' for `zip_frequency`. Because sentence segmentation and the SUBTLEX join are separate tasks, these fields must remain recognizable as incomplete rather than contain invented measurements.

**Preserve the verified scoring path.**

Require BOS at position 0 and require scoring IDs after BOS to equal alignment IDs. Compute next-token surprisal with the verified shift-and-gather operation, then sum using the word group sizes. Because alignment and scoring must refer to the same subtokens, reject mismatched IDs, counts, or non-finite scores.

**Verify the generated file through the existing loader.**

The TSV contained 1,073 data rows plus its header and loaded successfully into `nl2sql_test` alongside the stories file. Because generation is only useful if its output satisfies the database contract, use a real load as the acceptance check for this slice.

**Record the observed 5.0-nat split without generalizing it.**

PostgreSQL reported 1,073 stimuli: 192 above 5.0 nats (17.9%) and 881 at or below 5.0 nats (82.1%). All 1,073 frequency values were NULL as intended. Because this result covers only story 1 and includes its BOS-conditioned first word, it does not yet validate the threshold across the corpus.

**Restructure before scoring all ten stories.**

The current scoring function loads the model internally. Move model loading outside the per-story loop, check each story's token length including BOS against the context limit, and decide and record 'overflow_policy'. Because ten-story scoring has not run, neither context fit nor overflow behavior is verified yet.

## 2026-11-10 - Score and load all ten stories

**Load the model once and score stories separately.**

Generalize the reader to validate each story against its verified word count and sequential zones, and pass the loaded model into the scoring function. Because every story uses the same model, load its weights once while preserving separate whole-story context.

**Reject context overflow explicitly.**

Set `overflow_policy=error` and compare each input length, including BOS, against the model's configured context limit. Because silent truncation would change the scored text, reject oversized input rather than truncate or split them. All ten stories fit the 131,072-token limit; the longest was story 6 at 1,350 tokens including BOS. The overflow policy was not triggered.

**Verify the generated corpus through the existing loader.** 

Write continuous stimulus IDs from 1 through 10,256, retaining each word's story ID and zone. The generated TSV loaded successfully into `nl2sql_test`, with 10,256 scored rows and zero missing surprisals. Frequency lookup remains deferred, so all frequencies are NULL.

**Treat the current sentence representation as provisional.**

All sentence numbers remain 1, and `word_position` currently contains the story-global zone. The uniqueness constraint passes because zones are unique within each story; this does not validate the intended sentence-local representation. Because the 09-09 decision specifies positions within sentences, segmentation must assign sentence numbers and sentence-local positions together.

**Record the distribution before interpreting a diagnostic cutoff.**

The corpus minimum rounded to 0.000 nats, median was 2.044, mean was 2.779, and maximum was 22.774. At 5.0 nats, 1,794 words were above the cutoff and 8,462 were at or below it. Thus 5.0 nats sits at the empirical 82.51 percentile. This was a diagnostic cutoff, not verification of the codebook's canonical condition boundary.

| Story | Words | Min | Median | Mean | Max | % at or below 5 nats |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 1073 | 0.002 | 1.784 | 2.659 | 15.697 | 82.11 |
| 2 | 990 | 0.009 | 2.377 | 3.127 | 15.680 | 78.59 |
| 3 | 1040 | 0.001 | 2.247 | 2.951 | 22.774 | 80.87 |
| 4 | 1085 | 0.002 | 2.053 | 2.849 | 14.381 | 81.38 |
| 5 | 1013 | 0.003 | 1.787 | 2.561 | 21.027 | 85.19 |
| 6 | 1099 | 0.001 | 2.292 | 2.978 | 17.123 | 80.71 |
| 7 | 999 | 0.002 | 1.975 | 2.645 | 18.014 | 84.58 |
| 8 | 980 | 0.003 | 1.956 | 2.667 | 15.182 | 83.06 |
| 9 | 1038 | 0.000 | 2.155 | 2.920 | 20.694 | 80.92 |
| 10 | 939 | 0.001 | 1.818 | 2.383 | 16.980 | 88.39 |

These scores include each story's BOS-conditioned first word. Displayed minimum are rounded, not evidence of exact zero values.

## 2026-11-11 - Correct codebook units and seed loader-test reference data

**Correct the codebook column name and unit.**

The codebook described `stimuli.surprisal` in bits using -log2, while the schema and builder use `stimuli.surprisal_nats` with natural logarithms. Update the column name, unit, and formula. Because the computed values already follow the nats storage decision, correct the metadata without converting the scores.

**Preserve the existing canonical conditions.** 

The codebook defines low surprisal as below 5.0 bits and high surprisal as at or above 5.0 bits. Express the boundary as `5 * ln(2)` nats, preserving both the labels and the strict/inclusive comparisons. Because correcting metadata must not silently redefine conditions, do not replace this with a 5.0-nat boundary. The 5-bit boundary stands as the inherited condition definition, not as a newly validated experimental choice.

**Record the consquence of the unit mismatch.**

Diagnostic queries found 3,142 words strictly above 5 bits converted to nats, compared with 1,794 strictly above 5 nats: a difference of 1,348 words. Because the stale metadata could have produced future golden answers that disagreed with the stored scores, retain this discrepancy in the decision log. 

**Verify the inherited condition boundary inclusively.**

At `5 * ln(2) nats, 7,114 words are below the boundary and 3,142 are at or above it; none fall exactly on it. The inherited split is therefore 69.36% low and 30.64% high, rather than the 82.51%/17.49% split produced by a 5.0-nat cutoff. Because this preserves the existing codebook definition, retain it for now; reconsidering the boundary once golden questions exist remains open.

**Seed codebook rows in the test database.** 

Apply `sql/03_codebook.sql` after `sql/01_schema.sql` in `make test-db`. Require a nonempty codebook snapshot in the loader fixture and preserve it during cleanup. Because comparing two empty snapshots proves nothing about preserving reference data, this replaces the provisional setup recorded in September. The database must be rebuilt to receive the seed.

**Restore sentence-level position semantics during segmentation.**

The generator currently writes story-global zones as `word_position`, contrary to the 09-09 decision. Keep that standing decision: assign positions within each sentence when segmentation is implemented. Because the original zone is the join key to `words.tsv`, retain it in an explicit mapping or separate column rather than discard it. The representation for preserving that source key remains to be chosen.

## 2026-12-01 - Validate supplied sentence alignment

**Use the aligned CoNLL-X source for sentence membership.**

Validate `parses/ud/stories-aligned.conllx`, stored locally as `data/source/stories-aligned.conllx`. Because its sentence blocks contain source TokenIds, map sentence membership by story and zone rather than infer boundaries from terminal punctuation.

**Verify published sentence counts per story.** 

All ten observed per-story sentence counts match the published values exactly, totaling 485. Tests assert both the per-story counts and the total.

The downloaded corpus has eleven more word positions than the published counts, with no difference in per-story sentence totals. Equal totals are consistent with offsetting additions and removals, so they establish neither unchanged text nor unchanged sentence boundaries. The cause remains unresolved.

**Verify complete and unambiguous zone coverage.**

Distinct story/zone keys from the aligned file exactly match all 10,256 positions in `all_stories.tok`, with no positions unique to either source. No zone belongs to multiple sentence blocks. Because a corpus word may correspond to several parse tokens, derive membership from grouped zones rather than treating every parse row as a separate stimulus.

**Validate the observed TokenId forms.** 

The file contains unsuffixed IDs, numeric subtoken suffixes, and `.word` suffixes. No `.whole` suffixes occur. Because all observed forms identify their source zone through the first two components, retain that mapping and reject unrecognized suffixes.

**Separate source validation from builder integration.**

The builder still emits placeholder sentence numbers and story-global positions. Next, number sentences within each story and rank distinct zones within each sentence, preserving the original zone mapping. Because whole-story model input remains unchanged, updating positional metadata does not require recomputing surprisal.

## 2026-12-07 - Integrate sentence-level stimuli and enforce metadata contracts

**Share sentence parsing between the builder and tests.**

Extract the aligned CoNLL-X reader into `src/sentence_alignment.py`, accept an explict source path, and anchor the default to the repository root. Keep the published sentence counts in one shared definition. Because the builder and tests require the same interpretation, avoid duplicate parsers and working-directory-dependent source paths.

**Derive sentence-local positions from distinct source zones.**

Collapse split parse tokens within each sentence while preserving order. Number sentences from 1 within each story and whole-word positions from 1 within each sentence. Because parse-token indices include separately tokenized punctuation, they cannot directly represent corpus word positions.

**Retain the original zone in PostgreSQL.**

Add positive, non-NULL `zone` to `stimuli`, enforce `UNIQUE(story_id, zone)`, and retain the existing sentence-local uniqueness constraint. Extend the loader, TSV writer, fixtures, and codebook to the eight-column contract. Because zone identifies the source word independently of segmentation, preserve it for direct joins and investigation without recomputing the mapping.

**Require scored surprisal.**

Make `surprisal_nats` NOT NULL. Because the pipeline supplies a BOS-conditioned value for each story's first word and scores every remaining word, missing surprisal has no intended meaning in the current dataset.

**Define the current meaning of missing frequency.** 

NULL frequency means SUBTLEX enrichment has not yet been performed for this dataset version. Because no lookup has run, NULL does not establish an unmatched wordform and must not be interpreted as zero frequency. Revisit the definition when the frequency join and unmatched-word policy exist.

**Validate codebook references against the live schema.**

Add a test that anti-joins every seeded codebook reference against PostgreSQL columns. Remove references to nonexistent `stimuli.condition` and `stimuli.length`, and correct `frequency` to `zip_frequency`. Because codebook metadata describes stored columns, keep planned conditions and derived-measure definitions in design documentation until their stored columns exist.

**Document the loader's emitted status value.**

Replace unsupported validation-status with `valid`. Extend the valid-load test to require documentation of the emitted value. Because an existing column can still have a stale value metadata, column-reference validation alone is insufficient.

**Verify seeded codebook contents.**

The rebuilt test dataset continas 28 codebook rows, including the frequency-NULL definition. Automated tests confirm that every seeded column reference exists and that the loader's emitted `valid` status is documented. Because row counts alone cannot establish correctness, use these checks to validate the contents.

**Verifiy the final generation and loading sequence.**

Rebuild `nl2sql_test`, pass all 13 targeted tests, regenerate the full TSV, and load it through the existing loader. The subsequent SQL query reported 10,256 words, 485 distinct story/sentence pairs, and zero missing surprisals.

The automated tests separately verify complete source-zone coverage and contiguous sentence numbers and sentence-local positions across the corpus. All ten scoring inputs fit the 131,072-token context limit; the longest was story 6 at 1,350 tokens including BOS.

**Open - restore condition metadata when `responses.condition` exists.**

Re-add the column description, canonical `low_surprisal` and `high_surprisal` values, and deliberately noncanonical `LOW_SURPRISAL` and `HIGH_SURPRISAL` variants required. Because these variants are planted data-quality cases, preserve their definitions for generator implementation wihtout documenting a nonexistent column.