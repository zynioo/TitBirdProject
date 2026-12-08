from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from jose import JWTError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import UserCreate, UserLogin, UserResponse, TokenResponse
from app.auth import (
    hash_password,
    verify_password,
    verify_dummy_password,
    create_access_token,
    get_current_user,
    decode_token_payload,
    revoke_token,
    security,
)
from app.rate_limit import login_user_limiter, login_ip_limiter, register_ip_limiter
from app.security_logger import log_security_event

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _get_client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(user_data: UserCreate, request: Request, db: Session = Depends(get_db)):
    """
    Publiczna rejestracja nowego ucznia.
    - Odrzuca próby rejestracji z rolą 'admin' (ochrona przed eskalacją uprawnień).
    - Wymusza limit prób rejestracji z jednego IP.
    - Haszuje hasło algorytmem bcrypt z losową solą.
    """
    client_ip = _get_client_ip(request)

    is_limited, retry_after = register_ip_limiter.record_attempt(client_ip)
    if is_limited:
        log_security_event(
            "REGISTER_RATE_LIMITED",
            client_ip=client_ip,
            username=user_data.username,
            detail=f"retry_after={retry_after}s",
            level="WARNING",
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Zbyt wiele prób rejestracji. Spróbuj ponownie za {retry_after} s.",
            headers={"Retry-After": str(retry_after)},
        )

    # Ochrona przed eskalacją uprawnień: publiczna rejestracja tworzy wyłącznie konta uczniów
    if user_data.role is not None and user_data.role != "student":
        log_security_event(
            "PRIVILEGE_ESCALATION_ATTEMPT",
            client_ip=client_ip,
            username=user_data.username,
            detail=f"requested_role={user_data.role}",
            level="WARNING",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Publiczna rejestracja umożliwia utworzenie wyłącznie konta ucznia.",
        )

    clean_username = user_data.username

    # Sprawdzenie unikalności loginu
    existing_user = db.query(User).filter(User.username == clean_username).first()
    if existing_user:
        log_security_event(
            "REGISTER_DUPLICATE",
            client_ip=client_ip,
            username=clean_username,
            detail="Login już istnieje",
            level="INFO",
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Podana nazwa użytkownika jest już zajęta."
        )

    hashed_pw = hash_password(user_data.password)
    new_user = User(
        username=clean_username,
        hashed_password=hashed_pw,
        role="student"
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    log_security_event(
        "USER_REGISTERED",
        client_ip=client_ip,
        username=new_user.username,
        detail="role=student",
        level="INFO",
    )

    token = create_access_token(data={"sub": new_user.username, "role": new_user.role, "id": new_user.id})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(new_user)
    )


@router.post("/login", response_model=TokenResponse)
def login(credentials: UserLogin, request: Request, db: Session = Depends(get_db)):
    """
    Uwierzytelnianie użytkownika z ochroną przed atakami brute-force (rate limiting)
    oraz ochroną przed timing attacks.
    """
    client_ip = _get_client_ip(request)
    clean_username = credentials.username
    user_key = f"{client_ip}:{clean_username.lower()}"

    # Sprawdzenie limitu nieudanych prób logowania (brute-force protection)
    ip_blocked, ip_retry = login_ip_limiter.is_blocked(client_ip)
    user_blocked, user_retry = login_user_limiter.is_blocked(user_key)
    if ip_blocked or user_blocked:
        retry_after = max(ip_retry, user_retry)
        log_security_event(
            "LOGIN_RATE_LIMITED",
            client_ip=client_ip,
            username=clean_username,
            detail=f"retry_after={retry_after}s",
            level="WARNING",
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Zbyt wiele nieudanych prób logowania. Spróbuj ponownie za {retry_after} s.",
            headers={"Retry-After": str(retry_after)},
        )

    user = db.query(User).filter(User.username == clean_username).first()

    if not user:
        verify_dummy_password(credentials.password)
        is_valid = False
    else:
        is_valid = verify_password(credentials.password, user.hashed_password)

    if not is_valid:
        login_user_limiter.record_attempt(user_key)
        login_ip_limiter.record_attempt(client_ip)
        log_security_event(
            "LOGIN_FAILED",
            client_ip=client_ip,
            username=clean_username,
            detail="Nieprawidłowe poświadczenia",
            level="WARNING",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Nieprawidłowa nazwa użytkownika lub hasło.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    login_user_limiter.reset(user_key)
    log_security_event(
        "LOGIN_SUCCESS",
        client_ip=client_ip,
        username=user.username,
        detail=f"role={user.role}",
        level="INFO",
    )

    token = create_access_token(data={"sub": user.username, "role": user.role, "id": user.id})
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=UserResponse.model_validate(user)
    )


@router.post("/logout", status_code=status.HTTP_200_OK)
def logout(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
):
    """
    Wylogowanie użytkownika: unieważnia bieżący token JWT po stronie serwera.
    """
    client_ip = _get_client_ip(request)
    if credentials and credentials.credentials:
        try:
            payload = decode_token_payload(credentials.credentials)
            revoke_token(payload.get("jti"), payload.get("exp"))
            log_security_event(
                "USER_LOGOUT",
                client_ip=client_ip,
                username=str(payload.get("sub") or "-"),
                detail="Token unieważniony po stronie serwera",
                level="INFO",
            )
        except JWTError:
            pass
    return {"message": "Wylogowano pomyślnie."}


@router.get("/me", response_model=UserResponse)
def get_current_user_profile(current_user: User = Depends(get_current_user)):
    """
    Zwraca profil aktualnie zalogowanego użytkownika (wymaga ważnego tokenu JWT).
    """
    return UserResponse.model_validate(current_user)
