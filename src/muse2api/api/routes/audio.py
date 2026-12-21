"""MP3 responses for API clients and asynchronous jobs for agent tools."""

from fastapi import APIRouter, Depends, Request, Response

from ...core.models import resolve_model
from ...drivers.base import SpeechRequest
from ...errors import NotFound
from ...services.container import Services
from ...services.tasks import Task
from ..deps import get_services, public_base, require_api_key
from ..schemas import SpeechCreateRequest
from .voices import resolve_voices

router = APIRouter(tags=["audio"], dependencies=[Depends(require_api_key)])


def _view(task: Task) -> dict:
    return {"id": task.id, "object": "speech", "model": task.request["model"],
            "created_at": int(task.created_at), "status": task.status.value,
            "progress": task.progress, "result": task.result, "error": task.error}


@router.post("/v1/audio/speech", responses={200: {"content": {"audio/mpeg": {}}}})
async def generate_speech(body: SpeechCreateRequest, request: Request,
                          svc: Services = Depends(get_services)):
    request.state.model = body.model
    spec = resolve_model(body.model, "audio")
    request.state.model = spec.id
    voice, speakers = resolve_voices(svc.settings.data_dir, body.voice, body.speakers or {})
    req = SpeechRequest(text=body.input, voice=voice, speakers=speakers,
                        language=body.language, speed=body.speed, timeout=svc.settings.speech_timeout)
    if not body.async_:
        result = await svc.gateway.generate_speech(req)
        return Response(result.data, media_type=result.mime)

    base = public_base(request)

    async def runner(progress) -> dict:
        req.on_progress = progress
        result = await svc.gateway.generate_speech(req)
        name = svc.media.save(result.data, result.mime, prefix="tts")
        return {"url": f"{base}/v1/media/{name}", "mime": result.mime}

    task = svc.tasks.submit("speech", {"model": spec.id}, runner)
    request.state.task_id = task.id
    return _view(task)


@router.get("/v1/audio/speech/{task_id}")
async def speech_status(task_id: str, request: Request, svc: Services = Depends(get_services)) -> dict:
    task = svc.tasks.get(task_id)
    if task is None or task.kind != "speech":
        raise NotFound(f"speech task '{task_id}' not found")
    request.state.model = task.request["model"]
    return _view(task)
