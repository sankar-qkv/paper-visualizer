import json

import httpx
import pytest

from app import animator, limits, storage, worker
from app.config import settings
from app.models import Explanation, Job, Video
from app.render import RenderError, RenderUnavailable
from app.scene_code import find_problems, restore_backslashes
from app.storage import s3
from tests.conftest import PASSWORD
from tests.test_conversations import new_paper, reply
from tests.test_explanations import explain, lesson
from tests.test_upload import DOCUMENTS

GOOD = "from manim import *\nclass Concept(Scene):\n    def construct(self):\n        self.wait()  # version "
BAD_LOOK = {"problems": ["The label is cut off."], "verdict": "bad"}
SMALL_LOOK = {"problems": ["The label touches the box."], "verdict": "small"}
GOOD_LOOK = {"problems": [], "verdict": "good"}
SOFTMAX = {"animation": "softmax", "title": "Softmax", "labels": ["a", "b"], "scores": [0, 1]}


class Studio:
    """Plays the two Gemini models and the container."""

    def __init__(self):
        self.choices, self.looks, self.writes = [{"animation": "none", "title": ""}], [GOOD_LOOK], []
        self.crash_on, self.stop_writing_after, self.ready = (), None, []

    def answer(self, request):
        body = json.loads(request.content)
        rules = body["systemInstruction"]["parts"][0]["text"]
        if rules.startswith(animator.CHOOSE[:40]):
            return reply(self.choices.pop(0) if len(self.choices) > 1 else self.choices[0])
        if rules.startswith(animator.LOOK[:40]):
            assert len(body["contents"][0]["parts"]) == 3  # the text and two pictures
            return reply(self.looks.pop(0) if len(self.looks) > 1 else self.looks[0])
        if settings.gemini_code_model not in str(request.url):
            return lesson()
        if self.stop_writing_after == len(self.writes):
            return httpx.Response(429, json={"error": {"details": [{"quotaId": "GenerateRequestsPerDayPerProject"}]}})
        self.writes.append(body["contents"][0]["parts"])
        return reply({"code": f"{GOOD}{len(self.writes)}"})

    def run(self, code, scene, quality="medium", data=None, draw=True):
        version = int(code[-1])
        if version in self.crash_on:
            raise RenderError("The video could not be made", f"NameError in version {version}")
        return b"video %d" % version if draw else b""


@pytest.fixture
def studio(monkeypatch, fake_gemini):
    studio = Studio()
    fake_gemini.reply = studio.answer
    monkeypatch.setattr(animator, "run_manim", studio.run)
    monkeypatch.setattr(animator, "take_frames", lambda video: [b"one", b"two"])
    monkeypatch.setattr(animator, "render", lambda form: studio.ready.append(form) or b"our own video")
    return studio


@pytest.fixture
def owner(client, sign_in, studio):
    """A paper with one lesson. Returns the headers, the paper's address and the lesson's address."""
    asha, _ = sign_in("asha@example.com")
    paper = f"{DOCUMENTS}/{new_paper(client, asha)}"
    started = explain(client, asha, f"{paper}/explanations").json()
    return asha, paper, f"/api/v1/explanations/{started['id']}"


def make(client, owner):
    asha, _, url = owner
    client.post(f"{url}/animation", headers=asha)
    return client.get(f"{url}/animation", headers=asha).json()


def watch(client, owner):
    asha, _, url = owner
    return client.get(f"{url}/animation/video", headers=asha)


def stored_videos():
    found = s3.list_objects_v2(Bucket=settings.s3_bucket, Prefix="animations/")
    return [item["Key"] for item in found.get("Contents", [])]


@pytest.fixture(autouse=True)
def no_old_videos():
    for key in stored_videos():
        storage.delete_file(key)


def test_a_ready_animation_is_used_when_it_fits(client, owner, studio):
    # The first form is wrong, so the LLM gets one chance to correct it.
    studio.choices = [{**SOFTMAX, "scores": [1]}, SOFTMAX]
    made = make(client, owner)
    assert (made["status"], made["made_by"], made["warning"], made["problems"]) == ("succeeded", "template", None, [])
    assert studio.ready[0].scores == [0, 1]
    assert studio.writes == []  # the 20 requests a day are not touched
    assert watch(client, owner).content == b"our own video"


def test_code_is_repaired_after_a_crash_and_after_a_bad_picture(client, owner, studio):
    studio.crash_on, studio.looks = (1,), [BAD_LOOK, GOOD_LOOK]
    made = make(client, owner)
    assert (made["status"], made["made_by"], made["problems"]) == ("succeeded", "ai", [])
    assert "mistakes" in made["warning"]
    first, after_crash, after_picture = studio.writes
    assert "NameError in version 1" in after_crash[0]["text"] and len(after_crash) == 1
    assert "The label is cut off." in after_picture[0]["text"] and len(after_picture) == 3  # it sees the pictures
    video = watch(client, owner)
    assert (video.content, video.headers["content-type"]) == (b"video 3", "video/mp4")


def test_a_small_problem_is_told_and_the_best_version_is_kept(client, owner, studio):
    studio.looks = [SMALL_LOOK, BAD_LOOK, {"problems": ["a", "b"], "verdict": "small"}]
    made = make(client, owner)
    assert (made["status"], made["problems"]) == ("succeeded", SMALL_LOOK["problems"])
    assert watch(client, owner).content == b"video 1"
    assert len(studio.writes) == animator.MAX_WRITES


def test_a_bad_video_is_never_shown_and_trying_again_starts_fresh(client, owner, studio):
    studio.looks = [BAD_LOOK]
    made = make(client, owner)
    assert (made["status"], made["made_by"]) == ("failed", None)
    assert "clear and correct" in made["failure_reason"]
    assert len(studio.writes) == animator.MAX_WRITES
    assert watch(client, owner).status_code == 409
    assert stored_videos() == []

    studio.looks = [GOOD_LOOK]
    assert make(client, owner)["status"] == "succeeded"
    assert len(studio.writes) == animator.MAX_WRITES + 1


def test_the_daily_limit_is_explained_and_no_work_is_lost(client, owner, studio):
    studio.crash_on, studio.stop_writing_after = (1,), 1
    made = make(client, owner)
    assert made["status"] == "failed"
    assert "tomorrow" in made["failure_reason"]
    # The next day it goes on with the code it already had, and the old attempt still counts.
    studio.stop_writing_after = None
    assert make(client, owner)["status"] == "succeeded"
    assert len(studio.writes) == 2


def test_a_video_with_a_small_problem_is_kept_when_the_limit_is_reached(client, owner, studio):
    studio.looks, studio.stop_writing_after = [SMALL_LOOK], 1
    assert make(client, owner)["status"] == "succeeded"
    assert watch(client, owner).content == b"video 1"


def test_docker_being_off_is_not_blamed_on_the_code(client, owner, studio, monkeypatch):
    def off(*args, **options):
        raise RenderUnavailable("Is Docker running?")

    monkeypatch.setattr(animator, "run_manim", off)
    assert make(client, owner)["failure_reason"] == "Is Docker running?"
    monkeypatch.setattr(animator, "run_manim", studio.run)
    assert make(client, owner)["status"] == "succeeded"
    assert len(studio.writes) == 1


def test_asking_twice_makes_one_video(client, owner, studio, monkeypatch):
    asha, _, url = owner
    queued = []
    with monkeypatch.context() as busy:
        busy.setattr(worker.make_animation_job, "delay", queued.append)
        assert client.post(f"{url}/animation", headers=asha).status_code == 202
        assert client.post(f"{url}/animation", headers=asha).status_code == 200
    assert len(queued) == 1
    worker.make_animation_job(queued[0])
    worker.make_animation_job(queued[0])  # the same message again
    assert client.post(f"{url}/animation", headers=asha).status_code == 200
    assert (len(studio.writes), len(stored_videos())) == (1, 1)


def test_animations_per_day(client, owner, studio, monkeypatch):
    monkeypatch.setitem(limits.DAILY, "animations", 1)
    asha, _, url = owner
    studio.looks = [BAD_LOOK]
    assert client.post(f"{url}/animation", headers=asha).status_code == 202
    assert client.get(f"{url}/animation", headers=asha).json()["status"] == "failed"
    assert client.post(f"{url}/animation", headers=asha).status_code == 429  # trying again is a second one
    assert client.get(f"{url}/animation", headers=asha).json()["status"] == "failed"  # and nothing changed


def test_nobody_else_can_see_or_start_it(client, owner, sign_in):
    make(client, owner)
    ravi, _ = sign_in("ravi@example.com")
    url = f"{owner[2]}/animation"
    assert [
        client.get(url, headers=ravi).status_code,
        client.post(url, headers=ravi).status_code,
        client.get(f"{url}/video", headers=ravi).status_code,
        client.get(f"{url}/video").status_code,
    ] == [404, 404, 404, 401]


@pytest.mark.parametrize("whole_paper", [False, True])
def test_deleting_the_lesson_or_the_paper_deletes_the_video(client, owner, db, whole_paper):
    asha, paper, lesson_url = owner
    make(client, owner)
    assert len(stored_videos()) == 1
    assert client.delete(paper if whole_paper else lesson_url, headers=asha).status_code == 204
    assert stored_videos() == []
    assert db.query(Video).count() == 0
    assert db.query(Job).filter_by(job_type="make_animation").count() == 0


def test_deleting_the_account_deletes_the_video(client, owner):
    make(client, owner)
    assert len(stored_videos()) == 1
    assert client.post("/api/v1/account/delete", json={"password": PASSWORD}, headers=owner[0]).status_code == 204
    assert stored_videos() == []


def test_deleting_during_the_work_stops_it_and_leaves_nothing(client, owner, studio, monkeypatch):
    asha, _, url = owner

    def delete_meanwhile(video):
        client.delete(url, headers=asha)
        return [b"one", b"two"]

    monkeypatch.setattr(animator, "take_frames", delete_meanwhile)
    client.post(f"{url}/animation", headers=asha)
    assert client.get(f"{url}/animation", headers=asha).status_code == 404
    assert stored_videos() == []


def test_a_lesson_must_be_written_first(client, owner, db):
    asha, _, url = owner
    db.query(Explanation).update({"result": None})
    db.commit()
    assert client.post(f"{url}/animation", headers=asha).status_code == 409


def test_lost_backslashes_are_restored():
    # Exactly what arrives when the LLM writes \times, \frac and \beta with one backslash in JSON.
    arrived = json.loads(r'''{"code": "class A:\n\tx = r'a \times b \frac{1}{2} \beta'"}''')["code"]
    assert restore_backslashes(arrived) == "class A:\n\tx = r'a \\times b \\frac{1}{2} \\beta'"
    assert find_problems(GOOD + "1") == []


def test_only_animations_use_the_queue_for_videos():
    def queue(task):
        return worker.celery_app.amqp.router.route({}, task.name)["queue"].name

    assert queue(worker.make_animation_job) == "rendering"
    others = (worker.parse_pdf_job, worker.analyze_paper_job, worker.explain_concept_job)
    assert {queue(task) for task in others} == {"ingestion"}


def test_a_browser_can_ask_for_a_part_of_the_video(client, owner, studio):
    studio.choices = [SOFTMAX]
    make(client, owner)
    asha, _, url = owner

    def part(wanted):
        answer = client.get(f"{url}/animation/video", headers={**asha, "Range": wanted})
        return answer.status_code, answer.content, answer.headers.get("content-range")

    assert watch(client, owner).headers["accept-ranges"] == "bytes"
    assert part("bytes=0-2") == (206, b"our", "bytes 0-2/13")
    assert part("bytes=4-") == (206, b"own video", "bytes 4-12/13")
    assert part("bytes=-5") == (206, b"video", "bytes 8-12/13")
    assert part("bytes=99-")[0] == 416
    assert part("nonsense") == (200, b"our own video", None)
