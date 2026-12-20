"""Wysyłanie powiadomień do właścicieli pacjentów kanałem SMS i/lub e-mail."""

import logging
from dataclasses import dataclass, field

logger = logging.getLogger("petcare.notifications")

SMS = "sms"
EMAIL = "email"
_CONTACT_KEYS = {SMS: "phone", EMAIL: "email"}


class MissingContactError(ValueError):
    """Właściciel nie ma żadnego kontaktu pasującego do wybranych kanałów."""


class NotificationChannel:
    """Interfejs kanału; prawdziwą bramkę SMS/SMTP implementuje aplikacja."""

    def send(self, recipient, message):
        raise NotImplementedError


@dataclass
class DispatchResult:
    sent: list = field(default_factory=list)      # kanały, które wysłały wiadomość
    skipped: list = field(default_factory=list)   # kanały bez kontaktu u właściciela
    failed: dict = field(default_factory=dict)    # kanał -> opis błędu wysyłki


class NotificationDispatcher:
    """Kieruje wiadomość do kanałów na podstawie kontaktu właściciela.

    contact: {"phone": "...", "email": "..."} - brakujące lub puste pola
    oznaczają brak kontaktu w danym kanale. Błąd jednego kanału nie blokuje
    pozostałych; jeśli żaden kanał nie ma adresata, zgłaszany jest
    MissingContactError, a jeśli wszystkie próby wysyłki zawiodły -
    RuntimeError.
    """

    def __init__(self, sms_channel, email_channel):
        self._channels = {SMS: sms_channel, EMAIL: email_channel}

    def dispatch(self, contact, message, channels=(SMS, EMAIL)):
        if not str(message).strip():
            raise ValueError("Treść powiadomienia nie może być pusta.")
        unknown = [name for name in channels if name not in self._channels]
        if unknown:
            raise ValueError(f"Nieznany kanał: {unknown[0]!r}")

        contact = contact or {}
        result = DispatchResult()
        for name in channels:
            recipient = str(contact.get(_CONTACT_KEYS[name]) or "").strip()
            if not recipient:
                result.skipped.append(name)
                continue
            try:
                self._channels[name].send(recipient, message)
            except Exception as error:  # awaria bramki nie może zatrzymać reszty
                logger.error("Kanał %s nie wysłał wiadomości: %r", name, error)
                result.failed[name] = f"{type(error).__name__}: {error}"
            else:
                result.sent.append(name)

        if len(result.skipped) == len(channels):
            raise MissingContactError("Brak kontaktu (telefon/e-mail) właściciela.")
        if not result.sent:
            raise RuntimeError(f"Nie udało się wysłać powiadomienia: {result.failed}")
        return result
