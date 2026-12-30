"""Errori del linguaggio macro, con messaggi per l'utente."""

from __future__ import annotations

import difflib


class ErroreSintassi(Exception):
    """Il testo della macro non è scritto bene: riga e colonna da 1."""

    def __init__(self, messaggio: str, riga: int, colonna: int = 1):
        super().__init__(messaggio)
        self.messaggio, self.riga, self.colonna = messaggio, riga, colonna

    def __str__(self) -> str:
        return f"riga {self.riga}, colonna {self.colonna}: {self.messaggio}"


class ErroreEsecuzione(Exception):
    """Errore durante l'esecuzione: `prova … se errore` lo può raccogliere. [stato]: codice HTTP dell'operazione, 0 per gli altri."""

    def __init__(self, messaggio: str, stato: int = 0):
        super().__init__(messaggio)
        self.messaggio, self.stato = messaggio, stato


class ErroreFatale(ErroreEsecuzione):
    """Limite superato, operazione vietata, `fallisci`: `prova` non lo raccoglie."""


class ErroreRisposta(Exception):
    """La risposta dell'utente non va bene (422) o riguarda una richiesta vecchia (409): lo stato non cambia."""

    def __init__(self, messaggio: str, stato: int = 422):
        super().__init__(messaggio)
        self.messaggio, self.stato = messaggio, stato


def forse(parola: str, note) -> str:
    """« Forse «x»?» se fra i nomi noti ce n'è uno simile."""
    simili = difflib.get_close_matches(parola, list(note), n=1, cutoff=0.6)
    return f" Forse «{simili[0]}»?" if simili else ""
