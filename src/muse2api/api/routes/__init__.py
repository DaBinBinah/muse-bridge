from fastapi import APIRouter

from . import (
    admin,
    audio,
    chat,
    dashboard,
    health,
    images,
    media,
    models,
    responses,
    videos,
    voices,
)


def build_router() -> APIRouter:
    router = APIRouter()
    for module in (health, models, chat, responses, images, videos, audio, voices, media, admin, dashboard):
        router.include_router(module.router)
    return router
