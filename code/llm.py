"""Gemini generateContent client (REST, standard library). No search tool: all evidence is local.
Callers use a neutral block format (text / image / tool_use / tool_result); this module translates it."""
import hashlib, json, os, re, threading, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
_env = HERE.parent / ".env"
if _env.exists():
    for line in _env.read_text(encoding="utf-8").splitlines():
        k, sep, v = line.strip().partition("=")
        if sep and not k.startswith("#"):
            os.environ.setdefault(k.strip(), v.strip().strip("\"'"))

MODEL = os.getenv("AGENT_MODEL")
JUDGE = os.getenv("JUDGE_MODEL")
JUDGE_PROVIDER = os.getenv("JUDGE_PROVIDER", "azure").strip().lower()
AZURE_OPENAI_DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT")
THINKING = os.getenv("GEMINI_THINKING", "medium")
RPM = float(os.getenv("GEMINI_RPM", "4"))
# USD per million tokens: input, output, cache write, cache read. Add any other model you use.
PRICES = {"gemini-3.1-flash-lite": (0.0, 0.0, 0.0, 0.0),
    "gemini-3.6-flash": (0.0, 0.0, 0.0, 0.0),
    "gemini-3.5-flash-lite": (0.30, 2.50, 0.0, 0.03),
    "gemini-3.5-flash": (1.50, 9.00, 0.0, 0.15)}
_lock, _next = threading.Lock(), {}
_key_lock, _next_key = threading.Lock(), [0]

def _wait(key):
    with _lock:
        start = max(time.time(), _next.get(key, 0.0))
        _next[key] = start + 60 / RPM
    time.sleep(max(0, start - time.time()))

def _api_keys():
    configured = os.getenv("GEMINI_API_KEYS", "")
    keys = [key.strip() for key in re.split(r"[,;]", configured) if key.strip()]
    if not keys:
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if key:
            keys = [key]
    return list(dict.fromkeys(keys))

def _key_order(keys):
    with _key_lock:
        start = _next_key[0] % len(keys)
        _next_key[0] = (start + 1) % len(keys)
    return [keys[(start + offset) % len(keys)] for offset in range(len(keys))]

def _inline(block):
    return {"inlineData": {"mimeType": block["source"]["media_type"], "data": block["source"]["data"]}}

def _contents(messages):
    names, out = {}, []
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            out.append({"role": "user", "parts": [{"text": content}]})
        elif m["role"] == "assistant":
            names.update({b["id"]: b for b in content if b["type"] == "tool_use"})
            # replay the model's own parts so thought signatures survive
            out.append({"role": "model", "parts": next(b["parts"] for b in content if b["type"] == "raw")})
        else:
            replies, media = [], []
            for r in content:
                call_ = names[r["tool_use_id"]]
                text = "\n".join(b["text"] for b in r["content"] if b["type"] == "text")
                reply = {"name": call_["name"], "response": {"error" if r.get("is_error") else "result": text}}
                if call_["api_id"]:
                    reply["id"] = call_["api_id"]
                replies.append({"functionResponse": reply})
                if any(b["type"] == "image" for b in r["content"]):
                    media.append({"text": f"Images returned by {call_['name']} {json.dumps(call_['input'])}, in order:"})
                    media += [_inline(b) if b["type"] == "image" else {"text": b["text"]} for b in r["content"]]
            out.append({"role": "user", "parts": replies + media})
    return out

def _usage(u):
    cached = u.get("cachedContentTokenCount", 0)
    return {"input_tokens": u.get("promptTokenCount", 0) - cached, "cache_read_input_tokens": cached,
            "output_tokens": u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0),
            "cache_creation_input_tokens": 0}

def call(model, system, messages, tools=None, max_tokens=8000):
    body = {"systemInstruction": {"parts": [{"text": system}]}, "contents": _contents(messages),
            "generationConfig": {"maxOutputTokens": max_tokens, "thinkingConfig": {"thinkingLevel": THINKING}}}
    if tools:
        body["tools"] = [{"functionDeclarations": [{"name": t["name"], "description": t["description"],
                          "parametersJsonSchema": t["input_schema"]} for t in tools]}]
        body["toolConfig"] = {"functionCallingConfig": {"mode": "ANY"}}
    else:
        body["generationConfig"]["responseMimeType"] = "application/json"
    blob = json.dumps(body, sort_keys=True).encode()
    path = CACHE / (hashlib.sha256(model.encode() + blob).hexdigest() + ".json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    keys = _api_keys()
    if not keys:
        raise RuntimeError("Set GEMINI_API_KEYS or GEMINI_API_KEY (or GOOGLE_API_KEY) before calling Gemini.")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    parts, error = None, "no response"
    for key in _key_order(keys):
        for attempt in range(8):
            _wait(key)
            delay = min(60, 2 ** attempt)
            try:
                req = urllib.request.Request(url, data=blob, headers={"x-goog-api-key": key, "content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=240) as resp:
                    raw = json.load(resp)
                cand = (raw.get("candidates") or [{}])[0]
                parts = cand.get("content", {}).get("parts")
                if parts:
                    break
                error = f"empty reply ({cand.get('finishReason')})"
            except urllib.error.HTTPError as e:
                error = f"API {e.code}: {e.read().decode()[:800]}"
                if (e.code in (401, 403)
                        or (e.code == 400 and "API_KEY" in error)
                        or (e.code == 429 and re.search(r"PerDay|per.day|daily quota", error, re.IGNORECASE))):
                    break
                if e.code not in (408, 429, 500, 502, 503, 504):
                    raise RuntimeError(error)
                hint = re.search(r'"retryDelay":\s*"(\d+)', error)
                if hint:
                    delay = int(hint.group(1)) + 1
            except (urllib.error.URLError, TimeoutError) as e:
                error = str(e)
            if parts:
                break
            if attempt < 7:
                time.sleep(delay)
        if parts:
            break
    if not parts:
        raise RuntimeError("all configured Gemini API keys failed; " + error)
    content = [{"type": "raw", "parts": parts}]
    for i, p in enumerate(parts):
        if "functionCall" in p:
            f = p["functionCall"]
            content.append({"type": "tool_use", "id": f.get("id") or f"call_{len(messages)}_{i}", "api_id": f.get("id"),
                            "name": f["name"], "input": f.get("args") or {}})
        elif "text" in p and not p.get("thought"):
            content.append({"type": "text", "text": p["text"]})
    out = {"content": content, "usage": _usage(raw.get("usageMetadata", {}))}
    CACHE.mkdir(exist_ok=True)
    path.write_text(json.dumps(out), encoding="utf-8")
    return out

def call_azure(deployment, system, messages, max_tokens=1500):
    endpoint = os.getenv("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
    api_key = os.getenv("AZURE_OPENAI_API_KEY")
    if not endpoint or not api_key or not deployment:
        raise RuntimeError(
            "Azure judge requires AZURE_OPENAI_ENDPOINT, AZURE_OPENAI_API_KEY, "
            "and AZURE_OPENAI_DEPLOYMENT."
        )
    parsed_endpoint = urllib.parse.urlsplit(endpoint)
    if parsed_endpoint.scheme != "https" or not parsed_endpoint.netloc:
        raise ValueError("AZURE_OPENAI_ENDPOINT must be an HTTPS resource endpoint.")
    endpoint_path = parsed_endpoint.path.rstrip("/")
    hostname = (parsed_endpoint.hostname or "").lower()
    if endpoint_path == "/openai/v1":
        endpoint_path = ""
    elif (endpoint_path.startswith("/api/projects/")
            and hostname.endswith(".services.ai.azure.com")):
        endpoint_path = ""
    elif endpoint_path not in ("", "/"):
        raise ValueError(
            "AZURE_OPENAI_ENDPOINT must be an Azure resource root or a Foundry "
            "project endpoint ending in /api/projects/<project>."
        )
    endpoint = urllib.parse.urlunsplit(
        (parsed_endpoint.scheme, parsed_endpoint.netloc, endpoint_path, "", "")
    ).rstrip("/")
    azure_messages = [{"role": "system", "content": system}]
    for message in messages:
        content = message["content"]
        if not isinstance(content, str):
            raise ValueError("Azure judge only accepts text messages.")
        azure_messages.append({"role": message["role"], "content": content})
    body = {
        "model": deployment,
        "messages": azure_messages,
        "max_completion_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    blob = json.dumps(body, sort_keys=True).encode()
    cache_id = hashlib.sha256(
        f"azure-v1:{endpoint}:{deployment}:".encode() + blob
    ).hexdigest()
    path = CACHE / (cache_id + ".json")
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    url = f"{endpoint}/openai/v1/chat/completions"
    error = "no response"
    for attempt in range(6):
        try:
            req = urllib.request.Request(
                url, data=blob,
                headers={"api-key": api_key, "content-type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=240) as resp:
                raw = json.load(resp)
            choices = raw.get("choices") or []
            text = choices[0].get("message", {}).get("content") if choices else None
            if not isinstance(text, str) or not text:
                raise RuntimeError("Azure OpenAI returned an empty judge response.")
            usage = raw.get("usage") or {}
            prompt_details = usage.get("prompt_tokens_details") or {}
            cached = prompt_details.get("cached_tokens", 0)
            result = {
                "content": [{"type": "text", "text": text}],
                "usage": {
                    "input_tokens": max(0, usage.get("prompt_tokens", 0) - cached),
                    "cache_read_input_tokens": cached,
                    "output_tokens": usage.get("completion_tokens", 0),
                    "cache_creation_input_tokens": 0,
                },
            }
            CACHE.mkdir(exist_ok=True)
            path.write_text(json.dumps(result), encoding="utf-8")
            return result
        except urllib.error.HTTPError as e:
            error = f"Azure OpenAI API {e.code}: {e.read().decode(errors='replace')[:800]}"
            if e.code not in (408, 429, 500, 502, 503, 504):
                raise RuntimeError(error) from e
            retry_after = e.headers.get("Retry-After")
            try:
                delay = min(60, float(retry_after)) if retry_after else min(30, 2 ** attempt)
            except ValueError:
                delay = min(30, 2 ** attempt)
        except (urllib.error.URLError, TimeoutError) as e:
            error = str(e)
            delay = min(30, 2 ** attempt)
        if attempt < 5:
            time.sleep(delay)
    raise RuntimeError("Azure OpenAI judge failed after retries; " + error)

def cost(model, u):
    i, o, w, r = PRICES[model]
    return (u.get("input_tokens", 0) * i + u.get("output_tokens", 0) * o
            + u.get("cache_creation_input_tokens", 0) * w + u.get("cache_read_input_tokens", 0) * r) / 1e6

def azure_cost(u):
    input_price = os.getenv("AZURE_INPUT_PRICE_PER_MILLION")
    output_price = os.getenv("AZURE_OUTPUT_PRICE_PER_MILLION")
    cached_price = os.getenv("AZURE_CACHED_INPUT_PRICE_PER_MILLION")
    if not input_price or not output_price:
        return None
    cached_tokens = u.get("cache_read_input_tokens", 0)
    if cached_tokens and not cached_price:
        return None
    uncached_tokens = u.get("input_tokens", 0)
    cost = uncached_tokens * float(input_price) + u.get("output_tokens", 0) * float(output_price)
    if cached_tokens:
        cost += cached_tokens * float(cached_price)
    return cost / 1e6
