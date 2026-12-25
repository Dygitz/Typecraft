# Optional model planning

**Ask a model** sends one instruction to a service you choose. The regular Send button, Enter key, design controls, history and exports continue to work offline. A model translates your request into editable [operations](document.md). Typecraft compiles the font locally.

For original outlines choose [New design](original-studio.md). Both workflows use the same endpoint and keychain rules. **Use Groq settings** fills in the full endpoint and model without sending a request.

## Local service

Start an OpenAI-compatible chat completions service on your computer. Load a model that can return JSON. In the studio, choose **Ask a model → Local**, enter the complete endpoint URL and model identifier, and try “Give this a heavier, slightly condensed poster style”. Review the outgoing settings and click **Send locally and apply**.

The default URL is `http://127.0.0.1:11434/v1/chat/completions`. Typecraft accepts HTTP on `127.0.0.1`, `localhost` (pinned to IPv4 loopback) or `[::1]`. The local service must accept requests without an API key. Check that it runs inference locally if your work must stay offline. A service running on loopback can still forward requests elsewhere.

## Cloud service

For development, install the optional dependencies in your worker's [Python environment](compiler.md#developer-setup).

```sh
python -m pip install -r requirements-provider.txt
```

1. Choose **Ask a model → Cloud**. Enter your provider's full HTTPS URL, such as `https://api.example.com/v1/chat/completions`, and its model identifier. Use a trusted DNS hostname. Both modes require a path ending in `/chat/completions`. Query parameters, fragments and credentials embedded in URLs are rejected.
2. Enter the API key in the password field and select **Save to keychain**. This step makes no provider request. Keys are scoped to the exact URL, including its path and capitalization. Use **Delete saved key** to remove one.
3. Review the destination, prompt and settings. Choose **Send to cloud and apply** for this edit only. The provider may retain data or charge for usage. You can undo an edit, but that cannot retract a request.

Keys travel through a dedicated worker command and are stored using macOS Keychain, Windows Credential Manager or Linux Secret Service. If the system store is locked, unavailable or unsupported, cloud access fails. Typecraft has no plaintext fallback. In development, run only trusted code and avoid recording worker frames or browser traffic. Endpoint and model choices last for the current studio session.

### Groq

Use `https://api.groq.com/openai/v1/chat/completions` and `openai/gpt-oss-120b` or `openai/gpt-oss-20b`. With these combinations Typecraft requests [JSON Object Mode](https://console.groq.com/docs/structured-outputs) and validates the operations locally. This avoids sending the full outline schema with each edit. Other model and endpoint combinations retain the standard chat request. The same local checks apply to every response.

Try “make a Halloween font” and then “keep the weight but make it wider”. The model can design [custom vector decorations](decorations.md), add drips and change proportions in the same revision. For a repeatable offline example, paste these lines into regular chat one at a time.

```text
Make a Halloween font
Make the drips shorter
Make it 10% wider
```

An empty edit list means the model proposed no changes. A cut-off response, malformed JSON, conflicting edits or an out-of-range setting also leaves the project unchanged. Typecraft reports the reason without displaying provider responses or making an extra paid request to correct them.

### Request errors

If the provider returns HTTP 400, Typecraft checks up to 8 KiB of error data for recognized model, input length, response format and JSON generation issues. Only fixed messages reach the interface. Typecraft never applies a failed generation. For a local option, `dripping capitals` in regular chat adds drops to uppercase letters and preserves the other settings.

### Certificate checks

The packaged macOS worker uses the public CA roots shipped with certifi for cloud HTTPS. Certificate and hostname checks stay enabled. A private CA installed only in macOS Keychain will not be trusted by this bundle. If verification fails, check the URL and system clock and whether your network intercepts HTTPS. Changing the API key cannot fix a TLS handshake failure.

## Data and recovery

The request body includes the model identifier, a fixed description of the supported editing operations, the current prompt (up to 500 characters), the preset, explicit design values and any active decoration recipes, including path strings. Review them in the dialog before sending. Cloud requests add a bearer authorization header. Avoid including secrets or sensitive information in prompts. Typecraft omits the family name, drawings, glyph overrides, sample text, conversation, project paths and font files unless you type information into the prompt yourself.

The worker connects directly without system proxies or redirects. It uses a 30-second socket timeout and retries at most once after connection failures or HTTP 429, 502, 503 or 504. If Groq explicitly rejects JSON mode as unsupported, Typecraft can use that same single retry to send the same messages without the optional format field. Other HTTP 400 responses stop immediately. A retry can incur another charge. Certificate errors, invalid output and authentication failures stop immediately. Closing the dialog leaves a submitted job running. Cancel from the studio to discard the result.

The service must return a chat completion with JSON text in the first choice's message content. This example changes the width.

```json
{"operations":[{"op":"set","key":"width","value":1.12}]}
```

Models can use `set`, `glyph`, `decorate` and `clear`. They cannot edit locks, execute code or access files. The worker accepts at most 64 KiB of response data and 1–16 nonconflicting operations. An invalid batch or failed compilation leaves the previous revision intact. Portable files retain accepted edits for offline replay. Free-form model prompts stay out of saved projects even when offline prompt history is included.

## Tests

Run `PYTHONPATH=engine python -m unittest discover -s tests -p test_provider.py -v` from the repository root. The unit tests substitute both HTTP transports and the keychain. The browser test uses a temporary loopback service. Neither requires a real API key.
