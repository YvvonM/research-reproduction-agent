import json
import logging
import uuid
from datetime import datetime, timezone
from io import BytesIO

from sqlalchemy.orm import Session

from app.models import PaperExtraction
from app.schemas.extraction import ExtractionArtifact
from app.storage.r2 import upload_fileobj, delete_file


logger = logging.getLogger(__name__)


def persist_extraction(
    db: Session,
    *,
    extraction: PaperExtraction,
    artifact: ExtractionArtifact,
) -> str:
    """
    Persist a validated extraction artifact to R2 and update its
    corresponding database record.

    If database persistence fails after the upload, attempt to
    delete the newly uploaded artifact.
    """

    processing_run_id = extraction.processing_run_id

    artifact_key = (
        f"extraction-artifacts/"
        f"{processing_run_id}/"
        f"{uuid.uuid4()}.json"
    )

    # Convert the validated Pydantic model into JSON bytes.
    artifact_json = json.dumps(
        artifact.model_dump(mode="json"),
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    artifact_file = BytesIO(artifact_json)

    # Upload the artifact before marking extraction as successful.
    upload_fileobj(
        file_obj=artifact_file,
        object_key=artifact_key,
        content_type="application/json",
    )

    try:
        extraction.status = "succeeded"
        extraction.page_count = artifact.document_metadata.page_count
        extraction.extracted_text_key = artifact_key
        extraction.extraction_method = (
            artifact.extraction_metadata.extraction_method
        )
        extraction.extraction_version = (
            artifact.extraction_metadata.extraction_version
        )

        extraction.metadata_json = {
            "document": artifact.document_metadata.model_dump(
                mode="json"
            ),
            "extraction": artifact.extraction_metadata.model_dump(
                mode="json"
            ),
            "quality": artifact.quality.model_dump(
                mode="json"
            ),
        }

        extraction.completed_at = datetime.now(timezone.utc)

        db.commit()

        return artifact_key

    except Exception:
        db.rollback()

        try:
            delete_file(artifact_key)
        except Exception:
            logger.exception(
                "Failed to clean up extraction artifact: %s",
                artifact_key,
            )

        raise