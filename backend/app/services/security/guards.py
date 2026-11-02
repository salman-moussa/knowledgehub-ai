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
    # TODO(lab-09):
    # 1. Keep only the last path part (split on both "/" and "\\").
    # 2. unicodedata.normalize("NFKC", name)
    # 3. Replace every character outside A-Z a-z 0-9 . _ - and space with "_"; collapse "__".
    # 4. Strip spaces and dots from both ends (no hidden files like ".env").
    # 5. Require a "name.ext" form; cap the stem at 100 characters; lower-case the extension.
    # Raise UploadRejected(400, "bad_filename", ...) if nothing usable is left.
    raise NotImplementedError


def detect_type(data: bytes) -> str | None:
    # TODO(lab-09): return ".pdf" if data starts with b"%PDF-";
    # ".docx" if it is a ZIP (b"PK\x03\x04") whose namelist contains "word/document.xml"
    # (use zipfile.ZipFile(io.BytesIO(data)); BadZipFile -> None);
    # None if it contains a NUL byte; "text" if it decodes as "utf-8-sig"; otherwise None.
    raise NotImplementedError


def validate_upload(filename: str, data: bytes, max_mb: int) -> CheckedUpload:
    # TODO(lab-09), in this order:
    # 1. len(data) > max_mb * 1024 * 1024 -> UploadRejected(413, "too_large", ...)
    # 2. empty data -> UploadRejected(400, "empty_file", ...)
    # 3. safe = sanitize_filename(filename); extension not in ALLOWED_TYPES -> 415 "unsupported_type"
    # 4. detected = detect_type(data); must equal the extension, or be "text" for .txt/.csv;
    #    otherwise UploadRejected(415, "type_mismatch", "The file content does not match its extension.")
    # 5. return CheckedUpload(filename=safe, mime_type=ALLOWED_TYPES[ext], extension=ext)
    raise NotImplementedError
