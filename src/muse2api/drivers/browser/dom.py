"""DOM selectors and in-page scripts for the muse.ai web client.

All knowledge about the page structure lives here. When muse.ai ships a UI
change, this is normally the only file that needs updating. Scripts return
JSON-serialisable values and never throw (errors are reported in the payload).
"""

from __future__ import annotations

import json

INPUT = "textarea"
AGENT_BUBBLE = 'div[class*="hatch-agent-bubble-bg"]'
ATTACHMENT = '[data-testid^="hatch-chat-attachment-presentation-"]'
AUDIO_CARD = '[data-testid="hatch-chat-attachment-presentation-audio"]'
STOP_BUTTON = 'button[aria-label*="Stop" i]'
# The agent asks before acting on the user's behalf (e.g. uploading the result to
# muse.ai/files as a public link). Nobody answers it here, so it would block for minutes.
APPROVAL_CARD = '[data-testid="hatch-inline-approval-card"]'
FILE_INPUT = 'input[type="file"]'

LOGIN_HINTS = ("log in", "sign in", "create an account", "use another account")
QUOTA_HINTS = ("out of credits", "usage limit", "limit reached", "token limit")
STALL_HINTS = ("Still sending", "Connecting...")


def q(value: str) -> str:
    """JSON-quote a Python string for safe interpolation into JS."""
    return json.dumps(value)


PAGE_STATE = f"""(() => {{
  const body = document.body ? document.body.innerText : '';
  const hydration = document.querySelector('[data-hatch-shell-hydration-state]');
  return {{
    ready: document.readyState === 'complete' && !!document.querySelector({q(INPUT)})
           && (!hydration || hydration.getAttribute('data-hatch-shell-hydration-state') === 'hydrated')
           && !body.includes('Connecting...'),
    hasInput: !!document.querySelector({q(INPUT)}),
    path: location.pathname,
    head: body.slice(0, 800),
  }};
}})()"""

# Snapshot of the conversation used to detect new output after sending.
CHAT_STATE = f"""(() => {{
  const scrollers = [...document.querySelectorAll('*')].filter(e => {{
    const s = getComputedStyle(e);
    return (s.overflowY === 'auto' || s.overflowY === 'scroll') && e.scrollHeight > e.clientHeight + 50;
  }});
  scrollers.forEach(e => {{ e.scrollTop = e.scrollHeight; }});
  const bubbles = [...document.querySelectorAll({q(AGENT_BUBBLE)})];
  const last = bubbles.length ? (bubbles[bubbles.length - 1].innerText || '').trim() : '';
  const atts = [...document.querySelectorAll({q(ATTACHMENT)})].map(a => {{
    const v = a.querySelector('video'), i = a.querySelector('img');
    const m = v || i;
    return {{
      tid: a.getAttribute('data-testid') || '',
      kind: v ? 'video' : (i ? 'image' : 'unknown'),
      src: m ? (m.currentSrc || m.src || '') : '',
      w: m ? (m.videoWidth || m.naturalWidth || 0) : 0,
      h: m ? (m.videoHeight || m.naturalHeight || 0) : 0,
    }};
  }});
  const audioCards = [...document.querySelectorAll({q(AUDIO_CARD)})];
  const lastAudio = audioCards.length ? audioCards[audioCards.length - 1] : null;
  const lastAudioSig = (() => {{
    if (!lastAudio) return '';
    const attrs = [...lastAudio.attributes]
      .filter(a => a.name !== 'data-testid' && a.name !== 'class' && a.name !== 'style')
      .map(a => `${{a.name}}=${{a.value}}`)
      .sort()
      .join('|');
    const text = (lastAudio.innerText || lastAudio.textContent || '')
      .replace(/\\b\\d{{1,2}}:\\d{{2}}(?::\\d{{2}})?\\b/g, '')
      .trim()
      .replace(/\\s+/g, ' ')
      .slice(0, 200);
    const refs = [...lastAudio.querySelectorAll('a[href],[title]')]
      .map(n => n.getAttribute('href') || n.getAttribute('title') || '')
      .filter(Boolean)
      .join(',');
    return [attrs, text, refs].join('\\x1f');
  }})();
  const audioSources = [...new Set(
    [...document.querySelectorAll('audio')].map(a => a.currentSrc || a.src || '').filter(Boolean)
  )];
  const tail = document.body ? document.body.innerText.slice(-600) : '';
  return {{ agentCount: bubbles.length, lastText: last,
            audioCount: audioCards.length, lastAudioSig, audioSources,
            generating: !!document.querySelector({q(STOP_BUTTON)}),
            approval: !!document.querySelector({q(APPROVAL_CARD)}),
            attachments: atts, tail }};
}})()"""


# Muse loads the file into a shared player when the card starts playback, or may
# preload / auto-play it before we click. Scope strictly to the target card or
# the player it triggers so unrelated / older cards are neither returned nor paused.
def play_speech(base_sources: list[str] | None = None) -> str:
    """Return a script that extracts the newly generated speech blob: URL."""
    base_json = json.dumps(list(base_sources or []))
    return f"""(async () => {{
  const baseSources = new Set({base_json});
  const card = [...document.querySelectorAll({q(AUDIO_CARD)})].at(-1);
  if (!card) return null;
  const getSrc = (a) => a.currentSrc || a.src || '';
  const cardAudios = () => [...card.querySelectorAll('audio')];
  const sharedAudios = () => [...document.querySelectorAll('audio')]
    .filter(a => !a.closest({q(AUDIO_CARD)}));

  for (const audio of cardAudios()) {{
    const src = getSrc(audio);
    if (src.startsWith('blob:') && !baseSources.has(src)) {{
      audio.pause();
      return src;
    }}
  }}

  const play = card.querySelector('button[aria-label="Play"]');
  const pause = card.querySelector('button[aria-label="Pause"]');
  if (!pause && (!play || play.disabled)) return null;

  const findActiveForPause = (allowBase) => {{
    for (const audio of cardAudios()) {{
      const src = getSrc(audio);
      if (src.startsWith('blob:') && (allowBase || !baseSources.has(src))) {{
        audio.pause();
        return src;
      }}
    }}
    for (const audio of sharedAudios()) {{
      const src = getSrc(audio);
      if (!src.startsWith('blob:')) continue;
      if (!allowBase && baseSources.has(src)) continue;
      if (!audio.paused) {{
        audio.pause();
        return src;
      }}
    }}
    return '';
  }};

  if (pause) {{
    const immediate = findActiveForPause(false);
    if (immediate) return immediate;
  }}

  const candidates = () => [...cardAudios(), ...sharedAudios()];
  const snapshot = new Map(
    candidates().map(a => [a, {{ src: getSrc(a), time: a.currentTime || 0, paused: a.paused }}])
  );
  const preClickSources = new Set(
    [...snapshot.values()].map(s => s.src).filter(Boolean)
  );

  if (!pause && play) play.click();
  for (let n = 0; n < 150; n++) {{
    await new Promise(resolve => setTimeout(resolve, 100));
    for (const audio of cardAudios()) {{
      const src = getSrc(audio);
      if (!src.startsWith('blob:')) continue;
      const prev = snapshot.get(audio);
      if (!baseSources.has(src) || !prev || prev.src !== src) {{
        audio.pause();
        return src;
      }}
    }}
    for (const audio of sharedAudios()) {{
      const src = getSrc(audio);
      if (!src.startsWith('blob:')) continue;
      const prev = snapshot.get(audio);
      if (!preClickSources.has(src) || (prev && prev.src !== src)) {{
        audio.pause();
        return src;
      }}
    }}
    if (pause) {{
      const active = findActiveForPause(false);
      if (active) return active;
    }}
    if (n >= 3) {{
      if (pause) {{
        const cached = findActiveForPause(true);
        if (cached) return cached;
      }}
      for (const audio of candidates()) {{
        const src = getSrc(audio);
        if (!src.startsWith('blob:')) continue;
        const prev = snapshot.get(audio);
        const curTime = audio.currentTime || 0;
        const triggered = !prev
          ? !audio.paused
          : (prev.paused && (!audio.paused || curTime !== prev.time))
            || (!prev.paused && curTime < prev.time);
        if (triggered) {{
          audio.pause();
          return src;
        }}
      }}
    }}
  }}
  return '';
}})()"""


PLAY_SPEECH = play_speech()


# Click "Deny" on every pending approval card; the agent then carries on without
# the action (and the result stays private instead of becoming a public link).
DENY_APPROVALS = f"""(() => {{
  const denied = [];
  for (const card of document.querySelectorAll({q(APPROVAL_CARD)})) {{
    const btn = [...card.querySelectorAll('button,[role=button]')]
      .find(b => /^(deny|decline|reject|don.t allow)$/i.test((b.innerText || '').trim()));
    if (btn && !btn.disabled) {{
      btn.click();
      denied.push(card.getAttribute('aria-label') || 'approval request');
    }}
  }}
  return denied;
}})()"""


# Media links that the assistant delivered as a text bubble / anchor / <video>
# element rather than as an inline attachment presentation. Scans the last agent
# bubble for every candidate URL (anchor hrefs, media element srcs incl. blob:,
# and bare URLs in the text) and returns the bubble HTML for diagnostics.
LAST_BUBBLE_MEDIA = f"""(() => {{
  const bubbles = [...document.querySelectorAll({q(AGENT_BUBBLE)})];
  const b = bubbles.length ? bubbles[bubbles.length - 1] : null;
  if (!b) return {{ links: [], html: '' }};
  const urls = [];
  const push = (u) => {{ if (u && !urls.includes(u)) urls.push(u); }};
  b.querySelectorAll('video, source').forEach(m => push(m.currentSrc || m.src || ''));
  b.querySelectorAll('a[href]').forEach(a => push(a.href || ''));
  b.querySelectorAll('img').forEach(m => push(m.currentSrc || m.src || ''));
  const text = b.innerText || '';
  const re = /https?:\\/\\/[^\\s)<>"']+/g;
  let mm; while ((mm = re.exec(text))) push(mm[0]);
  return {{ links: urls, html: (b.outerHTML || '').slice(0, 2000) }};
}})()"""


def fill_input(text: str) -> str:
    """Set the textarea value through the native setter so React picks it up."""
    return f"""(() => {{
  const ta = document.querySelector({q(INPUT)});
  if (!ta) return {{ ok: false, err: 'no-input' }};
  ta.focus();
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
  setter.call(ta, {q(text)});
  ta.dispatchEvent(new Event('input', {{ bubbles: true }}));
  return {{ ok: true, len: ta.value.length }};
}})()"""


CLICK_SEND = """(() => {
  const btn = [...document.querySelectorAll('button,[role=button]')]
    .filter(b => b.offsetParent !== null)
    .find(b => /send|发送/i.test((b.getAttribute('aria-label') || '') + ' ' + (b.getAttribute('data-testid') || '')));
  if (!btn) return 'missing';
  if (btn.disabled) return 'disabled';
  btn.click();
  return 'clicked';
})()"""

INPUT_EMPTY = f"!(document.querySelector({q(INPUT)}) || {{value: ''}}).value"


def attach_file(b64: str, mime: str, filename: str) -> str:
    return f"""(() => {{
  try {{
    const input = document.querySelector({q(FILE_INPUT)});
    if (!input) return {{ ok: false, err: 'no-file-input' }};
    const bin = atob({q(b64)});
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    const dt = new DataTransfer();
    dt.items.add(new File([bytes], {q(filename)}, {{ type: {q(mime)} }}));
    input.files = dt.files;
    input.dispatchEvent(new Event('change', {{ bubbles: true }}));
    return {{ ok: true }};
  }} catch (e) {{ return {{ ok: false, err: String(e) }}; }}
}})()"""


def fetch_as_base64(url: str) -> str:
    """Fetch a (possibly blob:) URL inside the page context and return base64 bytes."""
    return f"""(async () => {{
  try {{
    const r = await fetch({q(url)});
    const b = await r.blob();
    const buf = new Uint8Array(await b.arrayBuffer());
    let s = '';
    for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    return {{ ok: true, mime: b.type || '', b64: btoa(s) }};
  }} catch (e) {{ return {{ ok: false, err: String(e) }}; }}
}})()"""
