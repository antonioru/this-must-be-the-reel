"""Fifteen icons drawn with the pen (hand.py), as examples of the look.

They are those of the reel it was chosen on, each with the `width` its overlay had. Read how they
are made before you draw your own, and look at them in hand_examples.png, which this draws again,
each as large as the 720 wide frame showed it:

    .venv/bin/python .claude/skills/creative-analysis/hand_examples.py

A reel's own icons do not go here: their script goes in creative/make/ beside the edit, as SKILL.md
says.
"""

from pathlib import Path

import numpy as np
from hand import (
    AMBER,
    BROWN,
    CREAM,
    INK,
    ORANGE,
    PINK,
    PURPLE,
    RED,
    Hand,
    circle,
    heart,
    rounded,
    spline,
    write,
)


def baby(h: Hand) -> None:
    """A plain baby."""
    for x in (27, 213):
        h.blob(circle(x, 140, 19, n=6), AMBER)
    h.blob(circle(120, 138, 88, 86, n=10), AMBER)
    h.line([(116, 56), (100, 32), (122, 14), (140, 28), (128, 44)], 6)  # a curl of hair
    h.dot(88, 126, 8)
    h.dot(152, 126, 8)
    h.dot(60, 154, 14, PINK)
    h.dot(180, 154, 14, PINK)
    h.blob(circle(120, 208, 13, n=6), None, 5)  # the pacifier's ring
    h.blob(circle(120, 176, 36, 23), PURPLE)
    h.dot(120, 176, 9, CREAM)
    h.poly([(178, 66), (148, 46), (151, 86)], PINK, 5)
    h.poly([(178, 66), (208, 48), (205, 88)], PINK, 5)
    h.blob(circle(178, 66, 9, n=6), PINK, 5)
    for x, y, a in ((58, 98, 55), (46, 116, 70), (194, 116, -70)):
        h.dash(x, y, a, 12, 3.5)


def rings(h: Hand) -> None:
    """Two wedding rings."""

    def ring(cx: float) -> str:
        start = len(h.out)
        outer = h.shake(
            spline(circle(cx, 150, 70, n=10) + h.rng.normal(0, 1.2, (10, 2)), True), True
        )
        inner = h.shake(
            spline(circle(cx, 150, 45, n=9, turn=0.4) + h.rng.normal(0, 1.2, (9, 2)), True), True
        )
        h.fill(outer, AMBER, [inner])
        h.ink(outer, closed=True)
        h.ink(inner, 6, closed=True)
        for a in (205, 232):  # a little shine on the band
            r = np.radians(a)
            h.dash(cx + 58 * np.cos(r), 150 + 58 * np.sin(r), a + 90, 12, 3.5, CREAM)
        return "".join(h.out[start:])

    left = ring(106)
    ring(194)
    # the left ring passes over the right one where they cross at the top: that part of it again
    h.out.append(
        '<clipPath id="over"><circle cx="150" cy="112" r="36"/></clipPath><g '
        f'clip-path="url(#over)">{left}</g>'
    )
    h.poly([(84, 64), (95, 49), (119, 49), (130, 64), (107, 90)], CREAM, 5)
    h.line([(86, 64), (128, 64)], 3.5, amp=0.5)
    heart(h, 238, 60, 0.95)


def knife(h: Hand) -> None:
    """A knife. Its blade is made by hand, as sides() goes."""
    # by hand, as sides() goes, but a blade's point is sharp: no stroke runs past it
    with h.turned(22, 186, -30):
        runs = [
            h.shake(spline(r), pinned=True)
            for r in (
                [(124, -30), (200, -31), (262, -27), (298, -12), (313, 2)],
                [(313, 2), (256, 24), (190, 33), (124, 34)],
                [(124, 34), (124, -30)],
            )
        ]
        h.fill(np.vstack(runs), CREAM)
        for r in runs:
            h.ink(r)
        h.line([(144, 19), (200, 20), (258, 12), (290, 3)], 3.5, amp=0.8)  # the bevel
        for x in (168, 198, 230):
            h.dash(x, -9, 68, 13, 3.5)
        h.blob(rounded(0, -22, 118, 46, 18), ORANGE)
        h.poly([(111, -33), (130, -33), (130, 38), (111, 38)], BROWN)
        h.dot(36, 1, 6)
        h.dot(80, 1, 6)
        h.dash(58, -12, 4, 16, 3)  # the grain of its handle
        h.dash(60, 14, -3, 20, 3)


def chip(h: Hand) -> None:
    """A computer chip."""
    for t in (74, 104, 136, 166):
        for x, y, a in ((t, 24, 90), (t, 216, 90), (24, t, 0), (216, t, 0)):
            h.dash(x, y, a, 30, 8)
    h.blob(rounded(42, 42, 156, 156, 22), PURPLE)
    h.blob(rounded(86, 86, 68, 68, 12), AMBER, 5)
    h.dot(64, 64, 6, CREAM)
    for x, y in ((170, 62), (62, 172), (176, 176)):
        h.dash(x, y, 60, 11, 3, CREAM)


def robot(
    h: Hand,
    cx: float,
    cy: float,
    s: float = 1.0,
    colour: str = PURPLE,
    body: bool = True,
    face: str = "smile",
    bow: bool = False,
) -> None:
    """A robot, the middle of its head at cx, cy: 134 s wide.

    `face`: smile, sad or baby (a pacifier).
    """
    with h.turned(cx, cy, h.rng.normal(0, 2.5), s):
        if body:
            h.line([(-36, 70), (-58, 98)], 6)
            h.line([(36, 70), (58, 98)], 6)
            h.blob(rounded(-34, 50, 68, 56, 15), colour)
            h.dot(0, 77, 7, CREAM if colour == AMBER else AMBER)
        h.line([(0, -46), (1, -66)], 6)
        h.blob(circle(0, -75, 10, n=6), PINK if colour == AMBER else AMBER, 5)
        for x in (-67, 53):
            h.blob(rounded(x, -14, 14, 28, 6), colour, 5)
        h.blob(rounded(-54, -46, 108, 90, 24), colour)
        h.blob(rounded(-40, -32, 80, 60, 15), CREAM, 5)
        h.dot(-17, -8, 6.5)
        h.dot(17, -8, 6.5)
        if face == "baby":
            h.blob(circle(0, 27, 7, n=6), None, 4)  # the pacifier's ring
            h.blob(circle(0, 12, 17, 11), PURPLE, 5)
            h.dot(0, 12, 4.5, CREAM)
        else:
            if face == "sad":
                h.dash(-18, -21, -22, 16, 4)  # brows
                h.dash(18, -21, 22, 16, 4)
            h.line(
                [(-10, 9), (0, 16), (10, 9)]
                if face == "smile"
                else [(-10, 17), (0, 11), (10, 17)],
                4.5,
                amp=0.4,
            )
        h.dot(-29, 9, 6.5, PINK)
        h.dot(29, 9, 6.5, PINK)
        h.dash(-46, -22, 80, 10, 3, CREAM)
        h.dash(46, 14, 80, 10, 3, CREAM)
        if bow:
            h.poly([(41, -50), (18, -65), (20, -35)], PINK, 5)
            h.poly([(41, -50), (64, -64), (62, -34)], PINK, 5)
            h.blob(circle(41, -50, 7, n=6), PINK, 5)


def agents(h: Hand) -> None:
    """Three robots in a row."""
    robot(h, 100, 130, 1.0, ORANGE)
    robot(h, 250, 122, 1.0, PURPLE)
    robot(h, 400, 130, 1.0, AMBER)


def baby_robot(h: Hand) -> None:
    """The baby as a robot: a head alone, as the plain one is."""
    robot(h, 100, 124, 1.34, AMBER, body=False, face="baby", bow=True)


def robot_sad(h: Hand) -> None:
    """A sad robot beside a broken heart."""
    robot(h, 112, 142, 1.5, PURPLE, body=False, face="sad")
    heart(h, 274, 138, 1.9, w=6)
    crack = np.array([(274, 122), (264, 140), (281, 152), (269, 176)], float)
    for a, b in zip(crack, crack[1:]):
        h.ink(h.shake(spline([a, b]), amp=0.6), 5)


def board(h: Hand) -> None:
    """A message board: sticky notes on cork."""
    h.blob(rounded(10, 10, 300, 210, 22), BROWN)
    for x, y, a in ((30, 118, 70), (290, 60, 80), (160, 204, 5), (58, 196, 20), (268, 186, -30)):
        h.dash(x, y, a, 9, 3, CREAM)  # the cork
    for k, (x, y, turn, colour) in enumerate(
        (
            (68, 74, -6, AMBER),
            (160, 70, 4, PINK),
            (252, 76, -4, PURPLE),
            (114, 156, 5, CREAM),
            (206, 154, -5, ORANGE),
        )
    ):
        with h.turned(x, y, turn):
            h.poly([(-31, -31), (31, -31), (31, 31), (-31, 31)], colour, 5)
            if k == 1:
                heart(h, 0, 6, 0.72, RED, 4)
            else:
                h.line([(-17, -1), (17, -2)], 4, amp=0.5)
                h.line([(-17, 13), (6, 12)], 4, amp=0.5)
            h.blob(circle(0, -22, 6, n=6), RED, 3.5)  # its pin


def notes(h: Hand) -> None:
    """Music notes."""
    h.line([(111, 216), (111, 74)], 9)
    h.line([(215, 190), (215, 48)], 9)
    h.poly([(104, 66), (222, 38), (222, 78), (104, 106)], PINK)
    for x, y in ((80, 222), (184, 196)):
        with h.turned(x, y, -20):
            h.blob(circle(0, 0, 36, 26), PINK)
            h.dash(-13, -9, 0, 13, 3.5, CREAM)


def poem(h: Hand) -> None:
    """A love poem on a scroll."""
    h.poly([(38, 30), (194, 28), (196, 244), (36, 246)], CREAM)
    for y in (14, 230):
        h.blob(rounded(20, y, 192, 30, 15), AMBER)
    for y, x in ((88, 168), (116, 148), (144, 162)):
        h.line([(64, y), (x, y - 1)], 5.5, amp=0.8)
    heart(h, 116, 192, 1.3)


def tests_failed(h: Hand) -> None:
    """A clipboard with tests that failed."""
    h.blob(rounded(14, 34, 168, 204, 18), CREAM)
    h.blob(rounded(64, 14, 68, 38, 11), PURPLE)
    for y in (100, 146, 192):
        h.line([(38, y), (102, y - 1)], 5.5, BROWN, amp=0.8)
        h.dash(142, y, 45, 30, 8, RED)
        h.dash(142, y, -45, 30, 8, RED)


def todo(h: Hand) -> None:
    """A list of two things to do, with a heart on the first."""
    h.blob(rounded(8, 8, 424, 176, 26), CREAM)
    for row, (word, colour) in enumerate((("WEDDING", INK), ("WORK", BROWN))):
        y = 34 + 74 * row
        h.blob(circle(52, y + 22, 22, n=7), (PINK, PURPLE)[row], 5)
        write(h, str(row + 1), 46 - 2 * row - (0 if row else 4), y + 9, 26, 5, CREAM)
        end = write(h, word, 92, y + 2, 40, 6.5, colour)
        if not row:
            heart(h, end + 20, y + 20, 0.8)


def goal_drift(h: Hand) -> None:
    """A way that sets off for the target, and bends away from it."""
    h.blob(circle(98, 122, 74, n=10), RED)
    h.blob(circle(98, 122, 50), CREAM, 5)
    h.blob(circle(98, 122, 27, n=7), RED, 5)
    h.dot(98, 122, 8, CREAM)
    h.band(
        [(366, 198), (300, 199), (240, 188), (206, 150), (200, 112), (240, 72), (318, 45)],
        15,
        AMBER,
    )
    h.poly([(310, 20), (360, 31), (327, 70)], AMBER)


def invite(h: Hand) -> None:
    """An invitation in its envelope."""
    h.poly([(18, 30), (282, 26), (286, 186), (14, 190)], CREAM)
    h.line([(22, 34), (150, 122)], 6)
    h.line([(280, 30), (150, 122)], 6)
    h.line([(18, 186), (112, 108)], 5)
    h.line([(284, 182), (188, 108)], 5)
    heart(h, 150, 120, 1.5)


def plug(h: Hand) -> None:
    """A pulled plug."""
    h.line([(70, 96), (44, 100), (36, 134), (10, 152)], 12)  # its cable
    for y in (70, 104):
        h.poly([(148, y), (188, y), (188, y + 14), (148, y + 14)], AMBER, 5)
    h.blob(rounded(66, 56, 88, 74, 20), ORANGE)
    h.dash(90, 82, 80, 13, 3.5, CREAM)
    h.blob(rounded(238, 36, 74, 112, 18), CREAM)
    h.dash(275, 76, 0, 20, 9)
    h.dash(275, 110, 0, 20, 9)
    for x, y, a in ((208, 54, -45), (216, 94, 0), (208, 134, 45)):  # sparks
        h.dash(x, y, a, 20, 7)


# each with the `width` of its overlay: the share of the 720 wide frame it was shown across
ICONS = {
    baby: 0.4,
    rings: 0.46,
    knife: 0.5,
    board: 0.5,
    baby_robot: 0.32,
    plug: 0.38,
    chip: 0.38,
    agents: 0.66,
    notes: 0.34,
    poem: 0.34,
    tests_failed: 0.3,
    todo: 0.64,
    robot_sad: 0.55,
    goal_drift: 0.6,
    invite: 0.38,
}

# the picture of the look: each example as large as the frame showed it, on its footage's colour
if __name__ == "__main__":
    import cv2
    import resvg_py

    pics, gap = [], 36
    for make, width in ICONS.items():
        # an icon's name is the seed of its hand: it comes out the same every time
        h = Hand(make.__name__)
        make(h)
        wide, high = h.size()
        print(
            f"{make.__name__:13}{wide:4.0f} x {high:3.0f} units, shown {width * 720:3.0f} px "
            f"wide: {width * 720 / wide:.2f} px a unit"
        )
        # its box: 2 more a side
        png = resvg_py.svg_to_bytes(svg_string=h.svg(), width=round(width * 720 * (1 + 4 / wide)))
        pics.append(cv2.imdecode(np.frombuffer(bytes(png), np.uint8), cv2.IMREAD_UNCHANGED))
    rows = [pics[i : i + 4] for i in range(0, len(pics), 4)]
    wide = max(sum(p.shape[1] + gap for p in r) for r in rows) + gap
    # BGR
    sheet = np.full(
        (sum(max(p.shape[0] for p in r) + gap for r in rows) + gap, wide, 3),
        (181, 95, 90),
        np.uint8,
    )
    y = gap
    for r in rows:
        x, tall = (wide - sum(p.shape[1] + gap for p in r) + gap) // 2, max(p.shape[0] for p in r)
        for p in r:
            top, a = y + (tall - p.shape[0]) // 2, p[..., 3:] / 255
            sheet[top : top + p.shape[0], x : x + p.shape[1]] = p[..., :3] * a + sheet[
                top : top + p.shape[0], x : x + p.shape[1]
            ] * (1 - a)
            x += p.shape[1] + gap
        y += tall + gap
    out = Path(__file__).with_suffix(".png")
    cv2.imwrite(str(out), sheet)
    print(out)
