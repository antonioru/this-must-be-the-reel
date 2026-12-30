# defaults: the house style

What every new edit starts from. `reel analyze` copies these files into `output/edit/` when it starts
the edit of a recording, and the page's look "Automatic" goes back to them. The render never
reads this folder: it reads `output/edit/` only.

| file | what | format |
|---|---|---|
| `color.json` | the house look: the colour correction set in the take picker on 21 December 2026, and a skin smoothing of 0.1 | `reel_ir.Color` |

To change the house look, edit `color.json` (each setting's range and meaning are in
[packages/ir](../ir/README.md#colorjson)). Edits that already exist keep their own colour.
