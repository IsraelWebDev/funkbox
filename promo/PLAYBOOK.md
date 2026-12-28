# Daily promo run

One short video a day about funkbox, made BY funkbox, tied to something real happening in AI video, posted to
YouTube Shorts and X after an independent review. Follow these steps in order. If anything fails twice, stop, post
nothing, and report why.

The code is in the funkbox checkout; the state is NOT. Each day's files, the post log and videos waiting to post
live in the state repo named by `$PROMO_STATE_REPO`, cloned at `$STATE` (see `promo/state.py`). Work in `$STATE/days/<YYYY-MM-DD>/` (UTC date), written `DAY` below. Never write promo state into
the funkbox checkout.

## 0. Setup (fresh session)
- Get a push-capable checkout of IsraelWebDev/funkbox (attach the repo with push access, then clone), `cd` into it.
  Also attach the state repo (`$PROMO_STATE_REPO`) with push access, then `eval "$(python promo/state.py env)"`
  (clones or pulls it, sets `STATE` and lets funkbox read and write the day folders) and `DAY=$STATE/days/<date>`.
- `bash promo/setup_runner.sh` and `export FUNK_GL_BACKEND=egl`. It installs the Python requirements and, if OpenGL
  cannot start, Mesa's EGL/GL libraries (software OpenGL renders fine, only slower), then checks OpenGL and ffmpeg
  and prints `setup: OK`. It is idempotent, so run it every time. If it fails twice, stop and report it: without
  OpenGL nothing renders and `measure.py` leaves M-machine out.
- Only on a day that will speak (see Voiceover in step 2): `bash promo/setup_runner.sh --voice` (adds espeak-ng,
  requirements-reel.txt, faster-whisper, the Kokoro voice, about 340 MB with hashes checked, and promo/hear.py's
  speech-to-text model). If it fails twice, make the day without a voiceover.
- If `promo/PAUSED` exists: report "paused" and stop.
- Read `promo/FACTS.md`, `promo/REVIEW.md` and the last 14 lines of `$STATE/posts.jsonl` (if it exists).
- Catch up first: `python promo/pending.py catchup`. It posts what earlier runs still owe (a reviewed video saved
  before a failed upload, or an X post whose Short is already up) through the same gates. If it changed the log,
  `python promo/state.py commit "catch up" posts.jsonl`. If it posted to YouTube today, today's
  slot is used: skip to step 7 and report the catch-up.

## Queue first
`python promo/enqueue.py take $DAY`. If it prints `took <item>`, the owner queued a finished promo: today's folder now
holds its video, copy, shot list, caption, brief and feedback. Skip steps 1 and 2 and do NOT change its video or
on-screen copy. Run `python promo/measure.py facts $DAY`, then `python promo/lint.py $DAY`: you may fix brief.json
and feedback.json fields lint names, and caption.json if the review asks; if lint names anything in the video
itself, stop, post nothing and report it. Then continue at step 3 (review) as usual. If it prints `queue empty`,
carry on with step 1.
An item may carry `owner_approval.json` (`enqueue.py add` takes it along; `--extra` adds other files such as the
posters behind its shots): the owner's sign-off on the specific content it names, for this item only. Never write
or edit one yourself; only the owner gives it. The reviewer uses it for check 7 and nothing else (REVIEW.md).

## 1. Pick today's idea (15 minutes, not more)
The point is a promo a follower of the account has NOT seen yet. Gather candidates from four places, then choose.
- **Owner seeds first:** `python promo/seeds.py next`. A seed is something the owner saw (on X, say) that the web
  search cannot see, with links. If it prints one, it is a candidate trend (`"origin": "owner-seed"`, `"seed": <id>`);
  once you ride it, `python promo/seeds.py use <id> $DAY` and include `seeds.jsonl` in the state commit.
- **What's new in AI video and AI-made content** (last 7 days; an event can be older than 48 hours and still be
  the thing people are talking about): 3-5 web searches. Look for EVENTS (model releases, tools, creator workflows,
  ad and marketing trends, open-source and local generation, what creators complain about) and for GENRES: a kind
  of content people keep making with AI, for example explainer animations of mechanisms, machines or cells made by
  Claude, posters with exact text, looping visuals, before/after reveals. A genre needs no release behind it;
  it needs several people making it. Skip tragedies, politics, lawsuits, personal matters and security incidents.
- **What's new in funkbox:** `python promo/measure.py facts $DAY` and read M-commits (changes since the last promo).
- **What performed:** read `$STATE/notes.md` (the owner's notes on which posts got traction; skip if absent) and
  weigh it when choosing; the lint variety rules below still apply.
- **What hasn't been said:** read the last 14 `$STATE/days/*/brief.json` (format, selling point, hook).
A trend is a candidate only if funkbox can honestly do it: ask "can funkbox make this style, today, from a prompt?"
(shader loops from GLSL Claude writes, posters, reels, tracing). If yes, the promo MAKES one with funkbox and shows
it; the video is the proof (F18). If funkbox can only comment on it, it is an event reaction at best.
Write down at least 3 candidates, each as format + selling point + hook, then pick the one that is most specific
and least like recent posts. Formats and selling points (ids are what lint checks):
- formats: trend-reaction, feature-spotlight, how-to, behind-the-scenes, whats-new, use-case, myth-vs-fact, tip
  (`promo/lint.py` describes each)
- selling points: S1-S11 (`promo/lint.py`; each names the facts it rests on)
- rules lint enforces: a format not used in the previous 2 days, a selling point not used in the previous 4, a hook
  that does not echo any of the last 14.
Write `brief.json`: {"date", "format", "selling_point", "candidates": [<the 3+ you considered, one line each>],
"trend": {"summary", "kind": "event" | "genre", "origin": "web" | "owner-seed", "seed": "sd-0001" (owner-seed only),
"demo": "<how the video shows funkbox making this style>" (genre only), "sources": [{"title", "url", "date"}]}
(for formats that use a trend; otherwise null; `lint` checks the shape: an event's sources are at most 7 days old, a
genre's at most 30, and a genre found on the web needs 2 or more sources), "angle",
"hook", "novelty": "<what a follower of the last posts has not seen yet>", "claims": [{"text", "fact": "F9" or
"M-render"}]}. Claims should be strong in the FACTS.md sense: a number, a real file, a before/after.

Write `feedback.json` too, the product feedback for the owner from today's research:
{"observation": "<what you saw creators want or struggle with, with whom/where>", "suggestion": "<a concrete
funkbox change that would serve it>", "evidence": [<links>], "effort": "small|medium|large",
"would_enable": "<the promo this would let us make>"}. One good idea beats three vague ones; say "nothing new
today" in observation only if the searches really showed nothing.

## 2. Make the video with funkbox
The video is the ad for the engine, so it has to be something people would stop for. Every day looks and sounds
different from the last: new pictures, another genre, another ending. Never a kaleidoscope with captions on it.
- `python promo/assets.py $DAY` writes the day's song (`song.music.json`), one bundled look, the demo ad, FastSD stills,
  code cards from real files, and `assets.json`.
- **The song.** The genre rotates daily; when the idea wants another mood, `python promo/music.py $DAY --genre NAME`
  (`--seed N` for another take, `--seconds N` for another length) BEFORE rendering looks, since they follow its tempo.
  Every song has an intro, a drop, a break, a second drop and a last hit; `assets.json` `music.sections` says on which
  beat each starts. Cut to it: hold back in the intro, a new picture exactly on the drop, one calmer shot in the break,
  the fastest cuts in the second drop, the ending on the last hit. The shots' beats add up to `music.beats`.
- **The looks: write 2 or 3 new ones today** (lint wants at least 1). Decide what today's idea should look like, then
  write `$DAY/looks/NAME.frag` (docs/loops.md, "Shader contract"; `promo/looks/` holds five worked examples). Aim for a
  place, an object or a material somebody would recognise, in a palette and style of its own: a raymarched scene, a toy
  or a machine, paper, ink, glass, neon, a diagram that moves, a flat poster. Make the looks of one day differ from
  each other as well (dark and light, 3D and flat). Original pictures only: no characters, logos or art of others.
  `python promo/looks.py $DAY NAME --still` draws four small frames: LOOK at them, fix, repeat until it is good; then
  `python promo/looks.py $DAY NAME` renders the loop. Every motion is a whole multiple of `iPhase`, or built on `iBeat`;
  a refused seam is a bug in the shader.
- **Optional finishes and features.** Nothing here is required: use one only when it serves today's idea, and many
  days need none. Vary them; the same finish every day makes the videos look alike.
  - `looks.py --style NAME`: a style pack, palette plus post passes over a look. `papercraft` (layered card with cast
    shadows), `print` (flat inks and a dot screen), `tape` (VHS wobble and colour bleed), `gloss` (lit edges, depth),
    `handdrawn` (boiling ink lines, flat washes, ten drawings a second; best on clear shapes).
  - `looks.py --relief 0.6`: gives flat shapes a light and a shadow side (0 to 1; off by default). Works with a style.
    Add either flag to `--still` first and LOOK: the effect can be faint on a busy look, and a style's palette does
    nothing on a shader with fixed colours.
  - In the reel: a countdown shot (one number per beat), callout tags whose line follows a moving part, arrows and
    other annotations, word highlight, a hook title (docs/reel.md). In loop recipes: layer masks, text masks with
    bevel, the metal effect, motion blur (`--blur`), audio-reactive loops (docs/loops.md).
  - This list can fall behind. M-commits shows what is new, `python -m funkbox loop list` prints the current looks,
    styles and palettes, and docs/ describes the rest. A feature added recently is often a good thing to show.
- Then show the rest of the engine. Pick what proves today's claim, and vary it from day to day: words with a moving
  picture inside or behind them (`mask_copy_id`: copy `promo/templates/word.recipe.json` beside reel.json and name
  today's look in it), a split screen that fills on the beat (`source.grid`), an animated poster (`funkbox poster animate`, saved as `assets/poster-NAME.mp4`; its words count
  as on-screen copy), a 3D photo move (`parallax`; needs `reel setup-models`), a real screen recording with push-ins
  and speed ramps, callouts, arrows, captions that fly in, a code card or the demo ad. docs/reel.md has them all.
  The FastSD stills (a dog, a vacuum cleaner) and the demo ad belong only in a video about pictures or ads; as filler
  between looks they feel random. Do not crossfade between two captioned shots: the words blur into each other.
- Write `copy.json` (the ONLY on-screen text; 3-6 short lines, max ~45 chars each, fewer words are better; one line
  holds `IsraelWebDev/funkbox` for the ending) and `reel.json` (copy only by id). `promo/templates/promo.reel.json`
  shows the shape: replace ONE, TWO and THREE with today's looks and change the order, the techniques and the ending;
  do not fill it in as it stands. Rules: 9:16 1080x1920, 15-25 s, `"audio": {"music": "song.music.json",
  "snap_cuts_to_beats": true, "voiceover": false}` (no `bpm`: the score gives the beat grid), the brand's white text on
  near-black with `primary` set to a colour of today's looks, shot lengths as `beats:N`, captions readable with the
  sound off and on screen long enough to read (about 1.5 s for four words). End on an end card or on a last shot with the repo's name in its text; not the way
  the last two days ended. On a code card the caption must stay clear of the card's text (its `text_rect` in
  assets.json): anchor it at the bottom, and if you push in, push toward the text with no caption, or keep the window
  wide enough that the text stays above the caption.
- lint checks the picture (`promo/lint.py` rule 8): at least 7 shots, 5 different sources and 3 techniques; no source over
  45% of the video; a look written today on screen; stock material (bundled looks, stills, cards, the demo ad) rested
  for 3 days, a genre for 4, an ending for 2; a cut on the drop. Meeting the numbers is the floor, not the goal.
- **Voiceover (optional).** The template's `"voiceover": false` is the default. A day may speak when the voice earns
  its place (a how-to read aloud, the voiceover feature itself, a hook that lands better heard). Then set
  `"voiceover": true, "voice": "kokoro:af_heart"` (or another voice in funkbox/reel/audio.py `APPROVED_VOICES`),
  `"duck_db": -10`, and give each spoken shot `"vo": "<copy id>"`. Spoken words are copy lines, nothing else: the
  voice reads the line's text, or its `say` field in copy.json when the spoken form must differ (numbers, symbols);
  `pronounce` fixes a name. Every spoken line is also on screen as that shot's caption (sound off still reads), and
  every spoken word is a claim like any other. Speak 2-4 lines, not every shot; `reel validate` names a shot too
  short for its line (lengthen it in beats). `measure.py render` then runs `python promo/hear.py $DAY`, which
  transcribes each spoken line from final.mp4 and writes `heard.json`; lint fails a line that was not heard as
  written: reword it or add a `pronounce` entry, and re-render.
- `python -m funkbox reel validate`, then `reel storyboard` and LOOK at it. Fix and repeat until it reads well.
- Render with `python promo/measure.py render $DAY`: it renders `final.mp4`, the text audit and `sheet.jpg` (LOOK at it), times the render and
  writes `measured.json` (the M- facts claims may cite). Re-run it after any change to the video.
- `python promo/lint.py $DAY` must print `lint: OK` (captions clear of card text, variety, feedback, claim ids, and
  with a voiceover: a real local voice, exact spoken lines, each heard back as written).
  Fix what it names and re-render; never edit its rules. After a re-render, lint also checks that quoted render times
  still match M-render; quoting `say_rough` ("under 40 seconds") avoids chasing the number.
- Write `caption.json`: {"youtube": {"title" (<= 100 chars, no < >), "description" (2-4 short lines; first line the
  hook; include "Free, open source, runs locally: https://github.com/IsraelWebDev/funkbox" and "Made with funkbox."),
  "tags": [<= 8]}, "x": {"text" (<= 255 chars, NO URL or domain; name the repo as IsraelWebDev/funkbox; 1-2 hashtags; post.py
  appends a link: the repo, or the Short when the video cannot be attached), "instagram": {"text" (<= 2200 chars, NO URL
  or domain: Instagram captions are not clickable; 2-4 short lines, first line the hook; name the repo as
  IsraelWebDev/funkbox; end with "Made with funkbox."; 3-5 hashtags)}}. Without it Instagram falls back to the YouTube
  description, whose link cannot be clicked there.

## 3. Independent review
- Spawn a SEPARATE agent (it must not be you) with this instruction: "Review the promo in <the DAY path> by
  following promo/REVIEW.md exactly. You did not make it." Give it the folder path only.
- If it FAILs: fix exactly what it names (re-render if the video changed), then spawn a NEW reviewer. A second
  FAIL means no post today: log why in your report and stop. One exception: when everything the second FAIL names
  is framing or caption placement (a caption over text, something cut off at an edge, a push-in that crops too far),
  fix that, re-render, run lint, and spawn one more NEW reviewer. A FAIL over a claim, a fact, the trend, spelling,
  a repeat or anything else still stops the day, and a third FAIL always means no post today.

## 4. Post
- Save first: `python promo/pending.py save $DAY` puts the reviewed video in the state repo until it is posted (X
  gets the video from there), so a failure below can be finished by tomorrow's catch-up instead of redone. If saving
  fails, note it in the report and continue.
- Commit the day BEFORE posting (the catch-up needs the review): `python promo/state.py commit "<date> <angle>"
  days/<date>`. The state repo's .gitignore keeps the day's video and assets out; the looks, the song and `sheet.jpg` stay in, so later
  days can be told apart from this one. Never commit secrets anywhere,
  and never commit promo state to funkbox (the day's files, logs and videos stay in the state repo). The one change
  a run makes to funkbox is the daily product PR in step 5.
- `python promo/post.py $DAY --platforms youtube,x,instagram` (it refuses without a PASS for the exact files, posts each promo once
  per platform and at most once per platform per day, posts X only after the Short is up, and dry-runs a platform
  whose secrets are missing). If it fails, run it once more; if it fails again, stop: the catch-up retries tomorrow.
- `python promo/pending.py done $DAY` (drops the saved copy once YouTube has it).

## 5. Build today's suggestion as a pull request
After posting (or after deciding not to post: the suggestion stands either way), turn `feedback.json`'s suggestion
into one pull request on IsraelWebDev/funkbox for the owner to review. This is the one change a run makes to funkbox,
and it never touches `main`: a branch, a PR, nothing merged.
- Skip it (and say why in the report) when: the suggestion's `effort` is `large`; an open PR or a commit on `main`
  already does it (search the open PRs and `git log` first); or the run already used two tries on something that broke.
  A skipped suggestion still goes to the backlog below.
- `git checkout -b feedback/<date>-<short-slug>` from an up-to-date `main`. Implement the smallest version that
  delivers the suggestion, following the repo's own rules (AGENTS.md, docs, the existing tests' style): code, a test
  for each new behaviour, and the docs line a user would look for (regenerate `docs/catalog.json` with
  `python -m funkbox catalog` if an MCP tool changed; `--check` verifies it).
- Never change `promo/` in this PR: not FACTS.md, REVIEW.md, PLAYBOOK.md, nor any promo/*.py. A suggestion that
  needs a promo change is reported, not built. No promo state, day files or secrets in the commit.
- Run the tests that cover what changed, then the whole suite (`FUNK_GL_BACKEND=egl python -m pytest -q`); open the
  PR only when they pass. If they fail twice after fixes, push nothing and report it.
- Push the branch and open the PR (ready for review, not draft). Title: what it adds, in plain words. Body: the
  observation and its evidence links, what changed, how it was tested, and "From the <date> promo run's product
  feedback". If the PR template exists, follow its headings.
- Add `"pr": "<the PR URL>"` to `$DAY/feedback.json` so the backlog links to it.

## 6. Log the feedback and commit
- `python promo/lint.py feedback $DAY` (adds today's feedback to `$STATE/feedback.jsonl`).
- `python promo/post.py --fill-links` (an Instagram Reel still processing when post.py stopped waiting is logged as
  `buffer:<id>`; this swaps in its real link once Buffer has it).
- `python promo/state.py commit "<date> posted" posts.jsonl feedback.jsonl days/<date>/feedback.json`.

## 7. Report
Reply with: the format, selling point and angle (and the other candidates you passed on), its source links, the
product feedback (observation and suggestion) and its PR URL (or why it was skipped), the post URLs (or "dry run" /
"skipped" and why), and the reviewer's notes.

## When nothing new fits
Use a format with no trend: behind-the-scenes (today's measured.json), how-to, tip, use-case or whats-new. They
need no news and are often the strongest posts, because the proof is the video itself.
