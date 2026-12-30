# What other people made

This Must Be The Reel is by Effortless Technologies, under the MIT licence (`LICENSE`). It contains these parts by others, which keep their own licences:

| Part | Where it is | By | Licence |
|---|---|---|---|
| Geist ExtraBold, the font of the captions | `apps/pipeline/reel_pipeline/assets/` | The Geist Project Authors | SIL Open Font License 1.1, in `Geist-OFL-LICENSE.txt` beside it |
| React, react-dom and scheduler | `apps/ui/reel_ui/dist/assets/index-*.js` | Meta Platforms, Inc. and affiliates | MIT, below |
| The colours and the motion of the confetti, after canvas-confetti | `apps/pipeline/reel_pipeline/overlays.py`, `apps/ui/web/src/exact/overlays.ts`, `apps/ui/reel_ui/dist/assets/index-*.js` | Kiril Vatev | ISC, below |
| The compressor and the gate of the preview's sound, which follow FFmpeg's `af_sidechaincompress.c` and `af_agate.c` | `apps/ui/reel_ui/dist/assets/acompressor-*.js` and `agate-*.js`, which are `apps/ui/web/src/exact/acompressor.js` and `agate.js` | FFmpeg: Copyright (C) 2001-2010 Krzysztof Foltman, Markus Schmidt, Thor Harald Johansen, Damien Zammit and others, (c) 2015 Paul B Mahol | LGPL 2.1 or later, in `apps/ui/LICENSE-LGPL-2.1.txt` |

It does not contain these. It fetches them from their makers when it needs them. It fetches uv, ffmpeg and ffprobe only when this computer has none that it can use:

| Program or model | From | Licence |
|---|---|---|
| uv, which sets the editor up | github.com/astral-sh/uv | MIT or Apache 2.0 |
| Python | github.com/astral-sh/python-build-standalone | Python Software Foundation License 2 |
| The Python packages of `uv.lock`, among them NumPy, OpenCV, Pydantic, resvg-py, PySceneDetect and sherpa-onnx | pypi.org | BSD, Apache 2.0, MIT, MPL 2.0 and PSF 2.0 (typing-extensions): each says its own. As its licence file says, the OpenCV package also holds FFmpeg (LGPL 2.1) and, for macOS and Linux, Qt 5 (LGPL 3) |
| ffmpeg and ffprobe 8.1, in the build of the Jellyfin project | github.com/jellyfin/jellyfin-ffmpeg, release v8.1.3-2, which has their source too | GPL 3 or later |
| Parakeet TDT 0.6B v2, which hears the words of English, by NVIDIA, in the form of the sherpa-onnx project | huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8 | CC BY 4.0 |
| Parakeet TDT 0.6B v3, which hears those of the other languages, by NVIDIA, in the same form | huggingface.co/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8 | CC BY 4.0 |
| YuNet, which finds the face | github.com/opencv/opencv_zoo | MIT |
| MODNet, which cuts out the person for the cover (Windows and Linux) | huggingface.co/Xenova/modnet | Apache 2.0 |

## React, react-dom and scheduler: MIT License

Copyright (c) Meta Platforms, Inc. and affiliates.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"),
to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense,
and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
IN THE SOFTWARE.

## canvas-confetti: ISC License

Copyright (c) 2020, Kiril Vatev

Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee is hereby granted, provided that the above
copyright notice and this permission notice appear in all copies.

THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN
CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
