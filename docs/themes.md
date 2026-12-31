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

**What a theme does not do.** It is 9:16 only (no `formats`), with no `hook` title and no product overlay on its pages
or end card. The caption's style, anchor and reveal do not apply. Video, funk2 and grid shots render as usual. Words
are drawn exactly as approved: no automatic capitals. A line too long for the page is a `validate` error.
