# Research Reproduction Agent
## Engineering Progress Record

**Date:** 24 December 2026  
**Project status:** Paper ingestion, background processing, PDF extraction orchestration, and extraction artifact persistence implemented and tested. Section detection and subsequent research-understanding stages remain outstanding.

### 1. Research motivation

The project explores whether a multi-agent AI system can assist in reproducing computational experiments described in academic research papers while maintaining methodological fidelity, numerical reproducibility, and evidence reliability.

The intended system will transform research papers into structured experimental specifications, coordinate specialist agents, and support the execution and evaluation of reproduction attempts.

The central research dimensions are:

- **Methodological fidelity:** Whether the reproduction follows the original experimental procedure.
- **Numerical reproducibility:** Whether reported computational results can be independently reproduced.
- **Evidence reliability:** Whether system conclusions are traceable to relevant evidence in the source paper and execution records.

These are research objectives and have not yet been experimentally validated.

### 2. Current technical architecture

The technology stack includes:

- **Python and FastAPI:** Application backend and API.
- **SQLAlchemy and Alembic:** Database access, ORM, and schema migrations.
- **Neon PostgreSQL:** Persistent relational data and processing state.
- **Cloudflare R2:** Object storage for original research papers and generated artifacts.
- **PyMuPDF:** PDF text and layout extraction.
- **Pydantic:** Validation of structured extraction data.
- **Celery:** Background task execution.
- **Redis:** Celery message broker, result backend, and supporting infrastructure.
- **LangGraph:** Planned orchestration of research and reproduction agents.

### 3. Implemented components

#### 3.1 Paper ingestion and data management

Implemented paper upload and storage through the FastAPI application.

The ingestion process:

1. Validates the uploaded PDF.
2. Calculates its SHA-256 checksum.
3. Uploads the original document to Cloudflare R2.
4. Creates the `Paper` database record.
5. Creates an initial `PaperProcessingRun`.
6. Creates a `PaperExtraction` record.
7. Creates the processing-step records.
8. Creates a `ProcessingJob` record.
9. Commits the database transaction.

Database persistence failures trigger transaction rollback and an attempt to clean up the uploaded R2 object.

The data model separates paper identity from individual processing attempts. This supports retries without treating every retry as a new paper.

#### 3.2 Database processing lifecycle

Implemented database models include:

- `Paper`
- `PaperProcessingRun`
- `ProcessingStep`
- `PaperExtraction`
- `PaperSection`
- `ProcessingJob`

The processing run tracks the lifecycle of a processing attempt. Individual processing steps track the status of pipeline stages, while processing jobs track background execution and retry state.

The currently defined processing steps are:

- `pdf_extraction`
- `section_detection`
- `table_figure_extraction`
- `methodology_analysis`
- `experiment_specification`

`PaperSection` is designed to hold interpreted, queryable paper sections rather than duplicate the raw extraction representation.

#### 3.3 PDF extraction schema

Implemented structured models in `app/schemas/extraction.py` for:

- PDF document metadata.
- Page dimensions.
- Text blocks.
- Bounding boxes.
- Extraction metadata.
- Extraction quality information.
- Complete extraction artifacts.

Validation covers coordinate ordering, page boundaries, duplicate or out-of-order block indices, and page references.

#### 3.4 PDF extraction service

Implemented `app/services/extraction_service.py` using PyMuPDF.

The service:

- Opens and validates PDF files.
- Rejects missing and encrypted PDFs.
- Iterates through pages in document order.
- Extracts text blocks and their constituent lines.
- Preserves line breaks within text blocks.
- Records block bounding-box coordinates and page dimensions.
- Tracks empty pages and basic OCR indicators.
- Returns a validated `ExtractionArtifact`.

The extraction service is independent of database and object-storage operations.

The current implementation extracts text blocks. It does not yet implement complete OCR fallback, semantic section detection, or dedicated table and figure extraction.

#### 3.5 Extraction artifact persistence

Implemented `app/services/extraction_persistence_service.py`.

The persistence service:

- Serializes validated `ExtractionArtifact` objects into structured JSON.
- Uploads extraction artifacts to Cloudflare R2.
- Updates the corresponding `PaperExtraction` database record with the artifact key, page count, extraction method, version, and metadata.
- Marks extraction successful only after database persistence succeeds.
- Rolls back database changes and attempts to delete the uploaded artifact if persistence fails.

Automated tests cover successful persistence, storage upload failure, and database commit failure.

#### 3.6 Processing orchestration

Implemented `app/services/processing_orchestrator.py`.

The `process_paper_extraction()` function connects the existing ingestion, storage, extraction, and persistence components.

Its workflow:

1. Loads the processing run and associated paper.
2. Retrieves the extraction record and PDF extraction processing step.
3. Marks the run, extraction record, and processing step as running.
4. Downloads the original PDF from Cloudflare R2.
5. Extracts the PDF into a structured artifact using PyMuPDF.
6. Persists the artifact to Cloudflare R2.
7. Updates the extraction record and processing step.
8. Records an extraction output summary in PostgreSQL.

Temporary local storage is used during extraction. The original PDF and generated artifact remain in R2.

The orchestrator completes only the PDF extraction stage. It deliberately does not mark the overall processing run as succeeded while subsequent stages remain outstanding.

It also includes recovery handling for cases where an extraction artifact was persisted successfully but associated lifecycle updates need to be restored.

#### 3.7 Celery and Redis background processing

Established background processing infrastructure using Celery and Redis.

Implemented:

- Celery application configuration.
- Redis-backed message broker.
- Redis-backed task result storage.
- Paper-processing background task.
- Processing-job claiming and lifecycle updates.
- Retry handling with a configured maximum attempt count.
- Processing recovery task.
- Celery Beat scheduling for periodic recovery of pending jobs.

The worker executes the extraction orchestrator rather than performing PDF extraction inside the HTTP request.

A successful BERT processing job confirmed that the background worker could retrieve a paper from R2, execute extraction, persist its artifact, and update the relevant database records.

LangGraph checkpointing is not currently required for this linear processing workflow. More complex branching and specialist-agent coordination will be evaluated when those stages are implemented.

### 4. Benchmark evaluation

#### 4.1 Initial benchmark: Attention Is All You Need

**Benchmark document:** Attention Is All You Need  
**PDF pages:** 15  
**Extraction library:** PyMuPDF 2.3

Results:

| Measurement | Result |
|---|---:|
| Pages processed | 15 |
| Text blocks extracted | 469 |
| Extracted characters | 38,949 |
| Empty pages | 0 |
| Pages flagged for OCR | 0 |
| Normalized text similarity | 100% on all 15 pages |

A page-by-page comparison against PyMuPDF's plain-text extraction output showed identical normalized text sequences across all pages.

This establishes text-content fidelity for the selected benchmark under the tested extraction configuration. It does not establish general extraction accuracy, complex reading-order fidelity, OCR accuracy, or table and figure extraction quality.

#### 4.2 End-to-end benchmark: BERT

**Benchmark document:** BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding  
**PDF pages:** 16  
**Extraction library:** PyMuPDF

The document was uploaded through the application and processed by the Celery background worker.

Results:

| Measurement | Result |
|---|---:|
| Pages processed | 16 |
| Text blocks extracted | 464 |
| Extracted characters | 63,653 |
| Empty pages | 0 |
| Extraction warnings | 0 |
| Extraction status | Succeeded |
| Processing job status | Succeeded |

The extraction artifact was persisted to Cloudflare R2:

`extraction-artifacts/24a58a6b-cb40-4914-b9ec-2e2de764dd23/e8b5862a-b475-4e84-8560-dca4a261b4cb.json`

The corresponding `PaperExtraction` record and `pdf_extraction` processing-step output summary were successfully persisted in Neon PostgreSQL.

The other processing steps remained pending.

The overall processing run remained `running`, as expected, because the complete pipeline had not yet been implemented.

This test establishes that the current ingestion-to-background-extraction path works for the selected BERT document. It does not establish general extraction accuracy across academic paper formats.

### 5. Testing

The latest previously recorded complete automated test run reported:

**41 tests passed in 13.71 seconds.**

Coverage includes:

- Database connectivity.
- Extraction schema validation.
- PDF extraction behavior.
- Missing-file handling.
- API health endpoints.
- Paper ingestion and rollback behavior.
- R2 upload, download, and deletion.
- Extraction artifact persistence.
- Processing orchestration.
- Background task behavior.

The BERT upload also provided a successful application-level processing test, confirming that the worker executed the extraction workflow and persisted the resulting artifact.

Automated test results and individual benchmark observations are recorded separately because they establish different forms of evidence.

### 6. Data representation decisions

The system separates raw PDF extraction from the interpretation of a research paper.

**Raw extraction representation**

The extraction artifact preserves:

- Document metadata.
- Page structure.
- Text blocks.
- Bounding-box coordinates.
- Extraction metadata.
- Basic quality information.

It is stored as structured JSON in Cloudflare R2, with a reference maintained in PostgreSQL.

**Interpreted section representation**

`PaperSection` will serve as the primary queryable representation of interpreted paper sections.

Each section is intended to contain:

- Original heading.
- Canonical or proposed section classification.
- Section content.
- Start and end page references.
- Optional parent section reference.
- Classification confidence and metadata.

The design prioritizes useful section-level content and page traceability.

Mandatory span-level storage, custom text-highlighting infrastructure, and unnecessarily elaborate heading and hierarchy systems are not required.

The structured extraction artifact and interpreted section records have different responsibilities and will be retained separately.

### 7. Current limitations

The following functionality remains outstanding:

- Semantic section detection and classification.
- Population of `PaperSection` records.
- PDF bookmark and table-of-contents evaluation for section detection.
- Dedicated table and figure extraction.
- Full OCR fallback.
- Methodology analysis.
- Structured experimental specification generation.
- Specialist research-agent coordination.
- Experiment environment provisioning and execution.
- Numerical comparison and reproduction evaluation.
- Human-in-the-loop review workflows.

The system currently ingests research papers and extracts and persists their textual content. It does not yet understand the research methodology or reproduce experiments.

### 8. Immediate engineering priorities

1. Implement section detection using extracted document content and available PDF structural information.
2. Classify detected sections using canonical categories while preserving unknown or custom headings.
3. Populate queryable `PaperSection` records with content and page references.
4. Test section detection against both BERT and Attention Is All You Need.
5. Implement table and figure extraction.
6. Analyze research methodology.
7. Generate structured experimental specifications.
8. Introduce specialist agents and LangGraph orchestration when the workflow requires it.
9. Implement experiment execution and result evaluation.
10. Conduct systematic evaluation across multiple research papers.

### 9. Research evaluation plan

The project intends to evaluate reproduction attempts using three primary dimensions:

| Dimension | Evaluation concern |
|---|---|
| Methodological fidelity | Whether the original experimental methodology was followed |
| Numerical reproducibility | Whether reported results can be independently reproduced |
| Evidence reliability | Whether claims and conclusions are supported by traceable evidence |

Potential reproduction outcomes are:

- Reproduced.
- Partially reproduced.
- Not reproduced.

Detailed metrics, scoring procedures, benchmark selection, and experimental protocols remain to be designed.

### 10. Evidence and reporting discipline

Implementation status, software test results, benchmark observations, and research hypotheses must be recorded separately.

A passing software test does not establish research effectiveness.

A successful PDF extraction benchmark does not establish general document understanding.

A successful processing job does not establish that the complete research reproduction pipeline has succeeded.

All reported performance claims should identify the benchmark, evaluation method, observed result, and known limitations.