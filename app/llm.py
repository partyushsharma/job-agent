"""Thin client for any OpenAI-compatible model server. Every caller has a no-model fallback."""
import json
import logging
import httpx
from . import config

log = logging.getLogger("llm")


async def chat(system: str, user: str, as_json=False, max_tokens=500, timeout=90) -> str | None:
    body = {"model": config.LLM_MODEL, "temperature": 0.2, "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    if as_json:
        body["response_format"] = {"type": "json_object"}
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}"} if config.LLM_API_KEY else {}
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post(f"{config.LLM_BASE_URL}/chat/completions", json=body, headers=headers)
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"] or ""
            return text.split("</think>")[-1].strip()
    except (httpx.HTTPError, KeyError, IndexError, ValueError) as e:
        log.warning("model call failed: %s", type(e).__name__)
        return None


async def chat_json(system, user, **kw) -> dict:
    text = await chat(system, user, as_json=True, **kw)
    if not text:
        return {}
    try:
        out = json.loads(text[text.index("{"): text.rindex("}") + 1])
        return out if isinstance(out, dict) else {}
    except ValueError:
        return {}


pulling = {"on": False, "done": 0, "total": 0, "error": ""}


async def pull():
    """Asks Ollama, the free program that runs the model on this computer, to download it."""
    pulling.update(on=True, done=0, total=0, error="")
    layers: dict[str, tuple[int, int]] = {}
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(15, read=300)) as c:
            async with c.stream("POST", f"{config.OLLAMA}/api/pull", json={"model": config.LLM_MODEL}) as r:
                async for line in r.aiter_lines():
                    m = json.loads(line) if line.strip() else {}
                    if m.get("error"):
                        raise ValueError(m["error"])
                    if m.get("digest") and m.get("total"):
                        layers[m["digest"]] = (m.get("completed") or 0, m["total"])
                        pulling.update(done=sum(d for d, _ in layers.values()), total=sum(t for _, t in layers.values()))
                r.raise_for_status()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("model download failed: %s", e)
        pulling["error"] = "The download stopped. Check your internet connection and free space, then try again. It carries on where it left off."
    finally:
        pulling["on"] = False


async def status() -> dict:
    headers = {"Authorization": f"Bearer {config.LLM_API_KEY}"} if config.LLM_API_KEY else {}
    try:
        async with httpx.AsyncClient(timeout=4) as c:
            r = await c.get(f"{config.LLM_BASE_URL}/models", headers=headers)
            ids, here = [m["id"] for m in r.json().get("data") or []], True
            ok = r.status_code == 200 and config.LLM_MODEL in ids
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        ok = here = False
    return {"model": config.LLM_MODEL, "ok": ok, "local": config.LLM_LOCAL, "size": config.LLM_SIZE, "pull": dict(pulling),
            "state": "ready" if ok else "other" if not config.OLLAMA else "missing" if here else "stopped"}
