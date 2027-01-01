"""Stage orchestration with on-disk caching.

Each stage writes its artifacts into the analysis folder (output/analysis) and can be re-run on its
own (`reel analyze --until asr`, `--force detect`). Expensive stages (audio extraction, the sound
proposal, ASR, visual analysis) are reused while the source file and their settings are unchanged;
detection and reports are cheap and always recomputed.

The edit (output/edit) is started at the beginning of a run (start_edit) and filled in by the
stages that propose its parts: the sound stage (sound.json) and detection (cut.json). What you
saved there stays.

The sounds of library/sfx/ are analysed at the beginning of every run too, into output/sounds.json,
or a project's analysis/sounds.json (sfx.analyse).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from engine import __version__, ffmpeg, language
from engine.config import Inputs, Settings
from engine.progress import counter
from shared import (
    Analysis,
    AudioAnalysis,
    Cut,
    Faces,
    Overlays,
    Reel,
    Shots,
    Sound,
    SoundEffects,
    Source,
    Transcript,
    VisualAnalysis,
    house_look,
    load,
    models_dir,
    now,
    put,
    save,
    save_text,
    speech_model,
    writing,
)

from . import loudness, phone_video, transcribe

log = logging.getLogger(__name__)

STAGES = ("probe", "audio", "sound", "asr", "visual", "detect", "report")


def _fingerprint(src: Source, **settings: object) -> str:
    return json.dumps(
        {"path": src.path, "size": src.size_bytes, "mtime": src.mtime, **settings}, sort_keys=True
    )


def _save(path: Path, key: str, model: BaseModel) -> None:
    save_text(path, json.dumps({"key": key, "data": model.model_dump(mode="json")}, indent=1))


def _load[M: BaseModel](path: Path, key: str, cls: type[M], fresh: bool = False) -> M | None:
    """The result of a stage, if it is of this source and settings, and not to be made afresh.

    If it isn't, or cannot be read, it goes now: the files beside it (audio16k.wav, voice.wav…) are
    about to be made anew, and a run stopped between the two must not leave one recording's result
    with another's files.
    """
    if not path.is_file():
        return None
    if not fresh:
        try:
            blob = json.loads(path.read_text())
            if blob.get("key") == key:
                return cls.model_validate(blob.get("data"))
            why = "source or settings changed"
        except ValueError:  # as one that another version of the app wrote
            why = "cannot be read"
        log.info("%s is stale (%s)", path.name, why)
    path.unlink()
    return None


def same_file(a: Source, b: Source) -> bool:
    """Whether the two are one file, which nobody has changed since."""
    return (a.path, a.size_bytes, a.mtime) == (b.path, b.size_bytes, b.mtime)


def start_edit(
    src: Source, reel: Reel, same: Callable[[Source, Source], bool] = same_file
) -> None:
    """The edit folder holds the edit of one recording.

    If it holds another recording's, that edit moves aside (edit.<time>/) and a new one starts;
    `same` says whether two are one recording. A missing color.json starts as the house look, a
    missing shots.json, overlays.json or sfx.json empty; cut.json, sound.json and faces.json come
    from the stages that make them.
    """
    edit = reel.edit
    try:
        old = load(reel.cut, Cut).source if reel.cut.exists() else None
    except ValueError:
        old = None  # unreadable: scenes.write keeps it aside
    if old is not None and not same(old, src):
        aside = edit.with_name(f"{edit.name}.{datetime.now(UTC).strftime('%Y-%m-%dT%H-%M-%S')}")
        put(edit, aside)
        log.warning(
            "%s held the edit of another recording (%s): moved to %s; a new edit starts",
            edit,
            old.path,
            aside,
        )
    edit.mkdir(parents=True, exist_ok=True)
    if not reel.color.exists():
        save(reel.color, house_look())
        log.info("colour: the house look (shared/defaults/color.json) in %s", reel.color)
    for f, empty in (
        (reel.shots, Shots()),
        (reel.overlays, Overlays()),
        (reel.sfx, SoundEffects()),
    ):
        if not f.exists():
            save(f, empty)


class StageRunner:
    """The stages of one analysis, each with its files in the analysis folder."""

    def __init__(self, inputs: Inputs, reel: Reel, settings: Settings, force: set[str]) -> None:
        reel.analysis.mkdir(parents=True, exist_ok=True)
        self.inputs = inputs
        # the folder's real path, as the recording has too (find_inputs)
        self.reel = Reel(reel.root, reel.edit, reel.analysis.resolve())
        self.settings = settings
        self.force = force

    def path(self, name: str) -> Path:
        """Where a file of the analysis is that only these stages use."""
        return self.reel.analysis / name

    # ---- the recording ----

    def look(self) -> tuple[Source, list[str]]:
        """What the analysis works on: the user's file, or the ordinary copy that is there of it.

        And what is to be made ordinary first (`copy`), most often nothing.
        """
        own = ffmpeg.probe(self.inputs.video)
        copy = self.reel.copy
        # it would be deleted, or replaced by its own copy
        if copy.is_file() and copy.samefile(self.inputs.video):
            raise ValueError(
                f"{copy} is the name of the analysis's own copy: rename the recording, or give "
                "the analysis another folder"
            )
        made = _load(self.reel.copy_of, _fingerprint(own, copy=1), Source, not copy.is_file())
        if made is not None:
            return made, []
        why = phone_video.needs_copy(ffmpeg.streams(self.inputs.video)["video"])
        if not why:
            copy.unlink(missing_ok=True)  # another recording's
        return own, why

    def copy(self, own: Source, why: list[str]) -> Source:
        """Make the ordinary copy of the user's recording. `why`: what is not ordinary in it."""
        log.info("an ordinary copy of the recording, to work on: %s", ", ".join(why))
        phone_video.make(self.inputs.video, self.reel.copy)
        # the size and time stay the user's file's: they say whose copy it is, so one that is made
        # again is no other recording (start_edit)
        src = ffmpeg.probe(self.reel.copy).model_copy(
            update={"size_bytes": own.size_bytes, "mtime": own.mtime}
        )
        _save(self.reel.copy_of, _fingerprint(own, copy=1), src)
        return src

    # ---- stages ----

    def probe(self, src: Source) -> None:
        """Save and log what the recording is."""
        save(self.path("source.json"), src)
        log.info(
            "source: %dx%d @ %.3g fps, %.1fs, %s / %s %s Hz x%s",
            src.width,
            src.height,
            src.fps,
            src.duration_s,
            src.video_codec,
            src.audio_codec,
            src.audio_sample_rate,
            src.audio_channels,
        )

    def audio(self, src: Source) -> tuple[np.ndarray, int, np.ndarray, AudioAnalysis]:
        """The recording's sound (samples, their rate), its levels, and where somebody speaks."""
        wav = self.path("audio16k.wav")
        env_path = self.path("audio_envelope.npy")
        out = self.path("audio.json")
        key = _fingerprint(src, min_pause_s=self.settings.min_pause_s)
        # audio.json says whose the other two are: they carry no key of their own
        result = _load(
            out,
            key,
            AudioAnalysis,
            "audio" in self.force or not wav.is_file() or not env_path.is_file(),
        )
        if result is None:
            log.info("extracting audio")
            ffmpeg.extract_audio(Path(src.path), wav)
            samples, sr = ffmpeg.read_wav(wav)
            # never half of it, which the next run would take for all
            with writing(env_path) as part:
                np.save(part, loudness.envelope_db(samples, sr))
        samples, sr = ffmpeg.read_wav(wav)
        env = np.load(env_path)
        if result is None:
            result = loudness.analyse(samples, sr, env, self.settings.min_pause_s)
            _save(out, key, result)
        log.info(
            "audio: noise floor %.1f dB, speech %.1f dB, threshold %.1f dB, %d voiced regions",
            result.noise_floor_db,
            result.speech_level_db,
            result.speech_threshold_db,
            len(result.voiced),
        )
        return samples, sr, env, result

    def sound(self, src: Source, aud: AudioAnalysis) -> Sound:
        """The proposal for the sound of the voice, which a new edit starts with."""
        from . import voice_sound

        out, wav = self.path("voice.json"), self.reel.voice
        key = _fingerprint(src, min_pause_s=self.settings.min_pause_s, sound="gate")
        proposal = _load(out, key, Sound, "sound" in self.force or not wav.is_file())
        if proposal is None:
            log.info("fitting the sound to the references")
            proposal = voice_sound.propose(Path(src.path), aud.voiced, wav)
            _save(out, key, proposal)
        voice_sound.write(proposal, self.reel.sound)
        return proposal

    def asr(
        self, src: Source, samples: np.ndarray, sr: int, env: np.ndarray, aud: AudioAnalysis
    ) -> Transcript:
        """What is said in the recording."""
        out = self.reel.transcript
        model = self.settings.asr_model or speech_model(language.current)
        key = _fingerprint(src, model=model, max_chunk=self.settings.asr_max_chunk_s)
        cached = _load(out, key, Transcript, "asr" in self.force)
        if cached is not None:
            return cached
        chunks = transcribe.plan_chunks(
            env, aud.speech_threshold_db, self.settings.asr_max_chunk_s
        )
        transcript = transcribe.transcribe(
            samples,
            sr,
            chunks,
            models_dir() / model,
            counter("heard", len(samples) / sr, "seconds"),
        )
        _save(out, key, transcript)
        return transcript

    def visual(self, src: Source) -> VisualAnalysis:
        """What is to be seen in the recording: camera cuts, faces and motion."""
        from . import visual  # OpenCV / PySceneDetect only when needed

        out = self.reel.visual
        key = _fingerprint(
            src, width=self.settings.analysis_width, face_fps=self.settings.face_fps, faces="eyes"
        )
        cached = _load(out, key, VisualAnalysis, "visual" in self.force)
        if cached is not None:
            return cached
        result = visual.analyse(
            src, self.settings, models_dir(), self.path("scenedetect_stats.csv")
        )
        _save(out, key, result)
        return result

    def detect(
        self,
        src: Source,
        env: np.ndarray,
        aud: AudioAnalysis,
        transcript: Transcript,
        vis: VisualAnalysis,
        proposal: Sound,
    ) -> Analysis:
        """The takes and the scenes, from what the stages before found. Writes the edit too."""
        from engine import script
        from engine.video import captions

        from . import match_script, rank_takes, scenes, takes, write_script

        given = self.inputs.script
        if given is None:
            given = self.reel.made_script
            words = transcript.words
            # its speech model ends a word late and starts the next one early: 0.9 s of silence are
            # 0.45 s
            if language.current != "en":
                words = [
                    w.model_copy(
                        update=dict(
                            zip(
                                ("start", "end"),
                                captions.on_voice(env, aud.speech_threshold_db, w.start, w.end),
                            )
                        )
                    )
                    for w in words
                ]
            text = write_script.make(words, self.settings.take_gap_fallback_s)
            given.write_text(text, encoding="utf-8")
            log.info("no script given: made one from what was said, in %s", given)
        scr = script.load(given, self.settings.non_spoken_headings)
        log.info(
            "script: %d paragraphs, %d sentences, %d words",
            len(scr.paragraphs),
            len(scr.sentences),
            len(scr.tokens),
        )
        aligned = match_script.align(scr, transcript.words)
        det = takes.build(scr, transcript.words, aligned, env, aud, src, vis, self.settings)
        rank_takes.rank(det.groups, det.takes, self.settings.scoring)
        result = Analysis(
            generated_at=now(),
            tool_version=__version__,
            source=src,
            settings=self.settings.model_dump(mode="json"),
            script=scr,
            audio=aud,
            transcript=transcript,
            shots=vis.shots,
            speech_segments=det.speech_segments,
            alignment=det.alignment,
            take_gap_s=det.take_gap_s,
            take_gap_source=det.take_gap_source,
            takes=det.takes,
            groups=det.groups,
            boundaries=det.boundaries,
            off_script=det.off_script,
            review=det.review,
        )
        log.info(
            "detected %d takes in %d passages, %d take boundaries, %d items to review",
            len(det.takes),
            len(det.groups),
            sum(b.kind == "take" for b in det.boundaries),
            len(det.review),
        )
        save(self.reel.result, result)
        log.info("analysis written to %s", self.reel.result)
        scenes.write(result, vis.faces, env, self.settings.framing, self.reel, proposal)
        save(
            self.reel.faces,
            Faces(faces=[(f.t, f.cx, f.cy, f.w, f.h) for f in vis.faces if f.found]),
        )
        return result

    def report(self, analysis: Analysis, vis: VisualAnalysis) -> None:
        """Write the reports that a person reads."""
        from . import report

        report.write_all(analysis, vis, self.path("report"))


def run(
    inputs: Inputs,
    reel: Reel,
    settings: Settings,
    library: Path,
    until: str = "report",
    force: frozenset[str] = frozenset(),
    same: Callable[[Source, Source], bool] = same_file,
) -> None:
    """Run the stages in order up to `until`; cached artifacts are reused unless forced.

    library: the folder of the sounds, which are described in reel.sounds. same: see start_edit.
    """
    ffmpeg.require_ffmpeg()
    p = StageRunner(inputs, reel, settings, set(force))
    src, why = p.look()
    # the page tells by their number that one is made: it takes longer than all the rest
    steps = ("copy", *STAGES) if why else STAGES

    def step(name: str) -> None:  # the page reads these lines (docs/contracts.md, C5)
        log.info("step %s %d/%d", name, steps.index(name) + 1, len(steps))

    last = STAGES.index(until)
    if why:
        step("copy")
        src = p.copy(src, why)
    step("probe")
    p.probe(src)
    start_edit(src, reel, same)
    from engine.video import sfx

    if library.is_dir():
        sfx.analyse(library, reel.sounds)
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
    found = p.detect(src, env, aud, transcript, vis, proposal)
    if last < 6:
        return
    step("report")
    p.report(found, vis)
