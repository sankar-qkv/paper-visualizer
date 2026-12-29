"""The animations we can make. Each one has a strict form, and our own code calculates every number.

The result is a plain list of things to draw. animations/scenes.py draws it with Manim and calculates nothing.
"""

import math
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator


def _printable(text: str) -> str:
    if not text.isprintable():
        raise ValueError("Use normal letters, numbers and signs only")
    return text


def _text(longest: int):
    limits = StringConstraints(strip_whitespace=True, min_length=1, max_length=longest)
    return Annotated[str, limits, AfterValidator(_printable)]


def _decimals(most: int) -> AfterValidator:
    """Numbers are shown as they are, never rounded, or a sum on screen could look wrong."""

    def check(value: float) -> float:
        if round(value, most) != value:
            raise ValueError(f"Use at most {most} decimal{'s' if most > 1 else ''}")
        return value

    return AfterValidator(check)


Title = _text(50)
Label = _text(10)
Score = Annotated[float, Field(ge=-10, le=10, allow_inf_nan=False), _decimals(2)]
Cell = Annotated[float, Field(ge=-99, le=99, allow_inf_nan=False), _decimals(1)]
Matrix = Annotated[
    list[Annotated[list[Cell], Field(min_length=1, max_length=3)]], Field(min_length=1, max_length=3)
]


class _Form(BaseModel):
    model_config = ConfigDict(extra="forbid")  # an unknown field is refused, not ignored

    title: Title


class Softmax(_Form):
    """Bars of raw scores change into bars that add up to 1."""

    animation: Literal["softmax"]
    labels: list[Label] = Field(min_length=2, max_length=6)
    scores: list[Score]

    @model_validator(mode="after")
    def one_score_for_each_label(self):
        if len(self.labels) != len(self.scores):
            raise ValueError("Give exactly one score for each label")
        return self

    def drawing(self) -> dict:
        weights = softmax(self.scores)
        return {
            "labels": self.labels,
            "scores": self.scores,
            "score_texts": [number(score) for score in self.scores],
            "weights": weights,
            "weight_texts": [share(weight) for weight in weights],
        }


class Attention(_Form):
    """Lines join one word to all the words. A thicker line means more attention."""

    animation: Literal["attention"]
    words: list[Label] = Field(min_length=2, max_length=7)
    focus: int = Field(ge=0, description="Which word looks at the others. The first word is 0.")
    scores: list[Score] = Field(description="How strongly the chosen word matches each word, before softmax.")

    @model_validator(mode="after")
    def everything_fits_the_words(self):
        if len(self.words) != len(self.scores):
            raise ValueError("Give exactly one score for each word")
        if self.focus >= len(self.words):
            raise ValueError("The focus must be one of the words")
        return self

    def drawing(self) -> dict:
        weights = softmax(self.scores)
        return {
            "words": self.words,
            "focus": self.focus,
            "weights": weights,
            "weight_texts": [share(weight) for weight in weights],
        }


class MatrixMultiplication(_Form):
    """A row and a column light up, and the result fills in."""

    animation: Literal["matrix_multiplication"]
    left: Matrix
    right: Matrix

    @model_validator(mode="after")
    def the_sizes_fit(self):
        for matrix in (self.left, self.right):
            if len({len(row) for row in matrix}) != 1:
                raise ValueError("All rows of a matrix need the same length")
        if len(self.left[0]) != len(self.right):
            raise ValueError("The left matrix needs as many columns as the right matrix has rows")
        return self

    def drawing(self) -> dict:
        columns = list(zip(*self.right))
        cells = [[list(zip(row, column)) for column in columns] for row in self.left]
        return {
            "left": [[number(value) for value in row] for row in self.left],
            "right": [[number(value) for value in row] for row in self.right],
            "result": [[number(sum(a * b for a, b in pairs)) for pairs in row] for row in cells],
            # The calculation of each cell, such as "1 × 5 + 2 × 7"
            "work": [
                [" + ".join(f"{_in_sum(a)} × {_in_sum(b)}" for a, b in pairs) for pairs in row] for row in cells
            ],
        }


class Waves(_Form):
    """Sine and cosine waves are drawn, and each position picks its values from them."""

    animation: Literal["waves"]
    size: int = Field(ge=2, le=512, multiple_of=2, description="How many numbers each position gets (d_model).")
    positions: list[Annotated[int, Field(ge=0, le=20)]] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def positions_differ(self):
        if len(set(self.positions)) != len(self.positions):
            raise ValueError("Each position may be used once")
        return self

    def drawing(self) -> dict:
        end = 20
        shown = list(range(min(self.size, 4)))  # more waves than this cannot be told apart on screen
        steps = [end * step / 200 for step in range(201)]
        return {
            "end": end,
            "waves": [
                {
                    "name": f"{'sin' if dimension % 2 == 0 else 'cos'}, number {dimension}",
                    "points": [[x, position_value(x, dimension, self.size)] for x in steps],
                }
                for dimension in shown
            ],
            "picks": [
                {
                    "position": position,
                    "values": (values := [position_value(position, d, self.size) for d in shown]),
                    "value_texts": [number(value) for value in values],
                }
                for position in sorted(self.positions)
            ],
            "more": self.size > len(shown),
        }


Animation = Annotated[Softmax | Attention | MatrixMultiplication | Waves, Field(discriminator="animation")]
_ADAPTER = TypeAdapter(Animation)


def read_form(data: str | bytes) -> Animation:
    """Check JSON against the forms. Raises pydantic.ValidationError if anything does not fit."""
    return _ADAPTER.validate_json(data)


def drawing(animation: Animation) -> dict:
    """Everything the scene needs, already calculated."""
    return {"animation": animation.animation, "title": animation.title, **animation.drawing()}


def softmax(scores: list[float]) -> list[float]:
    powers = [math.exp(score - max(scores)) for score in scores]  # subtracting the maximum avoids huge numbers
    return [power / sum(powers) for power in powers]


def position_value(position: float, dimension: int, size: int) -> float:
    """Positional encoding from "Attention Is All You Need", section 3.5."""
    angle = position / 10000 ** (2 * (dimension // 2) / size)
    return math.sin(angle) if dimension % 2 == 0 else math.cos(angle)


def share(weight: float) -> str:
    """Softmax never gives 0, so a very small share is not shown as 0.00."""
    return f"{weight:.2f}" if weight >= 0.005 else "<0.01"


def number(value: float) -> str:
    """At most two decimals, and a real minus sign: 2, 0.5, −1.25."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "0") else text.replace("-", "−")


def _in_sum(value: float) -> str:
    text = number(value)
    return f"({text})" if text.startswith("−") else text
