"""Deterministic extraction checks against the actual supplied manuals."""

import unittest
from pathlib import Path
import shutil
import tempfile

from backend.app.ingestion.extract import MANUALS_DIR, preview_sections


class ExtractionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sections = preview_sections()

    def test_all_seven_documents_are_previewed(self):
        self.assertEqual(len({s.filename for s in self.sections}), 7)
        self.assertIn("SAF-001", {s.document_id for s in self.sections})
        self.assertEqual(len(self.sections), 60)

    def test_shared_safety_keeps_general_rules_and_only_selected_machine(self):
        expected = {"MX-101": "Do not enter the vessel", "PR-202": "Do not reach into the die area",
                    "PK-303": "Low-temperature alarms do not mean the jaws are safe to touch"}
        for machine, warning in expected.items():
            sections = [s for s in self.sections if s.document_id == "SAF-001" and s.machine_id == machine]
            self.assertEqual(len(sections), 5)
            for section in sections:
                self.assertEqual(section.document_type, "safety")
                self.assertEqual(section.source_scope, "shared_machine_projection")
                for other in set(expected) - {machine}:
                    self.assertNotIn(other, section.text)
                    self.assertNotIn(other.replace("-", ""), section.text)
            access = next(s for s in sections if s.section_heading.startswith("3."))
            self.assertIn(warning, " ".join(access.text.split()))
            self.assertIn("verify isolation", " ".join(access.text.split()))

    def test_shared_codes_preserve_distinct_meanings_and_warnings(self):
        expected = {
            "MX-101": ("Lid interlock not proved", "Do not adjust or bypass the switch."),
            "PR-202": ("Lubrication pressure low", "Do not run another stroke"),
            "PK-303": ("Seal jaw temperature low", "Keep hands away from jaws"),
        }
        for machine, (meaning, warning) in expected.items():
            alarm = next(s for s in self.sections if s.machine_id == machine
                         and s.section_heading == "2. Alarm meanings and supervisor response")
            # Meaning, trigger and precautions must remain in the same section.
            self.assertIn("E101", alarm.text)
            self.assertIn(meaning, alarm.text)
            # PDF line wrapping may split a sentence without changing meaning.
            self.assertIn(warning, " ".join(alarm.text.split()))
            self.assertIn("Trigger:", alarm.text)
            self.assertEqual(alarm.pdf_page_number, 1)

    def test_citable_locations_and_all_numbered_sections_survive(self):
        for filename, machine in {(s.filename, s.machine_id) for s in self.sections}:
            sections = [s for s in self.sections if s.filename == filename and s.machine_id == machine]
            expected_count = 5 if "safety" in filename else 7 if "maintenance" in filename else 8
            self.assertEqual([int(s.section_heading.split(".")[0]) for s in sections],
                             list(range(1, expected_count + 1)))
            for section in sections:
                self.assertEqual(section.version, "1.0")
                self.assertEqual(section.printed_page_label, str(section.pdf_page_number))
                self.assertNotIn("SYNTHETIC - NOT FOR OPERATIONS", section.text)
                self.assertNotIn("Page 2 of 2", section.text)

    def test_modified_manual_requires_review(self):
        # Operate on disposable copies; never damage the user's source PDFs.
        with tempfile.TemporaryDirectory() as directory:
            copies = Path(directory) / "manuals"
            shutil.copytree(MANUALS_DIR, copies)
            manual = copies / "02_mx101_maintenance.pdf"
            manual.write_bytes(manual.read_bytes() + b"\nchanged")
            with self.assertRaisesRegex(ValueError, "changed since inspection"):
                preview_sections(copies)


if __name__ == "__main__":
    unittest.main()
