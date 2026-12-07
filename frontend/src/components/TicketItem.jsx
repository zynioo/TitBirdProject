import React, { useState } from 'react';
import {
  Clock,
  User,
  Trash2,
  XCircle,
  Lock,
  MessageSquare,
  Send,
  AlertCircle,
  Tag
} from 'lucide-react';

export default function TicketItem({
  ticket,
  currentUser,
  onUpdateStatus,
  onCloseTicket,
  onAddComment,
  onDeleteTicket
}) {
  const [updating, setUpdating] = useState(false);
  const [commentText, setCommentText] = useState('');
  const [commentSubmitting, setCommentSubmitting] = useState(false);
  const [commentError, setCommentError] = useState(null);

  const isAdmin = currentUser?.role === 'admin';
  const isOwner = currentUser?.id === ticket.owner_id;
  const isClosed = ticket.status === 'closed' || ticket.status === 'cancelled';
  const comments = ticket.comments || [];

  const getStatusBadge = (status) => {
    switch (status) {
      case 'new':
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-blue-100 text-blue-800 border border-blue-200">
            Nowe
          </span>
        );
      case 'in_progress':
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-amber-100 text-amber-800 border border-amber-200">
            W trakcie
          </span>
        );
      case 'resolved':
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-100 text-emerald-800 border border-emerald-200">
            Naprawione
          </span>
        );
      case 'closed':
        return (
          <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-800 text-white border border-slate-900">
            <Lock className="w-3 h-3" />
            Zamknięte
          </span>
        );
      case 'cancelled':
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-rose-100 text-rose-800 border border-rose-200">
            Anulowane
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold bg-slate-100 text-slate-800">
            {status}
          </span>
        );
    }
  };

  const getPriorityBadge = (priority) => {
    switch (priority) {
      case 'high':
        return (
          <span className="inline-flex items-center text-[10px] font-bold uppercase tracking-wider text-rose-600 bg-rose-50 px-2 py-0.5 rounded border border-rose-200">
            Priorytet Wysoki
          </span>
        );
      case 'low':
        return (
          <span className="inline-flex items-center text-[10px] font-bold uppercase tracking-wider text-slate-500 bg-slate-100 px-2 py-0.5 rounded border border-slate-200">
            Priorytet Niski
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center text-[10px] font-bold uppercase tracking-wider text-blue-600 bg-blue-50 px-2 py-0.5 rounded border border-blue-200">
            Priorytet Normalny
          </span>
        );
    }
  };

  const handleAdminStatusChange = async (newStatus) => {
    setUpdating(true);
    await onUpdateStatus(ticket.id, newStatus, ticket.priority);
    setUpdating(false);
  };

  const handleAdminPriorityChange = async (newPriority) => {
    setUpdating(true);
    await onUpdateStatus(ticket.id, ticket.status, newPriority);
    setUpdating(false);
  };

  const handleCancelByStudent = async () => {
    setUpdating(true);
    await onUpdateStatus(ticket.id, 'cancelled');
    setUpdating(false);
  };

  const handleClose = async () => {
    setUpdating(true);
    setCommentError(null);
    await onCloseTicket(ticket.id);
    setUpdating(false);
  };

  const handleDelete = async () => {
    if (confirm(`Czy na pewno chcesz bezpowrotnie usunąć zgłoszenie #${ticket.id}?`)) {
      setUpdating(true);
      await onDeleteTicket(ticket.id);
      setUpdating(false);
    }
  };

  const handleCommentSubmit = async (e) => {
    e.preventDefault();
    setCommentError(null);

    if (commentText.trim().length < 2) {
      setCommentError('Komentarz musi zawierać co najmniej 2 znaki.');
      return;
    }

    setCommentSubmitting(true);
    const result = await onAddComment(ticket.id, commentText.trim());
    setCommentSubmitting(false);

    if (result.ok) {
      setCommentText('');
    } else {
      // Pokaż konkretny powód odrzucenia z serwera i zachowaj dotychczasowe dane
      setCommentError(result.error || 'Nie udało się dodać komentarza.');
    }
  };

  return (
    <article
      data-testid={`ticket-card-${ticket.id}`}
      className={`p-4 sm:p-5 rounded-2xl border bg-white hover:shadow-md transition space-y-3.5 flex flex-col ${
        isClosed ? 'border-slate-300 bg-slate-50/40' : 'border-slate-200 hover:border-slate-300'
      }`}
    >
      {/* Nagłówek kafelka */}
      <div className="flex items-start justify-between gap-2 flex-wrap">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="font-bold text-xs text-slate-400">#{ticket.id}</span>
          <span className="font-bold text-sm text-slate-900 bg-slate-100 px-2.5 py-1 rounded-lg">
            {ticket.room}
          </span>
          <span className="text-xs font-semibold text-blue-700 bg-blue-50 px-2.5 py-1 rounded-lg border border-blue-200">
            Stanowisko #{ticket.workstation_number}
          </span>
          <span className="text-xs font-medium text-indigo-700 bg-indigo-50 px-2.5 py-1 rounded-lg border border-indigo-200 flex items-center gap-1">
            <Tag className="w-3 h-3" />
            {ticket.category}
          </span>
        </div>

        <div className="flex items-center gap-2">
          {getPriorityBadge(ticket.priority)}
          {getStatusBadge(ticket.status)}
        </div>
      </div>

      {/* Bezpieczne renderowanie JSX - ochrona przed atakami XSS */}
      <div className="text-sm text-slate-700 bg-slate-50 p-3.5 rounded-xl border border-slate-100 leading-relaxed break-words font-normal">
        {ticket.description}
      </div>

      {/* Informacja o zamknięciu */}
      {ticket.status === 'closed' && ticket.closed_at && (
        <div className="text-xs text-slate-600 bg-slate-100 px-3 py-2 rounded-lg border border-slate-200 flex items-center gap-2">
          <Lock className="w-3.5 h-3.5 text-slate-600 flex-shrink-0" />
          <span>
            Zgłoszenie zamknięte: <strong>{new Date(ticket.closed_at).toLocaleString('pl-PL')}</strong>
          </span>
        </div>
      )}

      {/* Sekcja akcji i metadanych */}
      <div className="pt-2 border-t border-slate-100 flex items-center justify-between gap-3 text-xs text-slate-500 flex-wrap">
        <div className="flex items-center gap-3 flex-wrap">
          <span className="inline-flex items-center gap-1 font-medium text-slate-600">
            <User className="w-3.5 h-3.5 text-slate-400" />
            Autor: <strong className="text-slate-800">{ticket.owner_username || 'Anonim'}</strong>
            {isOwner && (
              <span className="ml-1 text-[10px] bg-blue-100 text-blue-700 font-bold px-1.5 py-0.2 rounded">
                (Ty)
              </span>
            )}
          </span>

          <span className="inline-flex items-center gap-1 text-slate-400">
            <Clock className="w-3.5 h-3.5" />
            {new Date(ticket.created_at).toLocaleString('pl-PL')}
          </span>
        </div>

        {/* Panel akcji zależny od uprawnień (RBAC & IDOR) */}
        <div className="flex items-center gap-2 flex-wrap">
          {/* Akcje Opiekuna (Admin) */}
          {isAdmin && (
            <div className="flex items-center gap-1.5 flex-wrap">
              <select
                disabled={updating}
                value={ticket.status}
                onChange={(e) => handleAdminStatusChange(e.target.value)}
                className="bg-purple-50 text-purple-800 border border-purple-200 text-xs font-semibold rounded-lg px-2 py-1 focus:outline-none"
              >
                <option value="new">Nowe</option>
                <option value="in_progress">W trakcie</option>
                <option value="resolved">Naprawione</option>
                <option value="closed">Zamknięte</option>
                <option value="cancelled">Anulowane</option>
              </select>

              <select
                disabled={updating}
                value={ticket.priority}
                onChange={(e) => handleAdminPriorityChange(e.target.value)}
                className="bg-slate-50 text-slate-700 border border-slate-200 text-xs font-semibold rounded-lg px-2 py-1 focus:outline-none"
              >
                <option value="low">Priorytet: Niski</option>
                <option value="normal">Priorytet: Normalny</option>
                <option value="high">Priorytet: Wysoki</option>
              </select>
            </div>
          )}

          {/* Przycisk Zamykania zgłoszenia (Etap IV - Funkcja 2) dla właściciela lub admina */}
          {(isAdmin || isOwner) && !isClosed && (
            <button
              type="button"
              disabled={updating}
              onClick={handleClose}
              data-testid={`close-ticket-btn-${ticket.id}`}
              className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold text-slate-700 bg-slate-100 border border-slate-300 rounded-lg hover:bg-slate-800 hover:text-white hover:border-slate-900 transition"
            >
              <Lock className="w-3.5 h-3.5" />
              Zamknij zgłoszenie
            </button>
          )}

          {/* Akcje Ucznia: anulowanie nowego lub usunięcie własnego */}
          {!isAdmin && isOwner && ticket.status === 'new' && (
            <button
              type="button"
              disabled={updating}
              onClick={handleCancelByStudent}
              className="inline-flex items-center gap-1 px-2.5 py-1 text-xs font-semibold text-rose-700 bg-rose-50 border border-rose-200 rounded-lg hover:bg-rose-100 transition"
            >
              <XCircle className="w-3.5 h-3.5" />
              Anuluj
            </button>
          )}

          {(isAdmin || isOwner) && (
            <button
              type="button"
              disabled={updating}
              onClick={handleDelete}
              title="Usuń zgłoszenie"
              className="p-1.5 text-slate-400 hover:text-rose-600 hover:bg-rose-50 rounded-lg transition"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Sekcja Komentarzy (Etap IV - Funkcja 1) */}
      <div className="pt-3 border-t border-slate-100 space-y-2.5">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold text-slate-700 flex items-center gap-1.5">
            <MessageSquare className="w-3.5 h-3.5 text-blue-600" />
            Komentarze ({comments.length})
          </h3>
          {isClosed && (
            <span className="text-[11px] font-medium text-amber-700 bg-amber-50 px-2 py-0.5 rounded border border-amber-200">
              Zgłoszenie zamknięte – komentowanie zablokowane
            </span>
          )}
        </div>

        {/* Lista komentarzy */}
        {comments.length === 0 ? (
          <p className="text-xs text-slate-400 italic">
            Brak komentarzy. Dodaj pierwszy komentarz poniżej.
          </p>
        ) : (
          <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
            {comments.map((comment) => (
              <div
                key={comment.id}
                className="p-2.5 rounded-xl bg-slate-50 border border-slate-200/80 text-xs space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <span className="font-bold text-slate-800">{comment.author_username}</span>
                    <span
                      className={`text-[10px] font-semibold px-1.5 py-0.2 rounded ${
                        comment.author_role === 'admin'
                          ? 'bg-purple-100 text-purple-700'
                          : 'bg-blue-100 text-blue-700'
                      }`}
                    >
                      {comment.author_role === 'admin' ? 'Opiekun' : 'Uczeń'}
                    </span>
                  </div>
                  <span className="text-[10px] text-slate-400">
                    {new Date(comment.created_at).toLocaleString('pl-PL')}
                  </span>
                </div>
                <p className="text-slate-700 break-words">{comment.content}</p>
              </div>
            ))}
          </div>
        )}

        {/* Komunikat błędu serwera (np. reguła zamkniętego zgłoszenia lub brak uprawnień) */}
        {commentError && (
          <div
            data-testid={`comment-error-${ticket.id}`}
            className="p-2.5 rounded-xl bg-rose-50 border border-rose-300 text-rose-800 text-xs flex items-start gap-2"
          >
            <AlertCircle className="w-4 h-4 text-rose-600 flex-shrink-0 mt-0.5" />
            <div>
              <strong className="font-bold block">Operacja odrzucona przez serwer:</strong>
              <span>{commentError}</span>
            </div>
          </div>
        )}

        {/* Formularz dodawania komentarza (dla właściciela lub admina) */}
        {(isAdmin || isOwner) && (
          <form onSubmit={handleCommentSubmit} className="flex gap-2 items-center pt-1">
            <input
              type="text"
              value={commentText}
              onChange={(e) => {
                setCommentText(e.target.value);
                if (commentError) setCommentError(null);
              }}
              placeholder={
                isClosed
                  ? 'Zgłoszenie zamknięte (próba zapisu zostanie odrzucona)...'
                  : 'Napisz komentarz do zgłoszenia...'
              }
              data-testid={`comment-input-${ticket.id}`}
              maxLength={1000}
              className="flex-1 bg-slate-50 border border-slate-300 rounded-xl px-3 py-1.5 text-xs text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:bg-white transition"
            />
            <button
              type="submit"
              disabled={commentSubmitting}
              data-testid={`comment-submit-${ticket.id}`}
              className="inline-flex items-center gap-1 px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-semibold shadow-sm transition active:scale-95 disabled:opacity-50 whitespace-nowrap"
            >
              <Send className="w-3 h-3" />
              Dodaj komentarz
            </button>
          </form>
        )}
      </div>
    </article>
  );
}
