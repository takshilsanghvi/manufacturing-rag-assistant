"""Preview manual sections without embedding, indexing, or changing any PDF.

This parser targets the inspected synthetic manuals. It deliberately fails on
unexpected page structure instead of silently dropping part of a procedure.
This is not a general-purpose parser for scanned or newly supplied manuals.
"""

from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import re

from pypdf import PdfReader
from backend.app.ingestion.safety import MACHINE_IDS, scoped_safety_text


# Use a file-relative root so commands behave consistently from any directory.
PROJECT_ROOT = Path(__file__).resolve().parents[3]
MANUALS_DIR = PROJECT_ROOT / "data" / "manuals"
HEADING = re.compile(r"(?m)^(\d+\. [^\n]+)$")
FOOTER = re.compile(
    r"(?m)^(?:SAF-001|(?:MNT|QCS)-(?:MX101|PR202|PK303))"
    r" \| Rev [^\n]+\n?"
)


@dataclass(frozen=True)
class SectionPreview:
    """Source location plus unchanged section text for human inspection.

    Preview records are not persisted chunks. Stable chunk IDs and index
    configuration will be introduced with the approved ingestion policy.
    """

    document_id: str
    filename: str
    machine_id: str
    version: str
    pdf_page_number: int
    printed_page_label: str
    section_heading: str
    text: str
    document_type: str
    source_scope: str


def preview_sections(manuals_dir: Path = MANUALS_DIR) -> list[SectionPreview]:
    """Read only eligible files from the reviewed source manifest.

    The hash check detects modifications since inspection. It is a preview
    safeguard, not an approved replacement or duplicate-ingestion policy.
    """
    manifest = json.loads((manuals_dir / "manifest.json").read_text())
    sections = []
    for source in manifest["documents"]:
        if not source["eligible_for_v1"]:
            continue
        path = manuals_dir / source["filename"]
        if path.parent.resolve() != manuals_dir.resolve():
            raise ValueError("Manifest filenames must stay inside the manuals folder.")
        if sha256(path.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError(f"Manual changed since inspection: {path.name}")
        shared_safety = source["document_id"] == "SAF-001" and source["machine_id"] is None
        if source["machine_id"] not in MACHINE_IDS and not shared_safety:
            raise ValueError(f"Unreviewed machine mapping: {path.name}")
        reader = PdfReader(path)
        if len(reader.pages) != source["page_count"]:
            raise ValueError(f"Unexpected page count: {path.name}")
        for page_number, page in enumerate(reader.pages, start=1):
            text = page.extract_text() or ""
            # Printed labels happen to match PDF positions in these manuals.
            label = re.search(r"Page (\d+) of (\d+)", text)
            if not label or int(label[1]) != page_number:
                raise ValueError(f"Review page labeling: {path.name}, page {page_number}")
            # Strip only the known repeating footer; body wording is preserved.
            body = re.sub(r"(?m)^Page \d+ of \d+\s*$", "", FOOTER.sub("", text))
            headings = list(HEADING.finditer(body))
            if not headings:
                raise ValueError(f"No numbered sections: {path.name}, page {page_number}")
            for index, heading in enumerate(headings):
                end = headings[index + 1].start() if index + 1 < len(headings) else len(body)
                # Keep the whole section, including alarm blocks and warnings.
                # Do not introduce arbitrary size limits or overlap here.
                content = body[heading.end():end].strip()
                if not content:
                    raise ValueError(f"Empty section: {path.name}, {heading[0]}")
                for machine_id in MACHINE_IDS if shared_safety else [source["machine_id"]]:
                    sections.append(SectionPreview(
                        document_id=source["document_id"], filename=path.name,
                        machine_id=machine_id, version=source["version"],
                        pdf_page_number=page_number, printed_page_label=label[1],
                        section_heading=heading[0],
                        text=scoped_safety_text(heading[0], content, machine_id) if shared_safety else content,
                        document_type=source["document_type"],
                        source_scope="shared_machine_projection" if shared_safety else "machine",
                    ))
    return sections


def main() -> None:
    """Print an offline preview; never contact OpenAI or write to Chroma."""
    try:
        print(json.dumps([asdict(section) for section in preview_sections()], indent=2))
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(f"Manual preview failed: {exc}") from exc


if __name__ == "__main__":
    main()
