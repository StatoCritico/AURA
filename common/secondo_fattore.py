"""AURA – secondo fattore TOTP (S1, progettazione/mikeoss_accesso.md).

Obbligatorio solo per gli amministratori (ruolo ADMIN, cioè il gruppo Admin o un utente senza
gruppo con il ruolo ADMIN): per tutti gli altri l'accesso resta con utente e password (o
Keycloak). Qui solo la parte senza database e senza web: segreto, codice QR, verifica dei codici
a 6 cifre (RFC 6238, passi di 30 secondi, finestra di ±1 passo, codice già usato rifiutato) e
codici di recupero monouso (si salvano solo le impronte). Idea ripresa da MikeOSS
(backend/src/modules/user/user.mfa.ts), riscritta in Python con pyotp e segno.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import io
import re
import secrets
import time
from datetime import datetime

import pyotp
import segno

from common.models import Ruolo, User

CIFRE = 6
PERIODO = 30  # secondi di un passo
FINESTRA = 1  # passi accettati prima e dopo quello attuale
NUMERO_CODICI_RECUPERO = 10
# 32 caratteri senza quelli che si confondono (0/O, 1/I/L): 5 bit per carattere, 16 caratteri
# = 80 bit, abbastanza perché bastino le impronte SHA-256 senza sale
_ALFABETO = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_LUNGHEZZA_RECUPERO = 16
_SOLO_CIFRE = re.compile(r"\d{%d}" % CIFRE)
# orologio dei codici (secondi dall'epoca), sostituibile nei test
orologio = time.time


def amministratore(user: User) -> bool:
    """L'utente deve usare il secondo fattore: ha il ruolo ADMIN (Admin di AURA)."""
    return Ruolo.ADMIN in (user.ruoli or [])


def emittente(nome_ente: str | None) -> str:
    """Nome mostrato dall'app di autenticazione: «AURA – <nome ente>»."""
    nome = (nome_ente or "").strip()
    return f"AURA – {nome}" if nome else "AURA"


def nuovo_segreto() -> str:
    """Segreto casuale in base32 (160 bit), da salvare cifrato."""
    return pyotp.random_base32(32)


def segreto_leggibile(segreto: str) -> str:
    """Il segreto a gruppi di 4 caratteri, per l'inserimento manuale nell'app."""
    return " ".join(segreto[i : i + 4] for i in range(0, len(segreto), 4))


def uri(segreto: str, account: str, nome_emittente: str) -> str:
    """Indirizzo otpauth:// del codice QR (Google Authenticator, Microsoft Authenticator,
    FreeOTP, Aegis...)."""
    return pyotp.TOTP(segreto, digits=CIFRE, interval=PERIODO).provisioning_uri(
        name=account, issuer_name=nome_emittente
    )


def qr_png(testo: str) -> str:
    """Codice QR in PNG, codificato in base64 (segno, puro Python, senza Pillow)."""
    uscita = io.BytesIO()
    segno.make(testo, error="m").save(uscita, kind="png", scale=6, border=2)
    return base64.b64encode(uscita.getvalue()).decode()


def passo(adesso: datetime | float | None = None) -> int:
    """Numero del passo di 30 secondi dell'istante indicato (ora, se manca)."""
    if adesso is None:
        adesso = orologio()
    elif isinstance(adesso, datetime):
        adesso = adesso.timestamp()
    return int(adesso // PERIODO)


def codice(segreto: str, numero_passo: int) -> str:
    """Il codice a 6 cifre di un passo (per i test e per gli strumenti di diagnosi)."""
    return pyotp.TOTP(segreto, digits=CIFRE, interval=PERIODO).generate_otp(numero_passo)


def normalizza(testo: str) -> str:
    """Toglie spazi, trattini e punti; maiuscole (i codici di recupero)."""
    return re.sub(r"[^0-9A-Za-z]", "", testo or "").upper()


def sembra_totp(testo: str) -> bool:
    return bool(_SOLO_CIFRE.fullmatch(normalizza(testo)))


def verifica(segreto: str, testo: str, ultimo_passo: int | None,
             adesso: datetime | float | None = None) -> int | None:  # fmt: skip
    """Il passo del codice se è giusto (passo attuale ±1) e più recente dell'ultimo usato,
    altrimenti None: così lo stesso codice (o uno più vecchio) non vale due volte."""
    c = normalizza(testo)
    if not _SOLO_CIFRE.fullmatch(c):
        return None
    attuale = passo(adesso)
    totp = pyotp.TOTP(segreto, digits=CIFRE, interval=PERIODO)
    trovato = None
    for p in range(attuale - FINESTRA, attuale + FINESTRA + 1):
        # confronto a tempo costante su tutti i passi della finestra
        if hmac.compare_digest(totp.generate_otp(p), c) and trovato is None:
            trovato = p
    if trovato is None or (ultimo_passo is not None and trovato <= ultimo_passo):
        return None
    return trovato


# --- codici di recupero --------------------------------------------------------------------


def nuovi_codici_recupero(numero: int = NUMERO_CODICI_RECUPERO) -> list[str]:
    """Codici di recupero nella forma XXXX-XXXX-XXXX-XXXX, tutti diversi."""
    codici: list[str] = []
    while len(codici) < numero:
        grezzo = "".join(secrets.choice(_ALFABETO) for _ in range(_LUNGHEZZA_RECUPERO))
        testo = "-".join(grezzo[i : i + 4] for i in range(0, _LUNGHEZZA_RECUPERO, 4))
        if testo not in codici:
            codici.append(testo)
    return codici


def impronta(codice_recupero: str) -> str:
    """Impronta SHA-256 del codice di recupero normalizzato (è l'unica cosa che si salva)."""
    return hashlib.sha256(normalizza(codice_recupero).encode()).hexdigest()


def usa_codice_recupero(impronte: list[str] | None, testo: str) -> list[str] | None:
    """Le impronte rimaste se [testo] è uno dei codici non ancora usati (che si toglie),
    altrimenti None."""
    c = normalizza(testo)
    if len(c) != _LUNGHEZZA_RECUPERO:
        return None
    cercata = impronta(c)
    rimaste = list(impronte or [])
    for i, h in enumerate(rimaste):
        if hmac.compare_digest(h, cercata):
            del rimaste[i]
            return rimaste
    return None


def testo_codici(codici: list[str], nome_emittente: str, account: str, data: datetime | None = None) -> str:
    """Contenuto del file .txt dei codici di recupero (lo stesso che l'app fa scaricare)."""
    quando = (data or datetime.now()).strftime("%d/%m/%Y %H:%M")
    righe = [
        f"{nome_emittente} – codici di recupero del secondo fattore",
        f"Utente: {account} – generati il {quando}",
        "",
        "Ogni codice vale una sola volta, al posto del codice a 6 cifre dell'app di autenticazione.",
        "Conservali in un posto sicuro, separato dal telefono.",
        "",
        *codici,
    ]
    return "\n".join(righe) + "\n"
