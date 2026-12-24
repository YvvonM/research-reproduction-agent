# Research Reproduction Agent
## Technical Architecture and Implementation Overview

**Last updated:** 24 December 2026

## 1. Project purpose

The Research Reproduction Agent explores whether a multi-agent AI system can assist in reproducing computational experiments described in academic research papers.

The system is intended to transform unstructured research documents into structured, evidence-linked experimental specifications, coordinate specialist agents, and support the execution and evaluation of reproduction attempts.

The central research concerns are:

- **Methodological fidelity:** Whether the reproduction follows the original experimental procedure.
- **Numerical reproducibility:** Whether reported computational results can be independently reproduced.
- **Evidence reliability:** Whether system conclusions are traceable to relevant evidence in the source paper and execution records.

These are intended evaluation dimensions. They have not yet been experimentally validated.

## 2. Architectural principles

The system is being developed around the following principles:

1. **Separation of concerns:** Extraction, persistence, orchestration, analysis, and execution should be independently testable.
2. **Durable processing:** Processing attempts and jobs should be represented in the database rather than relying exclusively on in-memory state.
3. **Evidence traceability:** Extracted content and subsequent agent findings should retain references to their source material.
4. **Reproducibility:** Processing methods, versions, outputs, and failures should be recorded.
5. **Human oversight:** Important research decisions and uncertain interpretations should support human review.
6. **Incremental validation:** Each component should have automated tests and measurable evaluation criteria.
7. **Explicit lifecycle management:** Completion of an individual processing stage must not be confused with completion of the overall research-processing run.

## 3. Technology stack

| Technology | Responsibility | Implementation status |
|---|---|---|
| Python | Core application language | Implemented |
| FastAPI | HTTP API | Implemented |
| SQLAlchemy | Database access and ORM | Implemented |
| Alembic | Database migrations | Implemented |
| Neon PostgreSQL | Relational persistence | Connected |
| Cloudflare R2 | Original PDF and artifact storage | Connected |
| PyMuPDF | PDF text and geometry extraction | Implemented |
| Pydantic | Extraction schema validation | Implemented |
| Celery | Background task execution | Implemented |
| Redis | Message broker and task result backend | Running |
| Celery Beat | Periodic recovery scheduling | Configured |
| LangGraph | Agent and complex workflow orchestration | Planned |

## 4. High-level architecture

The intended processing pipeline is:

1. Paper ingestion.
2. PDF extraction.
3. Section detection and classification.
4. Table and figure extraction.
5. Methodology analysis.
6. Experimental specification generation.
7. Specialist agent analysis.
8. Experiment execution.
9. Result comparison and evaluation.
10. Human review and reporting.

The current implementation covers paper ingestion, background job execution, PDF extraction orchestration, and extraction artifact persistence.

The subsequent research-understanding and reproduction stages remain outstanding.

### 4.1 Current processing flow

The implemented processing path is:

```text
Client
  |
  v
FastAPI paper upload endpoint
  |
  v
Paper ingestion service
  |
  +--> Upload original PDF to Cloudflare R2
  |
  +--> Create Paper record in Neon
  |
  +--> Create PaperProcessingRun
  |
  +--> Create PaperExtraction
  |
  +--> Create ProcessingStep records
  |
  +--> Create ProcessingJob
  |
  v
Processing dispatch service
  |
  v
Redis message broker
  |
  v
Celery worker
  |
  v
Paper processing task
  |
  v
Processing orchestrator
  |
  +--> Retrieve original PDF from R2
  |
  +--> Extract PDF using PyMuPDF
  |
  +--> Validate ExtractionArtifact
  |
  +--> Persist JSON artifact to R2
  |
  +--> Update PaperExtraction in Neon
  |
  +--> Update pdf_extraction ProcessingStep
  |
  v
Extraction completed
```

The overall processing run remains running because later pipeline stages have not yet been implemented.

## 5. Database architecture

The database separates a research paper from its processing attempts and background jobs.

### 5.1 Paper

Represents the identity and source information of an uploaded research paper.

It stores:

- Paper identifier.
- Title and abstract.
- Authors.
- Publication year.
- DOI and source URL.
- Original filename.
- R2 storage key.
- Storage provider.
- File size.
- SHA-256 checksum.
- Creation and update timestamps.

### 5.2 PaperProcessingRun

Represents an individual processing attempt for a paper.

A paper can have multiple processing runs.

It stores:

- Paper relationship.
- Attempt number.
- Processing status.
- Pipeline version.
- Start and completion timestamps.
- Error information.

Processing statuses include:

- queued
- running
- succeeded
- failed
- cancelled

The processing run represents the lifecycle of the complete processing attempt, not just PDF extraction.

### 5.3 ProcessingStep

Tracks individual stages associated with a processing run.

The currently defined steps are:

- `pdf_extraction`
- `section_detection`
- `table_figure_extraction`
- `methodology_analysis`
- `experiment_specification`

Each step records its status, timestamps, errors, and output summary.

### 5.4 ProcessingJob

Provides a durable database record for background processing.

It stores:

- Associated processing run.
- Job type.
- Job status.
- Attempt count.
- Maximum attempts.
- Availability timestamp.
- Lock information.
- Celery task identifier.
- Dispatch timestamp.
- Last error.
- Completion timestamp.

The database record provides application-level job tracking and retry information independently of Celery's task-result backend.

### 5.5 PaperExtraction

Tracks the PDF extraction operation for a processing run.

It stores:

- Extraction status.
- Page count.
- Extraction method and version.
- Artifact storage reference.
- Extraction metadata.
- Start and completion timestamps.
- Error information.

The `extracted_text_key` field currently stores the R2 key of the structured extraction JSON artifact.

### 5.6 PaperSection

Will store interpreted paper sections as queryable database records.

Its fields include:

- Processing run relationship.
- Optional parent section relationship.
- Section position.
- Original heading.
- Canonical classification key.
- Proposed classification key.
- Classification type.
- Section content.
- Start and end page references.
- Confidence score.
- Classification metadata.

Supported classification types are:

- canonical
- custom
- unclassified

`PaperSection` is the primary queryable representation of interpreted sections. It is separate from the raw PDF extraction artifact.

## 6. Paper ingestion

The ingestion service is implemented in:

`app/services/paper_service.py`

Its responsibilities include:

1. Calculate the SHA-256 checksum.
2. Upload the original PDF to Cloudflare R2.
3. Create the Paper record.
4. Create the initial PaperProcessingRun.
5. Create the PaperExtraction record.
6. Create the ProcessingStep records.
7. Create the ProcessingJob record.
8. Commit the database transaction.

If database persistence fails after the original PDF has been uploaded, the service rolls back the transaction and attempts to delete the uploaded R2 object.

The API route dispatches the processing job after the ingestion transaction has committed.

Dispatch failure does not intentionally remove the persisted paper and job records. This allows processing recovery to be handled separately from the original upload request.

## 7. PDF extraction

The extraction service is implemented in:

`app/services/extraction_service.py`

Its public function is:

`extract_pdf(pdf_path) -> ExtractionArtifact`

The service uses PyMuPDF to:

- Open PDF documents.
- Reject missing and encrypted files.
- Iterate through pages in document order.
- Extract text blocks and their constituent lines.
- Preserve line breaks within blocks.
- Record block bounding boxes.
- Record page dimensions.
- Collect extraction-quality information.
- Construct and validate a structured extraction artifact.

The extraction service does not directly access the database or object storage.

### 7.1 Extraction data schema

The schema is implemented in:

`app/schemas/extraction.py`

It defines:

- `PDFDocumentMetadata`
- `BoundingBox`
- `PageDimensions`
- `TextBlock`
- `PageExtraction`
- `ExtractionMetadata`
- `ExtractionQuality`
- `ExtractionArtifact`

Pydantic validation checks coordinate ordering, page boundaries, duplicate or out-of-order block indices, page ordering, and page references.

### 7.2 Current extraction limitations

The current implementation extracts text blocks and their coordinates.

It does not yet provide:

- A complete OCR fallback pipeline.
- Semantic section detection.
- Dedicated table extraction.
- Dedicated figure extraction.
- General validation of complex multi-column reading order.

The current OCR indicator is a basic heuristic based on pages containing no extractable text. It does not detect every scanned or partially scanned page.

## 8. Extraction artifact persistence

The persistence service is implemented in:

`app/services/extraction_persistence_service.py`

It is responsible for:

1. Serializing the validated extraction artifact.
2. Uploading the artifact to Cloudflare R2.
3. Updating the associated PaperExtraction record.
4. Committing the database changes.

The database retains the R2 object key rather than embedding the complete extraction artifact.

Persistence is designed to avoid marking an extraction successful before the corresponding artifact and database reference have been persisted successfully.

## 9. Processing orchestration

The orchestration service is implemented in:

`app/services/processing_orchestrator.py`

Its current entry point is:

`process_paper_extraction(db, processing_run_id)`

It connects the ingestion, storage, extraction, and persistence layers.

### 9.1 Execution sequence

1. Retrieve the processing run.
2. Retrieve its associated paper.
3. Retrieve its PaperExtraction record.
4. Retrieve the PDF extraction processing step.
5. Mark the run, extraction record, and step as running.
6. Download the original PDF from R2.
7. Extract the PDF using PyMuPDF.
8. Persist the structured artifact to R2.
9. Update extraction metadata and status.
10. Mark the PDF extraction step as succeeded.

The original PDF is downloaded into temporary local storage during processing. The temporary directory is removed after use.

### 9.2 Lifecycle behavior

The PDF extraction step can succeed independently of the complete processing run.

The overall run remains running until all required processing stages have been completed.

This distinction is intentional. A successful extraction is not equivalent to successful research understanding or experimental reproduction.

The orchestrator also contains recovery handling for an already-persisted extraction artifact whose associated processing-step state needs to be restored.

## 10. Background processing

Celery and Redis are used to execute paper processing outside the HTTP request lifecycle.

### 10.1 Celery worker

The worker executes the paper-processing task, which claims a durable ProcessingJob and invokes the extraction orchestrator.

The job lifecycle includes:

- Queued.
- Running.
- Succeeded.
- Failed.
- Retried when eligible.

The configured maximum attempt count is three.

Task execution uses Redis as the message broker and task-result backend.

### 10.2 Celery Beat

Celery Beat is configured to schedule periodic recovery of pending processing jobs.

The recovery task is registered with a 60-second schedule.

This supports recovery of jobs that remain pending or require redispatch.

### 10.3 Workflow orchestration decision

The current extraction workflow is linear and is implemented using ordinary Python service functions executed by Celery.

LangGraph is not currently used for this stage.

LangGraph will be evaluated when the system requires more complex branching, shared agent state, specialist-agent coordination, or human-in-the-loop decisions.

Redis-backed LangGraph checkpointing is therefore not a dependency of the current extraction pipeline.

## 11. Benchmark results

### 11.1 Attention Is All You Need

The initial extraction benchmark uses the 15-page PDF of *Attention Is All You Need*.

Using PyMuPDF 2.3, the extraction produced:

| Measurement | Result |
|---|---:|
| Processed pages | 15 |
| Text blocks | 469 |
| Extracted characters | 38,949 |
| Empty pages | 0 |
| Pages flagged for OCR | 0 |
| Normalized text similarity | 100% on all pages |

A page-by-page comparison against PyMuPDF's plain-text extraction output produced identical normalized text sequences.

This is an initial text-content validation on one document. It does not establish general extraction accuracy across different paper layouts or PDF types.

### 11.2 BERT

The second benchmark uses *BERT: Pre-training of Deep Bidirectional Transformers for Language Understanding*.

The document was uploaded through FastAPI and processed by the Celery worker.

| Measurement | Result |
|---|---:|
| Processed pages | 16 |
| Text blocks | 464 |
| Extracted characters | 63,653 |
| Empty pages | 0 |
| Extraction warnings | 0 |
| Extraction status | Succeeded |
| Processing job status | Succeeded |

The structured extraction artifact was persisted in Cloudflare R2 and its reference was stored in Neon PostgreSQL.

The PDF extraction processing step was marked succeeded. Other processing steps remained pending, and the overall processing run remained running.

This demonstrates a successful application-level ingestion-to-extraction workflow for the selected BERT document. It is not a general extraction accuracy evaluation.

## 12. Testing strategy

Automated tests currently cover:

- Database connectivity.
- Extraction schema validation.
- PDF extraction behavior.
- Missing PDF handling.
- API health endpoints.
- Paper ingestion.
- Database rollback and R2 cleanup behavior.
- R2 upload, download, and deletion.
- Extraction artifact persistence.
- Processing orchestration.
- Background task behavior.

Latest previously recorded complete automated test run:

**41 passed in 13.71 seconds.**

The BERT end-to-end processing test additionally confirmed that the Celery worker could execute the extraction workflow and persist its output.

Future testing should include:

- Malformed PDFs.
- Multi-column academic documents.
- Scanned documents.
- Mixed scanned and text-based PDFs.
- More diverse heading structures.
- Complex tables and figures.
- Recovery after interrupted processing.
- Duplicate task dispatch and concurrent processing behavior.

## 13. Storage strategy

Neon PostgreSQL stores structured application data and processing state.

Cloudflare R2 stores:

- Original PDF files.
- Generated extraction artifacts.
- Future document-derived artifacts.

The database stores references to objects rather than embedding complete PDF files or large extraction artifacts in relational records.

Extraction artifacts are stored as structured JSON and validated using the Pydantic extraction schema.

Temporary local storage is used only during PDF processing.

## 14. Section detection and research understanding

This stage has not yet been implemented.

The next stage will transform the raw extraction artifact into interpreted, queryable `PaperSection` records.

The planned section-detection process will evaluate:

- PDF bookmarks and document outlines.
- Existing document structure.
- Text-block ordering.
- Heading numbering and formatting.
- Common academic section headings.
- Page boundaries and section content.

Canonical categories will be used where appropriate. Unrecognized headings should remain available as custom or unclassified sections rather than being forced into an incorrect category.

The section-detection service should preserve the distinction between original heading text and normalized classification.

Potential PDF parsing and document-structure tools will be evaluated against the existing PyMuPDF implementation before introducing additional dependencies.

## 15. Agent architecture

LangGraph is the planned orchestration framework for specialist research and reproduction agents.

Potential responsibilities include:

- Paper structure interpretation.
- Methodology analysis.
- Experimental specification.
- Dataset and implementation investigation.
- Experiment execution coordination.
- Result analysis and evidence verification.

The intended system will use shared research context containing relevant paper metadata, section content, table and figure references, evidence references, agent findings, and unresolved questions.

Agent responsibilities, state transitions, evaluation procedures, and human approval points remain to be implemented and validated.

## 16. Research evaluation plan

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

The detailed metrics, scoring procedure, benchmark selection, and experimental protocol remain to be designed.

## 17. Immediate engineering priorities

1. Evaluate PDF document structure and bookmark availability.
2. Implement section detection and classification.
3. Populate queryable PaperSection records.
4. Validate section detection against BERT and Attention Is All You Need.
5. Implement table and figure extraction.
6. Analyze research methodology.
7. Generate structured experimental specifications.
8. Introduce specialist agents and LangGraph orchestration.
9. Implement experiment execution and result evaluation.
10. Conduct systematic evaluation across multiple research papers.

## 18. Evidence and reporting discipline

Implementation status, software test results, benchmark observations, and research hypotheses must be recorded separately.

A passing software test does not establish research effectiveness.

A successful PDF extraction benchmark does not establish general document understanding.

A successful processing job does not establish that the complete research reproduction pipeline has succeeded.

All reported performance claims should identify the benchmark, evaluation method, observed result, and known limitations.