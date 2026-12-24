import time
from unittest.mock import AsyncMock

import pytest

from muse2api.drivers.base import SpeechRequest
from muse2api.drivers.browser import dom
from muse2api.drivers.browser.driver import BrowserDriver, _Tab
from muse2api.errors import UpstreamTimeout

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


async def test_speech_preloaded_blob_in_shared_player(settings, monkeypatch):
    driver = BrowserDriver(settings)
    session = AsyncMock()
    base = {"audioCount": 1, "lastAudioSig": "clip-1", "audioSources": ["blob:old"]}
    session.evaluate.side_effect = [
        {"audioCount": 2, "lastAudioSig": "clip-2", "audioSources": ["blob:new"], "generating": True},
        {"audioCount": 2, "lastAudioSig": "clip-2", "audioSources": ["blob:new"], "generating": False},
        "blob:new",
    ]
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    att = await driver._wait_media(tab, base, "audio", 30, None, None)
    assert att == {"src": "blob:new", "kind": "audio"}
    assert session.evaluate.await_count == 3
    session.evaluate.assert_called_with(dom.play_speech(["blob:old"]), await_promise=True)


async def test_speech_waits_when_old_card_loads_while_new_generating(settings, monkeypatch):
    driver = BrowserDriver(settings)
    session = AsyncMock()
    base = {"audioCount": 1, "lastAudioSig": "clip-1", "audioSources": []}
    session.evaluate.side_effect = [
        # Old card lazily loads its audio while the new request is still generating
        {"audioCount": 1, "lastAudioSig": "clip-1", "audioSources": ["blob:old-lazy"], "generating": True},
        # New card appears, still generating
        {"audioCount": 2, "lastAudioSig": "clip-2", "audioSources": ["blob:old-lazy"], "generating": True},
        # New card finishes generating
        {"audioCount": 2, "lastAudioSig": "clip-2", "audioSources": ["blob:old-lazy"], "generating": False},
        "blob:new",
    ]
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    att = await driver._wait_media(tab, base, "audio", 30, None, None)
    assert att == {"src": "blob:new", "kind": "audio"}
    assert session.evaluate.await_count == 4
    assert [c.args[0] for c in session.evaluate.await_args_list[:3]] == [dom.CHAT_STATE] * 3
    session.evaluate.assert_called_with(dom.play_speech([]), await_promise=True)


async def test_speech_card_already_playing_pause_label(settings, monkeypatch):
    driver = BrowserDriver(settings)
    session = AsyncMock()
    base = {"audioCount": 1, "lastAudioSig": "clip-1", "audioSources": ["blob:old"]}
    session.evaluate.side_effect = [
        {"audioCount": 2, "lastAudioSig": "clip-2", "audioSources": ["blob:new"], "generating": False},
        "blob:new",
    ]
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    att = await driver._wait_media(tab, base, "audio", 30, None, None)
    assert att == {"src": "blob:new", "kind": "audio"}
    script = dom.play_speech(["blob:old"])
    assert 'button[aria-label="Pause"]' in script
    assert '"blob:old"' in script
    session.evaluate.assert_called_with(script, await_promise=True)


async def test_speech_card_replaced_inplace_same_count(settings, monkeypatch):
    driver = BrowserDriver(settings)
    session = AsyncMock()
    base = {"audioCount": 1, "lastAudioSig": "clip-1", "audioSources": ["blob:old"]}
    session.evaluate.side_effect = [
        {"audioCount": 1, "lastAudioSig": "clip-2", "audioSources": ["blob:old"], "generating": True},
        {"audioCount": 1, "lastAudioSig": "clip-2", "audioSources": ["blob:old"], "generating": False},
        "blob:new",
    ]
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    att = await driver._wait_media(tab, base, "audio", 30, None, None)
    assert att == {"src": "blob:new", "kind": "audio"}
    assert session.evaluate.await_count == 3
    session.evaluate.assert_called_with(dom.play_speech(["blob:old"]), await_promise=True)


async def test_speech_ignores_unchanged_old_card(settings, monkeypatch):
    driver = BrowserDriver(settings)
    session = AsyncMock()
    base = {"audioCount": 1, "lastAudioSig": "clip-1", "audioSources": ["blob:old"]}
    session.evaluate.return_value = {
        "audioCount": 1, "lastAudioSig": "clip-1", "audioSources": ["blob:old"], "generating": False,
    }
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())
    with pytest.raises(UpstreamTimeout):
        await driver._wait_media(tab, base, "audio", 0.02, None, None)
    assert session.evaluate.await_count >= 1
    assert all(call.args[0] == dom.CHAT_STATE for call in session.evaluate.await_args_list)


async def test_speech_waits_for_generation_to_finish_before_playing(settings, monkeypatch):
    driver = BrowserDriver(settings)
    states = [
        {"audioCount": 2, "generating": True},
        {"audioCount": 2, "generating": True},
        {"audioCount": 3, "generating": False},
    ]
    played_at: list[int] = []
    seen_audio_count = 1

    async def fake_eval(expr, **_):
        nonlocal seen_audio_count
        if expr == dom.CHAT_STATE:
            st = states.pop(0) if states else {"audioCount": 3, "generating": False}
            seen_audio_count = st["audioCount"]
            return st
        if expr == dom.PLAY_SPEECH:
            played_at.append(seen_audio_count)
            return f"blob:card-{seen_audio_count}"
        return {}

    session = AsyncMock()
    session.evaluate.side_effect = fake_eval
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr("asyncio.sleep", AsyncMock())

    att = await driver._wait_media(tab, {"audioCount": 1}, "audio", 30, None, None)
    assert att == {"src": "blob:card-3", "kind": "audio"}
    assert played_at == [3]


async def test_speech_play_loading_keeps_busy_during_overrun(settings, monkeypatch):
    import muse2api.drivers.browser.driver as mod

    driver = BrowserDriver(settings)
    play_calls = 0
    now = [0.0]

    async def fake_eval(expr, **_):
        nonlocal play_calls
        if expr == dom.CHAT_STATE:
            return {"audioCount": 2, "generating": False, "agentCount": 1, "lastText": "Ready"}
        if expr == dom.PLAY_SPEECH:
            play_calls += 1
            return None if play_calls < 3 else "blob:loaded-audio"
        return {}

    async def advance_sleep(_):
        now[0] += 6.0  # past timeout=10 on 2nd call, still within timeout * _OVERRUN_FACTOR=25

    session = AsyncMock()
    session.evaluate.side_effect = fake_eval
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr(mod.asyncio, "sleep", advance_sleep)
    monkeypatch.setattr(mod.time, "monotonic", lambda: now[0])

    att = await driver._wait_media(tab, {"audioCount": 1, "agentCount": 0}, "audio", 10, None, None)
    assert att == {"src": "blob:loaded-audio", "kind": "audio"}
    assert play_calls == 3


async def test_speech_stuck_generating_uses_overrun_then_times_out(settings, monkeypatch):
    import muse2api.drivers.browser.driver as mod

    driver = BrowserDriver(settings)
    now = [0.0]
    play_calls = 0

    async def fake_eval(expr, **_):
        nonlocal play_calls
        if expr == dom.CHAT_STATE:
            return {"audioCount": 2, "generating": True}
        if expr == dom.PLAY_SPEECH:
            play_calls += 1
            return "blob:intermediate-audio"
        return {}

    async def advance_sleep(_):
        now[0] += 10.0  # timeout=10, overrun=25 -> breaks after 3 sleeps (elapsed=30)

    session = AsyncMock()
    session.evaluate.side_effect = fake_eval
    tab = _Tab("a", "ctx", "t", session)
    monkeypatch.setattr(mod.asyncio, "sleep", advance_sleep)
    monkeypatch.setattr(mod.time, "monotonic", lambda: now[0])

    with pytest.raises(UpstreamTimeout):
        await driver._wait_media(tab, {"audioCount": 1}, "audio", 10, None, None)
    assert play_calls == 0
    assert now[0] >= 25.0


async def test_script_uses_named_voices(settings, monkeypatch):
    driver = BrowserDriver(settings)
    generate = AsyncMock()
    monkeypatch.setattr(driver, "_generate", generate)
    req = SpeechRequest("甲: 早\n乙: 好", speakers={"甲": "A", "乙": "B"}, language="zh")
    await driver.generate_speech(None, req)
    prompt = generate.await_args.args[1]
    assert "synthesize-script" in prompt and '"甲": "A"' in prompt and '"乙": "B"' in prompt
