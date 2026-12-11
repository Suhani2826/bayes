"""Visual style and helpers that AI-written scenes import with `from kit import *`.

Keep every helper simple and well-tested: the AI leans on these instead of
inventing fragile layout code, which means fewer failed renders.
"""
from manim import *  # noqa: F401,F403

config.background_color = "#0b0d12"

# The look: deep background, blue/teal/yellow accents, soft whites.
INK = "#ece6e2"
MUTED = "#8a8f98"
ACCENT = YELLOW_C
PALETTE = [BLUE_C, TEAL_C, YELLOW_C, RED_C, GREEN_C, PURPLE_B, GOLD_C, MAROON_B]

Text.set_default(color=INK)
MathTex.set_default(color=INK)
Tex.set_default(color=INK)

FRAME_W = 13.0   # usable width  (full frame is ~14.2)
FRAME_H = 7.2    # usable height (full frame is 8)


def fit(mob, max_width: float = FRAME_W, max_height: float = FRAME_H):
    """Shrink a mobject so it fits on screen. Never enlarges."""
    if mob.width > max_width:
        mob.scale_to_fit_width(max_width)
    if mob.height > max_height:
        mob.scale_to_fit_height(max_height)
    return mob


def title_text(text: str, color=INK, font_size: float = 48):
    return fit(Text(text, color=color, font_size=font_size, weight=BOLD), max_width=12)


def body_text(text: str, color=INK, font_size: float = 32, max_width: float = 11):
    """Plain sentence(s). Use '\\n' for manual line breaks."""
    return fit(Text(text, color=color, font_size=font_size, line_spacing=1.2), max_width=max_width)


def label_box(text: str, color=BLUE_C, font_size: float = 28, width: float | None = None, height: float | None = None):
    """Rounded box with centered text. Returns VGroup(box, label); box is [0], label is [1]."""
    label = Text(text, color=INK, font_size=font_size)
    w = width or max(label.width + 0.6, 1.6)
    h = height or max(label.height + 0.5, 0.9)
    if label.width > w - 0.3:
        label.scale_to_fit_width(w - 0.3)
    box = RoundedRectangle(corner_radius=0.18, width=w, height=h, color=color,
                           fill_color=color, fill_opacity=0.18, stroke_width=3)
    label.move_to(box)
    return VGroup(box, label)


def flow(labels: list[str], direction=RIGHT, colors=None, buff: float = 0.7, font_size: float = 26):
    """A chain of labelled boxes joined by arrows, e.g. a process or cause -> effect.

    Returns VGroup(boxes, arrows) where boxes and arrows are VGroups you can animate one by one.
    """
    colors = colors or PALETTE
    boxes = VGroup(*[label_box(t, color=colors[i % len(colors)], font_size=font_size) for i, t in enumerate(labels)])
    boxes.arrange(direction, buff=buff)
    arrows = VGroup(*[Arrow(boxes[i].get_edge_center(direction), boxes[i + 1].get_edge_center(-direction),
                            buff=0.1, color=MUTED, stroke_width=4)
                      for i in range(len(boxes) - 1)])
    group = VGroup(boxes, arrows)
    fit(group)
    return group


def cycle(labels: list[str], radius: float = 2.4, colors=None, font_size: float = 24):
    """Boxes placed around a circle with curved arrows between them (water cycle, life cycles...).

    Returns VGroup(boxes, arrows).
    """
    colors = colors or PALETTE
    n = len(labels)
    boxes = VGroup()
    for i, t in enumerate(labels):
        b = label_box(t, color=colors[i % len(colors)], font_size=font_size)
        angle = PI / 2 - TAU * i / n
        b.move_to(radius * np.array([np.cos(angle), np.sin(angle), 0]))
        boxes.add(b)
    arrows = VGroup(*[CurvedArrow(boxes[i].get_center(), boxes[(i + 1) % n].get_center(),
                                  angle=-TAU / (n + 2), color=MUTED, stroke_width=3)
                      for i in range(n)])
    for a, i in zip(arrows, range(n)):
        a.scale(0.55, about_point=a.point_from_proportion(0.5))
    group = VGroup(boxes, arrows)
    fit(group)
    return group


def timeline(events: list[tuple[str, str]], width: float = 12, color=BLUE_C, font_size: float = 22):
    """Horizontal timeline. events = [("1492", "Columbus sails"), ...].

    Returns VGroup(line, dots, labels) where labels[i] is VGroup(date, caption).
    """
    line = Line(LEFT * width / 2, RIGHT * width / 2, color=MUTED, stroke_width=4)
    n = len(events)
    dots, labels = VGroup(), VGroup()
    for i, (date, caption) in enumerate(events):
        x = -width / 2 + width * (i + 0.5) / n
        dot = Dot([x, 0, 0], color=PALETTE[i % len(PALETTE)], radius=0.11)
        d = Text(date, font_size=font_size + 4, color=PALETTE[i % len(PALETTE)], weight=BOLD)
        c = Text(caption, font_size=font_size, color=INK)
        c.scale_to_fit_width(min(c.width, width / n - 0.2))
        up = 1 if i % 2 == 0 else -1
        d.next_to(dot, UP * up, buff=0.3)
        c.next_to(d, UP * up, buff=0.15)
        dots.add(dot)
        labels.add(VGroup(d, c))
    group = VGroup(line, dots, labels)
    fit(group)
    return group


def bullet_list(items: list[str], font_size: float = 30, color=INK, bullet_color=ACCENT):
    """Left-aligned bullet points. Returns VGroup of rows (animate them one at a time)."""
    rows = VGroup()
    for t in items:
        dot = Dot(color=bullet_color, radius=0.07)
        txt = Text(t, font_size=font_size, color=color)
        rows.add(VGroup(dot, txt).arrange(RIGHT, buff=0.25))
    rows.arrange(DOWN, aligned_edge=LEFT, buff=0.35)
    fit(rows)
    return rows


def highlight(mob, color=ACCENT):
    """A rectangle around something, to draw attention to it."""
    return SurroundingRectangle(mob, color=color, buff=0.15, corner_radius=0.1, stroke_width=4)


def labeled_arrow(start, end, text: str, color=MUTED, font_size: float = 22):
    """Arrow from start to end with a small label beside its midpoint. Returns VGroup(arrow, label)."""
    arrow = Arrow(start, end, buff=0.1, color=color, stroke_width=4)
    label = Text(text, font_size=font_size, color=color).next_to(arrow.get_center(), UP, buff=0.12)
    return VGroup(arrow, label)


def stick_figure(color=INK, height: float = 2.0):
    """A simple person, for stories and history scenes."""
    head = Circle(radius=0.25, color=color, stroke_width=4)
    body = Line(ORIGIN, DOWN * 0.9, color=color, stroke_width=4).next_to(head, DOWN, buff=0)
    arms = Line(LEFT * 0.45, RIGHT * 0.45, color=color, stroke_width=4).move_to(body.get_top() + DOWN * 0.3)
    hip = body.get_bottom()
    legs = VGroup(Line(hip, hip + DOWN * 0.6 + LEFT * 0.35, color=color, stroke_width=4),
                  Line(hip, hip + DOWN * 0.6 + RIGHT * 0.35, color=color, stroke_width=4))
    fig = VGroup(head, body, arms, legs)
    fig.scale_to_fit_height(height)
    return fig


def clear_scene(scene, run_time: float = 0.6):
    """Fade out everything currently on screen."""
    if scene.mobjects:
        scene.play(*[FadeOut(m) for m in scene.mobjects], run_time=run_time)


# Names AI models often invent or remember from old Manim versions. Mapping them to the real
# thing turns a guaranteed crash-and-retry into a working scene.
MathMatrix = Matrix
TexMatrix = Matrix
ShowCreation = Create
TextMobject = Text
TexMobject = MathTex
TexText = Tex
FadeInFrom = FadeIn
GrowFromEdge = GrowFromEdge if "GrowFromEdge" in globals() else FadeIn


# ---------------------------------------------------------------------------
# Layout checker. `from kit import *` comes after `from manim import *`, so AI-written
# `class SceneN(Scene)` gets this Scene, which checks the screen after every animation:
# text overlapping other text, or text leaving the frame, raises LayoutError with a precise
# description the AI can use to fix its code. With KIT_STRICT_LAYOUT=0 it only warns.
# ---------------------------------------------------------------------------
import os as _os
import sys as _sys

_ManimScene = Scene
_TEXT_TYPES = (Text, MarkupText, Paragraph, SingleStringMathTex, DecimalNumber)
_X_LIMIT, _Y_TOP, _Y_BOTTOM = 7.05, 3.95, -3.95


class LayoutError(Exception):
    pass


def _text_leaves(mob, out):
    """Text-like mobjects, without descending into their own letters/parts."""
    if isinstance(mob, _TEXT_TYPES):
        out.append(mob)
        return out
    for sub in mob.submobjects:
        _text_leaves(sub, out)
    return out


def _label(mob) -> str:
    s = getattr(mob, "original_text", None) or getattr(mob, "text", None) or getattr(mob, "tex_string", None)
    if s is None and hasattr(mob, "number"):
        s = str(mob.number)
    s = " ".join(str(s or type(mob).__name__).split())
    return (s[:40] + "…") if len(s) > 40 else s


def _visible(mob) -> bool:
    """Visible if any drawn piece of it is (containers like MathTex have no opacity of their own)."""
    if mob.width < 0.01:
        return False
    for part in mob.family_members_with_points():
        try:
            if max(part.get_fill_opacity(), part.get_stroke_opacity()) > 0.15:
                return True
        except Exception:
            return True
    return False


def _box(mob):
    return mob.get_left()[0], mob.get_bottom()[1], mob.get_right()[0], mob.get_top()[1]


class Scene(_ManimScene):
    _kit_step = 0

    def play(self, *args, **kwargs):
        super().play(*args, **kwargs)
        self._kit_step += 1
        self._kit_check()

    def _kit_check(self):
        texts = []
        for m in self.mobjects:
            texts.extend(t for t in _text_leaves(m, []) if _visible(t))
        problems = []
        for t in texts:
            x0, y0, x1, y1 = _box(t)
            if x0 < -_X_LIMIT or x1 > _X_LIMIT or y1 > _Y_TOP or y0 < _Y_BOTTOM:
                problems.append(f'"{_label(t)}" goes off screen (its box spans x {x0:.1f}..{x1:.1f}, '
                                f'y {y0:.1f}..{y1:.1f}; the screen is x -7..7, y -4..4)')
        for i in range(len(texts)):
            ax0, ay0, ax1, ay1 = _box(texts[i])
            for j in range(i + 1, len(texts)):
                bx0, by0, bx1, by1 = _box(texts[j])
                w, h = min(ax1, bx1) - max(ax0, bx0), min(ay1, by1) - max(ay0, by0)
                if w <= 0 or h <= 0:
                    continue
                smaller = min((ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0)) or 1
                if w * h / smaller > 0.12:  # ignore barely-touching edges
                    problems.append(f'"{_label(texts[i])}" overlaps "{_label(texts[j])}" '
                                    f'near x={(max(ax0, bx0) + min(ax1, bx1)) / 2:.1f}, y={(max(ay0, by0) + min(ay1, by1)) / 2:.1f}')
        if problems:
            msg = (f"Layout problem after animation #{self._kit_step} (self.play call number {self._kit_step}): "
                   + "; ".join(problems[:4])
                   + ". Fix: move things apart (next_to / arrange / to_edge with buff), make them smaller, "
                     "or FadeOut the old text before showing new text in the same place.")
            if _os.environ.get("KIT_STRICT_LAYOUT", "1") == "1":
                raise LayoutError(msg)
            print("WARNING: " + msg, file=_sys.stderr)
