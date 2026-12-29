# Studio: images and the heavy apps on demand

`funkbox/studio/` holds the on-demand local apps and the image tools. They are the `apps_*` and `image_*` tools of the
`funkbox` MCP server, and `funkbox apps ...` / `funkbox image ...` on the command line:

| tool | does |
|---|---|
| `apps_status()` (`funkbox apps status`) | FastSD on :8000, GIMP MCP on :9877, inputs folder |
| `apps_start(service, wait_s=0)` (`apps start`) | `fastsd`: launches the localhost-only launcher and waits (~20 s). `gimp`: tells Claude what to ask you (double-click **GIMP + MCP** on the desktop); with `wait_s` it waits for GIMP's port |
| `apps_stop(service)` (`apps stop`) | stops FastSD (frees ~4 GB). Never closes GIMP |
| `image_generate(prompt, aspect, seed, n, ...)` (`image generate`) | auto-starts FastSD, saves `inputs/<name>.png` (ready for a loop or poster image layer). `aspect`: `square` 512x512, `portrait` 512x768, `landscape` 768x512, `story` 512x896, `wide` 896x512. `n=2..8` gives variations (seeds `seed`, `seed+1`, ...) as a contact sheet plus one file each. `transparent=true` (`--transparent`) also cuts the subject out of each picture into `inputs/<name>-cutout.png` (RGBA, cropped to the subject, with the cut-out's quality score; same cut-out as `image_edit`'s `remove_background`). Ask for a plain backdrop in the prompt for a clean edge. Every picture also gets `inputs/<name>.recipe.json` (prompt, negative prompt, seed, steps, aspect, size, model, seconds); `recipe="<name>.recipe.json"` (`image generate --recipe FILE`, no prompt needed) draws the same picture again, and a `seed` (`--seed`) changes only the seed |
| `image_find(query, people, orientation, fallback, name)` (`image find`) | a licensed stock photo, Pexels first, then Unsplash, then Pixabay, saved to `inputs/<name>.jpg` with `inputs/<name>.credit.json` (author, licence, credit line, people flag). **Stock first**: use it for almost every picture. A picture with people is never generated: no match means try other words. `fallback=fastsd_scene` lets FastSD make a scene without people, tagged as generated. Needs `PEXELS_API_KEY`, `UNSPLASH_ACCESS_KEY` or `PIXABAY_API_KEY` (free; Pixabay is searched last); with none set it sends nothing. Unsplash and Pixabay copies are removed 24 hours after download (`expires_at` in the record) |
| `image_restyle(path, prompt, strength=0.5, aspect=None, ...)` (`image restyle`) | img2img: re-renders a picture in a new style. SD-Turbo needs `steps * strength >= 1`, so steps are raised automatically and reported |
| `image_upscale(path)` (`image upscale`) | `factor` 2 (default) or 4 (`--factor 4`). With the EDSR model (`funkbox reel setup-models --only edsr`, 5.5 MB) it runs here, without FastSD. Without it only 2x: FastSD's upscaler when it works on the machine, otherwise LANCZOS plus a mild unsharp mask. The result says which ran. The result is at most 40 megapixels. It is slow for large pictures: on a laptop (i7-1255U) about 7 s for 2x of a 512x512 picture, 1 minute for 4x, and 3 minutes for 4x of 1280x720 |

FastSD shuts itself down after 20 idle minutes if funkbox started it (`STUDIO_FASTSD_IDLE_MIN`). 512x512 stays
warm (~3-5 s per image); the first image at any other size recompiles the iGPU model (~2.5 min).

The FastSD run step (start, stop, config) works on Windows, macOS and Linux. `FASTSD_DEVICE` (or `fastsd_device` in `funkbox.toml`) defaults to `GPU` on Windows (the Intel iGPU through OpenVINO) and to `CPU` on macOS and Linux; setting it always wins.

**Why GIMP is started by you, not by Claude:** Claude Desktop is a sandboxed (MSIX) app that kills everything an MCP
server launched when it stops that server, so a Claude-launched GIMP would close and lose unsaved work. It also
sees a virtualized `%APPDATA%`. The **GIMP + MCP** shortcut (`funkbox/studio/GIMP-MCP.cmd`, rendered from `GIMP-MCP.cmd.template` by `install.py --with gimp`) runs in your normal session: it
syncs the plug-in into your real GIMP profile and opens GIMP with the MCP server already listening.
`funkbox/studio/start_local_mcp.py` is the FastSD launcher (copied into `vendor/fastsdcpu` by `install.py --with fastsd`): it binds 127.0.0.1 only and
works around FastSD's FastAPI-kwargs crash. Register everything with `python install.py --register desktop` (quit Claude Desktop first).


**Sizes cost time.** The OpenVINO model is compiled once per image size (~2.5 min on the laptop). funkbox remembers which
sizes the running FastSD has compiled; asking for a new one returns a warning (`first image at 512x896 will take ~2-3 min`)
and does nothing until the call is repeated with `confirm_slow=true`. Restarting FastSD forgets the sizes.

**Licence.** The default model, SD-Turbo, is under the Stability AI Community License: commercial use is free under
US$1M annual revenue, and Stability AI asks commercial users to register. See `THIRD_PARTY_NOTICES.md`.

**Test stub.** With `STUDIO_FAKE_SD=1` the three AI image tools never start FastSD: they draw deterministic procedural
pictures (seeded from the prompt hash and the seed) at the requested size, and img2img blends toward the init image by
`strength`. The tests use it. The request-building rules (aspect presets, the img2img step clamp, the path fence for
`init_image`) live in `funkbox/studio/sdcore.py`, which the launcher imports too (`install.py --with fastsd` copies both files).
`init_image` and upscale sources must resolve (symlinks followed) inside `STUDIO_OUT` or the funkbox folders.


## Aspect ratios and SD-Turbo

SD-Turbo is trained at 512x512. Measured on an Iris Xe laptop: `square` gives clean single subjects in ~1.3 s; `story` (512x896) often duplicates the subject (two dogs stacked, a living room on two floors). For vertical ads generate `square` (optionally `image_upscale` to 1024) and let reels and posters cover-crop it with a slow camera move. img2img (`image_restyle`) loads a second pipeline the first time (~40-55 s), then runs in seconds.


## Plan-driven renders (proposed, not live)

The tools and their input schemas are listed in [docs/catalog.json](https://github.com/IsraelWebDev/funkbox/blob/main/docs/catalog.json). The file is generated from the MCP server: `python -m funkbox catalog` (`--check` verifies it). The website is proposed to plan a render from this catalog: an AI planner writes a plan of these tools, the server checks the plan, and a preview runs it at low resolution or shows a storyboard before a paid render runs the same stored plan. Nothing here changes how the local tools work today. Decision and sign-offs: [docs/adr-plan-driven-renders.md in IsraelWebDev/funkbox-online](https://github.com/IsraelWebDev/funkbox-online/blob/main/docs/adr-plan-driven-renders.md).
