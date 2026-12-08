from datetime import datetime, timedelta, timezone
from threading import Lock
from typing import Dict, Optional
import uuid
import bcrypt
from jose import JWTError, jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.config import SECRET_KEY, ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES
from app.database import get_db
from app.models import User
from app.security_logger import log_security_event

# HTTPBearer pozwala na przekazywanie tokena w nagłówku: Authorization: Bearer <token>
security = HTTPBearer(auto_error=False)

# Rejestr unieważnionych tokenów JWT (po wylogowaniu) z czasem wygaśnięcia
_revoked_tokens: Dict[str, float] = {}
_revoked_lock = Lock()

# Prekompilowany dummy hash do ochrony przed timing attack przy logowaniu na nieistniejący login
_DUMMY_BCRYPT_HASH = bcrypt.hashpw(b"dummy-constant-time-check", bcrypt.gensalt(rounds=12)).decode("utf-8")


def hash_password(password: str) -> str:
    """Haszuje hasło za pomocą algorytmu bcrypt z generowaną losowo solą."""
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Weryfikuje zgodność hasła w tekście jawnym z hashem bcrypt."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Wykonuje sprawdzenie bcrypt dla stałego czasu odpowiedzi, gdy użytkownik nie istnieje."""
    verify_password(plain_password, _DUMMY_BCRYPT_HASH)


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """Tworzy podpisany token JWT z identyfikatorem jti i czasem ważności."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({
        "exp": expire,
        "iat": now,
        "jti": str(uuid.uuid4()),
    })
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def revoke_token(jti: Optional[str], exp_timestamp: Optional[float] = None) -> None:
    """Unieważnia token JWT (np. przy wylogowaniu) i usuwa przeterminowane wpisy."""
    if not jti:
        return
    now_ts = datetime.now(timezone.utc).timestamp()
    exp_ts = float(exp_timestamp) if exp_timestamp else (now_ts + ACCESS_TOKEN_EXPIRE_MINUTES * 60)
    with _revoked_lock:
        expired_keys = [k for k, v in _revoked_tokens.items() if v < now_ts]
        for k in expired_keys:
            del _revoked_tokens[k]
        _revoked_tokens[jti] = exp_ts


def is_token_revoked(jti: Optional[str]) -> bool:
    if not jti:
        return False
    now_ts = datetime.now(timezone.utc).timestamp()
    with _revoked_lock:
        exp_ts = _revoked_tokens.get(jti)
        if exp_ts is None:
            return False
        if exp_ts < now_ts:
            del _revoked_tokens[jti]
            return False
        return True


def clear_revoked_tokens() -> None:
    with _revoked_lock:
        _revoked_tokens.clear()


def decode_token_payload(token: str) -> dict:
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])


def get_current_user(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db)
) -> User:
    """
    Zależność FastAPI weryfikująca poprawność i ważność tokenu JWT w nagłówku Authorization.
    Odrzuca brakujące, niepoprawne, wygasłe oraz wylogowane tokeny kodem 401 Unauthorized.
    """
    client_ip = request.client.host if request.client else "unknown"
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Wymagane jest uwierzytelnienie. Brak lub nieprawidłowy token JWT.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if not credentials or not credentials.credentials:
        log_security_event(
            "AUTH_MISSING_TOKEN",
            client_ip=client_ip,
            detail=f"path={request.url.path}",
            level="WARNING",
        )
        raise credentials_exception

    token = credentials.credentials
    try:
        payload = decode_token_payload(token)
        username: Optional[str] = payload.get("sub")
        jti: Optional[str] = payload.get("jti")
        if username is None:
            raise credentials_exception
        if is_token_revoked(jti):
            log_security_event(
                "AUTH_REVOKED_TOKEN",
                client_ip=client_ip,
                username=username,
                detail=f"path={request.url.path}",
                level="WARNING",
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Sesja została wylogowana. Zaloguj się ponownie.",
                headers={"WWW-Authenticate": "Bearer"},
            )
    except HTTPException:
        raise
    except JWTError:
        log_security_event(
            "AUTH_INVALID_TOKEN",
            client_ip=client_ip,
            detail=f"path={request.url.path}",
            level="WARNING",
        )
        raise credentials_exception

    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception
    return user


def require_admin(
    request: Request,
    current_user: User = Depends(get_current_user)
) -> User:
    """
    Zależność wymuszająca rolę administratora (opiekuna pracowni).
    Odrzuca żądania zwykłych uczniów kodem 403 Forbidden.
    """
    if current_user.role != "admin":
        client_ip = request.client.host if request.client else "unknown"
        log_security_event(
            "RBAC_FORBIDDEN",
            client_ip=client_ip,
            username=current_user.username,
            detail=f"path={request.url.path}",
            level="WARNING",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brak uprawnień. Ta operacja jest zarezerwowana wyłącznie dla opiekuna pracowni (administratora)."
        )
    return current_user
