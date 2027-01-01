# What other people made

This Must Be The Reel is by Effortless Technologies, under the MIT licence (`LICENSE`). It contains these parts by others, which keep their own licences:

| Part | Where it is | By | Licence |
|---|---|---|---|
| Geist ExtraBold, the font of the captions | `engine/assets/` | The Geist Project Authors | SIL Open Font License 1.1, in `Geist-OFL-LICENSE.txt` beside it |
| React, react-dom and scheduler | `server/dist/assets/index-*.js` | Meta Platforms, Inc. and affiliates | MIT, below |
| Mantine, the components of the page | `server/dist/assets/index-*.js` and `index-*.css` | Vitaly Rtishchev | MIT, below |
| Tabler Icons, the icons of the page | `server/dist/assets/index-*.js` | Paweł Kuna | MIT, below |
| What Mantine uses: Floating UI, clsx, react-remove-scroll, react-remove-scroll-bar, react-style-singleton, use-callback-ref, use-sidecar and get-nonce | `server/dist/assets/index-*.js` | Floating UI contributors, Luke Edwards, Anton Korzunov | MIT, below |
| tslib, which these use | `server/dist/assets/index-*.js` | Microsoft Corporation | 0BSD, which asks for no notice |
| The colours and the motion of the confetti, after canvas-confetti | `engine/video/overlays.py`, `ui/src/preview/overlays.ts`, `server/dist/assets/index-*.js` | Kiril Vatev | ISC, below |
| The compressor and the gate of the preview's sound, which follow FFmpeg's `af_sidechaincompress.c` and `af_agate.c` | `server/dist/assets/acompressor-*.js` and `agate-*.js`, which are `ui/src/preview/acompressor.js` and `agate.js` | FFmpeg: Copyright (C) 2001-2010 Krzysztof Foltman, Markus Schmidt, Thor Harald Johansen, Damien Zammit and others, (c) 2015 Paul B Mahol | LGPL 2.1 or later, in `server/LICENSE-LGPL-2.1.txt` |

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

## The parts of the page: MIT License

- React, react-dom and scheduler: Copyright (c) Meta Platforms, Inc. and affiliates.
- Mantine (`@mantine/core` and `@mantine/hooks`): Copyright (c) 2021 Vitaly Rtishchev
- Tabler Icons (`@tabler/icons-react`): Copyright (c) 2020-2026 Paweł Kuna
- Floating UI (`@floating-ui/react`): Copyright (c) 2021-present Floating UI contributors
- clsx: Copyright (c) Luke Edwards (lukeed.com)
- react-remove-scroll, react-style-singleton, use-callback-ref and use-sidecar: Copyright (c) 2017 Anton Korzunov
- react-remove-scroll-bar: Copyright (c) 2025 Anton Korzunov
- get-nonce: Copyright (c) 2020 Anton Korzunov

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
