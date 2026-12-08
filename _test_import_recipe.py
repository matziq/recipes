from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT

import import_recipe


def png_bytes(mode="RGB"):
    image = Image.new(mode, (2, 2), (255, 0, 0, 128) if mode == "RGBA" else (255, 0, 0))
    data = BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


class ImportRecipeImageTests(unittest.TestCase):
    def test_extracts_nested_and_relative_schema_image_urls(self):
        image = {
            "@type": "ImageObject",
            "url": ["/images/recipe.webp", {"contentUrl": "https://cdn.example/image.jpg"}],
        }
        self.assertEqual(
            import_recipe.extract_image_url(image, "https://example.com/recipes/item"),
            "https://example.com/images/recipe.webp",
        )
        self.assertIsNone(import_recipe.extract_image_url("data:image/png;base64,abc"))

    def test_fetch_recipe_falls_back_to_social_image_metadata(self):
        html = """
          <html><head><meta property="og:image" content="/images/hero.jpg"></head>
          <script type="application/ld+json">
          {"@type":"Recipe","name":"Example","recipeIngredient":["1 cup flour"]}
          </script></html>
        """
        with patch("import_recipe._fetch_html", return_value=html):
            recipe = import_recipe.fetch_recipe("https://example.com/recipes/example")
        self.assertEqual(recipe["image"], "https://example.com/images/hero.jpg")

    def test_page_image_metadata_rejects_malformed_web_urls(self):
        html = '<meta property="og:image" content="https://">'
        self.assertIsNone(import_recipe._page_image_url(html, "https://example.com/recipe"))

    def test_build_docx_embeds_verified_image_with_attribution(self):
        recipe = {
            "name": "Example Recipe",
            "image": {"url": "/images/hero.png"},
            "recipeIngredient": ["1 cup flour"],
            "recipeInstructions": ["Bake until done."],
        }
        image_data = BytesIO(png_bytes())
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "recipe.docx"
            with patch("import_recipe.download_image", return_value=image_data) as download:
                import_recipe.build_docx(
                    recipe, "https://example.com/recipes/example", output,
                    image_rights_verified=True,
                )
            download.assert_called_once_with(
                "https://example.com/images/hero.png",
                "https://example.com/recipes/example",
            )
            document = Document(output)
            self.assertEqual(len(document.inline_shapes), 1)
            hyperlinks = [
                rel.target_ref for rel in document.part.rels.values()
                if rel.reltype == RT.HYPERLINK
            ]
            self.assertIn("https://example.com/recipes/example", hyperlinks)
            self.assertIn("https://example.com/images/hero.png", hyperlinks)
            with ZipFile(output) as archive:
                self.assertTrue(any(name.startswith("word/media/") for name in archive.namelist()))

    def test_unverified_source_image_is_reported_but_not_copied(self):
        recipe = {"name": "Example Recipe", "image": "https://example.com/hero.jpg"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "recipe.docx"
            from io import StringIO
            log = StringIO()
            with patch("import_recipe.download_image") as download, redirect_stdout(log):
                import_recipe.build_docx(recipe, "https://example.com/recipe", output)
            download.assert_not_called()
            self.assertIn("reuse is permitted", log.getvalue())
            self.assertEqual(len(Document(output).inline_shapes), 0)

    def test_bad_image_download_fails_instead_of_saving_image_less_docx(self):
        recipe = {"name": "Example Recipe", "image": "https://example.com/hero.jpg"}
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "recipe.docx"
            with patch("import_recipe.download_image", side_effect=RuntimeError("image unavailable")):
                with self.assertRaisesRegex(RuntimeError, "image unavailable"):
                    import_recipe.build_docx(
                        recipe, "https://example.com/recipe", output,
                        image_rights_verified=True,
                    )
            self.assertFalse(output.exists())

    def test_normalizes_alpha_and_unsupported_color_modes(self):
        normalized = import_recipe.normalize_image(png_bytes("RGBA"))
        with Image.open(normalized) as image:
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.mode, "RGB")


if __name__ == "__main__":
    unittest.main()
