"""Reads one ``multipart/form-data`` file upload with the standard library (presentation).

``python-multipart`` is not a project dependency, so FastAPI's ``UploadFile`` is not
available. The body is read with a hard size cap before it is parsed. Content checks (type by
first bytes, empty file, name) are rules in ``checklist.check_file``.
"""

from __future__ import annotations

from dataclasses import dataclass
from email import policy
from email.parser import BytesParser

from fastapi import Request

from app.modules.talent.lifecycle.checklist import MAX_FILE_BYTES
from app.modules.talent.lifecycle.service import FileTooLarge, InvalidLifecycle

# Boundaries and part headers add a little to the file itself.
MAX_BODY_BYTES = MAX_FILE_BYTES + 16 * 1024
TOO_LARGE = "The file is larger than 2 MB."


@dataclass
class LifecycleUpload:
    filename: str | None
    data: bytes


async def read_file_upload(request: Request) -> LifecycleUpload:
    content_type = request.headers.get("content-type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise InvalidLifecycle(
            "Send the file as multipart/form-data.", code="multipart_required", field="file"
        )
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise FileTooLarge(TOO_LARGE)
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > MAX_BODY_BYTES:
            raise FileTooLarge(TOO_LARGE)
        chunks.append(chunk)
    head = b"MIME-Version: 1.0\r\nContent-Type: " + content_type.encode("latin-1", "replace")
    message = BytesParser(policy=policy.HTTP).parsebytes(head + b"\r\n\r\n" + b"".join(chunks))
    if not message.is_multipart():
        raise InvalidLifecycle(
            "The upload is not valid multipart data.", code="multipart_invalid", field="file"
        )
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if name == "file" or part.get_filename() is not None:
            raw = part.get_payload(decode=True)
            return LifecycleUpload(part.get_filename(), raw if isinstance(raw, bytes) else b"")
    raise InvalidLifecycle("Attach a file.", code="file_missing", field="file")
