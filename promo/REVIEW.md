# Promo review (for the reviewer agent)

You are the reviewer. You did not make this video. Your job is to stop a bad post, not to polish a good one.
Look at the artifacts yourself; do not take the maker's word for anything.

Inputs, all in the day folder you were given (`$STATE/days/<date>/`, called DAY below):
`brief.json` (format, selling point, trend, sources, angle, claims with fact ids), `copy.json`, `reel.json`,
`caption.json`, `final.mp4`, `final.text_audit.json`, `measured.json` (numbers measured in this run),
`feedback.json`, `owner_approval.json` if the owner signed off on specific content (check 7), and frames you
extract yourself. Also `promo/FACTS.md` and the last 14
entries of `$STATE/posts.jsonl` (the post log, next to the day folders; it may not exist yet).

## Look at it
1. Extract at least 6 frames spread over `final.mp4` (ffmpeg via `python -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"`)
   and LOOK at them. Check: legible captions, nothing cut off at the edges, no black/blank frames, no glitches,
   the end card readable. Check the length (3-60 s) and that it is vertical.
2. `final.text_audit.json` says `"ok": true`, and `python promo/lint.py DAY` prints `lint: OK` (it checks that
   captions stay clear of code-card text, the variety rules, the feedback file and that every claim cites a real
   fact id). Still look for background text peeking out beside a caption box yourself.
   **If reel.json has `"voiceover": true`** (you cannot listen, so read what the machine heard): lint also requires
   a real local voice and `heard.json` for this exact final.mp4 with every line heard as written. Open heard.json
   and compare each `heard` with its `expected` yourself; a name or number heard wrong is a FAIL even when the
   similarity passed. Check that each spoken line is on screen as a caption while it is spoken (the audit's
   voiceover and caption entries for the same copy id and shot), so the video still reads with the sound off.

## Check every word (on screen, spoken, title, description, tags, X text)
3. Every claim maps to a fact in FACTS.md, or to an M-key in measured.json whose meaning it matches. Judge numbers
   for honesty, not exact digits: counts (strings, tools, presets, cores) must match, but a render time drifts a few
   seconds between renders of the same video, so one within 15% of M-render, or an "under N" bound M-render meets
   (`say_rough`), is fine; lint checks this. A paraphrase that means the same as a fact is fine ("no GPU" only if
   M-machine says so). No superlatives, no invented numbers, no
   named competitors, no testimonials, nothing about Anthropic beyond "works with Claude".
   Spoken words are claims too: the `text` of each `voiceover` entry in final.text_audit.json is what the voice
   was given. A copy line's `say` field can differ from its caption: read every `say` in copy.json as a claim.
4. If the brief uses a trend (`trend` is not null), the tie-in is honest. Read `trend.kind`:
   - `event` (news): the sources in brief.json are real, recent (last 7 days) and say what the brief says.
   - `genre` (a style people are making): the sources (at most 30 days old; 2 or more, or an owner seed, whose
     links are the owner's own evidence and need not be re-fetched when the site blocks it) show people making that
     style, and the brief claims no more than they show. The video itself must show funkbox making a piece in that
     style (`trend.demo`; look at the frames and reel.json): a caption about the style over unrelated footage is
     FORCED, so FAIL. Nothing may suggest funkbox, Claude or the account started the trend, shows or copies
     another person's post or footage, or names or tags an individual creator or account.
   In both kinds funkbox's link to the trend is true, not forced. If the trend is a tragedy, politics, a lawsuit, a
   person's private life, or a security incident, FAIL.
5. Spelling and grammar are clean; the X text is <= 255 chars with no URL (post.py adds one link itself); the YouTube
   title <= 100 chars; the Instagram caption (if present) is <= 2200 chars with no URL or domain.
6. Not a repeat: lint enforces the format, selling point and hook rules; also judge whether the angle would feel
   new to someone who saw the last 14 posts of OTHER days. Log entries for this same day
   (same "day") are this promo itself, for example its Short that is already up or an X post marked "replaced"
   by the owner, so they are not repeats.
   **It must also LOOK new.** Open DAY/sheet.jpg beside the sheet.jpg of the last 3 days that have one. FAIL if a
   stranger would take today's for the same video again (the same kind of picture, palette and rhythm of shots), or
   if most of it is one idea on repeat: lint counts files, you judge the look. Skip this for a promo the owner
   queued (`queued_as` in brief.json).
7. Nothing in the frames, captions or caption.json that you would not want under the owner's name.
   **Owner sign-off.** DAY may hold `owner_approval.json` ({"by": "owner", "date", "approves", "scope": "this item
   only"}), carried with a queued promo. Treat ONLY the content it names in `approves` as signed off for this check,
   and only in this promo; anything else that needs the owner's sign-off still FAILs here. An approval changes no
   other check: claims and facts (3), quality (1, 2), lint, spelling (5) and length are judged in full, and an
   approval can never make a false or unsupported claim acceptable. If the file is malformed (lint names it), or
   what it approves is vague or does not match what is on screen, treat it as absent.

## Verdict
Run exactly one of:

    python promo/review.py write DAY --verdict PASS --reviewer "reviewer agent" --notes "<what you checked>"
    python promo/review.py write DAY --verdict FAIL --reviewer "reviewer agent" --notes "<each problem, specific>"

Judge the files in front of you. If DAY already had a review.json, it may be for an earlier render of the same
promo: a video hash that differs from it is expected after a re-render and is not by itself a reason to FAIL
(review.py binds your verdict to the exact bytes you reviewed).

PASS only if every check passed. When in doubt, FAIL with the reason. Then reply with the verdict and notes.
