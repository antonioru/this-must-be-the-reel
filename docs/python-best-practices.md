# Python best practices

This document tells you how to write Python in this project. Read it before you change a `.py` file.

Each section gives the rule, an example and the official source. A rule with the mark **Project rule** is our own decision. The commands that check
these rules are in [`AGENTS.md`](../AGENTS.md).

Related documents: [project architecture](project-architecture.md), [Claude plugin best practices](claude-plugin-best-practices.md).

## 1. Packages

- Put code in the package that has that job. [Project architecture](project-architecture.md) has the list.
- Give each module one subject. The first line of its docstring says which. When you need the word "and", think about two modules.
- Give a module a name that says what it does: `match_script.py`, not `align.py`.
- Import in one direction only. `engine` and `server` import `shared`. They never import each other.
- Import a module of the same folder with a dot. Import a module of a different folder with its full name:

```python
from engine import ffmpeg
from engine.analysis import loudness

from . import voice_sound
```

- Put a test in `tests/`, in the folder with the name of its package.
- Declare each dependency in [`pyproject.toml`](../pyproject.toml).

The project is one uv project with three packages. We use the flat layout (`server/`), not `src/`. The `src/` layout prevents an import of files
that are not installed. Here uv always installs the packages, so an extra folder has no benefit.

Sources: [PEP 8, imports](https://peps.python.org/pep-0008/#imports), [uv build backend](https://docs.astral.sh/uv/concepts/build-backend/),
[src layout and flat layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/).

## 2. Names

| Item | Form | Example |
|---|---|---|
| Module, function, variable | `lower_case` | `sound_filters` |
| Class | `CapWords` | `SoundEffect` |
| Exception | `CapWords`, with `Error` at the end | `RequestError` |
| Constant | `UPPER_CASE` | `MOST_LINKS` |
| Only for its own module | one `_` at the start | `_headline` |

- Do not use a name with `_` from a different module. Remove the `_` when a second module needs the name. Tests can use these names.
- Use a full word. Use one letter only for a counter, or for a symbol that a formula uses.
- Do not use one name for two types in the same function.

Source: [PEP 8](https://peps.python.org/pep-0008/).

## 3. Format and lint

[Ruff](https://docs.astral.sh/ruff/) formats the code and finds errors. Its settings are in the root [`pyproject.toml`](../pyproject.toml).

- Let `ruff format` set the layout. Do not align code by hand.
- **Project rule:** a line has 99 characters or less. PEP 8 permits 99 when a team agrees. We use the same limit for comments and docstrings.
- Correct a finding. Hide it only when the rule is wrong for that line, and give the rule and the reason:

```python
do_GET = do_POST = do_PUT = do_DELETE = _handle  # noqa: N815  http.server looks for these names
```

Sources: [PEP 8](https://peps.python.org/pep-0008/), [Ruff linter](https://docs.astral.sh/ruff/linter/),
[Ruff formatter](https://docs.astral.sh/ruff/formatter/).

## 4. Type hints

- Give a type to each parameter and to each return value, also in private functions. Tests do not need this.
- Write `str | None`, `list[str]` and `dict[str, int]`. Do not import `Optional`, `List` or `Dict`.
- Accept a general type and return an exact type. Import the general types from `collections.abc`:

```python
from collections.abc import Iterable


def longest(words: Iterable[str]) -> str | None:
    """Return the longest word, or None when there are no words."""
    return max(words, key=len, default=None)
```

- Use a type parameter when the result has the type of an argument:

```python
def read[M: Model](path: Path, model: type[M]) -> M:
    """A file of one of these formats; an empty one when there is none."""
```

- Use `object` for "each type is correct here". Use `Any` only when a library gives you no type, or for options that go to a different function.
- Do not use a list or a dict as a default value. Use `None` or a tuple.
- mypy checks the types. Correct the code first. Use `# type: ignore[code]` with a reason only when mypy cannot know the type.
- Use `assert value  # the reason` only for a fact that the code makes sure of. Do not use it for data of the user: raise an error there.
- mypy examines the code as if on Linux. It does not examine the lines below `if WINDOWS:`. Tests with `as_windows.py` examine them.

Sources: [typing best practices](https://typing.python.org/en/latest/reference/best_practices.html),
[type parameters, PEP 695](https://peps.python.org/pep-0695/),
[mypy and existing code](https://mypy.readthedocs.io/en/stable/existing_code.html).

## 5. Docstrings and comments

- Write a docstring for each module, and for each public class, function and method.
- The first line is one sentence with a period at its end. Write it as a command: "Return the crop." More text comes after an empty line.
- A comment gives the reason. The code already shows what occurs.
- Correct the comment when you change the code.
- **Project rule:** `# ponytail:` marks a simple solution that we selected on purpose. The comment gives its limit and the next step:

```python
# ponytail: reads all files again each time. Keep a cache when a user has more than 1,000 sounds.
```

Many older docstrings describe the result ("The crop of a shot"). Do not change them only for this reason.

Sources: [PEP 257](https://peps.python.org/pep-0257/), [PEP 8](https://peps.python.org/pep-0008/).

## 6. Data and configuration

- Describe each file that the server and the engine exchange as a Pydantic model in `shared`. Do not read a value from a plain `dict` when a model exists.
- Models refuse unknown fields. This finds a spelling error in a file that a person or Claude wrote.
- Write a file with `shared.save`. It writes a complete new file, then replaces the old one. Read a file with `shared.load`, or with
  `shared.read` when it can be missing. For a text use `shared.save_text`, and for what a program or a library writes `shared.writing`.
- Put the settings of the analysis in `engine/config.py`. Do not put a number in the middle of a function. Give it a name, a unit and a
  reason. A name that ends with `_S` is in seconds:

```python
MIN_SAVE_S = 0.12  # a cut must save at least this much time
```

- Read a folder from the functions in `shared.paths`. They know the environment variables, such as `REEL_HOME`.
  Get the files of one reel from `shared.Reel`.
- Do not write a password, a key or a personal path in the code.

Source: [Pydantic models](https://pydantic.dev/docs/validation/latest/concepts/models/).

## 7. Dependencies

- Use the standard library first. Then use a package that is already in the project. Add a new package only when the two cannot do the work.
- Add a package with uv: `uv add NAME`.
- Add a development tool to the `dev` group: `uv add --dev NAME`. Users do not get this group.
- `uv.lock` has the exact versions. Commit it with `pyproject.toml`. Do not write the versions in a second place.
- Do an upgrade on purpose, one package at a time: `uv lock --upgrade-package NAME`. Then run all checks.

Sources: [uv dependencies](https://docs.astral.sh/uv/concepts/projects/dependencies/),
[dependency groups, PEP 735](https://peps.python.org/pep-0735/).

## 8. Errors

- Raise an exception for an error. Do not return a special value or print a message in the middle of the code.
- Catch the exact exception, near the line that raises it. Do not write `except:` alone.
- When you raise a different exception, write `from e` to keep the cause. Write `from None` when your message already contains the cause:

```python
try:
    picture = draw_svg(svg)
except ValueError as e:
    raise ValueError(f"{name}: {e}") from e
```

- Use `with` for files, locks and temporary folders. It releases them after an error too.
- Write the message for the person who reads it: what is wrong, and what to do. A user sees many of these messages in the page.

Source: [errors and exceptions](https://docs.python.org/3/tutorial/errors.html).

## 9. Logs

- Make one logger for each module: `log = logging.getLogger(__name__)`.
- Use the log for progress and warnings. Use `print` only for the result of a command.
- Set up the log only in the program (`__main__.py`), not in a module.
- **Project rule:** the page reads some lines of the log to show the progress, for example `step asr 4/7`. Before you change a log text, find it in
  `server/`.

Source: [logging how-to](https://docs.python.org/3/howto/logging.html).

## 10. Files and other programs

- Use `pathlib.Path`. Use `os.path` only for a function that `Path` does not have.
- Start a program with a list of arguments. Do not use `shell=True`:

```python
subprocess.run(["ffprobe", "-v", "error", str(video)], check=True, capture_output=True)
```

- Set `check=True`, or examine `returncode` yourself.
- **Project rule:** in the engine, run FFmpeg and ffprobe with `ffmpeg.run`. It gives the output, or the error that `__main__.py` puts into words.
  Write the options that belong together in one line, as a group:

```python
data = ffmpeg.run(
    *("ffmpeg", "-v", "error", "-i", str(video), "-map", "0:a:0"),
    *("-af", "atempo=1.1", "-f", "f32le", "-"),
).stdout
```

- **Project rule:** the code must operate on macOS, Windows and Linux. Put a difference between the systems in `shared/os_differences.py`.

Sources: [pathlib](https://docs.python.org/3/library/pathlib.html), [subprocess](https://docs.python.org/3/library/subprocess.html).

## 11. Tests

- Use pytest. Write plain functions with the name `test_…`, and plain `assert` statements.
- Test one behavior in each function. The docstring says which.
- Write the test first when you correct an error. It must fail before the correction.
- Use `pytest.raises` for an error that must come: `with pytest.raises(ValueError, match="no such file"):`. Pydantic's `ValidationError` is a
  `ValueError` too. Do not write `try`, `except` and `raise AssertionError` for this.
- Put back all that a test changes: environment variables, settings, files. Use `monkeypatch` and `tmp_path` for this in new tests:

```python
def test_library_dir(monkeypatch, tmp_path):
    """The variable REEL_LIBRARY_DIR selects the folder."""
    monkeypatch.setenv("REEL_LIBRARY_DIR", str(tmp_path))
    assert library_dir() == tmp_path
```

- Do not use the network, a real recording or Claude. Make a small video with FFmpeg, and use a stand-in program for the rest.
- [`tests/made_up.py`](../tests/made_up.py) makes the files of a reel: its recording and what is measured in it, its scenes, its cut and its edit.
  Say only what your test is about:

```python
film(scene("G1", [shot(10, 11), shot(12, 13, zoom=2)], [("Hello", 10.2, 10.6)]))
```

- Give each test file a different name in the full project. The test files import helpers from each other, and pytest needs different names for
  that.

Sources: [pytest good practices](https://docs.pytest.org/en/stable/explanation/goodpractices.html),
[pytest.raises](https://docs.pytest.org/en/stable/how-to/assert.html#assertions-about-expected-exceptions),
[monkeypatch](https://docs.pytest.org/en/stable/how-to/monkeypatch.html),
[tmp_path](https://docs.pytest.org/en/stable/how-to/tmp_path.html).
