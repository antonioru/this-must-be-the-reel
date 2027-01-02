"""What the server and the engine both use: the formats of their files, the rules of a valid cut.

Each module has one file format, or a few that belong together:

base            what all formats share: the strict model, and how a file is read and written
paths           where the user's folders, the files of a reel (Reel) and the models are
project         projects/<slug>/project.json: a reel made in the page
analysis        analysis/analysis.json: what the analysis found, and its stages (stage_result)
scenes          analysis/scenes.json: the takes that the page offers
cut             edit/cut.json, edit/shots.json: the cut, and what the user changed over it (select)
user_changes    how those changes go over the planned shots (with_own_shots)
color           edit/color.json: the colour correction, its curves, and the skin smoothing
sound           edit/sound.json: the voice, and its ffmpeg filters
overlays        edit/overlays.json, edit/faces.json: icons, texts and memes, and where the head is
sfx             edit/sfx.json: the sound effects
library         the user's library: which file an entry means, and how it gets into the edit
cover           cover/cover.json: the still for the post
creative        creative/: what the creative analysis did, and what the user made of it
os_differences  what differs between macOS, Windows and Linux

The render reads only edit/. All names below can be imported from shared itself.

Times are seconds from the start of the source; frames are source frame indices; index ranges are
inclusive (first, last). Nothing is discarded: every spoken word, every take (false starts
included) and every boundary is kept with the evidence behind it, so later stages can revisit any
decision.
"""

from .analysis import (
    AlignedToken,
    Analysis,
    AudioAnalysis,
    Boundary,
    Candidate,
    FaceSample,
    OffScript,
    ReviewItem,
    Script,
    ScriptParagraph,
    ScriptSentence,
    Shot,
    Source,
    Span,
    SpeechSegment,
    Take,
    TakeGroup,
    TakeMetrics,
    TakeSegment,
    Transcript,
    VisualAnalysis,
    Word,
    stage_result,
)
from .base import Model, iso, load, now, put, read, save, save_text, set_aside, writing
from .color import LUMA, SKIN_BLUR, Color, color_tables, house_look, skin_tables
from .cover import Cover, CoverItem
from .creative import (
    MOST_LINKS,
    About,
    Added,
    Amount,
    Ask,
    Check,
    IconStyle,
    LeftOutEntry,
    Line,
    Link,
    Links,
    Refused,
    Removed,
    Report,
    ShownEntry,
    Warned,
    entry_key,
    memes_used,
    name_of,
)
from .cut import Cut, CutScene, LeftOut, Played, Shots, Smoothness, Spelled, select
from .overlays import Faces, Icon, Meme, Overlay, Overlays, Text
from .paths import (
    ROOT,
    Reel,
    desk_dir,
    input_dir,
    library_dir,
    models_dir,
    projects_dir,
    speech_model,
    understands,
)
from .project import PROBLEMS, SCRIPT_ENDINGS, SLUG, VIDEO_ENDINGS, Language, Project, Recording
from .scenes import (
    CaptionWord,
    Crop,
    CutKind,
    Level,
    PlannedShot,
    Scene,
    Scenes,
    SceneTake,
    Stretch,
    runs,
    zoom_at,
)
from .sfx import SoundEffect, SoundEffects
from .sound import Sound, sound_filters
from .user_changes import NothingLeftError, respelled, take_of, with_own_shots
