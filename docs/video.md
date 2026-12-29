# Video files

Eight tools work on video files you already have (recordings, trailers, gameplay, phone clips). The original is never
changed and nothing is overwritten: outputs go to `FUNK_OUT/video/` and a name that exists gets `-2`, `-3` ...

| tool | CLI | does |
|---|---|---|
| `video_info(path)` | `funkbox video info clip.mp4` | duration, size, frame rate, codec, audio |
| `video_scenes(path, threshold, min_shot)` | `funkbox video scenes trailer.mp4` | finds the cuts; writes `<name>.scenes.jpg` (one frame per shot, with times) and `<name>.scenes.json`, which lists every shot as a ready reel source `{"video": ..., "trim": [start, end]}` |
| `video_trim(path, start, end \| duration, accurate)` | `funkbox video trim clip.mp4 3.2 6.0` | a piece in a new file; frame-accurate (re-encoded H.264/AAC) by default, `--fast` copies the streams from the nearest earlier keyframe |
| `video_smooth(path, speed, fps)` | `funkbox video smooth clip.mp4 --speed 0.5` | draws in-between frames: slow motion that does not stutter (`speed` 0.1 to 1, sound slowed at the same pitch), or a higher frame rate (`--fps 60`). At most 120 s of source, and slow to make (about one new 720p frame a second on a laptop): trim first. See [In-between frames](#in-between-frames) |
| `video_subtitles(path, cues \| srt, style, anchor, brand, words)` | `funkbox video subtitles clip.mp4 --srt subs.srt [--words clip.words.json]` | burns subtitles into a copy. `style` is one of the caption styles (auto-box, bold-pop, callout, lower-third, red-box); `anchor` is auto (the default: five frames across each caption are checked with OpenCV's Haar cascade, the least busy place that no face covers is used, and bottom when no face is seen; without OpenCV it is bottom and the audit says so), top, center or bottom. `words` (a `<name>.words.json` from `video transcribe`) makes each word appear when it is said, with the word highlight following it; the cue text is still drawn exactly, the transcript only sets the times. A cue the transcript never heard is drawn whole, and the audit says so |
| `video_contact_sheet(path, every_s, cols, name)` | `funkbox video sheet clip.mp4 --every 2` | a grid of frames every N seconds, each labelled with its time (`<name>-contact.jpg`). Use it to find moments the cuts miss, such as single takes in home video. At most 240 frames |
| `video_edit(cuts, transition, grade, aspect, target_mb)` | `funkbox video edit cuts.json --target-mb 8` | one render from a cut list `[{"path", "start", "end"}, ...]`: each cut framed to 9:16 or 16:9 at 30 fps (`frame`: `pad`, `crop` or `blurred-bg`), graded (`funky`, `warm` or `none`), joined with a white `flash` or a hard `cut` (audio crossfaded). `stabilize` (default `auto`) checks each source for camera shake and steadies only the shaky ones with vidstab (cached per file, cut timing kept); `off` keeps the picture as shot. `target_mb` aims the bitrate at a file size. `preview` renders half size in seconds, so check the cuts first, then render again without it. Takes the trims from `video_scenes` or the sheet. Refuses a flash cut under 0.5 s |
| `video_highlights(paths, target_s, seg_s)` | `funkbox video highlights a.mp4 b.mp4 --target 30 60` | proposes moments: windows of `seg_s` seconds (default 3) ranked by motion, each new one scored by how different its colours are from the moments already chosen, so repeats are dropped. Fills up to the top of `target_s`. Writes `<name>.jpg` (a labelled sheet to approve) and `<name>.json` (the cut list). Nothing is cut until you approve; then pass the cuts to `video_edit`. Says so when the clips do not have enough different motion for the target |
| `video_transcribe(path, language, model, prompt, script)` | `funkbox video transcribe talk.mp4 --language he [--prompt fillers] [--script script.txt]` | speech to text on this machine, for a video or an audio file (faster-whisper, CPU): every word with its start and end in seconds, to `<name>.words.json`, plus the phrases to `<name>.srt`. `model` is `tiny`, `base`, `small`, `medium` or `large-v3`; left out, it is `large-v3` for `he` and `small` otherwise (Hebrew needs the large model: small got about half the words wrong on a short sample); the first use of a model downloads it. `prompt` `fillers` keeps um and uh (Hebrew filler sounds with `he`) in the transcript, which Whisper otherwise mostly leaves out, so `video_cutplan` can propose them; it can add a filler that was not said, so check the proposals. Other `prompt` text is passed to the model as a first prompt (names, spellings). `script` (a text file with what was read aloud) compares the speech with it word by word (case and punctuation ignored) and lists each difference with its time: a word heard differently, a script word not heard, or a word heard that the script does not have, also written to `<name>.script-check.json`. Use it to find a misread line to re-record, or a name the model mishears and needs as `prompt`. Needs `requirements-transcribe.txt` (or `install.py --with transcribe`). Never overwrites |
| `video_cutplan(path, words, keep_s, min_pause_s, fillers, name)` | `funkbox video cutplan talk.mp4 --words talk.words.json [--fillers um,uh]` | proposes cuts for approval, renders nothing: long pauses found in the sound (a breath, `keep_s`, kept on each side), repeated takes found in the words (the earlier take proposed for removal, the later one kept, when the repeat is within 30 s) and filler words in the words (`fillers`: `default` is the English um, uh, er, ah, hmm and the Hebrew sounds אה, אמ, הממ, with their spellings; a comma-separated list of your own; or `none`). A filler is only found when the transcript wrote it down: transcribe with `prompt` `fillers` to keep them. Its cut runs 0.18 s past the word's end, because the sound runs longer than the word's timing, but never into the next word. A filler is kept and listed under `kept_fillers` for you to check when it quotes someone (right after "said", "asked", "told"; Hebrew "אמר"), names a sound (after "say", "word", "sound"), or sits in a list of sounds ("um or uh"). Writes `<name>.cutplan.json` with the removals, the kept ranges and a cut list ready for `video_edit` after approval |
| `video_report(path, cutplan, name)` | `funkbox video report talk-final.mp4 --cutplan talk.cutplan.json` | acceptance report next to a rendered video, `<name>.report.json`, and the video is never changed: loudness against -14 LUFS (within 1 LU, the reel's target), the peak (a miss above -1 dBFS), and pauses left (quiet of 0.6 s or more; information, not a pass or fail). With `cutplan`, the length is checked against the plan and the cuts are counted by reason. A check that cannot be made is reported as not measured, never as a pass. The CLI exits 1 unless the verdict is pass |
| `video_import(folder)` | `funkbox video import trip-clips` | copies the video files of one folder (not its sub-folders) into the inputs folder, under the folder's name. A file already there is kept, never overwritten; the result lists what was copied and what was kept. The folder must be inside an allowed folder; copy anything else in first |

**Scenes.** ffmpeg's scene score marks a cut where the picture changes by more than `threshold` (0.05..0.95, default
0.3; lower finds more). Shots shorter than `min_shot` seconds are merged into their neighbour. The usual flow for a
reel from a trailer: `video_scenes`, look at the sheet, pick shots, copy their trims into the reel's `source`.

**Subtitles.** Cues come from an `.srt` / `.vtt` file or a list `[{"start": 1.2, "end": 3.0, "text": "..."}]` (times
in seconds or `[hh:]mm:ss`). Each cue is drawn by the same caption engine as reels: a caption style (`lower-third`,
`red-box`, `bold-pop`, `auto-box` — there, with no reel frame to sample, the `"auto"` box falls back to `brand.primary`),
the brand's fonts and colours, wrapped on spaces, never shrunk below the minimum size,
right-to-left for Hebrew. The text is never rewritten (tags such as `<i>` are drawn as written), and
`<name>.text_audit.json` proves every cue was drawn exactly. A portrait video uses the reels safe area (clear of the
app's buttons); a landscape one keeps clear of the player controls.


## In-between frames

`video smooth` and a reel shot's `"smooth": true` draw with one of two engines; the command prints which one ran.

- **ffmpeg** is always there. Good for gentle motion; on a fast camera move or a crossing player it ghosts.
- **RIFE** (optional) is a small neural network that handles fast motion much better, at about the same speed. It needs
  a GPU with Vulkan; an integrated one will do. Download the release for your system (about 400 MB, MIT) from
  <https://github.com/nihui/rife-ncnn-vulkan/releases>, unpack it, and put the folder at `vendor/rife-ncnn-vulkan`, or
  name it in `funkbox.toml` as `rife_dir` (or `FUNK_RIFE_DIR`). `funkbox doctor` shows whether it is found.

RIFE is used when it is installed. `--engine ffmpeg` picks the other one for one command, `FUNK_RIFE_DIR=off` for
everything. Clips are split at the cuts first, so one shot does not melt into the next; a soft cut between two similar
pictures can be missed. RIFE was trained on Vimeo-90K, clips published on Vimeo; see
[THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md).

Mean PSNR (dB, higher is closer) of redrawn frames against the real ones, 1280x720, i7-1255U laptop with Iris Xe:

| clip | repeat | ffmpeg | RIFE 4.6 |
|---|---|---|---|
| game trailer, close-up | 18.2 | 24.3 | 26.0 |
| game trailer, fast camera | 15.0 | 19.7 | 22.6 |
| phone video | 23.0 | 31.3 | 32.0 |
| shader loop, 720x720 | 26.9 | 38.2 | 39.4 |

## Plan-driven renders (proposed, not live)

The tools and their input schemas are listed in [docs/catalog.json](https://github.com/IsraelWebDev/funkbox/blob/main/docs/catalog.json). The file is generated from the MCP server: `python -m funkbox catalog` (`--check` verifies it). The website is proposed to plan a render from this catalog: an AI planner writes a plan of these tools, the server checks the plan, and a preview runs it at low resolution or shows a storyboard before a paid render runs the same stored plan. Nothing here changes how the local tools work today. Decision and sign-offs: [docs/adr-plan-driven-renders.md in IsraelWebDev/funkbox-online](https://github.com/IsraelWebDev/funkbox-online/blob/main/docs/adr-plan-driven-renders.md).
