"""Reads one ``multipart/form-data`` upload with the standard library (FR-WORKFLOW-012).

``python-multipart`` is not a project dependency, so FastAPI's ``UploadFile`` is not
available. Same approach as the HRIS upload (core_hr/hris/upload.py), written separately
because modules do not import each other's code: the body is read with a hard size cap,
then the one file part is taken out.
"""

from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.parser import BytesParser

from fastapi import Request

from app.modules.experience.workflows.documents import (
    MAX_DOCUMENT_BYTES,
    DocumentRejected,
    DocumentTooLarge,
)

# The envelope (boundaries and part headers) adds a little to the file size.
MAX_BODY_BYTES = MAX_DOCUMENT_BYTES + 16 * 1024


@dataclass
class ParsedFile:
    filename: str | None = None
    data: bytes = b""


async def read_file(request: Request) -> ParsedFile:
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise DocumentRejected("Send the file as multipart/form-data.", code="multipart_required")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise DocumentTooLarge("The file is larger than 2 MB.")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BODY_BYTES:
            raise DocumentTooLarge("The file is larger than 2 MB.")
        chunks.append(chunk)
    return parse_file(content_type, b"".join(chunks))


def parse_file(content_type: str, body: bytes) -> ParsedFile:
    head = b"MIME-Version: 1.0\r\nContent-Type: " + content_type.encode("latin-1", "replace")
    message = BytesParser(policy=policy.HTTP).parsebytes(head + b"\r\n\r\n" + body)
    if not message.is_multipart():
        raise DocumentRejected("The upload is not valid multipart data.", code="multipart_invalid")
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        filename = part.get_filename()
        if filename is not None or name == "file":
            raw = part.get_payload(decode=True)
            return ParsedFile(filename, raw if isinstance(raw, bytes) else b"")
    raise DocumentRejected("Choose a file to attach.", code="file_missing")
