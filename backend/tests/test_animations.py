import json
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import render as renderer
from app.animations import drawing, read_form

EXAMPLES = sorted((Path(__file__).parent.parent / "animations" / "examples").glob("*.json"))
SOFTMAX = {"animation": "softmax", "title": "Softmax", "labels": ["a", "b"], "scores": [0, 1]}
ATTENTION = {"animation": "attention", "title": "Attention", "words": ["a", "b"], "focus": 0, "scores": [0, 1]}
MATRICES = {"animation": "matrix_multiplication", "title": "Matrices", "left": [[1, 2]], "right": [[3], [4]]}
WAVES = {"animation": "waves", "title": "Waves", "size": 4, "positions": [0, 1]}


def draw(form, **changes):
    return drawing(read_form(json.dumps({**form, **changes})))


def test_softmax_is_calculated_correctly():
    assert draw(SOFTMAX)["weight_texts"] == ["0.27", "0.73"]
    # The example that the LLM got wrong in step 16: it said 0.58 and 0.42.
    assert draw(SOFTMAX, scores=[0.71, 0])["weight_texts"] == ["0.67", "0.33"]


def test_shares_are_shown_honestly():
    # Equal scores look equal, and a tiny share does not look like zero.
    assert draw(SOFTMAX, labels=["a", "b", "c"], scores=[1, 1, 1])["weight_texts"] == ["0.33"] * 3
    assert draw(SOFTMAX, scores=[-10, 10])["weight_texts"] == ["<0.01", "1.00"]


def test_matrix_multiplication_is_calculated_correctly():
    result = draw(MATRICES, left=[[1, 2], [3, 4]], right=[[5, 6], [7, -8]])
    assert result["result"] == [["19", "−10"], ["43", "−14"]]
    assert result["work"][0][1] == "1 × 6 + 2 × (−8)"
    assert draw(MATRICES, left=[[0.1, 0.2]])["result"] == [["1.1"]]
    assert draw(MATRICES, left=[[1], [2], [3]], right=[[4, 5]])["result"] == [["4", "5"], ["8", "10"], ["12", "15"]]


def test_waves_follow_the_formula_in_the_paper():
    first, second = draw(WAVES)["picks"]
    assert first["value_texts"] == ["0", "1", "0", "1"]
    assert second["value_texts"] == ["0.84", "0.54", "0.01", "1"]  # sin(1), cos(1), sin(1/100), cos(1/100)


@pytest.mark.parametrize(
    ("form", "changes"),
    [
        (SOFTMAX, {"animation": "explosion"}),
        (SOFTMAX, {"code": "import os"}),
        (SOFTMAX, {"title": "x" * 51}),
        (SOFTMAX, {"title": "two\nlines"}),
        (SOFTMAX, {"labels": ["a"], "scores": [1]}),
        (SOFTMAX, {"scores": [1]}),
        (SOFTMAX, {"scores": [1, 11]}),
        (SOFTMAX, {"scores": [1, 0.123]}),
        (SOFTMAX, {"scores": [1, float("nan")]}),
        (ATTENTION, {"focus": 2}),
        (ATTENTION, {"focus": -1}),
        (MATRICES, {"left": [[1, 2], [3]]}),
        (MATRICES, {"left": [[1, 2, 3]]}),
        (MATRICES, {"left": [[1, 2]] * 4}),
        (WAVES, {"size": 5}),
        (WAVES, {"positions": [1, 1]}),
        (WAVES, {"positions": [21]}),
    ],
)
def test_a_form_that_does_not_fit_is_refused(form, changes):
    draw(form)  # the form itself is fine
    with pytest.raises(ValidationError):
        draw(form, **changes)


def test_the_container_is_locked_down(tmp_path):
    command = " ".join(renderer._command("name", tmp_path, "low"))
    for rule in ("--network none", "--read-only", "--cap-drop ALL", "--user 1000:1000", "--memory 2g", ":/in:ro"):
        assert rule in command


def test_a_render_that_takes_too_long_is_stopped(monkeypatch, tmp_path):
    commands = []

    def run(command, timeout=None, **options):
        commands.append(command)
        if timeout:
            raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(subprocess, "run", run)
    with pytest.raises(renderer.RenderError, match="too long"):
        renderer.render(read_form(json.dumps(SOFTMAX)), tmp_path / "video.mp4")
    started, killed = commands
    assert killed == ["docker", "kill", started[started.index("--name") + 1]]


def has_manim():
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "image", "inspect", renderer.IMAGE], capture_output=True).returncode == 0


@pytest.mark.skipif(not has_manim(), reason="needs Docker and the Manim image")
@pytest.mark.parametrize("example", EXAMPLES, ids=lambda path: path.stem)
def test_every_example_makes_a_video(example, tmp_path):
    video = tmp_path / "video.mp4"
    renderer.render(read_form(example.read_bytes()), video, quality="low")
    assert video.read_bytes()[4:8] == b"ftyp"  # how every MP4 file starts
