import logging
import re
from logging.handlers import RotatingFileHandler
from app.config import LOG_DIR

LOG_FILE = LOG_DIR / "security.log"

security_logger = logging.getLogger("titbird.security")
security_logger.setLevel(logging.INFO)
security_logger.propagate = False

if not security_logger.handlers:
    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            LOG_FILE,
            maxBytes=1_048_576,  # 1 MB
            backupCount=3,
            encoding="utf-8",
        )
    except OSError:
        handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    security_logger.addHandler(handler)


def sanitize_log_value(value: object, max_len: int = 80) -> str:
    """Usuwa znaki nowej linii (ochrona przed log injection) i skraca ciag."""
    if value is None:
        return "-"
    cleaned = re.sub(r"[\r\n\t\x00-\x1f\x7f]+", " ", str(value)).strip()
    if len(cleaned) > max_len:
        return cleaned[:max_len] + "..."
    return cleaned or "-"


def log_security_event(
    event_type: str,
    *,
    client_ip: str = "-",
    username: str = "-",
    detail: str = "",
    level: str = "INFO",
) -> None:
    """Rejestruje zdarzenie bezpieczenstwa bez zadnych hasel, tokenow ani danych poufnych."""
    msg = (
        f"event={sanitize_log_value(event_type, 40)} "
        f"ip={sanitize_log_value(client_ip, 45)} "
        f"user={sanitize_log_value(username, 40)} "
        f"detail={sanitize_log_value(detail, 200)}"
    )
    log_fn = getattr(security_logger, level.lower(), security_logger.info)
    log_fn(msg)
