"""Build static recipes site from d:/OneDrive/Recipes.

- Converts .docx -> .html via mammoth
- Copies .pdf, .jpg, .png as-is
- Generates per-category pages, a recipe viewer, and a search index
"""
from __future__ import annotations

import html as html_lib
import hashlib
import json
import os
import re
import shutil
import stat
import time
import unicodedata
from collections import Counter
from html import escape
from pathlib import Path

import fitz  # PyMuPDF
import mammoth
from bs4 import BeautifulSoup
from PIL import Image, ImageOps
from recipe_structure import load_plans, normalize_body
from recipe_presentation import (
    browse_category, FAMILY_LABELS, FAMILIES, load_presentation_reviews,
    prepare_cooking_body, recipe_sort_key, sort_text,
)

SOURCE = Path(r"d:/OneDrive/Recipes")
OUT = Path(__file__).parent
RECIPES_OUT = OUT / "recipes"
NEW_RECIPES_JSON = OUT / "new_recipes.json"
MORE_RECIPES_REVIEW = OUT / "more_recipes_review.json"
IMPORTED_RECIPES = OUT / "imported_recipes.json"
STRUCTURE_PLANS: dict = {}
PRESENTATION_REVIEWS = load_presentation_reviews()

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
DOCX_EXT = {".docx"}
PDF_EXT = {".pdf"}
SKIP_EXT = {".psd", ".doc"}  # cannot easily render
PDF_DPI = 130  # render resolution for PDF page images
ICONS = {
    "Appetizers": "🥟", "Baby Food": "🍼", "Beef": "🥩", "Breads": "🍞",
    "Breakfast": "🍳", "Chicken": "🍗", "Desserts": "🍰", "Drinks": "🥤",
    "Fruit": "🍓", "Luau": "🌺", "Pasta": "🍝", "Pork": "🥓",
    "Salads": "🥗", "Sandwiches": "🥪", "Sauces  & Dips": "🥫",
    "Seafood": "🦐", "Sides": "🍚", "Snacks": "🍿", "Soups": "🍲",
    "Turkey": "🦃", "Vegetarian (Tofu)": "🥦",
    "Cakes": "🎂", "Candies": "🍬", "Cookies": "🍪", "Pies": "🥧",
    "Other": "📄", "Main Dishes": "\U0001F37D",
}


def slugify(text: str) -> str:
    out = []
    for ch in text:
        if ch.isalnum():
            out.append(ch.lower())
        elif ch in (" ", "-", "_"):
            out.append("-")
    s = "".join(out)
    while "--" in s:
        s = s.replace("--", "-")
    return s.strip("-") or "x"


def convert_docx(src: Path, dst_html: Path) -> str:
    with open(src, "rb") as f:
        result = mammoth.convert_to_html(f)
    return result.value or "<p><em>(empty document)</em></p>"


def convert_pdf_pages(src: Path, out_dir: Path, slug: str, render_images: bool = True) -> str:
    """Return converter markup; omit unused scan assets for reviewed transcriptions."""
    images_dir = out_dir / f"{slug}_pages"
    if render_images:
        images_dir.mkdir(parents=True, exist_ok=True)
    parts: list[str] = []
    zoom = PDF_DPI / 72.0
    matrix = fitz.Matrix(zoom, zoom)
    with fitz.open(src) as doc:
        for i, page in enumerate(doc, start=1):
            img_path = images_dir / f"page-{i:03d}.jpg"
            if render_images:
                pix = page.get_pixmap(matrix=matrix, alpha=False)
                pix.pil_save(img_path, format="JPEG", quality=82, optimize=True)
            rel = f"{slug}_pages/{img_path.name}"
            parts.append(
                f'<img class="pdf-page" loading="lazy" src="{rel}" alt="Page {i}">'
            )
    if not parts:
        return "<p><em>(empty PDF)</em></p>"
    return '<div class="pdf-pages">' + "\n".join(parts) + "</div>"


# ---------- Ingredient extraction ----------

# Measurement units (singular + abbreviations); plural forms generated below.
# Single-letter abbreviations like 'c', 't', 'l', 'g' are intentionally
# excluded because they cause too many false positives in free-form text.
_UNIT_WORDS = {
    "cup", "tablespoon", "tbsp", "tbs", "tb", "teaspoon", "tsp", "ts",
    "ounce", "oz", "pound", "lb", "lbs", "gram", "grams", "kilogram", "kg",
    "milliliter", "ml", "liter", "liters", "pint", "pt", "quart", "qt",
    "gallon", "gal", "package", "pkg", "can", "bottle", "jar", "box",
    "bag", "slice", "piece", "sprig", "bunch", "dash", "pinch",
    "drop", "stick", "head", "stalk", "envelope", "packet", "rib",
    "inch", "fluid", "tsp.", "tbsp.",
}
UNITS = set(_UNIT_WORDS) | {w + "s" for w in _UNIT_WORDS if not w.endswith(".")}

# Article/filler words to strip when they appear at the front of a phrase.
_FILLER = {"of", "a", "an", "the", "some", "to"}
_SHORT_UNITS = {"c", "t", "tb"}

# Equipment/cookware words that, if seen as the final noun, mean the line is
# an instruction ("in a large skillet") rather than an ingredient.
_EQUIPMENT = {
    "skillet", "pan", "saucepan", "pot", "bowl", "dish", "plate",
    "baking-dish", "sheet", "oven", "grill", "stove", "burner",
    "refrigerator", "freezer", "microwave", "blender", "processor",
    "mixer", "whisk", "spoon", "fork", "knife", "spatula", "colander",
    "strainer", "thermometer", "timer", "foil", "wrap", "towel",
}

# Hand-curated singularizations for common food plurals where naive rules fail.
_SINGULAR_OVERRIDES = {
    "tomatoes": "tomato",
    "potatoes": "potato",
    "chilies": "chili",
    "chilis": "chili",
    "chillies": "chili",
    "berries": "berry",
    "cherries": "cherry",
    "strawberries": "strawberry",
    "blueberries": "blueberry",
    "raspberries": "raspberry",
    "blackberries": "blackberry",
    "cranberries": "cranberry",
    "anchovies": "anchovy",
    "loaves": "loaf",
    "leaves": "leaf",
    "knives": "knife",
    "halves": "half",
    "calves": "calf",
    "wolves": "wolf",
    "shelves": "shelf",
    "chives": "chives",  # always plural in recipes
    "oats": "oats",
    "greens": "greens",
    "sprouts": "sprouts",
    "grits": "grits",
    "peas": "peas",
    "beans": "beans",
    "noodles": "noodles",
    "oysters": "oyster",
    "shrimp": "shrimp",
    "shrimps": "shrimp",
    "scallops": "scallop",
}

# Adjectives/prep words to drop from the start/end of an ingredient name.
DESCRIPTORS = {
    "large", "small", "medium", "jumbo", "mini", "whole", "half", "quarter",
    "fresh", "frozen", "dried", "dry", "canned", "raw", "cooked", "cold",
    "warm", "hot", "softened", "melted", "chilled", "room-temperature",
    "room", "temperature", "ripe", "unripe", "organic", "wild", "unsalted",
    "salted", "unsweetened", "sweetened", "low-fat", "nonfat", "non-fat",
    "fat-free", "lean", "skinless", "boneless", "extra-virgin", "extra",
    "virgin", "pure", "plain", "chopped", "minced", "diced", "sliced",
    "crushed", "grated", "shredded", "peeled", "pitted", "cored", "drained",
    "rinsed", "thawed", "squeezed", "ground", "fine", "finely", "coarse",
    "coarsely", "pressed", "mashed", "beaten", "whipped", "cubed", "halved",
    "quartered", "julienned", "shaved", "roasted", "toasted", "blanched",
    "crumbled", "smoked", "cured", "uncooked", "lightly", "thinly",
    "thickly", "freshly", "preferably", "optional", "about", "approximately",
    "good", "good-quality", "quality", "low-sodium", "reduced-fat",
    "all-purpose", "all", "purpose", "self-rising", "hot-cooked",
    "thin", "thick", "firmly", "loosely", "packed", "mixed",
}

# Words that, if they appear AS THE FINAL TOKEN, indicate the line is not
# really a food noun (it's a description/instruction/measurement leftover).
_BAD_FINAL_TOKENS = {
    "taste", "needed", "garnish", "serving", "desired", "wanted",
    "minute", "minutes", "hour", "hours", "second", "seconds",
    "degree", "degrees", "people", "person", "serving", "servings",
    "use", "needed", "side", "sides", "top", "topping", "thick", "thin",
    "long", "wide", "deep", "diameter", "size", "sized", "color", "colored",
}

# Unicode fractions for line-start detection and quantity stripping.
_FRACTION_CHARS = "¼½¾⅓⅔⅛⅜⅝⅞"

_QTY_PREFIX = re.compile(
    r"^[\d" + _FRACTION_CHARS + r"\s/\-–.,xX×]+"
)
_PAREN = re.compile(r"\([^()]*\)")
_NON_ALPHA = re.compile(r"[^a-z\-' ]+")

# Phrases that indicate the rest of the line is prep, not ingredient.
_TRAILING_PHRASES = (
    " to taste",
    " for serving",
    " for garnish",
    " for the ",
    " as needed",
    " if desired",
    " or to taste",
    " plus more",
    " plus extra",
)


def _looks_like_ingredient(line: str) -> bool:
    """Heuristic: a non-empty line that starts with a digit, fraction, or unit."""
    if not line or len(line) > 200:
        return False
    s = line.lstrip()
    if not s:
        return False
    if s[0].isdigit() or s[0] in _FRACTION_CHARS:
        return True
    first = re.split(r"\s+", s, maxsplit=1)[0].lower().rstrip(".,:;")
    if first in UNITS:
        return True
    return False


def _clean_phrase(s: str) -> str:
    """Strip a single ingredient candidate down to its core noun phrase."""
    s = s.strip().strip(",.;:!?-–")
    if not s:
        return ""

    # Preserve this dairy product before "half" is treated as a quantity
    # descriptor; it is one ingredient, not the conjunction "and".
    if re.search(r"\bhalf\s*(?:-\s*)?and\s*half\s*\(\s*or\s+whole\s+milk\s*\)",
                 s, re.IGNORECASE):
        return "half and half or whole milk"
    if re.search(r"\bhalf\s*(?:-\s*)?and\s*half\b", s, re.IGNORECASE):
        return "half-and-half"
    # These are part of the ingredient name, not prep notes after a comma.
    s = re.sub(r"\blight,\s*unsweetened\s+coconut\s+milk\b",
               "light unsweetened coconut milk", s, flags=re.IGNORECASE)
    s = re.sub(r"\bjuice\s+and\s+zest\s+of\s+", "", s, flags=re.IGNORECASE)

    # Drop parentheticals like "(10 ounce)" or "(optional)".
    s = _PAREN.sub(" ", s)

    # A comma after only a quantity/unit/descriptive phrase does not separate
    # the ingredient: "1/4 cup firmly packed, finely chopped rosemary".
    if "," in s:
        prefix = s.split(",", 1)[0]
        prefix = _QTY_PREFIX.sub("", prefix).lower()
        prefix_tokens = _NON_ALPHA.sub(" ", prefix).split()
        has_ingredient_noun = any(
            token not in _FILLER
            and token not in UNITS
            and token not in _SHORT_UNITS
            and token not in DESCRIPTORS
            for token in prefix_tokens
        )
        if has_ingredient_noun:
            s = prefix

    # Strip well-known trailing phrases.
    low = s.lower()
    for phrase in _TRAILING_PHRASES:
        idx = low.find(phrase)
        if idx >= 0:
            s = s[:idx]
            low = s.lower()

    # Strip leading quantity (numbers, fractions, ranges).
    s = _QTY_PREFIX.sub("", s).strip()

    # Lowercase, keep only a-z/-/'/space, collapse whitespace.
    s = s.lower()
    s = _NON_ALPHA.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""

    tokens = s.split()

    # Strip leading filler/unit/descriptor tokens, repeatedly, in any order.
    # Handles things like "2 large cloves garlic" -> "garlic" by peeling
    # 'large' (descriptor), then 'cloves' (unit) off the front.
    while tokens:
        first = tokens[0]
        if first in _FILLER or first in UNITS or first in _SHORT_UNITS or first in DESCRIPTORS:
            tokens.pop(0)
            continue
        break

    # Strip trailing descriptors ("cheese softened" -> "cheese").
    while tokens and tokens[-1] in DESCRIPTORS:
        tokens.pop()
    if not tokens:
        return ""

    # Reject if the only remaining token is a unit/stop word/equipment.
    if all(t in UNITS or t in _BAD_FINAL_TOKENS or t in _EQUIPMENT for t in tokens):
        return ""
    if tokens[-1] in _BAD_FINAL_TOKENS or tokens[-1] in _EQUIPMENT:
        return ""

    # Cap length to first 4 tokens (ingredient names are usually 1-3 words).
    if len(tokens) > 4:
        tokens = tokens[:4]

    # Singularize the last token. Prefer the override table; fall back to
    # simple suffix rules.
    last = tokens[-1]
    if last in _SINGULAR_OVERRIDES:
        tokens[-1] = _SINGULAR_OVERRIDES[last]
    elif len(last) > 4 and last.endswith("ies"):
        tokens[-1] = last[:-3] + "y"
    elif len(last) > 3 and last.endswith("ses"):
        tokens[-1] = last[:-2]
    elif len(last) > 3 and last.endswith("es") and last[-3] in "shxz":
        tokens[-1] = last[:-2]
    elif (
        len(last) > 3
        and last.endswith("s")
        and not last.endswith("ss")
        and not last.endswith("us")
        and not last.endswith("is")
    ):
        tokens[-1] = last[:-1]

    out = " ".join(tokens).strip("-' ")
    if len(out) < 2 or len(out) > 40:
        return ""
    # Must contain at least one vowel/letter pair to look like a real word.
    if not re.search(r"[a-z]{2,}", out):
        return ""
    return out


def normalize_ingredient_line(line: str) -> list[str]:
    """Return one or more normalized ingredient names from a single line."""
    line = line.strip()
    if not line:
        return []

    # Both "or" and "substitute" identify alternatives in the source line.
    parts = [line]
    sub_match = re.search(r"\bsubstitute[sd]?\b", line, re.IGNORECASE)
    if sub_match:
        before = line[: sub_match.start()].rstrip(" ,.-")
        after = line[sub_match.end():].lstrip(" ,.-")
        parts = [p for p in (before, after) if p]

    out: list[str] = []
    seen: set[str] = set()
    for part in parts:
        cleaned = _clean_phrase(part)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            out.append(cleaned)
    return out


_BASIC_INGREDIENT_DESCRIPTORS = {
    "fresh", "dried", "dry", "ground", "chopped", "minced", "diced", "sliced",
    "shredded", "grated", "crushed", "finely", "coarsely", "roughly", "thin",
    "thick", "cut", "cubed", "peeled", "pitted", "seeded", "drained", "rinsed",
    "cooked", "uncooked", "raw", "frozen", "thawed", "softened", "melted",
    "unsalted", "salted", "cold", "warm", "hot", "firmly", "loosely", "small",
    "smallish", "medium", "large", "xl", "extra", "ripe", "boneless", "skinless",
    "lean", "packed", "plus", "optional", "garnish", "garnished", "for", "serving",
    "taste", "quantity", "unspecified", "well", "beaten", "pressed", "halved",
    "quartered", "lengthwise", "diagonally", "vertically", "cracked", "lightly",
    "finely", "freshly", "loosely", "firmly", "extra-virgin", "virgin", "unbleached",
}
_BASIC_INGREDIENT_NOISE = {
    "and", "of", "a", "an", "the", "with", "into", "from", "to", "or",
    "tablespoon", "tablespoons", "teaspoon", "teaspoons", "tbsp", "tbs", "tb",
    "tsp", "ts", "cup", "cups", "ounce", "ounces", "oz", "pound", "pounds",
    "lb", "lbs", "gram", "grams", "g", "kg", "ml", "liter", "liters",
    "package", "packages", "pkg", "can", "cans", "bottle", "jar", "box", "bag",
    "slice", "slices", "piece", "pieces", "sprig", "sprigs",
    "bunch", "dash", "pinch", "drop", "stick", "sticks", "head", "stalk",
    "envelope", "packet", "rib", "inch", "fluid", "for", "about", "approximately",
    "each", "or", "choice", "leaf", "leaves", "x",
}
_BASIC_INGREDIENT_ALIASES = {
    "garbanzo bean": "chickpea",
    "mayo": "mayonnaise",
    "confectioner sugar": "powdered sugar",
    "confectioners sugar": "powdered sugar",
    "icing sugar": "powdered sugar",
    "white sugar": "sugar",
    "granulated sugar": "sugar",
    "unbleached cane sugar": "sugar",
    "light brown sugar": "brown sugar",
    "dark brown sugar": "brown sugar",
    "packed brown sugar": "brown sugar",
    "packed light brown sugar": "brown sugar",
    "firmly packed brown sugar": "brown sugar",
    "whole wheat flour": "whole wheat flour",
    "whole-wheat flour": "whole wheat flour",
    "all purpose flour": "flour",
    "unbleached all purpose flour": "flour",
    "white flour": "flour",
    "whole coriander seed": "coriander seed",
    "hard boiled egg": "egg",
    "hard-boiled egg": "egg",
    "bay leaf": "bay leaf",
}
_BASIC_INGREDIENT_SOURCE_ALIASES = {
    # Recovered clipped labels from the corresponding recipe source documents.
    "mil": ["milk"],
    "red": ["bell pepper"],
    "red pepper": ["red pepper flakes"],
    "pam": ["cooking spray"],
    "seasoning tablespoon each dried": ["italian seasoning"],
    "and teaspoons instant or": ["yeast"],
    "and teaspoons instant": ["yeast"],
    "or ounce active dry": ["yeast"],
    "instant yeast or active": ["yeast"],
    "instant or rapid rise": ["yeast"],
    "rapid rise yeast": ["yeast"],
    "salt and freshly ground": ["salt", "black pepper"],
    "kosher salt and freshly": ["salt", "black pepper"],
    "olive oil or vegetable": ["olive oil", "vegetable oil"],
    "olive or canola oil": ["olive oil", "canola oil"],
    "peanut oil or vegetable": ["peanut oil", "vegetable oil"],
    "clarified butter or vegetable": ["clarified butter", "vegetable oil"],
    "chicken stock or vegetable": ["chicken stock", "vegetable stock"],
    "flour or corn tortilla": ["flour tortilla", "corn tortilla"],
    "packed light or dark": ["brown sugar"],
    "packed light": ["brown sugar"],
    "dark or milk chocolate": ["dark chocolate", "milk chocolate"],
    "g dark": ["dark chocolate"],
    "ginger root or t": ["ginger"],
    "allspice berries or t": ["allspice"],
    "celery and leaf": ["celery"],
    "g dark or milk": ["dark chocolate", "milk chocolate"],
    "sugar or a splash": ["sugar", "orange juice"],
    "sweet potato pieces or": ["sweet potato"],
    "half and half": ["half-and-half"],
    "half and half or whole milk": ["half-and-half", "whole milk"],
    "half and half cream": ["half-and-half"],
    "fat free half and half": ["half-and-half"],
}


def canonical_ingredient_names(name: str) -> list[str]:
    """Map a source-derived ingredient label to conservative basic pantry names."""
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii")
    text = text.lower().replace("&", " and ").replace("-", " ")
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^juice and zest of\s+", "", text)
    if not text:
        return []
    if text == "filling":
        return []

    if text in _BASIC_INGREDIENT_SOURCE_ALIASES:
        return _BASIC_INGREDIENT_SOURCE_ALIASES[text]

    # Every egg form is a form/preparation of egg, not a separate pantry item.
    # Word boundaries deliberately keep eggplant as a different ingredient.
    if re.search(r"\beggs?\b", text):
        return ["egg"]

    # "or" in an ingredient line denotes alternatives; either basic ingredient
    # is enough to match that line. Conjunctions remain intact to avoid false matches.
    alternatives = re.split(r"\s+or\s+", text)
    if len(alternatives) > 1:
        canonical: list[str] = []
        for alternative in alternatives:
            canonical.extend(canonical_ingredient_names(alternative))
        return list(dict.fromkeys(canonical))
    components = re.split(r"\s+and\s+", text)
    if len(components) > 1:
        canonical = []
        for component in components:
            canonical.extend(canonical_ingredient_names(component))
        return list(dict.fromkeys(canonical))

    if text in _BASIC_INGREDIENT_ALIASES:
        return [_BASIC_INGREDIENT_ALIASES[text]]

    tokens = text.split()
    while tokens and tokens[0] in {"c", "t", "tb", "tsp", "g", "l"}:
        tokens.pop(0)
    tokens = [token for token in tokens if token not in _BASIC_INGREDIENT_NOISE]
    tokens = [token for token in tokens if token not in _BASIC_INGREDIENT_DESCRIPTORS]
    if not tokens:
        return []
    basic = " ".join(tokens)
    if basic in _BASIC_INGREDIENT_ALIASES:
        return [_BASIC_INGREDIENT_ALIASES[basic]]

    # Common edible forms/cuts are useful matches for the base ingredient;
    # stocks, sauces, powders, and other distinct pantry products stay separate.
    if re.fullmatch(r"(?:ground )?(?:lean )?(?:cooked )?(?:rotisserie )?chicken(?: breast| thigh| tender| tenderloin| meat| part)?", basic):
        basic = "chicken"
    elif re.fullmatch(r"(?:ground )?(?:lean )?(?:cooked )?beef", basic):
        basic = "beef"
    elif re.fullmatch(r"(?:ground )?(?:lean )?(?:cooked )?pork", basic):
        basic = "pork"
    elif re.fullmatch(r"(?:cooked )?(?:ground )?turkey(?: breast| thigh| meat)?", basic):
        basic = "turkey"

    # Garlic cloves/minced garlic and fresh tomato varieties normalize to the
    # whole ingredient; preserved sauces, pastes, powders and seasonings do not.
    if "garlic" in tokens and not any(word in tokens for word in {"powder", "salt", "sauce", "infused"}):
        basic = "garlic"
    if "tomato" in tokens and not any(word in tokens for word in {"paste", "sauce", "soup", "juice", "ketchup", "salsa", "mayo"}):
        basic = "tomato"
    if "onion" in tokens and not any(word in tokens for word in {"powder", "salt", "soup"}):
        basic = "green onion" if "green" in tokens else "onion"
    if basic in {"kosher salt", "sea salt", "table salt", "pretzel salt", "flake sea salt"}:
        basic = "salt"
    if basic in {"ginger root", "root ginger"}:
        basic = "ginger"
    if basic in {"allspice berry", "allspice berries"}:
        basic = "allspice"
    if "coconut" in tokens and "milk" in tokens:
        basic = "coconut milk"
    if basic == "celery and leaf":
        basic = "celery"
    if basic in {"black peppercorn", "cracked black pepper"}:
        basic = "black pepper"
    if basic in {"breadcrumbs", "bread crumb"}:
        basic = "breadcrumb"
    if basic in {"cilantro leaf", "cilantro leaves"}:
        basic = "cilantro"
    if basic in {"jalapeno chili", "jalapeno chile"}:
        basic = "jalapeno"
    if basic in {"ground clove", "whole clove", "clove"}:
        basic = "clove"
    if basic in {"parmesan", "parmigiano reggiano"}:
        basic = "parmesan cheese"
    if basic == "mexican blend cheese":
        basic = "mexican cheese blend"
    if basic in {"active yeast", "active dry yeast", "instant yeast", "instant dry yeast"}:
        basic = "yeast"
    return [basic]


# Match an explicit "Ingredients" heading and capture text until the next heading.
_INGREDIENTS_SECTION = re.compile(
    r"<h[1-6][^>]*>\s*(?:<[^>]+>\s*)*ingredients\b[^<]*</h[1-6]>(.*?)(?=<h[1-6]\b|$)",
    re.IGNORECASE | re.DOTALL,
)
_LI_OR_P = re.compile(r"<(?:li|p|td)[^>]*>(.*?)</(?:li|p|td)>", re.DOTALL | re.IGNORECASE)
_BR_SPLIT = re.compile(r"<br\s*/?>", re.IGNORECASE)
_TAGS = re.compile(r"<[^>]+>")
_DATA_URI = re.compile(r'src="data:[^"]+"', re.IGNORECASE)


def extract_ingredients_from_html(body_html: str) -> list[str]:
    """Pull a deduplicated list of normalized ingredient names from a recipe body."""
    if not body_html:
        return []

    # Strip embedded base64 image payloads — they bloat the text and contain no info.
    body_html = _DATA_URI.sub('src=""', body_html)
    soup = BeautifulSoup(body_html, "html.parser")
    if soup.find("h2", string="Reference, not a standalone recipe"):
        return []
    reviewed_items = soup.select("li.recipe-ingredient")

    # Phase 1: try the explicit "Ingredients" section if present.
    section_match = _INGREDIENTS_SECTION.search(body_html)
    raw_lines: list[str] = []

    def _harvest(scope: str, require_filter: bool) -> None:
        for tag_match in _LI_OR_P.finditer(scope):
            inner = tag_match.group(1)
            for piece in _BR_SPLIT.split(inner):
                txt = _TAGS.sub(" ", piece)
                txt = html_lib.unescape(txt)
                txt = re.sub(r"\s+", " ", txt).strip()
                if not txt:
                    continue
                if require_filter and not _looks_like_ingredient(txt):
                    continue
                raw_lines.append(txt)

    if reviewed_items:
        for item in reviewed_items:
            text = item.get_text(" ", strip=True)
            if text.casefold() != "filling":
                raw_lines.append(text)
    elif section_match:
        _harvest(section_match.group(1), require_filter=False)

    # Phase 2: only fall back to whole-document scanning when no explicit
    # Ingredients section yielded content. Otherwise we risk pulling in
    # instruction lines and table-of-contents noise.
    if not raw_lines:
        _harvest(body_html, require_filter=True)

    ingredients: list[str] = []
    seen: set[str] = set()
    for line in raw_lines:
        for ing in normalize_ingredient_line(line):
            if ing not in seen:
                seen.add(ing)
                ingredients.append(ing)
    return ingredients



def category_for(rel: Path) -> tuple[str, str]:
    """Return (top_category, sub_category_or_empty)."""
    parts = rel.parts
    if len(parts) <= 1:
        return ("Other", "")
    top = parts[0]
    sub = parts[1] if len(parts) >= 3 else ""
    return (top, sub)


_DEDUP_TITLE_RE = re.compile(r"-desktop-[a-z0-9]+|\(\d+\)", re.IGNORECASE)


def normalize_title(title: str) -> str:
    """Normalize a title for duplicate detection."""
    t = _DEDUP_TITLE_RE.sub("", title)
    t = re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()
    return t


# Format priority: docx is preferred (cleanest text), then pdf, then images
_FORMAT_RANK = {".docx": 0, ".pdf": 1, ".jpg": 2, ".jpeg": 2, ".png": 2, ".gif": 2, ".webp": 2}


def _is_sync_conflict(name: str) -> bool:
    n = name.lower()
    return "-desktop-" in n or re.search(r"\(\d+\)$", name) is not None


def _docx_text_and_images(path: Path) -> tuple[str, bool]:
    """Return (normalized_text, has_images) for a docx file."""
    try:
        with open(path, "rb") as f:
            html = mammoth.convert_to_html(f).value or ""
    except Exception:
        return ("", False)
    has_images = "<img" in html
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return (text, has_images)


def _pdf_text_and_images(path: Path) -> tuple[str, bool]:
    """Return (normalized_text, has_images) for a pdf file."""
    try:
        with fitz.open(path) as doc:
            text_parts = []
            has_images = False
            for page in doc:
                text_parts.append(page.get_text("text"))
                if not has_images and page.get_images(full=False):
                    has_images = True
            text = re.sub(r"\s+", " ", " ".join(text_parts)).strip().lower()
            return (text, has_images)
    except Exception:
        return ("", False)


def _text_similarity(a: str, b: str) -> float:
    """Word-set Jaccard similarity (0..1). Cheap and order-independent."""
    if not a or not b:
        return 0.0
    wa = set(re.findall(r"\w+", a))
    wb = set(re.findall(r"\w+", b))
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


# Threshold above which two recipes are considered the same content
SIMILARITY_THRESHOLD = 0.75


def _smart_pick(files: list[Path], log: list[str]) -> list[Path]:
    """For a duplicate group, choose which file(s) to keep based on content.

    Rules:
      1. Drop sync-conflict copies if any clean copy exists.
      2. If a docx and pdf cover the same recipe (text similarity high):
           - Keep the one with images if only one has images.
           - Otherwise keep the docx (cleaner conversion).
      3. If text differs significantly, keep both (return both files).
    """
    if len(files) == 1:
        return files

    # Drop sync-conflict copies when a clean version exists
    clean = [p for p in files if not _is_sync_conflict(p.stem)]
    if clean and len(clean) < len(files):
        dropped = [p.name for p in files if _is_sync_conflict(p.stem)]
        log.append(f"  dropped sync-conflict copies: {dropped}")
        files = clean

    if len(files) == 1:
        return files

    # Analyze content
    info: list[tuple[Path, str, bool]] = []
    for p in files:
        ext = p.suffix.lower()
        if ext in DOCX_EXT:
            txt, imgs = _docx_text_and_images(p)
        elif ext in PDF_EXT:
            txt, imgs = _pdf_text_and_images(p)
        else:
            txt, imgs = ("", False)
        info.append((p, txt, imgs))

    # Pairwise: if every pair is similar enough, treat as one recipe
    paths = [i[0] for i in info]
    all_similar = True
    for i in range(len(info)):
        for j in range(i + 1, len(info)):
            sim = _text_similarity(info[i][1], info[j][1])
            if sim < SIMILARITY_THRESHOLD:
                all_similar = False
                break
        if not all_similar:
            break

    if not all_similar:
        log.append(f"  content differs -> keeping all {len(files)}: {[p.name for p in paths]}")
        return files

    # Same content: prefer image-bearing version if only some have images
    with_images = [t for t in info if t[2]]
    without_images = [t for t in info if not t[2]]
    if with_images and without_images:
        # Prefer pdf-with-images > docx-with-images > anything else
        with_images.sort(key=lambda t: _FORMAT_RANK.get(t[0].suffix.lower(), 99))
        # Actually prefer .pdf if it's the one with images, since user wants
        # to preserve embedded images — but if docx also has images, it wins.
        pdf_with = next((t for t in with_images if t[0].suffix.lower() == ".pdf"), None)
        docx_with = next((t for t in with_images if t[0].suffix.lower() == ".docx"), None)
        winner = (docx_with or pdf_with or with_images[0])[0]
        log.append(f"  same content; kept {winner.name} (has images)")
        return [winner]

    # Either all have images or none do; pick by format rank (docx wins)
    info.sort(key=lambda t: _FORMAT_RANK.get(t[0].suffix.lower(), 99))
    winner = info[0][0]
    log.append(f"  same content; kept {winner.name} (preferred format)")
    return [winner]


def select_best_files(verbose: bool = True) -> list[Path]:
    """Walk SOURCE and pick the best file(s) for each recipe group.

    Uses content-aware deduplication: compares text and image presence
    between docx/pdf siblings to keep the version with the most info.
    """
    candidates: dict[tuple[str, str, str], list[Path]] = {}
    for src in SOURCE.rglob("*"):
        if not src.is_file():
            continue
        ext = src.suffix.lower()
        if ext in SKIP_EXT:
            continue
        if ext not in IMAGE_EXT and ext not in DOCX_EXT and ext not in PDF_EXT:
            continue
        rel = src.relative_to(SOURCE)
        if rel.parts[0] == "More Recipes":
            continue
        category, sub = category_for(rel)
        key = (category, sub, normalize_title(src.stem))
        candidates.setdefault(key, []).append(src)

    chosen: list[Path] = []
    decision_log: list[str] = []
    for key, files in candidates.items():
        if len(files) > 1:
            decision_log.append(f"[{key[0]}{('/'+key[1]) if key[1] else ''}] {key[2]!r}")
        picked = _smart_pick(files, decision_log)
        chosen.extend(picked)

    if verbose and decision_log:
        print("Deduplication decisions:")
        print("\n".join(decision_log))
        print()

    chosen.sort()
    return chosen


def load_reviewed_recipes() -> list[dict]:
    """Only publish explicitly reviewed recipes from the supplemental folder."""
    entries = json.loads(MORE_RECIPES_REVIEW.read_text(encoding="utf-8"))
    root = SOURCE / "More Recipes"
    seen: set[str] = set()
    for entry in entries:
        relative = Path(entry["source"])
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Invalid reviewed source path: {relative}")
        if entry["source"] in seen:
            raise ValueError(f"Duplicate reviewed source: {relative}")
        seen.add(entry["source"])
        path = root / relative
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != entry["sha256"]:
            raise ValueError(f"Source changed; review it again before publishing: {path}")
        if entry["status"] not in {"added", "represented", "incomplete", "reference"}:
            raise ValueError(f"Invalid review status for {relative}")
        if entry["status"] == "incomplete" and entry.get("url"):
            if not entry.get("body_html") or not entry.get("missing") or not entry["title"].endswith(" (Incomplete)"):
                raise ValueError(f"Incomplete publication requires factual content, missing details, and a labeled title: {relative}")
        if entry["status"] == "reference" and entry.get("url"):
            if not entry.get("body_html") or not entry.get("missing") or not entry.get("suggestions") or not entry["title"].endswith(" (Exception)"):
                raise ValueError(f"Reference publication requires factual content, missing details, and an exception title: {relative}")
        for suggestion in entry.get("suggestions", []):
            if not all(suggestion.get(key) for key in ("title", "source_url", "attribution", "evidence", "confidence", "body_html")):
                raise ValueError(f"Incomplete suggestion evidence for {relative}")
            if not suggestion["source_url"].startswith("https://"):
                raise ValueError(f"Suggestion source must use HTTPS: {relative}")
            if suggestion.get("recipe_url"):
                target = suggestion["recipe_url"]
                if not target.startswith("recipes/") or ".." in Path(target).parts or not target.endswith(".html") or not suggestion.get("recipe_title"):
                    raise ValueError(f"Invalid suggested internal recipe destination: {relative}")
    actual = {str(path.relative_to(root)) for path in root.rglob("*") if path.is_file()}
    if seen != actual:
        raise ValueError(f"More Recipes inventory changed; review added/removed files: {seen ^ actual}")
    return [entry for entry in entries if entry["status"] == "added" or
            (entry["status"] in {"incomplete", "reference"} and entry.get("url"))]


def load_imported_recipes() -> list[dict]:
    """Render reviewed imports, including only images with verified reuse rights."""
    entries = json.loads(IMPORTED_RECIPES.read_text(encoding="utf-8"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("Imported recipes must be a nonempty list")
    sources: set[str] = set()
    urls: set[str] = set()
    for entry in entries:
        required = ("title", "category", "source_url", "attribution", "yield", "ingredient_groups", "instructions")
        if not all(entry.get(key) for key in required):
            raise ValueError("Imported recipe requires complete ingredients, instructions, yield, and attribution")
        if not isinstance(entry["ingredient_groups"], list) or not isinstance(entry["instructions"], list):
            raise ValueError("Imported ingredients and instructions must be lists")
        if not entry["source_url"].startswith("https://"):
            raise ValueError("Imported recipe source must use HTTPS")
        url = f'recipes/{slugify(entry["category"])}/'
        if entry.get("sub"):
            url += slugify(entry["sub"]) + "/"
        url += slugify(entry["title"]) + ".html"
        if entry["source_url"] in sources or url in urls:
            raise ValueError("Duplicate imported recipe source or destination")
        sources.add(entry["source_url"])
        urls.add(url)
        image_markup = ""
        image = entry.get("image")
        if image is not None:
            if not isinstance(image, dict) or not all(
                isinstance(image.get(key), str) and image[key].strip()
                for key in ("path", "source_url", "reuse_rights")
            ):
                raise ValueError(
                    "Imported recipe images require a local path, HTTPS source, and verified reuse rights"
                )
            image_path = Path(image["path"])
            if (image_path.is_absolute() or ".." in image_path.parts
                    or image_path.parts[:2] != ("assets", "recipe-images")):
                raise ValueError("Imported recipe image must be inside assets/recipe-images")
            image_root = (OUT / "assets" / "recipe-images").resolve()
            image_file = (OUT / image_path).resolve()
            if not image_file.is_relative_to(image_root):
                raise ValueError("Imported recipe image resolves outside assets/recipe-images")
            if not image_file.is_file():
                raise ValueError(f"Imported recipe image file does not exist: {image_path}")
            if not image["source_url"].startswith("https://"):
                raise ValueError("Imported recipe image source must use HTTPS")
            try:
                with Image.open(image_file) as image_data:
                    image_data.verify()
            except Exception as exc:
                raise ValueError(f"Imported recipe image is invalid: {image_path}") from exc
            image_href = Path(os.path.relpath(image_file, OUT / Path(url).parent)).as_posix()
            image_markup = (
                f'<figure class="recipe-source-image"><img src="{escape(image_href)}" '
                f'alt="{escape(entry["title"])}"><figcaption>Image source: '
                f'<a href="{escape(image["source_url"])}">{escape(image["source_url"])}</a>. '
                f'Reuse rights: {escape(image["reuse_rights"])}</figcaption></figure>'
            )
        image_policy = (
            "No source photographs or protected article text are reproduced."
            if image is None else
            "The local source image has verified reuse rights; no protected article text is reproduced."
        )
        introduction = (
            'This is a standalone imported recipe. Ingredient quantities '
            if entry.get("standalone") else
            'This complete substitute is separate from the incomplete original. Ingredient quantities '
        )
        body = (
            f'<p>{introduction}'
            'and cooking facts follow the cited published recipe; directions are independently worded. '
            f'{image_policy} This site has not test-cooked it.</p>'
            f'<p><strong>Yield:</strong> {escape(entry["yield"])}</p>'
            '<h2>Ingredients</h2>'
        )
        for group in entry["ingredient_groups"]:
            if not group.get("items") or not all(isinstance(item, str) and item.strip() for item in group["items"]):
                raise ValueError("Imported ingredient group must contain ingredient facts")
            if group.get("title"):
                body += f'<h3>{escape(group["title"])}</h3>'
            body += "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in group["items"]) + "</ul>"
        if not all(isinstance(step, str) and step.strip() for step in entry["instructions"]):
            raise ValueError("Imported recipe must contain cooking instructions")
        body += "<h2>Instructions</h2><ol>" + "".join(
            f"<li>{escape(step)}</li>" for step in entry["instructions"]) + "</ol>"
        for note in entry.get("notes", []):
            body += f"<p>{escape(note)}</p>"
        entry.update(
            status="imported", source=entry["source_url"], sub=entry.get("sub", ""),
            url=url, body_html=image_markup + body,
        )
    return entries


def render_reviewed_recipe(entry: dict) -> dict:
    source = SOURCE / "More Recipes" / entry["source"]
    destination = OUT / entry["url"]
    if destination.exists():
        raise ValueError(f"Reviewed recipe would overwrite an existing recipe: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    slug = destination.stem
    if "body_html" in entry:
        body = entry["body_html"]
    elif source.suffix.lower() in DOCX_EXT:
        body = convert_docx(source, destination)
    elif source.suffix.lower() in PDF_EXT:
        body = convert_pdf_pages(source, destination.parent, slug,
                                 not STRUCTURE_PLANS.get(entry["url"], {}).get("body_html"))
        if entry.get("rotation"):
            for path in (destination.parent / f"{slug}_pages").glob("*.jpg"):
                with Image.open(path) as image:
                    rotated = image.rotate(entry["rotation"], expand=True)
                rotated.save(path, quality=90)
    elif source.suffix.lower() in IMAGE_EXT:
        directory = destination.parent / f"{slug}_pages"
        image_path = directory / "page-001.jpg"
        if not STRUCTURE_PLANS.get(entry["url"], {}).get("body_html"):
            directory.mkdir()
            with Image.open(source) as image:
                image = ImageOps.exif_transpose(image).convert("RGB")
                image.thumbnail((2200, 2200))
                image.save(image_path, quality=90)
        body = f'<img class="pdf-page" src="{slug}_pages/page-001.jpg" alt="{escape(entry["title"])} recipe from the supplied collection">'
    else:
        raise ValueError(f"Unsupported reviewed source: {source}")
    if entry["status"] in {"incomplete", "reference"}:
        warning = ("Incomplete recipe - not ready to cook" if entry["status"] == "incomplete"
                   else "Reference exception - original instructions incomplete")
        body = (
            '<aside role="note" aria-label="Incomplete recipe" style="border:3px solid #b45309;padding:1rem">'
            f'<h2>{warning}</h2>'
            f'<p>{escape(entry["missing"])}</p>'
            '<p>The original-source section preserves only the available facts. Missing original details remain unresolved. '
            'Do not treat it as a complete recipe.</p></aside>'
        ) + body
    original_body = body
    for suggestion in entry.get("suggestions", []):
        imported_link = ""
        if suggestion.get("recipe_url"):
            target = OUT / suggestion["recipe_url"]
            if not target.is_file():
                raise ValueError(f"Suggested imported recipe does not exist: {target}")
            href = Path(os.path.relpath(target, destination.parent)).as_posix()
            imported_link = (
                f'<p><strong>Complete substitute in this collection:</strong> <a href="{escape(href)}">'
                f'{escape(suggestion["recipe_title"])}</a>. Use its complete formula as a separate recipe, '
                'not as evidence that the original missing details were recovered.</p>'
            )
        body += (
            '<section aria-label="Suggested completion" style="border:2px dashed #2563eb;padding:1rem;margin-top:1.5rem">'
            '<h2>Suggested completion - not part of the original source</h2>'
            f'<h3>{escape(suggestion["title"])}</h3>'
            '<p>This is an optional adaptation or substitute, not a recovered original or a tested completion. '
            'The original remains an exception. Do not silently combine incompatible ingredient formulas.</p>'
            f'{imported_link}'
            f'<p><strong>Evidence and rationale:</strong> {escape(suggestion["evidence"])}</p>'
            f'<p><strong>Confidence:</strong> {escape(suggestion["confidence"])}</p>'
            f'<p><strong>Source:</strong> <a href="{escape(suggestion["source_url"])}">'
            f'{escape(suggestion["attribution"])}</a>. Evidence checked November 7, 2026; ratings may change.</p>'
            f'{suggestion["body_html"]}</section>'
        )
    if entry.get("note"):
        body += f'<p><strong>Source note:</strong> {escape(entry["note"])}</p>'
    if entry["status"] == "imported":
        reviewed = "" if entry.get("standalone") else " Reviewed November 7, 2026."
        body += (
            f'<p class="recipe-source"><strong>Recipe source:</strong> <a href="{escape(entry["source_url"])}">'
            f'{escape(entry["attribution"])}</a>.{reviewed}</p>'
        )
    else:
        body += f'<p class="recipe-source"><strong>Recipe source:</strong> More Recipes / {escape(entry["source"].replace(chr(92), " / "))}. Original source files are unchanged.</p>'
    if STRUCTURE_PLANS:
        body = normalize_body(body, entry["url"], STRUCTURE_PLANS)
    category, sub = browse_category(entry["url"], entry["category"], entry["sub"], PRESENTATION_REVIEWS)
    body, shopping = prepare_cooking_body(body, entry["url"], PRESENTATION_REVIEWS)
    destination.write_text(
        render_recipe_page(entry["title"], category, sub, body, entry["url"], shopping),
        encoding="utf-8",
    )
    return {
        "title": entry["title"], "category": category, "sub": sub,
        "url": entry["url"], "type": "html",
        "ingredients": extract_ingredients_from_html(body if STRUCTURE_PLANS else original_body),
    }


def _force_rm(func, path, exc):
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except Exception:
        time.sleep(0.2)
        try:
            func(path)
        except Exception:
            pass


def main() -> None:
    global STRUCTURE_PLANS
    STRUCTURE_PLANS = load_plans(SOURCE)
    reviewed_recipes = load_reviewed_recipes()
    imported_recipes = load_imported_recipes()
    imported_by_url = {recipe["url"]: recipe for recipe in imported_recipes}
    for entry in reviewed_recipes:
        for suggestion in entry.get("suggestions", []):
            if suggestion.get("recipe_url"):
                imported = imported_by_url.get(suggestion["recipe_url"])
                if not imported or imported["source_url"] != suggestion["source_url"] or imported["title"] != suggestion["recipe_title"]:
                    raise ValueError(f"Suggested import does not match its cited source: {entry['title']}")
    if RECIPES_OUT.exists():
        shutil.rmtree(RECIPES_OUT, onerror=_force_rm)
    RECIPES_OUT.mkdir(parents=True, exist_ok=True)

    recipes = []  # list of dicts: {title, category, sub, path, type}

    for src in select_best_files():
        rel = src.relative_to(SOURCE)
        ext = src.suffix.lower()

        category, sub = category_for(rel)
        cat_dir_parts = [slugify(category)]
        if sub:
            cat_dir_parts.append(slugify(sub))
        out_dir = RECIPES_OUT.joinpath(*cat_dir_parts)
        out_dir.mkdir(parents=True, exist_ok=True)

        title = src.stem
        slug = slugify(title)

        if ext in DOCX_EXT or ext in PDF_EXT:
            out_file = out_dir / f"{slug}.html"
            n = 2
            slug_used = slug
            while out_file.exists():
                slug_used = f"{slug}-{n}"
                out_file = out_dir / f"{slug_used}.html"
                n += 1
            try:
                if ext in DOCX_EXT:
                    body = convert_docx(src, out_file)
                elif STRUCTURE_PLANS.get(out_file.relative_to(OUT).as_posix(), {}).get("reference_summary_only"):
                    body = ""
                else:
                    body = convert_pdf_pages(
                        src, out_dir, slug_used,
                        not STRUCTURE_PLANS.get(out_file.relative_to(OUT).as_posix(), {}).get("body_html"))
            except Exception as e:
                raise RuntimeError(f"Could not convert recipe source: {src}") from e
            rel_url = out_file.relative_to(OUT).as_posix()
            body = normalize_body(body, rel_url, STRUCTURE_PLANS)
            category, sub = browse_category(rel_url, category, sub, PRESENTATION_REVIEWS)
            body, shopping = prepare_cooking_body(body, rel_url, PRESENTATION_REVIEWS)
            page = render_recipe_page(title, category, sub, body, rel_url, shopping)
            out_file.write_text(page, encoding="utf-8")
            rel_url = out_file.relative_to(OUT).as_posix()
            ingredients = extract_ingredients_from_html(body)
            recipes.append({
                "title": title, "category": category, "sub": sub,
                "url": rel_url, "type": "html",
                "ingredients": ingredients,
            })
        else:
            out_file = out_dir / f"{slug}{ext}"
            n = 2
            while out_file.exists():
                out_file = out_dir / f"{slug}-{n}{ext}"
                n += 1
            shutil.copy2(src, out_file)
            rel_url = out_file.relative_to(OUT).as_posix()
            recipes.append({
                "title": title, "category": category, "sub": sub,
                "url": rel_url, "type": ext.lstrip("."),
                "ingredients": [],
            })

    recipes.extend(render_reviewed_recipe(entry) for entry in imported_recipes)
    recipes.extend(render_reviewed_recipe(entry) for entry in reviewed_recipes)
    recipes.sort(key=recipe_sort_key)

    # Original URL categories still identify NEW entries after browse reclassification.
    new_keys: set[tuple[str, str]] = set()
    if NEW_RECIPES_JSON.exists():
        try:
            entries = json.loads(NEW_RECIPES_JSON.read_text(encoding="utf-8"))
            if isinstance(entries, list):
                for e in entries:
                    cat = (e.get("category") or "").strip().lower()
                    title = (e.get("title") or "").strip().lower()
                    if cat and title:
                        new_keys.add((slugify(cat), title))
        except Exception as exc:
            print(f"Warning: could not read {NEW_RECIPES_JSON.name}: {exc}")
    if new_keys:
        matched = 0
        for r in recipes:
            title_key = r["title"].strip().lower()
            if ((slugify(r["category"]), title_key) in new_keys or
                    (r["url"].split("/")[1], title_key) in new_keys):
                r["new"] = True
                matched += 1
        print(f"Flagged {matched} recipe(s) as NEW from {NEW_RECIPES_JSON.name}.")

    new_count = sum(1 for r in recipes if r.get("new"))

    # Write search index
    (OUT / "recipes_index.json").write_text(
        json.dumps(recipes, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # Keep source ingredient labels on recipes; the pantry uses a separate
    # canonical map so selecting one basic ingredient matches its variants.
    raw_counter: Counter[str] = Counter()
    for r in recipes:
        for ing in r.get("ingredients", []):
            raw_counter[ing] += 1
    alias_rules: dict[str, dict[str, list[str]]] = {}
    ing_counter: Counter[str] = Counter()
    for raw, count in raw_counter.items():
        names = canonical_ingredient_names(raw)
        if not names:
            continue
        operator = (
            "any" if re.search(r"\bor\b", raw)
            else "all" if len(names) > 1 and re.search(r"\band\b", raw)
            else "any"
        )
        alias_rules[raw] = {operator: names}
        for name in names:
            ing_counter[name] += count
    master = [
        {"name": name, "count": count}
        for name, count in sorted(
            ing_counter.items(), key=lambda kv: (-kv[1], kv[0])
        )
    ]
    (OUT / "ingredients_master.json").write_text(
        json.dumps(master, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (OUT / "ingredient_aliases.json").write_text(
        json.dumps(alias_rules, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"Canonicalized {len(raw_counter)} source ingredient labels to {len(master)} "
        f"basic pantry options from {sum(1 for r in recipes if r.get('ingredients'))} recipes."
    )

    # Build category tree
    tree: dict[str, dict[str, list[dict]]] = {}
    for r in recipes:
        tree.setdefault(r["category"], {}).setdefault(r["sub"], []).append(r)

    (OUT / "index.html").write_text(render_index(tree, len(recipes), new_count), encoding="utf-8")
    new_html_path = OUT / "new.html"
    if new_count:
        new_html_path.write_text(render_new_page(recipes, new_count), encoding="utf-8")
    elif new_html_path.exists():
        new_html_path.unlink()
    print(f"Built {len(recipes)} recipes across {len(tree)} categories.")


# ---------- HTML templates ----------

BASE_CSS = """
:root{
  --bg:#fff8f1; --card:#fff; --ink:#3b2a1a; --muted:#7a6a55;
  --accent:#c2410c; --accent2:#f59e0b; --line:#f1e4d2;
}
*{box-sizing:border-box}
body{margin:0;font-family:Georgia,'Iowan Old Style',serif;background:var(--bg);color:var(--ink);line-height:1.55}
header{position:sticky;top:0;z-index:10;background:linear-gradient(180deg,#fff7ec,#fff8f1);
  border-bottom:1px solid var(--line);padding:12px 20px;display:flex;align-items:center;gap:16px;flex-wrap:wrap}
header h1{margin:0;font-size:1.4rem;color:var(--accent)}
header h1 a{color:inherit;text-decoration:none}
.search{flex:1;min-width:240px}
.search input{width:100%;padding:10px 14px;border:1px solid var(--line);border-radius:999px;font-size:1rem;background:#fff}
.container{max-width:1100px;margin:0 auto;padding:24px 20px}
.cats{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:8px;margin-bottom:18px}
.cat{position:relative;background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 10px 8px;text-align:center;text-decoration:none;color:var(--ink);transition:transform .12s,box-shadow .12s,border-color .12s;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:2px;min-height:0}
.cat:hover{transform:translateY(-1px);box-shadow:0 4px 12px rgba(194,65,12,.12);border-color:#fbd9b3}
.cat .ic{font-size:1.5rem;display:block;line-height:1.1}
.cat .name{font-weight:bold;margin-top:2px;display:block;font-size:.88rem;line-height:1.2}
.cat .count{position:absolute;top:4px;right:4px;background:var(--accent);color:#fff;font-size:.68rem;font-weight:bold;padding:2px 7px;border-radius:999px;min-width:20px;line-height:1.35;letter-spacing:.02em}
h2.cat-title{color:var(--accent);border-bottom:2px solid var(--line);padding-bottom:6px}
.cat-section{margin:0 0 14px;background:transparent;border:0;padding:0}
.cat-section>summary{list-style:none;cursor:pointer;display:flex;align-items:center;gap:10px;color:var(--accent);font-weight:bold;font-size:1.4rem;padding:8px 4px;border-bottom:2px solid var(--line);user-select:none;transition:background .12s}
.cat-section>summary::-webkit-details-marker{display:none}
.cat-section>summary::before{content:'\\25B6';color:var(--accent2);font-size:.75rem;transition:transform .2s ease;display:inline-block;width:.9em;flex-shrink:0}
.cat-section[open]>summary::before{transform:rotate(90deg)}
.cat-section>summary:hover{background:#fff7ec}
.cat-section>summary .cat-title-icon{font-size:1.6rem;line-height:1}
.cat-section>summary .cat-title-name{flex:1}
.cat-section>summary .cat-title-count{margin-left:auto;background:var(--accent);color:#fff;font-size:.72rem;font-weight:bold;padding:3px 10px;border-radius:999px;min-width:24px;text-align:center;letter-spacing:.02em}
.cat-section[open]>:not(summary){animation:cat-section-open .18s ease-out}
@keyframes cat-section-open{from{opacity:0;transform:translateY(-4px)}to{opacity:1;transform:translateY(0)}}
.recipes{list-style:none;padding:0;margin:0;display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:10px}
.recipes li{background:var(--card);border:1px solid var(--line);border-radius:10px}
.recipes a{display:block;padding:12px 14px;color:var(--ink);text-decoration:none}
.recipes a:hover{background:#fff3e2}
.tag{font-size:.7rem;background:var(--accent2);color:#fff;padding:2px 6px;border-radius:6px;margin-left:6px;vertical-align:middle}
.tag.pdf{background:#ef4444}
.tag.html{background:#16a34a}
.tag.jpg,.tag.jpeg,.tag.png{background:#3b82f6}
.tag.new{background:#dc2626;font-weight:bold;letter-spacing:.5px;animation:pulse-new 1.6s ease-in-out infinite}
@keyframes pulse-new{0%,100%{opacity:1;transform:scale(1)}50%{opacity:.7;transform:scale(1.05)}}
.new-banner{display:flex;align-items:center;gap:12px;background:linear-gradient(90deg,#fff1f0,#fff8f1);border:1px solid #fecaca;border-left:6px solid #dc2626;border-radius:12px;padding:14px 18px;margin:0 0 22px;text-decoration:none;color:var(--ink);box-shadow:0 1px 4px rgba(220,38,38,.08);transition:transform .12s ease, box-shadow .12s ease}
.new-banner:hover{transform:translateY(-1px);box-shadow:0 4px 14px rgba(220,38,38,.15)}
.new-banner-tag{background:#dc2626;color:#fff;font-weight:bold;letter-spacing:.5px;font-size:.78rem;padding:3px 8px;border-radius:6px;animation:pulse-new 1.6s ease-in-out infinite}
.new-banner-text{font-weight:600;flex:1}
.new-banner-arrow{color:#dc2626;font-size:1.2rem;font-weight:bold}
.new-banner-row{display:flex;align-items:center;gap:12px;margin:0 0 22px;flex-wrap:wrap}
.new-banner-row .new-banner{margin:0;flex:1;min-width:240px}
.mark-all-read-btn{display:inline-flex;align-items:center;gap:6px;background:#fff;border:1px solid #fecaca;color:#dc2626;padding:10px 16px;border-radius:999px;font-family:inherit;font-size:.92rem;font-weight:bold;cursor:pointer;transition:background .15s,transform .12s,box-shadow .15s;box-shadow:0 1px 4px rgba(220,38,38,.08)}
.mark-all-read-btn:hover{background:#fff1f0;transform:translateY(-1px);box-shadow:0 4px 12px rgba(220,38,38,.15)}
.mark-all-read-btn:active{transform:translateY(0)}
.mark-all-read-btn .check{font-size:1rem}
.new-page-actions{display:flex;justify-content:flex-end;margin:0 0 18px}
@media (max-width:520px){.new-banner-row{flex-direction:column;align-items:stretch}.new-page-actions{justify-content:stretch}.new-page-actions .mark-all-read-btn{width:100%;justify-content:center}}
.new-page-intro{color:var(--muted);margin:6px 0 22px}
.crumbs{color:var(--muted);font-size:.95rem;margin-bottom:14px}
.crumbs a{color:var(--accent);text-decoration:none}
.recipe-content{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:28px}
.recipe-content img{display:block;max-width:min(220px,100%);height:auto;margin:10px 0;border-radius:10px;box-shadow:0 2px 12px rgba(0,0,0,.08);cursor:zoom-in;transition:max-width .18s ease,box-shadow .18s ease,transform .18s ease}
.recipe-content img:hover{box-shadow:0 6px 22px rgba(194,65,12,.18);transform:translateY(-1px)}
.recipe-content img.image-expanded{max-width:100%;cursor:zoom-out;box-shadow:0 8px 28px rgba(0,0,0,.14)}
.recipe-content img:focus{outline:3px solid rgba(245,158,11,.5);outline-offset:3px}
.recipe-content table{border-collapse:collapse;margin:12px 0}
.recipe-content td,.recipe-content th{border:1px solid var(--line);padding:6px 10px}
.pdf-pages{display:flex;flex-direction:column;gap:14px;align-items:center}
.pdf-page{background:#fff}
footer{text-align:center;color:var(--muted);padding:30px 20px;font-size:.85rem}
.search-results{display:none}
.search-results.active{display:block}
.search-results ul{list-style:none;padding:0;margin:0}
.search-results li{padding:10px;border-bottom:1px solid var(--line)}
.search-results a{color:var(--accent);text-decoration:none;font-weight:bold}
.search-results .meta{color:var(--muted);font-size:.85rem}
.empty{color:var(--muted);font-style:italic;padding:20px}
.all-caught-up{text-align:center;color:var(--muted);font-size:1.1rem;margin:40px 0;padding:30px;background:var(--card);border:1px dashed var(--line);border-radius:14px}

/* "What do you have?" panel */
.wdyh{background:var(--card);border:1px solid var(--line);border-radius:14px;margin:0 0 22px;overflow:hidden}
.wdyh-head{display:flex;align-items:center;gap:10px;width:100%;padding:14px 18px;background:linear-gradient(90deg,#fff7ec,#fff3e2);border:0;border-bottom:1px solid var(--line);font-family:inherit;font-size:1.05rem;color:var(--accent);font-weight:bold;cursor:pointer;text-align:left}
.wdyh-head:hover{background:linear-gradient(90deg,#fff3e2,#ffe9ce)}
.wdyh-head .wdyh-icon{font-size:1.4rem}
.wdyh-head .wdyh-chev{margin-left:auto;transition:transform .2s ease;color:var(--accent2)}
.wdyh[data-open="true"] .wdyh-head .wdyh-chev{transform:rotate(180deg)}
.wdyh[data-open="true"] .wdyh-head{border-bottom-color:var(--line)}
.wdyh-body{display:none;padding:16px 18px 18px}
.wdyh[data-open="true"] .wdyh-body{display:block}
.wdyh-hint{color:var(--muted);font-size:.9rem;margin:0 0 10px}
.wdyh-input-wrap{position:relative}
.wdyh-input{width:100%;padding:10px 14px;border:1px solid var(--line);border-radius:999px;font-size:1rem;background:#fff;font-family:inherit}
.wdyh-input:disabled{background:#faf2e6;color:var(--muted);cursor:not-allowed}
.wdyh-suggest{position:absolute;left:0;right:0;top:calc(100% + 4px);background:#fff;border:1px solid var(--line);border-radius:12px;box-shadow:0 8px 24px rgba(0,0,0,.08);max-height:280px;overflow-y:auto;z-index:20;display:none}
.wdyh-suggest.active{display:block}
.wdyh-suggest button{display:flex;align-items:center;gap:8px;width:100%;padding:8px 14px;background:transparent;border:0;text-align:left;font-family:inherit;font-size:.95rem;color:var(--ink);cursor:pointer}
.wdyh-suggest button:hover,.wdyh-suggest button.active{background:#fff3e2}
.wdyh-suggest .wdyh-count{margin-left:auto;color:var(--muted);font-size:.8rem}
.wdyh-suggest .wdyh-empty{padding:10px 14px;color:var(--muted);font-style:italic}
.wdyh-chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:12px;min-height:0}
.wdyh-chip{display:inline-flex;align-items:center;gap:6px;background:#fff3e2;border:1px solid #fbd9b3;color:var(--accent);padding:4px 6px 4px 12px;border-radius:999px;font-size:.9rem}
.wdyh-chip button{background:transparent;border:0;color:var(--accent);font-size:1rem;line-height:1;padding:2px 6px;cursor:pointer;border-radius:999px}
.wdyh-chip button:hover{background:rgba(194,65,12,.12)}
.wdyh-actions{display:flex;align-items:center;gap:14px;margin-top:10px;font-size:.85rem;color:var(--muted)}
.wdyh-actions button{background:transparent;border:0;color:var(--accent);cursor:pointer;font-size:.85rem;font-family:inherit;text-decoration:underline}
.wdyh-actions button:hover{color:#9a3209}
.wdyh-matches{margin-top:18px}
.wdyh-matches h3{margin:0 0 10px;color:var(--accent);font-size:1.05rem}
.wdyh-match{display:flex;flex-direction:column;gap:4px;background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px 14px;margin-bottom:8px;text-decoration:none;color:var(--ink)}
.wdyh-match:hover{background:#fff3e2}
.wdyh-match-top{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.wdyh-match-title{font-weight:bold}
.wdyh-match-cat{color:var(--muted);font-size:.85rem}
.wdyh-match-score{margin-left:auto;background:var(--accent);color:#fff;border-radius:999px;padding:2px 10px;font-size:.8rem;font-weight:bold}
.wdyh-match-score.partial{background:var(--accent2)}
.wdyh-match-need{color:var(--muted);font-size:.85rem}
.wdyh-match-need .have{color:#16a34a;font-weight:bold}
.wdyh-match-need .miss{color:#b45309}
.wdyh-empty-state{color:var(--muted);font-style:italic;padding:14px;background:#fff;border:1px dashed var(--line);border-radius:10px;text-align:center}
"""

APPEARANCE_CONTROLS = """<details class="appearance-menu">
  <summary class="icon-btn" aria-label="Appearance settings" title="Appearance settings">◐</summary>
  <div class="appearance-panel">
    <label for="appearance-palette">Theme</label>
    <select id="appearance-palette" data-palette-select>
      <option value="autumn">Autumn</option><option value="winter">Winter</option>
      <option value="spring">Spring</option><option value="summer">Summer</option>
      <option value="ocean">Ocean</option><option value="lavender">Lavender</option>
      <option value="terracotta">Terracotta</option><option value="forest">Forest</option>
    </select>
    <button class="action-btn" type="button" data-theme-toggle>Switch to dark mode</button>
    <button class="action-btn" type="button" data-motion-toggle aria-pressed="false">Animations</button>
    <button class="action-btn" type="button" data-theme-surprise>Surprise me with a theme</button>
    <p class="appearance-status" data-appearance-status role="status" aria-live="polite"></p>
  </div>
</details>"""


# Client-side JS: hide NEW badges per-user once a recipe is viewed.
# Stores viewed recipe URLs in localStorage under "recipesViewedNew".
VIEWED_NEW_JS = r"""
(function(){
  var KEY = 'recipesViewedNew';
  function load(){
    try { return new Set(JSON.parse(localStorage.getItem(KEY) || '[]')); }
    catch(e){ return new Set(); }
  }
  function save(s){
    try { localStorage.setItem(KEY, JSON.stringify(Array.from(s))); } catch(e){}
  }
  var viewed = load();
  var isNewPage = document.body.classList.contains('new-page');

  // Hide NEW badges (and on new.html the whole <li>) for already-viewed links.
  var anchors = document.querySelectorAll('a');
  for (var i = 0; i < anchors.length; i++) {
    var a = anchors[i];
    var badge = a.querySelector('.tag.new');
    if (!badge) continue;
    var href = a.getAttribute('href');
    if (href && viewed.has(href)) {
      badge.remove();
      if (isNewPage) {
        var li = a.closest('li');
        if (li) li.remove();
      }
    }
  }

  // Index page: update banner count or hide it.
  var banner = document.querySelector('.new-banner');
  if (banner) {
    var remaining = document.querySelectorAll('a .tag.new').length;
    if (remaining === 0) {
      banner.style.display = 'none';
    } else {
      var text = banner.querySelector('.new-banner-text');
      if (text) {
        text.textContent = 'See the ' + remaining + ' newest recipe' + (remaining === 1 ? '' : 's');
      }
    }
  }

  // New page: drop empty sections and show "all caught up" if everything viewed.
  if (isNewPage) {
    var sections = document.querySelectorAll('section');
    for (var j = 0; j < sections.length; j++) {
      if (sections[j].querySelectorAll('li').length === 0) sections[j].remove();
    }
    if (document.querySelectorAll('section').length === 0) {
      var main = document.querySelector('main');
      if (main) {
        var msg = document.createElement('p');
        msg.className = 'all-caught-up';
        msg.innerHTML = "\u2728 You're all caught up! No new recipes to view.";
        main.appendChild(msg);
      }
      var headline = document.querySelector('main h1');
      if (headline) headline.style.display = 'none';
      var intro = document.querySelector('.new-page-intro');
      if (intro) intro.style.display = 'none';
    } else {
      // Update headline count too
      var leftCount = document.querySelectorAll('a .tag.new').length;
      var headlineEl = document.querySelector('main h1');
      if (headlineEl) {
        headlineEl.textContent = '\ud83c\udd95 ' + leftCount + ' New Recipe' + (leftCount === 1 ? '' : 's');
      }
    }
  }

  // Mark as viewed on click of any link that currently shows a NEW badge.
  document.addEventListener('click', function(e){
    var t = e.target;
    while (t && t !== document.body) {
      if (t.tagName === 'A') {
        var b = t.querySelector('.tag.new');
        if (b) {
          var h = t.getAttribute('href');
          if (h) {
            viewed.add(h);
            save(viewed);
          }
        }
        break;
      }
      t = t.parentNode;
    }
  });

  // ---- Mark all new recipes as read ----
  function markAllAsRead(){
    var allAnchors = document.querySelectorAll('a');
    var added = 0;
    for (var k = 0; k < allAnchors.length; k++){
      var ak = allAnchors[k];
      var badgek = ak.querySelector('.tag.new');
      if (!badgek) continue;
      var hk = ak.getAttribute('href');
      if (hk && !viewed.has(hk)) { viewed.add(hk); added++; }
      badgek.remove();
      if (isNewPage){
        var lik = ak.closest('li');
        if (lik) lik.remove();
      }
    }
    if (added > 0) save(viewed);

    var bannerRef = document.querySelector('.new-banner');
    if (bannerRef){
      bannerRef.style.display = 'none';
      var row = bannerRef.closest('.new-banner-row');
      if (row) row.style.display = 'none';
    }

    if (isNewPage){
      var sectionsM = document.querySelectorAll('section');
      for (var s = 0; s < sectionsM.length; s++){
        if (sectionsM[s].querySelectorAll('li').length === 0) sectionsM[s].remove();
      }
      var main3 = document.querySelector('main');
      if (main3 && document.querySelectorAll('main section').length === 0){
        var msg3 = document.createElement('p');
        msg3.className = 'all-caught-up';
        msg3.innerHTML = "\u2728 You're all caught up! No new recipes to view.";
        main3.appendChild(msg3);
        var h1m = document.querySelector('main h1');
        if (h1m) h1m.style.display = 'none';
        var introM = document.querySelector('.new-page-intro');
        if (introM) introM.style.display = 'none';
      }
    }

    var btnsHide = document.querySelectorAll('[data-mark-all-read]');
    for (var m = 0; m < btnsHide.length; m++){
      var actions = btnsHide[m].closest('.new-page-actions');
      if (actions) actions.style.display = 'none';
      else btnsHide[m].style.display = 'none';
    }
  }

  // Initial visibility: if there are no NEW badges still showing, hide the buttons.
  (function(){
    var visibleNew = document.querySelectorAll('a .tag.new').length;
    var initBtns = document.querySelectorAll('[data-mark-all-read]');
    if (visibleNew === 0){
      for (var p = 0; p < initBtns.length; p++){
        var act = initBtns[p].closest('.new-page-actions');
        if (act) act.style.display = 'none';
        else initBtns[p].style.display = 'none';
      }
    }
  })();

  var markBtns = document.querySelectorAll('[data-mark-all-read]');
  for (var n = 0; n < markBtns.length; n++){
    markBtns[n].addEventListener('click', function(ev){
      ev.preventDefault();
      ev.stopPropagation();
      var count = document.querySelectorAll('a .tag.new').length;
      if (count === 0) return;
      var ok = window.confirm('Mark ' + count + ' new recipe' + (count === 1 ? '' : 's') + ' as read?');
      if (!ok) return;
      markAllAsRead();
    });
  }
})();
"""


# Client-side JS: make every recipe image a clickable/focusable thumbnail
# that toggles between compact and full-width display.
IMAGE_TOGGLE_JS = r"""
(function(){
    var images = document.querySelectorAll('.recipe-content img');
    function toggle(img){
        var expanded = img.classList.toggle('image-expanded');
        img.setAttribute('aria-expanded', expanded ? 'true' : 'false');
        img.title = expanded ? 'Click to shrink image' : 'Click to enlarge image';
    }
    for (var i = 0; i < images.length; i++) {
        var img = images[i];
        img.setAttribute('role', 'button');
        img.setAttribute('tabindex', '0');
        img.setAttribute('aria-expanded', 'false');
        img.title = 'Click to enlarge image';
        img.addEventListener('click', function(){ toggle(this); });
        img.addEventListener('keydown', function(e){
            if (e.key === 'Enter' || e.key === ' ') {
                e.preventDefault();
                toggle(this);
            }
        });
    }
})();
"""



def render_index(tree: dict[str, dict[str, list[dict]]], total: int, new_count: int = 0) -> str:
    sections = []
    cat_cards = []
    for cat_index, cat in enumerate(sorted(tree.keys(), key=sort_text)):
        sub_map = tree[cat]
        count = sum(len(v) for v in sub_map.values())
        anchor = slugify(cat)
        icon = ICONS.get(cat, "\U0001F4C4")
        color = f"browse-color-{cat_index % 8}"
        cat_cards.append(
            f'<a class="cat {color}" href="#cat-{anchor}"><span class="count">{count}</span>'
            f'<span class="ic">{icon}</span>'
            f'<span class="name">{escape(cat)}</span></a>'
        )
        items_html = []
        has_subs = any(s for s in sub_map.keys())
        if has_subs:
            for sub_index, sub in enumerate(sorted(sub_map.keys(), key=sort_text)):
                if sub:
                    sub_color = f"browse-color-{(cat_index + sub_index + 1) % 8}"
                    items_html.append(f'<h3 class="subcategory-title {sub_color}">{ICONS.get(sub,"")} {escape(sub)}</h3>')
                items_html.append('<ul class="recipes">')
                for r in sorted(sub_map[sub], key=lambda r: (sort_text(r["title"]), r["url"])):
                    items_html.append(_recipe_li(r))
                items_html.append("</ul>")
        else:
            items_html.append('<ul class="recipes">')
            for sub in sub_map:
                for r in sorted(sub_map[sub], key=lambda r: (sort_text(r["title"]), r["url"])):
                    items_html.append(_recipe_li(r))
            items_html.append("</ul>")
        sections.append(
            f'<details class="cat-section {color}" id="cat-{anchor}">'
            f'<summary class="cat-title"><span class="cat-title-icon">{icon}</span>'
            f'<span class="cat-title-name">{escape(cat)}</span>'
            f'<span class="cat-title-count">{count}</span></summary>'
            + "\n".join(items_html) + "</details>"
        )

    new_banner = ""
    if new_count:
        plural = "" if new_count == 1 else "s"
        new_banner = (
            f'<div class="new-banner-row">'
            f'<a class="new-banner" href="new.html">'
            f'<span class="new-banner-tag">NEW</span>'
            f'<span class="new-banner-text">See the {new_count} newest recipe{plural}</span>'
            f'<span class="new-banner-arrow">&rarr;</span>'
            f'</a>'
            f'<button type="button" class="mark-all-read-btn" data-mark-all-read title="Mark all new recipes as read">'
            f'<span class="check">\u2713</span> Mark all as read'
            f'</button>'
            f'</div>'
        )

    wdyh_panel = (
        '<div class="wdyh" id="wdyh" data-open="false">'
          '<button type="button" class="wdyh-head" id="wdyh-head" aria-expanded="false">'
            '<span class="wdyh-icon">\U0001F9FA</span>'
            '<span>What do you have?</span>'
            '<span class="wdyh-chev">\u25BC</span>'
          '</button>'
          '<div class="wdyh-body" id="wdyh-body">'
            '<p class="wdyh-hint">Select ingredients from the recipes to find matches. Check the full recipe before cooking; the ingredient index may be incomplete.</p>'
            '<div class="wdyh-input-wrap">'
              '<label for="wdyh-input">Filter ingredients</label>'
              '<input id="wdyh-input" class="wdyh-input" type="search" placeholder="Loading ingredients..." autocomplete="off" spellcheck="false" disabled>'
            '</div>'
            '<p id="wdyh-filter-status" role="status"></p>'
            '<div id="wdyh-groups" class="wdyh-groups"></div>'
            '<div class="wdyh-actions">'
              '<span id="wdyh-count" aria-live="polite">0 ingredients selected</span>'
              '<button type="button" id="wdyh-clear">Clear all</button>'
            '</div>'
            '<div id="wdyh-matches" class="wdyh-matches"></div>'
          '</div>'
        '</div>'
    )

    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Recipes</title>
<script src="assets/appearance.js"></script>
<link rel="icon" href="favicon.svg">
<link rel="stylesheet" href="assets/site.css">
<script src="assets/site.js" defer></script>
<script src="assets/ratings.js" defer></script>
<script src="assets/index.js" defer></script>
<script src="assets/ingredients.js" defer></script>
</head><body class="home-page">
<a class="skip-link" href="#main-content">Skip to recipes</a>
<header class="site-header">
  <div class="header-inner">
    <div class="header-brand-group">
      <a class="app-menu-link" href="https://memconfigmgr.org/apps/">App Menu</a>
      <a class="brand" href="./"><span class="brand-mark" aria-hidden="true">\U0001F374</span><span>Family Recipes</span></a>
    </div>
    <div class="search">
      <label class="sr-only" for="q">Search recipes</label>
      <input id="q" type="search" placeholder="Search {total} recipes or ingredients..." autocomplete="off" enterkeyhint="search">
      <button class="search-clear" type="button" data-search-clear aria-label="Clear search">&times;</button>
    </div>
    <div class="header-actions">
      {APPEARANCE_CONTROLS}
    </div>
  </div>
</header>
<main class="container" id="main-content">
  <section class="hero" aria-labelledby="hero-title">
    <div class="hero-copy">
      <h1 id="hero-title">Our family cookbook</h1>
    </div>
    <div class="hero-stat" aria-label="{total} recipes"><strong>{total}</strong><span>family recipes</span></div>
  </section>
  <nav class="quick-actions" aria-label="Recipe shortcuts">
    <button class="action-btn primary" type="button" data-surprise><span aria-hidden="true">\U0001F3B2</span> Surprise me</button>
    <button class="action-btn" type="button" data-view="favorites"><span aria-hidden="true">\u2665</span> Favorites <span class="action-count" data-favorite-count>0</span></button>
    <button class="action-btn" type="button" data-view="recent"><span aria-hidden="true">\u21BA</span> Recently viewed</button>
  </nav>
  <dialog class="surprise-dialog" id="surprise-dialog" aria-labelledby="surprise-title">
    <div class="surprise-shell">
      <div class="surprise-head">
        <div><p class="eyebrow"><span aria-hidden="true">\U0001F341</span> Seasonal surprise</p><h2 id="surprise-title">What kind of recipe?</h2></div>
        <form method="dialog"><button class="icon-btn surprise-close" aria-label="Close surprise picker" title="Close">&times;</button></form>
      </div>
      <p class="surprise-intro">Choose a meal, or let the time of day and Northern Hemisphere season guide the pick.</p>
      <div id="surprise-choices">
        <p class="surprise-context" id="surprise-context"></p>
        <div class="surprise-choice-grid">
          <button class="surprise-choice smart" type="button" data-surprise-choice="smart"><span class="surprise-choice-icon" aria-hidden="true">\u2728</span><span>Pick for right now</span></button>
          <button class="surprise-choice" type="button" data-surprise-choice="breakfast"><span class="surprise-choice-icon" aria-hidden="true">\U0001F373</span><span>Breakfast</span></button>
          <button class="surprise-choice" type="button" data-surprise-choice="lunch"><span class="surprise-choice-icon" aria-hidden="true">\U0001F96A</span><span>Lunch</span></button>
          <button class="surprise-choice" type="button" data-surprise-choice="dinner"><span class="surprise-choice-icon" aria-hidden="true">\U0001F37D\uFE0F</span><span>Dinner</span></button>
          <button class="surprise-choice" type="button" data-surprise-choice="dessert"><span class="surprise-choice-icon" aria-hidden="true">\U0001F370</span><span>Dessert</span></button>
          <button class="surprise-choice" type="button" data-surprise-choice="snack"><span class="surprise-choice-icon" aria-hidden="true">\U0001F34E</span><span>Snack or drink</span></button>
        </div>
      </div>
      <div class="surprise-result" id="surprise-result" hidden>
        <span class="surprise-result-icon" aria-hidden="true">\U0001F342</span>
        <h3 id="surprise-recipe-title"></h3>
        <p id="surprise-recipe-meta"></p>
        <div class="surprise-result-actions">
          <a class="action-btn primary" id="surprise-open" href="#">Open recipe</a>
          <button class="action-btn" type="button" data-surprise-again>Pick another</button>
          <button class="action-btn" type="button" data-surprise-back>Change meal</button>
        </div>
      </div>
    </div>
  </dialog>
  {new_banner}
  <details class="rating-backup" id="rating-backup">
    <summary>Back up or restore recipe ratings</summary>
    <p>Ratings are saved in this browser on this device. Clearing browser data can remove them. Export a backup to keep or move them to another device; importing merges ratings and replaces matching ratings on this device.</p>
    <div class="rating-backup-actions">
      <button class="action-btn" type="button" data-rating-export>Export ratings</button>
      <label for="rating-import">Import ratings (JSON)</label>
      <input id="rating-import" type="file" accept=".json,application/json" data-rating-import>
    </div>
    <p class="rating-message" role="status" aria-live="polite" data-rating-backup-status></p>
  </details>
  {wdyh_panel}
  <p id="search-status" class="search-status" role="status" aria-live="polite"></p>
  <div id="results" class="search-results"><ul id="results-list"></ul></div>
  <section id="collection-view" class="collection-view" aria-live="polite">
    <div class="collection-head"><h2 id="collection-title"></h2></div>
    <div id="collection-grid" class="collection-grid"></div>
  </section>
  <div id="browse">
    <h2 class="section-label">Browse by category</h2>
    <div class="cats">{"".join(cat_cards)}</div>
    {"".join(sections)}
  </div>
</main>
<footer class="site-footer">Made for our family \u2022 {total} recipes \u2022 <a href="admin/">Manage recipes</a></footer>
<script>{VIEWED_NEW_JS}</script>
</body></html>
"""


def _OLD_render_index_unused(tree, total, new_count=0):
    # placeholder so the broken code below this point doesn't run
    def esc(s):
        return s.replace('{', '{{').replace('}', '}}')

    js_block = r'''
let RECIPES = [];
let INGREDIENTS = [];
fetch('recipes_index.json').then(r=>r.json()).then(d=>{RECIPES=d;});
fetch('ingredients_master.json').then(r=>r.json()).then(d=>{INGREDIENTS=d;});
const q = document.getElementById('q');
const browse = document.getElementById('browse');
const results = document.getElementById('results');
const list = document.getElementById('results-list');

// --- What Do You Have Panel Logic ---
const wdyhInput = document.getElementById('wdyh-input');
const wdyhSuggest = document.getElementById('wdyh-suggest');
const wdyhChips = document.getElementById('wdyh-chips');
const wdyhMatches = document.getElementById('wdyh-matches');
let wdyhSelected = [];
let wdyhSuggestList = [];

function renderWdyhChips() {
    wdyhChips.innerHTML = wdyhSelected.map((name, i) =>
        `<span class="wdyh-chip">${name}<button type="button" class="wdyh-chip-x" data-idx="${i}" aria-label="Remove">&times;</button></span>`
    ).join('');
}




function renderWdyhSuggest() {
    const val = wdyhInput.value.trim().toLowerCase();
    if (!val) { wdyhSuggest.innerHTML = ''; wdyhSuggestList = []; return; }
    const matches = INGREDIENTS.filter(x => x.name.includes(val) && !wdyhSelected.includes(x.name)).slice(0, 10);
    wdyhSuggestList = matches;
    wdyhSuggest.innerHTML = matches.length ?
        '<ul>' + matches.map((x, i) => `<li data-idx="${i}">${x.name} <span class="wdyh-suggest-count">(${x.count})</span></li>`).join('') + '</ul>' : '';
}

function renderWdyhMatches() {
    if (!wdyhSelected.length) {
        wdyhMatches.innerHTML = '<div class="wdyh-empty-state">Pick some ingredients to see matching recipes!</div>';
        return;
    }
    // Find recipes where every ingredient is in wdyhSelected
    const matches = RECIPES.filter(r => {
        if (!r.ingredients || !r.ingredients.length) return false;
        return r.ingredients.every(ing => wdyhSelected.includes(ing));
    });
    if (!matches.length) {
        wdyhMatches.innerHTML = '<div class="wdyh-empty-state">No recipes use only those ingredients. Try adding or removing some!</div>';
        return;
    }
    wdyhMatches.innerHTML = '<ul class="wdyh-match-list">' + matches.map(r =>
        `<li><a href="${r.url}">${r.title}</a> <span class="tag">${r.category}</span></li>`
    ).join('') + '</ul>';
}

wdyhInput.addEventListener('input', renderWdyhSuggest);
wdyhInput.addEventListener('keydown', function(e) {
    if (e.key === 'Enter' && wdyhSuggestList.length) {
        // Add first suggestion
        if (wdyhSelected.length < 10) {
            wdyhSelected.push(wdyhSuggestList[0].name);
            wdyhInput.value = '';
            renderWdyhChips();
            renderWdyhSuggest();
            renderWdyhMatches();
        }
        e.preventDefault();
    }
});
wdyhSuggest.addEventListener('click', function(e) {
    const li = e.target.closest('li[data-idx]');
    if (!li) return;
    const idx = +li.getAttribute('data-idx');
    if (wdyhSelected.length < 10) {
        wdyhSelected.push(wdyhSuggestList[idx].name);
        wdyhInput.value = '';
        renderWdyhChips();
        renderWdyhSuggest();
        renderWdyhMatches();
    }
});
    }
    const btn = e.target.closest('button[data-idx]');
    if (!btn) return;
    const idx = +btn.getAttribute('data-idx');
    wdyhSelected.splice(idx, 1);
    renderWdyhChips();
    renderWdyhSuggest();
    renderWdyhMatches();
});

// Initial render
setTimeout(() => {
    renderWdyhChips();
    renderWdyhSuggest();
    renderWdyhMatches();
}, 400);

// --- Existing search logic ---
function render(items){
    if(!items.length){ list.innerHTML='<li class="empty">No matches.</li>'; return;}
    list.innerHTML = items.slice(0,200).map(r=>{
        const sub = r.sub ? ' › '+r.sub : '';
        const newBadge = r.new ? ' <span class="tag new">NEW</span>' : '';
        return `<li><a href="${r.url}">${r.title}</a> <span class="tag ${r.type}">${r.type}</span>${newBadge}<div class="meta">${r.category}${sub}</div></li>`;
    }).join('');
}
q.addEventListener('input', () => {
    const term = q.value.trim().toLowerCase();
    if(!term){ results.classList.remove('active'); browse.style.display=''; return;}
    const matches = RECIPES.filter(r =>
        r.title.toLowerCase().includes(term) ||
        r.category.toLowerCase().includes(term) ||
        (r.sub||'').toLowerCase().includes(term)
    );
    render(matches);
'''
    html = '''<!doctype html>
    <html lang='en'><head>
    <meta charset='utf-8'>
    <meta name='viewport' content='width=device-width,initial-scale=1'>
    <title>Recipes</title>
    <link rel='icon' href="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><text y='80' font-size='80'>&#127860;</text></svg>">
    <style>{BASE_CSS}</style>
    </head><body>
    <header>
        <h1><a href='./'>&#127860; Recipes</a></h1>
        <div class='search'><input id='q' type='search' placeholder='Search {total} recipes...' autocomplete='off'></div>
    </header>
    <main class='container'>
        <!-- What Do You Have Panel -->
        <section class='wdyh-panel' id='wdyh-panel'>
            <h2 class='wdyh-title'>What do you have?</h2>
            <div class='wdyh-desc'>Pick up to 10 ingredients you have on hand. We\'ll show you every recipe you can make!</div>
            <div class='wdyh-input-row'>
                <input id='wdyh-input' class='wdyh-input' type='text' placeholder='Type an ingredient...' autocomplete='off' spellcheck='false'>
                <div id='wdyh-suggest' class='wdyh-suggest'></div>
            </div>
            <div id='wdyh-chips' class='wdyh-chips'></div>
            <div id='wdyh-matches' class='wdyh-matches'></div>
        </section>
        {new_banner}
        <div id='results' class='search-results'><ul id='results-list'></ul></div>
        <div id='browse'>
            <div class='cats'>{cat_cards}</div>
            {sections}
        </div>
    </main>
    <footer>Built from OneDrive/Recipes • {total} recipes</footer>
    <script>
    {js}
    </script>
    <script>{viewed_new_js}</script>
    </body></html>
    '''.format(
        BASE_CSS=BASE_CSS,
        total=total,
        new_banner=new_banner,
        cat_cards="".join(cat_cards),
        sections="".join(sections),
        js=esc(js_block),
        viewed_new_js=VIEWED_NEW_JS
    )
    return html

def _recipe_li(r: dict) -> str:
    t = r["type"]
    new_badge = ' <span class="tag new">NEW</span>' if r.get("new") else ''
    return (
        f'<li><a href="{escape(r["url"])}"><span class="recipe-name">{escape(r["title"])}</span>'
        f'<span class="tag {t}">{t}</span>{new_badge}'
        f'<span class="rating-card" data-rating-card data-rating-url="{escape(r["url"])}">Not rated</span></a></li>'
    )


def render_new_page(recipes: list[dict], new_count: int) -> str:
    """Build a dedicated page listing every recipe currently flagged NEW."""
    by_cat: dict[str, list[dict]] = {}
    for r in recipes:
        if r.get("new"):
            by_cat.setdefault(r["category"], []).append(r)
    sections = []
    for cat in sorted(by_cat.keys(), key=sort_text):
        icon = ICONS.get(cat, "\U0001F4C4")
        items = "\n".join(_recipe_li(r) for r in sorted(by_cat[cat], key=lambda x: (sort_text(x["title"]), x["url"])))
        sections.append(
            f'<section><h2 class="cat-title">{icon} {escape(cat)}</h2>'
            f'<ul class="recipes">{items}</ul></section>'
        )
    plural = "" if new_count == 1 else "s"
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>New Recipes \u2022 Recipes</title>
<script src="assets/appearance.js"></script>
<link rel="icon" href="favicon.svg">
<link rel="stylesheet" href="assets/site.css">
<script src="assets/site.js" defer></script>
<script src="assets/ratings.js" defer></script>
</head><body class="new-page">
<a class="skip-link" href="#main-content">Skip to new recipes</a>
<header class="site-header"><div class="header-inner header-simple">
  <a class="brand" href="index.html"><span class="brand-mark" aria-hidden="true">\U0001F374</span><span>Family Recipes</span></a>
  <div class="header-actions">
    <a class="icon-btn" href="index.html" aria-label="All recipes" title="All recipes">\u2302</a>
    {APPEARANCE_CONTROLS}
  </div>
</div></header>
<main class="container" id="main-content">
  <div class="crumbs"><a href="index.html">Recipes</a> \u203A <span class="tag new">NEW</span></div>
  <h1 class="page-title">{new_count} New Recipe{plural}</h1>
  <p class="new-page-intro">Open any recipe and its NEW badge disappears for you. This browser remembers what you have viewed.</p>
  <div class="new-page-actions"><button type="button" class="mark-all-read-btn" data-mark-all-read title="Mark all new recipes as read"><span class="check">\u2713</span> Mark all as read</button></div>
  {"".join(sections)}
</main>
<footer class="site-footer"><a href="index.html">\u2190 Back to all recipes</a></footer>
<script>""" + VIEWED_NEW_JS + """</script>
</body></html>
"""


def render_recipe_page(title: str, category: str, sub: str, body: str, url: str = "", shopping: str = "") -> str:
    from recipe_notes import dish_note
    from recipe_presentation import collapsible_cooking_body

    about = dish_note(title, body)
    body = collapsible_cooking_body(body)
    # Compute path back to root from /recipes/<cat>[/<sub>]/file.html
    depth = len(Path(url).parts) - 1 if url else 2 + (1 if sub else 0)
    root = "../" * depth
    crumbs = f'<a href="{root}index.html">Recipes</a> › <a href="{root}index.html#cat-{slugify(category)}">{escape(category)}</a>'
    if sub:
        crumbs += f' › {escape(sub)}'
    family = PRESENTATION_REVIEWS.get(url, {}).get("family", FAMILIES[category])
    if "Reference, not a standalone recipe" in body:
        family = "reference"
    family_label = FAMILY_LABELS[family]
    category_label = "" if sort_text(family_label) == sort_text(category) else category
    category_label += (" / " + sub) if sub else ""
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{escape(title)} • Recipes</title>
<script src="{root}assets/appearance.js"></script>
<link rel="icon" href="{root}favicon.svg">
<link rel="stylesheet" href="{root}assets/site.css">
<script src="{root}assets/site.js" defer></script>
<script src="{root}assets/ratings.js" defer></script>
<script src="{root}assets/recipe.js" defer></script>
</head><body class="recipe-page" data-food-family="{family}" data-recipe-title="{escape(title)}" data-recipe-category="{escape(category)}" data-root="{root}">
<a class="skip-link" href="#main-content">Skip to recipe</a>
<header class="site-header"><div class="header-inner header-simple">
  <a class="brand" href="{root}index.html"><span class="brand-mark" aria-hidden="true">🍴</span><span>Family Recipes</span></a>
  <div class="header-actions">
    <a class="icon-btn" href="{root}index.html" aria-label="All recipes" title="All recipes">⌂</a>
    {APPEARANCE_CONTROLS}
  </div>
</div></header>
<main class="container" id="main-content">
  <div class="crumbs">{crumbs}</div>
  <div class="recipe-title-row"><h1 class="page-title">{escape(title)}</h1></div>
  <p class="food-family-label">{escape(family_label)}{(' <span aria-hidden="true">&middot;</span> ' + escape(category_label)) if category_label else ''}</p>
  <section class="recipe-rating" data-rating-editor data-rating-url="{escape(url)}" aria-labelledby="rating-heading">
    <h2 id="rating-heading">Your rating</h2>
    <fieldset class="rating-stars">
      <legend>Rate this recipe from 1 to 5 stars</legend>
      {''.join(f'<label><input type="radio" name="recipe-rating" value="{n}"><span class="star" aria-hidden="true">☆</span><span class="sr-only">{n} star{"s" if n != 1 else ""}</span></label>' for n in range(1, 6))}
    </fieldset>
    <button class="action-btn" type="button" data-rating-clear>Clear rating</button>
    <p class="rating-message" role="status" aria-live="polite" data-rating-status></p>
    <p class="rating-note">Saved in this browser on this device. Clearing browser data can remove ratings. <a href="{root}index.html#rating-backup">Back up or restore ratings</a>.</p>
  </section>
  <div class="recipe-toolbar" aria-label="Recipe tools">
    <button class="action-btn" type="button" data-favorite data-title="{escape(title)}" data-category="{escape(category)}" aria-pressed="false"><span data-favorite-icon aria-hidden="true">♡</span><span class="button-label" data-favorite-label>Save</span></button>
    <button class="action-btn" type="button" data-cook-mode aria-pressed="false"><span aria-hidden="true">◉</span><span class="button-label">Cook mode</span></button>
    <button class="action-btn" type="button" data-share><span aria-hidden="true">↗</span><span class="button-label">Share</span></button>
    <button class="action-btn" type="button" data-print><span aria-hidden="true">▣</span><span class="button-label">Print</span></button>
    <button class="action-btn" type="button" data-text-size aria-label="Change text size" title="Change text size">A+</button>
    <div class="progress-wrap"><span data-progress-label>Ready</span><div class="progress-track" aria-hidden="true"><div class="progress-bar" data-progress-bar></div></div><button class="icon-btn" type="button" data-reset-progress aria-label="Reset checklist" title="Reset checklist">↺</button></div>
  </div>
  <div class="cook-mode-banner" role="status">Cook mode is on: larger text and screen wake lock when supported.</div>
  <article class="recipe-content">{body}</article>
{shopping}
{about}
  <section class="related" data-related hidden><h2>More from {escape(category)}</h2><div class="related-grid" data-related-grid></div></section>
</main>
<button class="back-to-top" type="button" data-back-to-top aria-label="Back to top" title="Back to top">↑</button>
<footer class="site-footer"><a href="{root}index.html">← Back to all recipes</a></footer>
</body></html>
"""


if __name__ == "__main__":
    main()
