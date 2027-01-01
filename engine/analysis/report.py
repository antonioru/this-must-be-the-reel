"""Human-facing reports built from analysis.json, for checking detection against the video.

takes.csv, boundaries.csv
    One row per take, and one per boundary (all four kinds).
timeline.md
    Chronological: takes, boundaries with evidence, off-script speech.
passages.md
    Script paragraph → passages → ranked takes, plus the review list.
sheets/passage_G*.jpg
    Every take of a passage: frames at start, 25/50/75 %, end.
sheets/boundaries_*.jpg
    Every take boundary: last frame before, gap middle, first frame after.
review.html
    The video with clickable takes and boundaries (play a take, hear a cut).
"""

from __future__ import annotations

import csv
import html
import json
import logging
from pathlib import Path

import cv2
import numpy as np

from engine import ffmpeg
from shared import Analysis, Boundary, Take, VisualAnalysis

log = logging.getLogger(__name__)

THUMB_W = 180
LABEL_H = 34


def ts(t: float) -> str:
    """A time as people read it: minutes, and seconds to the hundredth."""
    return f"{int(t // 60)}:{t % 60:05.2f}"


def write_all(a: Analysis, vis: VisualAnalysis, out: Path) -> None:
    """Write every report of an analysis into the folder `out`."""
    out.mkdir(parents=True, exist_ok=True)
    _takes_csv(a, out / "takes.csv")
    _boundaries_csv(a, out / "boundaries.csv")
    (out / "timeline.md").write_text(_timeline(a))
    (out / "passages.md").write_text(_passages(a))
    _sheets(a, out / "sheets")
    (out / "review.html").write_text(_html(a))
    log.info("reports written to %s", out)


# ---------- tables ----------


def _takes_csv(a: Analysis, path: Path) -> None:
    rank = {(c.take, g.id): (c.rank, c.score) for g in a.groups for c in g.candidates}
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        metric_keys = list(a.takes[0].metrics.model_dump()) if a.takes else []
        w.writerow(
            [
                "take",
                "kind",
                "groups",
                "paragraphs",
                "start",
                "end",
                "start_frame",
                "end_frame",
                "asr_start",
                "asr_end",
                "rank",
                "score",
                *metric_keys,
                "flags",
                "text",
            ]
        )
        for t in a.takes:
            r = [rank.get((t.id, g)) for g in t.groups]
            w.writerow(
                [
                    t.id,
                    t.kind,
                    " ".join(t.groups),
                    " ".join(t.paragraphs),
                    t.start,
                    t.end,
                    t.start_frame,
                    t.end_frame,
                    t.asr_start,
                    t.asr_end,
                    " ".join(str(x[0]) for x in r if x),
                    " ".join(f"{x[1]:.3f}" for x in r if x),
                    *t.metrics.model_dump().values(),
                    "; ".join(t.flags),
                    t.text,
                ]
            )


def _boundaries_csv(a: Analysis, path: Path) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "kind",
                "subtype",
                "start",
                "end",
                "frame",
                "confidence",
                "needs_review",
                "before",
                "after",
                "evidence",
            ]
        )
        for b in a.boundaries:
            w.writerow(
                [
                    b.kind,
                    b.subtype,
                    b.start,
                    b.end,
                    b.frame,
                    b.confidence,
                    b.needs_review,
                    b.before,
                    b.after,
                    json.dumps(b.evidence),
                ]
            )


# ---------- markdown ----------


def _summary(a: Analysis) -> list[str]:
    kinds = [t.kind for t in a.takes]
    src = a.source
    cuts = len(a.shots) - 1
    return [
        f"Source: `{Path(src.path).name}` {src.width}x{src.height} @ {src.fps:g} fps, "
        f"{src.duration_s:.1f}s ({src.encoder or 'unknown encoder'})",
        f"Physical shots: {len(a.shots)} ({'no camera cuts' if cuts == 0 else f'{cuts} cut(s)'}); "
        f"take gap {a.take_gap_s:.2f}s ({a.take_gap_source})",
        f"Takes: {len(a.takes)} ({kinds.count('complete')} complete, {kinds.count('partial')} "
        f"partial, {kinds.count('false_start')} false starts) in {len(a.groups)} passages; "
        f"{sum(b.kind == 'take' for b in a.boundaries)} take boundaries; {len(a.off_script)} "
        f"off-script remarks; {len(a.review)} items to review",
    ]


def _evidence(b: Boundary) -> str:
    e = b.evidence
    parts = [f"pause {e['pause_s']}s" if e.get("pause_s") is not None else ""]
    jump = e.get("script_jump")
    if isinstance(jump, int):
        parts.append(
            f"restart {-jump} word(s) back"
            if jump < 0
            else "continues"
            if jump == 0
            else f"skips {jump} word(s)"
        )
    if e.get("break_at_restart"):
        parts.append(f"at {e['break_at_restart']} start")
    if e.get("offscript_between"):
        parts.append(f'remark "{e["offscript_between"]}"')
    shift = e.get("face_shift")
    if isinstance(shift, float) and shift:
        parts.append(f"face moved {shift:.0%} of frame")
    return ", ".join(p for p in parts if p)


def _timeline(a: Analysis) -> str:
    lines = [
        f"# Timeline: {Path(a.source.path).name}",
        "",
        *[f"- {s}" for s in _summary(a)],
        "",
        "Legend: **T** take (with its passage and preliminary rank), ⟂ take boundary, "
        "~ repair/continuation kept inside a take, ✎ off-script speech, ⚠ needs review.",
        "",
    ]
    rank = {c.take: (g.id, c.rank) for g in a.groups for c in g.candidates}
    events: list[tuple[float, int, str]] = []
    for t in a.takes:
        g, r = rank.get(t.id, ("?", 0))
        warn = " ⚠" if t.kind != "complete" or any("wording" in f for f in t.flags) else ""
        events.append(
            (
                t.start,
                1,
                f"**{t.id}** `{ts(t.start)}–{ts(t.end)}` {t.kind}, {'/'.join(t.groups)} "
                f"rank {r} ({t.metrics.duration_s:.1f}s){warn}  \n    “{t.text}”"
                + (f"  \n    _{'; '.join(t.flags)}_" if t.flags else ""),
            )
        )
    for b in a.boundaries:
        if b.kind == "take":
            events.append(
                (
                    b.start,
                    0,
                    f"⟂ `{ts(b.start)}–{ts(b.end)}` **{b.subtype}** {b.before}→{b.after}, "
                    f"confidence {b.confidence:.2f}{' ⚠' if b.needs_review else ''}: "
                    f"{_evidence(b)}",
                )
            )
        elif b.kind == "speech" and b.subtype != "pause":
            events.append(
                (
                    b.start,
                    2,
                    f"~ `{ts(b.start)}` {b.subtype} inside {b.before} "
                    f"(confidence {b.confidence:.2f}): {_evidence(b)}",
                )
            )
        elif b.kind == "shot":
            events.append(
                (b.start, 0, f"▮ `{ts(b.start)}` physical cut ({b.evidence.get('detector')})")
            )
    for o in a.off_script:
        events.append(
            (
                o.start,
                3,
                f"✎ `{ts(o.start)}–{ts(o.end)}` "
                f"off-script{f' inside {o.inside}' if o.inside else ''}: “{o.text}” (ASR "
                f"confidence {o.conf:.2f})",
            )
        )
    events.sort(key=lambda e: (e[0], e[1]))
    lines += [f"- {text}" for _, _, text in events]
    return "\n".join(lines) + "\n"


def _passages(a: Analysis) -> str:
    lines = [
        "# Script → takes",
        "",
        *[f"- {s}" for s in _summary(a)],
        "",
        "Passages are the parts of the script the presenter actually repeated, so they can be a "
        "whole paragraph or part of a sentence. Ranks are preliminary "
        "(engine/analysis/rank_takes.py); nothing is discarded.",
        "",
    ]
    by_take = {t.id: t for t in a.takes}
    for p in a.script.paragraphs:
        lines += [f"## {p.id}{f' ({p.section})' if p.section else ''}", "", f"> {p.text}", ""]
        for g in [g for g in a.groups if p.id in g.paragraphs]:
            if g.paragraphs[0] != p.id:
                lines += [f"_{g.id} continues from {g.paragraphs[0]}._", ""]
                continue
            best = f"preliminary pick **{g.best}**" + (
                f" (margin {g.margin:.3f})" if g.margin is not None else ""
            )
            lines += [
                f"### {g.id}: script words {g.script_tokens[0]}–{g.script_tokens[1]} "
                f"({', '.join(g.sentences)}), {len(g.candidates)} takes, {best}",
                "",
                f"Script: “{g.script_text}”",
                "",
            ]
            if g.flags:
                lines += [f"⚠ {f}" for f in g.flags] + [""]
            lines += [
                "| rank | take | time | kind | score | cover | fidelity | conf | pause | notes | "
                "said |",
                "|---|---|---|---|---|---|---|---|---|---|---|",
            ]
            for c in g.candidates:
                t: Take = by_take[c.take]
                lines.append(
                    f"| {c.rank} | {'**' + c.take + '**' if c.take == g.best else c.take} | "
                    f"{ts(c.start)}–{ts(c.end)} | {t.kind} | {c.score:.3f} | {c.coverage:.0%} | "
                    f"{c.fidelity:.0%} | {t.metrics.asr_conf_mean:.2f} | "
                    f"{t.metrics.longest_pause_s:.1f}s | {'; '.join(c.flags + t.flags)} | "
                    f"{c.text} |"
                )
            lines.append("")
    lines += ["## Review", ""]
    lines += [f"- `{ts(r.time)}` {r.ref}: {r.reason}" for r in a.review] or ["- nothing flagged"]
    lines += ["", "## Off-script speech", ""]
    lines += [
        f"- `{ts(o.start)}` “{o.text}”{f' (inside {o.inside})' if o.inside else ''}"
        for o in a.off_script
    ]
    return "\n".join(lines) + "\n"


# ---------- contact sheets ----------


def _label(
    img: np.ndarray, lines: list[str], color: tuple[int, int, int] = (255, 255, 255)
) -> np.ndarray:
    bar = np.zeros((LABEL_H, img.shape[1], 3), np.uint8)
    for i, line in enumerate(lines[:2]):
        cv2.putText(
            bar, line, (4, 14 + 15 * i), cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1, cv2.LINE_AA
        )
    return np.vstack([img, bar])


def _grid(tiles: list[np.ndarray], cols: int) -> np.ndarray:
    h = max(t.shape[0] for t in tiles)
    w = max(t.shape[1] for t in tiles)
    pad = [
        cv2.copyMakeBorder(t, 0, h - t.shape[0], 0, w - t.shape[1], cv2.BORDER_CONSTANT)
        for t in tiles
    ]
    pad += [np.zeros_like(pad[0])] * (-len(pad) % cols)
    rows = [np.hstack(pad[i : i + cols]) for i in range(0, len(pad), cols)]
    return np.vstack(rows)


def _sheets(a: Analysis, out: Path) -> None:
    out.mkdir(exist_ok=True)
    for old in out.glob("*.jpg"):
        old.unlink()
    fps = a.source.fps
    wanted: dict[int, None] = {}
    take_frames: dict[str, list[int]] = {}
    for t in a.takes:
        fr = [
            a.source.frame_at(t.start + (t.end - t.start) * q) for q in (0.0, 0.25, 0.5, 0.75, 1.0)
        ]
        fr[0] = a.source.frame_at(t.start + 0.12)  # just after the first word starts
        fr[-1] = a.source.frame_at(t.end - 0.12)
        take_frames[t.id] = fr
        wanted.update(dict.fromkeys(fr))
    take_bounds = [b for b in a.boundaries if b.kind in ("take", "shot")]
    bound_frames: list[list[int]] = []
    for b in take_bounds:
        fr = [
            a.source.frame_at(b.start - 0.12),
            a.source.frame_at((b.start + b.end) / 2),
            a.source.frame_at(b.end + 0.12),
        ]
        bound_frames.append(fr)
        wanted.update(dict.fromkeys(fr))
    size = ffmpeg.analysis_size(a.source, THUMB_W)
    frames: dict[int, np.ndarray] = {}
    for i, frame in enumerate(ffmpeg.iter_frames(Path(a.source.path), size)):
        if i in wanted:
            frames[i] = frame.copy()
        if len(frames) == len(wanted):
            break

    rank = {(c.take, g.id): c.rank for g in a.groups for c in g.candidates}
    for g in a.groups:
        rows = []
        for c in g.candidates:
            t = next(t for t in a.takes if t.id == c.take)
            tiles = [
                _label(
                    frames[f],
                    [f"{t.id} {ts(f / fps)}", f"{t.kind} r{rank[(t.id, g.id)]}" if j == 0 else ""],
                )
                for j, f in enumerate(take_frames[t.id])
            ]
            rows.append(np.hstack(tiles))
        (out / f"passage_{g.id}.jpg").write_bytes(
            cv2.imencode(".jpg", np.vstack(rows), [cv2.IMWRITE_JPEG_QUALITY, 85])[1]
        )

    tiles = []
    for b, fr in zip(take_bounds, bound_frames):
        color = (80, 80, 255) if b.needs_review else (255, 255, 255)
        names = ["before", "gap", "after"]
        trip = [
            _label(
                frames[f],
                [
                    f"{names[j]} {ts(f / fps)}",
                    f"{b.before}>{b.after} {b.subtype} {b.confidence:.2f}" if j == 0 else "",
                ],
                color,
            )
            for j, f in enumerate(fr)
        ]
        tiles.append(cv2.copyMakeBorder(np.hstack(trip), 4, 4, 4, 4, cv2.BORDER_CONSTANT))
    per_sheet = 12
    for n in range(0, len(tiles), per_sheet):
        sheet = _grid(tiles[n : n + per_sheet], cols=3)
        (out / f"boundaries_{n // per_sheet + 1}.jpg").write_bytes(
            cv2.imencode(".jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])[1]
        )


# ---------- interactive review ----------


def _html(a: Analysis) -> str:
    # Windows has no relative way from one drive to another
    video = Path(a.source.path).absolute().as_uri()
    rows = []
    rank = {c.take: (g.id, c.rank, c.score) for g in a.groups for c in g.candidates}
    for t in a.takes:
        g, r, s = rank.get(t.id, ("", 0, 0.0))
        rows.append(
            f'<tr class="{t.kind}"><td><button onclick="play({t.start},{t.end})">▶ '
            f"{t.id}</button></td>"
            f"<td>{ts(t.start)}–{ts(t.end)}</td><td>{g}</td><td>{t.kind}</td><td>{r}</td><td>{s:.3f}</td>"
            f"<td>{html.escape('; '.join(t.flags))}</td><td>{html.escape(t.text)}</td></tr>"
        )
    bounds = []
    for b in a.boundaries:
        if b.kind in ("take", "shot") or (b.kind == "speech" and b.subtype != "pause"):
            bounds.append(
                f'<tr class="{"review" if b.needs_review else ""}"><td><button '
                f'onclick="play({max(0, b.start - 2)},{b.end + 2})">▶ '
                f"hear</button></td><td>{ts(b.start)}–{ts(b.end)}</td><td>{b.kind}</td>"
                f"<td>{b.subtype}</td><td>{b.before}→{b.after}</td><td>{b.confidence:.2f}</td>"
                f"<td>{html.escape(_evidence(b))}</td></tr>"
            )
    summary = "".join(f"<li>{html.escape(s)}</li>" for s in _summary(a))
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Takes: \
{html.escape(Path(a.source.path).name)}</title>
<style>
body{{font:13px/1.4 system-ui,sans-serif;margin:0;display:grid;grid-template-columns:300px \
1fr;height:100vh}}
video{{width:300px;background:#000}} aside{{padding:8px;border-right:1px solid #ccc}} \
main{{overflow:auto;padding:8px 16px}}
table{{border-collapse:collapse;width:100%;margin-bottom:24px}} td,th{{border-bottom:1px solid \
#eee;padding:3px 6px;text-align:left;vertical-align:top}}
tr.false_start,tr.partial{{color:#777}} tr.review{{background:#fff3cd}} \
button{{white-space:nowrap}}
#now{{font:600 15px monospace;margin:6px 0}}
</style></head><body>
<aside><video id="v" src="{html.escape(video)}" controls preload="metadata"></video><div \
id="now"></div>
<label><input type="checkbox" id="stop" checked> stop at the end of a take</label>
<ul>{summary}</ul><p>Space: play/pause · ←/→: ±1 s · ,/.: ±1 frame</p></aside>
<main><h2>Takes</h2><table><tr><th></th><th>time</th><th>passage</th><th>kind</th><th>rank</th><th>score</th><th>flags</th><th>said</th></tr>
{"".join(rows)}</table>
<h2>Boundaries</h2><table><tr><th></th><th>gap</th><th>kind</th><th>type</th><th>between</th><th>conf</th><th>evidence</th></tr>
{"".join(bounds)}</table></main>
<script>
const v=document.getElementById('v'),now=document.getElementById('now');let until=null;const \
fps={a.source.fps};
function play(a,b){{until=b;const go=()=>{{v.currentTime=a;v.play();}};
v.readyState>=1?go():v.addEventListener('loadedmetadata',go,{{once:true}});}}
v.ontimeupdate=()=>{{now.textContent=Math.floor(v.currentTime/60)+':'\
+(v.currentTime%60).toFixed(2).padStart(5,'0')+'  frame '+Math.round(v.currentTime*fps);
if(until!==null&&document.getElementById('stop').checked&&v.currentTime>=until){{v.pause();until=null;}}}};
document.onkeydown=e=>{{if(e.key===' '){{e.preventDefault();v.paused?v.play():v.pause();}}
if(e.key==='ArrowLeft')v.currentTime-=1;if(e.key==='ArrowRight')v.currentTime+=1;
if(e.key===',')v.currentTime-=1/fps;if(e.key==='.')v.currentTime+=1/fps;}};
</script></body></html>
"""
