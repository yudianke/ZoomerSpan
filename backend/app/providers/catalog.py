"""What can be configured: presets, provider fields and their environment variable names.

Each provider field is backed by one environment variable (the contract with the LLM, embedding
and image modules, which read `os.environ` at call time). Precedence for every field:
real environment > data/settings.json > preset default.
"""
from dataclasses import dataclass

PRESETS = ("cloud", "gateway", "local", "demo")
PROVIDERS = ("llm", "embedding", "image", "ocr")

# Local defaults. Models were checked against the Ollama library (ollama.com/library).
LOCAL_LLM_BASE_URL = "http://localhost:11434/v1"
LOCAL_LLM_MODEL = "qwen3:8b"
LOCAL_EMBEDDING_MODEL = "qwen3-embedding:0.6b"
LOCAL_COMFYUI_URL = "http://127.0.0.1:8188"


@dataclass(frozen=True)
class Field:
    provider: str  # llm | embedding | image
    key: str  # JSON key inside the provider object of settings.json / the API
    env: str
    label: str
    secret: bool = False
    choices: tuple[str, ...] = ()
    url: bool = False
    number: str = ""  # "int" | "float": validated as a positive number
    hint: str = ""


FIELDS: tuple[Field, ...] = (
    Field("llm", "base_url", "LLM_BASE_URL", "Base URL", url=True,
          hint="Any OpenAI-compatible endpoint: Ollama, LM Studio, llama.cpp server, vLLM, a gateway."),
    Field("llm", "api_key", "LLM_API_KEY", "API key", secret=True),
    Field("llm", "model", "LLM_TEXT_MODEL", "Model"),
    Field("llm", "api_style", "LLM_API_STYLE", "API style", choices=("responses", "chat"),
          hint="responses = OpenAI Responses API; chat = /chat/completions (what most local servers speak)."),
    Field("llm", "response_format", "LLM_RESPONSE_FORMAT", "Structured output", choices=("json_schema", "json_object"),
          hint="json_object for servers that reject json_schema (the schema is then spelled out in the prompt)."),
    Field("embedding", "base_url", "EMBEDDING_BASE_URL", "Base URL", url=True,
          hint="Leave empty for keyword-only (BM25) search."),
    Field("embedding", "api_key", "EMBEDDING_API_KEY", "API key", secret=True),
    Field("embedding", "model", "EMBEDDING_MODEL", "Model"),
    Field("image", "provider", "IMAGE_PROVIDER", "Provider", choices=("openai", "comfyui"),
          hint="openai = images endpoint of the LLM base URL and key; comfyui = a ComfyUI server."),
    Field("image", "model", "OPENAI_IMAGE_MODEL", "Image model (openai)"),
    Field("image", "comfyui_url", "COMFYUI_URL", "ComfyUI URL", url=True),
    Field("ocr", "provider", "OCR_PROVIDER", "Engine", choices=("off", "tesseract", "llm"),
          hint="Reads scanned or garbled-font PDF pages. tesseract: local binary, fast, accurate boxes. "
               "llm: a vision model on the LLM endpoint (text is good, vertical positions are off by about 30%)."),
    Field("ocr", "model", "OCR_MODEL", "Vision model (llm engine)"),
    Field("ocr", "lang", "OCR_LANG", "Tesseract languages", hint="For example eng or eng+chi_sim; each needs its language pack installed."),
    Field("ocr", "max_pages", "OCR_MAX_PAGES", "Max pages per document", number="int"),
    Field("ocr", "dpi", "OCR_DPI", "Render DPI", number="int"),
    Field("ocr", "timeout_seconds", "OCR_TIMEOUT_SECONDS", "Timeout per page (s)", number="float"),
    Field("ocr", "workers", "OCR_WORKERS", "Parallel workers", number="int"),
    Field("ocr", "min_text_quality", "OCR_MIN_TEXT_QUALITY", "Re-read pages scoring below (0-1)", number="float"),
)
BY_ENV = {f.env: f for f in FIELDS}
BY_KEY = {(f.provider, f.key): f for f in FIELDS}

# Derived switches that are not user-facing fields.
APP_MODE_ENV = "APP_MODE"
PRESET_ENV = "PROVIDER_PRESET"

# Older names that the text agents still accept (LLM_* wins). A real-environment value is honoured as a fallback.
LEGACY = {"LLM_BASE_URL": "OPENAI_BASE_URL", "LLM_API_KEY": "OPENAI_API_KEY", "LLM_TEXT_MODEL": "OPENAI_TEXT_MODEL"}
# Read by the image module and the OpenAI SDK, which only know OPENAI_*: filled from the LLM endpoint and key.
IMAGE_ENDPOINT = {"OPENAI_BASE_URL": "LLM_BASE_URL", "OPENAI_API_KEY": "LLM_API_KEY"}

PRESET_DEFAULTS: dict[str, dict[str, str]] = {
    "cloud": {
        "LLM_BASE_URL": "https://api.openai.com/v1", "LLM_API_STYLE": "responses",
        "LLM_TEXT_MODEL": "gpt-6.2-sol", "IMAGE_PROVIDER": "openai", "OPENAI_IMAGE_MODEL": "gpt-image-2",
        "EMBEDDING_MODEL": "text-embedding-3-small",
    },
    # An OpenAI-compatible hosted gateway: the user supplies base URL, key and model names.
    "gateway": {
        "LLM_API_STYLE": "chat", "LLM_TEXT_MODEL": "gpt-6.2-sol", "IMAGE_PROVIDER": "openai",
        "OPENAI_IMAGE_MODEL": "gpt-image-2", "EMBEDDING_MODEL": "text-embedding-3-small",
    },
    # Everything on the user's machine. Embedding stays empty (BM25) until a base URL is set.
    "local": {
        "LLM_BASE_URL": LOCAL_LLM_BASE_URL, "LLM_API_KEY": "local", "LLM_API_STYLE": "chat",
        "LLM_TEXT_MODEL": LOCAL_LLM_MODEL, "IMAGE_PROVIDER": "comfyui", "COMFYUI_URL": LOCAL_COMFYUI_URL,
        "EMBEDDING_MODEL": LOCAL_EMBEDDING_MODEL,
        "OCR_PROVIDER": "tesseract", "OCR_LANG": "eng",  # runs on this machine, fast, accurate boxes
    },
    "demo": {},
}
# Cloud and gateway share one endpoint and key for LLM, embeddings and images unless overridden.
INHERIT_EMBEDDING = {"cloud", "gateway"}
INHERITED = {"EMBEDDING_BASE_URL": "LLM_BASE_URL", "EMBEDDING_API_KEY": "LLM_API_KEY"}

PRESET_INFO = {
    "cloud": "OpenAI: text, embeddings and images with one API key.",
    "gateway": "Your own OpenAI-compatible gateway: set base URL, key and model names.",
    "local": "Everything on your machine: Ollama / LM Studio / llama.cpp / vLLM, ComfyUI, BM25 or local embeddings.",
    "demo": "No models and no keys: fixed sample story, placeholder art.",
}
