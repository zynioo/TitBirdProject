import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

_INSECURE_PLACEHOLDERS = {
    "",
    "CHANGE_ME_GENERATE_RANDOM_SECRET_KEY",
    "tajny_klucz_jwt_zmien_w_produkcji_titbird_secret_2026",
    "titbird-super-secret-key-for-development-only-2026",
}

_raw_secret = os.getenv("SECRET_KEY", "").strip()
if _raw_secret in _INSECURE_PLACEHOLDERS or len(_raw_secret) < 32:
    # Brak statycznego klucza w kodzie zrodlowym — generujemy losowy klucz kryptograficzny dla procesu
    SECRET_KEY = secrets.token_urlsafe(64)
else:
    SECRET_KEY = _raw_secret

ALGORITHM = os.getenv("ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "60"))
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()

_raw_origins = os.getenv(
    "ALLOWED_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173"
)
ALLOWED_ORIGINS = [origin.strip() for origin in _raw_origins.split(",") if origin.strip()]

# Bezpieczne rozwiazanie sciezki do bazy SQLite
db_file = (BASE_DIR / "titbird.db").resolve()
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL or "./titbird.db" in DATABASE_URL:
    DATABASE_URL = f"sqlite:///{db_file.as_posix()}"

LOG_DIR = BASE_DIR / "logs"
