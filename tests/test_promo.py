"""promo/: the review gate, the posting gates (no network), the Buffer calls (faked), and the asset helpers."""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "promo"))

import post  # noqa: E402
import review  # noqa: E402

GOOD_CAP = {
    "youtube": {"title": "Captions that match your approved copy", "description": "d", "tags": ["funkbox"]},
    "x": {"text": "Made with funkbox. IsraelWebDev/funkbox on GitHub #AIvideo"},
}


@pytest.fixture
def day(tmp_path, monkeypatch):
    d = tmp_path / "2026-10-29"
    d.mkdir()
    (d / "final.mp4").write_bytes(b"not really a video")
    (d / "caption.json").write_text(json.dumps(GOOD_CAP))
    monkeypatch.setattr(post, "LOG", tmp_path / "posts.jsonl")
    monkeypatch.setattr(post, "PAUSE", tmp_path / "PAUSED")
    monkeypatch.setattr(post, "video_problems", lambda p: [])
    monkeypatch.setattr(post, "VIDEO_URL_BASE", "")  # no public copy unless a test sets one
    for k in post.YT_SECRETS + (
        "BUFFER_API_KEY",
        "BUFFER_AUTH",
        "BUFFER_ORG_ID",
        "PROMO_PAUSED",
        "PROMO_INSTAGRAM",
        "YT_AUTH",
    ):
        monkeypatch.delenv(k, raising=False)
    return d


def test_review_is_bound_to_the_exact_bytes(day):
    assert "no review.json" in review.check(day)
    review.write(day, "PASS", "reviewer agent", "looked at 6 frames")
    assert review.check(day) is None
    (day / "caption.json").write_text(json.dumps({**GOOD_CAP, "x": {"text": "changed after review"}}))
    assert "changed after the review" in review.check(day)
    review.write(day, "FAIL", "reviewer agent", "title overclaims")
    assert "FAIL" in review.check(day)
    with pytest.raises(SystemExit):
        review.write(day, "PASS", "", "")


def test_post_refuses_without_pass_and_obeys_the_kill_switch(day, capsys):
    assert post.run(day, ["youtube", "x"]) == 2
    review.write(day, "PASS", "reviewer agent", "ok")
    post.PAUSE.write_text("")
    assert post.run(day, ["youtube", "x"]) == 3
    post.PAUSE.unlink()
    assert post.run(day, ["youtube", "x"]) == 0  # no secrets: both platforms dry-run
    out = capsys.readouterr().out
    assert out.count("DRY RUN") == 2 and not post.LOG.exists()


def test_one_post_per_platform_per_day(day, monkeypatch, capsys):
    review.write(day, "PASS", "reviewer agent", "ok")
    for k in post.YT_SECRETS:
        monkeypatch.setenv(k, "x")
    calls = []
    monkeypatch.setattr(
        post,
        "publish",
        lambda p, v, c, l, u=None: calls.append(v) or {"id": "abc", "url": "https://youtube.com/shorts/abc"},
    )
    assert post.run(day, ["youtube"], today="2026-10-29") == 0
    assert post.run(day, ["youtube"], today="2026-10-29") == 0
    assert len(calls) == 1 and "already posted" in capsys.readouterr().out
    other = day.parent / "2026-10-29-b"  # a second promo the same UTC day: refused
    other.mkdir()
    for f in ("final.mp4", "caption.json"):
        (other / f).write_bytes((day / f).read_bytes())
    review.write(other, "PASS", "reviewer agent", "ok")
    assert post.run(other, ["youtube"], today="2026-10-29") == 0
    assert len(calls) == 1 and "already posted today" in capsys.readouterr().out
    log = [json.loads(l) for l in post.LOG.read_text().splitlines()]
    assert log[0]["ok"] and log[0]["url"].endswith("abc") and log[0]["video_sha256"] == review.sha256(day / "final.mp4")
    assert post.run(day, ["youtube"], today="2026-10-30") == 0 and len(calls) == 1  # same promo, next day: no repost
    assert "already posted" in capsys.readouterr().out


def test_failures_are_logged_and_exit_nonzero(day, monkeypatch):
    review.write(day, "PASS", "reviewer agent", "ok")
    monkeypatch.setenv("BUFFER_API_KEY", "k")
    post.LOG.write_text(
        json.dumps(
            {
                "date": "2026-10-29",
                "platform": "youtube",
                "ok": True,
                "day": day.name,
                "url": "https://youtube.com/shorts/abc",
            }
        )
        + "\n"
    )

    def boom(p, v, c, l, u=None):
        raise post.PostError("Buffer refused the post (402)")

    monkeypatch.setattr(post, "publish", boom)
    assert post.run(day, ["x"], today="2026-10-29") == 1
    e = json.loads(post.LOG.read_text().splitlines()[-1])
    assert e["ok"] is False and "402" in e["error"]
    assert post.posted_today("x", "2026-10-29") is None  # a failed post does not use up the day


def test_youtube_proxy_mode_sends_no_credentials(day, monkeypatch, capsys):
    for k, v in zip(post.YT_SECRETS, ("cid", "csec", "rtok")):
        monkeypatch.setenv(k, v)
    direct = dict(__import__("urllib.parse").parse.parse_qsl(post.youtube_token_body().decode()))
    assert direct == {
        "grant_type": "refresh_token",
        "client_id": "cid",
        "client_secret": "csec",
        "refresh_token": "rtok",
    }
    monkeypatch.setenv("YT_AUTH", "proxy")
    assert post.youtube_token_body() == b"grant_type=refresh_token"  # even with the variables still set
    for k in post.YT_SECRETS:
        monkeypatch.delenv(k)
    review.write(day, "PASS", "reviewer agent", "ok")
    calls = []
    monkeypatch.setattr(
        post,
        "publish",
        lambda p, v, c, l, u=None: calls.append(v) or {"id": "p", "url": "https://youtube.com/shorts/p"},
    )
    assert post.run(day, ["youtube"], today="2026-10-29") == 0 and len(calls) == 1  # configured without the variables


@pytest.mark.parametrize(
    "text, bad",
    [
        ("Free and open source: IsraelWebDev/funkbox on GitHub", False),
        ("see https://github.com/IsraelWebDev/funkbox", True),
        ("see github.com/IsraelWebDev/funkbox", True),
        ("try funkbox.dev today", True),
        ("x" * 256, True),  # 255 + the 23-char link would pass 280
    ],
)
def test_x_text_rules(text, bad):
    probs = post.caption_problems({**GOOD_CAP, "x": {"text": text}})
    assert bool(probs) == bad, probs


def test_youtube_caption_rules():
    assert post.caption_problems({**GOOD_CAP, "youtube": {**GOOD_CAP["youtube"], "title": "a" * 101}})
    assert post.caption_problems({**GOOD_CAP, "youtube": {**GOOD_CAP["youtube"], "description": "use <b>"}})


class FakeBuffer:
    """Answers Buffer GraphQL calls by what the query asks for; records every request."""

    def __init__(self, status="sent", chans=None):
        self.reqs, self.status = [], status
        self.chans = (
            chans
            if chans is not None
            else [
                {"id": "c-bsky", "service": "bluesky", "isQueuePaused": False},
                {"id": "c-x", "service": "twitter", "isQueuePaused": False},
            ]
        )

    def __call__(self, method, url, *, data=None, headers=None, timeout=0):
        body = json.loads(data)
        self.reqs.append({"url": url, "headers": headers, **body})
        q = body["query"]
        if "organizations" in q:
            d = {"account": {"organizations": [{"id": "org1"}]}}
        elif "channels" in q:
            d = {"channels": self.chans}
        elif "createPost" in q:
            d = {"createPost": {"post": {"id": "p1", "status": "sending", "externalLink": None}}}
        else:
            d = {
                "post": {
                    "id": "p1",
                    "status": self.status,
                    "externalLink": "https://x.com/funkbox/status/9" if self.status == "sent" else None,
                    "error": {"message": "channel disconnected"},
                }
            }
        return 200, {}, json.dumps({"data": d}).encode()


def test_x_goes_through_buffer_after_youtube(day, monkeypatch, capsys):
    review.write(day, "PASS", "reviewer agent", "ok")
    monkeypatch.setenv("BUFFER_API_KEY", "secret-key")
    monkeypatch.setattr(post.time, "sleep", lambda s: None)
    fake = FakeBuffer()
    monkeypatch.setattr(post, "_http", fake)
    assert post.run(day, ["x"], today="2026-10-29") == 0  # no YouTube post yet: nothing sent
    assert "no YouTube post to link" in capsys.readouterr().out and not fake.reqs
    post.LOG.write_text(
        json.dumps(
            {
                "date": "2026-10-28",
                "platform": "youtube",
                "ok": True,
                "day": day.name,
                "url": "https://youtube.com/shorts/abc",
            }
        )
        + "\n"
    )  # yesterday's upload counts
    assert post.run(day, ["x"], today="2026-10-29") == 0
    create = next(r for r in fake.reqs if "createPost" in r["query"])["variables"]["input"]
    assert create["channelId"] == "c-x" and create["mode"] == "shareNow"
    assert create["text"] == GOOD_CAP["x"]["text"] + "\n\nhttps://youtube.com/shorts/abc"
    assert all(r["headers"]["Authorization"] == "Bearer secret-key" for r in fake.reqs)
    assert json.loads(post.LOG.read_text().splitlines()[-1])["url"] == "https://x.com/funkbox/status/9"


def test_buffer_proxy_mode_and_failures(day, monkeypatch):
    monkeypatch.setenv("BUFFER_AUTH", "proxy")
    monkeypatch.setattr(post.time, "sleep", lambda s: None)
    fake = FakeBuffer()
    monkeypatch.setattr(post, "_http", fake)
    assert post.secrets_for("x") == ()
    post.buffer_post("bluesky", GOOD_CAP, "https://youtube.com/shorts/abc")
    assert all("Authorization" not in r["headers"] for r in fake.reqs)  # the proxy adds it
    assert next(r for r in fake.reqs if "createPost" in r["query"])["variables"]["input"]["channelId"] == "c-bsky"
    monkeypatch.setattr(post, "_http", FakeBuffer(status="error"))
    with pytest.raises(post.PostError, match="channel disconnected"):
        post.buffer_post("x", GOOD_CAP, "l")
    monkeypatch.setattr(post, "_http", FakeBuffer(chans=[]))
    with pytest.raises(post.PostError, match="no twitter channel"):
        post.buffer_post("x", GOOD_CAP, "l")


def test_code_cards_show_real_lines(tmp_path):
    import assets

    first, lines = assets.find_lines(ROOT / "examples/mimic/copy.json", '"lines": {', 4)
    real = (ROOT / "examples/mimic/copy.json").read_text(encoding="utf-8").splitlines()
    assert lines == real[first - 1 : first + 3]
    out, span, box = assets.code_card(
        ROOT / "examples/mimic/copy.json", '"lines": {', 4, tmp_path / "c.png", "copy.json"
    )
    assert out.is_file() and span == f"{first}-{first + 3}"
    assert 0 < box[0] < box[2] <= 1 and 0 < box[1] < box[3] <= assets.TEXT_BOTTOM
    _, span, box = assets.code_card(ROOT / "README.md", "# funkbox", 400, tmp_path / "long.png", "README.md")
    shown = int(span.split("-")[1]) - int(span.split("-")[0]) + 1
    assert 1 <= shown < 400 and box[3] <= assets.TEXT_BOTTOM  # a long file is cut, never runs down
    for cid, rel, marker, n, *_ in assets.CARDS:  # every card's marker still exists
        assets.find_lines(ROOT / rel, marker, n)
    with pytest.raises(ValueError):
        assets.find_lines(ROOT / "README.md", "no such marker 123", 2)


def test_playbook_and_review_reference_real_commands():
    pb = (ROOT / "promo" / "PLAYBOOK.md").read_text()
    for needle in (
        "promo/assets.py",
        "promo/post.py",
        "promo/REVIEW.md",
        "SEPARATE agent",
        "promo/state.py",
        "$STATE/days",
        "promo/lint.py",
        "promo/measure.py",
        "feedback.json",
        "novelty",
        "promo/enqueue.py",
        "promo/PAUSED",
        "FACTS.md",
    ):
        assert needle in pb, needle
    tpl = json.loads((ROOT / "promo" / "templates" / "promo.reel.json").read_text())
    assert "bpm" not in tpl["audio"] and tpl["settings"]["height"] == 1920  # the grid follows the day's music


@pytest.fixture
def pending(day, monkeypatch, tmp_path):
    """pending.py against a real (local, bare, empty) git repo standing in for the private one."""
    import subprocess
    import pending as pend

    bare = tmp_path / "pending.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    import state

    monkeypatch.setattr(state, "STATE_URL", bare.as_uri())
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "clone")
    monkeypatch.setattr(state, "DAYS", day.parent)
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@e")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@e")
    return pend


def test_saved_video_is_posted_by_the_next_run(day, pending, monkeypatch):
    pend = pending
    with pytest.raises(pend.PendingError, match="review"):  # only reviewed videos are kept
        pend.save(day)
    review.write(day, "PASS", "reviewer agent", "ok")
    pend.save(day)
    assert pend.open_store().days() == ["2026-10-29"]
    import state
    import subprocess

    other = day.parent / "elsewhere"  # pushed: another machine's clone has it
    subprocess.run(["git", "clone", "-q", state.STATE_URL, str(other)], check=True)
    assert (other / "2026-10-29.mp4").read_bytes() == (day / "final.mp4").read_bytes()
    assert "days/*/final.mp4" in (state.STATE_DIR / ".gitignore").read_text()
    original = (day / "final.mp4").read_bytes()
    (day / "final.mp4").unlink()  # the run died: its container is gone
    posted = []
    monkeypatch.setattr(
        post,
        "publish",
        lambda p, v, c, l, u=None: posted.append((p, v.read_bytes(), l)) or {"id": p, "url": f"https://example/{p}"},
    )
    for k in ("YT_AUTH", "BUFFER_AUTH"):
        monkeypatch.setenv(k, "proxy")
    notes = pend.catchup(today="2026-10-30")
    assert posted == [("youtube", original, None), ("x", original, "https://example/youtube")], notes
    assert pend.open_store().days() == []  # posted, so the saved copy is gone
    assert pend.catchup(today="2026-10-30") == ["nothing owed"]


def test_catchup_finishes_x_without_the_video_and_drops_stale_days(day, pending, monkeypatch):
    pend = pending
    review.write(day, "PASS", "reviewer agent", "ok")
    sha = review.sha256(day / "final.mp4")
    (day / "final.mp4").unlink()
    post.LOG.write_text(
        json.dumps(
            {
                "date": "2026-10-29",
                "platform": "youtube",
                "day": day.name,
                "ok": True,
                "url": "https://youtube.com/shorts/abc",
                "video_sha256": sha,
            }
        )
        + "\n"
    )
    posted = []
    monkeypatch.setattr(post, "publish", lambda p, v, c, l, u=None: posted.append((p, l)) or {"id": "1", "url": "u"})
    monkeypatch.setenv("BUFFER_AUTH", "proxy")
    pend.catchup(today="2026-10-30")
    assert posted == [("x", "https://youtube.com/shorts/abc")]
    assert json.loads(post.LOG.read_text().splitlines()[-1])["video_sha256"] == sha
    # a video saved 3 days ago is dropped, not posted
    old = day.parent / "2026-10-26"
    old.mkdir()
    (old / "final.mp4").write_bytes(b"old video")
    pend.open_store().put("2026-10-26", old / "final.mp4")
    notes = pend.catchup(today="2026-10-29")
    assert any("dropped without posting" in n for n in notes) and pend.open_store().days() == []


def test_x_attaches_the_video_when_its_public_copy_matches(day, monkeypatch, capsys):
    review.write(day, "PASS", "reviewer agent", "ok")
    monkeypatch.setenv("BUFFER_AUTH", "proxy")
    monkeypatch.setattr(post.time, "sleep", lambda s: None)
    monkeypatch.setattr(post, "VIDEO_URL_BASE", "https://raw.example/pending/main/")
    post.LOG.write_text(
        json.dumps(
            {
                "date": "2026-10-29",
                "platform": "youtube",
                "ok": True,
                "day": day.name,
                "url": "https://youtube.com/shorts/abc",
            }
        )
        + "\n"
    )
    fake, size = FakeBuffer(), str((day / "final.mp4").stat().st_size)

    def http(method, url, **kw):
        if method == "HEAD":
            return (200, {"Content-Length": size}, b"") if url.endswith(f"{day.name}.mp4") else (404, {}, b"")
        return fake(method, url, **kw)

    monkeypatch.setattr(post, "_http", http)
    assert post.run(day, ["x"], today="2026-10-29") == 0
    sent = next(r for r in fake.reqs if "createPost" in r["query"])["variables"]["input"]
    assert sent["assets"] == [{"video": {"url": f"https://raw.example/pending/main/{day.name}.mp4"}}]
    assert sent["text"].endswith("\n\nhttps://github.com/IsraelWebDev/funkbox")  # the repo, not YouTube
    assert json.loads(post.LOG.read_text().splitlines()[-1])["media"] == "video"
    # a copy of another size (stale or partial) is not used
    size = "1"
    assert post.public_video_url(day.name, day / "final.mp4") is None


def test_x_falls_back_to_the_link_when_buffer_refuses_the_video(day, monkeypatch, capsys):
    calls = []

    def bp(p, cap, link, video_url=None):
        calls.append(video_url)
        if video_url:
            raise post.PostError("Buffer refused the post: unsupported media")
        return {"id": "1", "url": "u", "media": "link"}

    monkeypatch.setattr(post, "buffer_post", bp)
    assert (
        post.publish("x", day / "final.mp4", GOOD_CAP, "https://youtube.com/shorts/abc", "https://v")["media"] == "link"
    )
    assert calls == ["https://v", None] and "posting the link instead" in capsys.readouterr().out


def test_a_replaced_post_no_longer_counts(day, monkeypatch):
    post.LOG.write_text(
        json.dumps(
            {
                "date": "2026-10-29",
                "platform": "x",
                "day": day.name,
                "ok": True,
                "url": "u1",
                "replaced": "deleted by the owner",
            }
        )
        + "\n"
    )
    assert post.posted_day("x", day.name) is None and post.posted_today("x", "2026-10-29") is None


def _brief(d, **kw):
    d.mkdir(parents=True, exist_ok=True)
    (d / "brief.json").write_text(
        json.dumps(
            {
                "format": "how-to",
                "selling_point": "S5",
                "hook": "one edit four formats",
                "novelty": "first how-to",
                "claims": [{"text": "x", "fact": "F9"}],
                **kw,
            }
        )
    )
    (d / "feedback.json").write_text(json.dumps({"observation": "o", "suggestion": "s", "evidence": ["e"]}))
    return d


def test_lint_variety_feedback_and_claims(tmp_path):
    import lint

    days = tmp_path / "days"
    _brief(days / "2026-10-27", format="tip", selling_point="S2", hook="no gpu needed at all")
    _brief(days / "2026-10-28", format="how-to", selling_point="S4", hook="captions exactly as approved")
    today = _brief(days / "2026-10-29", format="how-to", selling_point="S2", hook="NO GPU needed at all, really")
    probs = lint.variety_problems(today)
    assert any("format 'how-to' was used on 2026-10-28" in p for p in probs)
    assert any("selling point S2" in p for p in probs) and any("too close to 2026-10-27" in p for p in probs)
    ok = _brief(days / "2026-10-30", format="behind-the-scenes", selling_point="S11", hook="what changed this week")
    assert lint.variety_problems(ok) == [] and lint.feedback_problems(ok) == []
    (ok / "feedback.json").write_text(json.dumps({"observation": "o"}))
    assert len(lint.feedback_problems(ok)) == 2
    _brief(
        ok,
        claims=[
            {"text": "fast", "fact": "F9 (the formats)"},
            {"text": "83 s", "fact": "M-render"},
            {"text": "best", "fact": "F99"},
        ],
    )
    (ok / "measured.json").write_text(json.dumps({"facts": {"M-render": {"say": "83 s"}}}))
    assert [p for p in lint.claim_problems(ok)] == [
        "claim 'best' cites ['F99']: use F/L ids from FACTS.md or M-keys from measured.json"
    ]
    added = tmp_path / "feedback.jsonl"
    assert lint.add_feedback(ok, added) and not lint.add_feedback(ok, added)


def test_lint_catches_a_caption_on_card_text(tmp_path, monkeypatch):
    import lint
    from PIL import Image

    day = tmp_path / "2026-10-29"
    (day / "assets").mkdir(parents=True)
    Image.new("RGB", (1080, 1920), (18, 20, 28)).save(day / "assets" / "card.png")
    (day / "copy.json").write_text(json.dumps({"lines": {"c": {"text": "CAPTIONS MATCH\nYOUR COPY"}}}))
    reel = {
        "version": 3,
        "settings": {"width": 1080, "height": 1920, "fps": 30, "safe_area": "reels"},
        "copy": "copy.json",
        "shots": [
            {
                "id": "card",
                "source": {"image": "assets/card.png"},
                "duration": 2,
                "caption": {"copy_id": "c", "style": "red-box", "anchor": "bottom"},
            }
        ],
    }
    (day / "reel.json").write_text(json.dumps(reel))
    monkeypatch.setenv("FUNK_INPUTS", str(tmp_path))

    def manifest(rect):
        (day / "assets.json").write_text(json.dumps({"assets": [{"path": "assets/card.png", "text_rect": rect}]}))

    manifest([0.02, 0.09, 0.7, 0.56])  # text in the top part: clear
    assert lint.caption_problems(day) == []
    manifest([0.02, 0.09, 0.7, 0.75])  # text runs down behind the caption
    assert "sits on the card's text" in lint.caption_problems(day)[0]
    manifest([0.02, 0.09, 0.7, 0.56])  # a push-in onto the text brings it down
    reel["shots"][0]["motion"] = {"type": "frame", "from": [0, 0, 1, 1], "to": [0.15, 0.05, 0.6, 0.5]}
    (day / "reel.json").write_text(json.dumps(reel))
    assert lint.caption_problems(day)


def test_measured_facts_are_written_with_plain_sentences(tmp_path, monkeypatch):
    import measure

    day = tmp_path / "days" / "2026-10-30"
    day.mkdir(parents=True)
    (day / "final.text_audit.json").write_text(json.dumps({"ok": True, "entries": [{}] * 9}))
    monkeypatch.setattr(
        measure,
        "machine",
        lambda: {"value": {"cores": 2, "gpu": False}, "say": "a 2-core CPU with no GPU (software OpenGL)"},
    )
    monkeypatch.setattr(measure, "repo_counts", lambda: {"M-tools": {"value": 37, "say": "37 MCP tools"}})
    doc = measure.write(day, render_s=87.4, frames=580)
    f = doc["facts"]
    assert f["M-render"]["say"] == "this video rendered in 87 seconds on a 2-core CPU with no GPU (software OpenGL)"
    assert f["M-audit"]["value"] == {"strings": 9, "spoken": 0, "ok": True} and "M-video" not in f  # no video, no claim
    assert json.loads((day / "measured.json").read_text())["facts"]["M-tools"]["value"] == 37


def test_machine_is_not_claimed_when_opengl_does_not_work(monkeypatch, capsys):
    import measure

    broken = (
        "CHECKS\n  !!   OpenGL       OpenGL needs Mesa's EGL/GL libraries. Install them with:\n"
        "(libEGL was not found)\n  sudo apt install -y libegl1 libegl-mesa0 libgl1-mesa-dri\n"
    )
    monkeypatch.setattr(measure, "_run", lambda *a, **k: broken)
    assert measure.machine() is None  # the doctor's error text is not a renderer, and no "gpu": true
    assert "libegl1" in capsys.readouterr().err  # the install hint is passed on
    monkeypatch.setattr(
        measure, "_run", lambda *a, **k: "  ok   OpenGL       software only: renders work but are slower\n"
    )
    m = measure.machine()
    assert m["value"]["gpu"] is False and "no GPU (software OpenGL)" in m["say"]


def test_the_beat_audit_becomes_a_measured_fact(tmp_path):
    import measure

    day = tmp_path / "2026-11-16"
    day.mkdir()
    assert measure.beats(day) is None  # no beat audit (the reel does not snap its cuts): no claim
    cuts = [{"cut": "s1", "offset_ms": 12.8}, {"cut": "s2", "offset_ms": -7.7}, {"cut": "end_card", "offset_ms": 5.1}]
    doc = {"bpm": 104.0, "grid": "score", "threshold_ms": 30.0, "ok": True, "cuts": cuts}
    (day / "final.beat_audit.json").write_text(json.dumps(doc))
    f = measure.beats(day)
    assert f["say"] == "every cut lands within 13 ms of the beat (3 cuts at 104 BPM)"  # 12.8 rounds up, so it holds
    assert f["value"] == {"cuts": 3, "bpm": 104.0, "grid": "score", "max_offset_ms": 12.8, "within_ms": 13, "ok": True}
    doc.update(grid="detected", ok=False)
    cuts[1]["offset_ms"] = -153.8
    (day / "final.beat_audit.json").write_text(json.dumps(doc))
    assert measure.beats(day)["say"] == "1 of 3 cuts land more than 30 ms from the detected beat"
    (day / "final.beat_audit.json").write_text(json.dumps({"ok": True, "cuts": []}))
    assert measure.beats(day) is None  # one shot, no cut: nothing to say


def test_queue_add_and_take(tmp_path, monkeypatch):
    import enqueue as pq
    import state

    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    src = tmp_path / "ready"
    src.mkdir()
    for f in pq.REQUIRED:
        (src / f).write_text("{}" if f.endswith(".json") else "video")
    (src / "brief.json").write_text(json.dumps({"format": "use-case"}))
    with pytest.raises(SystemExit, match="caption.json is missing"):
        (src / "caption.json").unlink()
        pq.add(src, "x", commit=False)
    (src / "caption.json").write_text("{}")
    first = pq.add(src, "Hebrew Emblem!", commit=False)
    assert first.name.endswith("-hebrew-emblem") and pq.items() == [first]
    day = tmp_path / "state" / "days" / "2026-10-31"
    assert pq.take(day, commit=False) == first and not first.exists() and pq.items() == []
    b = json.loads((day / "brief.json").read_text())
    assert b["queued_as"] == first.name and b["date"] == "2026-10-31" and (day / "final.mp4").read_text() == "video"
    assert pq.take(tmp_path / "state" / "days" / "2026-11-01", commit=False) is None  # empty queue


APPROVAL = {
    "by": "owner",
    "date": "2026-10-31",
    "approves": "the two mashup shots of the redrawn badge",
    "scope": "this item only",
}


def _ready(tmp_path, monkeypatch):
    import enqueue as pq
    import state

    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "state")
    src = tmp_path / "ready"
    src.mkdir()
    for f in pq.REQUIRED:
        (src / f).write_text("{}" if f.endswith(".json") else "video")
    return pq, src


def test_queue_carries_the_owner_approval_and_extras(tmp_path, monkeypatch):
    pq, src = _ready(tmp_path, monkeypatch)
    assert "owner_approval.json" in pq.FILES and "owner_approval.json" not in pq.REQUIRED
    (src / "owner_approval.json").write_text(json.dumps(APPROVAL))
    (src / "posters" / "renders").mkdir(parents=True)
    (src / "posters" / "badge.poster.json").write_text("{}")
    (src / "posters" / "renders" / "badge.png").write_bytes(b"png")
    item = pq.add(src, "badge", commit=False, extras=("posters",))
    assert json.loads((item / "owner_approval.json").read_text()) == APPROVAL
    assert (item / "posters" / "renders" / "badge.png").read_bytes() == b"png"
    day = tmp_path / "state" / "days" / "2026-11-01"
    assert pq.take(day, commit=False) == item
    assert json.loads((day / "owner_approval.json").read_text()) == APPROVAL  # travels into the day folder
    assert (day / "posters" / "badge.poster.json").is_file()


def test_queue_without_an_approval_still_works(tmp_path, monkeypatch):
    pq, src = _ready(tmp_path, monkeypatch)
    item = pq.add(src, "plain", commit=False)
    assert not (item / "owner_approval.json").exists()
    day = tmp_path / "state" / "days" / "2026-11-01"
    assert pq.take(day, commit=False) == item and not (day / "owner_approval.json").exists()


@pytest.mark.parametrize(
    "change, problem",
    [
        ({"scope": "all future promos"}, "scope must be 'this item only'"),
        ({"approves": "  "}, "non-empty 'approves'"),
        ({"date": "31/10/2026"}, "YYYY-MM-DD"),
        ({"by": None}, "non-empty 'by'"),
    ],
)
def test_a_malformed_approval_is_refused(tmp_path, monkeypatch, change, problem):
    pq, src = _ready(tmp_path, monkeypatch)
    (src / "owner_approval.json").write_text(json.dumps({**APPROVAL, **change}))
    with pytest.raises(SystemExit, match="not queued: .*" + __import__("re").escape(problem)):
        pq.add(src, "x", commit=False)
    (src / "owner_approval.json").write_text("not json")
    with pytest.raises(SystemExit, match="owner_approval.json is not valid JSON"):
        pq.add(src, "x", commit=False)


def test_extras_must_exist_inside_the_source(tmp_path, monkeypatch):
    pq, src = _ready(tmp_path, monkeypatch)
    with pytest.raises(SystemExit, match="extra nope is missing"):
        pq.add(src, "x", commit=False, extras=("nope",))
    (tmp_path / "outside.txt").write_text("x")
    with pytest.raises(SystemExit, match="must be a file or folder inside"):
        pq.add(src, "x", commit=False, extras=("../outside.txt",))


def test_lint_checks_the_approval_and_review_limits_it():
    import lint

    rv = (ROOT / "promo" / "REVIEW.md").read_text()
    seven = rv.split("7. ", 1)[1].split("## Verdict", 1)[0]
    for needle in (
        "owner_approval.json",
        "ONLY the content it names",
        "only in this promo",
        "never make a false or unsupported claim acceptable",
        "judged in full",
    ):
        assert needle in seven, needle
    for doc in ("PLAYBOOK.md", "README.md"):
        assert "owner_approval.json" in (ROOT / "promo" / doc).read_text(), doc
    assert "approval_problems" in lint.check.__code__.co_names


def test_lint_names_a_malformed_approval(tmp_path):
    import lint

    day = tmp_path / "days" / "2026-11-01"
    day.mkdir(parents=True)
    assert lint.approval_problems(day) == []  # no approval: nothing to say
    (day / "owner_approval.json").write_text(json.dumps({**APPROVAL, "scope": "forever"}))
    assert any("scope" in p for p in lint.approval_problems(day))
    (day / "owner_approval.json").write_text(json.dumps(APPROVAL))
    assert lint.approval_problems(day) == []


def test_committing_the_queue_take_works_with_the_day_folder_mid_edit(tmp_path, monkeypatch):
    """take() commits only the queue move; day files edited in the same run must not stop the pull before the push."""
    import subprocess
    import enqueue as pq
    import state

    def g(cwd, *a):
        subprocess.run(
            ["git", "-C", str(cwd), "-c", "user.name=t", "-c", "user.email=t@e", *a], check=True, capture_output=True
        )

    bare = tmp_path / "o.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    seed = tmp_path / "seed"
    subprocess.run(["git", "clone", "-q", bare.as_uri(), str(seed)], check=True, capture_output=True)
    monkeypatch.setattr(state, "STATE_URL", bare.as_uri())
    monkeypatch.setattr(state, "STATE_DIR", tmp_path / "clone")
    monkeypatch.setattr(state, "DAYS", tmp_path / "clone" / "days")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "t")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "t")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "t@e")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "t@e")
    src = tmp_path / "ready"
    src.mkdir()
    for f in pq.REQUIRED:
        (src / f).write_text(json.dumps({"format": "use-case"}) if f.endswith(".json") else "video")
    (seed / "days" / "2026-11-01").mkdir(parents=True)
    (seed / "days" / "2026-11-01" / "measured.json").write_text("{}")
    (seed / "README.md").write_text("state")
    g(seed, "add", "-A")
    g(seed, "commit", "-qm", "seed")
    g(seed, "push", "-q", "origin", "HEAD:main")
    state.ensure()
    pq.add(src, "x")
    (seed / "README.md").write_text("someone else pushed")  # the remote moves on, so the pull is real
    g(seed, "pull", "-q", "origin", "main")
    g(seed, "commit", "-qam", "other")
    g(seed, "push", "-q", "origin", "HEAD:main")
    day = state.STATE_DIR / "days" / "2026-11-01"
    (day / "measured.json").write_text('{"edited": true}')  # tracked, and edited mid-run
    pq.take(day)  # must commit AND push
    check = tmp_path / "check"
    subprocess.run(["git", "clone", "-q", bare.as_uri(), str(check)], check=True, capture_output=True)
    assert not list((check / "queue").glob("*")) and (check / "README.md").read_text() == "someone else pushed"
    assert (day / "measured.json").read_text() == '{"edited": true}'  # the edit survived


# --------------------------------------------------------------------------- owner seeds and trend shape
def _seeds(tmp_path, monkeypatch):
    import seeds

    monkeypatch.setattr(seeds.state, "STATE_DIR", tmp_path)
    return seeds


def test_seeds_add_next_use_and_expiry(tmp_path, monkeypatch):
    seeds = _seeds(tmp_path, monkeypatch)
    assert seeds.next_seed("2026-11-03") is None
    a = seeds.add(
        "Claude-made animations of gears and cells all over my feed",
        ["https://x.com/i/status/1"],
        seen="2026-11-01",
        today="2026-11-03",
    )
    b = seeds.add(
        "A second thing I saw about looping posters",
        ["https://x.com/i/status/2"],
        seen="2026-11-02",
        today="2026-11-03",
    )
    assert (a["id"], b["id"]) == ("sd-0001", "sd-0002")
    assert seeds.next_seed("2026-11-03")["id"] == "sd-0001"  # oldest seen first
    seeds.use("sd-0001", "2026-11-03")
    assert seeds.next_seed("2026-11-03")["id"] == "sd-0002"  # a used seed is not offered again
    assert seeds.next_seed("2026-12-30") is None  # stale after 21 days
    with pytest.raises(ValueError):
        seeds.use("sd-0099", "2026-11-03")


def test_seeds_reject_bad_input(tmp_path, monkeypatch):
    seeds = _seeds(tmp_path, monkeypatch)
    for note, urls, seen in (
        ("short", ["https://x.com/a"], None),
        ("long enough note here", [], None),
        ("long enough note here", ["not a link"], None),
        ("long enough note here", ["https://x.com/a"], "2099-01-01"),
    ):
        with pytest.raises(ValueError):
            seeds.add(note, urls, seen=seen, today="2026-11-03")
    assert seeds.load() == []


def _trend_brief(tmp_path, **kw):
    d = tmp_path / "d"
    d.mkdir(exist_ok=True)
    brief = {"date": "2026-11-03", "format": "trend-reaction", **kw}
    (d / "brief.json").write_text(json.dumps(brief), encoding="utf-8")
    return d


def test_trend_shape_is_linted(tmp_path):
    import lint

    src = {"title": "post", "url": "https://x.com/i/status/1", "date": "2026-10-20"}
    assert lint.trend_problems(_trend_brief(tmp_path, trend=None))  # trend-reaction needs a trend
    assert lint.trend_problems(_trend_brief(tmp_path, format="tip", trend=None)) == []
    ok_genre = {
        "summary": "machine animations",
        "kind": "genre",
        "origin": "owner-seed",
        "seed": "sd-0001",
        "demo": "a gear train shader loop made by funkbox",
        "sources": [src],
    }
    assert lint.trend_problems(_trend_brief(tmp_path, trend=ok_genre)) == []
    web_one = dict(ok_genre, origin="web")
    web_one.pop("seed")
    assert any("2 independent" in p for p in lint.trend_problems(_trend_brief(tmp_path, trend=web_one)))
    assert any("trend.demo" in p for p in lint.trend_problems(_trend_brief(tmp_path, trend=dict(ok_genre, demo=""))))
    event_old = {"summary": "release", "kind": "event", "sources": [src]}  # 14 days old: too old for news
    assert any("allows 7" in p for p in lint.trend_problems(_trend_brief(tmp_path, trend=event_old)))
    assert any("seed" in p for p in lint.trend_problems(_trend_brief(tmp_path, trend=dict(ok_genre, seed="x"))))


# --------------------------------------------------------------------------- the day's music and key image
def test_the_genre_rotates_so_none_returns_for_a_week():
    import datetime as dt

    import music

    days = [(dt.date(2026, 11, 25) + dt.timedelta(n)).isoformat() for n in range(40)]  # across a month end
    got = [music.day_genre(d, 0) for d in days]
    assert all(len(set(got[i : i + 8])) == 8 for i in range(len(got) - 7))
    assert music.day_genre("not-a-date", 3) == music.GENRE_ORDER[3]


def test_every_genre_composes_valid_arranged_songs():
    import music
    from funkbox.music.score import check

    for name, g in music.GENRES.items():
        assert all(len(p) == 16 for k in ("bass", "stab", "lead", "pluck") for p in g[k][2]), name
        assert all(len(p) == 16 for k in ("drums", "lift") for p in g[k].values()), name
        for seed in range(12):
            sc, info = music.compose(name, seed)
            assert check(sc) == [], name
            assert sc["bpm"] in g["bpm"] and abs(info["seconds"] - music.SECONDS) < 2.5
            assert [x["name"] for x in info["sections"]] == ["intro", "drop", "break", "drop2", "end"]
            assert sum(x["beats"] for x in info["sections"]) == info["beats"] == sc["bars"] * 4
            for t in sc["tracks"]:  # every part covers the whole song: nothing drifts or repeats early
                if t.get("drums"):
                    assert {len(row) for row in t["pattern"].values()} == {16 * sc["bars"]}
                else:
                    assert t["notes"].count("|") == sc["bars"] - 1
    a, b = music.compose("boom-bap", 5), music.compose("boom-bap", 5)
    assert a == b and a != music.compose("boom-bap", 6)  # reproducible, and another seed is another take


def test_boom_bap_keeps_a_low_bass_and_a_whole_loop_in_each_drop():
    # The first version swung its off-beats against straight sixteenths, leapt octaves in the bass and dropped into
    # the middle of a phrase.
    import music

    assert music.GENRES["boom-bap"]["swing"] <= 0.05
    for seed in range(40):
        score, info = music.compose("boom-bap", seed)
        tracks = {t["name"]: t["notes"] for t in score["tracks"] if "notes" in t}
        beats = {x["name"]: x for x in info["sections"]}
        assert beats["drop"]["beats"] == 8 and beats["drop"]["at_beat"] % 8 == 0
        assert "8" not in "".join(music.GENRES["boom-bap"]["bass"][2])  # no octave jumps
        assert set(tracks["harmony"].split(" | ")) == {"r/1"}
        drop = tracks["stab"].split(" | ")[beats["drop"]["at_beat"] // 4]
        assert drop.split("]")[0].count("^") == 4  # sevenths, not triads


def test_the_tune_never_sticks_on_one_note():
    import music

    for name in music.GENRES:
        for seed in range(40):
            notes = [t[1:].split("/")[0].rstrip("!?") for t in music.compose(name, seed)[1]["tune"][0].split()]
            notes = [n for n in notes if n.isdigit()]
            assert not any(a == b == c for a, b, c in zip(notes, notes[1:], notes[2:])), (name, seed)


def test_a_song_holds_back_and_then_drops():
    import music
    import numpy as np
    from funkbox.music.score import SR, render

    score, info = music.compose("french-house", 7, soundfont="builtin")
    x = np.asarray(render(score).audio)

    def level(name):
        s = next(q for q in info["sections"] if q["name"] == name)
        a = int(s["at_beat"] * 60 / info["bpm"] * SR)
        return 20 * np.log10(np.sqrt((x[a : a + int(s["beats"] * 60 / info["bpm"] * SR)] ** 2).mean()))

    assert level("drop") > level("intro") + 3 and level("drop2") > level("break") + 1


def test_the_song_file_carries_its_tempo_to_the_reel(tmp_path):
    import music

    path, info = music.write(tmp_path / "2026-12-23", 1, "surf-rock")
    assert path.name == music.SONG and json.loads(path.read_text())["bpm"] == info["bpm"]
    drop = info["sections"][1]
    assert drop["at_s"] == round(drop["at_beat"] * 60 / info["bpm"], 2)


# --------------------------------------------------------------------------- looks and the picture rules
def test_bundled_looks_loop_on_the_beat(gl, tmp_path, monkeypatch):
    import looks

    monkeypatch.setenv("FUNK_INPUTS", str(tmp_path))
    monkeypatch.setenv("FUNK_OUT", str(tmp_path))
    day = tmp_path / "2026-12-23"
    assert len(looks.bundled()) >= 5
    for name in looks.bundled():
        got = looks.render(day, name, 120, size=(90, 160))
        assert got["seconds"] == 2.0 and got["new"] is False and (day / got["path"]).is_file()


def test_a_look_that_jumps_is_refused(gl, tmp_path, monkeypatch):
    import looks

    monkeypatch.setenv("FUNK_INPUTS", str(tmp_path))
    monkeypatch.setenv("FUNK_OUT", str(tmp_path))
    day = tmp_path / "2026-12-23"
    (day / "looks").mkdir(parents=True)
    (day / "looks" / "jump.frag").write_text("vec4 effect(vec2 p){ return vec4(vec3(iLoop), 1.0); }")
    with pytest.raises(looks.LookError):
        looks.render(day, "jump", 120, size=(90, 160))
    with pytest.raises(looks.LookError, match="no look"):
        looks.find(day, "missing")


def _picture_day(d, ending="look-c", music_style="boom-bap", frag="vec4 effect(vec2 p){ return vec4(p, 0.5, 1.0); }"):
    """A day whose reel satisfies rule 8 (its loops are not rendered: only names and code are read here)."""
    _brief(d)
    (d / "looks").mkdir()
    (d / "looks" / "mine.frag").write_text(frag)

    def shot(video, **kw):
        return {"source": {"video": f"assets/{video}.mp4"}, "duration": 2.0, **kw}

    cells = [{"video": f"assets/{n}.mp4"} for n in ("look-mine", "look-b")]
    reel = {
        "audio": {"music": "song.music.json"},
        "shots": [
            shot("look-mine", caption={"copy_id": "hook", "fly": "up"}),
            shot("look-b", motion={"type": "frame"}),
            {"source": {"grid": {"cols": 1, "rows": 2, "cells": cells}}, "duration": 2.0},
            shot("clip"),
            shot("look-mine"),
            shot("look-b"),
            shot(ending, caption={"copy_id": "url"}),
        ],
    }
    (d / "reel.json").write_text(json.dumps(reel))
    (d / "copy.json").write_text(
        json.dumps({"lines": {"hook": {"text": "x"}, "url": {"text": "IsraelWebDev\n/funkbox"}}})
    )
    (d / "assets.json").write_text(json.dumps({"assets": [], "music": {"style": music_style}}))
    return reel


def _picture_problems(d, monkeypatch, reel=None):
    import lint

    if reel is not None:
        (d / "reel.json").write_text(json.dumps(reel))
    monkeypatch.setattr(lint, "share_problems", lambda *a: [])  # needs real files; tested on its own
    return "\n".join(lint.visual_problems(d))


def test_lint_refuses_one_loop_with_captions_on_it(tmp_path, monkeypatch):
    d = tmp_path / "days" / "2026-12-23"
    good = _picture_day(d)
    assert _picture_problems(d, monkeypatch) == ""
    dull = {
        "audio": {"music": "assets/music.mp3"},
        "shots": [{"source": {"video": "assets/loop-kaleido.mp4"}} for _ in range(4)],
        "end_card": {"template": "brand-split", "copy": {"headline": "hook"}},
    }
    said = _picture_problems(d, monkeypatch, dull)
    for needle in (
        "4 shots",
        "only 1 different source",
        "technique",
        "no look written for today",
        "does not show",
        "song",
    ):
        assert needle in said, needle
    # a promo the owner queued is theirs: its picture is not judged
    _brief(d, queued_as="20261222-120000-owner")
    assert _picture_problems(d, monkeypatch, dull) == ""
    assert good["shots"]


def test_lint_rests_stock_genres_endings_and_old_looks(tmp_path, monkeypatch):
    days = tmp_path / "days"
    _picture_day(days / "2026-12-22", ending="demo-ad")
    d = days / "2026-12-23"
    _picture_day(d, ending="demo-ad")
    said = _picture_problems(d, monkeypatch)
    assert "demo-ad.mp4 was on screen on 2026-12-22" in said
    assert "ends on a shot of demo-ad.mp4, like 2026-12-22" in said
    assert "boom-bap was the song on 2026-12-22" in said
    assert "look 'mine' is 2026-12-22's mine" in said
    e = days / "2026-12-24"
    ring = "vec4 effect(vec2 q){ float r = length(q); return vec4(vec3(step(0.5, fract(r * 9.0 - iLoop))), 1.0); }"
    _picture_day(e, music_style="synthwave", frag=ring)
    assert _picture_problems(e, monkeypatch) == ""


def test_lint_wants_the_cut_on_the_drop_and_no_source_hogging(tmp_path, monkeypatch):
    import lint

    monkeypatch.setenv("FUNK_INPUTS", str(tmp_path))

    d = tmp_path / "2026-12-23"
    d.mkdir()
    (d / "copy.json").write_text(json.dumps({"brand_name": "f", "lines": {"a": {"text": "hello"}}}))
    song = {"bpm": 120, "beats": 16, "seconds": 8.0, "sections": [{"name": "drop", "at_beat": 4}]}
    (d / "assets.json").write_text(json.dumps({"music": song}))

    def problems(lengths, brand=None, voiced=False):
        shots = [{"source": {"color": f"#0000{i:02x}"}, "duration": s} for i, s in enumerate(lengths, 16)]
        shots[0]["caption"] = {"copy_id": "a", "style": "bold-pop"}
        reel = {"version": 3, "copy": "copy.json", "brand": brand or {}, "shots": shots}
        (d / "reel.json").write_text(json.dumps(reel))
        return "\n".join(lint.share_problems(d, shots, voiced))

    assert problems([2.0, 2.0, 2.0, 2.0]) == ""
    assert "no cut lands on the drop" in problems([3.0, 3.0, 2.0])
    assert "no cut lands on the drop" not in problems([3.0, 3.0, 2.0], voiced=True)
    assert "is on screen for 50%" in problems([2.0, 4.0, 2.0])
    assert "last hit rings out" in problems([2.0, 1.0, 1.0, 1.0])
    # what brand.from did to a real day: near-black letters with a near-black outline
    assert "unreadable" in problems([2.0, 2.0, 2.0, 2.0], brand={"text": "#111111", "secondary": "#161125"})


def test_key_image_is_seeded_and_skips_a_dull_one(tmp_path):
    import assets
    from PIL import Image

    grey, blue, red = tmp_path / "grey.png", tmp_path / "blue.png", tmp_path / "red.png"
    Image.new("RGB", (80, 80), (128, 128, 128)).save(grey)
    Image.new("RGB", (80, 80), (20, 60, 220)).save(blue)
    Image.new("RGB", (80, 80), (220, 30, 30)).save(red)
    for seed in range(30):
        out = assets.make_key_image(tmp_path, [grey, blue, red], seed)
        assert out == tmp_path / "key.png"
        r, g, b = Image.open(out).convert("RGB").getpixel((5, 5))
        assert (r, g, b) != (128, 128, 128)  # never the dull grey one
    seen = set()
    for seed in range(30):
        assets.make_key_image(tmp_path, [grey, blue, red], seed)
        seen.add(Image.open(tmp_path / "key.png").convert("RGB").getpixel((5, 5)))
    assert len(seen) == 2  # both vivid candidates get picked
    assert assets.make_key_image(tmp_path, [tmp_path / "missing.png"], 1) is None
    assets.make_key_image(tmp_path, [grey], 1)
    assert Image.open(tmp_path / "key.png").convert("RGB").getpixel((5, 5)) == (128, 128, 128)  # only dull: still one


def test_render_bound_is_a_round_ceiling():
    import measure

    assert [measure.render_bound(s) for s in (36.6, 39.3, 40.0, 87.4, 125.0)] == [40, 40, 50, 90, 150]


def test_lint_catches_a_render_time_left_over_from_an_earlier_render(tmp_path):
    import lint

    day = tmp_path / "days" / "2026-11-06"
    day.mkdir(parents=True)
    facts = {
        "M-render": {"value": {"seconds": 36.6, "under": 40}, "say": "37 s"},
        "M-video": {"value": {"seconds": 19.2}, "say": "19 seconds"},
    }
    (day / "measured.json").write_text(json.dumps({"facts": facts}))

    def problems(x_text):
        (day / "caption.json").write_text(json.dumps({"x": {"text": x_text}, "youtube": {"title": "t"}}))
        return lint.timing_problems(day)

    assert problems("A 19 s Short. Rendered in 39 s on a 4-core CPU.") == []  # within 15%; 19 s is the length
    assert problems("Rendered in under 40 seconds.") == []
    assert problems("Rendered in 30 s.") and problems("Rendered in 45 s.")  # stale or rounded far off
    assert problems("Rendered in under 35 seconds.")  # the bound must hold


def test_playbook_commit_rule_allows_the_product_pr_only():
    # Promo state (day files, logs, videos) never goes to funkbox; the daily product PR (step 5) is the one exception.
    pb = (ROOT / "promo" / "PLAYBOOK.md").read_text()
    assert "never commit anything for the promo to funkbox" not in pb
    assert "never commit promo state to funkbox" in pb
    assert "step 5" in pb and "product PR" in pb


# --------------------------------------------------------------------------- voiceover: lint rule 7 and hear.py
def test_hear_compares_letters_and_digits_only():
    import hear

    assert hear.similarity("Made with funkbox.", "Made with funk box") == 1.0
    assert hear.similarity("One copy deck.", "1 Copy Deck") >= hear.MIN_SIMILARITY - 0.15  # numerals differ a bit
    assert hear.similarity("Every caption comes from this file", "Every caption comes from this file.") == 1.0
    assert hear.similarity("Free and open source", "Free credits forever") < hear.MIN_SIMILARITY
    assert hear.similarity("", "anything") == 0.0


def _vo_day(tmp_path, *, voiceover=True, mode="kokoro", voice="kokoro:af_heart", exact=True, heard=None):
    import hear

    d = tmp_path / "2026-11-20"
    d.mkdir(parents=True)
    (d / "reel.json").write_text(json.dumps({"audio": {"voiceover": voiceover}}))
    (d / "final.mp4").write_bytes(b"video bytes")
    entries = [{"kind": "caption", "copy_id": "hook", "text_exact": True}]
    entries.append({"kind": "voiceover", "copy_id": "hook", "text": "Hello there", "text_exact": exact})
    (d / "final.text_audit.json").write_text(json.dumps({"tts": {"mode": mode, "voice": voice}, "entries": entries}))
    if heard is not None:
        heard.setdefault("video_sha256", hear.sha256(d / "final.mp4"))
        (d / "heard.json").write_text(json.dumps(heard))
    return d


def test_lint_voiceover_rules(tmp_path):
    import lint

    good = {"ok": True, "lines": [{"copy_id": "hook", "expected": "Hello there", "heard": "Hello there.", "ok": True}]}
    assert lint.voiceover_problems(_vo_day(tmp_path / "a", heard=dict(good))) == []
    assert lint.voiceover_problems(_vo_day(tmp_path / "b", voiceover=False)) == []  # nothing to check
    assert any("real local voice" in p for p in lint.voiceover_problems(_vo_day(tmp_path / "c", mode="stub")))
    assert any("approved" in p for p in lint.voiceover_problems(_vo_day(tmp_path / "d", voice="kokoro:xx_new")))
    assert any(
        "not exact" in p for p in lint.voiceover_problems(_vo_day(tmp_path / "e", exact=False, heard=dict(good)))
    )
    assert any("no heard.json" in p for p in lint.voiceover_problems(_vo_day(tmp_path / "f")))
    stale = dict(good, video_sha256="0" * 64)
    assert any("another render" in p for p in lint.voiceover_problems(_vo_day(tmp_path / "g", heard=stale)))
    miss = {"ok": False, "lines": [{"copy_id": "hook", "expected": "Hello there", "heard": "Yellow hair", "ok": False}]}
    probs = lint.voiceover_problems(_vo_day(tmp_path / "h", heard=miss))
    assert any("'Yellow hair'" in p for p in probs)


def test_measure_counts_spoken_lines_apart_and_m_voice_needs_this_render(tmp_path):
    import hear
    import measure

    d = tmp_path / "2026-11-20"
    d.mkdir()
    (d / "final.mp4").write_bytes(b"v")
    entries = [{"kind": "caption"}, {"kind": "caption"}, {"kind": "voiceover"}]
    (d / "final.text_audit.json").write_text(
        json.dumps({"ok": True, "tts": {"mode": "kokoro", "voice": "kokoro:af_heart"}, "entries": entries})
    )
    a = measure.audit(d)
    assert (
        a["value"] == {"strings": 2, "spoken": 1, "ok": True} and "2 on-screen strings and 1 spoken lines" in a["say"]
    )
    assert measure.voice(d) is None  # no heard.json yet
    heard = {"video_sha256": hear.sha256(d / "final.mp4"), "ok": True, "lines": [{"ok": True}]}
    (d / "heard.json").write_text(json.dumps(heard))
    v = measure.voice(d)
    assert v["value"]["heard_ok"] and "kokoro:af_heart" in v["say"]
    (d / "final.mp4").write_bytes(b"another render")
    assert measure.voice(d) is None


# --------------------------------------------------------------------------- Instagram (through Buffer)
IG_CAP = {**GOOD_CAP, "instagram": {"text": "Made with funkbox from one prompt. Free and local: IsraelWebDev/funkbox"}}
IG_CHAN = [{"id": "c-ig", "service": "instagram", "isQueuePaused": False}]


def _youtube_is_up(day):
    post.LOG.write_text(
        json.dumps({"date": "2026-10-29", "platform": "youtube", "ok": True, "day": day.name, "url": "yt"}) + "\n"
    )


def test_instagram_caption_limit():
    assert post.caption_problems({**GOOD_CAP, "instagram": {"text": "a" * 2201}})
    assert not post.caption_problems({**GOOD_CAP, "instagram": {"text": "a" * 2200}})


def test_instagram_is_off_until_enabled(day, monkeypatch, capsys):
    review.write(day, "PASS", "reviewer agent", "ok")
    monkeypatch.setenv("BUFFER_AUTH", "proxy")
    _youtube_is_up(day)
    fake = FakeBuffer(chans=IG_CHAN)
    monkeypatch.setattr(post, "_http", fake)
    assert post.run(day, ["instagram"], today="2026-10-29") == 0
    out = capsys.readouterr().out
    assert "DRY RUN" in out and "PROMO_INSTAGRAM=1" in out
    assert not fake.reqs  # nothing sent, not even a channel lookup


def test_instagram_reel_carries_the_reviewed_instagram_caption(day, monkeypatch, capsys):
    (day / "caption.json").write_text(json.dumps(IG_CAP))
    review.write(day, "PASS", "reviewer agent", "ok")
    monkeypatch.setenv("BUFFER_AUTH", "proxy")
    monkeypatch.setenv("PROMO_INSTAGRAM", "1")
    monkeypatch.setattr(post.time, "sleep", lambda s: None)
    monkeypatch.setattr(post, "VIDEO_URL_BASE", "https://raw.example/pending/main/")
    _youtube_is_up(day)
    fake, size = FakeBuffer(chans=IG_CHAN), str((day / "final.mp4").stat().st_size)

    def http(method, url, **kw):
        if method == "HEAD":
            return (200, {"Content-Length": size}, b"") if url.endswith(f"{day.name}.mp4") else (404, {}, b"")
        return fake(method, url, **kw)

    monkeypatch.setattr(post, "_http", http)
    assert post.run(day, ["instagram"], today="2026-10-29") == 0
    sent = next(r for r in fake.reqs if "createPost" in r["query"])["variables"]["input"]
    assert sent["text"] == IG_CAP["instagram"]["text"]  # the reviewed words, no link appended
    assert sent["metadata"] == {"instagram": {"type": "reel", "shouldShareToFeed": True}}
    assert sent["assets"] == [{"video": {"url": f"https://raw.example/pending/main/{day.name}.mp4"}}]
    entry = json.loads(post.LOG.read_text().splitlines()[-1])
    assert entry["platform"] == "instagram" and entry["ok"] and entry["media"] == "video"


def test_instagram_is_skipped_without_a_public_video(day, monkeypatch, capsys):
    review.write(day, "PASS", "reviewer agent", "ok")
    monkeypatch.setenv("BUFFER_AUTH", "proxy")
    monkeypatch.setenv("PROMO_INSTAGRAM", "1")
    _youtube_is_up(day)
    fake = FakeBuffer(chans=IG_CHAN)
    monkeypatch.setattr(post, "_http", fake)
    assert post.run(day, ["instagram"], today="2026-10-29") == 0  # no public copy: nothing sent, not an error
    assert "public URL" in capsys.readouterr().out
    assert not any("createPost" in r["query"] for r in fake.reqs)


def test_instagram_caption_must_not_carry_a_url():
    bad = {**GOOD_CAP, "instagram": {"text": "Free: https://github.com/IsraelWebDev/funkbox"}}
    assert any("instagram.text" in p for p in post.caption_problems(bad))
    assert not post.caption_problems(IG_CAP)


def test_instagram_waits_minutes_for_the_reel_link(monkeypatch):
    monkeypatch.setenv("BUFFER_AUTH", "proxy")
    sleeps = []
    monkeypatch.setattr(post.time, "sleep", sleeps.append)
    fake = FakeBuffer(status="sending", chans=IG_CHAN)
    monkeypatch.setattr(post, "_http", fake)
    res = post.buffer_post("instagram", IG_CAP, None, "https://raw.example/d.mp4")
    assert res["url"] == "buffer:p1" and len(sleeps) == 60  # still processing after 5 minutes: logged by id
    sleeps.clear()
    monkeypatch.setattr(post, "_http", FakeBuffer(status="sending", chans=[{**IG_CHAN[0], "service": "twitter"}]))
    post.buffer_post("x", IG_CAP, "https://youtube.com/shorts/a", None)
    assert len(sleeps) == 12  # a text post still gets one minute


def test_fill_links_swaps_buffer_ids_for_real_links(monkeypatch, tmp_path):
    monkeypatch.setenv("BUFFER_AUTH", "proxy")
    log = tmp_path / "posts.jsonl"
    rows = [
        {"day": "d1", "platform": "instagram", "ok": True, "url": "buffer:p1"},
        {"day": "d1", "platform": "youtube", "ok": True, "url": "https://youtube.com/shorts/a"},
        {"day": "d0", "platform": "instagram", "ok": False, "url": "buffer:p0"},
    ]
    log.write_text("".join(json.dumps(r) + "\n" for r in rows))
    monkeypatch.setattr(post, "LOG", log)
    monkeypatch.setattr(post, "_http", FakeBuffer(status="sent"))
    assert post.fill_links() == 1
    out = [json.loads(x) for x in log.read_text().splitlines()]
    assert out[0]["url"] == "https://x.com/funkbox/status/9"
    assert out[1:] == rows[1:]  # other entries and failed posts are left as they were
    monkeypatch.setattr(post, "_http", FakeBuffer(status="sending"))
    before = log.read_text()
    assert post.fill_links() == 0 and log.read_text() == before
