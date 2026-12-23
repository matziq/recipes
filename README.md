# Recipes

A static site for browsing my family recipe collection. Built from `d:\OneDrive\Recipes`.

🌐 **Live site:** <https://matziq.github.io/recipes/>

## Categories

22 published categories, 420 entries (including 5 explicitly incomplete recipes and
9 intentional reference pages). Baby Food source files and reviews are retained but
excluded from the public build, including search and ingredient matching. Actual recipes have standard Ingredients and
Instructions sections with ingredient and cooking-step checklists. Reviewed scan recipes include
searchable ingredient facts and concise methods; unresolved source gaps remain
disclosed rather than guessed. Protected cookbook and breadmaker collections
are reference summaries, not reproduced collections.

## Build

```powershell
python build.py
```

Dependencies are listed in `requirements.txt`.

```powershell
python -m unittest discover -p "_test_*.py" -v
```

## Recipe presentation and saved progress

`recipe_structure_review.json` binds reviewed presentation changes to source
SHA-256 fingerprints and the converter's original HTML. `recipe_structure.py`
turns reviewed paragraph, line-break, and layout-table ingredients into semantic
lists; scan transcriptions live in that same manifest. The build stops explicitly
when a reviewed source or converter body changes. Update the review deliberately;
do not infer amounts or methods from recipe names.

Existing list items retain their original progress slots. Newly added ingredient
and instruction items use subsequent slots even when displayed earlier, preserving
the existing URL-based saved-progress keys. Citation links remain usable without
toggling checklist items. Tests inventory every indexed page, verify legacy item
fingerprints and progress-slot uniqueness, and exercise keyboard/link behavior.

`recipe_presentation_review.json` records content-reviewed browse-category corrections
with rationales, food-family exceptions, and the few ingredient facts originally
misformatted as headings or embedded in methods. `recipe_presentation.py` gives all
cooking items explicit semantics, keeps non-cooking notes/references out of checklists,
and produces static, grouped shopping lists below the recipe. Shopping lists copy
ingredient facts without aggregating quantities, combining alternate sizes/formulas,
or sharing cooking-progress state. Missing amounts/methods remain disclosed; six
ingredient-only sources intentionally have no invented step checklist.

Published recipe URLs stay unchanged even when their browse category changes;
navigation/asset paths are based on the URL, not the category label. Category,
subcategory, and title sorting use accent/punctuation-normalized alphabetical keys,
with the same title comparison in client-side search. Broad food-family backgrounds
have visible text labels, light/dark palettes, mobile layouts, and neutral print styles.
Saved progress retains inactive legacy slots as well as active cooking slots.

Browse cards, category headings, and subcategory headings use matching color accents
alongside their names. “What do you have?” groups canonical ingredient names
extracted from the actual recipes into filterable checkboxes, with an Other group
for names that cannot be classified. Source variants such as egg white, egg yolk,
fried egg, and hard-boiled egg map to the basic egg option; alternatives match
either option and combined ingredients require every component. Recipe ingredient
lines remain unchanged. The index may be incomplete; consult the recipe before
cooking. Selections are temporary.

Known source clippings are mapped only when the recipe context identifies them:
the pudding's `mil` is milk, the fajita source's `red` is bell pepper, `PAM` is
cooking spray, and the Grissini source identifies Italian seasoning. Quantity
fragments and the cinnamon-roll `Filling` heading are not pantry ingredients.
Unspecified flavoring stays unspecified rather than being guessed.

The source's “well beaten” egg wording describes preparation, and the soft
pretzel source specifies an egg yolk with a tablespoon of water for its wash;
both map to egg. “Smallish egg” is a size description. Mom's Dressing is an
explicitly incomplete transcription that says only “Beaten egg; quantity
unspecified”; no amount is inferred or added.

Recipe ratings are saved in this browser on this device, separately from checklist
progress. They are not synced automatically and can be lost when browser data is
cleared. Use the home page's Export ratings control to download a JSON backup;
Import ratings merges a backup and replaces ratings for matching recipe URLs.
Backups do not contain checklist or favorite data. The site validates imports
and reports storage errors rather than claiming a failed save succeeded.

The Appearance menu offers eight palettes (Autumn, Winter, Spring, Summer, Ocean,
Lavender, Terracotta and Forest), each with an independent light/dark mode and
animation preference saved in this browser. Preferences are applied before the
stylesheet loads; the existing `scoutTheme=light|dark` query overrides saved mode
for that page without changing it. The original theme storage key is retained.
Decorations are removed when off and never run when the system requests reduced
motion; new users with reduced motion start with animations off. They are hidden
when printing and do not intercept clicks. Food-family labels and subtle accents
remain visible on recipe pages.

Each light palette uses darker tinted controls and cards against a lighter
background of the same hue. The old title bar is gone; page controls still
include navigation and Appearance. Use **Full screen** to expand the current
page in a supported browser, and **Exit full screen** or Escape to leave it.

The theme Surprise button chooses a different palette. From a regular palette it
chooses the hidden Burger Arcade option with exactly 5% probability; otherwise
it picks uniformly among the other seven regular palettes. When already in the
bonus theme it chooses among the eight regular palettes, so the button always
changes the appearance. Burger Arcade appears in the picker after discovery for
the current page (and while it remains the saved theme), and is an unofficial
original pixel-art homage, not affiliated with BurgerTime. It uses no game assets
or audio. The separate recipe Surprise button is unchanged.

Native keyboard-accessible disclosures keep Shopping list and About this dish /
Did you know? below the recipe and closed by default, with Ingredients and Instructions independently
open by default, including interleaved components. Cook mode opens cooking sections.
Printing opens all meaningful disclosures and restores their screen states afterward.
Images start as small aspect-ratio-preserving previews; click, Enter or Space toggles
full-width viewing and back, with an accessible expanded-state label.

`recipe_notes.py` supplies independently worded, cited history or did-you-know
paragraphs for all 410 published food preparations. Facts describe an identified dish family
or an ingredient actually present, not invented origins for individual family recipes.
Related variants may share context. The play-dough preparation instead has an
explicitly nonfood craft note grounded in its source; the nine published reference pages do
not receive invented dish histories. Missing fact coverage stops the build.
The inventory tests cover all 420 published entries, exact shopping-list fact coverage and
alternative grouping, 38 reviewed category corrections, and every published
legacy item fingerprint and storage slot.

The six breadmaker exceptions, first-tastes ideas, quick dinner ideas, healthy
snack ideas, and the supplied full cookbook are explicitly identified as reference
material, not standalone recipes. They have section explanations instead of invented
ingredient checklists or cooking instructions.

## More Recipes reconciliation

`more_recipes_review.json` records the recursive review of
`D:\OneDrive\Recipes\More Recipes`: 170 files, with 31 complete missing recipes
or materially different variants added, 128 represented files (including the
back of an incomplete card combined with its front), 5 explicitly incomplete
recipe entries, and 6 breadmaker reference tables represented by exception suggestion pages
(the protected tables and images remain excluded). Original files are not modified.
Alternate titles and photographed duplicates point to existing recipe URLs.
Incomplete entries have `(Incomplete)` in their indexed titles and a prominent
warning listing exactly what is missing before their factual content. Swig Sugar
Cookies' missing oil unit was recovered from the unequivocally identified
Mel's Kitchen Cafe original, with the supplied avocado-oil variant retained.
Mom's Dressing combines both cards. Basic Berliner uses only ingredient facts
and a short summary, not cookbook images or protected prose. Protected
cookbook/reference collections are not reproduced.

All 11 remaining exceptions have a visually separate **Suggested completion** section.
Each names and links an independent source, gives evidence/rating information where
verified, explains differences and confidence, and distinguishes an optional adaptation
from a recovered original. Suggestions do not overwrite source facts or change the
incomplete classification. Reference titles end in `(Exception)` and retain warnings;
their pages summarize the subject without copying manual tables or images. No
substitute is advertised as a tested completion of the original. Suggested ingredient
quantities are excluded from original-recipe ingredient indexing. Mom's Dressing
retains its 165 F food-safety requirement.

The nine distinct complete substitute/comparison recipes and standalone imported
recipes are stored in `imported_recipes.json` and generated with the same reviewed recipe renderer.
Every exception's primary substitute link stays within this collection; external
links remain as author/source citations. Shared sources are imported once, and
materially different formulas are not conflated with existing family recipes.
Ingredient facts and cooking details are retained with independently worded
directions; no protected prose or photos are imported. Complete substitutes are
not untested hybrid completions of the original. Bread-machine size alternatives
are labeled as separate batches, and machine-specific cycle/capacity limitations
remain explicit. The manufacturer finger-gelatin page supplies an actual complete
recipe with envelope weights, not a guessed tablespoon conversion.

New URL imports detect the Recipe JSON-LD image and fall back to page image
metadata. They embed it only when the user has verified republication rights;
failed downloads or decoding stop the import instead of silently omitting an
available image. Reviewed JSON imports may include a local
`assets/recipe-images/` file with its HTTPS source and verified reuse-rights
statement. Attribution alone does not grant permission to reproduce a photo.

The build excludes that folder from automatic discovery and publishes only its
reviewed `added` entries and explicitly labeled factual `incomplete` entries
or `reference` exception suggestions with a URL in the existing categories. Single-recipe clippings with
adapted directions use `body_html`; personal scans retain their original content
and attribution. Every reviewed source has a SHA-256 fingerprint. A changed
source or inventory stops the build before it replaces generated output; review
the change and update the manifest deliberately rather than guessing missing
quantities or automatically importing a collection.
