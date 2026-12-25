"""The only module in `earthx` that imports `botocore` (adr/0015 §4.2, F2, F3).

`.importlinter` allows exactly the import `earthx.objectstore.client ->
botocore` and nothing else; a second module importing it breaks the contract.

Two clients come out of one :class:`StoreConfig`: one for the internal endpoint
(upload, delete, read the lifecycle rule, and sign reads for a process in the same
network — the tiler's GDAL, adr/0015 §14c) and one that only signs, for the
endpoint a browser reaches (§6.3). Signing opens no connection (§3.2).

Every `botocore` exception is translated here, because no other module may name
it. The translated message keeps the operation, the S3 error code and the HTTP
status, and drops the original text (it can name the access key id or the
endpoint, §3.2, §9.2).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, BinaryIO, TypeVar

import botocore.loaders
import botocore.session
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from earthx.objectstore.config import StoreConfig
from earthx.objectstore.errors import ResultNotFound, StoreDenied, StoreUnavailable, redact

# Plan M4-06 F6: the store sits in the same network, so a connection that does not
# come up in 5 s will not; a read gets botocore's own default of 60 s
# (`botocore/endpoint.py` DEFAULT_TIMEOUT). Three attempts in all, in standard mode
# (§5) — `total_max_attempts`, because botocore's `max_attempts` leaves out the first.
CONNECT_TIMEOUT_S = 5
READ_TIMEOUT_S = 60
MAX_ATTEMPTS = 3

_DENIED_CODES = frozenset({"AccessDenied", "InvalidAccessKeyId", "SignatureDoesNotMatch", "Forbidden"})
_MISSING_CODES = frozenset({"NoSuchKey", "NotFound", "NoSuchUpload"})
_NO_LIFECYCLE = "NoSuchLifecycleConfiguration"

T = TypeVar("T")


def _botocore_config(config: StoreConfig) -> Config:
    return Config(
        signature_version="s3v4",
        s3={"addressing_style": config.addressing_style},
        # botocore sends checksums by default since 1.36, which not every S3
        # service understands; the whole measurement in adr/0015 ran with this (§5).
        request_checksum_calculation="when_required",
        response_checksum_validation="when_required",
        connect_timeout=CONNECT_TIMEOUT_S,
        read_timeout=READ_TIMEOUT_S,
        retries={"mode": "standard", "total_max_attempts": MAX_ATTEMPTS},
        # Without this botocore takes HTTP(S)_PROXY from the environment, for the
        # internal endpoint too (measured, adr/0015 §3.2).
        proxies={},
    )


# One loader for every session: it caches the S3 service model, which costs a
# tenth of a second to read for each client otherwise. Sessions stay separate.
_LOADER = botocore.loaders.create_loader()


def _create(config: StoreConfig, endpoint: str) -> Any:
    # A bare session: no profile, no shared config file; the keys are passed
    # explicitly, so no credential resolver runs (adr/0015 §3.2).
    session = botocore.session.Session()
    session.register_component("data_loader", _LOADER)
    return session.create_client(
        "s3",
        endpoint_url=endpoint,
        region_name=config.region,
        aws_access_key_id=config.access_key,
        aws_secret_access_key=config.secret_key,
        config=_botocore_config(config),
    )


class ObjectRange:
    """A byte range of one object, read in pieces; ``close`` ends the request early.

    Reading can fail on the wire after the request was answered, so the translation of
    `botocore` exceptions happens here too (no other module may name them).
    """

    def __init__(self, body: Any) -> None:
        self._body = body

    def read(self, size: int) -> bytes:
        try:
            return bytes(self._body.read(size))
        except BotoCoreError as exc:
            raise StoreUnavailable(f"object store GetObject failed ({type(exc).__name__})") from None

    def close(self) -> None:
        self._body.close()


@dataclass(frozen=True)
class S3:
    """The few S3 operations the platform needs, against the one configured bucket."""

    _config: StoreConfig
    _internal: Any
    _signer: Any

    def _call(self, operation: str, call: Callable[[], T], absent_on: str | None = None) -> T | None:
        """Run `call`; `None` if the store answers with the error code `absent_on`."""
        try:
            return call()
        except ClientError as exc:
            error = exc.response.get("Error", {})
            code = str(error.get("Code", "unknown"))
            if code == absent_on:
                return None
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            message = self._redact(f"object store {operation} failed ({code}, HTTP {status})")
            if code in _DENIED_CODES or status == 403:
                raise StoreDenied(message) from None
            if code in _MISSING_CODES or status == 404:
                raise ResultNotFound(message) from None
            raise StoreUnavailable(message) from None
        except BotoCoreError as exc:
            raise StoreUnavailable(f"object store {operation} failed ({type(exc).__name__})") from None

    def _redact(self, text: str) -> str:
        return redact(text, self._config.secret_key, self._config.access_key)

    def put_object(
        self,
        key: str,
        body: BinaryIO,
        content_type: str,
        *,
        cache_control: str | None = None,
        metadata: Mapping[str, str] | None = None,
    ) -> None:
        extra: dict[str, Any] = {}
        if cache_control is not None:
            extra["CacheControl"] = cache_control
        if metadata:
            extra["Metadata"] = dict(metadata)
        self._call(
            "PutObject",
            lambda: self._internal.put_object(
                Bucket=self._config.bucket, Key=key, Body=body, ContentType=content_type, **extra
            ),
        )

    def rewrite_object(
        self, key: str, *, content_type: str, cache_control: str | None, metadata: Mapping[str, str]
    ) -> None:
        """Copy an object onto itself with new metadata (``MetadataDirective=REPLACE``): the content stays, the write date moves.

        REPLACE drops every header the call does not name, so the caller names the content type and cache control again.
        :class:`ResultNotFound` if there is no such object.
        """
        extra: dict[str, Any] = {} if cache_control is None else {"CacheControl": cache_control}
        self._call(
            "CopyObject",
            lambda: self._internal.copy_object(
                Bucket=self._config.bucket,
                Key=key,
                CopySource={"Bucket": self._config.bucket, "Key": key},
                MetadataDirective="REPLACE",
                ContentType=content_type,
                Metadata=dict(metadata),
                **extra,
            ),
        )

    def get_bytes(self, key: str) -> bytes:
        """The whole object, for one that is known to be small; :class:`ResultNotFound` if there is none."""
        return self.get_bytes_and_metadata(key)[0]

    def get_bytes_and_metadata(self, key: str) -> tuple[bytes, dict[str, str]]:
        """The whole object and its user metadata, for one that is known to be small; :class:`ResultNotFound` if none."""
        response = self._call("GetObject", lambda: self._internal.get_object(Bucket=self._config.bucket, Key=key))
        stream = ObjectRange(response["Body"])
        try:
            return b"".join(iter(lambda: stream.read(1024 * 1024), b"")), dict(response.get("Metadata") or {})
        finally:
            stream.close()

    def create_multipart_upload(self, key: str, content_type: str, *, metadata: Mapping[str, str] | None = None) -> str:
        extra: dict[str, Any] = {"Metadata": dict(metadata)} if metadata else {}
        response = self._call(
            "CreateMultipartUpload",
            lambda: self._internal.create_multipart_upload(
                Bucket=self._config.bucket, Key=key, ContentType=content_type, **extra
            ),
        )
        return response["UploadId"]

    def upload_part(self, key: str, upload_id: str, number: int, body: bytes) -> str:
        response = self._call(
            "UploadPart",
            lambda: self._internal.upload_part(
                Bucket=self._config.bucket, Key=key, UploadId=upload_id, PartNumber=number, Body=body
            ),
        )
        return response["ETag"]

    def complete_multipart_upload(self, key: str, upload_id: str, etags: list[str]) -> None:
        parts = [{"PartNumber": number, "ETag": etag} for number, etag in enumerate(etags, start=1)]
        self._call(
            "CompleteMultipartUpload",
            lambda: self._internal.complete_multipart_upload(
                Bucket=self._config.bucket, Key=key, UploadId=upload_id, MultipartUpload={"Parts": parts}
            ),
        )

    def abort_multipart_upload(self, key: str, upload_id: str) -> None:
        self._call(
            "AbortMultipartUpload",
            lambda: self._internal.abort_multipart_upload(Bucket=self._config.bucket, Key=key, UploadId=upload_id),
        )

    def list_keys(self, prefix: str) -> Iterator[str]:
        return (key for key, _ in self.list_sizes(prefix))

    def list_sizes(self, prefix: str) -> Iterator[tuple[str, int]]:
        """Every key under ``prefix`` with its size in bytes."""
        token: str | None = None
        while True:
            kwargs = {"Bucket": self._config.bucket, "Prefix": prefix}
            if token:
                kwargs["ContinuationToken"] = token
            page = self._call("ListObjectsV2", lambda kwargs=kwargs: self._internal.list_objects_v2(**kwargs))
            yield from ((item["Key"], int(item.get("Size", 0))) for item in page.get("Contents", []))
            token = page.get("NextContinuationToken")
            if not page.get("IsTruncated") or not token:
                return

    def list_multipart_uploads(self, prefix: str) -> list[tuple[str, str]]:
        page = self._call(
            "ListMultipartUploads",
            lambda: self._internal.list_multipart_uploads(Bucket=self._config.bucket, Prefix=prefix),
        )
        return [(upload["Key"], upload["UploadId"]) for upload in page.get("Uploads", [])]

    def delete_objects(self, keys: list[str]) -> None:
        response = self._call(
            "DeleteObjects",
            lambda: self._internal.delete_objects(
                Bucket=self._config.bucket,
                Delete={"Objects": [{"Key": key} for key in keys], "Quiet": True},
            ),
        )
        errors = response.get("Errors", [])
        if errors:
            codes = sorted({str(error.get("Code", "unknown")) for error in errors})
            raise StoreUnavailable(
                self._redact(f"object store DeleteObjects failed for {len(errors)} keys ({', '.join(codes)})")
            )

    def head_size(self, key: str) -> int:
        """Size in bytes of one object; :class:`ResultNotFound` if there is none."""
        response = self._call("HeadObject", lambda: self._internal.head_object(Bucket=self._config.bucket, Key=key))
        return int(response["ContentLength"])

    def head_written(self, key: str) -> tuple[datetime, dict[str, str]]:
        """When the object was written and its own metadata, in one ``HEAD``; :class:`ResultNotFound` if there is none."""
        response = self._call("HeadObject", lambda: self._internal.head_object(Bucket=self._config.bucket, Key=key))
        return response["LastModified"], dict(response.get("Metadata") or {})

    def head_modified(self, key: str) -> datetime:
        """When the object was written (``Last-Modified``, timezone-aware); :class:`ResultNotFound` if there is none."""
        response = self._call("HeadObject", lambda: self._internal.head_object(Bucket=self._config.bucket, Key=key))
        return response["LastModified"]

    def get_range(self, key: str, start: int, end: int) -> ObjectRange:
        """Bytes ``start`` to ``end``, both included, of one object, as a stream the caller closes."""
        response = self._call(
            "GetObject",
            lambda: self._internal.get_object(Bucket=self._config.bucket, Key=key, Range=f"bytes={start}-{end}"),
        )
        return ObjectRange(response["Body"])

    def lifecycle_rules(self) -> list[dict[str, Any]]:
        response = self._call(
            "GetBucketLifecycleConfiguration",
            lambda: self._internal.get_bucket_lifecycle_configuration(Bucket=self._config.bucket),
            absent_on=_NO_LIFECYCLE,
        )
        return [] if response is None else list(response.get("Rules", []))

    def presign_read(self, key: str, expires_in: int) -> str:
        """A GET URL for the internal endpoint, for a process in the same network (the tiler's GDAL).

        Signed with the internal client, so it is good for ``S3_ENDPOINT`` only and never reaches a browser.
        """
        return self._call(
            "PresignGetObject",
            lambda: self._internal.generate_presigned_url(
                "get_object",
                Params={"Bucket": self._config.bucket, "Key": key},
                ExpiresIn=expires_in,
            ),
        )

    def presign_get(self, key: str, expires_in: int, content_disposition: str) -> str:
        return self._call(
            "PresignGetObject",
            lambda: self._signer.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self._config.bucket,
                    "Key": key,
                    "ResponseContentDisposition": content_disposition,
                },
                ExpiresIn=expires_in,
            ),
        )


def build_clients(config: StoreConfig) -> S3:
    """Both clients for one configuration. Called only by `Store.from_environ`."""
    return S3(config, _create(config, config.endpoint), _create(config, config.public_endpoint))
