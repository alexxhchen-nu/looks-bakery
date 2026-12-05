# Roadmap in plain words

Last updated 2026-12-05. Every item links to an issue with the details.

## What looks-bakery does

You describe an image look once (its colours, style, and where things sit). The tool saves it as a **reference**. Later you can swap the colours, the subject or the text, and it writes you a ready-to-paste prompt for an image generator. Saving to your library always goes through a check and a "yes" from you, and old versions go to a trash folder you can restore from.

## Words used here

| Word | Meaning |
|---|---|
| **Reference** | One saved look, for example "pastel wallpaper with a Buddha bust". |
| **Layout** | Where things sit in the picture: title here, subject there. |
| **Layout map** (regions) | The layout written as boxes on a 1000 x 1000 grid, so the tool can compute things like "the calm top part is 45%". |
| **Style** | How it looks: soft, matte, grainy, studio-clean. |
| **Palette** | The colour set. |
| **Picture shape** (ratio) | Width to height, like 9:16 for a phone screen or 1:1 for a square. |
| **Library** | Your saved references, colours and styles, kept outside this project. |
| **Trash** | Where old versions go when you replace or delete something. You can restore them. |

## What works today

- Save a reference, change its colours or subject, get the prompt. Layouts exist for a **phone wallpaper** (calm top, subject below), a **centered hero** (one subject in the middle, no text, for products, avatars and mascots) a **split two-panel** (two areas, side by side or top and bottom, for before/after and photo-vs-drawing) and a **character sheet** (the same character from the front, three-quarter, side and back, for keeping a character consistent).
- Each layout says which picture shapes it suits and refuses others.
- Restore anything from the trash through the same safe-save steps.
- Automatic checks run on Windows, Mac and Linux. All pass.

## Next up

| What | Issue |
|---|---|
| Pick more first layouts from your own reference images | #14 |
| More layouts later: product flat lay, portrait with empty space | #20 |
| Layouts for personal pictures: character sheet (done), comic page, landscape, framed art | #30 |
| Fonts as a swappable part (about 470 font files in your Eagle) | #31 |
| Editorial / magazine grid layout | #32 |

## Ideas, waiting on a decision or your input

| What | Issue |
|---|---|
| Make layout a swappable part, like colours | #16 |
| Output the box format that Ideogram and FLUX 3 understand | #13 |
| Reuse existing style and colour collections where they fit (only if they fit) | #18 |
| Lighting and camera as swappable parts | #25 |
| Describe layouts as nested splits (OpenPresentation-style) | #28 |
| Safe areas (for example the lock-screen clock zone) as their own layer | #29 |
| Check we cover "mood" and "details" | #24 |
| Pull sample images from Raindrop and Eagle (deferred on purpose) | #15 |

## Known gaps

| Gap | Issue |
|---|---|
| Prompts come out in Chinese only | #1 |
| The skill description is Chinese only | #2 |
| Only a first small check that the skill works | #3 |
| Traditional Chinese and Spanish READMEs need a native reader | #5 |
| Portrait type tested with a made-up example only | #7 |
| Safe-save cannot prove a human said yes | #9 |
| Two colour sets are guesses | #10 |
| Layout sentences are hand-written per layout | #21 |
| The "10% close enough" picture-shape limit is a guess | #22 |
| Your two saved references still use hand-typed percentages | #23 |
| Not tried by a person on Mac or Linux | #26 |
| Windows "file busy" fix unproven | #27 |
| One layout is still named "poster" | #6 |

## Our rule for using other people's work

We only copy from existing collections or skills when they genuinely fit. If something doesn't fit, we skip it, and if our own version is better we keep ours. Every copied item gets its source and licence recorded.
