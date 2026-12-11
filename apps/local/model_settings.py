import asyncio
import json
import re
import socket
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
from time import monotonic, time
from urllib.parse import quote

from aiohttp import ClientError, ClientSession, ClientTimeout, TCPConnector
from aiohttp.abc import AbstractResolver
from yarl import URL

from .contracts import AppError, DEFAULTS, Reply, compact, match_revision, new_id, require
from .vault import seal, unseal

DEFAULT = DEFAULTS["modelConnection"]
PRESETS = DEFAULT["compatiblePresets"]
NATIVE = DEFAULT["nativeProviders"]
AUTO_IMPORT_REVISION = "model_auto_import_revision"
OPENROUTER_CATALOG = "openrouter_free_catalog"
OPENROUTER_CATALOG_TTL = 24 * 60 * 60
OPENROUTER_MODELS = PRESETS["openrouter"]["baseUrl"] + PRESETS["openrouter"]["modelsPath"]
OPENROUTER_CHAT_MODELS = OPENROUTER_MODELS + "?endpoints=%2Fapi%2Fv1%2Fchat%2Fcompletions&output_modalities=text"
CLASSIFIERS = {
    "typesafe": "https://api.typesafe.ai/v1/systemone",
    "vercel": "https://ai-gateway.vercel.sh/typesafe/v1/systemone",
    "openrouter": "https://openrouter.ai/api/v1/systemone",
    "aimlapi": "https://api.aimlapi.com/v1/decisions",
}
DEFAULT_CLASSIFIER = {"preset": "typesafe", "model": "jev-latest"}
PROBE_TOKENS = 512


def endpoint(value):
    if not value or not re.match(r"^https?://", value.strip(), re.I) or re.search(r"[\\?#\x00-\x1f\x7f]", value):
        return None
    try:
        url = URL(value.strip())
        if not url.host or url.raw_user is not None or url.raw_password is not None:
            return None
        base = str(url.origin()) + url.raw_path.rstrip("/")
        loopback = url.host in ("localhost", "127.0.0.1", "::1")
        if len(base) <= 2048:
            return base, loopback, url.scheme == "http" and not loopback
    except (ValueError, UnicodeError):
        return None


def checked_endpoint(value, allow_insecure):
    target = endpoint(value)
    require(target, 422, "MODEL_ENDPOINT_INVALID", "Enter an HTTP(S) API base URL without credentials, query, or fragment.")
    require(not target[2] or allow_insecure, 422, "MODEL_INSECURE_CONFIRMATION_REQUIRED",
            "Confirm this non-loopback HTTP endpoint before connecting.")
    return target


def classifier_url(config):
    preset = config.get("preset")
    if preset == "cloudflare":
        account = config.get("accountId", "")
        if re.fullmatch(r"[a-fA-F0-9]{32}", account):
            return f"https://api.cloudflare.com/client/v4/accounts/{account.lower()}/ai/run"
    elif preset == "custom":
        base = endpoint(config.get("baseUrl"))
        path = config.get("path", "/v1/systemone")
        if base and not base[2] and re.fullmatch(r"(?:/(?!\.{1,2}(?:/|$))[A-Za-z0-9._~-]+)+", path):
            return base[0] + path
    return CLASSIFIERS.get(preset)


def bearer(key):
    return {"Authorization": f"Bearer {key}"} if key else {}


def model_headers(profile, key):
    name = profile["authHeader"]
    headers = bearer(key) if name == "Authorization" else {name: key}
    if "apiVersion" in profile:
        headers["anthropic-version"] = profile["apiVersion"]
    return headers


def compatible_api_base(base, preset):
    return base + PRESETS[preset].get("rootApiPath", "") if URL(base).raw_path == "/" else base


def token_counts(usage):
    if isinstance(usage, dict):
        for fields in (("input_tokens", "output_tokens"), ("prompt_tokens", "completion_tokens")):
            counts = tuple(usage.get(field) for field in fields)
            if all(type(count) is int and 0 <= count <= 2**53 - 1 for count in counts):
                return counts
    return None


def reported_tokens(result, provider):
    if not isinstance(result, dict):
        return None
    if provider == "gemini":
        usage = result.get("usageMetadata")
        if isinstance(usage, dict):
            inputs = (usage.get("promptTokenCount"), usage.get("toolUsePromptTokenCount", 0))
            outputs = (usage.get("candidatesTokenCount"), usage.get("thoughtsTokenCount", 0))
            if all(type(count) is int and 0 <= count <= 2**53 - 1 for count in inputs + outputs):
                return sum(inputs), sum(outputs)
        return None
    counts = token_counts(result.get("usage"))
    wrapped = result.get("result")
    if counts is None and provider == "jev" and isinstance(wrapped, dict):
        return token_counts(wrapped.get("usage"))
    return counts


class LocalhostResolver(AbstractResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        return [{"hostname": host, "host": "127.0.0.1", "port": port, "family": socket.AF_INET,
                 "proto": 0, "flags": socket.AI_NUMERICHOST}]

    async def close(self):
        pass


class ModelSettings:
    def __init__(self, app):
        self.app = app
        self.store = app.store
        self.warmed = set()
        self.model_lists = {}
        self.openrouter_catalog_lock = asyncio.Lock()
        self.openrouter_catalog_requested = False
        self.handlers = {
            "getModelSettingsV2": lambda *_: self.settings(),
            "saveModelSettingsV2": lambda req, _, body: self.save(req, body),
            "completeModelSetupV2": lambda _, __, body: self.setup(body["mode"]),
            "getModelUsageV2": lambda *_: self.usage(),
            "getModelImportAutomation": lambda *_: self.import_automation(),
            "setModelImportAutomation": lambda req, _, body: self.set_import_automation(req, body["enabled"]),
        }
        self.streaming_handlers = {
            "testModelSettingsV2": self.probe,
            "listCompatibleModels": self.list_models,
        }

    def config(self):
        return self.store.one("SELECT * FROM model_connection WHERE id=1")

    def set_meta(self, key, value):
        self.store.run("INSERT OR REPLACE INTO app_meta VALUES (?,?)", key, str(value))

    def classifier(self):
        stored = self.store.meta("classifier_connection")
        return json.loads(stored) if stored else DEFAULT_CLASSIFIER

    def output_tokens(self):
        limits = DEFAULT["outputTokens"]
        try:
            value = int(self.store.meta("model_output_tokens") or "")
        except ValueError:
            return limits["default"]
        return value if limits["minimum"] <= value <= limits["maximum"] else limits["default"]

    def settings(self, row=None):
        row = self.config() if row is None else row
        compatible = row["provider"] == "openai_compatible"
        classifier = self.classifier()
        configured = bool(row["api_key"])
        extra = {}
        if compatible:
            target = endpoint(row["base_url"])
            requires_key = PRESETS[row["preset"]]["keyRequired"]
            configured = bool(row["model"] and target and (not target[2] or row["allow_insecure"])
                              and (row["api_key"] or not requires_key))
            extra = {"preset": row["preset"], "baseUrl": row["base_url"], "allowInsecure": bool(row["allow_insecure"]),
                     "schemaSupport": row["schema_support"], "timeoutSeconds": row["timeout_seconds"],
                     "coldStartTimeoutSeconds": row["cold_start_timeout_seconds"], "apiKeyConfigured": bool(row["api_key"]),
                     "requiresApiKey": requires_key, "loopback": bool(target and target[1])}
        if self.store.meta("classifier_connection"):
            extra["classifierConnection"] = classifier
        return {
            "provider": row["provider"], "model": row["model"], "configured": configured,
            "jevConfigured": bool(row["jev_key"]), "useJev": bool(row["use_jev"]),
            "autoAnalyze": bool(row["auto_analyze"]), "revision": row["revision"], "outputTokens": self.output_tokens(),
            "setupRequired": not (self.store.meta("setup_complete") or self.store.one("SELECT 1 FROM notebooks LIMIT 1")),
            "verified": configured and self.store.meta("model_verified_revision") == str(row["revision"]), **extra,
        }

    def setup(self, mode):
        state = self.settings()
        if not state["setupRequired"]:
            return state
        require(mode == "local" or (state["verified"] and state["autoAnalyze"]), 409,
                "MODEL_TEST_REQUIRED", "Verify the saved connection and enable analysis before completing setup.")
        if mode == "local" and state["autoAnalyze"]:
            self.store.run("UPDATE model_connection SET auto_analyze=0,revision=revision+1 WHERE id=1")
            self.interrupt_analyses()
        self.set_meta("setup_complete", 1)
        return self.settings()

    def allows_automatic_import(self, row):
        if not row["auto_analyze"]:
            return False
        revision = row["revision"]
        preference = self.store.meta(AUTO_IMPORT_REVISION)
        if preference == f"off:{revision}":
            return False
        target = endpoint(row["base_url"])
        return preference == str(revision) or bool(target and target[1] and not row["use_jev"])

    def import_automation(self):
        row = self.config()
        return {"enabled": self.allows_automatic_import(row), "revision": row["revision"]}

    def set_import_automation(self, request, enabled):
        row = self.config()
        match_revision(request.headers.get("If-Match"), row["revision"])
        if enabled:
            require(self.app.extraction.connection(row["revision"]) is not None, 409, "MODEL_CONSENT_REQUIRED",
                    "Enable document analysis before turning on automatic analysis for imports.")
            self.set_meta(AUTO_IMPORT_REVISION, row["revision"])
        else:
            self.set_meta(AUTO_IMPORT_REVISION, f"off:{row['revision']}")
            self.interrupt_analyses(automatic_only=True)
        return self.import_automation()

    def interrupt_analyses(self, *, automatic_only=False):
        rows = self.store.all("SELECT id FROM jobs WHERE kind='extract' AND state IN ('queued','running') "
                              "AND json_extract(input_json,'$.provider')='connected' "
                              "AND (?=0 OR json_extract(input_json,'$.automaticImport')=1 "
                              "OR json_extract(input_json,'$.automaticRemote')=1)", automatic_only)
        for row in rows:
            self.app.sources.fail_job(row["id"], AppError(409, "MODEL_CONFIGURATION_CHANGED",
                                      "Automatic analysis was turned off." if automatic_only else
                                      "The model settings changed before analysis finished."))
            self.app.extraction.interrupt(row["id"])

    def save(self, request, data):
        row = self.config()
        before = self.settings(row)
        match_revision(request.headers.get("If-Match"), row["revision"])
        model = data["model"].strip()
        provider = data["provider"]
        preset = data.get("preset")
        target = checked_endpoint(data["baseUrl"], data["allowInsecure"]) if provider == "openai_compatible" else None
        base = target[0] if target else None
        insecure = bool(target and target[2])
        same_endpoint = row["provider"] == provider and row["base_url"] == base
        same_model = same_endpoint and row["model"] == model and row["preset"] == preset
        requires_key = not preset or PRESETS[preset]["keyRequired"]
        timeout = data.get("timeoutSeconds", row["timeout_seconds"]) if target else DEFAULT["compatibleTimeoutSeconds"]["standard"]
        cold = data.get("coldStartTimeoutSeconds", row["cold_start_timeout_seconds"]) if target else DEFAULT["compatibleTimeoutSeconds"]["coldStart"]
        old_classifier = self.classifier()
        classifier = data.get("classifierConnection", old_classifier)
        selected_classifier = classifier_url(classifier)
        require(selected_classifier, 422, "MODEL_ENDPOINT_INVALID",
                "Use an HTTPS or local HTTP classifier base URL and a valid API path.")
        same_classifier = (classifier["preset"] == old_classifier["preset"]
                           and selected_classifier == classifier_url(old_classifier))
        classifier_changed = not same_classifier or classifier["model"] != old_classifier["model"]
        api_key = (seal(data["apiKey"]) if data["apiKey"] else None) if "apiKey" in data else row["api_key"] if same_endpoint else None
        jev_key = (seal(data["jevKey"]) if data["jevKey"] else None) if "jevKey" in data else row["jev_key"] if same_classifier else None
        require(not data["useJev"] or jev_key, 422, "MODEL_KEY_REQUIRED",
                "Enter an API key for this classifier connection first.")
        require(not target or not requires_key or api_key or (same_endpoint and data.get("apiKey") == ""),
                422, "MODEL_KEY_REQUIRED", "Enter an API key for this endpoint.")
        require(not data["autoAnalyze"] or ((not requires_key or api_key) and model),
                422, "MODEL_KEY_REQUIRED", "Connect a model and enter an API key first.")
        connection_changed = (not same_model or bool(row["allow_insecure"]) != insecure
                              or bool(row["use_jev"]) != data["useJev"] or classifier_changed
                              or "apiKey" in data or "jevKey" in data)
        require(not data["autoAnalyze"] or not connection_changed, 422, "MODEL_CONSENT_REQUIRED",
                "Save the connection, then separately grant permission to analyze documents.")
        require(not data["autoAnalyze"] or before["verified"], 409, "MODEL_TEST_REQUIRED",
                "Test the saved model connection before allowing document analysis.")
        require(not data["autoAnalyze"] or provider == "openai_compatible",
                422, "ANALYSIS_PROFILE_UNSUPPORTED", "Document analysis requires an OpenAI-compatible model.")
        output = data.get("outputTokens", before["outputTokens"])
        if (not connection_changed and output == before["outputTokens"] and timeout == row["timeout_seconds"]
                and cold == row["cold_start_timeout_seconds"] and data["autoAnalyze"] == before["autoAnalyze"]):
            return before
        if classifier_changed:
            self.set_meta("classifier_connection", compact(classifier))
        if output != before["outputTokens"]:
            self.set_meta("model_output_tokens", int(output))
        if not connection_changed and before["verified"]:
            self.set_meta("model_verified_revision", row["revision"] + 1)
            if data["autoAnalyze"] and self.store.meta(AUTO_IMPORT_REVISION) == f"off:{row['revision']}":
                self.set_meta(AUTO_IMPORT_REVISION, f"off:{row['revision'] + 1}")
        self.store.run(
            "UPDATE model_connection SET provider=?,model=?,api_key=?,jev_key=?,use_jev=?,auto_analyze=?,"
            "revision=revision+1,preset=?,base_url=?,allow_insecure=?,timeout_seconds=?,"
            "cold_start_timeout_seconds=?,schema_support=? WHERE id=1",
            provider, model, api_key, jev_key, data["useJev"], data["autoAnalyze"], preset, base, insecure,
            int(timeout), int(cold), "unknown" if connection_changed else row["schema_support"],
        )
        self.interrupt_analyses()
        return self.settings()

    def usage(self):
        rows = self.store.all("""
            SELECT provider, model, input_tokens, output_tokens, requests, unreported, endpoint, preset FROM model_usage
            UNION ALL
            SELECT 'jev', model, input_tokens, output_tokens, requests, unreported, endpoint, preset FROM jev_usage
            ORDER BY provider, model, endpoint, preset
        """)
        return [{
            "provider": row["provider"], "model": row["model"], "inputTokens": row["input_tokens"],
            "outputTokens": row["output_tokens"], "requests": row["requests"], "unreported": row["unreported"],
            **({"baseUrl": row["endpoint"]} if row["endpoint"] else {}),
            **({"preset": row["preset"]} if row["preset"] else {}),
        } for row in rows]

    def record_usage(self, result, provider, model, *, base="", preset=None):
        tokens = reported_tokens(result, provider)
        input_tokens, output_tokens = tokens if tokens is not None else (0, 0)
        # The SQL identifiers here are fixed for the two metering tables.
        table, provider_column, provider_params = ("jev_usage", "", ()) if provider == "jev" else (
            "model_usage", "provider,", (provider,))
        self.store.run(
            f"INSERT INTO {table} ({provider_column}model,input_tokens,output_tokens,requests,unreported,endpoint,preset) "
            f"VALUES ({'?,' if provider_params else ''}?,?,?,1,?,?,?) "
            "ON CONFLICT DO UPDATE SET input_tokens=input_tokens+excluded.input_tokens,"
            "output_tokens=output_tokens+excluded.output_tokens,requests=requests+1,"
            "unreported=unreported+excluded.unreported",
            *provider_params, model, input_tokens, output_tokens, tokens is None, base, preset,
        )

    async def provider_request(self, url, headers, body=None, *, timeout=90, loopback=False):
        try:
            connector = TCPConnector(resolver=LocalhostResolver()) if loopback and URL(url).host == "localhost" else None
            async with ClientSession(timeout=ClientTimeout(total=timeout), connector=connector) as client:
                method = "POST" if body is not None else "GET"
                async with client.request(method, url, headers=headers, json=body, allow_redirects=False) as response:
                    status = response.status
                    if status < 200 or status >= 300:
                        if 300 <= status < 400:
                            raise AppError(422, "MODEL_ENDPOINT_INVALID", "The base URL redirected. Enter the final API base URL.")
                        if status in (401, 403):
                            raise AppError(422, "MODEL_KEY_REJECTED", "The provider denied access. Check the API key and project permissions.")
                        if status == 404:
                            raise AppError(422, "MODEL_NOT_FOUND", "The provider could not find this model or grant this project access.")
                        if status == 402:
                            raise AppError(429, "MODEL_QUOTA", "The provider quota was reached.")
                        if status == 429:
                            try:
                                data = json.loads(await response.content.read(8192))
                            except (ValueError, RecursionError):
                                data = None
                            details = data.get("error") if isinstance(data, dict) else None
                            if isinstance(details, dict) and details.get("code") in (
                                    "insufficient_quota", "quota_exceeded", "billing_hard_limit_reached"):
                                raise AppError(429, "MODEL_QUOTA", "The provider quota was reached.")
                            error = AppError(429, "MODEL_RATE_LIMIT", "The provider is temporarily rate limited.")
                            retry_after = response.headers.get("Retry-After", "")
                            if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) <= 9:
                                error.retry_after = int(retry_after)
                            elif retry_after:
                                try:
                                    retry_time = parsedate_to_datetime(retry_after)
                                    if retry_time.tzinfo:
                                        error.retry_after = max(0, (retry_time - datetime.now(timezone.utc)).total_seconds())
                                except (OverflowError, TypeError, ValueError):
                                    pass
                            raise error
                        if status in (503, 529):
                            raise AppError(503, "MODEL_PROVIDER_BUSY", "The provider is temporarily overloaded or unavailable.")
                        if status >= 500:
                            raise AppError(502, "MODEL_UNAVAILABLE", "The provider returned a server error. Try again later.")
                        raise AppError(422, "MODEL_REQUEST_REJECTED", "The provider rejected the request.")
                    data = bytearray()
                    async for part in response.content.iter_chunked(65536):
                        require(len(data) + len(part) <= 2_000_000, 502, "MODEL_OUTPUT_INVALID",
                                "The provider response was too large.")
                        data.extend(part)
                    return json.loads(data)
        except TimeoutError:
            raise AppError(504, "MODEL_TIMEOUT", "The connection to the provider timed out.") from None
        except (ValueError, RecursionError):
            raise AppError(502, "MODEL_OUTPUT_INVALID", "The provider returned invalid JSON.") from None
        except ClientError:
            if loopback:
                raise AppError(502, "MODEL_LOCAL_OFFLINE", "The local server is not accepting the connection.") from None
            raise AppError(502, "MODEL_NETWORK_ERROR", "Chronoscribble could not reach the provider.") from None

    async def compatible_chat(self, row, target, key, instructions, sample, schema=None, *,
                              max_tokens=None, timeout_limit=None):
        base, loopback, _ = target
        profile = (base, row["model"])
        payload = {
            "model": row["model"], "messages": [{"role": "system", "content": instructions}, {"role": "user", "content": sample}],
            "max_tokens": max_tokens if max_tokens is not None else self.output_tokens(), "stream": False,
        }
        if row["preset"] == "ollama":
            payload["reasoning_effort"] = "none"
        elif (row["preset"] == "openrouter" and URL(base).host == "openrouter.ai"
              and row["model"].split(":", 1)[0] == "qwen/qwen3.5-35b-a3b"):
            payload["reasoning"] = {"effort": "none"}
        if schema:
            payload["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "chronoscribble_result", "strict": True, "schema": schema,
            }}
        timeout = row["cold_start_timeout_seconds"] if loopback and profile not in self.warmed else row["timeout_seconds"]
        if timeout_limit is not None:
            timeout = min(timeout, timeout_limit)
        url = compatible_api_base(base, row["preset"]) + "/chat/completions"
        result = await self.provider_request(url, model_headers(PRESETS[row["preset"]], key),
                                             payload, timeout=timeout, loopback=loopback)
        self.record_usage(result, row["provider"], row["model"], base=base, preset=row["preset"])
        try:
            choice = result["choices"][0]
            finish = choice.get("finish_reason")
            content = choice["message"]["content"]
        except (AttributeError, KeyError, TypeError, IndexError):
            raise AppError(502, "MODEL_OUTPUT_INVALID", "The model did not return a complete result.") from None
        require(finish != "length", 502, "MODEL_OUTPUT_TRUNCATED", "The model reached its output limit.")
        require(finish in (None, "stop") and isinstance(content, str) and content.strip(),
                502, "MODEL_OUTPUT_INVALID", "The model did not return a complete result.")
        self.warmed.add(profile)
        return content

    async def native_probe(self, row, key):
        schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
                  "additionalProperties": False}
        instructions = 'Return {"ok":true}. This is a connection test.'
        sample, model, tokens = '{"sample":"Chronoscribble"}', row["model"], self.output_tokens()
        profile = NATIVE[row["provider"]]
        base, headers = profile["baseUrl"], model_headers(profile, key)
        if row["provider"] == "openai":
            result = await self.provider_request(base + "/responses", headers, {
                "model": model, "instructions": instructions, "input": sample, "store": False,
                "max_output_tokens": tokens, "text": {"format": {"name": "chronoscribble_result", "type": "json_schema",
                                                                 "strict": True, "schema": schema}},
            })
            segments = [segment for item in result.get("output", []) for segment in item.get("content", [])
                        if segment.get("type") == "output_text"] if result.get("status") == "completed" else []
        elif row["provider"] == "anthropic":
            result = await self.provider_request(base + "/messages", headers, {
                "model": model, "system": instructions, "messages": [{"role": "user", "content": sample}],
                "max_tokens": tokens, "output_config": {"format": {"type": "json_schema", "schema": schema}},
            })
            segments = [part for part in result.get("content", []) if part.get("type") == "text"] if result.get("stop_reason") == "end_turn" else []
        else:
            url = f"{base}/models/{quote(model, safe='')}:generateContent"
            result = await self.provider_request(url, headers, {
                "systemInstruction": {"parts": [{"text": instructions}]},
                "contents": [{"role": "user", "parts": [{"text": sample}]}],
                "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema,
                                     "maxOutputTokens": tokens},
            })
            candidate = next(iter(result.get("candidates", [])), {})
            segments = [part for part in candidate.get("content", {}).get("parts", []) if not part.get("thought")] if candidate.get("finishReason") == "STOP" else []
        self.record_usage(result, row["provider"], model)
        try:
            value = json.loads("".join(item.get("text", "") for item in segments))
        except (TypeError, ValueError):
            value = None
        require(value == {"ok": True} and value["ok"] is True, 502, "MODEL_OUTPUT_INVALID",
                "The model did not pass the structured output test.")

    async def classifier_answers(self, row, payload):
        config = self.classifier()
        url = classifier_url(config)
        require(url and row["jev_key"], 422, "MODEL_ENDPOINT_INVALID", "The classifier endpoint is invalid.")
        target, loopback, _ = checked_endpoint(url, False)
        body = {"model": config["model"], **({"input": payload} if config["preset"] == "cloudflare" else payload)}
        result = await self.provider_request(target, bearer(unseal(row["jev_key"])), body,
                                             timeout=5, loopback=loopback)
        self.record_usage(result, "jev", config["model"], base=target, preset=config["preset"])
        answers = result.get("result", result) if isinstance(result, dict) else None
        answers = answers.get("answers") if isinstance(answers, dict) else None
        require(isinstance(answers, dict), 502, "MODEL_OUTPUT_INVALID", "The classifier did not return answers.")
        return answers

    async def probe(self, request, _, __, operation, request_hash):
        row = self.config()
        key = unseal(row["api_key"]) if row["api_key"] else None
        compatible = row["provider"] == "openai_compatible"
        auto_import = request.query.get("automaticImports")
        if auto_import is not None:
            match_revision(request.headers.get("If-Match"), row["revision"])
            require(compatible, 422, "ANALYSIS_PROFILE_UNSUPPORTED",
                    "Document analysis requires an OpenAI-compatible model.")
            require(not row["auto_analyze"], 409, "MODEL_CONFIGURATION_CHANGED",
                    "Document analysis is already enabled. Use the automatic analysis setting to make changes.")
        require(row["model"] and (key or (compatible and not PRESETS[row["preset"]]["keyRequired"])),
                409, "MODEL_KEY_REQUIRED", "Connect a model in Settings.")
        response = {"ok": True, "classifier": "jev" if row["use_jev"] else "llm", "revision": row["revision"]}
        if compatible:
            target = checked_endpoint(row["base_url"], row["allow_insecure"])
            marker = new_id()
            schema = {"type": "object", "properties": {"marker": {"type": "string", "enum": [marker]}},
                      "required": ["marker"], "additionalProperties": False}
            support = "unknown"
            loopback = target[1]
            try:
                result = await self.compatible_chat(
                    row, target, key, "Return only the JSON object required by the response schema.",
                    "Connection capability test.", schema, max_tokens=PROBE_TOKENS,
                    timeout_limit=None if loopback else 8,
                )
                if json.loads(result) == {"marker": marker}:
                    support = "supported"
            except (ValueError, RecursionError):
                pass
            except AppError as error:
                if error.code not in ("MODEL_REQUEST_REJECTED", "MODEL_OUTPUT_INVALID", "MODEL_OUTPUT_TRUNCATED",
                                      "MODEL_TIMEOUT"):
                    raise
                if loopback and error.code == "MODEL_TIMEOUT":
                    raise
            if support != "supported":
                await self.compatible_chat(
                    row, target, key, "Reply with only the word Chronoscribble.", "Say hello.",
                    max_tokens=PROBE_TOKENS, timeout_limit=None if loopback else 10,
                )
            response["schemaSupport"] = support
        else:
            await self.native_probe(row, key)

        if row["use_jev"]:
            payload = {"state": {"word": "Chronoscribble"}, "questions": {
                "check": {"type": "noul", "instructions": "Is there a word in state?"},
            }}
            try:
                answers = await self.classifier_answers(row, payload)
                check = answers.get("check")
                score = check.get("noul") if isinstance(check, dict) else None
                require(type(score) in (float, int) and 0 <= score <= 1, 502, "MODEL_OUTPUT_INVALID",
                        "The classifier did not return a valid test result.")
            except AppError as error:
                response.update(classifier="llm", classifierError=error.code)
        with self.store.transaction():
            require(self.config()["revision"] == row["revision"], 409, "MODEL_CONFIGURATION_CHANGED",
                    "The connection settings changed. Test the saved settings again.")
            if compatible:
                self.store.run("UPDATE model_connection SET schema_support=? WHERE id=1", response["schemaSupport"])
            if auto_import is not None:
                response["revision"] += 1
                self.store.run("UPDATE model_connection SET auto_analyze=1,revision=? WHERE id=1", response["revision"])
                revision = response["revision"]
                self.set_meta(AUTO_IMPORT_REVISION, revision if auto_import == "on" else f"off:{revision}")
            self.set_meta("model_verified_revision", response["revision"])
            return self.app.finish(operation, request, request.rel_url.raw_path, None, request_hash, response)

    async def openrouter_catalog(self, *, refresh=False):
        async with self.openrouter_catalog_lock:
            cached = json.loads(self.store.meta(OPENROUTER_CATALOG) or "null")
            if not refresh and cached is not None and time() < cached["fetchedAt"] + OPENROUTER_CATALOG_TTL:
                return cached["models"], "live"
            models = await self.fetch_models(OPENROUTER_CHAT_MODELS, PRESETS["openrouter"], None, False, None,
                                             free_only=True)
            if models is not None:
                models = ["openrouter/free", *models]
                self.set_meta(OPENROUTER_CATALOG, compact({"fetchedAt": time(), "models": models}))
                return models, "live"
            if cached is not None:
                return cached["models"], "cached"
            return list(PRESETS["openrouter"]["fallbackModels"]), "fallback"

    async def refresh_openrouter_catalog(self):
        while True:
            row = self.config()
            if self.openrouter_catalog_requested or (
                row["preset"] == "openrouter" and row["base_url"] == PRESETS["openrouter"]["baseUrl"]
            ):
                await self.openrouter_catalog()
            await asyncio.sleep(15 * 60)

    async def list_models(self, request, _, body, operation, request_hash):
        native = body.get("provider")
        preset = body.get("preset")
        profile = NATIVE[native] if native else PRESETS[preset]
        base, loopback = profile["baseUrl"], False
        if preset:
            base, loopback, _ = checked_endpoint(body["baseUrl"], body["allowInsecure"])
        if preset == "openrouter" and base == profile["baseUrl"]:
            self.openrouter_catalog_requested = True
            models, source = await self.openrouter_catalog(refresh=body.get("refresh", False))
            return self.app.finish(operation, request, request.rel_url.raw_path, None, request_hash,
                                   {"models": models, "source": source})
        row = self.config()
        key = body.get("apiKey")
        same_endpoint = (row["provider"] == native if native else
                         row["provider"] == "openai_compatible" and row["base_url"] == base)
        if key is None and same_endpoint and row["api_key"]:
            key = unseal(row["api_key"])
        models, source = list(profile["fallbackModels"]), "fallback"
        if profile["modelsPath"] and (key or not profile["keyRequired"]):
            api_base = compatible_api_base(base, preset) if preset else base
            url = api_base + profile["modelsPath"]
            cache_key = (native or preset, url, sha256((key or "").encode()).digest())
            if body.get("refresh"):
                self.model_lists.pop(cache_key, None)
            cached = self.model_lists.get(cache_key)
            if cached and cached[0] > monotonic():
                models, source = cached[1], "live"
            else:
                discovered = await self.fetch_models(url, profile, key, loopback, native)
                if discovered is not None:
                    self.model_lists.pop(cache_key, None)
                    if len(self.model_lists) >= 32:
                        self.model_lists.pop(next(iter(self.model_lists)))
                    self.model_lists[cache_key] = (monotonic() + 60, discovered)
                    models, source = discovered, "live"
        return self.app.finish(operation, request, request.rel_url.raw_path, None, request_hash,
                               Reply({"models": models, "source": source}))

    async def fetch_models(self, url, profile, key, loopback, native, *, free_only=False):
        try:
            result = await self.provider_request(url, model_headers(profile, key), timeout=5, loopback=loopback)
        except AppError:
            return None
        gemini = native == "gemini"
        items = result.get("models" if gemini else "data") if isinstance(result, dict) else None
        if not isinstance(items, list):
            return None
        ids = {}
        pattern = r"[a-zA-Z0-9_.:-]{1,150}" if native else r"[^\s\x00-\x1f\x7f]{1,256}"
        for item in items:
            if not isinstance(item, dict):
                continue
            model = item.get("name" if gemini else "id")
            if not isinstance(model, str):
                continue
            if free_only:
                architecture = item.get("architecture")
                output = architecture.get("output_modalities") if isinstance(architecture, dict) else None
                if (not model.endswith(":free") or model == "scaledown/toolcall:free"
                        or not isinstance(output, list) or "text" not in output):
                    continue
            if gemini:
                methods = item.get("supportedGenerationMethods")
                if not isinstance(methods, list) or "generateContent" not in methods:
                    continue
                model = model.removeprefix("models/")
            if re.fullmatch(pattern, model):
                ids[model] = None
                if len(ids) == 500:
                    break
        return list(ids)
