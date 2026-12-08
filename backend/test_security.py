import uuid
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.auth import hash_password, verify_password, clear_revoked_tokens
from app.database import SessionLocal
from app.models import User, Ticket
from app.rate_limit import login_user_limiter, login_ip_limiter, register_ip_limiter
from app.security_logger import LOG_FILE
from seed import seed_data

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_security_state():
    """Zapewnia powtarzalność testów i gwarantuje istnienie kont testowych."""
    seed_data()
    login_user_limiter.clear_all()
    login_ip_limiter.clear_all()
    register_ip_limiter.clear_all()
    clear_revoked_tokens()
    yield


def _login(username: str, password: str) -> str:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    return res.json()["access_token"]


def test_password_hashing_bcrypt():
    """Weryfikacja haszowania bcrypt z solą."""
    raw_pass = "MojeSuperTajneHaslo123!"
    hashed = hash_password(raw_pass)

    assert hashed != raw_pass
    assert hashed.startswith("$2b$") or hashed.startswith("$2a$")
    assert verify_password(raw_pass, hashed) is True
    assert verify_password("ZleHaslo123", hashed) is False


def test_unauthenticated_access_blocked():
    """Wymóg logowania: niezalogowany użytkownik nie ma dostępu do API (401 Unauthorized)."""
    res = client.get("/api/tickets")
    assert res.status_code == 401
    assert "Wymagane jest uwierzytelnienie" in res.json()["detail"]


def test_registration_privilege_escalation_blocked():
    """
    Ochrona przed eskalacją uprawnień przy rejestracji.
    Próba rejestracji z role='admin' musi zostać odrzucona kodem 403 Forbidden.
    """
    unique_user = f"esc_{uuid.uuid4().hex[:8]}"
    res = client.post("/api/auth/register", json={
        "username": unique_user,
        "password": "StrongPassword123",
        "role": "admin",
    })
    assert res.status_code == 403

    # Upewnienie się, że użytkownik nie został utworzony w bazie
    db = SessionLocal()
    try:
        assert db.query(User).filter(User.username == unique_user).first() is None
    finally:
        db.close()


def test_auth_registration_validation_and_login():
    """Rejestracja ucznia, walidacja siły hasła, blokada duplikatów i logowanie."""
    # Słabe hasło (brak cyfry / za krótkie) -> 422 bez ujawniania hasła w odpowiedzi
    weak_pw = "abc"
    weak_res = client.post("/api/auth/register", json={
        "username": f"weak_{uuid.uuid4().hex[:6]}",
        "password": weak_pw,
    })
    assert weak_res.status_code == 422
    assert weak_pw not in weak_res.text

    # Niedozwolone znaki w loginie -> 422
    bad_user_res = client.post("/api/auth/register", json={
        "username": "<script>xss</script>",
        "password": "StrongPassword123",
    })
    assert bad_user_res.status_code == 422

    # Poprawna rejestracja ucznia
    username = f"student_{uuid.uuid4().hex[:8]}"
    password = "TestPassword123!"
    reg_res = client.post("/api/auth/register", json={
        "username": username,
        "password": password,
    })
    assert reg_res.status_code == 201
    data = reg_res.json()
    assert "access_token" in data
    assert data["user"]["username"] == username
    assert data["user"]["role"] == "student"

    # Próba ponownej rejestracji tego samego loginu (blokada duplikatów)
    dup_res = client.post("/api/auth/register", json={
        "username": username,
        "password": password,
    })
    assert dup_res.status_code == 400

    # Logowanie z poprawnym hasłem
    login_res = client.post("/api/auth/login", json={
        "username": username,
        "password": password,
    })
    assert login_res.status_code == 200
    assert "access_token" in login_res.json()


def test_logout_revokes_jwt_token():
    """Wylogowanie musi unieważnić token JWT po stronie serwera (401 przy ponownym użyciu)."""
    token = _login("uczen1", "HasloUcznia123!")
    headers = {"Authorization": f"Bearer {token}"}

    # Token działa przed wylogowaniem
    ok_res = client.get("/api/auth/me", headers=headers)
    assert ok_res.status_code == 200

    # Wylogowanie
    logout_res = client.post("/api/auth/logout", headers=headers)
    assert logout_res.status_code == 200

    # Ten sam token zostaje odrzucony po wylogowaniu
    after_res = client.get("/api/auth/me", headers=headers)
    assert after_res.status_code == 401


def test_login_rate_limiting_bruteforce():
    """
    Ochrona przed atakami brute-force: po 5 nieudanych próbach logowania
    kolejna próba zostaje zablokowana kodem 429 Too Many Requests.
    """
    for _ in range(5):
        res = client.post("/api/auth/login", json={
            "username": "uczen1",
            "password": "ZleHasloTestowe123!",
        })
        assert res.status_code == 401

    blocked = client.post("/api/auth/login", json={
        "username": "uczen1",
        "password": "HasloUcznia123!",
    })
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_server_validation_pydantic():
    """Ścisła walidacja serwerowa Pydantic - odrzucenie błędnych danych (422)."""
    token = _login("uczen1", "HasloUcznia123!")
    headers = {"Authorization": f"Bearer {token}"}

    # Błędny numer stanowiska (999 > 32)
    bad_ws = client.post("/api/tickets", headers=headers, json={
        "room": "Sala 204",
        "workstation_number": 999,
        "category": "Monitor",
        "description": "Poprawny opis usterki sprzętu",
    })
    assert bad_ws.status_code == 422

    # Wartość logiczna jako numer stanowiska
    bool_ws = client.post("/api/tickets", headers=headers, json={
        "room": "Sala 204",
        "workstation_number": True,
        "category": "Monitor",
        "description": "Poprawny opis usterki sprzętu",
    })
    assert bool_ws.status_code == 422

    # Opis ze samych spacji
    blank_desc = client.post("/api/tickets", headers=headers, json={
        "room": "Sala 204",
        "workstation_number": 10,
        "category": "Monitor",
        "description": "          ",
    })
    assert blank_desc.status_code == 422

    # Nieistniejąca sala / kategoria
    bad_room = client.post("/api/tickets", headers=headers, json={
        "room": "Sala 999",
        "workstation_number": 10,
        "category": "Monitor",
        "description": "Poprawny opis usterki sprzętu",
    })
    assert bad_room.status_code == 422

    bad_cat = client.post("/api/tickets", headers=headers, json={
        "room": "Sala 204",
        "workstation_number": 10,
        "category": "NieznanaKategoria",
        "description": "Poprawny opis usterki sprzętu",
    })
    assert bad_cat.status_code == 422

    # Nieprawidłowe ID w ścieżce
    bad_id = client.patch("/api/tickets/0/close", headers=headers)
    assert bad_id.status_code == 422


def test_sql_injection_protection():
    """Ochrona przed SQL Injection w logowaniu oraz parametrach zapytań."""
    sqli_login = client.post("/api/auth/login", json={
        "username": "' OR '1'='1",
        "password": "' OR '1'='1",
    })
    assert sqli_login.status_code == 401

    token = _login("uczen1", "HasloUcznia123!")
    headers = {"Authorization": f"Bearer {token}"}

    # Próba wstrzyknięcia SQL w parametrze ?room=
    sqli_filter = client.get("/api/tickets?room=' OR 1=1 --", headers=headers)
    assert sqli_filter.status_code == 200
    assert sqli_filter.json() == []


def test_idor_protection():
    """
    Test bezpieczeństwa IDOR (Insecure Direct Object Reference).
    Uczeń 2 próbuje zmienić, skomentować, zamknąć lub usunąć zgłoszenie Ucznia 1.
    Oczekiwany wynik: 403 Forbidden.
    """
    token_u1 = _login("uczen1", "HasloUcznia123!")
    t_res = client.post("/api/tickets", headers={"Authorization": f"Bearer {token_u1}"}, json={
        "room": "Sala 204",
        "workstation_number": 15,
        "category": "Okablowanie",
        "description": "Zgłoszenie testowe IDOR do weryfikacji uprawnień",
    })
    assert t_res.status_code == 201
    ticket_id = t_res.json()["id"]

    token_u2 = _login("uczen2", "HasloUcznia123!")
    headers_u2 = {"Authorization": f"Bearer {token_u2}"}

    assert client.patch(
        f"/api/tickets/{ticket_id}/status",
        headers=headers_u2,
        json={"status": "cancelled"},
    ).status_code == 403

    assert client.patch(
        f"/api/tickets/{ticket_id}/close",
        headers=headers_u2,
    ).status_code == 403

    assert client.post(
        f"/api/tickets/{ticket_id}/comments",
        headers=headers_u2,
        json={"content": "Próba nieuprawnionego komentarza"},
    ).status_code == 403

    assert client.delete(
        f"/api/tickets/{ticket_id}",
        headers=headers_u2,
    ).status_code == 403


def test_rbac_admin_protection_and_closed_comment_rule():
    """
    Test kontroli dostępu opartej na rolach (RBAC) oraz reguły blokady komentarza
    po zamknięciu zgłoszenia.
    """
    token_u1 = _login("uczen1", "HasloUcznia123!")
    ticket = client.post("/api/tickets", headers={"Authorization": f"Bearer {token_u1}"}, json={
        "room": "Sala 101",
        "workstation_number": 8,
        "category": "PC/Stacja",
        "description": "Zgłoszenie do testu ról RBAC i zamknięcia",
    }).json()

    # Uczeń próbuje oznaczyć status jako "resolved" -> 403
    student_try = client.patch(
        f"/api/tickets/{ticket['id']}/status",
        headers={"Authorization": f"Bearer {token_u1}"},
        json={"status": "resolved"},
    )
    assert student_try.status_code == 403

    # Nauczyciel (admin) oznacza jako "resolved" -> 200
    token_admin = _login("nauczyciel", "AdminNauczyciel123!")
    admin_try = client.patch(
        f"/api/tickets/{ticket['id']}/status",
        headers={"Authorization": f"Bearer {token_admin}"},
        json={"status": "resolved", "priority": "high"},
    )
    assert admin_try.status_code == 200
    assert admin_try.json()["status"] == "resolved"
    assert admin_try.json()["priority"] == "high"

    # Zamknięcie zgłoszenia -> 200, a następnie próba dodania komentarza -> 400
    close_res = client.patch(
        f"/api/tickets/{ticket['id']}/close",
        headers={"Authorization": f"Bearer {token_admin}"},
    )
    assert close_res.status_code == 200
    assert close_res.json()["status"] == "closed"

    comment_closed = client.post(
        f"/api/tickets/{ticket['id']}/comments",
        headers={"Authorization": f"Bearer {token_admin}"},
        json={"content": "Komentarz po zamknięciu powinien być odrzucony"},
    )
    assert comment_closed.status_code == 400


def test_security_headers_and_error_handling():
    """Weryfikacja nagłówków HTTP, obsługi 404/405 oraz czystych logów bezpieczeństwa."""
    res_health = client.get("/api/health")
    assert res_health.status_code == 200
    assert res_health.headers.get("X-Content-Type-Options") == "nosniff"
    assert res_health.headers.get("X-Frame-Options") == "DENY"
    assert res_health.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"

    # Nieistniejący punkt końcowy API -> czytelny 404
    not_found = client.get("/api/nieistniejacy-adres")
    assert not_found.status_code == 404
    assert "nie istnieje" in not_found.json()["detail"].lower()

    # Niedozwolona metoda HTTP -> czytelny 405
    method_not_allowed = client.put("/api/health")
    assert method_not_allowed.status_code == 405

    # Sprawdzenie, że log bezpieczeństwa istnieje i nie zawiera jawnego hasła testowego
    assert LOG_FILE.exists()
    log_text = LOG_FILE.read_text(encoding="utf-8")
    assert "HasloUcznia123!" not in log_text
    assert "AdminNauczyciel123!" not in log_text


def test_database_plain_passwords_check():
    """Weryfikacja bazy danych: upewnienie się, że w bazie nie ma żadnych haseł w jawnym tekście."""
    db = SessionLocal()
    try:
        users = db.query(User).all()
        assert len(users) >= 3
        for u in users:
            assert u.hashed_password != "HasloUcznia123!"
            assert u.hashed_password != "AdminNauczyciel123!"
            assert u.hashed_password.startswith("$2b$")
    finally:
        db.close()
