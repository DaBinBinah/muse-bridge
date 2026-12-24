"""OpenAI-compatible request schemas. Unknown fields are accepted (and not
validated) so that clients sending newer parameters keep working."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Lenient(BaseModel):
    model_config = ConfigDict(extra="allow")


class ChatMessage(_Lenient):
    role: str
    content: str | list[dict[str, Any]] | None = None
    name: str | None = None


class ChatCompletionRequest(_Lenient):
    model: str | None = None
    messages: list[ChatMessage] = Field(min_length=1)
    stream: bool = False
    stream_options: dict[str, Any] | None = None
    user: str | None = None
    # Accepted for compatibility; muse.ai does not expose sampling or tool controls.
    temperature: float | None = None
    top_p: float | None = None
    max_tokens: int | None = None
    tools: list[dict[str, Any]] | None = None
    tool_choice: Any = None


class ImageGenerationRequest(_Lenient):
    prompt: str = Field(min_length=1)
    model: str | None = None
    n: int = Field(default=1, ge=1, le=4)
    size: str | None = None
    response_format: Literal["url", "b64_json"] = "url"
    # Same values as OpenAI gpt-image-1. "transparent" cuts the subject out locally
    # and returns an RGBA PNG; "auto"/"opaque" leave the image as generated.
    background: Literal["auto", "opaque", "transparent"] | None = None
    image: str | list[str] | None = Field(
        default=None, description="Reference image(s) as data URL, http(s) URL or base64 (max 4)")
    # A sync call can outlive a proxy's timeout (Cloudflare cuts at ~100 s with 524), so
    # "async": true returns a task to poll at GET /v1/images/generations/{task_id}.
    async_: bool = Field(default=False, alias="async")
    user: str | None = None


class VideoCreateRequest(_Lenient):
    prompt: str = Field(min_length=1)
    model: str | None = None
    size: str | None = None
    duration: int | None = Field(default=None, ge=1, le=60)
    seconds: int | None = Field(default=None, ge=1, le=60)
    image: str | None = Field(default=None, description="First frame as data URL or http(s) URL")
    input_reference: str | None = None


class VoiceFavorite(BaseModel):
    name: str = Field(pattern=r"^[\w-]{1,32}$")
    voice: str = Field(pattern=r"^avocado_v2:[a-zA-Z0-9_-]{1,115}$")


class SpeechCreateRequest(_Lenient):
    input: str = Field(min_length=1, max_length=4000)
    model: str | None = None
    voice: str | None = None
    speakers: dict[str, str] | None = None
    language: str | None = Field(default=None, pattern=r"^[a-zA-Z]{2,3}(-[a-zA-Z]{2,4})?$")
    speed: float = Field(default=1.0, ge=0.5, le=2.0)
    response_format: Literal["mp3"] = "mp3"
    async_: bool = Field(default=False, alias="async")

    @model_validator(mode="after")
    def validate_script(self) -> SpeechCreateRequest:
        if not self.input.strip():
            raise ValueError("input must contain text")
        if self.speakers is not None:
            if self.voice is not None or len(self.speakers) < 2:
                raise ValueError("use voice for narration or speakers for two or more roles")
            if any(not re.fullmatch(r"\w[\w .'-]{0,63}", name) or " --" in name
                   for name in self.speakers):
                raise ValueError("invalid speaker name")
            roles = set()
            lines = []
            for line in self.input.splitlines():
                if not line.strip():
                    continue
                parts = re.split("[:：]", line, maxsplit=1)
                role = parts[0].strip()
                if len(parts) != 2 or role not in self.speakers or not parts[1].strip():
                    raise ValueError("each line must be 'declared speaker: text'")
                roles.add(role)
                lines.append(f"{role}: {parts[1].strip()}")
            if roles != self.speakers.keys():
                raise ValueError("each declared speaker needs a turn")
            self.input = "\n".join(lines)
        voices = self.speakers.values() if self.speakers else [self.voice]
        if any(v is not None and (not re.fullmatch(r"@[\w-]{1,32}|\w[\w .':-]{0,127}", v) or " --" in v)
               for v in voices):
            raise ValueError("invalid voice name")
        return self


class AccountCreate(BaseModel):
    label: str = ""
    # Three accepted formats (see TODO.md D1, done):
    #   1. dict {"name": "value"}
    #   2. raw "Cookie" request header string "a=1; b=2"
    #   3. list of cookie-export entries (e.g. EditThisCookie):
    #      [{"name": ..., "value": ..., "expirationDate": ...}, ...]
    cookies: dict[str, str] | str | list[dict[str, Any]]
    cookie_expires: dict[str, int] = Field(default_factory=dict)
    enabled: bool = True


class AccountsImportRequest(BaseModel):
    """Bulk cookie import: every entry is validated like AccountCreate; entries that
    fail are reported individually without aborting the batch."""
    accounts: list[AccountCreate] = Field(min_length=1)


class AccountUpdate(BaseModel):
    label: str | None = None
    enabled: bool | None = None
    cookies: dict[str, str] | None = None
    cookie_expires: dict[str, int] | None = None


class LoginCaptureStart(BaseModel):
    """Open a visible login window on the server and capture the muse.ai cookies."""
    label: str = Field(default="", max_length=100)
    timeout: float = Field(default=300, ge=30, le=900,
                           description="Seconds to wait for the user to finish logging in.")


class KeyCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=500)


class KeyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=500)
    revoked: bool | None = None
