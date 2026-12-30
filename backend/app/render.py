"""Makes a video from a checked form. Manim runs in its own container, which can reach nothing else.

Try it:  python -m app.render animations/examples/softmax.json softmax.mp4
"""

import base64
import json
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path

from pydantic import ValidationError

from app.animations import Animation, drawing, read_form

IMAGE = "manimcommunity/manim:v0.22.1"
SCENES = Path(__file__).parent.parent / "animations" / "scenes.py"
FRAMES = SCENES.with_name("frames.py")
TIME_LIMIT = 180  # seconds
LARGEST = 50 * 1024 * 1024  # bytes
OUT_OF_MEMORY = 137  # how Docker reports that a container was stopped by the system
QUALITY = {"low": "l", "medium": "m", "high": "h"}  # 480p, 720p, 1080p


class RenderError(Exception):
    """No video was made, because of the code. The message is safe to show to the user; details are for the LLM."""

    def __init__(self, message: str, details: str = ""):
        super().__init__(message)
        self.details = details


class RenderUnavailable(Exception):
    """Docker or the Manim image is missing. The code is not to blame, so nobody should repair it."""


def render(animation: Animation, quality: str = "medium") -> bytes:
    """Draw one of our own animations and return the MP4 file."""
    return run_manim(SCENES.read_text(encoding="utf-8"), "Animation", quality, drawing(animation))


def run_manim(code: str, scene: str, quality: str = "medium", data: dict | None = None, draw: bool = True) -> bytes:
    """Run Manim code in a locked container and return the video.

    With draw=False everything is calculated but nothing is drawn. This finds most crashes sooner.
    """
    log = "> /tmp/log 2>&1 || { tail -c 4000 /tmp/log; exit 1; }"
    manim = "manim render --media_dir /tmp/media --progress_bar none"
    if draw:
        video = "/tmp/media/videos/scenes/*/video.mp4"
        script = f"{manim} -q{QUALITY[quality]} -o video /work/scenes.py {scene} {log}; cat {video}"
    else:
        script = f"{manim} -ql --dry_run /work/scenes.py {scene} {log}"
    files = {"scenes.py": code.encode(), "drawing.json": json.dumps(data or {}).encode()}
    output = run_container(files, script)
    if draw and output[4:8] != b"ftyp":  # how every MP4 file starts
        raise RenderError("The video could not be made", "No video was drawn. The scene needs self.play(...).")
    return output


def take_frames(video: bytes) -> list[bytes]:
    """A few still pictures (PNG) from the video, in order. Decoded in the container, because the video is not ours."""
    output = run_container({"video.mp4": video, "frames.py": FRAMES.read_bytes()}, "python /work/frames.py")
    return [base64.b64decode(picture) for picture in json.loads(output)]


def run_container(files: dict[str, bytes], script: str) -> bytes:
    """Run a script that can read these files and nothing else, and return what it prints."""
    name = f"papermotion-render-{uuid.uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(prefix="papermotion-") as folder:
        for file, content in files.items():
            (Path(folder) / file).write_bytes(content)
        try:
            process = subprocess.Popen(
                _command(name, Path(folder), script), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
            )
        except FileNotFoundError:
            raise RenderUnavailable("Docker is not installed") from None

        too_long = threading.Event()

        def stop() -> None:
            # Stopping the docker command does not stop the container itself.
            subprocess.run(["docker", "kill", name], capture_output=True)
            process.kill()

        def time_is_up() -> None:
            too_long.set()
            stop()

        timer = threading.Timer(TIME_LIMIT, time_is_up)
        timer.start()
        try:
            # The code in the container decides what it sends, so we never read more than we accept.
            output = process.stdout.read(LARGEST + 1)
            if len(output) > LARGEST:
                stop()
            result = process.wait()
        finally:
            timer.cancel()
            process.stdout.close()
    if too_long.is_set():
        raise RenderError("Making the video took too long", "It ran for too long. Make it shorter and simpler.")
    if len(output) > LARGEST:
        raise RenderError("The video is too large", "The video is too large. Make it shorter and simpler.")
    if result == OUT_OF_MEMORY:
        raise RenderError("Making the video needed too much memory", "It needed too much memory. Use fewer objects.")
    if result != 0 and output:
        raise RenderError("The video could not be made", output.decode(errors="replace"))
    if result != 0:  # our script always explains itself, so this is Docker
        raise RenderUnavailable("Videos cannot be made now. Is Docker running, with the Manim image?")
    return output


def _command(name: str, work: Path, script: str) -> list[str]:
    return [
        "docker", "run", "--rm", "--name", name,
        "--pull", "never",  # never download anything during a render
        "--network", "none",  # no internet, and no way to reach our database
        "--read-only", "--tmpfs", "/tmp:size=1g,mode=1777",  # nothing on this computer can be written
        "--user", "1000:1000", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--memory", "2g", "--memory-swap", "2g", "--cpus", "2", "--pids-limit", "256",
        "--log-driver", "none",  # Docker must not keep a copy of the video in its logs
        "--env", "HOME=/tmp", "--env", "DRAWING=/work/drawing.json",
        "--volume", f"{work}:/work:ro",
        "--workdir", "/tmp",
        IMAGE,
        # The container also stops by itself. Otherwise it could run forever if our worker is closed in the middle.
        "timeout", "--signal=KILL", str(TIME_LIMIT + 30), "sh", "-c", script,
    ]  # fmt: skip


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("Use: python -m app.render FORM.json VIDEO.mp4")
    try:
        animation = read_form(Path(sys.argv[1]).read_bytes())
        Path(sys.argv[2]).write_bytes(render(animation))
    except ValidationError as error:
        sys.exit("The form is not right:\n" + "\n".join(f"- {e['loc']}: {e['msg']}" for e in error.errors()))
    except RenderError as error:
        sys.exit(f"{error}\n{error.details}".strip())
    except (RenderUnavailable, OSError) as error:
        sys.exit(str(error))
    print(f"Saved {sys.argv[2]}")


if __name__ == "__main__":
    main()
