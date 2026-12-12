import json

import pytest

from server import llm
from server.pipeline import _parse_storyboard, _ts, lecture_shape, make_srt
from server.tutor import _parse


def test_storyboard_lesson():
    raw = json.dumps({"kind": "lesson", "title": "T", "scenes": [{"narration": "a", "visual": "b"}] * 15})
    b = _parse_storyboard("```json\n" + raw + "\n```")
    assert b["kind"] == "lesson" and len(b["scenes"]) == 12


def test_storyboard_chat_needs_reply():
    assert _parse_storyboard('{"kind": "chat", "reply": "hi", "title": "", "scenes": []}')["reply"] == "hi"
    with pytest.raises(llm.LLMError):
        _parse_storyboard('{"kind": "chat", "reply": "", "title": "", "scenes": []}')


def test_storyboard_without_scenes_fails():
    with pytest.raises(llm.LLMError):
        _parse_storyboard('{"kind": "lesson", "title": "T", "scenes": []}')


def test_srt_timing():
    srt = make_srt([("One two. Three four five six.", 6.0), ("Seven.", 2.0)])
    blocks = srt.strip().split("\n\n")
    assert len(blocks) == 3
    assert "00:00:00,000 --> 00:00:01," in blocks[0]  # a short gap before the next line
    assert "00:00:06,000" in blocks[2]
    assert _ts(3661.5) == "01:01:01,500"


def test_tutor_boxes_are_clamped():
    r = _parse(json.dumps({"kind": "explain", "steps": [
        {"say": "look", "box_2d": [-50, 10, 2000, 500], "mark": "circle", "note": ""}]}))
    y0, x0, y1, x1 = r["steps"][0]["box_2d"]
    assert 0 <= y0 <= y1 <= 1000 and 0 <= x0 <= x1 <= 1000


@pytest.mark.parametrize("minutes", [5, 10, 20, 30, 45, 60, 90])
def test_lecture_shape_is_about_the_right_length(minutes):
    chapters, per = lecture_shape(minutes)
    assert 3 <= chapters <= 12 and 4 <= per <= 10
    est = chapters * per * 0.5   # a scene is about 30 seconds
    assert 0.6 * min(minutes, 60) <= est <= 1.5 * max(minutes, 10)
