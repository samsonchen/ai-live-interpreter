"""What local recognition and local translation share: the address, the key, and a check before the session starts.

Any server with the OpenAI-compatible interface works, such as vLLM. A key is sent if there is one; many local servers need none.
"""

from __future__ import annotations

from urllib.parse import urlsplit

import httpx

from .status import SetupProblem

CONNECT_WITHIN = 3.0


class LocalProblem(SetupProblem):
    """The server can't be used."""


def client(url: str, key: str, timeout: float) -> httpx.AsyncClient:
    """`url` with or without the /v1 at the end. Never through a proxy: the server is the host's own."""
    url = url.rstrip("/")
    if not urlsplit(url).path:
        url += "/v1"
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    return httpx.AsyncClient(base_url=url + "/", headers=headers, trust_env=False, timeout=httpx.Timeout(timeout, connect=CONNECT_WITHIN))


def label(model: str) -> str:
    """For people who want to know where their words go."""
    return f"{model.rsplit('/', 1)[-1]} (local)"


async def find_model(what: str, url: str, key: str, model: str, setting: str) -> str:
    """Is the server there, and does it have the model? Without a `model`, take the only one it has.

    `what` is "speech recognition" or "translation"; `setting` is the beginning of its names in .env."""
    if urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname:
        raise LocalProblem("address_invalid", f"{setting}_BASE_URL must look like http://192.168.1.20:8001/v1")
    try:
        async with client(url, key, 10) as http:
            answer = await http.get("models")
    except (httpx.HTTPError, httpx.InvalidURL) as error:
        raise LocalProblem("no_answer", f"The local {what} server at {url} doesn't answer ({type(error).__name__}). Is it running, and can this "
                           f"computer reach it? The address is {setting}_BASE_URL in .env.") from None
    if answer.status_code in (401, 403):
        raise LocalProblem("key_refused", f"The local {what} server refused {'the key' if key else 'to work without a key'}. Write its key into "
                           f"{setting}_API_KEY in .env.")
    try:
        found = [m["id"] for m in answer.json()["data"]]
    except (ValueError, KeyError, TypeError):
        raise LocalProblem("not_compatible", f"{url} is not an OpenAI-compatible server: no list of models at /models (HTTP {answer.status_code}).") from None
    if model in found or (not model and len(found) == 1):
        return model or found[0]
    raise LocalProblem("model_unknown" if model else "model_choose", f"The local {what} server {'has no model ' + model if model else 'has several models'}. Write one of these into "
                       f"{setting}_MODEL in .env: {', '.join(found) or '(it has none)'}",
                       models=[str(name) for name in found])
