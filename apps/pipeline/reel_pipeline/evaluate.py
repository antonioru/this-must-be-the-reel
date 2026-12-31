"""Compare analysis.json with an annotated ground truth, or with another analysis.json.

One of the same recording: it shows how far an analysis without a script is from the one with it.

The ground truth is a JSON file, with times in seconds of the recording:

{"annotator": who made it, "verified_by_human": true or false,
 "takes": [{"start", "end", "passage", "kind": "complete" or "partial", "said"}],
 "off_script": [{"start", "end", "text"}], "camera_cuts": [times]}

`passage` is a name of your own for what is said, the same for each take of it.
"""

from __future__ import annotations

import json
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

import numpy as np
from reel_ir import Analysis


def _iou(a0: float, a1: float, b0: float, b1: float) -> float:
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    return inter / max(1e-9, max(a1, b1) - min(a0, b0))


def _ratio(n: int, d: int) -> str:
    return f"{n}/{d} ({n / d:.1%})" if d else "n/a"


def _stats(x: list[float]) -> str:
    if not x:
        return "n/a"
    a = np.abs(x)
    return f"median {np.median(a):.2f}s, p90 {np.percentile(a, 90):.2f}s, max {a.max():.2f}s"


def _as_truth(b: Analysis) -> dict:
    return {
        "annotator": f"the analysis with {b.script.path}: another run, no ground truth",
        "takes": [
            {
                "start": t.asr_start,
                "end": t.asr_end,
                "passage": t.groups,
                "kind": t.kind,
                "said": t.text,
            }
            for t in b.takes
        ],
        "off_script": [{"start": o.start, "end": o.end, "text": o.text} for o in b.off_script],
        "camera_cuts": [x.start for x in b.boundaries if x.kind == "shot"],
    }


def evaluate(analysis_path: Path, truth_path: Path, tolerance: float = 0.5) -> str:
    """How close the takes, cuts and remarks of an analysis are to the truth, as a report."""
    a = Analysis.model_validate_json(analysis_path.read_text())
    truth, other = json.loads(truth_path.read_text()), None
    if "alignment" in truth:
        other = Analysis.model_validate(truth)
        truth = _as_truth(other)
    true, found = truth["takes"], a.takes

    # one-to-one matching of truth takes to detected takes by speech-extent overlap
    cand = sorted(
        (
            (_iou(t["start"], t["end"], d.asr_start, d.asr_end), i, j)
            for i, t in enumerate(true)
            for j, d in enumerate(found)
        ),
        reverse=True,
    )
    match: dict[int, int] = {}
    used: set[int] = set()
    for iou, i, j in cand:
        if iou >= 0.5 and i not in match and j not in used:
            match[i] = j
            used.add(j)
    tp = len(match)
    lines = [
        f"Ground truth: {truth_path} by {truth.get('annotator', '?')}"
        f"{'' if truth.get('verified_by_human') else ' (NOT verified by a human)'}",
        f"Analysis: {analysis_path}",
        "",
        *(
            [
                f"Script: {len(a.script.tokens)} words, {len(other.script.tokens)} in the "
                "other's; the same, in order: "
                + str(
                    sum(
                        m.size
                        for m in SequenceMatcher(
                            None, a.script.tokens, other.script.tokens, autojunk=False
                        ).get_matching_blocks()
                    )
                ),
                f"Passages: {len(a.groups)}, {len(other.groups)} in the other",
            ]
            if other
            else []
        ),
        f"Takes: {len(found)} detected, {len(true)} in truth, {tp} matched (speech overlap IoU "
        ">= 0.5)",
        f"  precision {_ratio(tp, len(found))}, recall {_ratio(tp, len(true))}",
    ]

    ds = [found[j].asr_start - true[i]["start"] for i, j in match.items()]
    de = [found[j].asr_end - true[i]["end"] for i, j in match.items()]
    lines += [
        f"Take edges, first/last word vs truth (tolerance {tolerance}s):",
        f"  start within tolerance {_ratio(sum(abs(x) <= tolerance for x in ds), tp)}; error "
        f"{_stats(ds)}",
        f"  end   within tolerance {_ratio(sum(abs(x) <= tolerance for x in de), tp)}; error "
        f"{_stats(de)}",
    ]
    lead = [true[i]["start"] - found[j].start for i, j in match.items()]
    tail = [found[j].end - true[i]["end"] for i, j in match.items()]
    if tp:
        lines.append(
            f"  refined cut points add {np.median(lead):.2f}s before (range "
            f"{min(lead):.2f}–{max(lead):.2f}) and {np.median(tail):.2f}s after (range "
            f"{min(tail):.2f}–{max(tail):.2f}) the speech"
        )

    kind_ok = [
        i
        for i, j in match.items()
        if (found[j].kind == "complete") == (true[i]["kind"] == "complete")
    ]
    lines.append(f"Kind (complete vs incomplete): {_ratio(len(kind_ok), tp)} correct")

    # passage association: do two takes repeat the same passage? (pairwise, so group names don't
    # matter)
    agree = {"tn": 0, "fn": 0, "fp": 0, "tp": 0}
    for (i1, j1), (i2, j2) in combinations(match.items(), 2):
        p1, p2 = true[i1]["passage"], true[i2]["passage"]  # a name, or a list of them
        same_t = p1 == p2 or not isinstance(p1, str) and bool(set(p1) & set(p2))
        same_d = bool(set(found[j1].groups) & set(found[j2].groups))
        agree[("tn", "fn", "fp", "tp")[same_t + 2 * same_d]] += 1
    pp, pr = agree["tp"] + agree["fp"], agree["tp"] + agree["fn"]
    lines.append(
        f"Passage association (pairs of takes that repeat the same passage): "
        f"precision {_ratio(agree['tp'], pp)}, recall {_ratio(agree['tp'], pr)}"
    )

    off = truth.get("off_script", [])
    leaked = [
        o for o in off if any(d.asr_start < o["end"] and o["start"] < d.asr_end for d in found)
    ]
    listed = [
        o for o in off if any(x.start < o["end"] and o["start"] < x.end for x in a.off_script)
    ]
    lines.append(
        f"Off-script remarks kept out of takes: {_ratio(len(off) - len(leaked), len(off))}; "
        f"reported as off-script: {_ratio(len(listed), len(off))}"
    )
    cuts = [b.start for b in a.boundaries if b.kind == "shot"]
    lines.append(
        f"Camera cuts: {len(cuts)} detected, {len(truth.get('camera_cuts', []))} in truth"
    )

    problems = []
    for i, t in enumerate(true):
        if i not in match:
            problems.append(
                f"  missed: truth take {t['start']:.2f}-{t['end']:.2f} {t['passage']} "
                f"“{t['said']}”"
            )
            continue
        d = found[match[i]]
        if abs(d.asr_start - t["start"]) > tolerance or abs(d.asr_end - t["end"]) > tolerance:
            problems.append(
                f"  edges: {d.id} {d.asr_start:.2f}-{d.asr_end:.2f} vs truth "
                f"{t['start']:.2f}-{t['end']:.2f}"
            )
        if i not in kind_ok:
            problems.append(
                f"  kind: {d.id} detected {d.kind}, truth {t['kind']} ({t.get('note', '')})"
            )
    for j, d in enumerate(found):
        if j not in used:
            problems.append(f"  spurious: {d.id} {d.asr_start:.2f}-{d.asr_end:.2f} “{d.text}”")
    problems += [
        f"  off-script speech inside a take: {o['start']:.2f} “{o['text']}”" for o in leaked
    ]
    lines += ["", "Disagreements:"] + (problems or ["  none"])
    return "\n".join(lines)
