from litellm import Router
import os
import yaml
import requests
import time
import json
import re
from dotenv import load_dotenv

load_dotenv()

with open("config.yaml", "r") as f:
    config = yaml.safe_load(f)

import litellm
litellm.request_timeout = 60
litellm.drop_params = True

# Router with short timeout - we handle fallback ourselves
router = Router(
    model_list=config.get("model_list", []),
    routing_strategy="simple-shuffle",
    num_retries=0,          # NO internal retries - we handle manually
    timeout=45,
    set_verbose=False
)

# ── Static list of free OpenRouter models ────────────────────────────────────
FREE_OPENROUTER_MODELS = [
    {"id": "free-glm4air",            "name": "Z.ai: GLM 4.5 Air (free)",                      "context": 131072, "tokens_week": "61.1B"},
    {"id": "free-deepseek-r1",        "name": "DeepSeek: R1 0528 (free)",                       "context": 163840, "tokens_week": "29.9B"},
    {"id": "free-nemotron-12b",       "name": "NVIDIA: Nemotron Nano 12B 2 VL (free)",          "context": 128000, "tokens_week": "3.71B"},
    {"id": "free-nemotron-9b",        "name": "NVIDIA: Nemotron Nano 9B V2 (free)",             "context": 128000, "tokens_week": "3.28B"},
    {"id": "free-llama3-70b",         "name": "Meta: Llama 3.3 70B Instruct (free)",            "context": 128000, "tokens_week": "2.26B"},
    {"id": "free-gemma3-27b",         "name": "Google: Gemma 3 27B (free)",                     "context": 131072, "tokens_week": "610M"},
    {"id": "free-qwen3-80b",          "name": "Qwen3 Next 80B A3B Instruct (free)",             "context": 262144, "tokens_week": "529M"},
    {"id": "free-gpt-oss-20b",        "name": "OpenAI: gpt-oss-20b (free)",                     "context": 131072, "tokens_week": "950M"},
    {"id": "free-mistral-small",      "name": "Mistral: Small 3.1 24B (free)",                  "context": 128000, "tokens_week": "178M"},
    {"id": "free-gemma3-12b",         "name": "Google: Gemma 3 12B (free)",                     "context": 32768,  "tokens_week": "59.2M"},
    {"id": "free-qwen3-4b",           "name": "Qwen3 4B (free)",                                "context": 40960,  "tokens_week": "73.8M"},
    {"id": "free-gemma3-4b",          "name": "Google: Gemma 3 4B (free)",                      "context": 32768,  "tokens_week": "70.3M"},
    {"id": "free-gpt-oss-120b",       "name": "OpenAI: gpt-oss-120b (free)",                    "context": 131072, "tokens_week": "5.51B"},
    {"id": "free-qwen3-235b-thinking","name": "Qwen3 235B A22B Thinking 2507 (free)",           "context": 131072, "tokens_week": "16.7B"},
    {"id": "free-arcee-trinity",      "name": "Arcee AI: Trinity Mini (free)",                  "context": 131072, "tokens_week": "4.12B"},
    {"id": "free-hermes-405b",        "name": "Nous: Hermes 3 405B Instruct (free)",            "context": 131072, "tokens_week": "105M"},
    {"id": "free-llama3-3b",          "name": "Meta: Llama 3.2 3B Instruct (free)",             "context": 131072, "tokens_week": "65.7M"},
    {"id": "free-qwen3-coder-480b",   "name": "Qwen3 Coder 480B A35B (free)",                   "context": 262000, "tokens_week": "660M"},
    {"id": "free-qwen3-vl-235b",      "name": "Qwen3 VL 235B A22B Thinking (free)",             "context": 131072, "tokens_week": "3.27B"},
    {"id": "free-qwen3-vl-30b",       "name": "Qwen3 VL 30B A3B Thinking (free)",               "context": 131072, "tokens_week": "2.72B"},
    {"id": "free-gemma3n-4b",         "name": "Google: Gemma 3n 4B (free)",                     "context": 8192,   "tokens_week": "116M"},
    {"id": "free-gemma3n-2b",         "name": "Google: Gemma 3n 2B (free)",                     "context": 8192,   "tokens_week": "68.2M"},
    {"id": "free-venice",             "name": "Venice: Uncensored (free)",                       "context": 32768,  "tokens_week": "262M"},
    {"id": "free-riverflow-standard", "name": "Sourceful: Riverflow V2 Standard Preview (free)", "context": 8192,   "tokens_week": "17.2M"},
    {"id": "free-riverflow-fast",     "name": "Sourceful: Riverflow V2 Fast Preview (free)",     "context": 8192,   "tokens_week": "14.3M"},
]


def get_openrouter_free_models():
    api_key = os.environ.get("OPENROUTER_API_KEY", "")
    if api_key:
        try:
            resp = requests.get(
                "https://openrouter.ai/api/v1/models",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=8
            )
            if resp.status_code == 200:
                all_models = resp.json().get("data", [])
                free_ids = []
                for m in all_models:
                    pricing = m.get("pricing", {})
                    prompt_price = float(pricing.get("prompt", "1") or "1")
                    completion_price = float(pricing.get("completion", "1") or "1")
                    if prompt_price == 0.0 and completion_price == 0.0:
                        free_ids.append(m["id"])
                if free_ids:
                    return free_ids
        except Exception:
            pass
    return [m["id"] for m in FREE_OPENROUTER_MODELS]


def get_available_models():
    config_models = [m["model_name"] for m in config.get("model_list", [])]
    try:
        response = requests.get("http://localhost:11434/api/tags", timeout=3)
        if response.status_code == 200:
            ollama_models = [f"ollama/{m['name']}" for m in response.json().get("models", [])]
            config_models.extend(ollama_models)
    except Exception:
        pass
    return config_models


def _clean_json(text):
    if not text:
        return text
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        clean_text = match.group()
        open_braces = clean_text.count("{")
        close_braces = clean_text.count("}")
        if open_braces > close_braces:
            clean_text += "}" * (open_braces - close_braces)
        return clean_text
    return text


def _is_permanent_error(error_str: str) -> bool:
    """Returns True if the error means this model will NEVER work (mark dead immediately)."""
    permanent_keywords = [
        "notfound", "not found", "404", "does not exist",
        "no endpoints", "model not", "invalid model",
        "badrequest", "bad request",
        "context_length_exceeded", "context length",
        # Auth errors = wrong key, will never work for this model
        "authenticationerror", "authentication", "401",
        "invalid api key", "incorrect api key",
        # Gemini bad request
        "geminiexception badrequest",
    ]
    err_lower = error_str.lower()
    return any(kw in err_lower for kw in permanent_keywords)


def _is_rate_limit(error_str: str) -> bool:
    return "429" in error_str or "rate" in error_str.lower() or "ratelimit" in error_str.lower()


class LLMInterface:
    """
    LLM with sticky model, exponential backoff, and temporary quarantine.
    - Once a model succeeds it stays pinned (sticky).
    - Rate-limited models are quarantined for QUARANTINE_DURATION seconds (not killed).
    - Exponential backoff between consecutive 429 failures prevents API hammering.
    - Permanently dead models (404, auth errors) are never retried.
    """

    # ── Shared state across all instances (per-alias) ─────────────
    _sticky: dict = {}                # alias → index in fallback_chain
    _dead_models: dict = {}           # alias → set of permanently dead model names
    _quarantine: dict = {}            # model_name → timestamp when quarantine expires

    # ── Tuning constants ──────────────────────────────────────────
    QUARANTINE_DURATION = 600         # 10 minutes quarantine for rate-limited models
    BACKOFF_BASE        = 1.0         # Initial backoff delay (seconds)
    BACKOFF_MAX         = 10.0        # Maximum backoff delay cap
    BACKOFF_MULTIPLIER  = 2.0         # Exponential factor
    PRIMARY_TIMEOUT     = 60.0        # Timeout for pinned model
    FALLBACK_TIMEOUT    = 90.0        # Timeout for fallback / retry models
    FINAL_WAIT          = 30          # Long wait before final retry round

    def __init__(self, alias="strategist-model"):
        self.alias = alias
        self.fallback_chain = self._build_fallback_chain()
        if alias not in LLMInterface._sticky:
            LLMInterface._sticky[alias] = 0
        if alias not in LLMInterface._dead_models:
            LLMInterface._dead_models[alias] = set()
        print(f"[*] LLM Interface initialized: {alias}")
        chain_preview = " -> ".join(self.fallback_chain[:5])
        tail = "..." if len(self.fallback_chain) > 5 else ""
        print(f"[*] Fallback chain ({len(self.fallback_chain)} models): {chain_preview}{tail}")

    def _build_fallback_chain(self):
        chain = [self.alias]
        fallbacks = config.get("fallbacks", [])
        for fallback_group in fallbacks:
            if isinstance(fallback_group, dict):
                for key, models in fallback_group.items():
                    if key == self.alias and models:
                        chain.extend(models)
        seen = set()
        unique_chain = []
        for m in chain:
            if m not in seen:
                seen.add(m)
                unique_chain.append(m)
        return unique_chain

    def _current_model(self) -> str:
        idx = LLMInterface._sticky.get(self.alias, 0)
        idx = min(idx, len(self.fallback_chain) - 1)
        return self.fallback_chain[idx]

    def _advance_model(self):
        idx = LLMInterface._sticky.get(self.alias, 0)
        idx = min(idx + 1, len(self.fallback_chain) - 1)
        LLMInterface._sticky[self.alias] = idx

    def _reset_to_start(self):
        LLMInterface._sticky[self.alias] = 0

    # ── Quarantine helpers ────────────────────────────────────────
    def _quarantine_model(self, model: str):
        """Put a model in temporary quarantine (rate-limited, NOT dead)."""
        expire_at = time.time() + self.QUARANTINE_DURATION
        LLMInterface._quarantine[model] = expire_at

    def _is_quarantined(self, model: str) -> bool:
        """Check if model is still in quarantine."""
        expire_at = LLMInterface._quarantine.get(model)
        if expire_at is None:
            return False
        if time.time() >= expire_at:
            # Quarantine expired → model is available again
            del LLMInterface._quarantine[model]
            return False
        return True

    def _is_dead(self, model: str) -> bool:
        return model in LLMInterface._dead_models.get(self.alias, set())

    def _mark_dead(self, model: str):
        LLMInterface._dead_models[self.alias].add(model)
        print(f"[x] {model} → permanently dead (alias={self.alias})")

    def _is_available(self, model: str) -> bool:
        """Model is available if it's not dead AND not quarantined."""
        return not self._is_dead(model) and not self._is_quarantined(model)

    # ── Execute with configurable timeout ─────────────────────────
    def _execute(self, model: str, messages: list, max_tokens: int, timeout: float) -> str:
        router_models = {m["model_name"] for m in config.get("model_list", [])}
        if model in router_models:
            response = router.completion(
                model=model,
                messages=messages,
                temperature=0.1,
                max_tokens=max_tokens,
                timeout=timeout
            )
        else:
            response = litellm.completion(
                model=model,
                messages=messages,
                temperature=0.1,
                max_tokens=max_tokens,
                timeout=timeout
            )
        return response.choices[0].message.content

    def _handle_error(self, model: str, error: Exception) -> None:
        """Classify error and quarantine or kill model accordingly."""
        err = str(error)
        if _is_permanent_error(err):
            self._mark_dead(model)
        elif _is_rate_limit(err):
            self._quarantine_model(model)

    # ── Main query with backoff + quarantine ──────────────────────
    def query(self, prompt: str, system_prompt: str = "You are a precise trading assistant.",
              max_tokens: int = 1024) -> str:
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": prompt}
        ]

        # ── Phase 1: Try pinned (sticky) model ───────────────────
        pinned = self._current_model()
        if self._is_available(pinned):
            try:
                print(f"[*] Using: {pinned}")
                result = self._execute(pinned, messages, max_tokens, timeout=self.PRIMARY_TIMEOUT)
                if result:
                    return _clean_json(result)
            except Exception as e:
                print(f"[!] {pinned} failed: {str(e)[:90]}")
                self._handle_error(pinned, e)
                self._advance_model()

        # ── Phase 2: Scan available models with exponential backoff ─
        dead = LLMInterface._dead_models.get(self.alias, set())
        start_idx = LLMInterface._sticky.get(self.alias, 0)
        tried = {pinned}
        consecutive_429 = 0    # Track consecutive rate limits for backoff

        # Forward scan
        for idx in range(start_idx, len(self.fallback_chain)):
            model = self.fallback_chain[idx]
            if model in dead or model in tried or not self._is_available(model):
                continue
            tried.add(model)

            # Apply exponential backoff if we've been hitting 429s
            if consecutive_429 > 0:
                delay = min(self.BACKOFF_MAX, self.BACKOFF_BASE * (self.BACKOFF_MULTIPLIER ** (consecutive_429 - 1)))
                print(f"[~] Backoff {delay:.1f}s (429 streak: {consecutive_429})")
                time.sleep(delay)

            try:
                print(f"[*] Trying: {model}")
                result = self._execute(model, messages, max_tokens, timeout=self.FALLBACK_TIMEOUT)
                if result:
                    print(f"[+] Switched to: {model}")
                    LLMInterface._sticky[self.alias] = idx
                    return _clean_json(result)
            except Exception as e:
                err = str(e)
                print(f"[!] {model}: {err[:90]}")
                self._handle_error(model, e)
                if _is_rate_limit(err):
                    consecutive_429 += 1
                else:
                    consecutive_429 = 0

        # Wrap-around scan
        for idx in range(0, start_idx):
            model = self.fallback_chain[idx]
            if model in dead or model in tried or not self._is_available(model):
                continue
            tried.add(model)

            if consecutive_429 > 0:
                delay = min(self.BACKOFF_MAX, self.BACKOFF_BASE * (self.BACKOFF_MULTIPLIER ** (consecutive_429 - 1)))
                print(f"[~] Backoff {delay:.1f}s (429 streak: {consecutive_429})")
                time.sleep(delay)

            try:
                print(f"[*] Trying (wrap): {model}")
                result = self._execute(model, messages, max_tokens, timeout=self.FALLBACK_TIMEOUT)
                if result:
                    print(f"[+] Switched to: {model}")
                    LLMInterface._sticky[self.alias] = idx
                    return _clean_json(result)
            except Exception as e:
                err = str(e)
                print(f"[!] {model}: {err[:90]}")
                self._handle_error(model, e)
                if _is_rate_limit(err):
                    consecutive_429 += 1
                else:
                    consecutive_429 = 0

        # ── Phase 3: All models exhausted — long wait then final retry ─
        live_models = [m for m in self.fallback_chain if m not in dead]
        quarantined_count = sum(1 for m in live_models if self._is_quarantined(m))

        if not live_models:
            print(f"[!] No live models left for alias={self.alias}. Using safe default.")
        elif quarantined_count > 0:
            print(f"[!] {quarantined_count}/{len(live_models)} models quarantined (429). Waiting {self.FINAL_WAIT}s for cooldown...")
            time.sleep(self.FINAL_WAIT)

            # Clear quarantine for this retry round only
            retry_models = []
            for idx, model in enumerate(self.fallback_chain):
                if model in dead:
                    continue
                # Temporarily lift quarantine for retry
                retry_models.append((idx, model))

            for idx, model in retry_models:
                try:
                    print(f"[*] Retry: {model}")
                    result = self._execute(model, messages, max_tokens, timeout=self.FALLBACK_TIMEOUT)
                    if result:
                        print(f"[+] Success on retry: {model}")
                        # Clear quarantine on success
                        LLMInterface._quarantine.pop(model, None)
                        LLMInterface._sticky[self.alias] = idx
                        return _clean_json(result)
                except Exception as e:
                    err = str(e)
                    if _is_permanent_error(err):
                        self._mark_dead(model)
                        dead.add(model)
                    elif _is_rate_limit(err):
                        # Re-quarantine with fresh timer
                        self._quarantine_model(model)
                    continue

        print(f"[!] All models exhausted for alias={self.alias}. Using safe default.")
        return json.dumps({
            "action": "WAIT",
            "params": {"lot_size": 0.01, "chain_id": "MASTER_CHAIN"},
            "logic_reasoning": "LLM unavailable"
        })


def get_llm(alias):
    return LLMInterface(alias)
