"""S3 helpers for SeaweedFS."""

from __future__ import annotations

import uuid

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


class CommitGuardError(RuntimeError):
    """The object store ignores conditional writes, so concurrent Delta commits could overwrite each other."""


def check_commit_guard(settings: S3Settings | None = None) -> None:
    """Fail unless the store refuses a second write to an existing key under If-None-Match: *.

    delta-rs commits version N by writing _delta_log/N.json with If-None-Match: *. When two writers race
    for the same N, the store must refuse the second one (412); delta-rs then re-reads the log and retries
    on N+1. A store that ignores the header accepts both writes and one commit is silently lost, so the
    jobs that write call this first and refuse to start.
    """
    s = settings or s3_settings()
    client = s3_client(s)
    key = f"_guard/{uuid.uuid4().hex}"
    try:
        client.put_object(Bucket=s.bucket, Key=key, Body=b"first", IfNoneMatch="*")
        try:
            client.put_object(Bucket=s.bucket, Key=key, Body=b"second", IfNoneMatch="*")
        except ClientError as e:
            if e.response["ResponseMetadata"]["HTTPStatusCode"] == 412:
                return
            raise
        raise CommitGuardError(f"{s.endpoint} ignores If-None-Match on PUT: concurrent Delta commits could "
                               "overwrite each other. Use an S3 store that supports conditional writes.")
    finally:
        client.delete_object(Bucket=s.bucket, Key=key)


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
