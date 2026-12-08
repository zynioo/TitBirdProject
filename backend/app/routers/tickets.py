from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import Ticket, User, Comment, utc_now
from app.schemas import (
    TicketCreate,
    TicketResponse,
    TicketStatusUpdate,
    CommentCreate,
    CommentResponse,
)
from app.auth import get_current_user
from app.security_logger import log_security_event

router = APIRouter(prefix="/api/tickets", tags=["tickets"])

CLOSED_STATUSES = {"closed", "cancelled"}


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def serialize_comment(comment: Comment) -> CommentResponse:
    """Konwertuje model Comment na CommentResponse z danymi autora."""
    return CommentResponse(
        id=comment.id,
        ticket_id=comment.ticket_id,
        author_id=comment.author_id,
        author_username=comment.author.username if comment.author else "Anonim",
        author_role=comment.author.role if comment.author else "student",
        content=comment.content,
        created_at=comment.created_at,
    )


def serialize_ticket(ticket: Ticket) -> TicketResponse:
    """Konwertuje model Ticket na TicketResponse wzbogacony o login właściciela i komentarze."""
    return TicketResponse(
        id=ticket.id,
        room=ticket.room,
        workstation_number=ticket.workstation_number,
        category=ticket.category,
        description=ticket.description,
        status=ticket.status,
        priority=ticket.priority,
        created_at=ticket.created_at,
        closed_at=ticket.closed_at,
        owner_id=ticket.owner_id,
        owner_username=ticket.owner.username if ticket.owner else "Anonim",
        comments=[serialize_comment(c) for c in ticket.comments],
    )


@router.post("", response_model=TicketResponse, status_code=status.HTTP_201_CREATED)
def create_ticket(
    ticket_data: TicketCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Tworzy nowe zgłoszenie usterki powiązane z zalogowanym użytkownikiem.
    Wymaga zalogowania (JWT).
    Waliduje salę, numer stanowiska (1-32), kategorię oraz opis.
    """
    new_ticket = Ticket(
        room=ticket_data.room,
        workstation_number=ticket_data.workstation_number,
        category=ticket_data.category,
        description=ticket_data.description,
        status="new",
        priority="normal",
        owner_id=current_user.id
    )
    db.add(new_ticket)
    db.commit()
    db.refresh(new_ticket)
    return serialize_ticket(new_ticket)


@router.get("", response_model=List[TicketResponse])
def get_tickets(
    room: Optional[str] = Query(None, max_length=20, description="Filtruj według sali"),
    mine: bool = Query(False, description="Zwróć tylko moje zgłoszenia"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Pobiera listę zgłoszeń usterek wraz z komentarzami (wymaga uwierzytelnienia).
    Obsługuje filtrowanie po sali oraz widok wyłącznie własnych zgłoszeń.
    """
    query = db.query(Ticket).options(
        joinedload(Ticket.owner),
        joinedload(Ticket.comments).joinedload(Comment.author),
    )

    if mine:
        query = query.filter(Ticket.owner_id == current_user.id)
    if room and room != "ALL":
        query = query.filter(Ticket.room == room.strip())

    tickets = query.order_by(Ticket.created_at.desc()).all()
    return [serialize_ticket(t) for t in tickets]


@router.patch("/{ticket_id}/status", response_model=TicketResponse)
def update_ticket_status(
    update_data: TicketStatusUpdate,
    request: Request,
    ticket_id: int = Path(..., ge=1, description="Identyfikator zgłoszenia"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Aktualizacja statusu zgłoszenia.
    - Administrator (opiekun) może nadać dowolny status (new, in_progress, resolved, closed, cancelled) oraz zmienić priorytet.
    - Zwykły uczeń może wyłącznie ANULOWAĆ ('cancelled') WŁASNE zgłoszenie, jeśli jest ono jeszcze nowe.
    Próba modyfikacji cudzego zgłoszenia przez ucznia zostaje odrzucona kodem 403 Forbidden (ochrona przed IDOR).
    """
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zgłoszenie o ID #{ticket_id} nie zostało odnalezione."
        )

    # Sprawdzenie uprawnień (IDOR + RBAC)
    if current_user.role != "admin":
        if ticket.owner_id != current_user.id:
            log_security_event(
                "IDOR_BLOCKED_STATUS",
                client_ip=_client_ip(request),
                username=current_user.username,
                detail=f"target_ticket_id={ticket_id}",
                level="WARNING",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Brak uprawnień: Nie możesz modyfikować zgłoszenia innego użytkownika (zabezpieczenie IDOR)."
            )
        if update_data.status != "cancelled":
            log_security_event(
                "RBAC_BLOCKED_STATUS",
                client_ip=_client_ip(request),
                username=current_user.username,
                detail=f"target_ticket_id={ticket_id} requested_status={update_data.status}",
                level="WARNING",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Uczeń ma uprawnienia wyłącznie do anulowania własnego zgłoszenia."
            )
        if ticket.status != "new":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Można anulować wyłącznie zgłoszenia o statusie 'Nowe'."
            )

    ticket.status = update_data.status
    if update_data.status in CLOSED_STATUSES:
        if not ticket.closed_at:
            ticket.closed_at = utc_now()
    else:
        ticket.closed_at = None

    if update_data.priority and current_user.role == "admin":
        ticket.priority = update_data.priority

    db.commit()
    db.refresh(ticket)
    return serialize_ticket(ticket)


@router.patch("/{ticket_id}/close", response_model=TicketResponse)
def close_ticket(
    request: Request,
    ticket_id: int = Path(..., ge=1, description="Identyfikator zgłoszenia"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Zamyka zgłoszenie usterki (Etap IV - Funkcja 2).
    - Uprawnienia: właściciel zgłoszenia (uczeń) lub opiekun pracowni (admin).
    - Próba zamknięcia cudzego zgłoszenia przez innego ucznia zwraca 403 Forbidden.
    - Zgłoszenie już zamknięte/anulowane zwraca 400 Bad Request.
    """
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zgłoszenie o ID #{ticket_id} nie zostało odnalezione."
        )

    if current_user.role != "admin" and ticket.owner_id != current_user.id:
        log_security_event(
            "IDOR_BLOCKED_CLOSE",
            client_ip=_client_ip(request),
            username=current_user.username,
            detail=f"target_ticket_id={ticket_id}",
            level="WARNING",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brak uprawnień: Nie możesz zamknąć cudzego zgłoszenia (zabezpieczenie IDOR)."
        )

    if ticket.status in CLOSED_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Zgłoszenie #{ticket_id} jest już zamknięte."
        )

    ticket.status = "closed"
    ticket.closed_at = utc_now()

    db.commit()
    db.refresh(ticket)
    return serialize_ticket(ticket)


@router.get("/{ticket_id}/comments", response_model=List[CommentResponse])
def get_ticket_comments(
    ticket_id: int = Path(..., ge=1, description="Identyfikator zgłoszenia"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Pobiera listę komentarzy dla wybranego zgłoszenia (wymaga zalogowania)."""
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zgłoszenie o ID #{ticket_id} nie zostało odnalezione."
        )

    comments = (
        db.query(Comment)
        .options(joinedload(Comment.author))
        .filter(Comment.ticket_id == ticket_id)
        .order_by(Comment.created_at.asc())
        .all()
    )
    return [serialize_comment(c) for c in comments]


@router.post("/{ticket_id}/comments", response_model=CommentResponse, status_code=status.HTTP_201_CREATED)
def add_ticket_comment(
    comment_data: CommentCreate,
    request: Request,
    ticket_id: int = Path(..., ge=1, description="Identyfikator zgłoszenia"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Dodaje komentarz do zgłoszenia usterki (Etap IV - Funkcja 1).
    - Uprawnienia: tylko właściciel zgłoszenia (uczeń) lub opiekun pracowni (admin).
    - Reguła działania: Do zamkniętego zgłoszenia nie można dodać komentarza (400 Bad Request).
    """
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zgłoszenie o ID #{ticket_id} nie zostało odnalezione."
        )

    # Sprawdzenie uprawnień przed zapisem
    if current_user.role != "admin" and ticket.owner_id != current_user.id:
        log_security_event(
            "IDOR_BLOCKED_COMMENT",
            client_ip=_client_ip(request),
            username=current_user.username,
            detail=f"target_ticket_id={ticket_id}",
            level="WARNING",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brak uprawnień: Możesz komentować wyłącznie własne zgłoszenia (zabezpieczenie IDOR)."
        )

    # Reguła biznesowa sprawdzana po stronie serwera
    if ticket.status in CLOSED_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nie można dodać komentarza do zamkniętego zgłoszenia. Dotychczasowe dane pozostały bez zmian."
        )

    new_comment = Comment(
        ticket_id=ticket.id,
        author_id=current_user.id,
        content=comment_data.content,
    )
    db.add(new_comment)
    db.commit()
    db.refresh(new_comment)
    return serialize_comment(new_comment)


@router.delete("/{ticket_id}", status_code=status.HTTP_200_OK)
def delete_ticket(
    request: Request,
    ticket_id: int = Path(..., ge=1, description="Identyfikator zgłoszenia"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Usunięcie zgłoszenia.
    Dostępne wyłącznie dla autora zgłoszenia lub administratora (ochrona przed IDOR).
    """
    ticket = db.query(Ticket).filter(Ticket.id == ticket_id).first()
    if not ticket:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Zgłoszenie o ID #{ticket_id} nie istnieje."
        )

    if current_user.role != "admin" and ticket.owner_id != current_user.id:
        log_security_event(
            "IDOR_BLOCKED_DELETE",
            client_ip=_client_ip(request),
            username=current_user.username,
            detail=f"target_ticket_id={ticket_id}",
            level="WARNING",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brak uprawnień: Nie możesz usunąć cudzego zgłoszenia (zabezpieczenie IDOR)."
        )

    db.delete(ticket)
    db.commit()
    return {"message": f"Zgłoszenie #{ticket_id} zostało pomyślnie usunięte.", "id": ticket_id}
