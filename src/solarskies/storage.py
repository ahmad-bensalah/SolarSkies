"""S3 helpers for SeaweedFS."""

from __future__ import annotations

import boto3
from botocore.exceptions import ClientError

from solarskies.config import S3Settings, s3_settings


def s3_client(settings: S3Settings | None = None):
    s = settings or s3_settings()
    return boto3.client(
        "s3",
        endpoint_url=s.endpoint,
        aws_access_key_id=s.access_key,
        aws_secret_access_key=s.secret_key,
        region_name="us-east-1",
    )


def ensure_bucket(name: str | None = None, settings: S3Settings | None = None) -> str:
    s = settings or s3_settings()
    bucket = name or s.bucket
    client = s3_client(s)
    try:
        client.head_bucket(Bucket=bucket)
    except ClientError:
        client.create_bucket(Bucket=bucket)
    return bucket


def delete_prefix(prefix: str, settings: S3Settings | None = None) -> int:
    """Delete every object under s3://<bucket>/<prefix>. Returns the number deleted."""
    s = settings or s3_settings()
    client = s3_client(s)
    deleted = 0
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=s.bucket, Prefix=prefix.rstrip("/") + "/"):
        keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if keys:
            client.delete_objects(Bucket=s.bucket, Delete={"Objects": keys})
            deleted += len(keys)
    return deleted
