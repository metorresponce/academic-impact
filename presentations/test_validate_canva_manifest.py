"""Regression checks for README card boundaries and local PDF links."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import validate_canva_manifest as validator


CARD = "### Paper\n- **DOI**: [doi](https://doi.org/10.1234/example)\n"
LINK = "- **Academic presentation**: [View PDF](presentations/pdf/published/Test_EN.pdf)\n"


class ValidationTests(unittest.TestCase):
    def test_integrated_presentation(self):
        self.assertEqual(len(validator.catalogue(CARD + LINK, "README.md")), 1)

    def test_spanish_presentation(self):
        link = "- **Presentación académica**: [Ver PDF](presentations/pdf/published/Test_ES.pdf)\n"
        self.assertEqual(validator.catalogue(CARD + link, "README.ES.md")["10.1234/example"]["link"],
                         "presentations/pdf/published/Test_ES.pdf")

    def test_canva_link_in_root_readme_rejected(self):
        legacy = "- **Academic presentation**: [View](https://canva.link/example)\n"
        with self.assertRaises(ValueError):
            validator.catalogue(CARD + LINK + legacy, "README.md")

    def test_visual_boundaries_reject_detached_presentation(self):
        for boundary in ("## Section\n", "---\n", "***\n", "___\n"):
            with self.subTest(boundary=boundary), self.assertRaises(ValueError):
                validator.catalogue(CARD + boundary + LINK, "README.md")

    def test_duplicate_presentation_rejected(self):
        with self.assertRaises(ValueError):
            validator.catalogue(CARD + LINK + LINK, "README.md")

    def test_presentation_before_first_heading_rejected(self):
        with self.assertRaises(ValueError):
            validator.catalogue(LINK + CARD, "README.md")

    def test_missing_pdf_rejected(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(validator, "ROOT", Path(directory)):
            with self.assertRaises(ValueError):
                validator.validate_pdf_links("[PDF](missing.pdf)", "README.md")

    def test_encoded_pdf_and_fragment(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(validator, "ROOT", Path(directory)):
            (Path(directory) / "paper español.pdf").touch()
            validator.validate_pdf_links("[PDF](paper%20espa%C3%B1ol.pdf#page=2)", "README.md")

    def test_manifest_pdf_matches_bilingual_readme_cards(self):
        examples = (
            ("en", "- **Preserved PDF (author/group copy)**: [Download PDF](papers/test.pdf)"),
            ("es", "- **PDF preservado (copia del autor/grupo)**: [Descargar PDF](papers/test.pdf)"),
        )
        for lang, card in examples:
            with self.subTest(lang=lang):
                validator.validate_manifest_pdf_mapping(card, "papers/test.pdf", "10.1234/example", lang)

    def test_manifest_rejects_outdated_pdf_filename(self):
        card = "- **Preserved PDF (author/group copy)**: [Download PDF](papers/new.pdf)"
        with self.assertRaises(ValueError):
            validator.validate_manifest_pdf_mapping(card, "papers/old.pdf", "10.1234/example", "en")


    def test_author_labels_in_both_languages(self):
        expected = "María Noel Arana; Romina Alejandra Torres; Sandra Susana Arroyo Giuliani"
        for label in ("Autor", "Autora", "Autoras", "Autores", "Author", "Authors"):
            with self.subTest(label=label):
                match = validator.AUTHOR_LINE.search(f"- **{label}**: {expected}")
                self.assertIsNotNone(match)
                self.assertEqual(match.group(1), expected)

if __name__ == "__main__":
    unittest.main()
