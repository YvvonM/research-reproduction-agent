# from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
# from sqlalchemy.orm import Session

# from app.core.config import settings
# from app.db.dependencies import get_db
# from app.schemas.paper import PaperUploadResponse
# from app.services.paper_service import create_paper

# router = APIRouter(
#     prefix="/api/papers",
#     tags=["Papers"],
# )

# @router.post("", response_model=PaperUploadResponse, status_code=201)
# def upload_paper(
#     file: UploadFile = File(...),
#     title: str = Form(...),
#     abstract: str | None = Form(default=None),
#     authors: list[str] | None = Form(default=None),
#     publication_year: int | None = Form(default=None),
#     doi: str | None = Form(default=None),
#     source_url: str | None = Form(default=None),
#     db: Session = Depends(get_db),
# ):
#     if not file.filename:
#         raise HTTPException(
#             status_code=400,
#             detail="A filename is required.",
#         )

#     if not file.filename.lower().endswith(".pdf"):
#         raise HTTPException(
#             status_code=400,
#             detail="Only PDF files are supported.",
#         )

#     max_size = settings.MAX_PAPER_SIZE_MB * 1024 * 1024

#     file.file.seek(0, 2)
#     file_size_bytes = file.file.tell()
#     file.file.seek(0)

#     if file_size_bytes == 0:
#         raise HTTPException(
#             status_code=400,
#             detail="The uploaded file is empty.",
#         )
#     if file_size_bytes > max_size:
#         raise HTTPException(
#             status_code=413,
#             detail=f"File exceeds the {settings.MAX_PAPER_SIZE_MB} MB limit.",
#         )

#     pdf_signature = file.file.read(5)
#     file.file.seek(0)

#     if pdf_signature != b"%PDF-":
#         raise HTTPException(
#             status_code=400,
#             detail="The uploaded file is not a valid PDF.",
#         )

#     title = title.strip()

#     if not title:
#         raise HTTPException(
#             status_code=400,
#             detail="Paper title cannot be empty.",
#         )

#     normalized_authors = [
#             name.strip()
#             for author_entry in (authors or [])
#             for name in author_entry.split(",")
#             if name.strip()
#         ]
    
#     try:
#         paper = create_paper(
#             db,
#             file_obj=file.file,
#             original_filename=file.filename,
#             file_size_bytes=file_size_bytes,
#             title=title,
#             abstract=abstract,
#             authors=normalized_authors,
#             publication_year=publication_year,
#             doi=doi,
#             source_url=source_url,
#         )

#         return PaperUploadResponse(
#             id=paper.id,
#             title=paper.title,
#             abstract=paper.abstract,
#             authors=paper.authors,
#             publication_year=paper.publication_year,
#             doi=paper.doi,
#             original_filename=paper.original_filename,
#             file_size_bytes=paper.file_size_bytes,
#             sha256=paper.sha256,
#             created_at=paper.created_at,
#             processing_status="queued",
#         )

#     except Exception:
#         raise HTTPException(
#             status_code=500,
#             detail="Paper ingestion failed. Please try again.",
#         )

#     finally:
#         file.file.close()

import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.dependencies import get_db
from app.models import PaperProcessingRun, ProcessingJob
from app.schemas.paper import PaperUploadResponse
from app.services.paper_service import create_paper
from app.services.processing_dispatch_service import (
    dispatch_processing_job,
)


logger = logging.getLogger(__name__)


router = APIRouter(
    prefix="/api/papers",
    tags=["Papers"],
)


@router.post(
    "",
    response_model=PaperUploadResponse,
    status_code=201,
)
def upload_paper(
    file: UploadFile = File(...),
    title: str = Form(...),
    abstract: str | None = Form(default=None),
    authors: list[str] | None = Form(default=None),
    publication_year: int | None = Form(default=None),
    doi: str | None = Form(default=None),
    source_url: str | None = Form(default=None),
    db: Session = Depends(get_db),
):
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="A filename is required.",
        )

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=400,
            detail="Only PDF files are supported.",
        )

    max_size = settings.MAX_PAPER_SIZE_MB * 1024 * 1024

    file.file.seek(0, 2)
    file_size_bytes = file.file.tell()
    file.file.seek(0)

    if file_size_bytes == 0:
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is empty.",
        )

    if file_size_bytes > max_size:
        raise HTTPException(
            status_code=413,
            detail=(
                f"File exceeds the "
                f"{settings.MAX_PAPER_SIZE_MB} MB limit."
            ),
        )

    pdf_signature = file.file.read(5)
    file.file.seek(0)

    if pdf_signature != b"%PDF-":
        raise HTTPException(
            status_code=400,
            detail="The uploaded file is not a valid PDF.",
        )

    title = title.strip()

    if not title:
        raise HTTPException(
            status_code=400,
            detail="Paper title cannot be empty.",
        )

    normalized_authors = [
        name.strip()
        for author_entry in (authors or [])
        for name in author_entry.split(",")
        if name.strip()
    ]

    try:
        # This commits the paper, processing run, extraction,
        # processing steps and processing job.
        paper = create_paper(
            db,
            file_obj=file.file,
            original_filename=file.filename,
            file_size_bytes=file_size_bytes,
            title=title,
            abstract=abstract,
            authors=normalized_authors,
            publication_year=publication_year,
            doi=doi,
            source_url=source_url,
        )

    except Exception:
        logger.exception("Paper ingestion failed.")

        raise HTTPException(
            status_code=500,
            detail="Paper ingestion failed. Please try again.",
        )

    finally:
        file.file.close()

    # Dispatch is deliberately outside the ingestion transaction.
    try:
        processing_job = (
            db.query(ProcessingJob)
            .join(
                PaperProcessingRun,
                ProcessingJob.processing_run_id
                == PaperProcessingRun.id,
            )
            .filter(PaperProcessingRun.paper_id == paper.id)
            .one()
        )

        dispatch_processing_job(
            db,
            processing_job.id,
        )

    except Exception:
        # The paper and queued job already exist in PostgreSQL.
        # A broker failure must not turn a successful upload
        # into a failed ingestion response.
        db.rollback()

        logger.exception(
            "Paper %s was saved, but job dispatch failed.",
            paper.id,
        )

    return PaperUploadResponse(
        id=paper.id,
        title=paper.title,
        abstract=paper.abstract,
        authors=paper.authors,
        publication_year=paper.publication_year,
        doi=paper.doi,
        original_filename=paper.original_filename,
        file_size_bytes=paper.file_size_bytes,
        sha256=paper.sha256,
        created_at=paper.created_at,
        processing_status="queued",
    )
