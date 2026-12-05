# Layout: research and decisions

Logged 2026-12-05. Nothing here is implemented yet. Tracks issues #6 and the ones linked below.

## Scope

Layout must work for any image type, not only posters: portraits, product shots, UI screens, icon sets, character sheets, infographics. A layout is "where things go in the frame", so the design must not assume headline-plus-subject.

## What existing tools do

| Source | How layout is stored | Takeaway |
|---|---|---|
| [Polotno template variables](https://polotno.com/docs/dynamic-template-variables), Canva Autofill, Figma Buzz | Fixed template with named slots (`{{name}}`), filled per record | Layout, content and brand are separate. Slot registry with `required`, `default`, `label`. Validation: missing required, type mismatch, unknown key. Fields can be listed from the template. looks-bakery already has slots, required checks and `describe.py`. |
| [FLUX 3 layout prompts](https://docs.bfl.ml/guides/prompting_layout) | Caption plus array of elements `{id, bbox, desc}` | Describe position in words as well as boxes. Boxes guide, they do not clip. Choose aspect ratio before boxes. Grid units are relative per axis. |
| [Ideogram JSON prompting](https://docs.ideogram.ai/prompting/json-prompting) | `high_level_description`, `style_description`, `compositional_deconstruction` (background + elements) | `bbox` is `[y_min, x_min, y_max, x_max]` on a 0-1000 grid. Each text block is its own element. Most important elements first (long prompts lose the tail). Use JSON for posters and fixed palettes, plain language for exploration. |
| [VigoZhao/AI-Visual-Prompt-Cookbook](https://github.com/VigoZhao/AI-Visual-Prompt-Cookbook) | `style.json` with `prompt_template` + `{VARS}`, `style_fidelity_anchors`, do/avoid, negative prompt, example values | Aspect-ratio-specific layout rules written into the template text. Text-only tools get a separate plain-text prompt. |
| yujianwudi/ai-image-prompts | Markdown folders per role/scene/lens/light/material | Same block idea as ours, no validation. |

## Decisions (proposed, not yet built)

1. A layout is data: a list of `regions`, each with `id`, `role` and a `bbox` on a 0-1000 grid (`[y_min, x_min, y_max, x_max]`). Roles are free strings per type (title, subject, product, screen, caption...), not a poster-only set.
2. Default render is words, so every model works. Optional export to bbox JSON for models that take it (belongs with the per-target output work).
3. Layouts declare which aspect ratios they support. An unsupported ratio is an error, not a silent stretch.
4. Start with option A (more layout types in `types/`). Add two real layouts taken from the user's own references, plus at least one non-poster layout to prove the design is general. Revisit option B (layout as its own part kind, like palette and style) after seeing how much A duplicates. `regions` data moves over unchanged.

## Open questions

- Which real layouts first? Needs the user's reference images.
- Bbox export now or later.
- Whether to mine Raindrop bookmarks for layout samples (needs a Raindrop connection, not set up).

## Issues

Created from this note: see the issue list labelled `layout`.

## Layout vs style (clarified 2026-12-05)

Layout (composition) = where things sit in the frame. Style = how it looks (medium, light, texture). Palette = colors. They are separate blocks, and the web agrees: composition and framing parameters set spatial layout and angle "without touching the visual genre". looks-bakery already has `style` and `palette` as parts; `layout` is the missing one.

## Option catalogue by image type

Collected with TinyFish search and web search, not yet reviewed against the user's own references.

| Image type | Layout options found |
|---|---|
| Any image | centered / symmetrical, rule of thirds, golden ratio, diagonal, leading lines, frame within frame, negative space, fill the frame, rule of odds, layers and depth, one-point perspective |
| Poster / graphic | Swiss modular or column grid (flush-left, asymmetric), centered stack, split (top/bottom or left/right), full-bleed, type-led, triptych or grid, billboard-style, multi-column |
| Product | hero shot (centered, largest), flat lay (3x3 method, hero on a gridline intersection), knolling (right angles, overhead), scene or seasonal set |
| UI / web hero | headline-led, image-led, split, search-led, announcement, product-picker (about seven base arrangements, sometimes stacked) |
| Portrait / film | headroom, lead room, look space, close crop with negative space |

Camera angle and shot size are a separate axis from layout; keep them out of the layout block.

## Candidate starters (to confirm with the user)

- Poster: centered stack; split two-panel
- Product: flat lay 3x3
- Portrait: rule of thirds with negative space
- UI: split hero

## Reuse first (2026-12-05)

Principle: seed from existing sources instead of writing vocabulary from scratch. Import once into our YAML, record `source` and license per item, keep runtime stdlib-only with no dependency on other skills. Check each license before copying.

| Need | Existing source | Notes |
|---|---|---|
| Style names and keywords | `ui-ux-pro-max` (installed): `data/styles.csv`, column "AI Prompt Keywords"; [awesome-gpt-image-2](https://github.com/freestylefly/awesome-gpt-image-2) (MIT, 530+ cases, 20+ templates, skill `gpt-image-2-style-library`, 4.3K installs); [VigoZhao cookbook](https://github.com/VigoZhao/AI-Visual-Prompt-Cookbook) (MIT, 344 `style.json`) | ui-ux-pro-max is web-UI oriented and its license is unchecked. |
| Palettes | `ui-ux-pro-max` `data/colors.csv` (product-type palettes); `color-palette-generator` skills | Their roles are UI roles (primary, accent, background); ours are image roles (top, mid, bottom, ink, subject). Needs a mapping, not a copy. |
| Layout / composition | skills `layout-composition` (several authors), `impeccable` layout/arrange (installed); Ideogram and FLUX docs for bbox format | Mostly web-UI layout. Photo/poster composition lists come from the web sources above. |
| Lighting and camera | portrait lighting patterns (Rembrandt, butterfly, loop, split, broad/short, rim, clamshell); ComfyUI-Prompt-Vault presets (camera gear, lighting, film stock, mood) | Camera and lighting are separate axes from layout. |
| Prompt structure | 5-part formula (subject, style, lighting, camera, mood); 8 layers (subject, style, composition, lighting, palette, mood, details, aspect ratio) | Matches our block approach. Check we cover mood and details. |
| Reverse prompting from a photo | `nuyoah-image-reverse-prompt`, `image-prompt-reverse`, `style-sampling` (installed) | Already planned as an isolated module. |
| Reference sources | Eagle, Raindrop | Deferred (#15). |

## Starters (confirmed list)

1. `wallpaper-clock-safe`: calm upper area, subject in the lower part. Existing poster becomes this. 9:16.
2. `centered-hero`: one subject centered with margin all around. 1:1 / 4:5. Not a poster.
3. `split-two-panel`: left/right or top/bottom. 16:9 cover, UI hero.

## What real repos and files do (2026-12-05, second pass)

Found with TinyFish search, then read in full.

| Source | What it shows | What we took |
|---|---|---|
| [OpenPresentation layouts](https://openpresentation.org/docs/reference/layout-templates) (open format, 38 built-in layouts) | A layout is one ordered list of named regions in reading order, with `direction` (row or column), relative `size` (2 and 1 = two thirds and one third), nested splits up to three levels, and per-region rules (what it accepts, anchor, bleed). Standard names: main, lead, aside, media, first, second, third. | Idea only, see issue "Describe layouts as nested splits": relative sizes can never overlap and are easy to write. We keep bbox as the stored form because it also covers a subject over a background. |
| [buzzalicious template engine](https://github.com/saragibby/buzzalicious/blob/main/docs/05-template-engine.md) | A template is slots + layout + metadata. One layout serves four ratios through scaled sizes. Safe areas are layered: platform default, then template, then per-ratio override. | Idea only, see issue "Safe areas as their own layer". Our wallpaper "calm top" is really a safe area for the lock-screen clock. |
| [GPT Image Hub: 132 split-screen templates](https://gptimagehub.com/library/tag/split-screen) | Common wording: how many panels, how they divide ("exactly 2 equal panels", "50/50", "left 60% / right 40%"), the divider ("thin vertical divider", "clean horizontal seam", "no borders or dividers"), the content of each panel, then the relation between panels ("same subject, same pose, same angle", before/after, photo vs illustration). Ratios are stated (3:4, 16:9, 9:16, 1:1). | The `split-two-panel` layout follows this order: divide, each panel, relation. |
| [naqibUVa/poster-design](https://github.com/naqibUVa/poster-design) | Editor where any block splits into rows or columns, each child with a ratio. | Same nested-split idea as OpenPresentation. |

## Done from this pass

- `split-two-panel` layout (left/right by default, top/bottom or 60/40 by overriding the regions). Ratios: 16:9, 3:2, 4:3, 1:1, 3:4, 9:16.
- Regions now also give plain-language positions (`place`: "画面左侧", "画面上半部分", "画面左上角") and area share (`area`).

## Personal and non-commercial picture types (2026-12-05)

| Kind | What the sources show |
|---|---|
| Character design sheet | Same character in several fixed views side by side: front, three-quarter, side, back; flat background, even light, no text. Prompt files exist in MengTo/Skills (`character-turnaround-sheet`), vargHQ/skills (`varg-character-design`) and several prompt libraries. |
| Comic or manga page | Panel grids: 6-panel (2x3, the common page), 9-panel (3x3, slow scenes), manga 3-row pages, rows of tall panels. A template site lists 23 layouts. |
| Landscape or scene | Three layers: foreground, middle ground, background; framing elements help when the subject is far away. |
| Framed art | Tarot-card style frames and album covers: a border or frame around a central image plus a title area. |

## Character sheet (built 2026-12-05)

Sources read in full, both MIT: [MengTo/Skills `character-turnaround-sheet`](https://github.com/MengTo/Skills/blob/main/agent-skills/game-development/character-turnaround-sheet/references/prompts.md) and [vargHQ/skills `varg-character-design`](https://github.com/vargHQ/skills/blob/main/varg-character-design/references/sheet-prompts.md). We learned the structure and wrote our own sentences.

What they agree on, and what `character-sheet` does with it:

| Common practice | In our type |
|---|---|
| 3 to 4 full-body views (front, three-quarter, side, back) side by side, same scale, one shared ground line, clear gaps | Four equal regions; wording says same scale, one ground line, gaps |
| Relaxed A-pose, arms about 30 degrees out, empty hands, feet slightly apart | Default `pose` wording (replaceable) |
| Flat light-grey background (white tends to overexpose), even soft light, no cast shadows, matte materials, no text | Style `soft-3d-character`; background taken from the palette's `bg` |
| "Same character in every panel: identical face, hair, body, outfit, proportions; do not redesign" | Default `consistency` wording |
| Each design detail names which side it sits on | Wardrobe slot; sides are in viewer coordinates |

Not built yet (other sheet kinds in the same sources): six-view model sheet with head close-ups, face-left/body-right split sheet, expression sheet, outfit sheet, prop sheet, labelled bible (text version for people, text-free twin for models). Logged in issue #30.

## What the Eagle library shows (2026-12-05)

About 1347 items. 469 are font files (35%), 867 are images (64%), 11 other. Only 128 of the 867 images carry tags, so this is a small, biased sample.

- Image tags read like descriptions of the look: editorial design 66, graphic design 63, poster design 46, illustration 41, typography 38, technical illustration 31, line illustration 30, editorial layout 26, grid layout 20, infographic 18, hand-drawn linework 17, vintage 16, minimalist design 16.
- Layout words already in use: editorial, grid, clean, magazine, dense, abstract, modular, portfolio.
- Fonts: 427 of 469 tagged, with technical tags (Simplified Chinese 202, Traditional Chinese 84, Noto, IBM Plex, Glow Sans, Chiron, Sarasa, HarmonyOS, handwritten English 27, bitmap 18).
- No tarot items.

What follows from it: a font part (issue linked in ROADMAP) and an editorial grid layout matter more for this library than comic or landscape layouts.
