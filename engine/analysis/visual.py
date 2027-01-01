"""Visual analysis: physical shot boundaries, per-frame motion/brightness, face tracking.

- Shots: PySceneDetect's AdaptiveDetector (content change relative to its neighbourhood,
  robust to a presenter moving in a static shot). Its per-frame scores are saved next to
  the results so a "no cut here" decision can be checked.
- Motion and brightness: every source frame, downscaled.
- Faces: OpenCV's YuNet detector (bbox, eye midpoint, yaw, score) at `face_fps`.
"""

from __future__ import annotations

import logging
import time
from contextlib import closing
from pathlib import Path

import cv2
import numpy as np

from engine import ffmpeg
from engine.config import Settings
from engine.download_models import NO_MODELS, YUNET_FILE, YUNET_SUM, whole
from engine.progress import counter
from shared import FaceSample, Shot, Source, VisualAnalysis

log = logging.getLogger(__name__)


def detect_shots(src: Source, stats_csv: Path) -> list[Shot]:
    """The shots of the recording, from one camera cut to the next."""
    from scenedetect import AdaptiveDetector, detect

    t0 = time.monotonic()
    scenes = detect(
        src.path, AdaptiveDetector(), stats_file_path=str(stats_csv), start_in_scene=True
    )
    shots = [
        Shot(
            id=f"S{k + 1:02d}",
            start=round(a.seconds, 3),
            end=round(b.seconds, 3),
            start_frame=a.frame_num,
            end_frame=b.frame_num,
        )
        for k, (a, b) in enumerate(scenes)
    ]
    log.info("shot detection: %d shot(s) in %.0fs", len(shots), time.monotonic() - t0)
    return shots


def _face(
    detector: cv2.FaceDetectorYN, frame: np.ndarray, gray: np.ndarray, t: float
) -> FaceSample:
    _, found = detector.detect(frame)
    if found is None or len(found) == 0:
        return FaceSample(t=round(t, 3), found=False)
    f = found[np.argmax(found[:, 2] * found[:, 3])]  # largest face = the presenter
    x, y, w, h = f[:4]
    height, width = frame.shape[:2]
    reye, leye, nose = f[4:6], f[6:8], f[8:10]
    eye_dist = max(1e-3, float(np.linalg.norm(leye - reye)))
    yaw = float(np.clip((nose[0] - (reye[0] + leye[0]) / 2) / (eye_dist / 2), -1, 1))
    x0, y0 = max(0, int(x)), max(0, int(y))
    crop = gray[y0 : int(y + h), x0 : int(x + w)]
    sharp = float(cv2.Laplacian(crop, cv2.CV_64F).var()) if crop.size else 0.0
    return FaceSample(
        t=round(t, 3),
        found=True,
        score=round(float(f[14]), 3),
        cx=round(float((x + w / 2) / width), 4),
        cy=round(float((y + h / 2) / height), 4),
        w=round(float(w / width), 4),
        h=round(float(h / height), 4),
        ex=round(float((reye[0] + leye[0]) / 2 / width), 4),
        ey=round(float((reye[1] + leye[1]) / 2 / height), 4),
        yaw=round(yaw, 3),
        sharpness=round(sharp, 1),
    )


def analyse(src: Source, settings: Settings, models: Path, stats_csv: Path) -> VisualAnalysis:
    """Look at every frame of the recording: its camera cuts, the face, motion and brightness."""
    model = models / YUNET_FILE
    if not whole(model, YUNET_SUM):
        raise FileNotFoundError(f"{NO_MODELS} (looked for {model})")
    shots = detect_shots(src, stats_csv)
    size = ffmpeg.analysis_size(src, settings.analysis_width)
    # its bytes: on Windows, OpenCV opens no model whose path has an accent
    detector = cv2.FaceDetectorYN.create(
        "onnx",
        np.frombuffer(model.read_bytes(), np.uint8),
        np.empty(0, np.uint8),
        size,
        0.6,
        0.3,
        20,
    )
    every = max(1, round(src.fps / settings.face_fps))
    motion: list[float] = []
    brightness: list[float] = []
    faces: list[FaceSample] = []
    prev = None
    t0 = time.monotonic()
    count = counter("looked at", src.frame_count, "frames")
    # also ends its ffmpeg when this is stopped
    with closing(ffmpeg.iter_frames(Path(src.path), size)) as frames:
        for i, frame in enumerate(frames):
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            brightness.append(round(float(gray.mean()), 2))
            motion.append(
                round(float(cv2.absdiff(gray, prev).mean()), 3) if prev is not None else 0.0
            )
            prev = gray
            if i % every == 0:
                faces.append(_face(detector, frame, gray, i / src.fps))
            count(i + 1)
    if abs(len(motion) - src.frame_count) > 2:
        log.warning("decoded %d frames, container says %d", len(motion), src.frame_count)
    found = sum(f.found for f in faces)
    log.info(
        "visual pass: %d frames, face in %d/%d samples, %.0fs",
        len(motion),
        found,
        len(faces),
        time.monotonic() - t0,
    )
    return VisualAnalysis(
        analysis_size=size,
        shot_detector="pyscenedetect AdaptiveDetector (defaults)",
        shots=shots,
        faces=faces,
        motion=motion,
        brightness=brightness,
    )
