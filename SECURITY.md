# Analiza i dokumentacja bezpieczeństwa aplikacji TitBird

**Projekt:** TitBird – System zgłaszania usterek w pracowniach komputerowych  
**Klasa:** 5 | **Data aktualizacji:** 8 grudnia 2026 r.  
**Dokumentacja główna:** [README.md](./README.md)

---

## 1. Analiza obszarów bezpieczeństwa (Zakres A–E)

W ramach audytu bezpieczeństwa przeanalizowano wszystkie pięć obszarów wymaganych w specyfikacji projektu oraz usunięto wykryte podatności.

### A. Walidacja danych
* **Walidacja po stronie serwera (niezależna od frontendu):** Wszystkie dane wejściowe są weryfikowane rygorystycznymi schematami **Pydantic v2** w [backend/app/schemas.py](./backend/app/schemas.py) oraz walidacją parametrów ścieżki (`Path(..., ge=1)`) i zapytania w [backend/app/routers/tickets.py](./backend/app/routers/tickets.py).
* **Sprawdzanie typu, formatu, zakresu i długości:**
  * Login (`username`): 3–30 znaków, wyłącznie znaki pasujące do wzorca `^[a-zA-Z0-9_.-]{3,30}$`, odrzucanie znaków sterujących i bajtów zerowych (`\x00`).
  * Hasło (`password`): minimum 8 znaków (maks. 100), wymóg obecności co najmniej jednej litery oraz jednej cyfry, odrzucanie haseł z samych białych znaków.
  * Sala (`room`): biała lista dozwolonych pracowni (`Sala 101`, `Sala 102`, `Sala 204`, `Sala 205`, `Sala 308`).
  * Numer stanowiska (`workstation_number`): liczba całkowita z przedziału `1–32` (z jawnym odrzucaniem wartości logicznych `bool`).
  * Kategoria (`category`): biała lista zdefiniowanych kategorii sprzętu.
  * Opis usterki (`description`) i komentarz (`content`): przycinanie białych znaków (`strip()`), wymóg niepustej treści (`5–2000` znaków dla opisu, `2–1000` dla komentarza).
* **Walidacja po stronie klienta:** Formularze w [AuthView.jsx](./frontend/src/components/AuthView.jsx), [TicketForm.jsx](./frontend/src/components/TicketForm.jsx) oraz [TicketItem.jsx](./frontend/src/components/TicketItem.jsx) wykonują wstępną walidację przed wysłaniem żądania do API.

### B. Uwierzytelnianie i autoryzacja
* **Bezpieczne przechowywanie haseł:** Hasła są haszowane algorytmem **bcrypt** z 12 rundami losowo generowanej soli (`bcrypt.gensalt(rounds=12)`) w [backend/app/auth.py](./backend/app/auth.py). W bazie danych nie występuje żadne hasło w postaci jawnej. Podczas logowania na nieistniejący login wykonywane jest równoczasowe sprawdzenie dummy hash (`verify_dummy_password`), co utrudnia enumerację użytkowników (timing attack).
* **Zabezpieczenie zasobów i kontrola ról (RBAC):** Dostęp do wszystkich operacji na zgłoszeniach i komentarzach wymaga ważnego tokenu **JWT** (`HS256`, ważność 60 minut) przekazywanego w nagłówku `Authorization: Bearer <token>`. Zależności `get_current_user` i `require_admin` egzekwują uprawnienia po stronie serwera.
* **Naprawiona podatność eskalacji uprawnień przy rejestracji:** Wcześniejsza wersja umożliwiała przekazanie pola `role: "admin"` podczas publicznej rejestracji. Podatność została usunięta — `POST /api/auth/register` odrzuca próby rejestracji z rolą inną niż `student` kodem `403 Forbidden`, a formularz rejestracji zakłada wyłącznie konta uczniów.
* **Ochrona przed IDOR / BOLA:** Modyfikacja statusu, zamykanie (`PATCH /api/tickets/{id}/close`), komentowanie (`POST /api/tickets/{id}/comments`) oraz usuwanie (`DELETE /api/tickets/{id}`) weryfikują własność zasobu (`ticket.owner_id == current_user.id`) lub rolę `admin`. Próba ingerencji w cudze zgłoszenie zwraca `403 Forbidden`.
* **Poprawne logowanie i wylogowywanie:** Endpoint `POST /api/auth/logout` rejestruje identyfikator `jti` tokenu na liście unieważnionych sesji po stronie serwera (server-side token revocation), a frontend jednocześnie czyści `localStorage`. Próba ponownego użycia wylogowanego tokenu zwraca `401 Unauthorized`.

### C. Bezpieczeństwo bazy danych
* **Ochrona przed SQL Injection:** Wszystkie zapytania do bazy SQLite wykonywane są wyłącznie za pośrednictwem parametryzowanego ORM **SQLAlchemy** (`filter(...)`). Brak dynamicznego sklejania zapytań SQL z danymi użytkownika.
* **Integralność relacji (Foreign Keys):** W [backend/app/database.py](./backend/app/database.py) wymuszono `PRAGMA foreign_keys=ON` dla każdego połączenia z bazą SQLite.
* **Weryfikacja przed zapisem:** Żadne dane nie trafiają do bazy przed przejściem walidacji Pydantic oraz sprawdzeniem reguł biznesowych i uprawnień (np. blokada dodania komentarza do zamkniętego zgłoszenia).
* **Dane dostępowe i uprawnienia bazy:** Aplikacja w środowisku testowym korzysta z odizolowanego pliku SQLite (`titbird.db`) wykluczonego z repozytorium Git (`.gitignore`). Konfiguracja połączenia ładowana jest z pliku `.env` (poza Git). W przypadku wdrożenia produkcyjnego na serwerze relacyjnym (np. PostgreSQL) należy użyć dedykowanego konta aplikacyjnego z uprawnieniami ograniczonymi wyłącznie do operacji `SELECT, INSERT, UPDATE, DELETE` na tabelach aplikacji.

### D. Bezpieczeństwo aplikacji
* **Ochrona przed XSS:** Interfejs React renderuje wszystkie treści użytkowników (opisy usterek, komentarze, nazwy użytkowników) w bezpiecznym trybie **JSX**, automatycznie escapującym znaki HTML/JS. Dodatkowo API ustawia nagłówki `X-Content-Type-Options: nosniff` oraz `X-Frame-Options: DENY`.
* **Ochrona przed CSRF (uzasadnienie architektoniczne):** Aplikacja uwierzytelnia żądania API za pomocą tokenów JWT przesyłanych jawnie w nagłówku HTTP `Authorization: Bearer <token>`, a **nie** poprzez automatycznie dołączane przez przeglądarkę ciasteczka sesyjne (`Cookie`). Dzięki temu klasyczny atak CSRF polegający na wymuszeniu wysłania ciasteczka sesyjnego z obcej domeny jest nieskuteczny. Dodatkowo w [backend/app/main.py](./backend/app/main.py) zastąpiono otwarte `allow_origins=["*"]` ścisłą listą `ALLOWED_ORIGINS` (`http://localhost:5173`, `http://127.0.0.1:5173`).
* **Ograniczenie liczby prób logowania (Rate Limiting):** W [backend/app/rate_limit.py](./backend/app/rate_limit.py) wdrożono limiter okna czasowego (`SlidingWindowRateLimiter`): maksymalnie **5 nieudanych prób** logowania na parę `(IP, login)` oraz 20 na adres IP w ciągu 60 sekund. Przekroczenie limitu blokuje kolejne próby kodem `429 Too Many Requests` z nagłówkiem `Retry-After`.
* **Zabezpieczenie kluczy i sekretów:** Usunięto statyczny klucz domyślny z [backend/app/config.py](./backend/app/config.py) — w przypadku braku `.env` lub pozostawienia wartości przykładowej aplikacja generuje losowy 64-bajtowy klucz kryptograficzny (`secrets.token_urlsafe(64)`). Plik `.env` nie znajduje się w repozytorium Git, a lokalny klucz w `.env` został wymieniony na nowo wygenerowany. W [backend/.env.example](./backend/.env.example) umieszczono wyłącznie bezpieczny szablon.
* **Bezpieczeństwo bibliotek i zależności:**
  * Frontend: zaktualizowano `vite` (do `8.4.2`) oraz `@vitejs/plugin-react`, usuwając podatności w `esbuild`/`vite` wykrywane przez `npm audit` (obecnie **0 podatności**).
  * Backend: usunięto nieużywaną i nierozwijaną bibliotekę `passlib` z [backend/requirements.txt](./backend/requirements.txt), pozostawiając aktualne wersje `fastapi`, `pydantic`, `bcrypt`, `sqlalchemy` i `python-jose`.
* **Przesyłanie plików (nie dotyczy projektu):** Aplikacja TitBird służy wyłącznie do tekstowego zgłaszania i komentowania usterek sprzętowych — **nie posiada funkcjonalności przesyłania ani przechowywania plików** od użytkowników, w związku z czym ryzyka związane z uploadem plików nie występują.

### E. Obsługa błędów i logowanie zdarzeń
* **Brak ujawniania szczegółów technicznych:** Globalne procedury obsługi wyjątków w [backend/app/main.py](./backend/app/main.py) przechwytują nieobsłużone wyjątki (`500 Internal Server Error`) i błędy walidacji (`422`), zwracając wyłącznie czytelne komunikaty w języku polskim bez stosów wywołań (stack trace), ścieżek plików serwera ani surowych wartości haseł.
* **Obsługa nieprawidłowych adresów, żądań i wyjątków:**
  * Backend: spójne odpowiedzi JSON dla `404 Not Found` (nieistniejące ścieżki API), `405 Method Not Allowed` oraz `422` (np. ujemne `ticket_id`).
  * Frontend: obsługa nieistniejących ścieżek URL dedykowanym ekranem **404 – Nie znaleziono strony** w [App.jsx](./frontend/src/App.jsx) oraz bezpieczne parsowanie odpowiedzi serwera.
* **Bezpieczne rejestrowanie zdarzeń:** Moduł [backend/app/security_logger.py](./backend/app/security_logger.py) zapisuje istotne zdarzenia bezpieczeństwa (nieudane logowania, blokady `429`, próby IDOR/RBAC `403`, próby eskalacji uprawnień, unieważnienia tokenów i błędy serwera) do rotowanego pliku `backend/logs/security.log` (wykluczonego z Git). Dane wejściowe w logach są oczyszczane ze znaków nowej linii (ochrona przed log injection), a **hasła, tokeny JWT i nagłówki Authorization nigdy nie są logowane**.

---

## 2. Wykaz wdrożonych zabezpieczeń i wyniki weryfikacji

| Zagrożenie | Zabezpieczenie | Sposób weryfikacji | Status |
| :--- | :--- | :--- | :--- |
| **SQL Injection** | Zapytania parametryzowane SQLAlchemy ORM + `PRAGMA foreign_keys=ON` | Test `test_sql_injection_protection`: logowanie i filtrowanie `?room=' OR 1=1 --` nie zwraca cudzych rekordów i nie omija logowania | **Wdrożono i zweryfikowano** |
| **Nieautoryzowany dostęp (brak JWT / po wylogowaniu)** | Wymóg tokenu Bearer JWT oraz unieważnianie `jti` przy wylogowaniu (`POST /api/auth/logout`) | Testy `test_unauthenticated_access_blocked` (`401`) oraz `test_logout_revokes_jwt_token` (`401` po wylogowaniu) | **Wdrożono i zweryfikowano** |
| **Eskalacja uprawnień przy rejestracji** | Blokada pola `role != "student"` na `POST /api/auth/register` (`403`) + usunięcie wyboru roli admina z UI | Test `test_registration_privilege_escalation_blocked`: żądanie rejestracji z `role="admin"` odrzucone kodem `403` | **Wdrożono i zweryfikowano** |
| **IDOR / BOLA (dostęp do cudzych zgłoszeń)** | Weryfikacja `ticket.owner_id == current_user.id` lub `role == "admin"` przy edycji, zamykaniu, komentowaniu i usuwaniu | Test `test_idor_protection`: `uczen2` próbuje zmienić/zamknąć/skomentować/usunąć zgłoszenie `uczen1` → `403 Forbidden` | **Wdrożono i zweryfikowano** |
| **Bypass RBAC (akcje administratora)** | Weryfikacja roli `admin` na backendzie przy zmianie statusów na `resolved`/`in_progress` i priorytetu | Test `test_rbac_admin_protection_and_closed_comment_rule`: próba zmiany statusu przez ucznia → `403 Forbidden` | **Wdrożono i zweryfikowano** |
| **Brute-force na logowanie** | Sliding-window rate limiting (`5` prób / `60 s` na `(IP, login)`, `20` prób / `60 s` na IP) | Test `test_login_rate_limiting_bruteforce`: 5 nieudanych logowań → 6. próba odrzucona kodem `429 Too Many Requests` z `Retry-After` | **Wdrożono i zweryfikowano** |
| **Niepoprawne lub złośliwe dane wejściowe** | Ścisła walidacja Pydantic v2 (regex loginu, siła hasła, białe listy sal/kategorii, zakres `1–32`, niepuste opisy) | Testy `test_server_validation_pydantic` oraz `test_auth_registration_validation_and_login` → `422` bez wycieku hasła | **Wdrożono i zweryfikowano** |
| **Przechowywanie haseł otwartym tekstem** | Haszowanie `bcrypt` (12 rund soli) + ochrona przed timing attack przy logowaniu | Testy `test_password_hashing_bcrypt` i `test_database_plain_passwords_check`: wszystkie rekordy mają format `$2b$12$...` | **Wdrożono i zweryfikowano** |
| **Ataki XSS i błędny CORS** | Automatyczne escapowanie JSX w React + ścisłe `ALLOWED_ORIGINS` + nagłówki `X-Content-Type-Options`, `X-Frame-Options` | Weryfikacja renderowania `<script>alert('XSS')</script>` jako zwykłego tekstu + test nagłówków HTTP | **Wdrożono i zweryfikowano** |
| **Wyciek sekretów i błędy techniczne (500/404)** | Dynamiczny fallback `SECRET_KEY`, rotacja `.env`, globalne exception handlery i bezpieczne logi (`security.log`) | Test `test_security_headers_and_error_handling`: czytelne `404`/`405`, brak haseł w `security.log` | **Wdrożono i zweryfikowano** |
| **Podatności w zależnościach** | Aktualizacja `vite` (`8.4.2`) i `@vitejs/plugin-react`, usunięcie nieużywanego `passlib` | Wykonanie `npm audit` (0 podatności) i `vite build` | **Wdrożono i zweryfikowano** |

---

## 3. Wyniki weryfikacji zautomatyzowanej

1. **Testy bezpieczeństwa API i bazy danych (`backend/test_security.py`):**
   ```powershell
   cd backend
   .\venv\Scripts\pytest.exe test_security.py -v
   ```
   **Wynik:** `12 passed` (wszystkie scenariusze zaliczone).

2. **Audyt zależności frontendu (`frontend`):**
   ```powershell
   cd frontend
   npm audit
   npm run build
   ```
   **Wynik:** `found 0 vulnerabilities`, produkcyjny build Vite zakończony sukcesem.

---

## 4. Przygotowanie do wzajemnego testowania (15 grudnia 2026 r.)

* **Środowisko odizolowane:** Aplikacja korzysta z lokalnej bazy plikowej SQLite (`titbird.db`) inicjowanej wyłącznie fikcyjnymi danymi testowymi (brak jakichkolwiek rzeczywistych danych osobowych czy haseł użytkowników).
* **Konta testowe (tworzone przez `python seed.py`):**
  * Uczeń A: `uczen1` / `HasloUcznia123!`
  * Uczeń B: `uczen2` / `HasloUcznia123!`
  * Opiekun pracowni (Admin): `nauczyciel` / `AdminNauczyciel123!`
* **Szybki start środowiska testowego:**
  1. W katalogu `backend`: `.\venv\Scripts\Activate.ps1`, upewnić się, że istnieje `.env` (np. z `.env.example`), uruchomić `python seed.py`, następnie `uvicorn app.main:app --reload --port 8000`.
  2. W katalogu `frontend`: `npm install` i `npm run dev` (aplikacja pod `http://localhost:5173`, dokumentacja API pod `http://127.0.0.1:8000/docs`).
