
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, model_validator, Field



class PDFDocumentMetadata(BaseModel):
    filename: str
    page_count: int = Field(ge=1)

    title: str | None = None
    authors: list[str] = Field(default_factory=list)

    creator: str | None = None
    producer: str | None = None
    pdf_format: str | None = None

    is_encrypted: bool = False

    model_config = ConfigDict(extra="forbid")




class BoundingBox(BaseModel):
    x0: float
    y0: float
    x1: float
    y1: float

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_coordinates(self):
        if self.x1 < self.x0:
            raise ValueError("x1 must be greater than or equal to x0.")

        if self.y1 < self.y0:
            raise ValueError("y1 must be greater than or equal to y0.")

        return self



class PageDimensions(BaseModel):
    width: float = Field(gt=0)
    height: float = Field(gt=0)

    model_config = ConfigDict(extra="forbid")


class TextBlock(BaseModel):
    block_index: int = Field(ge=0)
    text: str
    bounding_box: BoundingBox

    block_type: str = "text"

    model_config = ConfigDict(extra="forbid")



class PageExtraction(BaseModel):
    page_number: int = Field(ge=1)
    dimensions: PageDimensions
    blocks: list[TextBlock] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_blocks(self):
        block_indices = [block.block_index for block in self.blocks]

        if len(block_indices) != len(set(block_indices)):
            raise ValueError("Duplicate block indices found on page.")

        for block in self.blocks:
            bbox = block.bounding_box

            if bbox.x1 > self.dimensions.width:
                raise ValueError("Block exceeds page width.")

            if bbox.y1 > self.dimensions.height:
                raise ValueError("Block exceeds page height.")

        return self



class ExtractionMetadata(BaseModel):
    extraction_method: str
    extraction_version: str

    extracted_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    artifact_version: str = "1.0"

    model_config = ConfigDict(extra="forbid")


class ExtractionQuality(BaseModel):
    total_characters: int = Field(ge=0)
    empty_pages: list[int] = Field(default_factory=list)
    pages_needing_ocr: list[int] = Field(default_factory=list)

    warnings: list[str] = Field(default_factory=list)

    model_config = ConfigDict(extra="forbid")



class ExtractionArtifact(BaseModel):
    document_metadata: PDFDocumentMetadata
    extraction_metadata: ExtractionMetadata
    pages: list[PageExtraction]
    quality: ExtractionQuality

    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="after")
    def validate_page_references(self):
        page_numbers = [page.page_number for page in self.pages]

        if len(page_numbers) != len(set(page_numbers)):
            raise ValueError("Duplicate page numbers found.")

        expected_pages = list(
            range(1, self.document_metadata.page_count + 1)
        )

        if page_numbers != expected_pages:
            raise ValueError(
                "Artifact must contain every page in ascending order."
            )

        for page_number_list, field_name in [
            (self.quality.empty_pages, "empty_pages"),
            (self.quality.pages_needing_ocr, "pages_needing_ocr"),
        ]:
            if len(page_number_list) != len(set(page_number_list)):
                raise ValueError(f"Duplicate references in {field_name}.")

            if any(
                page < 1 or page > self.document_metadata.page_count
                for page in page_number_list
            ):
                raise ValueError(
                    f"Invalid page reference in {field_name}."
                )

        return self
