import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

class Config:
    BASE_DIR = Path(__file__).resolve().parent
    INDEX_DIR = Path(os.getenv("INDEX_DIR", str(BASE_DIR / "indexes"))).resolve()
    MAX_QUESTION_LENGTH = int(os.getenv("MAX_QUESTION_LENGTH", "2000"))
    MAX_CONTENT_LENGTH = 16 * 1024
    REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "35"))
    MAX_CONTEXT_CHARACTERS = 16000
    SEARCH_RATE_LIMIT = int(os.getenv("SEARCH_RATE_LIMIT", "20"))
    SEARCH_RATE_WINDOW_SECONDS = 60
    TRUST_PROXY = os.getenv("TRUST_PROXY", "false").lower() == "true"
    # API Configuration
    MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "default_mistral_key")
    OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "default_openrouter_key")
    GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "default_gemini_key")
    GROQ_API_KEY = os.getenv("GROQ_API_KEY", "default_groq_key")
    
    # Vector Database Configuration
    QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
    QDRANT_API_KEY = os.getenv("QDRANT_API_KEY", None)
    QDRANT_COLLECTION_NAME = "hindu_texts"
    
    # Text Processing Configuration
    CHUNK_SIZE = 400  # Unicode characters
    CHUNK_OVERLAP = 100  # Unicode characters
    SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.65"))
    
    # Model Configuration
    EMBEDDING_PROVIDER = os.getenv("EMBEDDING_PROVIDER", "mistral").strip().lower()
    EMBEDDING_MODEL = {
        "mistral": "mistral-embed",
        "gemini": "gemini-embedding-001",
        "local": "intfloat/multilingual-e5-small",
    }.get(EMBEDDING_PROVIDER, "")
    EMBEDDING_DIMENSION = 384 if EMBEDDING_PROVIDER == "local" else 1024
    LOCAL_MODEL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
    LOCAL_MODEL_FILE = "onnx/model_qint8_avx512_vnni.onnx"
    LOCAL_MODEL_DIR = BASE_DIR / "models" / "multilingual-e5-small"
    LLM_MODEL = "mistralai/mixtral-8x7b-instruct"  # OpenRouter fallback model
    GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")  # answer-generation fallback
    GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")  # primary answer-generation model
    
    # Data Files
    DATA_DIR = BASE_DIR / "attached_assets"
    
    @classmethod
    def get_data_files(cls):
        from services.sources import SOURCE_CATALOG
        return {source: info["filename"] for source, info in SOURCE_CATALOG.items()}
