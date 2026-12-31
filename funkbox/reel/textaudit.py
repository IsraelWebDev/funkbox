"""The text audit: every string a render drew, checked byte for byte against the approved copy.

The renderer calls ``note`` for each caption, label or number it draws; ``write`` turns the notes into
``<name>.text_audit.json`` (and ``<name>.srt``), with what should have been drawn and was not. Entries are keyed
``<shot>/<slot>/<instance>`` and count frames at the reel's own fps, whatever fps was rendered.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import callouts


def _entry(audit: dict, kind: str, shot: str, slot: str, instance: str, copy_id: str | None, frame: int) -> tuple:
    """The entry of this string and whether it is new, with ``last_frame`` moved on to ``frame``."""
    key = f"{shot}/{slot}/{instance}"
    new = key not in audit
    if new:
        audit[key] = {
            "kind": kind,
            "shot": shot,
            "slot": slot,
            "instance": instance,
            "copy_id": copy_id,
            "first_frame": frame,
            "last_frame": frame,
            "chars": -1,
            "text": "",
            "complete_frame": None,
            "opaque_frame": None,
            "drawn_lines": [],
        }
    audit[key]["last_frame"] = frame
    return audit[key], new


def note(
    audit: dict,
    kind: str,
    shot: str,
    slot: str,
    instance: str,
    copy_id: str | None,
    frame: int,
    lay,
    spr,
    alpha: float | None = None,
) -> None:
    """Record that the sprite ``spr`` of layout ``lay`` was drawn at source frame ``frame``."""
    e, _ = _entry(audit, kind, shot, slot, instance, copy_id, frame)
    if spr.n > e["chars"] or e["chars"] < 0:
        e["chars"] = spr.n
        e["drawn_lines"] = list(spr.drawn)
        e["text"] = lay.reconstruct(spr.drawn)
    if e["complete_frame"] is None and e["text"] == lay.text:
        e["complete_frame"] = frame
    # "complete" is the exact text being drawn, which a fading cell can do at low opacity; "opaque" is when it can be read
    if alpha is not None and alpha >= 1.0 and e["opaque_frame"] is None and e["text"] == lay.text:
        e["opaque_frame"] = frame


def note_source_mask(audit: dict, shot: str, copy_id: str, text: str, frame: int) -> None:
    """A funk2 shot's text mask is its copy line: one audit entry per shot, covering every frame it shows."""
    e, new = _entry(audit, "source", shot, "source_mask", "0", copy_id, frame)
    if new:
        e.update(chars=len(text), text=text, complete_frame=frame, opaque_frame=frame, drawn_lines=[text])


def _wanted(e: dict, reel, deck) -> str:
    """What an audit entry should read: its copy line, or the number funkbox generated for it."""
    if e["slot"] == "variant_index":
        return str(int(e["instance"]) + 1)
    if e["slot"] == "countdown":
        return str(reel.shot(e["shot"]).countdown.values[int(e["instance"])])
    return deck.text(e["copy_id"])


def report(audit: dict, reel, deck) -> list[dict]:
    """Entries for every string drawn so far: copy id, the exact text drawn, frame range."""
    out = []
    for e in audit.values():
        d = {k: v for k, v in e.items() if k != "chars"}
        d["text_exact"] = e["text"] == _wanted(e, reel, deck)
        d["frames"] = [e["first_frame"], e["last_frame"]]
        out.append(d)
    return out


def _comes_up(r, shot_id: str, co) -> bool:
    """Whether a rendered frame falls inside the callout's window. One between two frames (a short window, or a
    draft's 24 fps) is never on screen."""
    sp = r.span_for_shot(shot_id)
    return any(callouts.on_screen(co, f / r.fps, sp.duration) for f in range(sp.end_frame - sp.start_frame))


def _expected(r, reel) -> set[str]:
    """The keys of every string the reel must show or say."""
    out = set()
    for sh in reel.shots:
        if sh.vo and reel.audio.voiceover:
            out.add(f"{sh.id}/voiceover/{sh.vo}")
        if sh.caption:
            out.add(f"{sh.id}/caption/main")
        if sh.tag:
            out.add(f"{sh.id}/tag/main")
        out.update(f"{sh.id}/item{n}/main" for n in range(len(sh.items)))
        if sh.before:
            out.add(f"{sh.id}/before_tag/main")
        if getattr(sh, "countdown", None):
            out.update(f"{sh.id}/countdown/{i}" for i in range(len(sh.countdown.values)))
        for i, co in enumerate(getattr(sh, "callouts", ())):
            if _comes_up(r, sh.id, co):
                out.add(f"{sh.id}/callout/{i}")
        if sh.source.mask_copy_id:
            out.add(f"{sh.id}/source_mask/0")
        if sh.source.grid is not None:
            for j, cell in enumerate(sh.source.grid.cells):
                if cell.label_index:
                    out.add(f"{sh.id}/variant_index/{j}")
                elif cell.label:
                    out.add(f"{sh.id}/grid_label/{j}")
    if reel.end_card:
        out.update(f"end_card/{it.slot}/{it.instance}" for it in r.endcard().items)
    return out


def write(r, plan, name: str, out_dir: Path) -> dict:
    """Write ``<name>.text_audit.json`` (every string drawn by the renderer ``r``, its copy id and frame range) and
    ``<name>.srt``. Returns their paths and whether the audit passed."""
    from . import audio

    reel = plan.reel
    fps, voiceover = reel.settings.fps, reel.audio.voiceover
    voice = audio.voice_audit_entries(plan.deck, plan.spans, fps) if voiceover else []
    entries = sorted(r.audit_report() + voice, key=lambda e: (e["first_frame"], e["shot"], e["slot"], e["instance"]))

    def key(e: dict) -> str:
        return f"{e['shot']}/{e['slot']}/{e['instance']}"

    missing = sorted(_expected(r, reel) - {key(e) for e in entries})
    inexact = [key(e) for e in entries if not e["text_exact"]]
    ok = not missing and not inexact
    deck = str(plan.deck.path)
    try:  # relative to the audit file, so audits can be committed and shared
        deck = os.path.relpath(deck, out_dir).replace(os.sep, "/")
    except ValueError:  # another drive on Windows
        pass
    doc = {
        "reel": name,
        "copy_deck": deck,
        "tts": {"mode": audio.tts_mode(reel.audio.voice), "voice": reel.audio.voice} if voiceover else None,
        "fps": fps,
        "ok": ok,
        "missing": missing,
        "inexact": inexact,
        "never_fully_typed": [key(e) for e in entries if e["complete_frame"] is None],
        "entries": entries,
    }
    hidden = [
        {"shot": sh.id, "rects": [list(rect) for rect in sh.source.hide]}
        for sh in reel.shots
        if getattr(sh.source, "hide", ())
    ]
    if hidden:  # regions blurred out of a source (source.hide), so a review can see what was covered
        doc["hidden"] = hidden
    path = out_dir / f"{name}.text_audit.json"
    path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    srt = out_dir / f"{name}.srt"
    srt.write_text(captions_srt(entries, fps), encoding="utf-8")
    return {"path": str(path), "ok": ok, "srt": str(srt)}


def srt_time(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def captions_srt(entries: list[dict], fps: int) -> str:
    """SubRip captions from text audit entries: one cue per shot caption, timed from its first to its last drawn
    frame, with the exact approved text (the same strings the audit checked), ready to upload as closed captions."""
    cues = sorted(
        (e for e in entries if e.get("kind") == "caption" and e.get("slot") == "caption"),
        key=lambda e: e["first_frame"],
    )
    blocks = [
        f"{i}\n{srt_time(e['first_frame'] / fps)} --> {srt_time((e['last_frame'] + 1) / fps)}\n{e['text']}\n"
        for i, e in enumerate(cues, start=1)
    ]
    return "\n".join(blocks)
