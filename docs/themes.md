## Video themes

A theme draws each still or colour shot as a designed page (ground, photo, ornaments, type) in place of a full-bleed
picture with a boxed caption, with a matching end card and its own songs.

| theme | made for |
|---|---|
| `elegant` | something fine, quiet or personal: jewellery, a wedding, fine dining |
| `warm` | food and drink: cafés, bakeries, restaurants, home cooking |
| `soft` | hair, nails, beauty, spa, massage and skincare |
| `listing` | property, rentals, used cars: things listed with facts and a price |
| `drive` | gyms, sport, fitness classes, coaching and training |
| `playful` | pets, toys, parties, classes and treats for children |
| `proof` | before and after: cleaning, gardens, detailing, renovation |
| `menu` | a price list: menu, treatments, classes and what each costs |
| `event` | an invitation: opening, class, workshop, sale, with date, time and place |
| `cover` | a magazine cover: fashion, portraits, a new product or a feature story |
| `collage` | several photos a page: portfolio, a week's work, a collection |

**From a project.** `funkbox project auto <name> --theme warm`, or `project_auto_reel(project, theme="warm")`. With no
track in the project's `music/`, the theme's own score is copied to the project's `theme/` folder and used.

**By hand.** Add `"theme": "warm"` to a reel. `"theme_tone"` (0, 1 or 2) picks one of its three colour sets.

- A shot's `caption.copy_id` is its title. A price at the end of the line, set off by a space (`Sourdough loaf ₪28`),
  is drawn on its own row.
- The end card takes `"copy": {"headline": ..., "sub": ..., "url": ...}`; only `headline` is required.
- A `proof` image shot may add the earlier picture and the two words that label the pair. All words are copy ids:

```json
{"source": {"image": "after.jpg"}, "theme_tag": "after_word",
 "theme_before": {"image": "before.jpg", "tag": "before_word"}}
```

`auto_reel` does not pair pictures for you: set `theme_before` in the reel file.

- A `menu` shot takes up to six rows and an `event` shot up to three (date, time, place), each a copy id. A row ending
  in a price (`Coffee ₪12`) has it set at the far side.
- A `cover` image shot may carry a masthead (`theme_tag`). A `collage` image shot takes up to three more photos.

```json
{"source": {"color": "#000000"}, "caption": {"copy_id": "heading"}, "theme_items": ["loaf", "coffee"]}
{"source": {"image": "a.jpg"}, "theme_images": ["b.jpg", "c.jpg"], "caption": {"copy_id": "this_week"}}
```

`auto_reel` fills neither rows nor extra photos: add them in the reel file.

**Shapes.** A themed reel can be any shape from 9:16 to 16:9 (`settings` size or `formats`). Each shape is laid out
for itself: tall and square pages put the photo over the words, wide ones beside them.

**Still pictures.** `funkbox reel pictures X.reel.json` (or `--project <name>`, or the `reel_pictures` tool) writes a
PNG of every themed shot and the end card as a story, a 4:5 portrait, a square and a landscape. `--sizes square,1200x1500`
picks your own. Words are the approved lines, as in the video.

**Shapes.** A themed reel can be any shape from 9:16 to 16:9 (`settings` size or `formats`). Each shape is laid out
for itself: tall and square pages put the photo over the words, wide ones beside them.

**Still pictures.** `funkbox reel pictures X.reel.json` (or `--project <name>`, or the `reel_pictures` tool) writes a
PNG of every themed shot and the end card as a story, a 4:5 portrait, a square and a landscape. `--sizes square,1200x1500`
picks your own. Words are the approved lines, as in the video.

**Choosing a theme.** `funkbox reel pictures X.reel.json --themes all` (or `--themes menu,event,cover`; the `themes`
argument of `reel_pictures`) draws the reel's first still or colour shot that has a caption in every theme, on one
labelled sheet, `themes.png`. The reel needs no `"theme"` yet. `--sizes square` shows another shape. Rows, tags and
further photos appear only in the themes that have a place for them, and a theme that cannot draw the page is left off
and named.

**What a theme does not do.** There is no `hook` title and no product overlay on its pages or end card. The caption's
style, anchor and reveal do not apply. Video, funk2 and grid shots render as usual. Words are drawn exactly as approved:
no automatic capitals. A line too long for the page is a `validate` error.

**Cropping.** `soft`, `drive`, `menu`, `event`, `cover` and `collage` trim photos to fill their shape. `listing`
shows them whole. So do `elegant`, `warm`, `playful` and `proof` on square and wide pages; on a tall page they trim the
sides of a wide photo so that it stands larger, keeping at least 65% of its width and the part with the most colourful detail. A
`proof` before and after is never trimmed, so the two are compared entire.

## Own colours and font

A reel may give its theme other colours and another face:

```json
{"theme": "menu", "theme_style": {"background": "#14213d", "ink": "#ffffff", "accent": "#ffd400", "font": "rounded"}}
```

Every key is optional. `ink` is the colour of the words. `font` is one of `serif`, `sans`, `rounded`, `friendly`,
`condensed` or `modern`.

A colour keeps its hue and is made lighter or darker only as far as it must be to read where it lands. When only a
background is given, the words turn light or dark to suit it. An `ink` and a `background` given together that cannot be
read one on the other are refused, with the reason. A few surfaces are the theme's own whatever the background: an
`event` ticket stays white, and a `cover` photo keeps its dark shade.

## An app's own themes

An app that embeds the engine can add a theme, or put its own in the place of one by giving it the same name. Set
`FUNK_THEMES_MODULE` to a module on the engine's path that does so when imported:

```python
from funkbox.reel import themes

themes.register(themes.Theme("warm", my_page, my_closing, songs=("warm-bossa",), description="our own warm look"))
```

`my_page` and `my_closing` take a `themes.Page`; its `colours()` applies the reel's `theme_style`, and every line drawn
must be reported with `wrote()` so that the text audit sees it. The variable is the operator's setting: never fill it
from a visitor's input.
