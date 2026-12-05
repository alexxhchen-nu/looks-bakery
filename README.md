<p align="center">
  <img src="./assets/readme/hero.svg" width="100%" alt="looks-bakery: bake image prompts from reusable look blocks. A bento grid of type, style, palette and reference blocks feeds one prompt.">
</p>

<p align="center">
  <b>English</b> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.es.md">Español</a>
</p>

# looks-bakery

An agent skill that stores an image *look* as reusable blocks and bakes it into an image-generation prompt on demand. Swap the palette, the subject or the headline without rewriting anything, and every change to your library goes through a checked, reversible gate.

## The problem

When you find a look you like, the prompt that reproduces it is one long paragraph. Changing a single thing (a color, the subject, the text) means rewriting it by hand, and the look drifts a little each time.

## How it works

Think of a bakery.

| Bakery | looks-bakery | Where it lives |
| --- | --- | --- |
| Ingredients | **styles** (texture, light, clarity) and **palettes** (named color sets) | `assets/pack/src/styles`, `palettes` |
| Recipes | **types**: the ordered sentences that make up a prompt (poster, portrait) | `assets/pack/src/types` |
| A finished item | **references**: one saved look, with its own values and image | your library |
| Baking | **render**: fill the recipe with the ingredients | `scripts/render.py` |

The formula is small:

```text
prompt = the type's fragments, in order
         each {{slot}} is filled from: style  <  palette  <  reference
```

A type is just a YAML file, so a new category (product shot, UI screen, icon set) is a new file, not new engine code.

## Example

```bash
python scripts/render.py example-poster
python scripts/render.py example-poster --palette teal-pink
```

The first sentences of each result (prompt text is written in Chinese today, because the fragments in `types/*.yml` are Chinese; add a type with fragments in another language to render in that language):

```text
… 上方约 45% 是几乎空白的粉蓝色渐变背景（#7FA6D9），向下过渡为中部的淡奶油黄（#F2E6B0），再过渡到底部的蜜桃色（#F2B38F）…
… 上方约 45% 是几乎空白的青绿色渐变背景（#6CD3BF），向下过渡为中部的淡黄绿色（#D4EBA6），再过渡到底部的粉色（#F4A0AE）…
```

Only the palette changed. Its colors replace the old ones everywhere they appear (background, headline, subject); the layout, the subject and the wording stay the same.

## Install

```bash
npx skills add alexxhchen-nu/looks-bakery -g -y
```

Requires Python 3.10 or newer. The runtime uses only the standard library. Rebuilding the pack from its YAML sources needs PyYAML, at build time only.

## Usage

| You want to | Run |
| --- | --- |
| List references | `python scripts/render.py --list` |
| Render one, optionally with another palette or style | `python scripts/render.py <id> [--palette NAME] [--style NAME]` |
| See which fields a type needs | `python scripts/describe.py <type> --style <style>` |
| Save, replace or delete a reference or palette | `python scripts/plan.py create / validate / apply` |
| Check the pack, your library and the golden outputs | `python scripts/validate.py --golden` |

## Safe writes

Only `scripts/plan.py` writes to your library.

1. **create**: turn a request into a plan. Nothing is written.
2. **validate**: dry run. It simulates the finished library, shows what will change, and prints a plan digest.
3. **apply**: runs only with the digest you approved. If the plan changed after approval, it refuses.

Invalid plans write nothing. Overwritten or deleted items move to `.trash/` instead of disappearing. Progress is recorded in a separate run-state file, so an interrupted run resumes without repeating finished steps.

The digest proves that the plan being executed is the plan that was approved. It cannot prove that a human approved it; the skill instructs the agent to ask you first.

## Configuration and privacy

Your own data lives outside this repository, under `~/looks-bakery/` (set `LOOKS_BAKERY_HOME` to move it): `library/` holds your saved references, palettes and images (move only that with `LOOKS_BAKERY_LIBRARY`), and `projects/` is where per-task folders go (`LOOKS_BAKERY_PROJECTS`). Images are copied there; they are never uploaded. A library item with the same name overrides the one in the pack.

## What it does not do

- It does not generate images.
- It does not analyze images. Run your own image-to-prompt analysis and hand the result to the skill to save.

## Status

| | |
| --- | --- |
| Tests | 60 pass (render, validation, gated writes, resume) |
| Verified on | Windows 11, Python 3.12 |
| Other platforms | not verified |
| Trigger and effectiveness evals | written in `evals/`, not yet run with an isolated executor |
| Types | `poster` (headline above a half-length subject) and `portrait`; the portrait example is synthetic |

## Repository layout

```text
SKILL.md              how an agent uses it
scripts/              render, describe, validate, plan, build
assets/pack/src/      YAML sources: blocks, types, styles, palettes, examples
assets/pack/dist/     built pack.json (what the runtime reads)
evals/                trigger cases, effectiveness cases, golden outputs
tests/                regression tests
```

## Extending

Nothing in the engine knows about posters, palettes or fonts. Everything that varies is registered as data:

| To add | Do this |
| --- | --- |
| A new category (product shot, UI screen, icon set) | add one file to `assets/pack/src/types/` |
| A new kind of part (for example fonts) | add a few lines to `assets/pack/src/kinds.yml` and a folder with the same name |
| A style, a palette or a reference | add a file, or add it to your library with `plan.py` |

A registered kind gets its `--<ref_key>` option in `render.py` and an `add_<ref_key>` action in `plan.py` automatically.

## Development

```bash
python -m unittest discover tests        # all tests
python scripts/build.py                  # rebuild pack.json after editing YAML
python scripts/build.py --check          # fail if pack.json is stale
```

Quote ratios, percentages and sizes in YAML (`"1:2.00"`), otherwise they parse as numbers; the validator rejects that. With mise: `mise run test`, `mise run check`.

## License

[MIT](LICENSE)
