"""Turn reviewed, complete manual sections into stable, traceable chunks."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path

from backend.app.ingestion.extract import MANUALS_DIR, preview_sections

EMBEDDING_MODEL = "text-embedding-3-small"
DIMENSIONS = 1536
LEGACY_INDEX_CONFIG = {
    "strategy": "numbered-section-v1", "overlap": 0,
    "extractor": "pypdf", "extractor_version": version("pypdf"),
    "embedding_model": EMBEDDING_MODEL, "dimensions": DIMENSIONS,
    "distance": "cosine", "scope": "six-static-machine-manuals-v1",
}
LEGACY_CONFIG_ID = sha256(json.dumps(LEGACY_INDEX_CONFIG, sort_keys=True).encode()).hexdigest()
INDEX_CONFIG = {**LEGACY_INDEX_CONFIG, "strategy": "section-machine-safety-v2",
                "scope": "seven-static-documents-v1", "metadata_version": 2,
                "safety_projection": "reviewed-saf001-blocks-v1"}
CONFIG_ID = sha256(json.dumps(INDEX_CONFIG, sort_keys=True).encode()).hexdigest()


@dataclass(frozen=True)
class Chunk:
    id: str
    text: str
    metadata: dict


def make_chunks(manuals_dir: Path = MANUALS_DIR) -> list[Chunk]:
    sections = preview_sections(manuals_dir)
    if len(sections) != 60 or len({s.filename for s in sections}) != 7:
        raise ValueError("V1 requires all seven reviewed documents and 60 machine-scoped sections.")
    chunks = []
    for section in sections:
        metadata = asdict(section)
        body = metadata.pop("text")
        metadata.update(index_config_id=CONFIG_ID, embedding_model=EMBEDDING_MODEL,
                        embedding_dimensions=DIMENSIONS, chunk_strategy=INDEX_CONFIG["strategy"])
        # The heading belongs to the evidence. No warnings or alarm blocks are split.
        text = section.section_heading + "\n" + body
        # A UTF-8 byte bound is conservative for this byte-level embedding model:
        # every current section is far below 8191 bytes. Do not silently split
        # larger future procedures; future documents are out of V1 scope.
        if len(text.encode("utf-8")) > 8191:
            raise ValueError(f"Section needs size review: {section.filename}, {section.section_heading}")
        identity = json.dumps({"metadata": metadata, "text": text}, sort_keys=True)
        chunk_id = sha256(identity.encode()).hexdigest()
        chunks.append(Chunk(chunk_id, text, metadata))
    return chunks


def corpus_fingerprint(chunks: list[Chunk]) -> str:
    return sha256((CONFIG_ID + "|" + "|".join(sorted(c.id for c in chunks))).encode()).hexdigest()
