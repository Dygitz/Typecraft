"""Optional chat-completions planner. Offline editing never calls this module."""

import hashlib
import http.client
import json
import re
import ssl
import sys
import time
from urllib.parse import urlsplit

from .document import PRESETS, Document

_MAX_BYTES = 64 * 1024
_DESIGN = {"stem", "width", "spacing", "roundness", "soften", "slant", "contrast", "a"}
_SYSTEM = """Translate a font design request to JSON only, with no markdown.
Return {"operations":[...]} with 1 to 16 changes. Treat a mood, occasion,
genre or theme as a design brief, even when no measurements are supplied.
Express it with a supported preset and a few concrete numeric settings.
For example, a Halloween poster could use narrow, heavy high-contrast letters:
{"operations":[{"op":"set","key":"preset","value":"contrast"},
{"op":"set","key":"stem","value":112},{"op":"set","key":"width","value":0.82},
{"op":"set","key":"contrast","value":0.48},{"op":"set","key":"spacing","value":1.12},
{"op":"set","key":"slant","value":6}]}.
Adapt the look to the request. For follow-up edits preserve unrelated settings.
Never invent a preset, decoration or parameter. Use {"operations":[]} only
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


def _edit_format():
    """Groq strict mode requires closed objects with every property required."""
    def obj(**fields):
        return {"type": "object", "properties": fields, "required": list(fields),
                "additionalProperties": False}

    def choices(*values):
        return {"type": "string", "enum": list(values)}

    def setting(keys, value):
        return obj(op=choices("set"), key=keys, value=value)

    # Keep range, uniqueness and document checks in the engine for every provider.
    edits = [
        setting(choices(*sorted(_DESIGN - {"a"})), {"type": "number"}),
        setting(choices("preset"), choices(*sorted(PRESETS))),
        setting(choices("a"), choices("single", "double")),
        setting(choices("family"), {"type": "string"}),
        obj(op=choices("glyph"), glyph={"type": "string"},
            action=choices("slant", "advance"), value={"type": "number"}),
    ]
    schema = obj(operations={"type": "array", "items": {"anyOf": edits}})
    return {"type": "json_schema", "json_schema": {
        "name": "typecraft_edits", "strict": True, "schema": schema}}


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
        return response.status, response.read(_MAX_BYTES + 1) if response.status == 200 else b""
    finally:
        client.close()


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate field")
    return obj


def _parse(data: bytes, document: Document) -> list[dict]:
    if len(data) > _MAX_BYTES:
        raise ProviderError("The provider response exceeded 64 KiB.")
    try:
        choice = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)["choices"][0]
        if choice.get("finish_reason") == "length":
            raise ProviderError("The model response was cut short. Try one change at a time.")
        if choice.get("finish_reason") not in (None, "stop"):
            raise ProviderError("The model stopped without completing an edit.")
        result = json.loads(choice["message"]["content"], object_pairs_hook=_unique)
        if not isinstance(result, dict) or result.keys() != {"operations"}:
            raise ValueError
        operations = result["operations"]
        if not isinstance(operations, list):
            raise ValueError
    except ProviderError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError):
        raise ProviderError("The model did not return Typecraft edit JSON. Try a different model.") from None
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
    url = _validate(config)
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 500:
        raise ProviderError("Enter a prompt of 1–500 characters.")
    document = Document.from_dict(snapshot)
    context = {"prompt": prompt, "preset": document.preset,
               "design": {k: v for k, v in document.design.items() if k in _DESIGN}}
    payload = {
        "model": config["model"],
        "messages": [{"role": "system", "content": _SYSTEM},
                     {"role": "user", "content": json.dumps(context, allow_nan=False)}],
    }
    if (config["endpoint"] == "https://api.groq.com/openai/v1/chat/completions"
            and config["model"] in {"openai/gpt-oss-120b", "openai/gpt-oss-20b"}):
        payload["response_format"] = _edit_format()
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
            return _parse(data, document)
        if attempt == 0 and status in (None, 429, 502, 503, 504):
            time.sleep(0.5)
            continue
        if status is None:
            raise ProviderError("Could not reach the provider. Check the service and URL.")
        raise ProviderError(f"Provider request failed (HTTP {status}). Check the endpoint and model.")
