"""Optional OpenAI-compatible local image generation (LM Studio and friends).

No API is called unless the user configures a base URL and presses Generate.
The local server is only contacted when asked. Generated images are reduced to a
small JPEG before crossing the RPC channel; the tag editor normalises it again when
the user chooses to embed it.
"""
import base64
import binascii
import io
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .core import CompanionError

MAX_MODELS_BYTES = 2 * 1024 * 1024
MAX_IMAGE_BYTES = 24 * 1024 * 1024
MAX_PREVIEW_BYTES = 1500 * 1024
MAX_SIDE = 768


def normalise_base(base_url):
    """Accept a host or an OpenAI-style /v1 prefix; never allow file:// etc."""
    base = str(base_url or "").strip().rstrip("/")
    parsed = urlparse(base)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise CompanionError("use an http:// or https:// base URL, e.g. http://127.0.0.1:1234/v1")
    path = parsed.path.rstrip("/") or "/v1"
    return f"{parsed.scheme}://{parsed.netloc}{path}"


def _fetch(url, payload=None, api_key="", timeout=15, limit=MAX_IMAGE_BYTES):
    parsed = urlparse(str(url))
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise CompanionError("image server returned an unsafe URL")
    headers = {"Accept": "application/json"}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    try:
        with urlopen(Request(str(url), data=body, headers=headers), timeout=timeout) as response:
            data = response.read(limit + 1)
    except HTTPError as error:
        raise CompanionError(f"image server returned HTTP {error.code}: {error.reason}") from error
    except (URLError, OSError, ValueError) as error:
        raise CompanionError(f"can't reach the image server: {error}") from error
    if len(data) > limit:
        raise CompanionError("image server response is too large")
    return data


def fetch_models(base_url, api_key="", timeout=15):
    url = normalise_base(base_url) + "/models"
    data = _fetch(url, api_key=api_key, timeout=timeout, limit=MAX_MODELS_BYTES)
    try:
        reply = json.loads(data)
        ids = [item.get("id") for item in reply.get("data", [])
               if isinstance(item, dict) and isinstance(item.get("id"), str)]
    except (ValueError, TypeError, AttributeError) as error:
        raise CompanionError("image server returned an invalid model list") from error
    return sorted(dict.fromkeys(ids))


def _preview(data):
    """A bounded JPEG is safe to send over the JSON-lines RPC channel."""
    from PIL import Image, UnidentifiedImageError

    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError) as error:
        raise CompanionError(f"generated image can't be read: {error}") from error
    if max(image.size) > MAX_SIDE:
        image.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    output = io.BytesIO()
    image.convert("RGB").save(output, "JPEG", quality=85, optimize=True)
    jpeg = output.getvalue()
    if len(jpeg) > MAX_PREVIEW_BYTES:
        raise CompanionError("generated image is too large")
    return jpeg


def generate(base_url, model, prompt, api_key="", size="1024x1024", timeout=180):
    prompt = str(prompt or "").strip()
    if not prompt:
        raise CompanionError("write a prompt first")
    if not str(model or "").strip():
        raise CompanionError("choose an image model first")
    payload = {"model": str(model).strip(), "prompt": prompt, "n": 1,
               "size": size, "response_format": "b64_json"}
    try:
        reply = json.loads(_fetch(normalise_base(base_url) + "/images/generations",
                                  payload=payload, api_key=api_key, timeout=timeout)
                           .decode("utf-8", "replace"))
        item = reply["data"][0]
    except (KeyError, IndexError, TypeError, ValueError) as error:
        raise CompanionError("image server returned no image") from error
    if isinstance(item, dict) and item.get("b64_json"):
        try:
            data = base64.b64decode(str(item["b64_json"]), validate=True)
        except (ValueError, binascii.Error) as error:
            raise CompanionError(f"invalid image data: {error}") from error
    elif isinstance(item, dict) and item.get("url"):
        data = _fetch(str(item["url"]), timeout=timeout)
    else:
        raise CompanionError("image server returned an unsupported response")
    return _preview(data)
