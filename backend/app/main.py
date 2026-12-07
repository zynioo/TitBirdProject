from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.database import engine, Base
from app.routers import tickets, auth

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
    description="System zgłaszania usterek w pracowniach komputerowych z autoryzacją JWT, RBAC, komentowaniem i zamykaniem zgłoszeń",
    version="0.3.0"
)

# Konfiguracja CORS (umożliwia połączenie z frontendu React)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Rejestracja routerów
app.include_router(auth.router)
app.include_router(tickets.router)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "app": "TitBird API", "version": "0.3.0"}
