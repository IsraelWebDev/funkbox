"""When a callout is up, and where its leader line points at each moment. Pure functions, shared by the validator and the renderer."""

from __future__ import annotations

from .schema import Callout


def on_screen(co: Callout, t: float, shot_seconds: float) -> bool:
    """Whether the callout is up ``t`` seconds into its shot: from its start until just before its end."""
    return co.start <= t < (shot_seconds if co.end is None else co.end)


def repeat_seconds(co: Callout, beat_period: float | None) -> float | None:
    """The length after which the line's path starts again: seconds, ``beats:N`` times the beat period, or None (it
    plays once). Raises ValueError when beats have no beat grid, or when the path is longer than its repeat."""
    every = co.line_every
    if every is None:
        return None
    if isinstance(every, str):
        if not beat_period:
            raise ValueError(
                f"line_every {every!r} needs a beat grid (set audio.bpm, or audio.music to detect one, or use seconds)"
            )
        every = float(every.split(":", 1)[1]) * beat_period
    last = co.line_path[-1][0]
    if last > every + 1e-6:
        raise ValueError(f"the line_to path runs to {last:g}s, past its repeat at {every:.3f}s")
    return every


def line_end(co: Callout, t: float, period: float | None = None) -> tuple | None:
    """Where a callout's leader line ends ``t`` seconds into the shot, as fractions of the frame.

    A fixed ``line_to`` never moves. A path is followed in straight steps between its points and holds its first and
    last ones; with ``period`` (seconds) it starts again after that long and moves from the last point back to the first.
    """
    if not co.line_path:
        return co.line_to
    keys = list(co.line_path)
    if period:
        t = t % period
        t0, x0, y0 = keys[0]
        tn, xn, yn = keys[-1]
        keys = [(tn - period, xn, yn), *keys, (t0 + period, x0, y0)]
    if t < keys[0][0]:
        return keys[0][1:]
    for (ta, xa, ya), (tb, xb, yb) in zip(keys, keys[1:]):
        if t < tb:
            k = (t - ta) / (tb - ta)
            return (xa + (xb - xa) * k, ya + (yb - ya) * k)
    return keys[-1][1:]
