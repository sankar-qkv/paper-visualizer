"""Makes a video from a checked form. Manim runs in its own container, which can reach nothing else.

Try it:  python -m app.render animations/examples/softmax.json softmax.mp4
"""

import json
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from pydantic import ValidationError

from app.animations import Animation, drawing, read_form

IMAGE = "manimcommunity/manim:v0.22.1"
SCENES = Path(__file__).parent.parent / "animations" / "scenes.py"
TIME_LIMIT = 180  # seconds
LARGEST = 50 * 1024 * 1024  # bytes
QUALITY = {"low": "l", "medium": "m", "high": "h"}  # 480p, 720p, 1080p


class RenderError(Exception):
    """No video was made. The message is safe to show to the user."""


def render(animation: Animation, video: Path, quality: str = "medium") -> None:
    """Draw the animation and save it as an MP4 file."""
    name = f"papermotion-render-{uuid.uuid4().hex[:12]}"
    with tempfile.TemporaryDirectory(prefix="papermotion-") as folder:
        work = Path(folder)
        (work / "in").mkdir()
        (work / "out").mkdir()
        (work / "out").chmod(0o777)  # the user inside the container is not the owner of this folder
        (work / "in" / "drawing.json").write_text(json.dumps(drawing(animation)), encoding="utf-8")
        shutil.copyfile(SCENES, work / "in" / "scenes.py")
        try:
            done = subprocess.run(_command(name, work, quality), capture_output=True, text=True, timeout=TIME_LIMIT,
                                  encoding="utf-8", errors="replace")
        except FileNotFoundError:
            raise RenderError("Docker is not installed") from None
        except subprocess.TimeoutExpired:
            # Stopping the docker command does not stop the container itself.
            subprocess.run(["docker", "kill", name], capture_output=True)
            raise RenderError("Making the video took too long") from None
        made = work / "out" / "video.mp4"
        if done.returncode != 0 or not made.is_file():
            print(done.stderr[-3000:], file=sys.stderr)
            raise RenderError("The video could not be made. Is Docker running?")
        if made.stat().st_size > LARGEST:
            raise RenderError("The video is too large")
        shutil.copyfile(made, video)


def _command(name: str, work: Path, quality: str) -> list[str]:
    return [
        "docker", "run", "--rm", "--name", name,
        "--pull", "never",  # never download anything during a render
        "--network", "none",  # no internet, and no way to reach our database
        "--read-only", "--tmpfs", "/tmp:size=1g,mode=1777",  # only /tmp and /out can be written
        "--user", "1000:1000", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--memory", "2g", "--memory-swap", "2g", "--cpus", "2", "--pids-limit", "256",
        "--env", "HOME=/tmp", "--env", "DRAWING=/in/drawing.json",
        "--volume", f"{work / 'in'}:/in:ro", "--volume", f"{work / 'out'}:/out",
        "--workdir", "/tmp",
        IMAGE,
        "sh", "-c",
        f"manim render -q{QUALITY[quality]} --media_dir /tmp/media --progress_bar none -o video /in/scenes.py Animation"
        " && cp /tmp/media/videos/scenes/*/video.mp4 /out/video.mp4",
    ]  # fmt: skip


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit("Use: python -m app.render FORM.json VIDEO.mp4")
    try:
        animation = read_form(Path(sys.argv[1]).read_bytes())
        render(animation, Path(sys.argv[2]))
    except ValidationError as error:
        sys.exit("The form is not right:\n" + "\n".join(f"- {e['loc']}: {e['msg']}" for e in error.errors()))
    except (RenderError, OSError) as error:
        sys.exit(str(error))
    print(f"Saved {sys.argv[2]}")


if __name__ == "__main__":
    main()
