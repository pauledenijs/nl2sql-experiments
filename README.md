# NL-to-SQL Experiments

Building an evaluation harness for natural-language-to-SQL (NL2SQL) over a psycholinguistic experiment database.

The database combines text from *Natural Stories* corpus with model-derived word surprisal. These scores provide linguistic predictors and condition labels for the planned NL-to-SQL evaluation.

**Current Status:** Phase 1 (Data Generation and Loading) in progress.

The project is currently a verified data pipeline. The following components are implemented:

* **Database Schema:** Designed for psycholinguistic experimental data.
* **Atomic loader:** A transactional loader with six tests covering valid loading and selected rejection rollback cases.
* **Corpus Ingestion:** Ingestion of all ten stories, with the published-count discrepancy documented.
* **Surprisal Scoring:** Computation of surprisal across the full corpus.

**SUBTLEX, sentence segmentation, and provenance emission remain unfinished.**

**Future Work (Phase 2):**

* Implementation of NL-to-SQL retrieval logic.
* Generation of "golden" question-answer pairs.
* Evaluation framework to measure retrieval accuracy.

## Verified Behavior
The pipeline has been validated against the following benchmarks:

* **Scale:** 10,256 words successfully scored for surprisal.
* **Reliability:** A transactional loader with six tests covering valid loading and selected rejection rollback cases.
* **Accuracy:** Verified 10,256 positions, matching acrosss `all_stories.tok` and `words.tsv`; paper reports 10,245. The difference is localized, but its cause remains unresolved.

## Running the Project

### Prerequisites

* **Environment:** Python virtual environment (`venv`).
* **Configuration:** A `.env` file containing database configuration, including connection URLs.
* **Model Access:** Access to gated Llama models (via HuggingFace: `meta-llama/Llama-3.2-3B`) is required for surprisal computation.
* **GPU:** CUDA required for scoring.

### Execution
The project uses a `Makefile` to standardize execution. Key targets include:

* `make up`: Set up Docker Compose services.
* `make load-stub`: Loads a 50-row fixture, not the real corpus, into the configured database.
* `make test-db`: Drop and recreate the dedicated test database, applying schema and codebook.
* `make test`: Run pytest.

*Note: Database tests are isolated and will clear the dedicated test database upon completion.*

### Full-corpus surprisal generation

With the virtual environment activated and gated model access configured:

`python src/build_stimuli.py`

Run from the repository root. This requires the configured CUDA environment and writes `data/generated/stimuli_all_stories.tsv`. It generates the file. Loading it into PostgreSQL is a separate step.

## Data and Licensing
**Synthetic Data Statement:**

This repository contains no human-subject data. Participant records and reading times in this project are synthetically generated. The stimulus text is drawn from the `Natural Stories` corpus. The corpus's self-paced reading times from human participants are deliberately exluded and are not present in this repository.

**Licensing:**
* **Code:** Licensed under the MIT License.
* **Data & Attribution:** All source data attributions and specific licensing for *Natural Stories* and *SUBTLEX* are located in `/data/source/ATTRIBUTION.md`.

## Design Decisions
Detailed architectural choices and trade-offs are documented in `decisions.md`.

Of particular note is the resolution of a units discrepancy found during Phase 1: the codebook described an obsolete `surprisal` column in bits, while the schema stored `surprisal_nats`. Correcting the metadata preserved the inherited 5-bit condition boundary, approximately 3.466 nats, which classifies 3,142 words as high surprisal. A separate diagnostic cutoff of 5 nats selects 1,794 words. The discrepancy was caught before any golden answers were generated.