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

**What a theme does not do.** There is no `hook` title and no product overlay on its pages or end card. The caption's
style, anchor and reveal do not apply. Video, funk2 and grid shots render as usual. Words are drawn exactly as approved:
no automatic capitals. A line too long for the page is a `validate` error.

**Cropping.** `soft` (its arched window) and `drive` (full bleed) trim the photo's edges to fill their shape; the other
themes show it whole, `proof` included, so a before and after are compared entire.
