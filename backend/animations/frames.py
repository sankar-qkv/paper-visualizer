"""Takes a few still pictures from a video. Runs inside the Manim container, like scenes.py.

The video is cut into equal parts. From each part we take the last moment at which nothing moves, because text that is
only half drawn would look like a mistake. A part without such a moment is skipped.
"""

import base64
import io
import json
import sys

import av
import numpy as np

COUNT = 6
CLEAR = 40  # a pixel (0 to 255) that changes more than this really changed; less is only noise from compression
STILL = 3  # so many frames in a row without a change count as a still moment

with av.open("/work/video.mp4") as video:
    quiet, before = [], None  # for each frame: how many frames in a row nothing has changed
    for frame in video.decode(video=0):
        now = frame.reformat(format="gray").to_ndarray().astype(np.int16)
        same = before is not None and not (np.abs(now - before) > CLEAR).any()
        quiet.append(quiet[-1] + 1 if same else 0)
        before = now

wanted = set()
for part in np.array_split(np.arange(len(quiet)), COUNT):
    if still := [int(i) for i in part if quiet[i] >= STILL]:
        wanted.add(still[-1])
if not wanted:
    wanted.add(len(quiet) - 1)

pictures = []
with av.open("/work/video.mp4") as video:
    for i, frame in enumerate(video.decode(video=0)):
        if i in wanted:
            picture = io.BytesIO()
            frame.to_image().resize((960, 540)).save(picture, "PNG")
            pictures.append(base64.b64encode(picture.getvalue()).decode())
json.dump(pictures, sys.stdout)
