# Source inspection

Seven existing PDFs were inspected in full: 14 pages total. They were moved
from `output/pdf/` to `data/manuals/` without modifying their bytes. SHA-256
hashes were checked across the move and recorded in `data/manuals/manifest.json`.
No applicable AGENTS.md was found in this project or its ancestor directories.
The product owner's supplied brief is preserved in `docs/product_brief.md`.

## Files and mappings

- `01_plant_safety_and_routing.pdf`: SAF-001; shared source, now included as selected-machine safety projections.
- `02_mx101_maintenance.pdf`: MNT-MX101; MX-101; Floor 1.
- `03_mx101_quality_standard.pdf`: QCS-MX101; MX-101; Floor 1.
- `04_pr202_maintenance.pdf`: MNT-PR202; PR-202; Floor 2.
- `05_pr202_quality_standard.pdf`: QCS-PR202; PR-202; Floor 2.
- `06_pk303_maintenance.pdf`: MNT-PK303; PK-303; Floor 3.
- `07_pk303_quality_standard.pdf`: QCS-PK303; PK-303; Floor 3.

Each document has two pages. Titles and applicability sections explicitly
identify the machine; machine mapping does not depend on filenames alone.
Footers identify document ID and Rev 1.0. The shared register states an effective
date of 2026-10-01. Printed page labels match PDF page positions (1 and 2);
both are retained separately in preview records.

## Extraction findings

- All pages contain extractable text; no OCR is needed.
- The simplified PDFs contain headings and paragraphs, with no rendered tables.
- Maintenance section 2 still says “using this table” although the entries are
  now paragraphs. Preserve that source wording rather than silently editing it.
- Line breaks may divide a sentence. Meanings, units, warnings and order survive
  pypdf extraction; extraction tests normalize whitespace only for comparisons.
- Headers and footers repeat on each page. The preview selects numbered sections
  and strips the known footer; it does not summarize or rewrite the body.
- Machine manuals contain 45 numbered sections. SAF-001 adds five sections,
  projected into five authorized passages per machine: 15 safety chunks.
  Total index: 60 machine-scoped chunks from seven PDFs.
- Each current section fits on one page. No current section is cut across pages.
- Section 2 of each maintenance manual contains E101, E202 and E303 with distinct
  machine-specific meanings, triggers and supervisor actions. Keep warnings with them.
- SAF-001 sections 1, 3 and 5 contain machine-specific blocks. The extractor keeps
  general text plus the selected machine block without rewriting instructions.
  Sections 2 and 4 are general and apply to all machines. Every projection keeps
  the original section/page citation; the full shared PDF is not served to workers.

## Verified at this step

The offline preview now includes all seven PDFs and emits 60 scoped chunks.
Metadata includes document type and shared/machine scope. Tests verify safety
projection, warnings, absence of other-machine passages and source coordinates.
Full application and live retrieval/answer results are recorded in validation.md.
