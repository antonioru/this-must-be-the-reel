"""The patterns behind the articles (shared/library.py): which files of the library are some, what
an edit calls one, and which files an entry names.
"""

from pathlib import Path

from shared import Icon, Meme, library


def test_patterns(tmp_path: Path) -> None:
    assert library.patterns(tmp_path) == [], "a library without any"
    (tmp_path / "patterns").mkdir()
    for name in ("b.JPG", "a.png", ".hidden.png", "notes.txt", "moving.gif"):
        (tmp_path / "patterns" / name).touch()
    (tmp_path / "patterns/folder.png").mkdir()
    a, b = library.patterns(tmp_path)  # by name: the pictures that a browser and the render read
    assert (a.name, b.name) == ("a.png", "b.JPG")
    assert library.pattern_asset(b) == "overlays/pattern-b.JPG"
    assert library.pattern_of("overlays/pattern-b.JPG", tmp_path) == b
    assert library.pattern_of("overlays/pattern-none.png", tmp_path) is None
    assert library.pattern_of("overlays/b.JPG", tmp_path) is None


def test_files_of_an_entry() -> None:
    meme = dict(type="meme", asset="overlays/cat.gif", layout="top-half", at=1, dur=1)
    assert library.files_of(Meme(**meme)) == ["overlays/cat.gif"]
    assert library.files_of(Meme(**meme, pattern=library.pattern_asset(Path("b.JPG")))) == [
        "overlays/cat.gif",
        "overlays/pattern-b.JPG",
    ]
    assert library.files_of(Icon(type="icon", asset="overlays/sun.svg", at=1)) == [
        "overlays/sun.svg"
    ]
