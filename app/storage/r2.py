
import boto3
from botocore.client import BaseClient
from botocore.exceptions import ClientError
from app.core.config import settings
from typing import BinaryIO

def get_r2_client() -> BaseClient:
    required_settings = {
        "R2_ACCESS_KEY_ID": settings.R2_ACCESS_KEY_ID,
        "R2_SECRET_ACCESS_KEY": settings.R2_SECRET_ACCESS_KEY,
        "R2_ENDPOINT_URL": settings.R2_ENDPOINT_URL,
        "R2_BUCKET_NAME": settings.R2_BUCKET_NAME,
    }

    missing = [
        name for name, value in required_settings.items()
        if not value
    ]

    if missing:
        raise ValueError(
            f"Missing R2 configuration: {', '.join(missing)}"
        )

    return boto3.client(
        "s3",
        endpoint_url=settings.R2_ENDPOINT_URL,
        aws_access_key_id=settings.R2_ACCESS_KEY_ID,
        aws_secret_access_key=settings.R2_SECRET_ACCESS_KEY,
        region_name=settings.R2_REGION,
    )


def check_r2_connection() -> bool:
    client = get_r2_client()

    client.head_bucket(
        Bucket=settings.R2_BUCKET_NAME
    )

    return True


def upload_file(
    file_path: str,
    object_key: str,
    content_type: str = "application/pdf",
) -> str:
    client = get_r2_client()

    client.upload_file(
        Filename=file_path,
        Bucket=settings.R2_BUCKET_NAME,
        Key=object_key,
        ExtraArgs={"ContentType": content_type},
    )

    return object_key


def download_file(object_key: str, destination_path: str) -> None:
    client = get_r2_client()

    client.download_file(
        Bucket=settings.R2_BUCKET_NAME,
        Key=object_key,
        Filename=destination_path,
    )

def delete_file(object_key: str) -> None:
    client = get_r2_client()

    client.delete_object(
        Bucket=settings.R2_BUCKET_NAME,
        Key=object_key,
    )


def file_exists(object_key: str) -> bool:
    client = get_r2_client()

    try:
        client.head_object(
            Bucket=settings.R2_BUCKET_NAME,
            Key=object_key,
        )
        return True

    except ClientError as exc:
        status_code = exc.response.get(
            "ResponseMetadata", {}
        ).get("HTTPStatusCode")

        if status_code == 404:
            return False

        raise



def upload_fileobj(
    file_obj,
    object_key: str,
    content_type: str = "application/pdf",
) -> str:
    client = get_r2_client()

    file_obj.seek(0)

    client.upload_fileobj(
        Fileobj=file_obj,
        Bucket=settings.R2_BUCKET_NAME,
        Key=object_key,
        ExtraArgs={
            "ContentType": content_type,
        },
    )

    return object_key
