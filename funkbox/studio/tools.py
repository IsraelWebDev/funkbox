"""MCP tools of the ``image`` (FastSD text-to-image, img2img, upscale) and ``apps`` (FastSD, GIMP) areas.

Plain module-level functions plus ``register(server)``: thin wrappers over ``funkbox.studio.images`` and
``funkbox.studio.apps``. With STUDIO_FAKE_SD=1 the image tools use a deterministic stub (the tests).
"""

from __future__ import annotations

from funkbox.mcp_util import png as _png, safe
from funkbox.tool_options import Aspect, Service, StockFallback, StockOrientation
from funkbox.studio import apps, images, stock


def _blocks(res: images.ImageResult):
    return [res.text, _png(res.image, res.max_side)] if res.image is not None else res.text


@safe
def apps_status() -> str:
    """Which local services are running (FastSD, GIMP's MCP port), the inputs folder, the image backend."""
    return apps.status()


@safe
def apps_start(service: Service = "all", wait_s: float = 0) -> str:
    """Start 'fastsd', 'gimp' or 'all'. Idempotent. FastSD is launched and awaited. GIMP is opened by
    the user via the 'GIMP + MCP' desktop shortcut: this returns what to ask them, or, with wait_s>0,
    waits that long for GIMP's MCP port after you've asked."""
    return apps.start(service, wait_s)


@safe
def apps_stop(service: Service = "fastsd", force: bool = False) -> str:
    """Stop 'fastsd' (frees ~4 GB RAM). GIMP is never closed by funkbox (unsaved work)."""
    return apps.stop(service, force)


@safe
def image_generate(
    prompt: str = "",
    aspect: Aspect = "square",
    seed: int = -1,
    n: int = 1,
    negative_prompt: str = "",
    name: str = "",
    steps: int = 1,
    confirm_slow: bool = False,
    transparent: bool = False,
    recipe: str = "",
) -> list:
    """Text-to-image with FastSD (SD-Turbo, OpenVINO on the iGPU); auto-starts FastSD. Aspect presets:
    square 512x512, portrait 512x768, landscape 768x512, story 512x896, wide 896x512. n=2-8 returns variations
    (seeds seed, seed+1, ... or random) as a contact sheet plus one file each in the inputs folder. seed -1 =
    random (the seeds used are reported). steps 1 is best for SD-Turbo. COST OF SIZE CHANGES: the model is
    compiled per image size (~2-3 min the first time at each size); this tool answers with a warning and does
    nothing until you pass confirm_slow=true. PREFER 'square': SD-Turbo is trained at 512x512 and tall/wide sizes often duplicate the subject (two dogs stacked, a room on two floors); for 9:16 use square and let reel/stills cover-crop it (image_upscale first for sharper crops). Never request a product or text in the prompt. SD-Turbo output is
    under the Stability AI Community License (free commercial use under US$1M annual revenue; Stability asks
    commercial users to register). Not for pictures of people: use image_find (stock first, people never generated).
    transparent=true also cuts the subject out of each picture into <name>-cutout.png (RGBA, cropped to the subject,
    with a quality score; a poor score says why), ready as a reel product shot, a poster layer or a loop layer. Ask
    for a plain backdrop in the prompt (e.g. "on a plain white background") for a clean cut-out. Every picture gets
    <name>.recipe.json next to it (prompt, negative prompt, seed, steps, aspect, size, model, seconds);
    recipe='<name>.recipe.json' (or the picture's path) draws it again with those settings (leave prompt empty);
    a seed >= 0 overrides the recipe's seed."""
    return _blocks(
        images.generate(prompt, aspect, seed, n, negative_prompt, name, steps, confirm_slow, transparent, recipe)
    )


@safe
def image_restyle(
    path: str,
    prompt: str,
    strength: float = 0.5,
    aspect: Aspect | None = None,
    seed: int = -1,
    name: str = "",
    confirm_slow: bool = False,
) -> list:
    """img2img: re-render an existing picture (a file in inputs/, out/ or the funkbox folder) following `prompt`.
    strength 0.05 stays close to the original, 0.95 nearly ignores it. aspect None picks the preset closest to the
    picture's shape (it is cover-cropped to that size). SD-Turbo needs steps*strength >= 1, so steps are raised
    automatically and reported. A size not used since FastSD started needs confirm_slow=true (see image_generate).
    SD-Turbo output is under the Stability AI Community License (free commercial use under US$1M annual revenue)."""
    return _blocks(images.restyle(path, prompt, strength, aspect, seed, name, confirm_slow))


@safe
def image_upscale(path: str, name: str = "", factor: int = 2) -> list:
    """2x or 4x upscale of an image. With the EDSR model installed (`funkbox reel setup-models --only edsr`) it needs
    no FastSD; without it only 2x works (FastSD's upscaler, else LANCZOS plus a mild unsharp mask). The result says
    which method ran. Saved next to the other inputs."""
    return _blocks(images.upscale(path, name, factor))


@safe
def image_find(
    query: str,
    people: bool | None = None,
    orientation: StockOrientation = "square",
    fallback: StockFallback = "none",
    name: str = "",
) -> list:
    """A licensed stock photo (Pexels, then Unsplash), saved to inputs/ with a credit record next to it.
    STOCK FIRST: use this for almost every picture, and always for a picture with people. People pictures are never
    generated: the tool answers NO MATCH instead (try other words). Pass fallback='fastsd_scene' only for a picture
    without people that stock cannot supply; the result is then tagged as generated. Set people=true when the picture
    shows a person even if the query does not say so. The credit line in the result must be shown wherever the photo
    is used. Unsplash and Pixabay copies are kept for 24 hours and then removed; the next run removes them.
    Needs PEXELS_API_KEY, UNSPLASH_ACCESS_KEY or PIXABAY_API_KEY in the environment; with none set it answers
    NOT CONFIGURED and sends nothing."""
    return _blocks(stock.find(query, people=people, orientation=orientation, fallback=fallback, name=name))


TOOLS = [apps_status, apps_start, apps_stop, image_generate, image_restyle, image_upscale, image_find]


def register(server) -> None:
    for fn in TOOLS:
        server.tool(name=fn.__name__)(fn)
