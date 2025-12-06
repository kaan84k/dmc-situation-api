"""
Archival storage for raw PDFs (local filesystem or S3-compatible).
"""

import os
from pathlib import Path
from typing import Optional

try:
    import boto3  # type: ignore
    from botocore.exceptions import BotoCoreError, ClientError  # type: ignore
except Exception:
    boto3 = None
    BotoCoreError = ClientError = Exception


def save_local(content: bytes, key: str, base_dir: str = "archive") -> str:
    path = Path(base_dir) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        f.write(content)
    return str(path)


def save_s3(
    content: bytes,
    key: str,
    bucket: str,
    endpoint_url: Optional[str] = None,
    access_key: Optional[str] = None,
    secret_key: Optional[str] = None,
) -> str:
    if not boto3:
        raise RuntimeError("boto3 not installed")
    session = boto3.session.Session(
        aws_access_key_id=access_key or os.getenv("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=secret_key or os.getenv("AWS_SECRET_ACCESS_KEY"),
    )
    s3 = session.resource("s3", endpoint_url=endpoint_url)
    obj = s3.Object(bucket, key)
    obj.put(Body=content, ContentType="application/pdf")
    return f"s3://{bucket}/{key}"


def archive_pdf(
    content: bytes,
    key: str,
    use_s3: bool = False,
    bucket: Optional[str] = None,
    endpoint_url: Optional[str] = None,
    access_key: Optional[str] = None,
    secret_key: Optional[str] = None,
    base_dir: str = "archive",
) -> str:
    """
    Archive PDF content and return storage URI.
    - If use_s3=True, requires bucket and credentials/env; returns s3:// URI.
    - Otherwise saves under base_dir and returns local path.
    """
    if use_s3:
        if not bucket:
            raise ValueError("bucket is required for S3 archival")
        return save_s3(
            content,
            key=key,
            bucket=bucket,
            endpoint_url=endpoint_url,
            access_key=access_key,
            secret_key=secret_key,
        )
    return save_local(content, key=key, base_dir=base_dir)
