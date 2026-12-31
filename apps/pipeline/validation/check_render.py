"""Measure a rendered edit the way the reference reels were measured, and set it against them.

  uv run python apps/pipeline/validation/check_render.py [VIDEO]
      [--edit output/edit] [--analysis output/analysis]

VIDEO is a preview: a render without --1080 and --4k.

Every frame of the render: the main face (YuNet on a half-size frame, as the style analysis
measured the references). With the edit's cut.json saying where the cuts are (the render's own
timeline, worked out the same way), and the analysis for the words and levels of the recording, it
reports:

- rhythm: shots per minute, shot lengths, framing levels (median face width per shot), cut types
  (face width on the first frame after a cut over the last one before it: >= 1.15 punch in, <= 0.87
  punch out, else the same framing), eye line and horizontal eye position;
- stability: the crop's own movement inside shots (from the timeline: zero unless zooming), how
  much the eyes move on screen from frame to frame inside static shots (the presenter's own moves
  plus any the framing adds), how far they jump at cuts that keep the framing, and every zoom as
  planned and as drawn (each rendered frame matched against the recording's frame it came from: the
  scale between them is its zoom. An overlay that covers the presenter spoils the match: measure
  the zooms on a render of the edit without its overlays);
- sound: the source's level at every cut in time (should be silence), the pace, and a fresh
  transcription of the render set against the words of the picked takes, to find words lost,
  doubled or clipped at a cut.

Reference values: measured the same way on three finished reels, which are not in the repository
(apps/pipeline/README.md, "The edit against the reference reels"). Eye motion and eye jumps of the
references come from their static talking-head shots.
"""

from __future__ import annotations

import argparse
import difflib
import math
import re
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np
from reel_ir import Analysis, Cut, Scenes, models_dir, speech_model, with_own_shots
from reel_pipeline import audio, media
from reel_pipeline.asr import plan_chunks, transcribe
from reel_pipeline.config import Settings, load_settings
from reel_pipeline.cuts import syllables
from reel_pipeline.models import YUNET_FILE
from reel_pipeline.render import Timeline, TimelineShot, timeline
from reel_pipeline.script import normalize

LEVELS = [
    (0, 29, "wide"),
    (29, 35, "medium"),
    (35, 46, "close"),
    (46, 55, "tight"),
    (55, 101, "ecu"),
]
REF = {  # the three references
    "shots per minute": (
        "16-31 talking-head shots per minute of talking head (17-29 picture changes/min, inserts "
        "included)"
    ),
    "shot median s": "1.36-3.80",
    "shot p10-p90 s": "0.32-0.93 / 4.12-7.48",
    "longest shot s": "8.68-16.44",
    "levels": "close 48-73%, medium 26-42%, wide 0-12%, ECU 1-3%, tight 0-2% of talking-head time",
    "cut types in/out/same": "about a third each",
    "eye line": "43-45% (ECU ~41%)",
    "eyes across": "52-65% (single shots 34-75%)",
    "pace": "4.56-4.95 syllables/s",
    "loudness": "-15.4 to -15.6 LUFS",
    "eye motion": "median 3.8-4.4 px/frame, p90 10.2-11.1",
    "eye jump": "median 4.8-6.2% across, 0.6-1.9% down",
}


def level(fw: float) -> str:
    """The name of a framing level, by the width of the face (a share of the frame)."""
    return next(name for a, b, name in LEVELS if a <= fw * 100 < b)


def measure(video: Path, keep: set[int] = frozenset()) -> tuple[np.ndarray, dict[int, np.ndarray]]:
    """The main face on each frame: its width and eye midpoint, as shares of the frame.

    NaN where none is found. And the frames numbered in `keep`, in grey.
    """
    det = cv2.FaceDetectorYN.create(str(models_dir() / YUNET_FILE), "", (360, 640), 0.6, 0.3, 5)
    cap = cv2.VideoCapture(str(video))
    face, kept = [], {}
    while True:
        ok, f = cap.read()
        if not ok:
            break
        if len(face) in keep:
            kept[len(face)] = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        _, fs = det.detect(cv2.resize(f, (360, 640), interpolation=cv2.INTER_AREA))
        if fs is not None and len(fs):
            b = fs[np.argmax(fs[:, 2] * fs[:, 3])]
            face.append((b[2] / 360, (b[4] + b[6]) / 720, (b[5] + b[7]) / 1280))
        else:
            face.append((np.nan,) * 3)
    return np.array(face), kept


def zoom_drawn(tl: Timeline, s: TimelineShot, frames: list[np.ndarray]) -> np.ndarray:
    """The zoom that each rendered frame of shot `s` really has.

    ORB matches against the recording's frame it was drawn from, and the scale of the similarity
    between them.
    """
    from reel_pipeline.render import read_frames

    src, half = tl.source, (tl.source.width // 2, tl.source.height // 2)
    base = math.floor(s.start * src.fps + 1e-6)
    srcf = [
        cv2.cvtColor(cv2.resize(f, half, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        for f in read_frames(
            src.path, base / src.fps, int(np.ceil(s.frames * s.speed)) + 3, src.width, src.height
        )
    ]
    orb, bf = cv2.ORB_create(2000), cv2.BFMatcher(cv2.NORM_HAMMING)
    out = []
    for k, b in enumerate(frames):
        a = srcf[min(len(srcf) - 1, int(round((s.start + k * s.speed / tl.fps) * src.fps)) - base)]
        ka, da = orb.detectAndCompute(a, None)
        kb, db = orb.detectAndCompute(b, None)
        pairs = [
            p
            for p in bf.knnMatch(da, db, k=2)
            if len(p) == 2 and p[0].distance < 0.75 * p[1].distance
        ]
        m = None
        if len(pairs) >= 8:
            m, _ = cv2.estimateAffinePartial2D(
                np.float32([ka[p[0].queryIdx].pt for p in pairs]),
                np.float32([kb[p[0].trainIdx].pt for p in pairs]),
                method=cv2.RANSAC,
            )
        out.append(np.hypot(m[0, 0], m[1, 0]) * half[0] / tl.width if m is not None else np.nan)
    return np.array(out)


def crop_track(tl: Timeline) -> np.ndarray:
    """The crop window's centre and width per output frame, in output pixels of a zoom-1 frame."""
    from reel_pipeline.render import crop_at

    out = []
    for s in tl.shots:
        for k in range(s.frames):
            c = crop_at(s, s.start + k * s.speed / tl.fps)
            out.append((c.x * tl.width, c.y * tl.height, tl.width / c.zoom))
    return np.array(out)


def words_of_edit(a: Analysis, sc: Scenes, tl: Timeline) -> list:
    """Every word of the picked takes, in edit order.

    That is what the edit must say: cutting only removes silence.
    """
    takes = {(s.id, t.take): t for s in sc.scenes for t in s.takes + s.excluded}
    out, seen = [], []
    for s in tl.shots:
        if (s.scene, s.take) not in seen:
            seen.append((s.scene, s.take))
            t = takes[s.scene, s.take]
            out += [w for w in a.transcript.words if t.start <= (w.start + w.end) / 2 <= t.end]
    return out


def sound_of(video: Path, settings: Settings, asr: bool) -> tuple[float, float, list[str]]:
    """Where speech starts, how long the file runs after it ends (s), and what is heard.

    The last by a fresh transcription.
    """
    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "a.wav"
        media.extract_audio(video, wav)
        x, sr = media.read_wav(wav)
    env = audio.envelope_db(x, sr)
    aud = audio.analyse(x, sr, env, settings.min_pause_s)
    on = np.flatnonzero(env > aud.speech_threshold_db) * 0.01
    words = []
    if asr:
        t = transcribe(
            x,
            sr,
            plan_chunks(env, aud.speech_threshold_db, settings.asr_max_chunk_s),
            models_dir() / (settings.asr_model or speech_model("en")),
        )
        words = [w.text for w in t.words]
    return float(on[0]), len(env) * 0.01 - float(on[-1]) - 0.01, words


def main() -> None:
    """Measure the render, and print the report."""
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("video", nargs="?", type=Path, default=Path("output/reel.mp4"))
    ap.add_argument(
        "--edit",
        type=Path,
        default=Path("output/edit"),
        help="the edit that was rendered (default: output/edit)",
    )
    ap.add_argument(
        "--analysis",
        type=Path,
        default=Path("output/analysis"),
        help="its analysis (default: output/analysis)",
    )
    ap.add_argument("--no-asr", action="store_true", help="skip the transcription check")
    args = ap.parse_args()
    tl = timeline(
        with_own_shots(Cut.model_validate_json((args.edit / "cut.json").read_text()), args.edit)
    )
    a = Analysis.model_validate_json((args.analysis / "analysis.json").read_text())
    sc = Scenes.model_validate_json((args.analysis / "scenes.json").read_text())
    n = sum(s.frames for s in tl.shots)
    bounds = np.cumsum([0] + [s.frames for s in tl.shots])
    zooms = [i for i, s in enumerate(tl.shots) if s.crop_end is not None]
    face, kept = measure(args.video, {k for i in zooms for k in range(bounds[i], bounds[i + 1])})
    assert len(face) == n, f"the video has {len(face)} frames, the timeline {n}"
    rows: list[tuple[str, str, str]] = []
    dur = n / tl.fps

    # rhythm and framing
    lens = np.array([s.frames for s in tl.shots]) / tl.fps
    rows.append(
        (
            "shots per minute",
            f"{len(tl.shots) / dur * 60:.1f} ({len(tl.shots)} shots in {dur:.1f} s)",
            REF["shots per minute"],
        )
    )
    rows.append(("shot median s", f"{np.median(lens):.2f}", REF["shot median s"]))
    rows.append(
        (
            "shot p10-p90 s",
            f"{np.percentile(lens, 10):.2f} / {np.percentile(lens, 90):.2f}",
            REF["shot p10-p90 s"],
        )
    )
    rows.append(("longest shot s", f"{lens.max():.2f}", REF["longest shot s"]))
    per_shot, time_at = [], {}
    for i, s in enumerate(tl.shots):
        f = face[bounds[i] : bounds[i + 1]]
        med = np.nanmedian(f, axis=0)
        per_shot.append((f, med))
        if not np.isnan(med[0]):
            time_at[level(med[0])] = time_at.get(level(med[0]), 0) + s.frames / tl.fps
    rows.append(
        (
            "time per level",
            ", ".join(
                f"{k} {v / dur:.0%}" for k, v in sorted(time_at.items(), key=lambda kv: -kv[1])
            ),
            REF["levels"],
        )
    )
    kinds = []
    for i in range(1, len(tl.shots)):
        a1, b0 = per_shot[i - 1][0][-1, 0], per_shot[i][0][0, 0]
        r = b0 / a1 if a1 and b0 else np.nan
        kinds.append("in" if r >= 1.15 else "out" if r <= 0.87 else "same" if r == r else "?")
    rows.append(
        (
            "cut types in/out/same",
            "/".join(str(kinds.count(k)) for k in ("in", "out", "same"))
            + (f" ({kinds.count('?')} unmeasured)" if "?" in kinds else ""),
            REF["cut types in/out/same"],
        )
    )
    for name, col, ref in (
        ("eye line", 2, REF["eye line"]),
        ("eyes across", 1, REF["eyes across"]),
    ):
        by = {}
        for _, med in per_shot:
            if not np.isnan(med[0]):
                by.setdefault(level(med[0]), []).append(med[col])
        rows.append((name, ", ".join(f"{k} {np.median(v):.0%}" for k, v in by.items()), ref))

    # stability
    track = crop_track(tl)
    inside = np.ones(n, bool)
    inside[bounds[:-1]] = False  # a frame that starts a shot moves by the cut, not inside the shot
    zooming = np.zeros(n, bool)
    for i, s in enumerate(tl.shots):
        if s.crop_end is not None:
            zooming[bounds[i] : bounds[i + 1]] = True
    still = inside & ~zooming
    step = np.r_[0, np.abs(np.diff(track, axis=0)).max(axis=1)]
    rows.append(
        (
            "crop move inside static shots",
            f"max {step[still].max():.3f} px/frame over {still.sum()} frames",
            "none: the references' crops never move inside a shot",
        )
    )
    eye = np.r_[
        np.nan, np.nanmax(np.abs(np.diff(face[:, 1:] * (tl.width, tl.height), axis=0)), axis=1)
    ]
    rows.append(
        (
            "eye motion inside static shots",
            f"median {np.nanmedian(eye[still]):.2f} px/frame, "
            f"p90 {np.nanpercentile(eye[still], 90):.2f}",
            REF["eye motion"],
        )
    )
    jx, jy = [], []
    for i in range(1, len(tl.shots)):
        (_, m0), (_, m1) = per_shot[i - 1], per_shot[i]
        if kinds[i - 1] == "same" and not np.isnan(m0[0] + m1[0]):
            jx.append(abs(m1[1] - m0[1]))
            jy.append(abs(m1[2] - m0[2]))
    if jx:
        rows.append(
            (
                "eye jump at same-framing cuts",
                f"median {np.median(jx):.1%} across, {np.median(jy):.1%} down "
                f"(max {max(jx):.1%} / {max(jy):.1%}, {len(jx)} cuts)",
                REF["eye jump"],
            )
        )
    for i in zooms:
        s = tl.shots[i]
        w = track[bounds[i] : bounds[i + 1], 2]
        z0 = next(k for k in range(len(w) - 1) if w[k + 1] < w[k] - 1e-9)  # where the zoom starts
        drawn = zoom_drawn(tl, s, [kept[k] for k in range(bounds[i], bounds[i + 1])])
        planned = tl.width / w
        off = np.nanmax(np.abs(drawn / planned - 1))
        back = int((np.diff(drawn[z0:]) < -0.005 * drawn[z0:-1]).sum())
        rate = -np.diff(w) / w[1:]  # zoom-in per frame, as a share
        moving = rate[rate > 1e-6]
        one_way = bool((np.diff(w) <= 1e-9).all())
        rows.append(
            (
                f"zoom in shot {i + 1} ({s.scene})",
                f"x{w[0] / w[-1]:.2f} over {len(moving) / tl.fps:.2f} s, "
                f"{moving.min() * 100:.2f}->{moving.max() * 100:.2f} %/frame, "
                f"{'one way' if one_way else 'REVERSES'}, ends on a cut; as drawn: "
                f"x{drawn[-1] / drawn[z0]:.2f}, within {off:.1%} of the plan, {back} frame(s) "
                "stepping back by > 0.5%",
                "0-3 per reel; 0.7 %/frame linear, 1.4->3.8 ease-in; always ends on a cut",
            )
        )

    # sound
    env = np.load(args.analysis / "audio_envelope.npy")
    thr = a.audio.speech_threshold_db
    lvl = []
    for p, s in zip(tl.shots, tl.shots[1:]):
        if abs(p.end - s.start) > 1e-3:  # a cut in time: both sides should be silence
            lvl += [float(audio.window(env, t - 0.01, t + 0.01).max()) for t in (p.end, s.start)]
    if lvl:
        rows.append(
            (
                "source level at cuts in time",
                f"max {max(lvl):.1f} dB, {sum(x > thr for x in lvl)} of {len(lvl)} "
                f"cut points above the speech threshold ({thr:.1f} dB)",
                "cuts at word boundaries",
            )
        )
    want = words_of_edit(a, sc, tl)
    rows.append(
        ("pace", f"{syllables(' '.join(w.text for w in want)) / dur:.2f} syllables/s", REF["pace"])
    )
    first, tail, got = sound_of(args.video, load_settings(None), not args.no_asr)
    rows.append(
        (
            "speech starts / file runs on after it",
            f"{first:.2f} s / {tail:.2f} s",
            "0.02-0.08 s / 0.14-0.24 s, measured the same way",
        )
    )
    loud = subprocess.run(
        ["ffmpeg", "-nostats", "-i", str(args.video), "-af", "ebur128", "-f", "null", "-"],
        capture_output=True,
        text=True,
    ).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", loud)
    rows.append(("loudness", f"{m[-1]} LUFS" if m else "?", REF["loudness"]))
    if not args.no_asr:
        x = [(tok, w) for w in want for tok in normalize(w.text)]
        y = [tok for w in got for tok in normalize(w)]
        sm = difflib.SequenceMatcher(a=[t for t, _ in x], b=y, autojunk=False)
        rows.append(
            (
                "words: edit vs its transcription",
                f"{sm.ratio():.1%} match; {len(x)} words in the edit, {len(y)} heard",
                "every word once, none clipped",
            )
        )
        edges = [
            t
            for p, s in zip(tl.shots, tl.shots[1:])
            if abs(p.end - s.start) > 1e-3
            for t in (p.end, s.start)
        ]
        for op, i0, i1, j0, j1 in sm.get_opcodes():
            if op == "equal":
                continue
            ws = [w for _, w in x[max(0, i0 - (op == "insert")) : max(i1, i0 + 1)]]
            gap = min(
                (min(abs(e - w.start), abs(e - w.end)) for e in edges for w in ws), default=99
            )
            rows.append(
                (
                    "  differs",
                    f"{op}: '{' '.join(t for t, _ in x[i0:i1])}' -> '{' '.join(y[j0:j1])}' at "
                    f"{ws[0].start:.2f} s of the recording, {gap:.2f} s from the nearest cut in "
                    "time",
                    "",
                )
            )

    w0 = max(len(r[0]) for r in rows)
    for name, val, ref in rows:
        print(f"{name:<{w0}}  {val}" + (f"   [references: {ref}]" if ref and ref != "-" else ""))


if __name__ == "__main__":
    main()
