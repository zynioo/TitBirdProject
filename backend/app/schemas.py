import re
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator

ALLOWED_ROOMS = ("Sala 101", "Sala 102", "Sala 204", "Sala 205", "Sala 308")
ALLOWED_CATEGORIES = (
    "Monitor",
    "Mysz/Klawiatura",
    "PC/Stacja",
    "Sieć/Internet",
    "Okablowanie",
    "Inne",
)
USERNAME_REGEX = re.compile(r"^[a-zA-Z0-9_.-]{3,30}$")


def _reject_control_chars(value: str, field_name: str) -> str:
    if "\x00" in value:
        raise ValueError(f"Pole '{field_name}' zawiera niedozwolone znaki sterujące.")
    return value


# Schematy Użytkownika
class UserBase(BaseModel):
    username: str = Field(..., min_length=3, max_length=30, description="Unikalny login użytkownika")


class UserCreate(UserBase):
    password: str = Field(..., min_length=8, max_length=100, description="Hasło użytkownika (min 8 znaków, litera i cyfra)")
    role: Optional[str] = Field("student", description="Rola przy publicznej rejestracji: wyłącznie student")

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        cleaned = _reject_control_chars(v.strip(), "username")
        if not USERNAME_REGEX.match(cleaned):
            raise ValueError(
                "Login musi mieć 3–30 znaków i zawierać wyłącznie litery, cyfry oraz znaki: _ . -"
            )
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        _reject_control_chars(v, "password")
        if not v.strip() or len(v) < 8:
            raise ValueError("Hasło musi mieć co najmniej 8 znaków.")
        if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
            raise ValueError("Hasło musi zawierać co najmniej jedną literę oraz jedną cyfrę.")
        return v


class UserLogin(BaseModel):
    username: str = Field(..., min_length=1, max_length=50, description="Login użytkownika")
    password: str = Field(..., min_length=1, max_length=100, description="Hasło użytkownika")

    @field_validator("username")
    @classmethod
    def clean_login_username(cls, v: str) -> str:
        cleaned = _reject_control_chars(v.strip(), "username")
        if not cleaned:
            raise ValueError("Podaj nazwę użytkownika.")
        return cleaned

    @field_validator("password")
    @classmethod
    def clean_login_password(cls, v: str) -> str:
        return _reject_control_chars(v, "password")


class UserResponse(UserBase):
    id: int
    role: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# Schematy Komentarzy
class CommentCreate(BaseModel):
    content: str = Field(..., min_length=2, max_length=1000, description="Treść komentarza (2–1000 znaków)")

    @field_validator("content")
    @classmethod
    def content_not_blank(cls, v: str) -> str:
        cleaned = _reject_control_chars(v.strip(), "content")
        if len(cleaned) < 2:
            raise ValueError("Komentarz musi zawierać co najmniej 2 znaki (nie licząc spacji).")
        return cleaned


class CommentResponse(BaseModel):
    id: int
    ticket_id: int
    author_id: int
    author_username: str
    author_role: str
    content: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# Schematy Zgłoszeń
class TicketBase(BaseModel):
    room: str = Field(..., min_length=1, max_length=20, description="Numer lub nazwa sali, np. Sala 204")
    workstation_number: int = Field(..., ge=1, le=32, description="Numer stanowiska w sali (1-32)")
    category: str = Field(..., min_length=2, max_length=50, description="Kategoria sprzętu, np. Monitor, Mysz/Klawiatura")
    description: str = Field(..., min_length=5, max_length=2000, description="Dokładny opis usterki")

    @field_validator("room")
    @classmethod
    def validate_room(cls, v: str) -> str:
        cleaned = _reject_control_chars(v.strip(), "room")
        if cleaned not in ALLOWED_ROOMS:
            raise ValueError(f"Nieprawidłowa sala. Dozwolone wartości: {', '.join(ALLOWED_ROOMS)}.")
        return cleaned

    @field_validator("workstation_number", mode="before")
    @classmethod
    def reject_bool_workstation(cls, v):
        if isinstance(v, bool):
            raise ValueError("Numer stanowiska musi być liczbą całkowitą z zakresu 1–32.")
        return v

    @field_validator("category")
    @classmethod
    def validate_category(cls, v: str) -> str:
        cleaned = _reject_control_chars(v.strip(), "category")
        if cleaned not in ALLOWED_CATEGORIES:
            raise ValueError(f"Nieprawidłowa kategoria. Dozwolone wartości: {', '.join(ALLOWED_CATEGORIES)}.")
        return cleaned

    @field_validator("description")
    @classmethod
    def validate_description(cls, v: str) -> str:
        cleaned = _reject_control_chars(v.strip(), "description")
        if len(cleaned) < 5:
            raise ValueError("Opis usterki musi zawierać co najmniej 5 znaków (nie licząc spacji).")
        return cleaned


class TicketCreate(TicketBase):
    pass


class TicketStatusUpdate(BaseModel):
    status: str = Field(..., pattern="^(new|in_progress|resolved|closed|cancelled)$", description="Nowy status zgłoszenia")
    priority: Optional[str] = Field(None, pattern="^(low|normal|high)$", description="Opcjonalny priorytet zgłoszenia")


class TicketResponse(TicketBase):
    id: int
    status: str
    priority: str
    created_at: datetime
    closed_at: Optional[datetime] = None
    owner_id: Optional[int] = None
    owner_username: Optional[str] = None
    comments: List[CommentResponse] = []

    model_config = ConfigDict(from_attributes=True)
