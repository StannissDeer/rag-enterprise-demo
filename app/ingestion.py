"""Document ingestion: parse -> chunk -> embed -> upsert into Qdrant.

    from app.ingestion import ingest
    n = ingest("data/docs/remote_work_policy.md", ["Employee", "HR", "IT", "Manager"], "HR")

Every chunk is stored with its access metadata (allowed_roles, department,
source), so retrieval can filter by role INSIDE the vector search.
"""
import logging
import re
import unicodedata
import uuid
from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader
from qdrant_client import QdrantClient, models

from app import config
from app.embeddings import embed
from app.models import ROLES

# pypdf logs harmless "incorrect startxref pointer" warnings for these PDFs.
logging.getLogger("pypdf").setLevel(logging.ERROR)

SUPPORTED_SUFFIXES = {".md", ".txt", ".pdf"}
DISCLAIMER_RE = re.compile(r"^\s*Note:\s*Quillmere Systems is a fictional company\b.*$", re.IGNORECASE)
PDF_HEADING_RE = re.compile(r"^\d+\.\s+[A-Z]")
PDF_BULLETS = "•▪●–-*"  # •, ▪, ●, en dash, -, *
PDF_WRAP_MIN_LEN = 60  # a line at least this long that does not end a sentence was wrapped by the page width
PREAMBLE_HEADING = "Overview"


# --------------------------------------------------------------------------
# Qdrant collection (task 6)
# --------------------------------------------------------------------------

_client: QdrantClient | None = None


def get_client() -> QdrantClient:
    global _client
    if _client is None:
        _client = QdrantClient(url=config.QDRANT_URL, timeout=30)
    return _client


def ensure_collection(reset: bool = False) -> None:
    """Create the collection (1024-dim, cosine) and its payload indexes if missing.

    reset=True deletes the collection first, i.e. drops every indexed document.
    """
    client = get_client()
    if reset and client.collection_exists(config.COLLECTION):
        client.delete_collection(config.COLLECTION)

    if not client.collection_exists(config.COLLECTION):
        client.create_collection(
            collection_name=config.COLLECTION,
            vectors_config=models.VectorParams(size=config.EMBED_DIM, distance=models.Distance.COSINE),
        )
        # Keyword indexes make the role filter (and delete-by-source) fast:
        # Qdrant can pre-filter candidates instead of checking every payload.
        for field in ("allowed_roles", "source"):
            client.create_payload_index(
                collection_name=config.COLLECTION,
                field_name=field,
                field_schema=models.PayloadSchemaType.KEYWORD,
            )


# --------------------------------------------------------------------------
# Parsing (task 7)
# --------------------------------------------------------------------------

@dataclass
class Section:
    heading: str
    text: str


@dataclass
class ParsedDocument:
    title: str
    sections: list[Section]


def _drop_disclaimer(lines: list[str]) -> list[str]:
    return [ln for ln in lines if not DISCLAIMER_RE.match(ln)]


def _parse_markdown(text: str, fallback_title: str) -> ParsedDocument:
    """Split on '## ' and '### '. A '###' heading keeps its parent: '3. Travel > 3.2 Hotels'."""
    lines = _drop_disclaimer(text.splitlines())
    title = fallback_title
    sections: list[Section] = []
    h2 = ""
    heading = PREAMBLE_HEADING
    buf: list[str] = []

    def flush() -> None:
        body = "\n".join(buf).strip()
        if body:
            sections.append(Section(heading, body))
        buf.clear()

    for line in lines:
        if line.startswith("# ") and title == fallback_title and not sections and not "".join(buf).strip():
            title = line[2:].strip()
        elif line.startswith("## "):
            flush()
            h2 = line[3:].strip()
            heading = h2
        elif line.startswith("### "):
            flush()
            h3 = line[4:].strip()
            heading = f"{h2} > {h3}" if h2 else h3
        else:
            buf.append(line)
    flush()
    return ParsedDocument(title, sections)


def _is_bullet_char(ch: str) -> bool:
    # Bullets from Word/Symbol fonts come out of pypdf as control (e.g. \x7f) or
    # private-use (e.g. ) characters rather than a real "•".
    return ch in PDF_BULLETS or unicodedata.category(ch) in ("Cc", "Co")


def _clean_pdf_lines(raw: str) -> list[str]:
    """Normalise bullets, drop empty lines and re-join lines broken by the page width."""
    out: list[str] = []
    # Drop the disclaimer BEFORE re-joining, or it gets glued onto the metadata line above it.
    for raw_line in _drop_disclaimer(raw.splitlines()):
        line = raw_line.strip()
        if not line:
            continue  # pypdf leaves empty lines around bullet points
        is_bullet = _is_bullet_char(line[0]) and (len(line) == 1 or line[1] == " ")
        if is_bullet:
            line = "- " + line[1:].strip()
        is_heading = bool(PDF_HEADING_RE.match(line))

        if out and not is_bullet and not is_heading:
            prev = out[-1]
            prev_is_heading = bool(PDF_HEADING_RE.match(prev))
            wrapped = line[0].islower() or (len(prev) >= PDF_WRAP_MIN_LEN and prev[-1] not in ".:!?")
            if wrapped and not prev_is_heading:
                out[-1] = f"{prev} {line}"
                continue
        out.append(line)
    return out


def _parse_pdf(path: Path, fallback_title: str) -> ParsedDocument:
    reader = PdfReader(str(path))
    raw = "\n".join(page.extract_text() or "" for page in reader.pages)
    lines = _clean_pdf_lines(raw)
    if not lines:
        return ParsedDocument(fallback_title, [])

    # The title is everything before the metadata line / first heading.
    # It can wrap onto a second line ("... Compensation" + "2026").
    title_lines: list[str] = []
    while lines and not PDF_HEADING_RE.match(lines[0]) and not lines[0].startswith("Document owner") \
            and len(title_lines) < 3:
        title_lines.append(lines.pop(0))
    title = " ".join(title_lines) or fallback_title

    sections: list[Section] = []
    heading = PREAMBLE_HEADING
    buf: list[str] = []
    for line in lines:
        if PDF_HEADING_RE.match(line):
            if buf:
                sections.append(Section(heading, "\n".join(buf)))
            heading, buf = line, []
        else:
            buf.append(line)
    if buf:
        sections.append(Section(heading, "\n".join(buf)))
    return ParsedDocument(title, sections)


def parse(path: str | Path) -> ParsedDocument:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"Unsupported file type {suffix!r}; expected one of {sorted(SUPPORTED_SUFFIXES)}")
    fallback_title = path.stem.replace("_", " ").title()
    if suffix == ".pdf":
        return _parse_pdf(path, fallback_title)
    return _parse_markdown(path.read_text(encoding="utf-8"), fallback_title)


# --------------------------------------------------------------------------
# Chunking (task 8)
# --------------------------------------------------------------------------

_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])")


def _units(text: str, size: int) -> list[str]:
    """Break text into pieces no longer than `size`: paragraphs, else sentences, else hard cuts."""
    pieces: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) <= size:
            pieces.append(para)
            continue
        for sent in _SENTENCE_RE.split(para):
            while len(sent) > size:
                cut = sent.rfind(" ", 0, size)
                cut = cut if cut > size // 2 else size
                pieces.append(sent[:cut].strip())
                sent = sent[cut:].strip()
            if sent:
                pieces.append(sent)
    return pieces


def _overlap_tail(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return ""
    tail = text[-overlap:]
    space = tail.find(" ")
    return tail[space + 1:] if 0 <= space < len(tail) - 1 else tail


def split_text(text: str, size: int = config.CHUNK_SIZE, overlap: int = config.CHUNK_OVERLAP) -> list[str]:
    """Pack paragraphs/sentences into pieces of at most ~`size` chars; consecutive pieces share ~`overlap` chars."""
    text = text.strip()
    if len(text) <= size:
        return [text] if text else []
    chunks: list[str] = []
    current = ""
    for unit in _units(text, size - overlap):
        candidate = f"{current}\n\n{unit}" if current else unit
        if len(candidate) <= size:
            current = candidate
            continue
        chunks.append(current)
        tail = _overlap_tail(current, overlap)
        current = f"{tail} {unit}" if tail else unit
    if current:
        chunks.append(current)
    return chunks


def chunk_document(doc: ParsedDocument) -> list[tuple[str, str]]:
    """Returns (section_heading, chunk_text). Each text starts with a contextual header line,
    so even a tiny section like 'Hotels' carries which document it comes from."""
    out: list[tuple[str, str]] = []
    for section in doc.sections:
        header = f"Document: {doc.title} | Section: {section.heading}\n"
        for piece in split_text(section.text):
            out.append((section.heading, header + piece))
    return out


# --------------------------------------------------------------------------
# ingest() (task 9)
# --------------------------------------------------------------------------

def _normalise_roles(allowed_roles: list[str]) -> list[str]:
    roles = [r.strip() for r in allowed_roles if r and r.strip()]
    unknown = sorted(set(roles) - set(ROLES))
    if unknown:
        raise ValueError(f"Unknown role(s) {unknown}; valid roles are {ROLES}")
    if "Manager" not in roles:
        roles.append("Manager")  # Manager can see every document
    return [r for r in ROLES if r in roles]  # de-duplicated, canonical order


def ingest(
    path: str,
    allowed_roles: list[str],
    department: str = "General",
    source_name: str | None = None,
) -> int:
    """Parse, chunk, embed and upsert one file. Returns the number of chunks.

    Idempotent: chunks previously stored for the same source are replaced, not duplicated.
    `source_name` overrides the stored file name (use it when the file was saved under a
    temporary name, e.g. an API upload); it defaults to the file name of `path`.
    """
    file_path = Path(path)
    source = source_name or file_path.name
    roles = _normalise_roles(allowed_roles)

    doc = parse(file_path)
    chunks = chunk_document(doc)
    if not chunks:
        raise ValueError(f"No text could be extracted from {source} (scanned PDF or empty file?)")

    # Embed BEFORE touching Qdrant: if Ollama fails, the old version of the document stays intact.
    vectors = embed([text for _, text in chunks])

    points = [
        models.PointStruct(
            id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source}:{i}")),
            vector=vector,
            payload={
                "text": text,
                "source": source,
                "section": heading,
                "department": department,
                "allowed_roles": roles,
                "chunk_id": f"{source}:{i}",
            },
        )
        for i, ((heading, text), vector) in enumerate(zip(chunks, vectors))
    ]

    ensure_collection()
    client = get_client()
    client.delete(
        collection_name=config.COLLECTION,
        points_selector=models.FilterSelector(
            filter=models.Filter(must=[models.FieldCondition(key="source", match=models.MatchValue(value=source))])
        ),
        wait=True,
    )
    client.upsert(collection_name=config.COLLECTION, points=points, wait=True)
    return len(points)
