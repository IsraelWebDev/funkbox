"""Recipe v2: dataclasses, JSON IO, path safety and the adapters for old (v1) recipes."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any

from funkbox.config import resolve_path

from .shader import ShaderSource, sample_params

BLEND_MODES = ["normal", "add", "screen", "multiply", "overlay", "difference", "softlight", "hue"]
LAYER_TYPES = ["shader", "image"]
#: the six classic effects plus `metal` (liquid chrome); `{"type": "v1", "effect": X}` layers and v1 sidecars
#: become shader layers `shaders/X.frag`
V1_EFFECTS = ("plasma", "moire", "warp", "tunnel", "blobs", "rings", "metal")


# Inigo Quilez cosine palettes  col = a + b*cos(2pi*(c*x + d)); the recipe's palette name picks one.
# Time is added outside c as an integer number of cycles per loop, so loops stay exact.
PALETTES: dict[str, tuple[tuple[float, float, float], ...]] = {
    "acid": ((0.5, 0.5, 0.5), (0.5, 0.5, 0.5), (1.0, 1.0, 1.0), (0.00, 0.33, 0.67)),
    "vapor": ((0.6, 0.4, 0.7), (0.4, 0.4, 0.3), (1.0, 1.0, 1.0), (0.00, 0.45, 0.25)),
    "sunset": ((0.5, 0.3, 0.3), (0.5, 0.4, 0.3), (1.0, 1.0, 1.0), (0.00, 0.10, 0.25)),
    "toxic": ((0.4, 0.6, 0.3), (0.4, 0.4, 0.4), (1.0, 1.0, 1.0), (0.30, 0.10, 0.60)),
    "candy": ((0.8, 0.5, 0.6), (0.3, 0.5, 0.4), (1.0, 1.0, 1.0), (0.00, 0.30, 0.55)),
    "ice": ((0.4, 0.6, 0.8), (0.3, 0.3, 0.3), (1.0, 1.0, 1.0), (0.55, 0.60, 0.65)),
    "paper": ((0.68, 0.56, 0.47), (0.26, 0.24, 0.22), (1.0, 1.0, 1.0), (0.00, 0.10, 0.22)),
    "mono": ((0.5, 0.5, 0.5), (0.5, 0.5, 0.5), (1.0, 1.0, 1.0), (0.00, 0.00, 0.00)),
    # for the `metal` effect: x is the reflected environment brightness (dark floor ... bright sky)
    "chrome": ((0.50, 0.50, 0.53), (0.50, 0.50, 0.50), (0.5, 0.5, 0.5), (0.50, 0.50, 0.50)),
    "gold": ((0.55, 0.43, 0.18), (0.45, 0.40, 0.20), (0.5, 0.5, 0.5), (0.50, 0.50, 0.50)),
    "mercury": ((0.47, 0.52, 0.60), (0.47, 0.50, 0.52), (0.5, 0.5, 0.5), (0.50, 0.50, 0.50)),
    "iridescent": ((0.60, 0.58, 0.64), (0.38, 0.38, 0.36), (1.0, 1.0, 1.0), (0.05, 0.25, 0.50)),
}


# --------------------------------------------------------------------------- #
# Dataclasses
# --------------------------------------------------------------------------- #
@dataclass
class Settings2:
    width: int = 540
    height: int = 540
    fps: int = 30
    seconds: float = 4.0
    seed: int = 1
    audio: str | None = None
    audio_loop: bool = False  # the audio is one loop long (a cut section): analysed as a circle, loop check on
    beats: int = 0  # beats per loop: drives iBeat (0 = no beat grid); an audio loop sets it to bars x meter
    meter: int = 4  # beats per bar, for iBeat's bar phase
    draw_fps: float = 0  # drawings per second: each is held until the next, as in hand-drawn animation (0 = off)

    @property
    def frames(self) -> int:
        return max(1, round(self.fps * self.seconds))

    @property
    def drawings(self) -> int:
        """Different pictures per loop: every frame, or fewer when draw_fps holds them."""
        return min(self.frames, max(1, round(self.draw_fps * self.seconds))) if self.draw_fps else self.frames


@dataclass
class Layer:
    type: str = "shader"
    blend: str = "normal"
    opacity: float = 1.0
    shader: str | None = None  # path to a .frag
    source: str | None = None  # inline GLSL (wins over `shader`)
    source_sha256: str | None = None
    params: dict | None = None  # overrides; resolved values after resolve_recipe
    path: str | None = None  # image layers
    fit: str = "cover"
    uv_warp: float = 0.0
    effect: str | None = None  # legacy: type "v1" with an effect name is converted to a shader layer
    channels: list[str | dict] = field(default_factory=list)  # image paths or {"text": ...} -> iChannel1..3
    mask: str | dict | None = None  # an image path (its alpha scales the layer) or {"text": ...} (typed text)
    mask_fit: str = "cover"  # how an image mask is fitted to the frame: cover | contain | stretch
    bevel: dict | None = None  # {"width": px, "strength": 0..1, "angle": deg}: lights the masked shape's edges
    extra: dict = field(default_factory=dict)  # also: "palette" / "cycles" override the recipe's for this layer

    _OPT = ("shader", "source", "source_sha256", "params", "path", "mask", "bevel")

    def __post_init__(self) -> None:
        if self.type == "v1":
            self._from_v1()

    def _from_v1(self) -> None:
        """Turn a v1 layer ({"type": "v1", "effect": X, ...}) into the equivalent shader layer."""
        if self.effect not in V1_EFFECTS:
            raise ValueError(f"unknown v1 effect {self.effect!r}; have {sorted(V1_EFFECTS)}")
        x = dict(self.extra)
        params = map_v1_params(self.effect, self.params)
        for key, name, cast in (("kaleido", "u_kaleido", int), ("spin", "k_spin", int), ("zoom", "u_zoom", float)):
            v = x.pop(key, 0)
            if v:
                params = {**(params or {}), name: cast(v)}
        self.type, self.shader, self.effect = "shader", f"shaders/{self.effect}.frag", None
        self.params, self.extra = params, x

    def to_dict(self) -> dict:
        d: dict[str, Any] = {"type": self.type}
        for k in self._OPT:
            v = getattr(self, k)
            if v is not None:
                d[k] = copy.deepcopy(v)
        if self.type == "image":
            d["fit"] = self.fit
            if self.uv_warp:
                d["uv_warp"] = self.uv_warp
        if self.channels:
            d["channels"] = copy.deepcopy(self.channels)
        if self.mask is not None:
            d["mask_fit"] = self.mask_fit
        d["blend"] = self.blend
        d["opacity"] = self.opacity
        d.update(copy.deepcopy(self.extra))
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Layer":
        known = {f.name for f in fields(cls)} - {"extra"}
        kw = {k: copy.deepcopy(v) for k, v in d.items() if k in known}
        extra = {k: copy.deepcopy(v) for k, v in d.items() if k not in known}
        lay = cls(**kw, extra=extra)
        if lay.type not in LAYER_TYPES:
            raise ValueError(f"unknown layer type {lay.type!r}; have {LAYER_TYPES}")
        if lay.extra.get("palette", "acid") not in PALETTES:
            raise ValueError(f"unknown layer palette {lay.extra['palette']!r}; have {sorted(PALETTES)}")
        if lay.blend not in BLEND_MODES:
            raise ValueError(f"unknown blend mode {lay.blend!r}; have {BLEND_MODES}")
        return lay


@dataclass
class PostPass:
    name: str
    params: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"name": self.name, **self.params}

    @classmethod
    def from_dict(cls, d: dict) -> "PostPass":
        d = dict(d)
        return cls(name=d.pop("name"), params=d)


@dataclass
class TextSpec:
    text: str = ""
    size: float = 0.13
    wobble: float = 0.0
    color: str = "#ffffff"
    shadow: str = "#ff2bd6"

    def to_dict(self) -> dict:
        return {"text": self.text, "size": self.size, "wobble": self.wobble, "color": self.color, "shadow": self.shadow}


@dataclass
class Recipe2:
    settings: Settings2 = field(default_factory=Settings2)
    palette: str = "acid"
    cycles: int = 1
    layers: list[Layer] = field(default_factory=list)
    post: list[PostPass] = field(default_factory=list)
    text: TextSpec | None = None
    version: int = 2
    base_dir: str | None = field(default=None, compare=False, repr=False)

    def to_dict(self) -> dict:
        d: dict[str, Any] = {
            "version": 2,
            "settings": {
                k: v
                for k, v in vars(self.settings).items()
                if not (
                    (k == "audio" and v is None)
                    or (k == "audio_loop" and not v)
                    or (k == "beats" and not v)
                    or (k == "meter" and v == 4)
                    or (k == "draw_fps" and not v)
                )
            },
            "palette": {"name": self.palette, "cycles": self.cycles},
            "layers": [l.to_dict() for l in self.layers],
            "post": [p.to_dict() for p in self.post],
        }
        if self.text and self.text.text:
            d["text"] = self.text.to_dict()
        return d

    @classmethod
    def from_dict(cls, d: dict, base_dir: str | Path | None = None) -> "Recipe2":
        if "recipe" in d and "effect" in d.get("recipe", {}):  # v1 sidecar
            return recipe_from_v1(d)
        if d.get("version", 2) != 2:
            raise ValueError(f"unsupported recipe version {d.get('version')!r}")
        s = d.get("settings", {})
        sk = {f.name for f in fields(Settings2)}
        bad = set(s) - sk
        if bad:
            raise ValueError(f"unknown settings keys {sorted(bad)}")
        pal = d.get("palette", {})
        if isinstance(pal, str):
            pal = {"name": pal}
        if pal.get("name", "acid") not in PALETTES:
            raise ValueError(f"unknown palette {pal.get('name')!r}; have {sorted(PALETTES)}")
        t = d.get("text")
        text = None
        if t:
            tk = {f.name for f in fields(TextSpec)}
            text = TextSpec(**{k: v for k, v in t.items() if k in tk})
        settings = Settings2(**s)
        if not isinstance(settings.audio_loop, bool):
            raise ValueError("settings.audio_loop must be true or false")
        if settings.audio_loop and not settings.audio:
            raise ValueError("settings.audio_loop needs settings.audio (the cut loop's WAV)")
        for key in ("beats", "meter"):
            v = getattr(settings, key)
            if isinstance(v, bool) or not isinstance(v, int) or v < (0 if key == "beats" else 1):
                raise ValueError(
                    f"settings.{key} must be a whole number" + (" (0 or more)" if key == "beats" else " (1 or more)")
                )
        d_ = settings.draw_fps
        if isinstance(d_, bool) or not isinstance(d_, (int, float)) or not 0 <= d_ <= 60:
            raise ValueError("settings.draw_fps must be a number of drawings per second, 0 (off) to 60")
        if settings.beats and settings.beats % settings.meter:
            raise ValueError(
                f"settings.beats ({settings.beats}) must be a whole number of bars of settings.meter "
                f"({settings.meter}) beats, or iBeat's bar phase would jump at the wrap"
            )
        if settings.audio:
            settings.audio = Path(settings.audio).as_posix()
            if "seconds" not in s:  # audio set: the clip defaults to the audio's length
                from .audio import wav_duration

                settings.seconds = round(wav_duration(resolve_path(settings.audio, base_dir)), 3)
            if settings.audio_loop:
                from .audio import check_loop_length

                check_loop_length(resolve_path(settings.audio, base_dir), settings.seconds)
        return cls(
            settings=settings,
            palette=pal.get("name", "acid"),
            cycles=int(pal.get("cycles", 1)),
            layers=[Layer.from_dict(x) for x in d.get("layers", [])],
            post=[PostPass.from_dict(x) for x in d.get("post", [])],
            text=text,
            base_dir=str(base_dir) if base_dir else None,
        )


# --------------------------------------------------------------------------- #
# v1 adapter: old recipes (the CPU engine's JSON sidecars and "v1" layers) become shader layers
# --------------------------------------------------------------------------- #
def map_v1_params(effect: str, p: dict | None) -> dict | None:
    """v1 effect params ({"k": [...]}, {"balls": [...]}, ...) -> the shader's uniform names.
    Keys that already are uniform names pass through; None stays None (sampled from the seed)."""
    if p is None:
        return None
    out = {k: v for k, v in p.items() if k.startswith(("u_", "k_"))}
    q = {k: v for k, v in p.items() if k not in out}
    if effect == "plasma" and "k" in q:
        out.update({f"u_k{i}": v for i, v in enumerate(q.pop("k"))})
    elif effect == "blobs" and "balls" in q:
        balls = q.pop("balls")
        if not 1 <= len(balls) <= 7:
            raise ValueError("v1 blobs: the shader supports 1 to 7 balls")
        out["u_balls"] = len(balls)
        for i, (ax, ay, fx, fy, ph) in enumerate(balls):
            out.update({f"u_ax{i}": ax, f"u_ay{i}": ay, f"k_fx{i}": fx, f"k_fy{i}": fy, f"u_ph{i}": ph})
    else:
        for k in list(q):
            out["u_" + k] = q.pop(k)
    if q:
        raise ValueError(f"v1 {effect}: unknown params {sorted(q)}")
    return out


def recipe_from_v1(v1: dict) -> Recipe2:
    """Convert a v1 sidecar ({"recipe": ..., "settings": ...}) or a bare v1 recipe dict to a v2 recipe
    with one shader layer (same effect, params, palette, spin/zoom/kaleido) and post passes."""
    rc = dict(v1.get("recipe", v1))
    st = dict(v1.get("settings", {}))
    effect = rc["effect"]
    layer = Layer(
        type="v1",
        effect=effect,
        params=copy.deepcopy(rc.get("params")),
        extra={
            "spin": int(rc.get("spin", 0)),
            "zoom": float(rc.get("zoom", 0.0)),
            "kaleido": int(rc.get("kaleido", 0)),
        },
    )
    post: list[PostPass] = []
    if int(rc.get("posterize", 0)) >= 2:
        post.append(PostPass("posterize", {"levels": int(rc["posterize"])}))
    if int(rc.get("halftone", 0)) >= 3:
        post.append(PostPass("halftone", {"cell": int(rc["halftone"])}))
    if int(rc.get("chroma", 0)):
        post.append(PostPass("chroma", {"px": int(rc["chroma"])}))
    if rc.get("scanlines"):
        post.append(PostPass("scanlines", {}))
    if float(rc.get("relief", 0.0)):  # volume from brightness: see gl/post/relief.frag
        post.append(
            PostPass("relief", {"strength": float(rc["relief"]), "angle": float(rc.get("relief_angle", 135.0))})
        )
    if float(rc.get("vignette", 0.0)):
        post.append(PostPass("vignette", {"amount": float(rc["vignette"])}))
    if float(rc.get("grain", 0.0)):
        post.append(PostPass("grain", {"amount": float(rc["grain"])}))
    text = None
    if rc.get("text"):
        text = TextSpec(
            text=rc["text"],
            size=float(rc.get("text_size", 0.13)),
            wobble=float(rc.get("text_wobble", 0.0)),
            color=rc.get("text_color", "#ffffff"),
            shadow=rc.get("shadow", "#ff2bd6"),
        )
    sk = {f.name for f in fields(Settings2)}
    settings = Settings2(**{k: v for k, v in st.items() if k in sk})
    return Recipe2(
        settings=settings,
        palette=rc.get("palette", "acid"),
        cycles=int(rc.get("cycles", 1)),
        layers=[layer],
        post=post,
        text=text,
    )


# --------------------------------------------------------------------------- #
# IO
# --------------------------------------------------------------------------- #
def load_recipe(src: str | Path | dict) -> Recipe2:
    """Accept a v2 dict/JSON file or a v1 sidecar (dict or file)."""
    if isinstance(src, dict):
        return Recipe2.from_dict(src)
    p = Path(src)
    data = json.loads(p.read_text(encoding="utf-8-sig"))
    return Recipe2.from_dict(data, base_dir=p.resolve().parent)


def layer_source(layer: Layer, base_dir: str | Path | None) -> str:
    if layer.source is not None:
        return layer.source
    if layer.shader:
        try:
            path = resolve_path(layer.shader, base_dir)
        except FileNotFoundError as e:  # built-in shaders (shaders/*.frag) live under FUNK_HOME
            from ..config import get

            raise FileNotFoundError(
                f"{e}. Built-in shaders are looked up under FUNK_HOME ({get().home}); set FUNK_HOME to the "
                "engine checkout that has shaders/"
            ) from e
        return path.read_text(encoding="utf-8-sig")
    raise ValueError("shader layer needs `shader` (path) or `source` (inline GLSL)")


def resolve_recipe(recipe: Recipe2) -> Recipe2:
    """Return a copy in which shader layers carry inline source + sha256 + fully resolved
    params (seed-sampled, overridden by explicit values). Safe to save: it reproduces the
    render even if the .frag changes later."""
    r = copy.deepcopy(recipe)
    for i, lay in enumerate(r.layers):
        if lay.mask is not None:
            _check_mask(lay, r.base_dir)
        if lay.bevel is not None:
            _check_bevel(lay)
        if lay.type == "shader":
            _check_text_channels(lay, r)
            src = layer_source(lay, r.base_dir)
            sh = ShaderSource(src)
            lay.source = src
            lay.source_sha256 = hashlib.sha256(src.encode("utf-8")).hexdigest()
            lay.params = sample_params(sh.params, layer_seed(r.settings.seed, i), lay.params)
        elif lay.type == "image":
            if not lay.path:
                raise ValueError("image layer needs `path`")
            resolve_path(lay.path, r.base_dir)  # validates + enforces roots
            if lay.fit not in ("cover", "contain", "stretch"):
                raise ValueError(f"unknown fit {lay.fit!r}; use cover|contain|stretch")
    return r


_TEXT_KEYS = {"text", "font", "size", "align"}
_BEVEL_KEYS = {"width", "strength", "angle"}


def _check_text(spec: dict, what: str) -> None:
    """Typed text drawn by the poster pipeline: a layer's mask, or one of a shader layer's channels."""
    bad = sorted(set(spec) - _TEXT_KEYS)
    if bad:
        raise ValueError(f"unknown {what} key(s) {bad}; have {sorted(_TEXT_KEYS)}")
    if not isinstance(spec.get("text"), str) or not spec["text"].strip():
        raise ValueError(f"{what} needs a non-empty text")
    size = spec.get("size", 0.2)
    if not isinstance(size, (int, float)) or isinstance(size, bool) or not 0.01 <= size <= 0.5:
        raise ValueError(f"{what} size must be a fraction of the frame height, 0.01 to 0.5 (as for a poster)")


def _check_text_channels(lay: Layer, rec: Recipe2) -> None:
    for i, c in enumerate(lay.channels, start=1):
        if not isinstance(c, dict):
            continue
        if i > 3:
            raise ValueError("a shader layer has three channels (iChannel1..3); the text would never be drawn")
        if i == 3 and rec.settings.audio:
            raise ValueError("with audio, iChannel3 is the sound's spectrum: put the text in the first two channels")
        _check_text(c, "text channel")


def _check_mask(lay: Layer, base_dir) -> None:
    if isinstance(lay.mask, dict):
        _check_text(lay.mask, "text mask")
        return
    if not isinstance(lay.mask, str):
        raise ValueError('mask must be an image path or {"text": ...}')
    if lay.mask_fit not in ("cover", "contain", "stretch"):
        raise ValueError(f"unknown mask_fit {lay.mask_fit!r}; use cover|contain|stretch")
    resolve_path(lay.mask, base_dir)  # validates + enforces roots


def _check_bevel(lay: Layer) -> None:
    if lay.mask is None:
        raise ValueError("bevel needs a mask: the shape it lights is the mask's")
    if not isinstance(lay.bevel, dict):
        raise ValueError('bevel must be an object like {"width": 4, "strength": 0.6}')
    bad = sorted(set(lay.bevel) - _BEVEL_KEYS)
    if bad:
        raise ValueError(f"unknown bevel key(s) {bad}; have {sorted(_BEVEL_KEYS)}")
    w = lay.bevel.get("width", 4)
    if not isinstance(w, int) or isinstance(w, bool) or not 1 <= w <= 64:
        raise ValueError("bevel width must be a whole number of pixels, 1 to 64")
    k = lay.bevel.get("strength", 0.6)
    if not isinstance(k, (int, float)) or isinstance(k, bool) or not 0 <= k <= 1:
        raise ValueError("bevel strength must be between 0 and 1")
    a = lay.bevel.get("angle", 135)
    if not isinstance(a, (int, float)) or isinstance(a, bool):
        raise ValueError("bevel angle must be a number of degrees")


def resample_params(rec: Recipe2) -> None:
    """Forget every shader layer's seeded param values so the recipe's seed resamples them. Look controls
    (``fixed`` params such as u_kaleido, k_spin, u_zoom) keep their values."""
    for lay in rec.layers:
        if lay.type != "shader":
            continue
        keep = {}
        if lay.params:
            fixed = {p.name for p in ShaderSource(layer_source(lay, rec.base_dir)).params if p.fixed}
            keep = {k: v for k, v in lay.params.items() if k in fixed}
        lay.params = keep or None


def layer_seed(seed: int, index: int) -> int:
    """Layer 0 uses the recipe seed exactly; later layers get a decorrelated offset."""
    return seed + 7919 * index


def save_recipe(
    recipe: Recipe2,
    path: str | Path,
    resolve: bool = True,
    outputs: dict | None = None,
    loop_check: dict | None = None,
    audio_section: dict | None = None,
    preview: bool = False,
) -> Recipe2:
    r = resolve_recipe(recipe) if resolve else recipe
    d = r.to_dict()
    if outputs:
        d["outputs"] = {k: Path(v).as_posix() for k, v in outputs.items()}
    if loop_check:  # informational like "outputs": Recipe2.from_dict ignores top-level keys it does not know
        d["loop_check"] = loop_check
    if audio_section:  # informational too: where the audio loop was cut from (audioloop.Section)
        d["audio_section"] = audio_section
    if preview:  # informational too: a moving preview, never the final render
        d["preview"] = True
    for lay in d["layers"]:
        for k in ("shader", "path"):
            if isinstance(lay.get(k), str):
                lay[k] = Path(lay[k]).as_posix()
        if "channels" in lay:
            lay["channels"] = [c if isinstance(c, dict) else Path(c).as_posix() for c in lay["channels"]]
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(d, indent=2), encoding="utf-8")
    return r


def recipe_digest(recipe: Recipe2) -> str:
    return hashlib.sha256(json.dumps([recipe.to_dict(), recipe.base_dir], sort_keys=True).encode("utf-8")).hexdigest()
