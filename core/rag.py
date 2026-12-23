"""Knowledge base (RAG). Owned by Phase 3.

Functions used by Phase 5 (Script Engine) and Phase 9 (Testing):

    build_index(project_id)             -> number of chunks indexed
    ensure_index(project_id)            -> True when the index was (re)built
    retrieve(project_id, query, k=4)    -> [{"source", "text", "score"}, ...]
    retrieve_for_step(project_id, step) -> retrieve() with "<instruction>. <expected_screen>"

Chunk source labels have the exact form "<file name>#chunk_<n>", numbered from 1
within each file. Phase 5 stores these labels verbatim in script.json, so the
format must not change.

The index stores a fingerprint of the documents. _open_index (used by
retrieve) calls ensure_index, which builds the index when it is missing and
rebuilds it when documents were added, removed, renamed or edited.

Embeddings always come from llm_client.embed() (the class endpoint): they are
passed to Chroma explicitly for both adding and querying, so Chroma never runs
its own embedding model.
"""
import hashlib
import re
from pathlib import Path

import chromadb
from chromadb.config import Settings
from pypdf import PdfReader

from core import llm_client, storage
from core.project_lock import locked_project

COLLECTION = "docs"
TARGET_WORDS = 500          # chunks aim for about 500 words
MAX_CHUNK_WORDS = 550       # never add a whole unit that pushes a chunk past this
OVERLAP_WORDS = 50          # about 50 words of overlap between chunks
MAX_UNIT_WORDS = 150        # units above this are sentence-split, then hard-split
BATCH_SIZE = 32             # embedding batch size
SUPPORTED = {".pdf", ".md", ".txt"}
FINGERPRINT_KEY = "docs_fingerprint"  # collection metadata key for the docs hash

NO_DOCS_MESSAGE = "Add at least one document on the Setup screen before writing the script."
NO_TEXT_MESSAGE = (
    "The documents have no readable text (for example, a scanned PDF). "
    "Add a document with selectable text on the Setup screen."
)
NOT_READY_MESSAGE = "The project's documents could not be prepared. Try again."

_HEADING = re.compile(r"^#{1,6}\s+\S")
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9#*\-])")


# --------------------------------------------------------------------------
# Parsing and chunking (no endpoint calls)
# --------------------------------------------------------------------------

def _extract(path: Path) -> str:
    """Read one document: pypdf for PDFs, plain text for .md and .txt."""
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(str(path))
        pages = [(page.extract_text() or "") for page in reader.pages]
        return "\n\n".join(pages)
    return path.read_text(encoding="utf-8", errors="replace")


def _split_sentences(block: str) -> list[str]:
    """Split one long paragraph at sentence ends, keeping units chunkable."""
    parts = re.split(_SENTENCE_END, block)
    units, buf = [], ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if len(buf.split()) + len(part.split()) <= MAX_UNIT_WORDS:
            buf = f"{buf} {part}".strip()
        else:
            if buf:
                units.append(buf)
            buf = part
    if buf:
        units.append(buf)
    return units


def _hard_split(block: str) -> list[str]:
    """Split a block that is still too long into units of at most MAX_UNIT_WORDS
    words. Original line breaks are kept where possible, and a single line that
    is itself too long is cut at word boundaries."""
    units: list[str] = []
    buf: list[str] = []
    words = 0

    def flush() -> None:
        nonlocal buf, words
        if buf:
            units.append("\n".join(buf))
        buf, words = [], 0

    for line in block.splitlines():
        line_words = len(line.split())
        if line_words == 0:
            continue
        if line_words > MAX_UNIT_WORDS:
            flush()
            pieces = line.split()
            for start in range(0, len(pieces), MAX_UNIT_WORDS):
                units.append(" ".join(pieces[start:start + MAX_UNIT_WORDS]))
            continue
        if words + line_words > MAX_UNIT_WORDS:
            flush()
        buf.append(line)
        words += line_words
    flush()
    return units


def _split_units(text: str) -> list[str]:
    """Split text into units: short paragraphs (and heading lines) stay whole,
    longer ones are sentence-split, and anything still over MAX_UNIT_WORDS is
    hard-split by word count so no unit can stall the chunking loop."""
    units: list[str] = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        if len(block.split()) <= MAX_UNIT_WORDS:
            units.append(block)
            continue
        for piece in _split_sentences(block):
            if len(piece.split()) > MAX_UNIT_WORDS:
                units.extend(_hard_split(piece))
            else:
                units.append(piece)
    return units


def _chunk_text(text: str) -> list[str]:
    """Split one document into chunks of about TARGET_WORDS words with about
    OVERLAP_WORDS words of overlap.

    Units are added until the chunk reaches the target; a unit that would push
    the chunk past MAX_CHUNK_WORDS is not added (unless the chunk is still empty
    or currently ends on a heading). A chunk never ends on a heading, so every
    heading stays with the text that follows it, and each new chunk starts after
    the previous chunk's start, so the loop always makes progress.
    """
    units = _split_units(text)
    if not units:
        return []
    counts = [len(u.split()) for u in units]
    n = len(units)
    chunks: list[str] = []
    start = 0
    while start < n:
        end, words = start, 0
        while end < n:
            following = words + counts[end]
            overshoot = (
                words > 0
                and following > MAX_CHUNK_WORDS
                and not _HEADING.search(units[end - 1])
            )
            if words >= TARGET_WORDS or overshoot:
                break
            words = following
            end += 1
        # Never end a chunk on a heading: pull the following unit in.
        while end < n and _HEADING.search(units[end - 1]):
            words += counts[end]
            end += 1
        chunks.append("\n\n".join(units[start:end]))
        if end >= n:
            break
        # The next chunk starts with the last unit(s) of this chunk so the
        # overlap is about OVERLAP_WORDS words.
        next_start = end - 1
        overlap = counts[next_start]
        while next_start > start and overlap < OVERLAP_WORDS:
            next_start -= 1
            overlap += counts[next_start]
        if next_start <= start:  # guaranteed progress, whatever overlap gives
            next_start = start + 1
        start = next_start
    return chunks


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------

def _client(project_id: str):
    """Open (creating if needed) the persistent Chroma client for a project."""
    chroma_dir = storage.project_path(project_id) / "chroma"
    chroma_dir.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(
        path=str(chroma_dir),
        settings=Settings(anonymized_telemetry=False),
    )


def _document_files(project_id: str) -> list[Path]:
    """Supported documents in the project's docs/ folder, sorted by name.
    Returns an empty list when the folder is missing or holds no supported file."""
    docs_dir = storage.project_path(project_id) / "docs"
    if not docs_dir.is_dir():
        return []
    files = sorted(p for p in docs_dir.iterdir() if p.is_file())
    for path in files:
        if path.suffix.lower() not in SUPPORTED:
            print(f"build_index: skipping {path.name} (only .pdf, .md and .txt are indexed)")
    return [p for p in files if p.suffix.lower() in SUPPORTED]


def _fingerprint(files: list[Path]) -> str:
    """SHA-256 over each document's name and contents, in sorted order.
    Adding, removing, renaming or editing a document changes the result."""
    combined = hashlib.sha256()
    for path in files:
        combined.update(path.name.encode("utf-8"))
        combined.update(b"\0")
        combined.update(hashlib.sha256(path.read_bytes()).digest())
    return combined.hexdigest()


def _stored_fingerprint(project_id: str) -> str | None:
    """The documents fingerprint saved with the current index, or None when
    there is no usable index or it was built without a fingerprint."""
    chroma_dir = storage.project_path(project_id) / "chroma"
    if not chroma_dir.is_dir():
        return None
    try:
        client = _client(project_id)
        if COLLECTION not in {c.name for c in client.list_collections()}:
            return None
        collection = client.get_collection(COLLECTION)
        if collection.count() == 0:
            return None
        return (collection.metadata or {}).get(FINGERPRINT_KEY)
    except Exception:  # noqa: BLE001 - an unreadable index is rebuilt
        return None


@locked_project
def ensure_index(project_id: str) -> bool:
    """Build the index when it is missing or the documents have changed.

    Returns True when the index was built, False when it already matched the
    documents. Raises ValueError with NO_DOCS_MESSAGE when the project has no
    supported documents.
    """
    files = _document_files(project_id)
    if not files:
        raise ValueError(NO_DOCS_MESSAGE)
    if _stored_fingerprint(project_id) == _fingerprint(files):
        return False
    build_index(project_id)
    return True


@locked_project
def build_index(project_id: str) -> int:
    """Index every document in data/projects/<project_id>/docs/.

    Reads each file, splits it into ~500-word chunks (with ~50-word overlap,
    headings kept with their text), labels each chunk "<file name>#chunk_<n>",
    embeds them via llm_client.embed() in batches of BATCH_SIZE and stores them
    in a persistent Chroma collection in the project's chroma/ folder, together
    with a fingerprint of the documents. Any existing index is deleted and
    rebuilt. Returns the number of chunks.

    Raises a clear error if there are no supported documents, or if the
    documents yield no text chunks (for example a scanned PDF with no text layer).
    """
    files = _document_files(project_id)
    if not files:
        raise ValueError(NO_DOCS_MESSAGE)
    fingerprint = _fingerprint(files)

    chunks: list[tuple[str, str]] = []  # (source label, text)
    for path in files:
        text = _extract(path)
        for number, chunk in enumerate(_chunk_text(text), start=1):
            chunks.append((f"{path.name}#chunk_{number}", chunk))
    if not chunks:
        raise ValueError(NO_TEXT_MESSAGE)

    vectors: list[list[float]] = []
    for start in range(0, len(chunks), BATCH_SIZE):
        batch = [text for _, text in chunks[start:start + BATCH_SIZE]]
        vectors.extend(llm_client.embed(batch))  # errors pass through unchanged

    client = _client(project_id)
    if any(c.name == COLLECTION for c in client.list_collections()):
        client.delete_collection(COLLECTION)  # always rebuild to match the docs
    collection = client.get_or_create_collection(
        name=COLLECTION,
        metadata={"hnsw:space": "cosine", FINGERPRINT_KEY: fingerprint},
    )
    labels = [label for label, _ in chunks]
    collection.add(
        ids=labels,
        embeddings=vectors,
        documents=[text for _, text in chunks],
        metadatas=[{"source": label} for label in labels],
    )
    return len(chunks)


def _open_index(project_id: str):
    """Build or refresh the index when needed, then return the collection.
    Raises a clear message when it still cannot be opened."""
    ensure_index(project_id)
    chroma_dir = storage.project_path(project_id) / "chroma"
    message = NOT_READY_MESSAGE
    if not chroma_dir.is_dir():
        raise RuntimeError(message)
    client = _client(project_id)
    if COLLECTION not in {c.name for c in client.list_collections()}:
        raise RuntimeError(message)
    collection = client.get_collection(COLLECTION)
    if collection is None or collection.count() == 0:
        raise RuntimeError(message)
    return collection


@locked_project
def retrieve(project_id: str, query: str, k: int = 4) -> list[dict]:
    """Return the k closest chunks to the query for a project, best first.

    Each result is {"source": "<file name>#chunk_<n>", "text": ..., "score": ...}
    where score is the cosine similarity against the query (higher is closer).
    Returns at most k results without error when the index holds fewer chunks.
    """
    if k < 1:
        return []
    collection = _open_index(project_id)
    n_results = min(k, collection.count())
    results = collection.query(
        query_embeddings=llm_client.embed([query]),  # errors pass through unchanged
        n_results=n_results,
        include=["documents", "metadatas", "distances"],
    )
    out = []
    for label, text, meta, distance in zip(
        results["ids"][0],
        results["documents"][0],
        results["metadatas"][0],
        results["distances"][0],
    ):
        source = (meta or {}).get("source") or label
        out.append({"source": source, "text": text, "score": round(1.0 - distance, 6)})
    return out


def retrieve_for_step(project_id: str, step: dict) -> list[dict]:
    """Build the query "<instruction>. <expected_screen>" for one step from
    steps.json and return retrieve(project_id, query)."""
    try:
        instruction = step["instruction"]
        expected_screen = step["expected_screen"]
    except (KeyError, TypeError) as err:
        raise ValueError(
            "step must be a dict with 'instruction' and 'expected_screen' fields."
        ) from err
    return retrieve(project_id, f"{instruction}. {expected_screen}")
