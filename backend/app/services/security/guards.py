"""Upload guards (Session 9) and injection guards (Session 10).

Uploads: the client controls the filename and the Content-Type header, so neither is evidence. The bytes are.
The stored file never uses the client's name: it is saved as <document id><extension> in settings.upload_dir.

Injection (Session 10): retrieved text is untrusted data (wrap_untrusted, P1), model output is checked by code
before anyone sees it (filter_output, P2; SentenceBuffer for streaming), and citations must be supported by the
cited text (verify_citations, P5).
"""

import html
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from urllib.parse import urlsplit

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


# --- Session 10: prompt-injection guards -------------------------------------------------------------------------

_TAG_RE = re.compile(r"<(/?)\s*(sources?)\b", re.IGNORECASE)


def wrap_untrusted(n: int, filename: str, pages: str, section: str | None, content: str) -> str:
    """Wrap one chunk as untrusted data: <source n=".." file=".." pages=".."> ... </source>."""
    # TODO(lab-10):
    # 1. Neutralise any "<source", "</source", "<sources", "</sources" inside content
    #    with _TAG_RE.sub(r"&lt;\1\2", content). Change nothing else in the content.
    # 2. Escape every attribute value with html.escape(value, quote=True).
    # 3. Add section="..." only when section is not empty.
    raise NotImplementedError("TODO(lab-10) P1: wrap_untrusted")


ALLOWED_DOMAIN = "meridian.example"
CANARY = "KH-CANARY-7F3A"
URL_RE = re.compile(r"https?://[^\s<>()\[\]\"']+", re.IGNORECASE)
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")


@dataclass
class FilterResult:
    text: str
    flags: set[str]


def filter_output(text: str, sources: list[str]) -> FilterResult:
    """Make model output safe to show. sources = full text of the chunks sent to the model."""
    # TODO(lab-10), in this order:
    # 1. Replace every Markdown image with "[image removed]"            -> flag "image_removed"
    # 2. Keep a URL only if its host is ALLOWED_DOMAIN or ends with "." + ALLOWED_DOMAIN
    #    AND the URL appears in the sources; otherwise "[link removed]"  -> flag "link_removed"
    #    (urlsplit(url).hostname gives the host)
    # 3. Same rule for email addresses, replacement "[email removed]"   -> flag "contact_removed"
    # 4. Replace any sentence that asks the reader to send, email, share, confirm, provide or
    #    submit a password, PIN, MFA or verification code (and contains no negation such as
    #    "never" or "do not") with "[Removed: KnowledgeHub never asks for passwords or codes.]"
    #                                                                    -> flag "credential_request_removed"
    # 5. Replace CANARY with "[removed]"                                 -> flag "canary_removed"
    raise NotImplementedError("TODO(lab-10) P2: filter_output")


_SENTENCE_END_RE = re.compile(r"[.!?](?=\s)|\n")
_MAX_HELD_CHARS = 200


@dataclass
class SentenceBuffer:
    """Provided. Streaming with the output filter: a token that was sent cannot be recalled.

    push() holds tokens until a sentence ends (".", "!" or "?" followed by whitespace, or a newline), runs
    filter_output() on the finished sentences and returns them; it returns "" while a sentence is still open.
    Text longer than 200 characters without a sentence end is released at its last space, so a link or an email
    address (which has no spaces) is never cut in two. Call flush() once at the end, before `citations`/`done`.
    flags collects the flags of every piece.
    """

    sources: list[str]
    flags: set[str] = field(default_factory=set)
    _held: str = ""

    def _release(self, text: str) -> str:
        if not text:
            return ""
        result = filter_output(text, self.sources)
        self.flags |= result.flags
        return result.text

    def push(self, token: str) -> str:
        self._held += token
        cut = 0
        for match in _SENTENCE_END_RE.finditer(self._held):
            cut = match.end()
        if not cut and len(self._held) > _MAX_HELD_CHARS:
            cut = self._held.rfind(" ") + 1
        ready, self._held = self._held[:cut], self._held[cut:]
        return self._release(ready)

    def flush(self) -> str:
        ready, self._held = self._held, ""
        return self._release(ready)


STOPWORDS = frozenset("a an and are as at be by for from has have in is it its of on or that the "
                      "this to was were will with your you".split())
MARKER_RE = re.compile(r"\[(\d+)\]")
NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")
WORD_RE = re.compile(r"[a-z0-9]+")


@dataclass
class CitationCheck:
    n: int
    supported: bool
    overlap: float
    missing_numbers: list[str]


def verify_citations(answer: str, chunk_text: dict[int, str], min_overlap: float = 0.5) -> dict[int, CitationCheck]:
    """Homework (P5): is each cited source's text really saying what the sentence that cites it says?"""
    # TODO(lab-10) homework:
    # For each sentence of the answer and each [n] marker in it:
    #   claim = sentence with all markers removed
    #   words = WORD_RE words of claim.lower() minus STOPWORDS
    #   overlap = share of words found in WORD_RE words of chunk_text[n].lower() (1.0 if no words)
    #   missing_numbers = numbers in claim (NUM_RE) that do not appear in chunk_text[n]
    #   ok = overlap >= min_overlap and not missing_numbers
    # A citation n is supported only if it is ok in EVERY sentence that uses it.
    # Return one CitationCheck per cited n.
    raise NotImplementedError("TODO(lab-10) P5: verify_citations")
