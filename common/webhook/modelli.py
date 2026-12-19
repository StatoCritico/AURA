"""Modelli ORM di Archivi → Webhook (deploy/k8s/sql/0095_webhook.sql, progettazione/aura_bitrix.md).
Stessa Base di common/models.py (stesso metadata)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from common.models import Base, nuovo_id

BITRIX24 = "BITRIX24"
TIPI = {BITRIX24: "Bitrix24 (webhook in ingresso del portale)"}

ANTEPRIMA = "ANTEPRIMA"
APPLICA = "APPLICA"
MODALITA = (ANTEPRIMA, APPLICA)

# origine di un giro
MANUALE = "manuale"
DA_RUP = "rup"  # importazione o aggiornamento dei RUP con cambio di e-mail
DA_CONTRATTO = "contratto"  # RUP di un contratto cambiato da AURA
ORIGINI = (MANUALE, DA_RUP, DA_CONTRATTO)

IN_CODA, IN_CORSO, COMPLETATO, ERRORE = "IN_CODA", "IN_CORSO", "COMPLETATO", "ERRORE"

# indirizzo del webhook in ingresso: https://<portale>/rest/<utente>/<codice>/ (solo https)
FORMATO_URL = re.compile(r"^https://([A-Za-z0-9.-]+(?::\d{1,5})?)/rest/(\d+)/([A-Za-z0-9]{6,})/?$")
MASCHERA = "••••••"


def _adesso() -> datetime:
    return datetime.now().replace(microsecond=0)


def problema_url(url: str | None) -> str | None:
    """Motivo per cui l'indirizzo non è quello di un webhook in ingresso di Bitrix24 (None se va)."""
    if not url or not url.strip():
        return "Manca l'indirizzo del webhook"
    url = url.strip()
    if not url.lower().startswith("https://"):
        return "L'indirizzo del webhook deve cominciare con https://"
    if not FORMATO_URL.match(url):
        return "Indirizzo del webhook non riconosciuto: deve essere https://<portale>/rest/<utente>/<codice>/"
    return None


def normalizza_url(url: str) -> str:
    url = url.strip()
    return url if url.endswith("/") else url + "/"


def maschera_url(url: str) -> str:
    """Portale e utente del webhook; il codice segreto non si mostra mai."""
    m = FORMATO_URL.match(url.strip())
    if not m:
        return MASCHERA
    return f"https://{m.group(1)}/rest/{m.group(2)}/{MASCHERA}/"


def portale(url_mascherato: str | None) -> str | None:
    """Host del portale (dalla forma mascherata: niente segreti)."""
    return urlsplit(url_mascherato).hostname if url_mascherato else None


class Webhook(Base):
    """Webhook in uscita di un ente (Archivi → Webhook). L'indirizzo con il codice segreto è
    cifrato con CHIAVE_CIFRATURA e non esce mai dall'API né finisce nei log."""

    __tablename__ = "webhook"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    tipo: Mapped[str] = mapped_column(String(30), default=BITRIX24)
    nome: Mapped[str] = mapped_column(String(200))
    url_cifrato: Mapped[str | None] = mapped_column(Text)
    url_mascherato: Mapped[str | None] = mapped_column(String(300))
    attivo: Mapped[bool] = mapped_column(Boolean, default=False)
    esterno: Mapped[bool] = mapped_column(Boolean, default=True, server_default="1")
    mappatura: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    automatica: Mapped[bool] = mapped_column(Boolean, default=False)  # invio immediato dopo un cambio
    utenti_noti: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    ultima_prova: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_esito: Mapped[str | None] = mapped_column(String(20))
    ultimo_messaggio: Mapped[str | None] = mapped_column(Text)
    prova: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    creato_da: Mapped[str | None] = mapped_column(String(100))
    modificato_da: Mapped[str | None] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_adesso)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, default=_adesso, onupdate=_adesso)


class GiroWebhook(Base):
    """Un giro di sincronizzazione (registro e lavoro del worker)."""

    __tablename__ = "webhook_giri"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    webhook_id: Mapped[str] = mapped_column(ForeignKey("webhook.id", ondelete="CASCADE"))
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    utente: Mapped[str | None] = mapped_column(String(100))
    modalita: Mapped[str] = mapped_column(String(20))
    origine: Mapped[str] = mapped_column(String(20), default=MANUALE)
    stato: Mapped[str] = mapped_column(String(20), default=IN_CODA)
    conferma_uscita: Mapped[bool] = mapped_column(Boolean, default=False)
    richiesta: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    conteggi: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    errori: Mapped[list[Any] | None] = mapped_column(JSON)
    dettaglio: Mapped[list[Any] | None] = mapped_column(JSON)
    messaggio: Mapped[str | None] = mapped_column(Text)
    avviato_il: Mapped[datetime | None] = mapped_column(DateTime)
    completato_il: Mapped[datetime | None] = mapped_column(DateTime)
    # impostata dall'applicazione: con MySQL (senza RETURNING) il valore del server andrebbe riletto
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_adesso)


# --- mappatura ------------------------------------------------------------------------------
# Le regole sono quelle delle copie notturne (fuori da questo repository), che ogni notte scrivono
# già il RUP dei contratti da MySQL verso Bitrix24: AURA fa solo l'invio immediato e la verifica
# manuale, con gli stessi valori predefiniti, così i due scrittori danno lo stesso risultato.

TRATTATIVE = 2  # entityTypeId delle trattative (deal) nelle API crm.item.*
ENTITA_CONTRATTI = 1044  # processo intelligente «Contratti» delle copie notturne
CAMPO_RUP = "ufCrm13Rup"  # campo utente RUP dell'elemento
CAMPO_RESPONSABILE = "assignedById"  # Responsabile = RUP (D86)
# dominio obbligatorio delle e-mail dei RUP (es. «ente.it», come le copie notturne); vuoto = nessun controllo
DOMINIO_EMAIL = ""


def mappatura_predefinita() -> dict[str, Any]:
    return {"entity_type_id": ENTITA_CONTRATTI, "campi_rup": {CAMPO_RUP: True, CAMPO_RESPONSABILE: True},
            "multipli": [], "dominio": DOMINIO_EMAIL}  # fmt: skip


def mappatura(m: dict[str, Any] | None) -> dict[str, Any]:
    """La mappatura salvata completata con i valori predefiniti."""
    out = mappatura_predefinita()
    for k, v in (m or {}).items():
        if k in out:
            out[k] = v
    return out


def campi_attivi(m: dict[str, Any] | None) -> list[str]:
    return [c for c, attivo in (mappatura(m)["campi_rup"] or {}).items() if attivo and c]


def mappatura_completa(m: dict[str, Any] | None) -> bool:
    return problema_mappatura(m) is None


def problema_mappatura(m: dict[str, Any] | None) -> str | None:
    """Cosa manca alla mappatura dei campi (None se è completa)."""
    m = mappatura(m)
    e = m.get("entity_type_id")
    if not isinstance(e, int) or isinstance(e, bool) or e <= 0:
        return "Scegli l'entità di Bitrix24 che contiene i contratti"
    if not campi_attivi(m):
        return "Scegli almeno un campo di Bitrix24 in cui scrivere il RUP (campo di tipo utente)"
    return None


async def configurato(sessione, ente_id: str | None) -> bool:
    """Archivi → Webhook «configurata» (registro common/configurazione_voci.py del coordinatore):
    almeno un webhook Bitrix24 attivo, con l'indirizzo (chiave) salvato e la mappatura completa."""
    q = select(Webhook).where(Webhook.attivo.is_(True), Webhook.tipo == BITRIX24)
    if ente_id:
        q = q.where(Webhook.ente_id == ente_id)
    for w in (await sessione.scalars(q)).all():
        if w.url_cifrato and mappatura_completa(w.mappatura):
            return True
    return False
