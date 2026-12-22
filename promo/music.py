#!/usr/bin/env python3
"""The day's song for a promo video: a genre that changes every day, arranged with a drop, written as a funkbox score.

    python promo/music.py $STATE/days/2026-12-23                       # the day's genre, about 20 s
    python promo/music.py $STATE/days/2026-12-23 --genre boom-bap      # a genre that suits the idea better
    python promo/music.py $STATE/days/2026-12-23 --seconds 24 --seed 3 # longer, or another take on the same genre

Writes <day>/song.music.json (plain text; the reel names it as audio.music and takes its beat grid from it, so cuts
land on the beat) and puts the song's section map in assets.json under "music": where the drop lands, in beats, so
the edit can hit it.

Every song has the same dramatic shape and nothing else in common: an intro that holds back, a drop, a break, a bigger
second drop and a last hit. GENRES gives each genre its own tempo, scale, chord loops, instruments and grooves. The
melody is written new from the day's seed: a rhythm of the genre, chord tones on the strong beats, a phrase that
repeats and then answers itself (A B A C). The same genre and seed always give the same song, and all of it is
rendered on this computer, so there is nothing to license.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

STEPS = 16  # one 4/4 bar in sixteenths
SECONDS = 20.0
SONG = "song.music.json"

#: Patterns are one bar of sixteenths. Bass: 0 root, 2 third, 4 fifth, 6 seventh, 8 octave; chords and lead: x a new
#: note; "-" holds the last note, "." is a rest. Pluck: 0-3 = chord tones going up. Drums as in funkbox scores.
#: Where a list is given, the song's seed picks one. "sevenths" adds a seventh to the chords; "harmony": False leaves
#: the second voice out of the last drop.
GENRES: dict[str, dict] = {
    "french-house": {
        "note": "French house: four-on-the-floor, off-beat hats, a bouncing synth bass and brass stabs",
        "bpm": [120, 122, 124],
        "keys": ["A", "C", "D", "F"],
        "scale": "minor",
        "chords": [(1, 6, 3, 7), (6, 7, 1, 1), (1, 3, 6, 4)],
        "swing": 0.08,
        "reverb": 0.18,
        "bass": (39, 1, ["0.8.0-8..08.0.8.", "0-.80.8.0-.8.080"]),
        "stab": (62, 4, ["..xx..x.x-..x..x", "..x-..x-...x..x-"]),
        "lead": ([81, 80], 5, ["x--xx.x-.xx.x-x.", "x-x-..x-x--.x...", "x--xx-..x-x-x---"]),
        "pluck": (11, 5, ["0213021302130213", "0.21.3.20.21.323"]),
        "pad": (89, 4),
        "drums": {
            "kick": "X...x...X...x...",
            "clap": "....X.......X...",
            "hat": "x.oxx.oxx.oxx.ox",
            "openhat": "..x...x...x...x.",
        },
        "lift": {"tamb": "o.x.o.x.o.x.o.x."},
    },
    "drum-and-bass": {
        "note": "drum and bass: a fast broken beat under wide pads, with a long, low bass",
        "bpm": [170, 172, 174],
        "keys": ["F", "G", "E"],
        "scale": "minor",
        "chords": [(1, 1, 6, 7), (1, 6, 4, 5), (6, 6, 7, 1)],
        "swing": 0.0,
        "reverb": 0.3,
        "bass": (38, 1, ["0-----..0-4---8-", "0---..0-..8---6-"]),
        "stab": (90, 4, ["x-----....x-....", "x--...x--......."]),
        "lead": ([82, 98], 5, ["x-----x---x-----", "x---x---..x-x---", "x-x---x-----x---"]),
        "pluck": (11, 5, ["0.2.1.3.0.2.1.3.", "0..1..2..3..2.1."]),
        "pad": (89, 4),
        "drums": {
            "kick": "X.........X.....",
            "snare": "....X..o.o..X..o",
            "hat": "x.x.x.x.x.x.x.x.",
            "ride": "x...x...x...x...",
        },
        "lift": {"shaker": "xoxoxoxoxoxoxoxo"},
    },
    "synthwave": {
        "note": "synthwave: a pumping octave bass, big snares and a soaring saw lead",
        "bpm": [100, 104, 108],
        "keys": ["E", "A", "F#"],
        "scale": "minor",
        "chords": [(1, 6, 3, 7), (6, 7, 1, 3), (1, 4, 6, 7)],
        "swing": 0.0,
        "reverb": 0.35,
        "bass": (39, 1, ["0.0.8.0.0.0.8.0.", "0080008000800080"]),
        "stab": (90, 4, ["x-------x-------", "x-----x---x-----"]),
        "lead": ([81, 84], 5, ["x-----x-x---x---", "x---x-x-----x-x-", "x-x-x---x-------"]),
        "pluck": (80, 5, ["0123012301230123", "0212321202123212"]),
        "pad": (50, 4),
        "drums": {
            "kick": "X...x...X...x...",
            "snare": "....X.......X...",
            "hat": "x.x.x.x.x.x.x.x.",
        },
        "lift": {"openhat": "..x...x...x...x.", "tom-lo": ".............x.x"},
    },
    "amapiano": {
        "note": "amapiano: a rolling log-drum bass, shakers and electric piano, with a kalimba melody",
        "bpm": [110, 112, 114],
        "keys": ["C", "F", "G"],
        "scale": "dorian",
        "chords": [(1, 4, 1, 7), (2, 5, 1, 1), (4, 1, 7, 1)],
        "swing": 0.1,
        "reverb": 0.25,
        "bass": (36, 1, ["..0..0..8..4..0.", "0..0..8-..0.4.8."]),
        "stab": (4, 4, ["x--...x--....x-.", "..x--.x-...x--.."]),
        "lead": ([108, 12], 5, ["x.x..x.x..x.x...", "..x.x..x.x..x.x.", "x..x..x...x.x..."]),
        "pluck": (4, 5, ["0..2..1...3..2..", "..0.2...1.3...2."]),
        "pad": (89, 4),
        "drums": {
            "kick": "X...x...x...x...",
            "rim": "...x..x....x..x.",
            "shaker": "xoxoxoxoxoxoxoxo",
        },
        "lift": {"clap": "....X.......X...", "openhat": "..x...x...x...x."},
    },
    "boom-bap": {
        "note": "boom-bap: dusty drums, a low, steady upright bass, electric piano sevenths, a short vibraphone or guitar hook",
        "bpm": [90, 92, 94],
        "keys": ["D", "C", "E"],
        "scale": "minor",
        "chords": [(1, 6, 1, 6), (1, 4, 1, 4), (6, 5, 6, 5)],  # two-bar loops: a slow drop is only two bars long
        "swing": 0.04,  # the engine swings eighths; more than a touch trips over the sixteenths of the tune
        "reverb": 0.15,
        "sevenths": True,
        "harmony": False,
        "bass": (32, 1, ["0-----..0-0-....", "0---..0-..0-4---"]),
        "stab": (4, 4, ["x-------....x---", "x-----x---------"]),
        "lead": ([11, 26], 5, ["x--x--x---......", "x-x-x-----..x---", "x---x-x---------"]),
        "pluck": (4, 5, ["0---2---1---2---", "0---1---2---1---"]),
        "pad": (89, 4),
        "drums": {
            "kick": "X.....x.x.......",
            "snare": "....X.......X...",
            "hat": "x.x.x.x.x.x.x.x.",
        },
        "lift": {"openhat": "..............x.", "tamb": "....x.......x..."},
    },
    "klezmer-funk": {
        "note": "klezmer funk: a clarinet tune in freygish over a tuba bass, off-beat accordion and hand drums",
        "bpm": [124, 126, 130],
        "keys": ["D", "E", "A"],
        "scale": "freygish",
        "chords": [(1, 1, 4, 1), (1, 7, 1, 2), (4, 1, 7, 1)],
        "swing": 0.05,
        "reverb": 0.2,
        "bass": (58, 2, ["0-..4-..0-..4-4.", "0-..4-.00-..2-4-"]),
        "stab": (21, 4, ["..x...x...x...x.", "..xx..x...xx..x."]),
        "lead": ([71], 5, ["x.xxx.x.x.xxx-..", "xxx.x-x.xxx.x---", "x-xxx.xxx-------"]),
        "pluck": (15, 5, ["0.1.2.1.0.1.2.3.", "0012001200120032"]),
        "pad": (21, 4),
        "drums": {
            "kick": "X.....x.X.....x.",
            "snare": "...x..x....x..x.",
            "hat": "x.x.x.x.x.x.x.x.",
        },
        "lift": {"tamb": "x.x.x.x.x.x.x.xx", "clap": "....X.......X..."},
    },
    "surf-rock": {
        "note": "surf rock: galloping drums, crunchy guitars and a twangy lead over a descending chord loop",
        "bpm": [148, 152, 156],
        "keys": ["E", "A", "D"],
        "scale": "harmonic-minor",
        "chords": [(1, 1, 4, 5), (1, 6, 4, 5), (4, 1, 5, 1)],
        "swing": 0.0,
        "reverb": 0.4,
        "bass": (34, 1, ["0.0.0.0.4.4.4.4.", "0.0.8.0.0.0.4.6."]),
        "stab": (29, 3, ["x--x--x-x--x--x-", "x-..x-x-..x-x-.."]),
        "lead": ([27, 26], 4, ["x.xxx.xxx.x.x-..", "x-x-x.xxx---x-x-", "xxxxx-x-x-------"]),
        "pluck": (27, 4, ["0.0.1.1.2.2.1.1.", "0...2...1...3..."]),
        "pad": (16, 4),
        "drums": {
            "kick": "X..x..x.X..x..x.",
            "snare": "....X.X.....X...",
            "ride": "x.x.x.x.x.x.x.x.",
        },
        "lift": {"crash": "X...............", "tom-lo": "..............xx"},
    },
    "chiptune": {
        "note": "chiptune: square waves only, racing arpeggios and a sing-along tune in a major key",
        "bpm": [138, 140, 144],
        "keys": ["C", "G", "D"],
        "scale": "major",
        "chords": [(1, 5, 6, 4), (6, 4, 1, 5), (4, 5, 6, 1)],
        "swing": 0.0,
        "reverb": 0.08,
        "bass": (80, 2, ["0.0.8.0.0.0.8.8.", "0.8.0.8.4.8.0.8."]),
        "stab": (80, 4, ["..x...x...x...x.", "x.....x.....x..."]),
        "lead": ([80], 5, ["x-x-x-x.x---x-x-", "x---x-x-x-x-x---", "x-xxx-x-x-------"]),
        "pluck": (80, 5, ["0123012301230123", "0102010301020103"]),
        "pad": (80, 3),
        "drums": {
            "kick": "X...x...X...x...",
            "snare": "....X.......X...",
            "hat": "x.x.x.x.x.x.x.x.",
        },
        "lift": {"openhat": "..x...x...x...x."},
    },
}
GENRE_ORDER = list(GENRES)
SOUNDFONT = "GeneralUser GS"  # sampled instruments, fetched once; a score falls back to the built-in bank by itself
#: gain per part, dB: the tune and the groove in front, the chords behind
GAIN = {"bass": 0, "stab": -7, "lead": -4, "harmony": -10, "pluck": -9, "pad": -11, "drums": 2}


def day_genre(day: str | None, seed: int) -> str:
    """The genre for a day folder name (YYYY-MM-DD): a rotation by date, so none returns for a week."""
    try:
        n = dt.date.fromisoformat(day or "").toordinal()
    except ValueError:
        n = seed
    return GENRE_ORDER[n % len(GENRE_ORDER)]


def plan(bars: int) -> list[str]:
    """The section of every bar: intro, drop, break, drop2, end."""
    if bars < 6:
        raise ValueError(f"a song needs at least 6 bars to have a drop and a break (got {bars})")
    intro, brk = max(1, round(bars * 0.2)), 1 if bars < 12 else 2
    main = bars - intro - brk - 1
    first = (main + 1) // 2
    return ["intro"] * intro + ["drop"] * first + ["break"] * brk + ["drop2"] * (main - first) + ["end"]


def _line(pattern: str, token) -> str:
    """One bar of sixteenths as score notes; ``token(i, ch)`` names the note that starts on step ``i``."""
    out, ringing = [], False
    for i, ch in enumerate(pattern):
        if ch == "-" and ringing:
            out.append("~")
        elif ch in ".-":
            out.append("r")
            ringing = False
        else:
            out.append(token(i, ch))
            ringing = True
    out[0] = _sixteenth(out[0])
    return " ".join(out)


def _sixteenth(tok: str) -> str:
    """The length goes on a bar's first token and carries over; it comes before an accent (``^1/16!``)."""
    return f"{tok[:-1]}/16{tok[-1]}" if tok[-1] in "!?" else f"{tok}/16"


def _chord(root: int, seventh: bool = False) -> str:
    return "[" + " ".join(f"^{root + k}" for k in ((0, 2, 4, 6) if seventh else (0, 2, 4))) + "]"


def _near(degree: int, root: int) -> int:
    """The chord tone (root, third, fifth, in any octave) closest to ``degree``."""
    return min((d for d in range(1, 16) if (d - root) % 7 in (0, 2, 4)), key=lambda d: (abs(d - degree), d))


def _phrase(rng: random.Random, rhythms: list[str], chords: tuple[int, ...]) -> list[str]:
    """A four-bar tune, A B A C: chord tones on the beat, steps between, home on the last note."""
    a, b, c = rhythms[0], rhythms[1], rhythms[-1]
    moves = {k: [rng.choice((-2, -1, -1, 1, 1, 2)) for _ in range(STEPS)] for k in "ABC"}
    start = rng.choice((5, 7, 8))
    out = []
    for name, rhythm, root in zip("ABAC", (a, b, a, c), chords):
        d, notes = start, {}
        hits = [i for i, ch in enumerate(rhythm) if ch == "x"]
        for i in hits:
            step = moves[name][i]
            d += step if 2 <= d + step <= 12 else -step  # turn round at the edge of the range
            if i % 4 == 0 or rhythm[i + 1 : i + 2] == "-":
                d = _near(d, root)
            said = list(notes.values())
            if said[-2:] == [d, d]:  # never the same note three times running
                d += 2 if d < 9 else -2
            notes[i] = d
        if name == "C":
            notes[hits[-1]] = _near(8, root)
        out.append(_line(rhythm, lambda i, ch, n=notes: f"^{n[i]}" + ("!" if i == 0 else "")))
    return out


def _up(bar: str, by: int) -> str:
    """A bar of the tune moved ``by`` scale degrees."""
    return " ".join(f"^{int(_digits(t)) + by}{t[1 + len(_digits(t)) :]}" if t[0] == "^" else t for t in bar.split())


def _digits(tok: str) -> str:
    n = 1
    while n < len(tok) and tok[n].isdigit():
        n += 1
    return tok[1:n]


def compose(genre: str, seed: int, seconds: float = SECONDS, soundfont: str | None = None) -> tuple[dict, dict]:
    """(score, info) for a song of about ``seconds`` (whole bars) in ``genre``. Same arguments, same song."""
    g = GENRES[genre]
    rng = random.Random(f"promo-song|{genre}|{seed}")
    bpm, key, chords = rng.choice(g["bpm"]), rng.choice(g["keys"]), rng.choice(g["chords"])
    bars = max(6, round(seconds * bpm / 240))
    sections = plan(bars)
    root = [chords[i % 4] for i in range(bars - 1)] + [1]  # ends at home
    part = {k: rng.choice(g[k][2]) for k in ("bass", "stab", "pluck")}
    rhythms = list(g["lead"][2])
    rng.shuffle(rhythms)
    if not rhythms[-1].endswith("---"):  # the answer ends on a long note when the genre has one
        rhythms.sort(key=lambda r: len(r) - len(r.rstrip("-")))
    tune = _phrase(rng, rhythms, chords)

    rest, tracks = "r/1", {k: [] for k in ("bass", "stab", "lead", "harmony", "pluck", "pad")}
    intro, sevenths = sections.count("intro"), g.get("sevenths", False)
    for i, (sec, r) in enumerate(zip(sections, root)):
        low = {"0": r, "2": r + 2, "4": r + 4, "6": r + 6, "8": r + 7}
        bar = dict.fromkeys(tracks, rest)
        if sec in ("drop", "drop2"):
            bar["bass"] = _line(part["bass"], lambda k, ch, low=low: f"^{low[ch]}" + ("!" if k == 0 else ""))
            bar["stab"] = _line(part["stab"], lambda k, ch, r=r: _chord(r, sevenths))
            bar["lead"] = tune[i % 4]
            if sec == "drop2" and g.get("harmony", True):  # bigger: the tune in harmony, the pluck and pad under it
                bar["harmony"] = _up(tune[i % 4], 2)
        if sec in ("intro", "break", "drop2"):
            bar["pluck"] = _line(part["pluck"], lambda k, ch, r=r: f"^{r + 2 * int(ch) + (int(ch) == 3)}")
            bar["pad"] = f"{_chord(r)}/1"
        if sec == "intro" and intro > 1 and i == intro - 1:  # the bass walks in before the drop
            bar["bass"] = _line("0...0...0.0.0000", lambda k, ch, r=r: f"^{r}?")
        if sec == "end":
            bar.update({k: f"{_chord(1)}/1!" for k in ("stab", "pad")}, bass="^1/1!", lead="^8/1!")
        for k, v in bar.items():
            tracks[k].append(v)

    out = []
    for name, bar_list in tracks.items():
        src = "lead" if name == "harmony" else name
        program, octave = g[src][0], g[src][1]
        if src == "lead":
            program = out[-1]["program"] if name == "harmony" else rng.choice(program)
        pan = {"stab": -0.25, "lead": 0.05, "harmony": -0.15, "pluck": 0.3}.get(name, 0)
        velocity = {"bass": 104, "stab": 80, "lead": 92, "harmony": 72, "pluck": 72, "pad": 60}[name]
        out.append(
            {
                "name": name,
                "program": program,
                "octave": octave,
                "velocity": velocity,
                "pan": pan,
                "gain_db": GAIN[name],
            }
            | {"notes": " | ".join(bar_list)}
        )
    out.append(
        {"name": "drums", "drums": True, "velocity": 108, "gain_db": GAIN["drums"], "pattern": _drums(g, sections)}
    )
    score = {
        "name": f"promo-{genre}",
        "bpm": bpm,
        "meter": 4,
        "key": key,
        "scale": g["scale"],
        "bars": bars,
        "swing": g["swing"],
        "reverb": g["reverb"],
        "soundfont": soundfont or SOUNDFONT,
        "tracks": out,
    }
    return score, {
        "style": genre,
        "note": g["note"],
        "seed": seed,
        "bpm": bpm,
        "key": key,
        "scale": g["scale"],
        "beats": bars * 4,
        "seconds": round(bars * 240 / bpm, 2),
        "sections": section_map(sections, bpm),
        "tune": tune,
    }


def _drums(g: dict, sections: list[str]) -> dict[str, str]:
    off, last = "." * STEPS, len(sections) - 1
    names = sorted({*g["drums"], *g["lift"], "snare", "hat", "crash", "kick"})
    rows = {n: [] for n in names}
    for i, sec in enumerate(sections):
        bar = dict.fromkeys(names, off)
        turn = i < last and sections[i + 1] != sec  # the bar before a new section
        if sec in ("drop", "drop2"):
            bar.update(g["drums"])
            if sec == "drop2":
                bar.update(g["lift"])
            if sections[i - 1] != sec:
                bar["crash"] = "X" + off[1:]
            elif turn:  # a fill out of the section
                bar["snare"] = bar["snare"][:12] + "xxXX"
        elif sec == "intro":
            bar["hat"] = "o.o.o.o.x.x.x.x." if turn else "....o...o...o.o."
        elif sec == "break":
            bar["hat"] = "o...o...o...o..."
        if sec in ("intro", "break") and turn:  # the roll that makes the drop land
            bar["snare"] = "........o.o.xxXX"
        if sec == "end":
            bar["kick"] = bar["crash"] = "X" + off[1:]
        for n in names:
            rows[n].append(bar[n])
    return {n: "".join(r) for n, r in rows.items() if set("".join(r)) != {"."}}


def section_map(sections: list[str], bpm: float) -> list[dict]:
    """Each section once: where it starts and how long it is, in beats, and its start in seconds."""
    out: list[dict] = []
    for i, sec in enumerate(sections):
        if out and out[-1]["name"] == sec:
            out[-1]["beats"] += 4
        else:
            out.append({"name": sec, "at_beat": i * 4, "beats": 4, "at_s": round(i * 240 / bpm, 2)})
    return out


def write(day: Path, seed: int, genre: str | None = None, seconds: float = SECONDS, soundfont: str | None = None):
    """Write the day's score and return (path, info)."""
    score, info = compose(genre or day_genre(day.name, seed), seed, seconds, soundfont)
    day.mkdir(parents=True, exist_ok=True)
    path = day / SONG
    path.write_text(json.dumps(score, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return path, info


def day_seed(name: str) -> int:
    digits = name.replace("-", "")
    return int(digits) if digits.isdigit() else 7


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("day")
    ap.add_argument("--genre", choices=GENRE_ORDER, default=None, help="default: the day's place in the rotation")
    ap.add_argument("--seconds", type=float, default=SECONDS)
    ap.add_argument("--seed", type=int, default=None, help="another take: a new tune, key and groove")
    a = ap.parse_args()
    d = Path(a.day)
    p, inf = write(d, day_seed(d.name) if a.seed is None else a.seed, a.genre, a.seconds)
    man_path = d / "assets.json"
    if man_path.is_file():  # the edit and the lint read the section map from here
        man = json.loads(man_path.read_text(encoding="utf-8"))
        man["music"], man["bpm"] = inf, inf["bpm"]
        man_path.write_text(json.dumps(man, indent=2) + "\n", encoding="utf-8")
    print(p)
    print(json.dumps({k: v for k, v in inf.items() if k != "tune"}, indent=1))
