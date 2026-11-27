"""Reads one ``multipart/form-data`` upload with the standard library.

``python-multipart`` is not a project dependency, so FastAPI's ``UploadFile`` is not
available. The body is read with a hard size cap, then split into text fields and one file.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser

from fastapi import Request

from app.modules.core_hr.hris.domain import MAX_UPLOAD_BYTES, InvalidInput, PayloadTooLarge

# The envelope (boundaries, headers, small text fields) may add a little to the file size.
MAX_BODY_BYTES = MAX_UPLOAD_BYTES + 64 * 1024


@dataclass
class ParsedUpload:
    fields: dict[str, str] = field(default_factory=dict)
    filename: str | None = None
    data: bytes = b""


async def read_upload(request: Request) -> ParsedUpload:
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise InvalidInput("Send the file as multipart/form-data.", code="multipart_required")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise PayloadTooLarge("The file is larger than 2 MB.")
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BODY_BYTES:
            raise PayloadTooLarge("The file is larger than 2 MB.")
        chunks.append(chunk)
    return parse_multipart(content_type, b"".join(chunks))


def parse_multipart(content_type: str, body: bytes) -> ParsedUpload:
    head = b"MIME-Version: 1.0\r\nContent-Type: " + content_type.encode("latin-1", "replace")
    message = BytesParser(policy=policy.HTTP).parsebytes(head + b"\r\n\r\n" + body)
    if not message.is_multipart():
        raise InvalidInput("The upload is not valid multipart data.", code="multipart_invalid")
    parsed = ParsedUpload()
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        raw = part.get_payload(decode=True)
        payload = raw if isinstance(raw, bytes) else b""
        filename = part.get_filename()
        if filename is not None or name == "file":
            parsed.filename = filename
            parsed.data = payload
        elif isinstance(name, str):
            parsed.fields[name] = payload.decode("utf-8", "replace")
    return parsed
