"""Preliminary take ranking: independent criteria → weighted score → rank inside each group.

Each criterion maps a candidate (plus its take's measurements and its group peers) to 0..1. Weights
come from Settings.scoring, so a criterion can be added, refined or re-weighted without touching
detection. Nothing is discarded: every candidate keeps its per-criterion values. A scene starts
with its best complete take (scenes.py), and the user can pick another one.
"""

from __future__ import annotations

from collections.abc import Callable
from statistics import median

from engine.config import ScoringWeights
from shared import Candidate, Take, TakeGroup

from .takes import COMPLETE

INCOMPLETE_FACTOR = 0.6  # an incomplete candidate only wins when nothing complete exists
CLOSE_CALL = 0.02


def clamp(x: float) -> float:
    """The number, or the limit of 0..1 that it is beyond."""
    return max(0.0, min(1.0, x))


def completeness(c: Candidate, t: Take, peers: list[Take]) -> float:
    """How much of the sentence was said."""
    return c.coverage


def fidelity(c: Candidate, t: Take, peers: list[Take]) -> float:
    """How close it is to the words of the script."""
    return c.fidelity


def asr_confidence(c: Candidate, t: Take, peers: list[Take]) -> float:
    """How clearly it was said: how sure the recognition is of the words."""
    return clamp((t.metrics.asr_conf_mean - 0.6) / 0.4)  # mumbled or unclear words score low


def fluency(c: Candidate, t: Take, peers: list[Take]) -> float:
    """Said in one go: no long pause, filler, restart or interruption."""
    m = t.metrics
    return clamp(
        1
        - max(0.0, m.longest_pause_s - 0.6) / 1.4
        - 0.1 * m.fillers
        - 0.2 * m.repairs
        - 0.2 * m.interruptions
    )


def audio(c: Candidate, t: Take, peers: list[Take]) -> float:
    """Clean (high SNR) and at the same level as the other takes of the passage."""
    if t.metrics.snr_db is None or t.metrics.level_db is None:
        return 0.5
    levels = [p.metrics.level_db for p in peers if p.metrics.level_db is not None]
    consistency = 1 - abs(t.metrics.level_db - median(levels)) / 6 if levels else 1.0
    return clamp(0.5 * clamp((t.metrics.snr_db - 20) / 20) + 0.5 * clamp(consistency))


def face(c: Candidate, t: Take, peers: list[Take]) -> float:
    """The face is there, and to the camera."""
    m = t.metrics
    if m.face_found is None:
        return 0.5
    return clamp(m.face_found * (1 - 0.5 * (m.face_yaw or 0.0)))


def sharpness(c: Candidate, t: Take, peers: list[Take]) -> float:
    """How sharp the face is, against the sharpest take of the passage."""
    best = max((p.metrics.sharpness or 0.0) for p in peers)
    return clamp((t.metrics.sharpness or 0.0) / best) if best else 0.5


CRITERIA: dict[str, Callable[[Candidate, Take, list[Take]], float]] = {
    "completeness": completeness,
    "fidelity": fidelity,
    "asr_confidence": asr_confidence,
    "fluency": fluency,
    "audio": audio,
    "face": face,
    "sharpness": sharpness,
}


def rank(groups: list[TakeGroup], takes: list[Take], weights: ScoringWeights) -> None:
    """Score every take of each group and rank them. Close calls are flagged."""
    by_id = {t.id: t for t in takes}
    w = weights.model_dump()
    total = sum(w.values()) or 1.0
    for g in groups:
        peers = [by_id[c.take] for c in g.candidates]
        for c in g.candidates:
            t = by_id[c.take]
            c.criteria = {name: round(fn(c, t, peers), 3) for name, fn in CRITERIA.items()}
            score = sum(w[name] * v for name, v in c.criteria.items()) / total
            c.score = round(score * (INCOMPLETE_FACTOR if c.coverage < COMPLETE else 1.0), 3)
        ranked = sorted(g.candidates, key=lambda c: -c.score)
        for r, c in enumerate(ranked, start=1):
            c.rank = r
        g.best = ranked[0].take if ranked else None
        g.margin = round(ranked[0].score - ranked[1].score, 3) if len(ranked) > 1 else None
        if g.margin is not None and g.margin < CLOSE_CALL:
            g.flags.append(f"close call: {ranked[0].take} vs {ranked[1].take} (Δ {g.margin:.3f})")
