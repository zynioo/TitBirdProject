from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import ALLOWED_ORIGINS, ENVIRONMENT
from app.database import engine, Base
from app.routers import tickets, auth
from app.security_logger import log_security_event

# Tworzenie tabel bazy danych
Base.metadata.create_all(bind=engine)


def ensure_sqlite_columns():
    """Bezpieczne uzupełnienie brakujących kolumn w istniejącej bazie SQLite."""
    if not str(engine.url).startswith("sqlite"):
        return
    with engine.begin() as conn:
        cols = [row[1] for row in conn.execute(text("PRAGMA table_info(tickets)")).fetchall()]
        if "owner_id" not in cols:
            conn.execute(text("ALTER TABLE tickets ADD COLUMN owner_id INTEGER REFERENCES users(id)"))
        if "closed_at" not in cols:
            conn.execute(text("ALTER TABLE tickets ADD COLUMN closed_at DATETIME"))


ensure_sqlite_columns()

app = FastAPI(
    title="TitBird API",
    description="System zgłaszania usterek w pracowniach komputerowych z autoryzacją JWT, RBAC, ochroną IDOR i rate limitingiem",
    version="0.4.0",
    docs_url=None if ENVIRONMENT == "production" else "/docs",
    redoc_url=None if ENVIRONMENT == "production" else "/redoc",
)

# Ścisła konfiguracja CORS (tylko zaufane źródła frontendu)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    """Dodaje nagłówki bezpieczeństwa HTTP do każdej odpowiedzi API."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    response.headers["X-XSS-Protection"] = "0"
    if request.url.path.startswith("/api/auth"):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """
    Zwraca czytelne komunikaty błędów walidacji bez ujawniania surowych danych wejściowych
    (np. haseł) ani wewnętrznych odnośników schematów.
    """
    sanitized_errors = [
        {
            "loc": [str(part) for part in err.get("loc", []) if part != "body"],
            "msg": str(err.get("msg", "Nieprawidłowa wartość pola.")),
        }
        for err in exc.errors()
    ]
    client_ip = request.client.host if request.client else "unknown"
    log_security_event(
        "VALIDATION_ERROR",
        client_ip=client_ip,
        detail=f"path={request.url.path} fields={[e['loc'] for e in sanitized_errors]}",
        level="INFO",
    )
    return JSONResponse(
        status_code=422,
        content={"detail": sanitized_errors},
    )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    """Obsługa błędów HTTP (np. 404 Nie znaleziono, 405 Niedozwolona metoda) bez wycieku szczegółów."""
    detail = exc.detail
    if exc.status_code == status.HTTP_404_NOT_FOUND and detail == "Not Found":
        detail = "Żądany zasób lub punkt końcowy API nie istnieje."
    elif exc.status_code == status.HTTP_405_METHOD_NOT_ALLOWED and detail == "Method Not Allowed":
        detail = "Metoda HTTP jest niedozwolona dla tego adresu."

    headers = getattr(exc, "headers", None)
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": detail},
        headers=headers,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """
    Przechwytuje nieoczekiwane wyjątki serwera, rejestruje bezpieczny log
    i zwraca ogólny komunikat błędu bez stosu wywołań (stack trace).
    """
    client_ip = request.client.host if request.client else "unknown"
    log_security_event(
        "UNHANDLED_SERVER_ERROR",
        client_ip=client_ip,
        detail=f"path={request.url.path} error_type={type(exc).__name__}",
        level="ERROR",
    )
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Wystąpił wewnętrzny błąd serwera. Spróbuj ponownie później."},
    )


# Rejestracja routerów
app.include_router(auth.router)
app.include_router(tickets.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": "TitBird API", "version": "0.4.0"}
