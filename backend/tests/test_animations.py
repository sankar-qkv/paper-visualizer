import json
import shutil
import subprocess
import sys
import uuid
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageChops
from pydantic import ValidationError

from app import render as renderer
from app.animations import drawing, read_form
from app.scene_code import find_problems

EXAMPLES = sorted((Path(__file__).parent.parent / "animations" / "examples").glob("*.json"))
SOFTMAX = {"animation": "softmax", "title": "Softmax", "labels": ["a", "b"], "scores": [0, 1]}
ATTENTION = {"animation": "attention", "title": "Attention", "words": ["a", "b"], "focus": 0, "scores": [0, 1]}
MATRICES = {"animation": "matrix_multiplication", "title": "Matrices", "left": [[1, 2]], "right": [[3], [4]]}
WAVES = {"animation": "waves", "title": "Waves", "size": 4, "positions": [0, 1]}


def has_manim():
    if not shutil.which("docker"):
        return False
    return subprocess.run(["docker", "image", "inspect", renderer.IMAGE], capture_output=True).returncode == 0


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
    command = renderer._command("name", tmp_path, "true")
    line = " ".join(command)
    for rule in ("--network none", "--read-only", "--cap-drop ALL", "--user 1000:1000", "--memory 2g"):
        assert rule in line
    # The only folder it can see is the one made for this video, and it cannot write there.
    assert [command[i + 1] for i, word in enumerate(command) if word == "--volume"] == [f"{tmp_path}:/work:ro"]


def test_a_container_that_never_stops_or_sends_too_much_is_killed(monkeypatch):
    killed = []

    def pretend(script):
        """Run a small Python program in place of the container."""
        monkeypatch.setattr(renderer, "_command", lambda *args: [sys.executable, "-c", script])

    monkeypatch.setattr(subprocess, "run", lambda command, **options: killed.append(command[:2]))
    monkeypatch.setattr(renderer, "TIME_LIMIT", 1)
    pretend("import time; time.sleep(60)")
    with pytest.raises(renderer.RenderError, match="too long"):
        renderer.run_manim("", "Animation")

    monkeypatch.setattr(renderer, "TIME_LIMIT", 30)
    monkeypatch.setattr(renderer, "LARGEST", 1000)
    pretend("while True: print('x' * 1000)")
    with pytest.raises(renderer.RenderError, match="too large"):
        renderer.run_manim("", "Animation")
    assert killed == [["docker", "kill"]] * 2


@pytest.mark.skipif(not has_manim(), reason="needs Docker and the Manim image")
def test_a_forgotten_container_stops_by_itself(monkeypatch, tmp_path):
    monkeypatch.setattr(renderer, "TIME_LIMIT", -27)  # so its own limit is 3 seconds
    name = f"papermotion-render-test-{uuid.uuid4().hex[:8]}"
    # This program even ignores a polite request to stop.
    subprocess.run(renderer._command(name, tmp_path, "trap '' TERM; while true; do sleep 1; done"), timeout=40)
    left = subprocess.run(["docker", "ps", "-aq", "--filter", f"name={name}"], capture_output=True, text=True)
    assert left.stdout == ""


@pytest.mark.parametrize(
    "code",
    [
        "import os",
        "from subprocess import run",
        "from manim.utils import *",
        "open('/etc/passwd')",
        "eval('1')",
        "().__class__.__bases__",
        "ImageMobject('x.png')",
        "x = = 1",
        "pass",  # no scene
    ],
)
def test_code_from_the_llm_that_breaks_a_rule_is_refused(code):
    scene = "from manim import *\nimport math\nclass Concept(Scene):\n    def construct(self):\n        pass\n"
    assert find_problems(scene) == []
    assert find_problems(code if code == "pass" else scene + code)


@pytest.mark.skipif(not has_manim(), reason="needs Docker and the Manim image")
@pytest.mark.parametrize("example", EXAMPLES, ids=lambda path: path.stem)
def test_every_example_makes_a_video(example):
    video = renderer.render(read_form(example.read_bytes()), quality="low")
    assert video[4:8] == b"ftyp"  # how every MP4 file starts


@pytest.mark.skipif(not has_manim(), reason="needs Docker and the Manim image")
def test_pictures_show_finished_moments():
    """The same small text is written again and again. No picture may show it half written."""
    code = (
        "from manim import *\nclass Concept(Scene):\n    def construct(self):\n"
        "        for _ in range(4):\n            t = Text('Output = 3 + 4', font_size=24)\n"
        "            self.play(Write(t), run_time=2)\n            self.wait(0.5)\n            self.remove(t)\n"
    )
    frames = renderer.take_frames(renderer.run_manim(code, "Concept", "low"))
    assert len(frames) >= 3
    pictures = [Image.open(BytesIO(frame)).convert("L") for frame in frames]
    for picture in pictures:
        assert ImageChops.difference(picture, pictures[-1]).getextrema()[1] < 80
