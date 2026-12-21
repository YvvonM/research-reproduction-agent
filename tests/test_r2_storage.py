
from pathlib import Path
from uuid import uuid4

from app.storage.r2 import (
    upload_file,
    download_file,
    delete_file,
    file_exists,
)


def test_r2_upload_download_and_delete(tmp_path):
    object_key = f"tests/{uuid4()}.txt"

    original_file = tmp_path / "original.txt"
    downloaded_file = tmp_path / "downloaded.txt"

    original_content = "Research Reproduction Agent storage test."

    original_file.write_text(original_content, encoding="utf-8")

    try:
        upload_file(
            file_path=str(original_file),
            object_key=object_key,
            content_type="text/plain",
        )

        assert file_exists(object_key)

        download_file(
            object_key=object_key,
            destination_path=str(downloaded_file),
        )

        assert downloaded_file.read_text(encoding="utf-8") == original_content

    finally:
        delete_file(object_key)

    assert not file_exists(object_key)
