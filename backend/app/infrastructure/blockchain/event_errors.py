from __future__ import annotations


class EventListenerError(Exception):
    """Errore base del Blockchain Event Listener e del relativo pipeline di eventi."""


class CheckpointError(EventListenerError):
    """Checkpoint mancante, non valido o non coerente con il contesto."""


class ChainReorgOrResetError(EventListenerError):
    """Hash del blocco discordante, checkpoint oltre la testa o reset della chain."""


class EventDecodingError(EventListenerError):
    """Evento applicativo sconosciuto o non decodificabile."""


class EventDispatchError(EventListenerError):
    """Errore durante la correlazione o l'elaborazione di un evento in handler."""


class EventPersistenceError(EventListenerError):
    """Errore durante la transazione SQLite di indicizzazione/checkpoint."""
