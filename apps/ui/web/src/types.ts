// What the server and the page send each other (roadmap/dev/00-contracts.md, C6 and C10). The second half mirrors the
// Pydantic models of packages/ir/reel_ir/__init__.py field for field: a change there is a change here. The server writes
// every field out, null where there is none.

// ---------- jobs (C6) ----------

export type Kind = "models" | "analyze" | "creative" | "check" | "sfx" | "render" | "export";
export type JobState = "idle" | "running" | "done" | "failed" | "stopped" | "interrupted";
export type Job = {
  kind: Kind;
  state: JobState;
  step: { name: string; i: number; n: number } | null; // the last step started
  progress: number | null; // 0 to 1 WITHIN that step; null when it has no count
  detail: string | null; // the last "now …" line
  started: string | null; // ISO
  ended: string | null;
  error: string | null; // failed, interrupted: a sentence
  options: Record<string, string | number>;
  log: string; // its last 40 lines
};
export type Running = { project: string; name: string; kind: Kind; started: string };
export type Jobs = { jobs: Record<Kind, Job>; running: Running | null; claude: boolean; news: string[] }; // claude: a conversation hears what the page wants of it. news: the news links that Claude is to show now

// ---------- the routes' bodies and answers (C10) ----------

export type ApiFailure = { error: string; code: string; entries?: Refused[] };

export type Stage = "analysis" | "scenes" | "creative" | "export";
export type StageState = { state: "blocked" | "ready" | "running" | "attention" | "done"; note: string }; // note: shown on the card and strip
export type Card = {
  slug: string;
  name: string;
  duration_s: number;
  changed_at: string;
  problem: { code: string; text: string } | null;
  stages: Record<Stage, StageState>;
};
export type Projects = { projects: Card[]; output: boolean; running: Running | null; languages: Record<string, boolean> }; // output: an edit is in output/edit/. languages: whether each one's speech model is here
export type NewProject = { video: string; name?: string; script?: { name: string; text: string }; language?: string };
export type Detail = Card & {
  single: boolean;
  script: "given" | "generated" | "none";
  language: string;
  language_sure: boolean; // the user has said so, when asked
  recording: { path: string; width: number; height: number; fps: number };
  summary: { scenes: number; takes: number; left_out: number; analysed_at: string } | null; // takes: without the left-out ones
};

export type RecordingCheck = {
  ok: boolean; // the recording and the room; not the models
  path: string;
  name: string;
  problems: { code: string; text: string }[];
  duration_s: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  size_bytes: number | null;
  models: boolean; // those that every video needs; the languages have theirs (Projects)
  free_bytes: number;
  needed_bytes: number;
};

export type Script = { text: string; source: "given" | "generated" | "none" };

export type CutSave = { picks: Record<string, string>; speeds?: Record<string, number>; draft?: boolean }; // scene id → take id, → the user's speed; draft: kept as they go
export type SoundLevel = { on: number; off: number }; // dB to the reel's loudness, with the settings and without
export type ColorTables = { curves: number[][]; matrix: number[][]; removal: number[]; mask: number[]; blur: number };
/** A field of Color's or Sound's JSON Schema. */
export type Knob = { default: number | string; description: string; title: string; type: string; minimum?: number; maximum?: number; enum?: string[]; unit?: string; log?: boolean };
export type Schema = { properties: Record<string, Knob>; title: string; description: string; type: string; additionalProperties: boolean };

// ---------- what Claude, in the conversation beside the page, has it do (reel_ui/claude.py, reel_pipeline/ask.py) ----------

export type About = { at?: number; scene?: string; key?: string }; // what the user has in front of them; at: the recording's second
/** Changes to the scenes, which the page's own buttons make too. All times are seconds of the recording. */
export type SceneChange =
  | { do: "trim"; scene: string; start?: number | null; end?: number | null }
  | { do: "pause" | "cut" | "back"; start: number; end: number }
  | { do: "take"; scene: string; take: string }
  | { do: "speed"; scene: string; speed: number }
  | { do: "frame"; start: number; end: number; zoom: number; zoom_end?: number | null }
  | { do: "smoothness" | "color" | "sound"; values: Record<string, number> }
  // in the captions: the script's word, so that the scenes are analysed again; or (own) one that was heard and that the script does not write
  | { do: "word"; wrong: string; right: string; own?: boolean }
  | { do: "undo" };
/** A file that only the user can give, and what becomes of it. `sound`: what it comes in with, on the picture's name once it has one. */
export type Wanted = { do: "picture"; name: string; search: string; entry: Omit<Icon, "asset"> | Omit<Meme, "asset"> | Omit<SoundEffect, "asset">; sound?: SoundEffect };
export type CreativeChange =
  | { do: "change"; key: string; entry: Overlay | SoundEffect }
  | { do: "remove" | "keep" | "back"; key: string }
  | { do: "add"; entry: Overlay | SoundEffect }
  | Wanted
  | { do: "undo" };
export type Change = SceneChange | CreativeChange;
/** What the page is told, and what it answers. look: what is open is saved, and it says what that is. open: a step where something has begun. */
export type Told = { id: string } & ({ do: "look" } | { do: "reload"; reel: string } | { do: "open"; reel: string; stage: Stage } | { do: "make"; reel: string; stage: "scenes" | "creative"; changes: Change[] });
export type Said = { id: string; reel: string | null; stage: Stage | null; about: About; wrong: string | null };

/** A news article that the user wants shown. why: the reason why it is not. */
export type Links = { links: { url: string; why: string | null }[] };

export type Item<T> = { key: string; entry: T };
export type Creative = {
  rev: string;
  overlays: Item<Overlay>[];
  effects: Item<SoundEffect>[];
  removed: { overlays: Item<Overlay>[]; effects: Item<SoundEffect>[] };
  check: Check | null;
  check_stale: boolean;
  report: Report | null;
  seconds: number; // the reel's length, 0 without a check
};
export type CreativeSave = {
  rev: string;
  overlays: Overlay[];
  effects: SoundEffect[];
  removed: { overlays: Overlay[]; effects: SoundEffect[] };
};

export type LibraryFile = { kind: "memes" | "logos" | "sfx"; file: string; used_in: string[]; seconds?: number; volume?: number };
export type Library = { files: LibraryFile[] };

export type Export = {
  file: string;
  size: "4k" | "1080" | "preview";
  made_at: string;
  bytes: number;
  stale: boolean;
  srt: string | null;
  cover: string | null; // the still made with it
  captions: { words: number; heard: number; to_check: { at: number; text: string }[] } | null; // null: they were not checked
};
export type CoverItem = {
  kind: "sticker" | "bubble" | "tag";
  asset: string | null; // a sticker's: "overlays/x.svg" or "cover/x.svg"
  text: string; // of the other two, a line each
  x: number; y: number; // its centre, shares of the cover
  width: number;
  turn: number;
  behind: boolean;
};
export type Cover = {
  schema_version: string;
  at: number; // seconds of the recording
  zoom: number;
  cutout: boolean;
  headline: string;
  items: CoverItem[];
  with_video: boolean;
};
/** `heights`: of the items, as shares of the cover, in the answer to a save only. `stale`: the colours changed since it was made. */
export type CoverState = { cover: Cover; made_at: string | null; stale: boolean; heights: number[]; duration: number; stickers: string[] };
export type OpenItem = { code: "not_reviewed" | "script" | "left_out" | "refused" | "check_stale" | "problem"; text: string; stage: Stage };
export type Credit = { file: string; licence: "none" | "credit" | "own" | "unknown"; text: string };
export type Exports = {
  open: OpenItem[];
  exports: Export[];
  preview: Export | null;
  credits: Credit[];
  pictures: string[]; // library memes and logos in the reel
};

// ---------- reel_ir: the takes and the cut ----------

export type Source = {
  path: string;
  size_bytes: number;
  mtime: number;
  duration_s: number;
  fps: number;
  frame_count: number;
  width: number;
  height: number;
  video_codec: string;
  pix_fmt: string | null;
  audio_codec: string | null;
  audio_sample_rate: number | null;
  audio_channels: number | null;
  encoder: string | null;
  creation_time: string | null;
};
export type Crop = { zoom: number; x: number; y: number }; // x, y: its centre, as shares of the recording's frame
export type PlannedShot = {
  start: number; // seconds of the recording, here and in all of this part
  end: number;
  cut: "start" | "pause" | "split" | "beat";
  level: "medium" | "close" | "tight" | "ecu";
  crop: Crop;
  crop_end: Crop | null; // set: a digital zoom from crop to it
  zoom_from: number | null;
  note: string;
};
export type CaptionWord = { text: string; start: number; end: number; heard: string | null };
export type SceneTake = {
  take: string;
  start: number;
  end: number;
  text: string;
  coverage: number;
  fidelity: number;
  score: number;
  rank: number;
  criteria: Record<string, number>;
  pace: number;
  speed: number;
  clips: [number, number][];
  shots: PlannedShot[];
  words: CaptionWord[];
  flags: string[];
  reason: string | null; // why it was left out
};
export type Scene = {
  id: string;
  paragraphs: string[];
  sentences: string[];
  script_text: string;
  auto: string;
  takes: SceneTake[];
  excluded: SceneTake[];
  flags: string[];
};
export type Scenes = {
  schema_version: string;
  generated_at: string;
  analysis: string;
  source: Source;
  output: [number, number];
  eye_target: [number, number];
  pace_target: number;
  max_speed: number;
  scenes: Scene[];
  sound: Sound;
};
export type CutScene = {
  scene: string;
  take: string;
  start: number;
  end: number;
  by: "auto" | "user";
  speed: number;
  speed_by: "auto" | "user";
  shots: PlannedShot[];
  words: CaptionWord[];
};
export type Cut = {
  schema_version: string;
  source: Source;
  output: [number, number];
  analysed_at: string;
  saved_at: string;
  scenes: CutScene[];
};

/** edit/shots.json: what the user changed of the plan. The server works out what then plays (GET scenes). */
export type LeftOut = { start: number; end: number; note: string };
export type Played = { start: number; end: number; words: CaptionWord[] }; // words: the server fills them in
export type Smoothness = { closeups: number; zooms: number; pauses: number };
export type Shots = {
  schema_version: string; cuts: LeftOut[]; shots: PlannedShot[]; edges: Played[]; keeps: Played[]; smoothness: Smoothness;
  spelled: { wrong: string; right: string }[]; // captions of the user's own: what reads `wrong` reads `right`
};

// ---------- reel_ir: the colour and the sound ----------

export type Color = {
  exposure: number;
  contrast: number;
  highlights: number;
  shadows: number;
  temperature: number;
  tint: number;
  saturation: number;
  smoothing: number;
};
export type Sound = {
  by: "auto" | "user";
  highpass: number;
  low_freq: number;
  low_gain: number;
  mid_freq: number;
  mid_gain: number;
  mid_q: number;
  high_freq: number;
  high_gain: number;
  gate_threshold: number;
  gate_range: number;
  threshold: number;
  ratio: number;
  attack: number;
  release: number;
  loudness: number;
};

// ---------- reel_ir: the overlays and the sound effects ----------

type AnyOverlay = {
  words: string | null; // when it appears: words or at, one of them
  nth: number;
  event: "start" | "end" | "cut";
  at: number | null;
  dur: number | null; // until when: dur or until, one of them
  until: string | null; // "cut", "scene", or words
  enter: "slide-in" | "fade-in";
  side: "left" | "right" | "top" | "bottom";
  enter_dur: number;
  exit_dur: number;
  by: "auto" | "user"; // auto: proposed and not decided; user: kept, or made by hand
  note: string;
};
type ByHead = AnyOverlay & {
  position: "above" | "overlapping" | "tracking";
  path: [number, number, number][];
  offset: [number, number];
  width: number;
};
export type Icon = ByHead & { type: "icon"; asset: string; confetti: boolean };
export type Text = ByHead & { type: "text"; text: string };
export type Meme = AnyOverlay & { type: "meme"; asset: string; layout: "full-screen" | "top-half" | "centred" };
export type Overlay = Icon | Text | Meme;

export type SoundEffect = {
  asset: string;
  at: number | null; // when it is heard: at, overlay, words or scene, one of them
  overlay: string | null; // an overlay's asset or text
  words: string | null;
  scene: string | null;
  nth: number;
  event: "start" | "landed" | "end";
  offset: number;
  dur: number | null;
  volume: number;
  fade_in: number;
  fade_out: number;
  play: "once" | "loop";
  by: "auto" | "user";
  note: string;
};

// ---------- reel_ir: the creative analysis (C8); times are seconds of the reel ----------

export type Refused = { key: string; name: string; error: string };
/** frame: "check/<key>.jpg". track: from a second of the reel on, its centre, width and height (shares of the frame), and how far down a
 *  top-half meme moves the picture. media: an icon or a text as it is drawn, a sound as it is heard. */
export type ShownEntry = {
  key: string; start: number; end: number; frame: string | null; frame_end: string | null;
  track: [number, number, number, number, number, number][]; media: string | null;
};
export type LeftOutEntry = { key: string; name: string; why: string };
export type Warned = { key: string; text: string };
export type Line = { scene: string; start: number; end: number; text: string };
export type Amount = {
  overlays: number;
  seconds: number;
  every_s: number | null;
  on_screen: number; // share, 0 to 1
  alone: [number, number][]; // stretches of 4 s or more with the presenter alone
};
export type Check = {
  made_at: string;
  cut_saved_at: string;
  ok: boolean;
  refused: Refused[];
  left_out: LeftOutEntry[];
  warnings: Warned[];
  overlays: ShownEntry[];
  sounds: ShownEntry[];
  lines: Line[];
  amount: Amount;
};
export type Ask = { kind: "logo" | "meme" | "clip" | "sound" | "screenshot" | "other"; name: string; why: string; words: string | null };
export type Added = { key: string; kind: "overlay" | "sound"; name: string; note: string; made_by: string | null };
export type IconStyle = "hand" | "8-bit";
export type Report = {
  made_at: string;
  icons: IconStyle;
  minutes: number;
  summary: string;
  added: Added[];
  refused: Refused[];
  asks: Ask[];
  warnings: string[];
  replaced: number;
  kept: number;
};
