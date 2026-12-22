"""Reviewed scope projection for SAF-001; never rewrite technical instructions.

The shared handbook has complete machine-specific blocks inside sections 1, 3
and 5. Retain general text and the selected machine's exact block. Sections 2
and 4 apply to everyone and are retained whole. The original PDF stays unchanged.
"""

import re

MACHINE_IDS = ("MX-101", "PR-202", "PK-303")


def scoped_safety_text(heading: str, text: str, machine_id: str) -> str:
    number = int(heading.split(".")[0])
    if number in (2, 4):
        return text
    if number == 1:
        blocks = list(re.finditer(r"Asset / model: (MX-101|PR-202|PK-303) /", text))
    elif number == 3:
        blocks = list(re.finditer(r"(MX-101|PR-202|PK-303)\s*/\s*Floor [123]:", text))
    elif number == 5:
        # These directory entries contain machine/document names, not procedures.
        blocks = list(re.finditer(r"MNT-(MX101|PR202|PK303) / QCS-\1:", text))
    else:
        raise ValueError("Unreviewed safety section; review scope mapping before indexing.")
    if len(blocks) != 3:
        raise ValueError("Safety layout changed; cannot safely assign machine-specific text.")
    matching = [i for i, block in enumerate(blocks) if block[1].replace("-", "") == machine_id.replace("-", "")]
    if len(matching) != 1:
        raise ValueError("Safety machine mapping is ambiguous.")
    index = matching[0]
    shared_tail = text.index("All documents:") if number == 5 else len(text)
    end = blocks[index + 1].start() if index + 1 < len(blocks) else shared_tail
    selected = text[blocks[index].start():end].strip()
    parts = [text[:blocks[0].start()].strip(), selected]
    if number == 5:
        parts.append(text[shared_tail:].strip())
    projected = "\n".join(part for part in parts if part)
    # Fail closed if another machine's block somehow survives this known layout.
    for other in set(MACHINE_IDS) - {machine_id}:
        if other in projected or other.replace("-", "") in projected:
            raise ValueError("Another machine's safety information survived projection.")
    return projected
