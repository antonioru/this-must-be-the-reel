"""Stage orchestration with on-disk caching.

Each stage writes its artifacts into the analysis folder (output/analysis) and can be re-run on its own
(`reel analyze --until asr`, `--force detect`). Expensive stages (audio extraction, the sound
proposal, ASR, visual analysis) are reused while the source file and their settings are unchanged;
detection and reports are cheap and always recomputed.

The edit (output/edit) is started at the beginning of a run (start_edit) and filled in by the stages that
propose its parts: the sound stage (sound.json) and detection (cut.json). What you saved there stays.

The sounds of library/sfx/ are analysed at the beginning of every run too, into output/sounds.json, or a project's
analysis/sounds.json (sfx.analyse).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, TypeVar

import numpy as np
from pydantic import BaseModel

from reel_ir import (Analysis, AudioAnalysis, Cut, Faces, Overlays, Shots, Sound, SoundEffects, Source,
                     Transcript, VisualAnalysis, house_look, put, save, speech_model)

from . import __version__, asr, audio, language, media, ordinary
from .config import Inputs, Settings, models_dir

log = logging.getLogger(__name__)

STAGES = ("probe", "audio", "sound", "asr", "visual", "detect", "report")
M = TypeVar("M", bound=BaseModel)


def _fingerprint(src: Source, **settings: object) -> str:
    return json.dumps({"path": src.path, "size": src.size_bytes, "mtime": src.mtime, **settings}, sort_keys=True)


def _save(path: Path, key: str, model: BaseModel) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"key": key, "data": model.model_dump(mode="json")}, indent=1))
    put(tmp, path)


def _load(path: Path, key: str, cls: type[M], fresh: bool = False) -> M | None:
    """The result of a stage, if it is of this source and settings, and not to be made afresh. If it isn't, it goes now:
    the files beside it (audio16k.wav, voice.wav…) are about to be made anew, and a run stopped between the two must not
    leave one recording's result with another's files."""
    if not path.is_file():
        return None
    blob = {} if fresh else json.loads(path.read_text())
    if blob.get("key") != key:
        if not fresh:
            log.info("%s is stale (source or settings changed)", path.name)
        path.unlink()
        return None
    return cls.model_validate(blob["data"])


def _same(a: Source, b: Source) -> bool:
    return (a.path, a.size_bytes, a.mtime) == (b.path, b.size_bytes, b.mtime)


def start_edit(src: Source, edit: Path, same: Callable[[Source, Source], bool] = _same) -> None:
    """The edit folder holds the edit of one recording. If it holds another recording's, that edit moves
    aside (edit.<time>/) and a new one starts; `same` says whether two are one recording. A missing color.json starts as the house look, a missing
    shots.json, overlays.json or sfx.json empty; cut.json, sound.json and faces.json come from the stages that make them."""
    cut = edit / "cut.json"
    try:
        old = Cut.model_validate_json(cut.read_text()).source if cut.exists() else None
    except ValueError:
        old = None  # unreadable: scenes.write keeps it aside
    if old is not None and not same(old, src):
        aside = edit.with_name(f"{edit.name}.{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H-%M-%S')}")
        put(edit, aside)
        log.warning("%s held the edit of another recording (%s): moved to %s; a new edit starts", edit, old.path, aside)
    edit.mkdir(parents=True, exist_ok=True)
    if not (edit / "color.json").exists():
        save(edit / "color.json", house_look())
        log.info("colour: the house look (packages/defaults/color.json) in %s", edit / "color.json")
    for name, empty in (("shots.json", Shots()), ("overlays.json", Overlays()), ("sfx.json", SoundEffects())):
        if not (edit / name).exists():
            save(edit / name, empty)


class Project:
    def __init__(self, inputs: Inputs, analysis: Path, edit: Path, settings: Settings, force: set[str]):
        analysis.mkdir(parents=True, exist_ok=True)
        # the folder's real path, as the recording has too (find_inputs)
        self.inputs, self.analysis, self.edit, self.settings, self.force = inputs, analysis.resolve(), edit, settings, force

    def path(self, name: str) -> Path:
        return self.analysis / name

    # ---- the recording ----

    def look(self) -> tuple[Source, list[str]]:
        """What the analysis works on: the user's file, or the ordinary copy that is there of it. And what is to be made ordinary first
        (`copy`), most often nothing."""
        own, out, copy = media.probe(self.inputs.video), self.path("recording.json"), self.path("recording.mp4")
        if copy.is_file() and copy.samefile(self.inputs.video):  # it would be deleted, or replaced by its own copy
            raise ValueError(f"{copy} is the name of the analysis's own copy: rename the recording, or give the analysis another folder")
        made = _load(out, _fingerprint(own, copy=1), Source, not copy.is_file())
        if made is not None:
            return made, []
        why = ordinary.needs_copy(media.streams(self.inputs.video)["video"])
        if not why:
            copy.unlink(missing_ok=True)  # another recording's
        return own, why

    def copy(self, own: Source, why: list[str]) -> Source:
        log.info("an ordinary copy of the recording, to work on: %s", ", ".join(why))
        to = self.path("recording.mp4")
        ordinary.make(self.inputs.video, to)
        # the size and time stay the user's file's: they say whose copy it is, so one that is made again is no other recording (start_edit)
        src = media.probe(to).model_copy(update={"size_bytes": own.size_bytes, "mtime": own.mtime})
        _save(self.path("recording.json"), _fingerprint(own, copy=1), src)
        return src

    # ---- stages ----

    def probe(self, src: Source) -> None:
        save(self.path("source.json"), src)
        log.info("source: %dx%d @ %.3g fps, %.1fs, %s / %s %s Hz x%s", src.width, src.height, src.fps,
                 src.duration_s, src.video_codec, src.audio_codec, src.audio_sample_rate, src.audio_channels)

    def audio(self, src: Source) -> tuple[np.ndarray, int, np.ndarray, AudioAnalysis]:
        wav, env_path, out = self.path("audio16k.wav"), self.path("audio_envelope.npy"), self.path("audio.json")
        key = _fingerprint(src, min_pause_s=self.settings.min_pause_s)
        # audio.json says whose the other two are: they carry no key of their own
        result = _load(out, key, AudioAnalysis, "audio" in self.force or not wav.is_file() or not env_path.is_file())
        if result is None:
            log.info("extracting audio")
            media.extract_audio(Path(src.path), wav)
            samples, sr = media.read_wav(wav)
            tmp = env_path.with_suffix(".tmp.npy")  # never half of it, which the next run would take for all
            np.save(tmp, audio.envelope_db(samples, sr))
            put(tmp, env_path)
        samples, sr = media.read_wav(wav)
        env = np.load(env_path)
        if result is None:
            result = audio.analyse(samples, sr, env, self.settings.min_pause_s)
            _save(out, key, result)
        log.info("audio: noise floor %.1f dB, speech %.1f dB, threshold %.1f dB, %d voiced regions",
                 result.noise_floor_db, result.speech_level_db, result.speech_threshold_db, len(result.voiced))
        return samples, sr, env, result

    def sound(self, src: Source, aud: AudioAnalysis) -> Sound:
        from . import sound

        out, wav = self.path("voice.json"), self.path("voice.wav")
        key = _fingerprint(src, min_pause_s=self.settings.min_pause_s, sound="gate")
        proposal = _load(out, key, Sound, "sound" in self.force or not wav.is_file())
        if proposal is None:
            log.info("fitting the sound to the references")
            proposal = sound.propose(Path(src.path), aud.voiced, wav)
            _save(out, key, proposal)
        sound.write(proposal, self.edit)
        return proposal

    def asr(self, src: Source, samples: np.ndarray, sr: int, env: np.ndarray, aud: AudioAnalysis) -> Transcript:
        out = self.path("transcript.json")
        model = self.settings.asr_model or speech_model(language.current)
        key = _fingerprint(src, model=model, max_chunk=self.settings.asr_max_chunk_s)
        cached = _load(out, key, Transcript, "asr" in self.force)
        if cached is not None:
            return cached
        chunks = asr.plan_chunks(env, aud.speech_threshold_db, self.settings.asr_max_chunk_s)
        transcript = asr.transcribe(samples, sr, chunks, models_dir() / model,
                                    asr.counter("heard", len(samples) / sr, "seconds"))
        _save(out, key, transcript)
        return transcript

    def visual(self, src: Source) -> VisualAnalysis:
        from . import visual  # OpenCV / PySceneDetect only when needed

        out = self.path("visual.json")
        key = _fingerprint(src, width=self.settings.analysis_width, face_fps=self.settings.face_fps, faces="eyes")
        cached = _load(out, key, VisualAnalysis, "visual" in self.force)
        if cached is not None:
            return cached
        result = visual.analyse(src, self.settings, models_dir(), self.path("scenedetect_stats.csv"))
        _save(out, key, result)
        return result

    def detect(self, src: Source, env: np.ndarray, aud: AudioAnalysis, transcript: Transcript,
               vis: VisualAnalysis, proposal: Sound) -> Analysis:
        from . import align, captions, scenes, scoring, script, selfscript, takes

        given = self.inputs.script
        if given is None:
            given = self.path("script.generated.md")
            words = transcript.words
            if language.current != "en":  # its speech model ends a word late and starts the next one early: 0.9 s of silence are 0.45 s
                words = [w.model_copy(update=dict(zip(("start", "end"), captions._on_voice(env, aud.speech_threshold_db, w.start, w.end))))
                         for w in words]
            text = selfscript.make(words, self.settings.take_gap_fallback_s)
            given.write_text(text, encoding="utf-8")
            log.info("no script given: made one from what was said, in %s", given)
        scr = script.load(given, self.settings.non_spoken_headings)
        log.info("script: %d paragraphs, %d sentences, %d words", len(scr.paragraphs), len(scr.sentences),
                 len(scr.tokens))
        aligned = align.align(scr, transcript.words)
        det = takes.build(scr, transcript.words, aligned, env, aud, src, vis, self.settings)
        scoring.rank(det.groups, det.takes, self.settings.scoring)
        result = Analysis(
            generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), tool_version=__version__,
            source=src, settings=self.settings.model_dump(mode="json"), script=scr, audio=aud,
            transcript=transcript, shots=vis.shots, speech_segments=det.speech_segments,
            alignment=det.alignment, take_gap_s=det.take_gap_s, take_gap_source=det.take_gap_source,
            takes=det.takes, groups=det.groups, boundaries=det.boundaries, off_script=det.off_script,
            review=det.review)
        log.info("detected %d takes in %d passages, %d take boundaries, %d items to review",
                 len(det.takes), len(det.groups), sum(b.kind == "take" for b in det.boundaries), len(det.review))
        save(self.path("analysis.json"), result)
        log.info("analysis written to %s", self.path("analysis.json"))
        scenes.write(result, vis.faces, env, self.settings.framing, self.analysis, self.edit, proposal)
        save(self.edit / "faces.json", Faces(faces=[(f.t, f.cx, f.cy, f.w, f.h) for f in vis.faces if f.found]))
        return result

    def report(self, analysis: Analysis, vis: VisualAnalysis) -> None:
        from . import report

        report.write_all(analysis, vis, self.path("report"))


def run(inputs: Inputs, analysis: Path, edit: Path, settings: Settings, until: str = "report",
        force: frozenset[str] = frozenset(), sounds: Path | None = None, library: Path | None = None,
        same: Callable[[Source, Source], bool] = _same) -> None:
    """Run the stages in order up to `until`; cached artifacts are reused unless forced. sounds, library: where the sounds of
    `library` are described, and the folder they are in (None: sfx.SOUNDS and sfx.LIBRARY). same: see start_edit."""
    media.require_ffmpeg()
    p = Project(inputs, analysis, edit, settings, set(force))
    src, why = p.look()
    steps = ("copy", *STAGES) if why else STAGES  # the page tells by their number that one is made: it takes longer than all the rest

    def step(name: str) -> None:  # the page reads these lines (roadmap/dev/00-contracts.md, C5)
        log.info("step %s %d/%d", name, steps.index(name) + 1, len(steps))

    last = STAGES.index(until)
    if why:
        step("copy")
        src = p.copy(src, why)
    step("probe")
    p.probe(src)
    start_edit(src, edit, same)
    from . import sfx

    library = library or sfx.LIBRARY
    if library.is_dir():
        sfx.analyse(library, sounds or sfx.SOUNDS)
    if last < 1:
        return
    step("audio")
    samples, sr, env, aud = p.audio(src)
    if last < 2:
        return
    step("sound")
    proposal = p.sound(src, aud)
    if last < 3:
        return
    step("asr")
    transcript = p.asr(src, samples, sr, env, aud)
    if language.doubt(transcript.words, aud.voiced):
        raise ValueError(language.OTHER)
    if last < 4:
        return
    step("visual")
    vis = p.visual(src)
    if last < 5:
        return
    step("detect")
    analysis = p.detect(src, env, aud, transcript, vis, proposal)
    if last < 6:
        return
    step("report")
    p.report(analysis, vis)
