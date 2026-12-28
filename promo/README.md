# promo: funkbox promotes itself

Once a day a scheduled agent looks for what is new in AI video, picks an honest angle, makes a short vertical video
about funkbox **with funkbox**, has a **second agent** review it, and posts it: the video to YouTube Shorts, then to X
and Instagram Reels (both through Buffer). It also turns the day's product feedback (what creators want that funkbox could do) into one pull
request on funkbox for the owner to review; it never merges. This folder is the code and the rules; it holds no promo
content.

## Where things live

| what | where |
|---|---|
| The code and rules (this folder) | `IsraelWebDev/funkbox`, `promo/` |
| Each day's brief, copy, shot list, caption, review, text audit | the state repo, `days/<date>/` |
| The post log (every attempt, with links or errors) | the state repo, `posts.jsonl` |
| A reviewed video waiting to post | the state repo, `<date>.mp4`, deleted once it is on YouTube |
| Credentials | network secrets of the cloud environment the task runs in (see Setup); never in a repo |

The state repo is a separate GitHub repo you name in `PROMO_STATE_REPO` (owner/name); `state.py` clones it to
`~/promo-state` (`PROMO_STATE_DIR` overrides). Make it public if you want X to get the video itself: Buffer only
takes a video by URL. Private works too, and X then gets a link to the Short.

## The files

| file | what |
|---|---|
| `PLAYBOOK.md` | the daily steps the run follows |
| `FACTS.md` | the only claims a promo may make (edit it when funkbox changes) |
| `REVIEW.md` | the reviewer's checklist |
| `assets.py` | the day's asset pack: the song, one bundled look, the demo ad, real stills, code cards from real files |
| `music.py` | writes the day's song as a funkbox score: eight genres in rotation, each with its own groove and a new melody, arranged as intro, drop, break, second drop, ending |
| `looks.py`, `looks/` | renders a look (one shader file) as a seamless loop at the song's tempo; `looks/` holds five examples, and each run writes new ones into its day folder |
| `measure.py` | renders the day's video and records numbers a promo may quote (render time and machine, counts, what changed) in `measured.json` |
| `lint.py` | mechanical checks before review: captions clear of card text, a new format, selling point and hook each day, a video that does not look or sound like the last ones, product feedback written, every claim citing a real fact |
| `review.py` | writes the verdict, bound to the sha256 of the exact video and caption |
| `hear.py` | on a voiceover day, transcribes each spoken line of `final.mp4` locally (faster-whisper) and writes `heard.json`; lint fails a line not heard as written, since the reviewer cannot listen |
| `post.py` | posts. Refuses without a matching PASS; each promo once per platform and at most once per platform per day; X and Instagram only after the Short is up; Instagram is a Reel through Buffer, off until `PROMO_INSTAGRAM=1`; dry-runs a platform without credentials |
| `pending.py` | saves the reviewed video before posting; the next run's `catchup` finishes what a failed run left (a missed upload, or an X post whose Short is up), for up to 2 days |
| `enqueue.py` | a queue of finished promos: `add` one, and the next run posts it (after the usual lint and review) instead of making a new video. An item can carry `owner_approval.json`, the owner's sign-off on specific content, for that item only (REVIEW.md check 7) |
| `seeds.py` | owner seeds: `add` something you saw (a note and links) and the next run treats it as a candidate trend, ahead of web search; seeds expire after 21 days or once used. Lint checks the trend's shape (`event` or `genre`, source ages, a `demo` for genres) |
| `state.py` | clones or pulls the state repo and commits to it |
| `setup_runner.sh` | prepares a fresh Linux runner: Python requirements, Mesa's EGL/GL when OpenGL cannot start, and with `--voice` the voiceover stack; idempotent, checks OpenGL, ffmpeg (and the voice) at the end |
| `auth_youtube.py` | one-time YouTube sign-in that prints the refresh token |

## The safeguards
- **Review gate:** a separate agent reviews every video against `REVIEW.md`. Its verdict is bound to the exact bytes
  of the video and caption, so nothing changed after review can post. Two FAILs mean no post that day, unless the
  second is only about framing or caption placement: then one more fix and a new reviewer (PLAYBOOK.md step 3); a
  third FAIL always means no post.
- **Claims:** every claim must come from `FACTS.md` or the run's `measured.json`, so claims can be specific ("rendered
  in 87 seconds on a 2-core CPU with no GPU") and still checked.
- **Variety:** each day picks a format and a selling point it has not used recently (`lint.py` enforces it), and
  writes product feedback from that day's research to the state repo's `feedback.jsonl`. The picture and the song vary
  too: a shader written that day, several sources and techniques, and rest days for stock material, genres and endings.
- **Limits in code:** `post.py` enforces the posting rules above, the caption limits, and no URL in the reviewed X
  text (it appends one link itself: the repo when the video is attached, the Short otherwise).
- **Kill switch:** see below.

## Pause or stop
Create a file `promo/PAUSED` in funkbox (GitHub: Add file -> Create new file -> `promo/PAUSED`, commit). The next
run posts nothing. Delete it to resume. To stop for good, delete the scheduled task.

## Setup (once, by the account owner)
Nothing posts until the credentials exist; until then every run renders, reviews and dry-runs.

**YouTube** (free):
1. Create the channel (a Brand Account named funkbox works well).
2. Google Cloud console: new project -> enable **YouTube Data API v3** -> OAuth consent screen: External, add yourself,
   then **Publish app** (status "In production"; in "Testing" the token dies after 7 days) -> Credentials -> Create
   OAuth client ID -> **Desktop app** -> download the JSON.
3. On your computer: `python promo/auth_youtube.py client_secret.json`, sign in as the channel, choose the channel.
   It prints `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` (or writes them to a file with `--out`).

**X** (free, through [Buffer](https://buffer.com)): X's own API charges per post, so the X post goes through Buffer's
free plan instead.
1. Create a Buffer account, connect the X account as a channel, and create an API key (Settings -> API).
2. Other Buffer channels work the same way: connect, say, Bluesky in Buffer and add `bluesky` to `--platforms`
   (the free plan allows 3 channels). They reuse the X text unless `caption.json` has its own entry.

**Instagram** (free, through Buffer, Reels only): the account must be a Business or Creator account.
1. Connect the Instagram account as a channel in the same Buffer account.
2. Set `PROMO_INSTAGRAM=1` in the environment the scheduled task runs in (for a Claude Code cloud task: claude.ai/code,
   the environment's settings, Environment variables, one `KEY=value` per line). Until then Instagram dry-runs.
3. Buffer takes the video by URL, so the state repo must be public for Instagram to post. The caption is
   `caption.json`'s `instagram.text` (at most 2200 chars), or the YouTube description when that is absent. Instagram
   captions are not clickable, so no link is added. A day without a public copy of its video skips Instagram.
4. Buffer may still be processing a Reel when post.py stops waiting (5 minutes); the log then holds `buffer:<id>`.
   `python promo/post.py --fill-links` swaps in the real link later (step 6 of the playbook runs it).

**The state repo:** create an empty repo, give the scheduled task push access to it, and set
`PROMO_STATE_REPO=owner/name` in the environment it runs in.

**Where the credentials go:** in Claude Code on the web, put them in **network secrets** of the environment the
scheduled task runs in, so no session ever sees them, then add plain environment variables that tell `post.py`
the proxy holds them. The scheduled task must run in that same environment.

| secret | type | website, path | names / value | environment variable |
|---|---|---|---|---|
| YouTube | Body parameter | `oauth2.googleapis.com`, `/token` | `client_id`, `client_secret`, `refresh_token` | `YT_AUTH=proxy` |
| Buffer | Bearer | `api.buffer.com` | `Authorization` = `Bearer <API key>` | `BUFFER_AUTH=proxy` |

Elsewhere, set `YT_CLIENT_ID`, `YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN` and `BUFFER_API_KEY` as environment variables.
`post.py` never prints any of them.

## Run a day by hand
```bash
eval "$(PROMO_STATE_REPO=owner/name python promo/state.py env)"; DAY=$STATE/days/$(date -u +%F)
python promo/assets.py $DAY                       # then write brief/copy/reel/caption (see PLAYBOOK.md)
python -m funkbox reel render $DAY/reel.json --name final --out $DAY --audit
python promo/review.py show $DAY                  # after the reviewer wrote its verdict
python promo/post.py $DAY --dry-run
```

**Style on a look** (optional): `python promo/looks.py $DAY my_look --style papercraft` puts a style pack (`papercraft`, `print`, `tape`, `gloss`, `handdrawn`; docs/loops.md) over the look. It can be combined with `--relief`.

**Volume on a look** (optional): `python promo/looks.py $DAY my_look --relief 0.6` adds the relief pass (the flat shapes get a light and a shadow side; 0 is off, which is the default). It changes only the picture, so the loop check still applies.
