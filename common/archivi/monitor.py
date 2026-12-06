"""Monitor convenzioni (Archivi, AURA 29/11/2026).

L'utente registra pagine web da sorvegliare (listini, convenzioni Intercent-ER/Consip, indici
ISTAT mensili...). Ogni notte il worker scarica le pagine attive, ne estrae il testo visibile
(senza script, stili e spazi), ne calcola l'impronta SHA-256 e, se è cambiata rispetto al
controllo precedente, scrive le righe cambiate e accoda un'email ai destinatari della pagina
(coda notifiche_email, common/posta.py). "Controlla ora" segna la pagina e il worker la
controlla al giro di manutenzione successivo (entro un minuto).

Il primo controllo registra l'impronta senza avvisare. Se l'utente indica un `filtro` (testo),
si confronta solo il tratto di pagina da quella parola in poi (es. "Indici mensili"), per non
ricevere avvisi per banner e date che cambiano ogni giorno.

Gli indirizzi li inserisce l'utente: lo scaricamento passa da common/rete.py (protezione SSRF,
06/12/2026): solo http/https verso siti pubblici, reindirizzamenti seguiti a mano e verificati
uno per uno, niente indirizzi della rete interna (servizi Docker, database, 10.x, 169.254.x...).
"""

from __future__ import annotations

import difflib
import hashlib
import logging
import os
import re
from datetime import datetime, time, timedelta
from html.parser import HTMLParser

import httpx
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from common import posta, rete
from common.models import Base, Ente, nuovo_id

log = logging.getLogger("archivi.monitor")

# ora dopo la quale parte il controllo notturno (una volta al giorno per pagina)
ORA_NOTTURNA = time(int(os.environ.get("MONITOR_ORA", "2")), 0)
MAX_TESTO = 200_000  # caratteri di testo conservati per il confronto
MAX_RIGHE_EMAIL = 40
MAX_BYTE = rete.MAX_BYTE  # dimensione massima di una pagina o di un file sorvegliato
TIMEOUT = 60
UTENTE_AGENTE = "AURA-monitor/1.0 (+ufficio tecnico)"


class PaginaMonitorata(Base):
    __tablename__ = "monitor_pagine"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=nuovo_id)
    ente_id: Mapped[str] = mapped_column(ForeignKey("enti.id", ondelete="CASCADE"))
    titolo: Mapped[str] = mapped_column(String(200))
    url: Mapped[str] = mapped_column(String(1000))
    filtro: Mapped[str | None] = mapped_column(String(200))
    destinatari: Mapped[str | None] = mapped_column(Text)  # indirizzi separati da virgola/a capo
    note: Mapped[str | None] = mapped_column(Text)
    attiva: Mapped[bool] = mapped_column(Boolean, default=True)
    da_controllare: Mapped[bool] = mapped_column(Boolean, default=True)  # "Controlla ora" / nuova
    impronta: Mapped[str | None] = mapped_column(String(64))
    testo: Mapped[str | None] = mapped_column(Text().with_variant(Text(length=16_777_215), "mysql"))
    ultimo_controllo: Mapped[datetime | None] = mapped_column(DateTime)
    ultima_modifica: Mapped[datetime | None] = mapped_column(DateTime)
    ultimo_esito: Mapped[str | None] = mapped_column(String(20))  # INVARIATA, CAMBIATA, PRIMA, ERRORE
    ultimo_errore: Mapped[str | None] = mapped_column(Text)
    differenze: Mapped[str | None] = mapped_column(Text)  # righe cambiate dell'ultima modifica
    modifiche: Mapped[int] = mapped_column(Integer, default=0)
    creata_da: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# --- testo e confronto ---------------------------------------------------------------------


class _Testo(HTMLParser):
    SALTA = {"script", "style", "noscript", "template", "svg", "head"}
    BLOCCHI = {"p", "div", "br", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "section",
               "article", "table", "ul", "ol", "dd", "dt", "header", "footer", "a"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parti: list[str] = []
        self._salta = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SALTA:
            self._salta += 1
        elif tag in self.BLOCCHI:
            self.parti.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SALTA and self._salta:
            self._salta -= 1
        elif tag in self.BLOCCHI:
            self.parti.append("\n")

    def handle_data(self, data):
        if not self._salta:
            self.parti.append(data)


def testo_visibile(html: str) -> str:
    """Testo visibile della pagina, una riga per blocco, spazi compressi, righe vuote tolte."""
    p = _Testo()
    p.feed(html)
    p.close()
    righe = (re.sub(r"\s+", " ", r).strip() for r in "".join(p.parti).split("\n"))
    return "\n".join(r for r in righe if r)


def applica_filtro(testo: str, filtro: str | None) -> str:
    """Il tratto di testo dal filtro in poi (senza distinguere maiuscole); tutto se assente."""
    if not filtro:
        return testo
    i = testo.lower().find(filtro.strip().lower())
    return testo[i:] if i >= 0 else testo


def impronta(testo: str) -> str:
    return hashlib.sha256(testo.encode("utf-8")).hexdigest()


def differenze(prima: str, dopo: str, massimo: int = MAX_RIGHE_EMAIL) -> str:
    """Righe tolte (-) e aggiunte (+), al massimo `massimo`."""
    righe = [r for r in difflib.unified_diff(prima.splitlines(), dopo.splitlines(), lineterm="", n=0)
             if r[:1] in "+-" and not r.startswith(("+++", "---"))]
    if len(righe) > massimo:
        righe = righe[:massimo] + [f"... e altre {len(righe) - massimo} righe"]
    return "\n".join(righe)


def destinatari(testo: str | None) -> list[str]:
    return [d.strip() for d in re.split(r"[,;\s]+", testo or "") if d.strip()]


# --- controllo -----------------------------------------------------------------------------


def da_controllare_ora(p: PaginaMonitorata, adesso: datetime) -> bool:
    """Segnata (nuova o "Controlla ora"), oppure passata l'ora notturna e non ancora controllata oggi."""
    if not p.attiva:
        return False
    if p.da_controllare:
        return True
    soglia = datetime.combine(adesso.date(), ORA_NOTTURNA)
    return adesso >= soglia and (p.ultimo_controllo is None or p.ultimo_controllo < soglia)


async def scarica(http: httpx.AsyncClient, url: str) -> str:
    """Testo da confrontare. Solleva rete.UrlNonConsentito (ValueError) per gli indirizzi
    interni, anche se raggiunti con un reindirizzamento, e ValueError per le risposte di errore."""
    r = await rete.scarica(http, url, timeout=TIMEOUT, max_byte=MAX_BYTE,
                           intestazioni={**rete.INTESTAZIONI, "User-Agent": UTENTE_AGENTE})  # fmt: skip
    if r.stato >= 400:
        raise ValueError(f"Il sito ha risposto con l'errore HTTP {r.stato}")
    tipo = r.tipo
    if "html" in tipo or "xml" in tipo or not tipo:
        return testo_visibile(r.testo())
    if tipo.startswith("text/"):
        return r.testo()
    # file (PDF, XLSX...): si confronta l'impronta dei byte
    return f"[file {tipo}, {len(r.contenuto)} byte, sha256 {hashlib.sha256(r.contenuto).hexdigest()}]"


async def controlla(sessione: AsyncSession, p: PaginaMonitorata, http: httpx.AsyncClient,
                    adesso: datetime | None = None) -> str:
    """Controlla una pagina, aggiorna i campi e accoda l'email se è cambiata. Restituisce l'esito."""
    adesso = adesso or datetime.now().replace(microsecond=0)
    p.da_controllare = False
    p.ultimo_controllo = adesso
    try:
        nuovo = applica_filtro(await scarica(http, p.url), p.filtro)[:MAX_TESTO]
    except (httpx.HTTPError, ValueError) as e:
        p.ultimo_esito, p.ultimo_errore = "ERRORE", str(e)[:2000] or e.__class__.__name__
        return p.ultimo_esito
    p.ultimo_errore = None
    firma = impronta(nuovo)
    if p.impronta is None:
        p.ultimo_esito = "PRIMA"
    elif firma == p.impronta:
        p.ultimo_esito = "INVARIATA"
    else:
        p.ultimo_esito = "CAMBIATA"
        p.ultima_modifica = adesso
        p.modifiche = (p.modifiche or 0) + 1
        p.differenze = differenze(p.testo or "", nuovo)
        await _avvisa(sessione, p)
    p.impronta, p.testo = firma, nuovo
    return p.ultimo_esito


async def _avvisa(sessione: AsyncSession, p: PaginaMonitorata) -> int:
    ente = await sessione.get(Ente, p.ente_id)
    a = destinatari(p.destinatari)
    if ente is None or not a:
        return 0
    testo = (f"La pagina «{p.titolo}» sorvegliata da AURA è cambiata.\n\n{p.url}\n\n"
             f"Righe cambiate (- tolte, + aggiunte):\n\n{p.differenze or '(differenze non disponibili)'}\n\n"
             "Archivi > Monitor convenzioni per vedere lo storico o sospendere il controllo.")
    return posta.accoda(sessione, ente, a, f"[AURA] Cambiata: {p.titolo}", testo, origine=f"monitor:{p.id}")


async def controlla_dovute(sessionmaker: async_sessionmaker[AsyncSession], http: httpx.AsyncClient | None = None,
                           adesso: datetime | None = None) -> dict[str, int]:
    """Giro del worker: controlla le pagine dovute (segnate, o notturne non ancora fatte oggi)."""
    adesso = adesso or datetime.now().replace(microsecond=0)
    esiti: dict[str, int] = {}
    proprio = http is None
    # reindirizzamenti seguiti a mano da rete.scarica; nessun proxy (vedi common/rete.py)
    http = http or httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=False)
    try:
        async with sessionmaker() as s:
            pagine = (await s.scalars(select(PaginaMonitorata).where(
                PaginaMonitorata.attiva.is_(True),
                or_(PaginaMonitorata.da_controllare.is_(True), PaginaMonitorata.ultimo_controllo.is_(None),
                    PaginaMonitorata.ultimo_controllo < adesso - timedelta(hours=1))))).all()
            for p in pagine:
                if not da_controllare_ora(p, adesso):
                    continue
                esito = await controlla(s, p, http, adesso)
                esiti[esito] = esiti.get(esito, 0) + 1
                await s.commit()
    finally:
        if proprio:
            await http.aclose()
    return esiti
