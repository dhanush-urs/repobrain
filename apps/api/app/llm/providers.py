try:
    from sentence_transformers import SentenceTransformer
except ImportError:
    SentenceTransformer = None

from app.core.config import get_settings
from app.embeddings.embedding_engine import LocalEmbeddingEngine


class EmbeddingProvider:
    def embed_text(self, text: str) -> list[float]:
        raise NotImplementedError
        
    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        # Default implementation: sequential
        return [self.embed_text(t) for t in texts]

    @property
    def model_name(self) -> str:
        raise NotImplementedError


class LocalEmbeddingProvider(EmbeddingProvider):
    """Hashing-based lightweight vectorizer (fallback of fallbacks)"""
    def __init__(self):
        self.engine = LocalEmbeddingEngine()

    def embed_text(self, text: str) -> list[float]:
        return self.engine.embed_text(text)

    @property
    def model_name(self) -> str:
        return self.engine.model_name


class SentenceTransformerEmbeddingProvider(EmbeddingProvider):
    """Real local embedding provider using sentence-transformers"""
    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        if SentenceTransformer is None:
            raise ImportError("sentence-transformers is not installed")
        self._model_name = model_name
        # Prefer cached local model files to avoid network timeouts to huggingface.co
        try:
            self.model = SentenceTransformer(model_name, local_files_only=True)
        except Exception:
            self.model = SentenceTransformer(model_name)

    def embed_text(self, text: str) -> list[float]:
        vector = self.model.encode(text)
        return vector.tolist()

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        # SentenceTransformer natively supports batch encoding
        vectors = self.model.encode(texts)
        return [v.tolist() for v in vectors]

    @property
    def model_name(self) -> str:
        return f"local-{self._model_name}"


class GeminiEmbeddingProvider(EmbeddingProvider):
    def __init__(self):
        settings = get_settings()

        if not settings.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY is required for Gemini embeddings")

        from google import genai

        self.client = genai.Client(api_key=settings.GEMINI_API_KEY)
        self._model_name = settings.GEMINI_EMBEDDING_MODEL

    def embed_text(self, text: str) -> list[float]:
        try:
            response = self.client.models.embed_content(
                model=self._model_name,
                contents=text,
            )
            if hasattr(response, "embeddings") and len(response.embeddings) > 0:
                values = response.embeddings[0].values
                return [float(x) for x in values]

            if hasattr(response, "values"):
                return [float(x) for x in response.values]

            raise ValueError(f"Unexpected Gemini embedding response shape: {type(response)}")
        except Exception as e:
            print(f"[ERROR] Gemini embedding failed: {e}")
            raise e

    @property
    def model_name(self) -> str:
        return self._model_name


class ChatProvider:
    def answer(self, system_prompt: str, user_prompt: str, json_mode: bool = False, timeout: float | None = None) -> str:
        raise NotImplementedError

    @property
    def model_name(self) -> str:
        raise NotImplementedError


class GeminiChatProvider(ChatProvider):
    def __init__(self):
        settings = get_settings()

        if not settings.GEMINI_API_KEY:
            raise ValueError("GEMINI_API_KEY is required for Gemini chat")

        from google import genai

        self.client = genai.Client(api_key=settings.GEMINI_API_KEY)
        self._model_name = settings.GEMINI_CHAT_MODEL

    def answer(self, system_prompt: str, user_prompt: str, json_mode: bool = False, timeout: float | None = None) -> str:
        combined_prompt = (
            f"System Instructions:\n{system_prompt}\n\n"
            f"User Request:\n{user_prompt}"
        )

        response = self.client.models.generate_content(
            model=self._model_name,
            contents=combined_prompt,
        )

        text = getattr(response, "text", None)
        if text:
            return text.strip()

        candidates = getattr(response, "candidates", None) or []
        for candidate in candidates:
            content = getattr(candidate, "content", None)
            if not content:
                continue
            parts = getattr(content, "parts", None) or []
            for part in parts:
                part_text = getattr(part, "text", None)
                if part_text:
                    return part_text.strip()

        return ""

    @property
    def model_name(self) -> str:
        return self._model_name


class NvidiaLlamaChatProvider(ChatProvider):
    """
    Chat provider using NVIDIA NIM (OpenAI-compatible endpoint).
    Works with any model on integrate.api.nvidia.com.
    """

    NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
    DEFAULT_TIMEOUT = 12.0  # seconds — fail fast to fallback to local Ollama

    def __init__(self, api_key: str | None = None, model_name: str | None = None):
        settings = get_settings()

        self._api_key = api_key or settings.NVIDIA_API_KEY or ""
        if not self._api_key:
            raise ValueError("NVIDIA_API_KEY is required for NvidiaLlamaChatProvider")

        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError(
                "The 'openai' package is required for NvidiaLlamaChatProvider. "
                "Add it to requirements.txt: openai>=1.0"
            )

        self._model_name = model_name or settings.NVIDIA_CHAT_MODEL or "meta/llama-3.3-70b-instruct"
        self._client = OpenAI(
            base_url=self.NVIDIA_BASE_URL,
            api_key=self._api_key,
            timeout=self.DEFAULT_TIMEOUT,
            max_retries=0,  # fail fast — so we can fall back to local Ollama!
        )

    def answer(self, system_prompt: str, user_prompt: str, json_mode: bool = False, timeout: float | None = None) -> str:
        req_timeout = timeout if timeout is not None else self.DEFAULT_TIMEOUT
        kwargs = {
            "model": self._model_name,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 4096,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
            
        response = self._client.chat.completions.create(timeout=req_timeout, **kwargs)
        return (response.choices[0].message.content or "").strip()

    @property
    def model_name(self) -> str:
        return self._model_name


class FallbackChatProvider(ChatProvider):
    """
    Primary chat provider with automatic fallback (e.g. NVIDIA NIM -> Local Ollama).
    """
    def __init__(self, primary: ChatProvider, fallback: ChatProvider):
        self.primary = primary
        self.fallback = fallback
        self._active_model = primary.model_name

    def answer(self, system_prompt: str, user_prompt: str, json_mode: bool = False, timeout: float | None = None) -> str:
        try:
            print(f"[CHAT_PROVIDER] Attempting primary LLM ({self.primary.model_name})...")
            res = self.primary.answer(system_prompt, user_prompt, json_mode=json_mode, timeout=timeout)
            if res and len(res.strip()) > 0:
                self._active_model = self.primary.model_name
                print(f"[CHAT_PROVIDER] Primary LLM ({self.primary.model_name}) succeeded.")
                return res
            raise ValueError("Empty response from primary LLM")
        except Exception as e:
            print(f"[CHAT_PROVIDER][WARN] Primary LLM ({self.primary.model_name}) failed: {e}. Falling back to local Ollama ({self.fallback.model_name})...")
            res = self.fallback.answer(system_prompt, user_prompt, json_mode=json_mode, timeout=timeout)
            self._active_model = self.fallback.model_name
            print(f"[CHAT_PROVIDER] Fallback LLM ({self.fallback.model_name}) succeeded.")
            return res

    @property
    def model_name(self) -> str:
        return self._active_model


import asyncio
import time
from httpx import Timeout
from app.core.config import get_settings

# Global semaphore to enforce OLLAMA_MAX_CONCURRENCY=1 for local Ollama
_ollama_semaphore = asyncio.Semaphore(1)

class OllamaChatProvider(ChatProvider):
    """
    Chat provider using a local Ollama server.
    Uses the OpenAI-compatible endpoint for robust timeout and streaming support.
    Enforces a concurrency limit of 1 to protect Mac unified memory.
    """

    def __init__(self):
        settings = get_settings()
        self._base_url = (settings.OLLAMA_BASE_URL or "http://host.docker.internal:11434").rstrip("/") + "/v1"
        self._model_name = settings.OLLAMA_MODEL or "gemma3:4b"
        self._timeout = settings.OLLAMA_TIMEOUT or 600.0
        self._connect_timeout = getattr(settings, "OLLAMA_CONNECT_TIMEOUT", 5.0)

        try:
            from openai import OpenAI
        except ImportError:
            raise ImportError("The 'openai' package is required for OllamaChatProvider.")

        import httpx
        timeout = httpx.Timeout(self._timeout, connect=self._connect_timeout)

        self._client = OpenAI(
            base_url=self._base_url,
            api_key="ollama",  # not strictly required, but some clients complain if empty
            timeout=timeout,
            max_retries=1, # Fail fast, we handle retries
        )

    def answer(self, system_prompt: str, user_prompt: str, json_mode: bool = False, timeout: float | None = None) -> str:
        import uuid
        import httpx
        from openai import APITimeoutError, APIConnectionError
        
        request_id = str(uuid.uuid4())[:8]
        req_timeout = timeout if timeout is not None else self._timeout
        
        print(f"[LLM_REQUEST_START] provider=ollama model={self._model_name} request_id={request_id} timeout={req_timeout}s")
        
        start = time.time()
        
        # Enforce concurrency limit = 1. Fast fail if queue is full.
        # Since answer() is sync, we use a simple thread-safe lock with a shorter timeout
        import threading
        if not hasattr(self.__class__, "_sync_lock"):
            self.__class__._sync_lock = threading.Lock()
            
        acquired = self.__class__._sync_lock.acquire(timeout=90.0)
        if not acquired:
            print(f"[LLM_BUSY] provider=ollama model={self._model_name} request_id={request_id} duration={(time.time()-start):.2f}s timeout=90.0s reason=concurrency_lock")
            raise Exception("LLM_BUSY: Ollama is busy processing another request.")
            
        try:
            kwargs = {
                "model": self._model_name,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.1,
                "max_tokens": 4096,
            }
            if json_mode:
                kwargs["response_format"] = {"type": "json_object"}

            max_attempts = 2
            for attempt in range(1, max_attempts + 1):
                attempt_start = time.time()
                try:
                    response = self._client.chat.completions.create(
                        timeout=httpx.Timeout(req_timeout, connect=self._connect_timeout),
                        **kwargs
                    )
                    
                    elapsed = time.time() - start
                    content = (response.choices[0].message.content or "").strip()
                    print(f"[LLM_REQUEST_END] provider=ollama model={self._model_name} request_id={request_id} duration={elapsed:.2f}s status=success tokens={len(content.split())}")
                    return content
                except Exception as e:
                    attempt_elapsed = time.time() - attempt_start
                    is_timeout = isinstance(e, APITimeoutError) or "timeout" in str(e).lower()
                    is_connect_error = isinstance(e, APIConnectionError) or "connect" in str(e).lower()
                    
                    if is_connect_error:
                        print(f"[LLM_UNAVAILABLE] provider=ollama request_id={request_id} error={type(e).__name__} msg={str(e)}")
                        # Invalidate health cache immediately
                        _ollama_health_cache["ts"] = 0
                        # Don't raise immediately, let it retry!

                    if attempt < max_attempts:
                        backoff = 2 ** attempt
                        print(f"[LLM_RETRY] provider=ollama model={self._model_name} request_id={request_id} attempt={attempt} error={type(e).__name__} backoff={backoff}s")
                        time.sleep(backoff)
                    else:
                        elapsed = time.time() - start
                        if is_timeout:
                            print(f"[LLM_TIMEOUT] provider=ollama model={self._model_name} request_id={request_id} duration={elapsed:.2f}s timeout={req_timeout}s error={type(e).__name__}")
                            raise Exception("LLM_TIMEOUT: Request timed out.")
                        elif is_connect_error:
                            print(f"[LLM_UNAVAILABLE] provider=ollama model={self._model_name} request_id={request_id} duration={elapsed:.2f}s status=error error={type(e).__name__}")
                            raise Exception("LLM_UNAVAILABLE: Failed to connect to Ollama.")
                        else:
                            print(f"[LLM_REQUEST_END] provider=ollama model={self._model_name} request_id={request_id} duration={elapsed:.2f}s status=error error={type(e).__name__}")
                            raise e
        finally:
            self.__class__._sync_lock.release()

    @property
    def model_name(self) -> str:
        return self._model_name


# Module-level cache state for Ollama health probe (cleared on process restart)
_ollama_health_cache: dict = {"result": None, "ts": 0.0}


def check_ollama_health(base_url: str | None = None) -> dict:
    """
    Lightweight Ollama readiness probe.
    Returns one of:
      {"status": "ready",            "model": model_name}
      {"status": "model_missing",    "model": model_name}
      {"status": "starting",         "model": model_name}
      {"status": "unavailable",      "error": str}

    Results are cached for 30s to avoid a synchronous HTTP call on every
    Ask Repo request (which would add 3s of latency on failure).
    The cache expires automatically so it re-checks periodically.
    """
    import httpx
    import time
    settings = get_settings()
    url = (base_url or settings.OLLAMA_BASE_URL or "http://host.docker.internal:11434").rstrip("/")
    model = settings.OLLAMA_MODEL or "gemma3:4b"

    # --- Simple in-process TTL cache (10s) ---
    cache = _ollama_health_cache
    now = time.monotonic()
    if cache["result"] is not None and (now - cache["ts"]) < 10.0:
        return cache["result"]

    result: dict
    try:
        resp = httpx.get(f"{url}/api/tags", timeout=3.0)
        if resp.status_code == 200:
            tags = resp.json()
            names = [m.get("name", "") for m in tags.get("models", [])]
            base_model = model.split(":")[0]
            if any(model in n or base_model == n.split(":")[0] for n in names):
                result = {"status": "ready", "model": model}
            else:
                result = {"status": "model_missing", "model": model}
        else:
            result = {"status": "starting", "model": model}
    except Exception as e:
        result = {"status": "unavailable", "error": str(e)}

    # Do not cache failures aggressively
    cache["result"] = result
    cache["ts"] = now if result["status"] == "ready" else now - 5.0 # Check again in 5s
    return result



_embedding_provider_cache: dict = {"provider": None, "type": None}

def get_embedding_provider() -> EmbeddingProvider:
    settings = get_settings()
    provider_type = settings.EMBEDDING_PROVIDER.lower().strip()
    cache_key = "gemini" if (provider_type == "gemini" and settings.ENABLE_GEMINI) else "local"

    if _embedding_provider_cache["provider"] is not None and _embedding_provider_cache["type"] == cache_key:
        return _embedding_provider_cache["provider"]

    # Priority 1: Gemini (if enabled and key present)
    if cache_key == "gemini":
        try:
            provider = GeminiEmbeddingProvider()
            _embedding_provider_cache["provider"] = provider
            _embedding_provider_cache["type"] = cache_key
            return provider
        except Exception as e:
            print(f"[WARN] Failed to init GeminiEmbeddingProvider, falling back to SentenceTransformer: {e}")

    # Priority 2: SentenceTransformer (Local High-Quality)
    try:
        provider = SentenceTransformerEmbeddingProvider()
        _embedding_provider_cache["provider"] = provider
        _embedding_provider_cache["type"] = cache_key
        return provider
    except Exception as e:
        print(f"[ERROR] sentence-transformers failed to load. Embeddings are completely broken: {e}")
        raise e

_chat_provider_cache: dict = {"provider": None, "type": None}

def get_chat_provider() -> ChatProvider | None:
    settings = get_settings()

    provider = settings.LLM_PROVIDER.lower().strip()
    
    # Return cached provider if it matches the current configuration
    if _chat_provider_cache["provider"] is not None and _chat_provider_cache["type"] == provider:
        return _chat_provider_cache["provider"]

    print(f"[ASK_REPO] LLM_PROVIDER={provider!r}")

    # ── NVIDIA NIM with local Ollama fallback ────────────────────────────────
    if provider in ("nvidia", "ollama"):
        nvidia_provider = None
        ollama_provider = None

        api_key = settings.NVIDIA_API_KEY or ""
        if api_key and len(api_key) >= 20:
            try:
                nvidia_provider = NvidiaLlamaChatProvider(api_key=api_key)
                print(f"[ASK_REPO] NvidiaLlamaChatProvider initialized OK — model={nvidia_provider.model_name!r}")
            except Exception as e:
                print(f"[ASK_REPO][WARN] Failed to init NvidiaLlamaChatProvider: {e}")

        # Check local Ollama
        base_url = settings.OLLAMA_BASE_URL or "http://host.docker.internal:11434"
        model = settings.OLLAMA_MODEL or "gemma3:4b"
        try:
            health = check_ollama_health(base_url)
            if health.get("status") in ("ready", "running", "ok") or health.get("reachable"):
                ollama_provider = OllamaChatProvider()
                print(f"[ASK_REPO] OllamaChatProvider initialized OK — model={ollama_provider.model_name!r}")
        except Exception as e:
            print(f"[ASK_REPO][WARN] Failed to init OllamaChatProvider: {e}")

        # If user wants NVIDIA first with Ollama fallback
        if nvidia_provider and ollama_provider:
            provider_obj = FallbackChatProvider(primary=nvidia_provider, fallback=ollama_provider)
            _chat_provider_cache["provider"] = provider_obj
            _chat_provider_cache["type"] = provider
            return provider_obj

        if nvidia_provider:
            _chat_provider_cache["provider"] = nvidia_provider
            _chat_provider_cache["type"] = provider
            return nvidia_provider

        if ollama_provider:
            _chat_provider_cache["provider"] = ollama_provider
            _chat_provider_cache["type"] = provider
            return ollama_provider

        return None

    # ── Gemini ────────────────────────────────────────────────────────────────
    if provider == "gemini":
        if not settings.ENABLE_GEMINI:
            print("[ASK_REPO] Gemini DISABLED — ENABLE_GEMINI=false. Using deterministic fallback.")
            return None

        api_key = settings.GEMINI_API_KEY or ""
        key_preview = api_key[:8] + "..." if len(api_key) >= 8 else "(empty)"
        print(f"[ASK_REPO] GEMINI_API_KEY present: {'yes' if api_key else 'no'} — preview: {key_preview}")

        if not api_key or api_key.startswith("AIzaSyC...") or len(api_key) < 20:
            print("[ASK_REPO] GEMINI_API_KEY is missing or placeholder. Using deterministic fallback.")
            return None

        print(f"[ASK_REPO] Initializing GeminiChatProvider with model={settings.GEMINI_CHAT_MODEL!r}")
        try:
            provider_obj = GeminiChatProvider()
            print(f"[ASK_REPO] GeminiChatProvider initialized OK — model={provider_obj.model_name!r}")
            _chat_provider_cache["provider"] = provider_obj
            _chat_provider_cache["type"] = "gemini"
            return provider_obj
        except Exception as e:
            print(f"[ASK_REPO][ERROR] Failed to init GeminiChatProvider: {e}")
            return None

    print(f"[ASK_REPO] No chat provider matched for LLM_PROVIDER={provider!r}. Using deterministic fallback.")
    return None
