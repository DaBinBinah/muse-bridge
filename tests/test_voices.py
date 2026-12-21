from muse2api.api.routes.voices import resolve_voices

PATH = "/admin/voices"


def test_favorite_permissions_and_binding(client, admin, auth, settings):
    saved = {"name": "小满", "voice": "avocado_v2:demo"}
    assert client.get(PATH, headers=auth).status_code == 401
    assert client.post(PATH, headers=auth, json=saved).status_code == 401
    assert client.post(PATH, headers=admin, json=saved).status_code == 200
    changed = {**saved, "voice": "avocado_v2:other"}
    assert client.post(PATH, headers=admin, json=changed).status_code == 400
    assert client.get(PATH, headers=admin).json()["favorites"] == {"小满": saved["voice"]}
    assert resolve_voices(settings.data_dir, "@小满", {}) == (saved["voice"], {})
    script = {"甲": "@小满", "乙": "Calming Shawl"}
    assert resolve_voices(settings.data_dir, None, script)[1] == {"甲": saved["voice"], "乙": "Calming Shawl"}
    payload = {"input": "甲：早。\n乙：早。", "speakers": script}
    assert client.post("/v1/audio/speech", headers=auth, json=payload).status_code == 200
    assert client.delete(PATH + "/小满", headers=auth).status_code == 401
    assert client.delete(PATH + "/小满", headers=admin).status_code == 200
    assert client.post("/v1/audio/speech", headers=auth, json=payload).status_code == 400


def test_favorites_require_catalog_ids(client, admin):
    for invalid in ["@另一个收藏", "Calming Shawl", "avocado_v2:"]:
        body = {"name": "小满", "voice": invalid}
        assert client.post(PATH, headers=admin, json=body).status_code == 400
