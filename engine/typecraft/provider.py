"""Optional chat-completions planner. Offline editing never calls this module."""

import base64
import hashlib
import http.client
import json
import re
import ssl
import sys
import time
from urllib.parse import urlsplit

from .decoration import letters
from .document import Document

_MAX_BYTES = 64 * 1024
_MAX_ERROR = 8 * 1024
_DESIGN = {"stem", "width", "spacing", "roundness", "soften", "slant", "contrast", "a"}
_SYSTEM = """Translate a font design request to JSON only, with no markdown.
Return {"operations":[...]} with 1 to 16 changes. Treat a mood, occasion,
genre or theme as a design brief, even when no measurements are supplied.
Use outline decorations for illustrative themes and concrete settings for proportions.
For example, a Halloween poster could use narrow, heavy high-contrast letters:
{"operations":[{"op":"set","key":"preset","value":"contrast"},
{"op":"set","key":"stem","value":112},{"op":"set","key":"width","value":0.82},
{"op":"set","key":"contrast","value":0.48},{"op":"set","key":"spacing","value":1.12},
{"op":"set","key":"slant","value":6},
{"op":"decorate","target":"uppercase","effect":"drips","size":125}]}.
For "dripping capitals" alone, preserve all other settings and return just
{"operations":[{"op":"decorate","target":"uppercase","effect":"drips","size":125}]}.
Design new motifs for creative requests. target is "uppercase", "lowercase",
"all" or distinct case-sensitive letters like "AB". Use these operations:
- For liquid, melting or Halloween, use drips. For sharp thorns use spikes.
  size is 20..180 font units. Change size to shorten or lengthen an existing effect.
- Invent any closed vector shape with absolute SVG path commands M L H V Q C Z.
  Use the glyph ink box, x from 0 left to 100 right, y from 0 top to 100 bottom.
  Coordinates may extend to -50..150. Close each contour with Z, even-odd fill.
  Use at most 80 commands, 8 contours, 2048 characters. No XML or code.
  "add" unions ink, "cut" subtracts it, "replace" redraws the entire glyph.
  For example cut a diamond in I with
  {"op":"decorate","target":"I","effect":"cut","path":"M50 32 L80 50 L50 68 L20 50 Z"}.
- For custom repeated ornaments use "top" or "bottom", size 20..180 and a path
  in a local 100x100 box. Attach at y=0, extend outward to y=100. E.g. horns:
  {"op":"decorate","target":"all","effect":"top","size":100,"path":"M0 0 Q50 20 100 100 L100 0 Z"}.
- Reusing an effect updates that layer on the target. Combine multiple motifs
  of the same kind in one path. To remove all decorations from specific letters
  use {"op":"clear","target":"AB"}. Preserve existing layers unless asked.
Adapt the look to the request. For follow-up edits preserve unrelated settings.
Use only the documented operation types. Use {"operations":[]} only
when no supported change fits the request.
Use each parameter or letter/action pair once. Omit unchanged properties.
For absolute values use {"op":"set","key":"width","value":1.1}.
Numeric ranges: stem 40..130, width 0.7..1.3, spacing 0.7..1.4, soften 0..0.32,
roundness 0.5..0.78, contrast 0..0.55, slant 0..15 degrees. A heavier font
has a larger stem. Defaults are stem 84, width 1, spacing 1, except condensed
(width .72, spacing 1.2), technical (width .98), slab (spacing .9), rounded
(spacing 1.04). The supplied design overrides preset values.
Other set keys: a (single or double), family (1..48 ASCII letters, digits, spaces,
hyphens, beginning with a letter or digit, only on explicit naming requests),
preset (geometric, grotesque, humanist, rounded, slab, technical, condensed, contrast).
For relative edits to a single case-sensitive ASCII letter use
{"op":"glyph","glyph":"R","action":"slant","value":5}. Allowed actions:
slant (-30..30 degrees) or advance (-200..200 font units)."""


class ProviderError(ValueError):
    """A safe message for the UI. Never include server bodies, keys or prompts."""


def _validate(config: dict):
    if not isinstance(config, dict) or config.keys() != {"kind", "endpoint", "model"}:
        raise ProviderError("Choose an endpoint and model.")
    model, endpoint = config["model"], config["endpoint"]
    if not isinstance(model, str) or not re.fullmatch(r"[a-zA-Z0-9_./:+-]{1,160}", model):
        raise ProviderError("Enter a valid model identifier.")
    if not isinstance(endpoint, str) or len(endpoint) > 512:
        raise ProviderError("Enter the full chat completions URL.")
    # Permit only unambiguous host, port and path syntax. No userinfo, embedded
    # keys, query strings, fragments or alternate representations of loopback.
    if config["kind"] == "local":
        origin = r"http://(?:127\.0\.0\.1|localhost|\[::1\])"
    elif config["kind"] == "cloud":
        origin = r"https://(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,63}"
    else:
        raise ProviderError("Select local or cloud mode.")
    path = r"(?::[1-9][0-9]{0,4})?(?:/[a-zA-Z0-9_-][a-zA-Z0-9_.-]*)*/chat/completions"
    if not re.fullmatch(origin + path, endpoint):
        raise ProviderError("Use a loopback HTTP or cloud HTTPS URL ending in /chat/completions.")
    parsed = urlsplit(endpoint)
    try:
        _ = parsed.port
    except ValueError:
        raise ProviderError("Invalid provider port.") from None
    return parsed


def _keychain():
    # Use concrete system backends. Never pick up a third-party file backend
    # through automatic backend discovery or an environment setting.
    if sys.platform == "darwin":
        from keyring.backends.macOS import Keyring
        return Keyring()
    if sys.platform == "win32":
        from keyring.backends.Windows import WinVaultKeyring
        vault = WinVaultKeyring()
        vault.persist = "local machine"
        return vault
    if sys.platform.startswith("linux"):
        from keyring.backends.SecretService import Keyring
        return Keyring()
    raise RuntimeError("Unsupported keychain")


def _key(endpoint: str, secret: str | None = None) -> str | None:
    # Scope the service to the exact URL, including case-sensitive paths even
    # when the underlying credential manager is case-insensitive.
    service = "Typecraft/" + hashlib.sha256(endpoint.encode("ascii")).hexdigest()
    try:
        vault = _keychain()
        if secret is None:
            return vault.get_password(service, "api-key")
        if secret:
            vault.set_password(service, "api-key", secret)
        else:
            vault.delete_password(service, "api-key")
    except Exception:
        raise ProviderError("OS keychain unavailable. Install the provider dependencies, "
                            "unlock your keychain and check the endpoint.") from None


def _valid_secret(value) -> bool:
    return isinstance(value, str) and bool(re.fullmatch(r"[!-~]{1,1024}", value))


def credential(config: dict, secret: str) -> None:
    """Store or delete a cloud key. No worker method returns credentials."""
    _validate(config)
    if config["kind"] != "cloud" or not (secret == "" or _valid_secret(secret)):
        raise ProviderError("Enter a cloud API key without whitespace.")
    _key(config["endpoint"], secret)


def cloud_context() -> ssl.SSLContext | None:
    # A frozen Mac worker cannot rely on OpenSSL's build-machine CA paths.
    # Elsewhere leave HTTPSConnection's platform defaults intact.
    if sys.platform != "darwin" or not getattr(sys, "frozen", False):
        return None
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        raise ProviderError("Cannot load bundled certificates. Reinstall Typecraft.") from None


def _post(url, body, headers):
    # Direct connections never consult proxy settings, follow redirects, or
    # attach credentials from .netrc. Pin localhost to an actual loopback IP.
    host = "127.0.0.1" if url.hostname == "localhost" else url.hostname
    if url.scheme == "https":
        client = http.client.HTTPSConnection(host, url.port, timeout=30, context=cloud_context())
    else:
        client = http.client.HTTPConnection(host, url.port, timeout=30)
    try:
        client.request("POST", url.path, body, headers)
        response = client.getresponse()
        if response.status == 200:
            return 200, response.read(_MAX_BYTES + 1)
        if response.status == 400:
            try:
                return 400, response.read(_MAX_ERROR + 1)
            except (OSError, http.client.HTTPException):
                # A failed diagnostic read must not turn a rejection into a retry.
                return 400, b""
        return response.status, b""
    finally:
        client.close()


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate field")
    return obj


def _bad_request(data):
    """Only allow fixed diagnostics out of the worker. Bodies can echo private data."""
    generic = "Provider rejected the request (HTTP 400). Check model access and request settings."
    if not isinstance(data, bytes) or len(data) > _MAX_ERROR:
        return generic, False
    try:
        error = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)["error"]
    except (ValueError, TypeError, KeyError, RecursionError):
        return generic, False
    if not isinstance(error, dict):
        return generic, False
    code = error.get("code")
    message = error.get("message")
    message = message.lower() if isinstance(message, str) else ""
    if code == "json_validate_failed" or "failed_generation" in error:
        return "The provider could not generate valid JSON (HTTP 400). Try one change at a time.", False
    if code == "context_length_exceeded" or "context length" in message:
        return "The model input was too long (HTTP 400). Shorten the prompt or use a larger context.", False
    if code in ("model_not_found", "model_decommissioned", "model_permission_blocked") or error.get("param") == "model":
        return "The provider rejected this model (HTTP 400). Check model availability and account access.", False
    if error.get("param") == "response_format" or "response_format" in message or "json mode" in message:
        unsupported = code in ("unsupported_parameter", "unsupported_value") or any(
            phrase in message for phrase in ("not supported", "unsupported", "does not support", "unknown parameter")
        )
        return "The provider rejected the response format (HTTP 400). Try a different model.", unsupported
    return generic, False


def _decode(data: bytes) -> dict:
    if len(data) > _MAX_BYTES:
        raise ProviderError("The provider response exceeded 64 KiB.")
    try:
        choice = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ProviderError("The model response was cut short. Try one change at a time.")
        if choice.get("finish_reason") not in (None, "stop"):
            raise ProviderError("The model stopped without completing its response.")
        result = json.loads(choice["message"]["content"], object_pairs_hook=_unique)
        if not isinstance(result, dict):
            raise ValueError
        return result
    except ProviderError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        raise ProviderError("The model did not return a JSON object. Try a different model.") from None


def _parse(result: dict, document: Document) -> list[dict]:
    if result.keys() != {"operations"} or not isinstance(result["operations"], list):
        raise ProviderError("The model did not return Typecraft edit JSON. Try a different model.")
    operations = result["operations"]
    if not operations:
        raise ProviderError("The model proposed no changes. Try a style such as narrow, bold and high contrast.")
    if len(operations) > 16:
        raise ProviderError("The model proposed more than 16 edits. Ask for fewer changes.")
    try:
        seen = set()
        for op in operations:
            # Keep this allowlist distinct from the growing set of manual
            # editor capabilities, notably custom drawing and lock changes.
            if op["op"] == "set" and op["key"] in _DESIGN | {"preset", "family"}:
                target = op["key"]
            elif op["op"] == "glyph" and op["action"] in ("slant", "advance"):
                target = (op["glyph"], op["action"])
            elif op["op"] in ("decorate", "clear"):
                scope = letters(op["target"])
                targets = {("outline", op.get("effect"), c) for c in scope}
                if seen & targets:
                    raise ProviderError("The model edited one effect more than once. Try one shape at a time.")
                seen.update(targets)
                continue
            else:
                raise ProviderError("The model proposed an unsupported edit. Try changing weight or width.")
            if target in seen:
                raise ProviderError("The model edited one property more than once. Try one change at a time.")
            seen.add(target)
        document.apply(operations)  # Same strict field, range and batch checks as offline edits.
        return operations
    except ProviderError:
        raise
    except (ValueError, TypeError, KeyError):
        raise ProviderError("The model proposed invalid settings or exceeded the font's limits. "
                            "Try a smaller change.") from None


def plan(prompt: str, snapshot: dict, config: dict, *, cancelled=lambda: False) -> list[dict]:
    """Plan against one immutable snapshot. Never send project files or history."""
    document = Document.from_dict(snapshot)
    context = {"prompt": prompt, "preset": document.preset,
               "design": {k: v for k, v in document.design.items() if k in _DESIGN}}
    if document.decorations:
        context["decorations"] = [dict(layer) for layer in document.decorations]
    result = _complete(config, _SYSTEM, context, cancelled=cancelled)
    return _parse(result, document)


def _png_url(png: bytes) -> str:
    """Accept only bounded, inline specimen data. No external image URLs."""
    if (not isinstance(png, bytes) or len(png) > 2 * 1024 * 1024
            or not png.startswith(b"\x89PNG\r\n\x1a\n")):
        raise ProviderError("Use a PNG specimen up to 2 MiB.")
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def _complete(config: dict, system: str, context: dict, *, cancelled, png: bytes | None = None) -> dict:
    """Shared transport. Each planner must validate its own response schema."""
    url = _validate(config)
    prompt = context["prompt"]
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 500:
        raise ProviderError("Enter a prompt of 1–500 characters.")
    content = json.dumps(context, allow_nan=False)
    if png is not None:
        content = [{"type": "text", "text": content},
                   {"type": "image_url", "image_url": {"url": _png_url(png)}}]
    payload = {
        "model": config["model"],
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": content}],
    }
    if (config["endpoint"] == "https://api.groq.com/openai/v1/chat/completions"
            and config["model"] in {"openai/gpt-oss-120b", "openai/gpt-oss-20b"}):
        # Keep the wire format small. Each planner validates the JSON locally.
        payload["response_format"] = {"type": "json_object"}
    body = json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if config["kind"] == "cloud":
        key = _key(config["endpoint"])
        if not _valid_secret(key):
            raise ProviderError("Save an API key for this endpoint before sending.")
        headers["Authorization"] = "Bearer " + key

    for attempt in range(2):
        if cancelled():
            raise ProviderError("Request cancelled.")
        try:
            status, data = _post(url, body, headers)
        except ssl.SSLError:
            raise ProviderError("Secure connection failed. Verify the endpoint certificate.") from None
        except (OSError, http.client.HTTPException):
            status = None
        if status == 200:
            return _decode(data)
        if status == 400:
            message, unsupported = _bad_request(data)
            if attempt == 0 and unsupported and "response_format" in payload:
                del payload["response_format"]
                body = json.dumps(payload).encode("utf-8")
                continue
            raise ProviderError(message)
        if attempt == 0 and status in (None, 429, 502, 503, 504):
            time.sleep(0.5)
            continue
        if status is None:
            raise ProviderError("Could not reach the provider. Check the service and URL.")
        raise ProviderError(f"Provider request failed (HTTP {status}). Check the endpoint and model.")
