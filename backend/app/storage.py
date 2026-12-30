from typing import BinaryIO

import boto3
from botocore.config import Config
from botocore.response import StreamingBody

from app.config import settings

s3 = boto3.client(
    "s3",
    endpoint_url=settings.s3_endpoint_url,
    aws_access_key_id=settings.s3_access_key,
    aws_secret_access_key=settings.s3_secret_key,
    region_name=settings.s3_region,
    config=Config(
        s3={"addressing_style": "path"},
        # Newer versions add a checksum that not every S3 service understands.
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
        connect_timeout=5,
        read_timeout=60,
        retries={"total_max_attempts": 2},
    ),
)


def save_pdf(key: str, file: BinaryIO) -> None:
    file.seek(0)
    s3.put_object(Bucket=settings.s3_bucket, Key=key, Body=file, ContentType="application/pdf")


def save_video(key: str, video: bytes) -> None:
    s3.put_object(Bucket=settings.s3_bucket, Key=key, Body=video, ContentType="video/mp4")


def open_file(key: str) -> tuple[StreamingBody, int]:
    """Return the file and its size. It is read in parts, never loaded whole."""
    reply = s3.get_object(Bucket=settings.s3_bucket, Key=key)
    return reply["Body"], reply["ContentLength"]


def open_part(key: str, part: str) -> tuple[StreamingBody, int, str]:
    """Return a piece of a file, its size and its place, such as "bytes 0-99/5000"."""
    reply = s3.get_object(Bucket=settings.s3_bucket, Key=key, Range=part)
    return reply["Body"], reply["ContentLength"], reply["ContentRange"]


def delete_file(key: str) -> None:
    s3.delete_object(Bucket=settings.s3_bucket, Key=key)
