"""Upload guards (Session 9): size, type by magic bytes, and a safe display name. Session 10 adds injection guards.

The client controls the filename and the Content-Type header, so neither is evidence. The bytes are.
The stored file never uses the client's name: it is saved as <document id><extension> in settings.upload_dir.
"""

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

ALLOWED_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".csv": "text/csv",
}


class UploadRejected(Exception):
    """An upload that must not be stored. The API turns it into {"detail": {"code", "message"}} with `status`."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class CheckedUpload:
    filename: str   # sanitised display name, for example "TL-55_torque_wrench_manual.pdf"
    mime_type: str  # from ALLOWED_TYPES, never from the client
    extension: str  # ".pdf", ".docx", ".txt" or ".csv"


def sanitize_filename(raw: str) -> str:
    """A display name that cannot choose a path: last path part, NFKC, safe characters, "stem.ext"."""
    name = raw.replace("\\", "/").split("/")[-1]
    name = unicodedata.normalize("NFKC", name)
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name)
    name = re.sub(r"_+", "_", name).strip(" .")
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem.strip(" .") or not ext:
        raise UploadRejected(400, "bad_filename", "Use a file name such as report.pdf.")
    return f"{stem[:100]}.{ext.lower()}"


def detect_type(data: bytes) -> str | None:
    """The type the bytes prove: ".pdf", ".docx", "text" (UTF-8 without NUL bytes) or None."""
    if data.startswith(b"%PDF-"):
        return ".pdf"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return ".docx" if "word/document.xml" in archive.namelist() else None
        except zipfile.BadZipFile:
            return None
    if b"\x00" in data:
        return None
    try:
        data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    return "text"


def validate_upload(filename: str, data: bytes, max_mb: int) -> CheckedUpload:
    """Size first (cheapest), then the name, then the bytes. Raises UploadRejected."""
    if len(data) > max_mb * 1024 * 1024:
        raise UploadRejected(413, "too_large", f"Files must be at most {max_mb} MB.")
    if not data:
        raise UploadRejected(400, "empty_file", "The file is empty.")
    safe = sanitize_filename(filename)
    ext = "." + safe.rsplit(".", 1)[1]
    if ext not in ALLOWED_TYPES:
        raise UploadRejected(415, "unsupported_type", "Allowed types: PDF, DOCX, TXT, CSV.")
    detected = detect_type(data)
    if not (detected == ext or (detected == "text" and ext in {".txt", ".csv"})):
        raise UploadRejected(415, "type_mismatch", "The file content does not match its extension.")
    return CheckedUpload(filename=safe, mime_type=ALLOWED_TYPES[ext], extension=ext)
