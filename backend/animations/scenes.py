"""Draws one animation. This file runs inside the Manim container, away from the rest of the app.

It reads drawing.json, made by app/animations.py, where every number was already calculated.
Text is drawn with Text and never with LaTeX, so a label can never run as a LaTeX command.
"""

import json
import os
from pathlib import Path

from manim import (
    BOLD, DOWN, LEFT, RIGHT, UP, WHITE, Axes, Create, Dot, FadeIn, FadeOut, GrowFromEdge, Line, Rectangle,
    ReplacementTransform, RoundedRectangle, Scene, SurroundingRectangle, Text, VGroup, VMobject, Write, config,
)

BACKGROUND = "#0F172A"
SOFT = "#94A3B8"
BLUE, ORANGE, GREEN, PINK = COLORS = ["#60A5FA", "#FB923C", "#4ADE80", "#F472B6"]
WIDEST = 12.5  # the picture is 14.2 wide and 8 high

config.background_color = BACKGROUND
Text.set_default(font="Noto Sans", color=WHITE)


def text(words: str, size: int = 28, widest: float = WIDEST, **style) -> Text:
    """Text that is made smaller when it would not fit."""
    result = Text(words, font_size=size, **style)
    if result.width > widest:
        result.scale_to_fit_width(widest)
    return result


def word(words: str, size: int, widest: float, x: float, y: float) -> Text:
    """Text standing on the line y, so that words with and without tall letters are level."""
    result = Text("x" + words, font_size=size)
    line = result[0].get_bottom()[1]
    result.remove(result[0])  # the x was only there to find the line
    result.shift([x - result.get_x(), y - line, 0])
    if result.width > widest:
        result.scale(widest / result.width, about_point=[x, y, 0])
    return result


class Animation(Scene):
    def construct(self):
        data = json.loads(Path(os.environ["DRAWING"]).read_text(encoding="utf-8"))
        self.note = None
        title = text(data["title"], 38, weight=BOLD).to_edge(UP, buff=0.4)
        self.play(Write(title), run_time=1)
        {
            "softmax": self.softmax,
            "attention": self.attention,
            "matrix_multiplication": self.matrix_multiplication,
            "waves": self.waves,
        }[data["animation"]](data)
        self.wait(2)

    def say(self, words: str):
        """Show one line at the bottom, in place of the line before."""
        new = text(words, 26, color=SOFT).to_edge(DOWN, buff=0.45)
        if self.note:
            self.play(FadeOut(self.note), run_time=0.3)
        self.play(FadeIn(new), run_time=0.4)
        self.note = new
        self.wait(1.2)

    def softmax(self, data: dict):
        count = len(data["labels"])
        gap = min(2.2, 11 / count)
        places = [(i - (count - 1) / 2) * gap for i in range(count)]

        def bars(values, texts, zero, unit, color):
            result = VGroup()
            for x, value, words in zip(places, values, texts):
                height = max(abs(value) * unit, 0.03)
                bar = Rectangle(width=gap * 0.55, height=height, stroke_width=0, fill_color=color, fill_opacity=0.9)
                bar.move_to([x, zero, 0], aligned_edge=DOWN if value >= 0 else UP)
                label = text(words, 26, gap * 0.9).next_to(bar, UP if value >= 0 else DOWN, buff=0.12)
                result.add(VGroup(bar, label))
            return result

        # The scores share the height between the lowest and the highest value, with zero always included.
        top, low = max(0, *data["scores"]), min(0, *data["scores"])
        unit = 3.4 / ((top - low) or 1)
        zero = -1.55 - low * unit
        line = Line(LEFT * 6, RIGHT * 6, color=SOFT, stroke_width=2).move_to([0, zero, 0])
        names = VGroup(*[word(name, 26, gap * 0.9, x, -2.65) for x, name in zip(places, data["labels"])])
        scores = bars(data["scores"], data["score_texts"], zero, unit, BLUE)
        self.play(Create(line), FadeIn(names))
        self.play(*[GrowFromEdge(bar, DOWN if value >= 0 else UP) for bar, value in zip(scores, data["scores"])])
        self.say("Raw scores can be any number, also below zero.")

        weights = bars(data["weights"], data["weight_texts"], -1.9, 3.8, GREEN)
        self.play(*[FadeOut(label) for _, label in scores], run_time=0.4)
        self.play(
            *[ReplacementTransform(old, new) for (old, _), (new, _) in zip(scores, weights)],
            line.animate.move_to([0, -1.9, 0]),
            run_time=1.6,
        )
        self.play(*[FadeIn(label) for _, label in weights], run_time=0.4)
        self.say("Softmax turns them into positive numbers.")
        self.say("Together they add up to 1.")
        self.say("The highest score gets the largest share.")

    def attention(self, data: dict):
        count, focus = len(data["words"]), data["focus"]
        gap = 12.6 / count

        def row(y):
            boxes = VGroup()
            for i, name in enumerate(data["words"]):
                x = (i - (count - 1) / 2) * gap
                box = RoundedRectangle(
                    width=gap * 0.86, height=0.75, corner_radius=0.12, color=SOFT, fill_color=BACKGROUND, fill_opacity=1
                )
                boxes.add(VGroup(box.move_to([x, y, 0]), word(name, 28, gap * 0.74, x, y - 0.12)))
            return boxes

        upper, lower = row(2.0), row(-1.5)
        self.play(FadeIn(upper), FadeIn(lower))
        self.say("The same words are above and below.")
        self.play(upper[focus][0].animate.set_stroke(ORANGE, 5), upper[focus][1].animate.set_color(ORANGE))
        self.say(f"How much does “{data['words'][focus]}” look at each word?")

        lines, numbers = VGroup(), VGroup()
        for box, weight, words in zip(lower, data["weights"], data["weight_texts"]):
            line = Line(upper[focus].get_bottom(), box.get_top(), color=ORANGE)
            lines.add(line.set_stroke(width=1 + 15 * weight, opacity=0.25 + 0.75 * weight))
            numbers.add(text(words, 26, gap * 0.8, color=ORANGE).next_to(box, DOWN, buff=0.2))
        self.play(*[Create(line) for line in lines], run_time=1.5)
        self.play(FadeIn(numbers))
        self.say("A thicker line means more attention.")
        strongest = [i for i, weight in enumerate(data["weights"]) if weight == max(data["weights"])]
        if len(strongest) == 1:
            self.play(lower[strongest[0]][0].animate.set_stroke(ORANGE, 5))
            self.say(f"It looks most at “{data['words'][strongest[0]]}”.")
        self.say("Before rounding, the numbers add up to 1.")

    def matrix_multiplication(self, data: dict):
        def matrix(rows, color=WHITE):
            cells = VGroup(*[VGroup(*[text(value, 32, 1.05, color=color) for value in row]) for row in rows])
            for r, row in enumerate(cells):
                for c, cell in enumerate(row):
                    cell.move_to([c * 1.25, -r * 0.95, 0])
            # The brackets go around equal boxes, so short and long numbers get the same space.
            wide, high = len(rows[0]) * 1.25, len(rows) * 0.95
            box = Rectangle(width=wide, height=high).move_to([(wide - 1.25) / 2, -(high - 0.95) / 2, 0])
            brackets = VGroup()
            for side in (LEFT, RIGHT):
                corner, end = box.get_corner(UP + side), box.get_corner(DOWN + side)
                brackets.add(
                    VMobject(color=SOFT).set_points_as_corners([corner - side * 0.18, corner, end, end - side * 0.18])
                )
            return VGroup(cells, brackets)

        left, right, result = matrix(data["left"]), matrix(data["right"]), matrix(data["result"], GREEN)
        everything = VGroup(left, text("×", 40), right, text("=", 40), result).arrange(RIGHT, buff=0.3)
        if everything.width > 13:
            everything.scale_to_fit_width(13)
        everything.move_to(UP * 0.7)
        self.play(FadeIn(everything[:4]), FadeIn(result[1]))
        self.say("Each result needs one row and one column.")
        self.play(FadeOut(self.note), run_time=0.3)
        self.note = None

        work = None
        cells = [(r, c) for r in range(len(data["result"])) for c in range(len(data["result"][0]))]
        for r, c in cells:
            column = VGroup(*[row[c] for row in right[0]])
            marks = VGroup(
                SurroundingRectangle(left[0][r], color=BLUE, buff=0.12),
                SurroundingRectangle(column, color=ORANGE, buff=0.12),
            )
            new = text(f"{data['work'][r][c]} = {data['result'][r][c]}", 32).move_to(DOWN * 2.1)
            if work:
                self.play(FadeOut(work), run_time=0.2)
            self.play(Create(marks), FadeIn(new), run_time=0.6)
            self.wait(0.7)
            self.play(FadeIn(result[0][r][c], scale=1.5), run_time=0.4)
            self.play(FadeOut(marks), run_time=0.3)
            work = new
        self.play(FadeOut(work), run_time=0.3)
        self.say("Multiply the pairs, then add them up.")

    def waves(self, data: dict):
        axes = Axes(
            x_range=[0, data["end"], 5], y_range=[-1, 1, 1], x_length=8, y_length=4.2,
            axis_config={"color": SOFT, "include_tip": False},
        ).move_to(LEFT * 2.2 + UP * 0.45)
        ticks = VGroup(*[
            text(str(x), 20, color=SOFT).next_to(axes.c2p(x, -1), DOWN, buff=0.15) for x in range(0, data["end"] + 1, 5)
        ])
        sides = VGroup(*[
            text(name, 20, color=SOFT).next_to(axes.c2p(0, y), LEFT, buff=0.15)
            for y, name in ((-1, "−1"), (0, "0"), (1, "1"))
        ])
        below = text("position in the sentence", 20, color=SOFT).next_to(ticks, DOWN, buff=0.12)
        self.play(Create(axes), FadeIn(ticks), FadeIn(sides), FadeIn(below))

        right_side = VGroup()
        for i, (wave, color) in enumerate(zip(data["waves"], COLORS)):
            points = [axes.c2p(x, y) for x, y in wave["points"]]
            curve = VMobject(color=color, stroke_width=4).set_points_smoothly(points)
            name = text(wave["name"], 24, 2.6, color=color).move_to([2.5, 2.1 - i * 0.6, 0], aligned_edge=LEFT)
            right_side.add(name)
            self.play(Create(curve), FadeIn(name), run_time=1)
        several = len(data["waves"]) > 2
        self.say("Some waves are fast and some are slow." if several else "Two waves with the same speed.")

        old = None
        for pick in data["picks"]:
            x = pick["position"]
            line = Line(axes.c2p(x, -1), axes.c2p(x, 1), color=WHITE, stroke_width=2)
            dots = VGroup(*[Dot(axes.c2p(x, y), color=color) for y, color in zip(pick["values"], COLORS)])
            heading = text(f"position {x}", 24).move_to([5.75, 2.7, 0])
            values = VGroup(heading, *[
                text(words, 24, color=color).move_to([5.75, 2.1 - i * 0.6, 0])
                for i, (words, color) in enumerate(zip(pick["value_texts"], COLORS))
            ])
            new = VGroup(line, dots, values)
            if old:
                self.play(FadeOut(old), run_time=0.3)
            self.play(FadeIn(new), run_time=0.5)
            self.say(f"Position {x} reads one number from each wave.")
            old = new
        ending = f"The first {len(data['waves'])} waves are shown here. " if data["more"] else ""
        self.say(ending + "The numbers show where a word stands.")
