"""A shader layer's ``channels`` take typed text: the shader gets its coverage and distance field, drawn exactly."""

from pathlib import Path

import numpy as np
import pytest

from funkbox.gl.engine import Engine
from funkbox.gl.masks import text_field
from funkbox.gl.recipe import Layer, Recipe2, Settings2, load_recipe, resolve_recipe, save_recipe

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "text_channel" / "sand.json"
COVER = "vec4 effect(vec2 p){ return vec4(vec3(textAt(iChannel1, p).x), 1.0); }"
INSIDE = "vec4 effect(vec2 p){ return vec4(vec3(step(textAt(iChannel1, p).y, 0.0)), 1.0); }"


def recipe(source=COVER, channels=({"text": "HI", "size": 0.4},), audio=None, w=160, h=120):
    st = Settings2(width=w, height=h, fps=10, seconds=1.0, seed=3, audio=audio)
    return Recipe2(settings=st, layers=[Layer(source=source, channels=list(channels))])


def draw(rec):
    e = Engine(rec.settings.width, rec.settings.height)
    try:
        return e.render(rec, 0)[..., 0].astype(int)
    finally:
        e.release()


def test_the_field_is_negative_inside_and_grows_outside():
    f = text_field({"text": "I", "size": 0.5}, 160, 120)
    cover, dist = f[..., 0], f[..., 1]
    assert (dist[cover == 1.0] < 0).all() and (dist[cover == 0.0] > 0).all()
    y, x = np.argwhere(cover == 1.0).mean(axis=0).round().astype(int)
    right = np.flatnonzero(cover[y] > 0).max()
    assert dist[y, right + 21] - dist[y, right + 1] == pytest.approx(20 * 2 / 120, abs=1e-3)  # uv() units


def test_the_shader_sees_the_text_where_the_pipeline_drew_it():
    want = text_field({"text": "HI", "size": 0.4}, 160, 120)[..., 0] * 255
    assert np.abs(draw(recipe()) - want).max() <= 1
    assert ((draw(recipe(INSIDE)) > 127) == (want > 127)).mean() > 0.99


def test_text_in_the_second_channel_and_two_texts():
    two = COVER.replace("iChannel1", "iChannel2")
    a, b = {"text": "A", "size": 0.4}, {"text": "WM", "size": 0.4}
    assert np.array_equal(draw(recipe(two, [a, b])), draw(recipe(COVER, [b])))


@pytest.mark.parametrize(
    "spec, says",
    [({"text": " "}, "non-empty"), ({"text": "A", "size": 0.9}, "size"), ({"text": "A", "colour": "red"}, "unknown")],
)
def test_bad_text_channels_are_refused(spec, says):
    with pytest.raises(ValueError, match=f"text channel.*{says}|{says}.*text channel"):
        resolve_recipe(recipe(channels=[spec]))


def test_text_cannot_take_the_spectrums_channel_or_a_fourth():
    t = {"text": "A"}
    with pytest.raises(ValueError, match="spectrum"):
        resolve_recipe(recipe(channels=[t, t, t], audio="song.wav"))
    with pytest.raises(ValueError, match="three channels"):
        resolve_recipe(recipe(channels=[t, t, t, t]))


def test_the_sidecar_keeps_the_text(tmp_path):
    save_recipe(recipe(), tmp_path / "r.json")
    assert load_recipe(tmp_path / "r.json").layers[0].channels == [{"text": "HI", "size": 0.4}]


def test_the_example_draws_its_words():
    rec = load_recipe(EXAMPLE)
    rec.settings.width = rec.settings.height = 180
    words = draw(rec)
    rec.layers[0].channels = [{**rec.layers[0].channels[0], "text": "."}]
    assert np.abs(words - draw(rec)).max() > 40
