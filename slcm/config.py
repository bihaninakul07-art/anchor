import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# On Vercel serverless, only /tmp is writable.
IS_VERCEL = bool(os.getenv("VERCEL") or os.getenv("VERCEL_ENV"))
_DEFAULT_DATA = "/tmp/anchor" if IS_VERCEL else "data"

DATA_DIR = Path(os.getenv("SLCM_DATA_DIR", _DEFAULT_DATA))
CHROMA_DIR = DATA_DIR / "chroma"
PROGRESS_FILE = DATA_DIR / "progress.json"
try:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass

# LLM routing: Groq primary + NIM / Gemini fallback
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").lower()
GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
GROQ_FAST_MODEL = os.getenv("GROQ_FAST_MODEL", "openai/gpt-oss-20b")
GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "qwen/qwen3.8-27b")
GROQ_BASE_URL = os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1")

NIM_MODEL = os.getenv("NIM_MODEL", "deepseek-ai/deepseek-v4.1-flash")
NIM_VISION_MODEL = os.getenv("NIM_VISION_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b")
NIM_BASE_URL = os.getenv("NIM_BASE_URL", "https://integrate.api.nvidia.com/v1")

GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_BASE_URL = os.getenv(
    "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
)

# Prompt token threshold above which Groq Free (8K TPM) routes to fallback if configured
GROQ_SAFE_INPUT_TOKENS = int(os.getenv("GROQ_SAFE_INPUT_TOKENS", "5200"))

# Vector DB: "pinecone" (recommended for Vercel/Render) or "chroma" (local/offline)
VECTOR_BACKEND = os.getenv(
    "VECTOR_BACKEND",
    "pinecone" if os.getenv("PINECONE_API_KEY") else "chroma",
).lower()
PINECONE_INDEX = os.getenv("PINECONE_INDEX", "anchor")
PINECONE_EMBED_MODEL = os.getenv("PINECONE_EMBED_MODEL", "llama-text-embed-v2")
EMBEDDINGS = os.getenv("EMBEDDINGS", "hash" if IS_VERCEL else "default").lower()

# Chunking & retrieval
CHUNK_SIZE = 900
CHUNK_OVERLAP = 150
TOP_K = 6
MAX_DISTANCE = float(os.getenv("SLCM_MAX_DISTANCE", "1.35"))
MIN_SIMILARITY = float(os.getenv("SLCM_MIN_SIMILARITY", "0.22"))

# Quotas & cleanup
MAX_FILES_PER_SESSION = int(os.getenv("SLCM_MAX_FILES", "5"))
MAX_CHUNKS_PER_SESSION = int(os.getenv("SLCM_MAX_CHUNKS", "300"))
MAX_OCR_PAGES_PER_FILE = int(os.getenv("SLCM_MAX_OCR_PAGES", "15"))
SESSION_TTL_HOURS = int(os.getenv("SLCM_SESSION_TTL_HOURS", "48"))
