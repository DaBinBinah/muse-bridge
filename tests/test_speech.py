import time
from unittest.mock import AsyncMock

import pytest

from muse2api.drivers.base import SpeechRequest
from muse2api.drivers.browser import dom
from muse2api.drivers.browser.driver import BrowserDriver, _Tab

PATH = "/v1/audio/speech"


def test_narration(client, auth):
    assert client.post(PATH, json={"input": "hello"}).status_code == 401
    result = client.post(PATH, headers=auth, json={"input": "你好", "voice": "Calming Shawl"})
    assert result.status_code == 200
    assert result.headers["content-type"] == "audio/mpeg"
    assert result.content.startswith(b"\xff\xfb")
    wrong = client.post(PATH, headers=auth, json={"input": "hello", "model": "muse-video"})
    assert wrong.status_code == 404


def test_script_task(client, auth):
    body = {"async": True, "language": "zh", "speakers": {"甲": "A", "乙": "B"},
            "input": "甲：雨停了？\n乙: 还没有。"}
    response = client.post(PATH, headers=auth, json=body)
    task_id = response.json()["id"]
    assert "雨停" not in str(client.app.state.services.tasks.get(task_id).request)
    assert client.get(f"/v1/videos/{task_id}", headers=auth).status_code == 404
    for _ in range(100):
        task = client.get(f"{PATH}/{task_id}", headers=auth).json()
        if task["status"] == "succeeded":
            break
        time.sleep(0.01)
    assert task["status"] == "succeeded"
    assert task["result"]["url"].endswith(".mp3")
    assert client.get(task["result"]["url"]).content.startswith(b"\xff\xfb")


@pytest.mark.parametrize("body", [
    {"input": "  "}, {"input": "x", "response_format": "wav"},
    {"input": "x", "voice": "v\n--output test"},
    {"input": "A: yes\nB: no", "speakers": {"A": "V", "C": "W"}},
    {"input": "A: yes\nB: no", "speakers": {"A": "V", "B": "W"}, "voice": "X"},
])
def test_bad_speech_input(client, auth, body):
    assert client.post(PATH, headers=auth, json=body).status_code == 400


async def test_speech_waits_for_a_new_card(settings, monkeypatch):
    driver = BrowserDriver(settings)
    session = AsyncMock()
    session.evaluate.side_effect = [{"audioCount": 1}, {"audioCount": 2}, "blob:audio"]
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    att = await driver._wait_media(tab, {"audioCount": 1}, "audio", 30, None, None)
    assert att["src"] == "blob:audio"
    session.evaluate.assert_called_with(dom.PLAY_SPEECH, await_promise=True)


async def test_script_uses_named_voices(settings, monkeypatch):
    driver = BrowserDriver(settings)
    generate = AsyncMock()
    monkeypatch.setattr(driver, "_generate", generate)
    req = SpeechRequest("甲: 早\n乙: 好", speakers={"甲": "A", "乙": "B"}, language="zh")
    await driver.generate_speech(None, req)
    prompt = generate.await_args.args[1]
    assert "synthesize-script" in prompt and '"甲": "A"' in prompt and '"乙": "B"' in prompt
