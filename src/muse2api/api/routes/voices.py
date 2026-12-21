"""Operator-managed TTS shortcuts. Only stable catalog IDs can be saved."""

import json
from pathlib import Path

from fastapi import APIRouter, Depends

from ...errors import InvalidRequest, NotFound
from ...services.container import Services
from ..deps import get_services, require_admin_key
from ..schemas import VoiceFavorite

router = APIRouter(prefix="/admin/voices", tags=["admin"], dependencies=[Depends(require_admin_key)])

# Shortlist returned by Muse's TTS catalog. Aliases are for display only.
CATALOG = [
    {"name": "普通话女声", "alias": "Delightful Riverboat", "voice": "avocado_v2:vd_c8_zh_cn_e22f676de729"},
    {"name": "普通话男声", "alias": "Jocular Seesaw", "voice": "avocado_v2:vd_c8_zh_cn_41f6a4480d3f"},
    {"name": "柔和旁白", "alias": "Calming Shawl", "voice": "avocado_v2:vd3_qvd_04433"},
    {"name": "低沉男声", "alias": "Dramatic Thundercloud",
     "voice": "avocado_v2:vd2_r82_rep5k_0172_v068_28k_g5k"},
    {"name": "明快女声", "alias": "Breathless Windchime", "voice": "avocado_v2:vd2_whirling_windchime"},
]


def _read(root: Path) -> dict[str, str]:
    path = root / "voices.json"
    return json.loads(path.read_text("utf-8")) if path.exists() else {}


def _save(root: Path, voices: dict[str, str]) -> None:
    temp = root / "voices.json.tmp"
    temp.write_text(json.dumps(voices, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(root / "voices.json")


def resolve_voices(root: Path, voice: str | None, speakers: dict[str, str]):
    references = [voice] if voice else speakers.values()
    if not any(v.startswith("@") for v in references):
        return voice, speakers
    saved = _read(root)

    def resolve(value: str) -> str:
        if not value.startswith("@"):
            return value
        if value[1:] not in saved:
            raise InvalidRequest(f"未找到收藏声线 {value}")
        return saved[value[1:]]

    return resolve(voice) if voice else None, {k: resolve(v) for k, v in speakers.items()}


@router.get("")
async def list_voices(svc: Services = Depends(get_services)) -> dict:
    return {"catalog": CATALOG, "favorites": _read(svc.settings.data_dir)}


@router.post("")
async def favorite(body: VoiceFavorite, svc: Services = Depends(get_services)) -> VoiceFavorite:
    saved = _read(svc.settings.data_dir)
    if body.name in saved and saved[body.name] != body.voice:
        raise InvalidRequest("这个名字已经绑定了其他声线，请换一个名字")
    saved[body.name] = body.voice
    _save(svc.settings.data_dir, saved)
    return body


@router.delete("/{name}")
async def remove(name: str, svc: Services = Depends(get_services)) -> dict:
    saved = _read(svc.settings.data_dir)
    if name not in saved:
        raise NotFound("未找到收藏声线")
    del saved[name]
    _save(svc.settings.data_dir, saved)
    return {"removed": name}
