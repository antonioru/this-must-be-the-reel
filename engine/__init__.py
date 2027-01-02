"""The engine: all work on the video.

It analyses a multi-take talking-head recording into output/analysis/, starts its edit in
output/edit/ and renders the edit.
"""

import json
from pathlib import Path

_MANIFEST = Path(__file__).parents[1] / ".claude-plugin" / "plugin.json"
# the version of the app, which each analysis writes down
__version__: str = json.loads(_MANIFEST.read_text())["version"]
