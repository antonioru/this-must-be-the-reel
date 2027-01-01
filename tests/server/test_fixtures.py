"""Checks of the example answers in fixtures/api/ (docs/contracts.md, C12): one for each
JSON route of C10, all of one made-up reel. The page is built on them, and the server's tests
compare what it really answers with them (same_shape).
"""

import json
import tempfile
from pathlib import Path

from server.projects import undecided
from server.reel_folder import Place
from shared import (
    Check,
    Color,
    Cover,
    Cut,
    Icon,
    Meme,
    Refused,
    Removed,
    Report,
    Scenes,
    Shots,
    Sound,
    SoundEffect,
    Text,
    entry_key,
)

API = Path(__file__).with_name("fixtures") / "api"
P = "/api/projects/harbour-walk"  # the reel that all the answers about one reel are of

# file: the request it answers. A second file for a route shows another state of it
ROUTES = {
    "projects": "GET /api/projects",
    "project-new": "POST /api/projects",
    "project": f"GET {P}",
    "recording-check": "POST /api/uploads",
    "recording-check-bad": "POST /api/uploads",
    "models": "GET /api/models",  # POST and DELETE answer a Job too, as job-start and job-stop
    "jobs": f"GET {P}/jobs",
    "job-start": f"POST {P}/jobs/export",
    "job-stop": f"DELETE {P}/jobs/export",
    "script": f"GET {P}/script",  # and PUT
    "scenes": f"GET {P}/scenes",
    "cut": f"GET {P}/cut",  # and PUT, as shots, color and sound
    "shots": f"GET {P}/shots",
    "links": f"GET {P}/links",  # and PUT, and POST …/links/show
    "color": f"GET {P}/color",
    "sound": f"GET {P}/sound",
    "sound-level": f"GET {P}/sound-level",
    "color-default": "GET /api/color/default",
    "color-schema": "GET /api/color/schema",
    "color-tables": "GET /api/color/tables",
    "sound-schema": "GET /api/sound/schema",
    "creative": f"GET {P}/creative",  # and PUT
    "library": "GET /api/library",
    "library-file": "POST /api/library/logos",
    "exports": f"GET {P}/exports",
    "cover": f"GET {P}/cover",  # and PUT, and POST …/cover/auto
    "error": f"POST {P}/jobs/render",  # any route's error: here 409
    "error-refused": f"PUT {P}/creative",  # 400, with the entries
}
MAPS = ("options", "criteria", "languages")  # objects whose keys are data, not a format


def fixture(name: str):
    return json.loads((API / f"{name}.json").read_text())


def same_shape(real, example, at: str = "answer") -> bool:
    """True when `real` has the shape of `example`: the same keys and the same JSON types, all the
    way down; null matches anything, and each item of a list has to match one of the example's.
    Else an AssertionError that names the place.
    """
    if real is None or example is None:
        return True
    kinds = [
        (
            "true or false"
            if isinstance(x, bool)
            else "a number"
            if isinstance(x, (int, float))
            else type(x).__name__
        )
        for x in (real, example)
    ]
    assert kinds[0] == kinds[1], f"{at}: {kinds[0]}, not {kinds[1]}"
    if isinstance(real, dict) and at.rpartition(".")[2] not in MAPS:
        assert real.keys() == example.keys(), (
            f"{at}: missing {sorted(example.keys() - real.keys())}, unknown "
            f"{sorted(real.keys() - example.keys())}"
        )
        for k in real:
            same_shape(real[k], example[k], f"{at}.{k}")
    elif isinstance(real, list) and example:
        for i, x in enumerate(real):
            why = []
            for y in example:
                try:
                    same_shape(x, y, f"{at}[{i}]")
                    break
                except AssertionError as e:
                    why.append(str(e))
            else:
                raise AssertionError(
                    f"{at}[{i}] is like none of the example's: {'; '.join(dict.fromkeys(why))}"
                )
    return True


def test_same_shape() -> None:
    a = {
        "n": 1,
        "s": "x",
        "list": [{"type": "a", "x": 1}, {"type": "b", "y": [0.5, 2]}],
        "options": {"size": "4k"},
        "none": None,
    }
    for ok in (
        a,
        a | {"n": 2.5},
        a | {"s": None, "none": [1]},
        a | {"list": []},
        a | {"options": {}},
        a | {"list": [{"type": "c", "y": [1]}] * 3},
    ):
        assert same_shape(ok, a), ok
    for bad, where in (
        (a | {"n": "1"}, "answer.n"),
        (a | {"n": True}, "answer.n"),
        (a | {"more": 1}, "more"),
        ({"n": 1}, "list"),
        (a | {"list": [{"type": "a", "y": 1}]}, "answer.list[0]"),
        (a | {"list": {}}, "answer.list"),
        (a | {"list": [{"type": "b", "y": ["1"]}]}, "answer.list[0].y[0]"),
        ([a], "answer"),
    ):
        try:
            same_shape(bad, a)
        except AssertionError as e:
            assert where in str(e), e
        else:
            raise AssertionError(f"accepted {bad}")


def test_models() -> None:
    """What mirrors a model of shared is one, with every field written out, as the server sends
    it.
    """

    def whole(model, x) -> None:
        assert model.model_validate(x).model_dump(mode="json") == x, model.__name__

    assert sorted(ROUTES) == sorted(f.stem for f in API.iterdir())
    whole(Scenes, fixture("scenes"))
    whole(Cut, fixture("cut"))
    whole(Shots, fixture("shots"))
    whole(Cover, fixture("cover")["cover"])
    for name, model in (("color", Color), ("color-default", Color), ("sound", Sound)):
        whole(model, fixture(name))
    for name, model in (("color-schema", Color), ("sound-schema", Sound)):
        assert fixture(name) == model.model_json_schema(), (
            f"{name}.json is not what the model says now"
        )
    whole(Refused, fixture("error-refused")["entries"][0])
    c = fixture("creative")
    whole(Check, c["check"])
    whole(Report, c["report"])
    entry = {"icon": Icon, "text": Text, "meme": Meme}
    for part in (c, c["removed"]):
        for x in part["overlays"] + part["effects"]:
            model = entry[x["entry"]["type"]] if "type" in x["entry"] else SoundEffect
            whole(model, x["entry"])
            assert x["key"] == entry_key(model.model_validate(x["entry"])), x
    whole(Removed, {k: [x["entry"] for x in c["removed"][k]] for k in ("overlays", "effects")})


def test_one_story() -> None:
    """The answers fit one another, and show the states the page has to draw."""
    c, cut, scenes, jobs, one = (
        fixture(n) for n in ("creative", "cut", "scenes", "jobs", "project")
    )
    check, exports, cards = c["check"], fixture("exports"), fixture("projects")
    slug = P.rpartition("/")[2]
    assert one["slug"] == slug and [x for x in cards["projects"] if x["slug"] == slug] == [
        {k: one[k] for k in cards["projects"][0]}
    ]
    assert (
        fixture("project-new") in cards["projects"]
        and cards["running"] == jobs["running"]
        and jobs["running"]["project"] == slug
    )
    assert fixture("models") == jobs["jobs"]["models"] and all(
        k == j["kind"] for k, j in jobs["jobs"].items()
    )
    assert {j["state"] for j in [*jobs["jobs"].values(), fixture("job-stop")]} == {
        "idle",
        "running",
        "done",
        "failed",
        "stopped",
        "interrupted",
    }
    states = {s["state"] for x in cards["projects"] for s in x["stages"].values()}
    assert states == {"blocked", "ready", "running", "attention", "done"} and any(
        x["problem"] for x in cards["projects"]
    )
    takes = {s["id"]: [t["take"] for t in s["takes"] + s["excluded"]] for s in scenes["scenes"]}
    assert [s["scene"] for s in cut["scenes"]] == list(takes) and all(
        s["take"] in takes[s["scene"]] for s in cut["scenes"]
    )
    assert (
        cut["analysed_at"] == scenes["generated_at"] == one["summary"]["analysed_at"]
        and cut["source"] == scenes["source"]
    )
    assert (
        {x["scene"] for x in check["lines"]} == set(takes)
        and check["cut_saved_at"] == cut["saved_at"]
        and not c["check_stale"]
    )
    # each entry of the edit is shown, left out or refused, once; and some of them each, kept and
    # not decided
    said = [x["key"] for k in ("overlays", "sounds", "left_out", "refused") for x in check[k]]
    entries = c["overlays"] + c["effects"]
    assert sorted(said) == sorted(x["key"] for x in entries) and {
        w["key"] for w in check["warnings"]
    } <= set(said)
    assert all(
        (
            check["left_out"],
            check["refused"],
            check["warnings"],
            c["removed"]["overlays"],
            c["removed"]["effects"],
            c["report"]["asks"],
        )
    )
    for kind in ("overlays", "effects"):
        assert {x["entry"]["by"] for x in c[kind]} == {"auto", "user"}
    assert {x["entry"]["type"] for x in c["overlays"]} == {"icon", "text", "meme"} and c[
        "seconds"
    ] == check["amount"]["seconds"]
    # counted as the server counts them: a picture and its sounds are one
    with tempfile.TemporaryDirectory() as d:
        for name, part in (("overlays", "overlays"), ("sfx", "effects")):
            (Path(d) / f"{name}.json").write_text(
                json.dumps({part: [x["entry"] for x in c[part]]})
            )
        _, todo = undecided(Place(slug, "", Path(d), None, Path(d), Path(d)))
    assert (
        next(o["text"] for o in exports["open"] if o["code"] == "not_reviewed")
        == f"{todo} proposals not reviewed"
    )
    assert one["stages"]["creative"]["note"] == f"{todo} to review"
    assert {x["licence"] for x in exports["credits"]} == {
        "none",
        "credit",
        "own",
        "unknown",
    } and exports["exports"][0]["captions"]["to_check"]
    assert {f"sfx/{x['file']}" for x in exports["credits"]} == {
        x["entry"]["asset"] for x in c["effects"]
    }
