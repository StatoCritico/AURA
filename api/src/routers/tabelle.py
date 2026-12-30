"""Scaricamento di una tabella qualsiasi dell'interfaccia (regola dell'utente del 23/12/2026: ogni finestra
che mostra una tabella permette di scaricarla in xlsx, ods o csv a chi ha il permesso «Usa»).

`POST /api/v1/tabelle/scarica` con {voce, titolo, formato, intestazioni[], righe[][]}: l'app manda le righe
che ha già letto con i suoi permessi e riceve il file. Le tabelle paginate o troppo grandi hanno
un'esportazione loro sul server (es. /patrimonio/<tabella>/esporta, /registro-ia/esporta).

[voce] è la chiave della voce del menu che contiene la tabella (common/gruppi.py) e serve `usa`; le finestre
fuori dalle voci (menu dell'utente) mandano `home`. I numeri JSON restano numeri, le date (AAAA-MM-GG o
GG/MM/AAAA, anche con l'ora) diventano date vere, i testi che sembrano formule restano testi (fogli.py).
Codici, CIG e telefoni sono testi: non si trasformano in numeri.
"""

from __future__ import annotations

import asyncio
import re
import unicodedata
from datetime import date, datetime
from http import HTTPStatus
from typing import Any, Literal

from flask import Blueprint
from pydantic import BaseModel, Field

from auth.gruppi import verifica_voce
from common import gruppi as G
from common.models import Ruolo
from common.patrimonio import fogli
from deps import autenticato, utente
from web import ErroreApi, allegato, corpo

bp = Blueprint("tabelle", __name__, url_prefix="/api/v1/tabelle")

# elenchi di persone: li scarica solo l'amministratore (utente, 23/12/2026); chi ha «Usa» li può vedere e modificare
VOCI_SOLO_ADMIN = frozenset({"amministrazione.rup", "amministrazione.utenti", "amministrazione.gruppi"})

MAX_RIGHE = fogli.MAX_RIGHE
MAX_COLONNE = 100
MAX_CELLE = 300_000  # oltre, il file .ods richiederebbe più del tempo di una richiesta

_ISO = re.compile(r"\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?)?")
_ITALIANA = re.compile(r"(\d{2})/(\d{2})/(\d{4})(?: (\d{2}):(\d{2}))?")
_NEGATIVO = re.compile(r"-(0|[1-9]\d{0,14})(?:[.,](\d{1,10}))?")


class TabellaIn(BaseModel):
    voce: str = Field(max_length=60)
    titolo: str = Field(min_length=1, max_length=200)
    formato: Literal["xlsx", "ods", "csv"]
    intestazioni: list[str] = Field(min_length=1)
    righe: list[list[Any]]
    persone: bool = False  # elenco di persone fuori dalle voci di VOCI_SOLO_ADMIN


def valore(v: Any) -> Any:
    """Il valore di una cella: date e numeri negativi scritti come testo diventano date e numeri."""
    if not isinstance(v, str):
        if v is None or isinstance(v, bool | int | float):
            return v
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Le celle possono contenere solo testi, numeri, sì/no o niente")
    try:
        if _ISO.fullmatch(v):
            if len(v) == 10:
                return date.fromisoformat(v)
            d = datetime.fromisoformat(v)
            return (d.astimezone().replace(tzinfo=None) if d.tzinfo else d).replace(microsecond=0)
        if m := _ITALIANA.fullmatch(v):
            g, mese, anno, ora, minuti = m.groups()
            return date(int(anno), int(mese), int(g)) if ora is None else datetime(int(anno), int(mese), int(g), int(ora), int(minuti))
    except ValueError:  # non è una data vera (es. 31/02/2026): resta il testo
        return v
    if m := _NEGATIVO.fullmatch(v):
        return float(f"-{m[1]}.{m[2]}") if m[2] else int(v)
    return v


def nome_file(titolo: str) -> str:
    t = unicodedata.normalize("NFKD", titolo).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")[:80].strip("_") or "tabella"


def _troppo(messaggio: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"{messaggio}: restringi i filtri e riprova")


@bp.post("/scarica")
@autenticato(modulo=None)
async def scarica():
    d = corpo(TabellaIn)
    if d.voce not in G.VOCI or d.voce in G.RIGHE_MACRO:  # la riga «Macro» non è una pagina
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Voce del menu sconosciuta: {d.voce}")
    await verifica_voce(d.voce, G.USA)
    if (d.persone or d.voce in VOCI_SOLO_ADMIN) and Ruolo.ADMIN not in (utente().ruoli or []):
        raise ErroreApi(HTTPStatus.FORBIDDEN, "Gli elenchi di persone li scarica solo l'amministratore")
    colonne = len(d.intestazioni)
    if colonne > MAX_COLONNE:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Troppe colonne: al massimo {MAX_COLONNE}")
    if len(d.righe) > MAX_RIGHE:
        raise _troppo(f"Troppe righe da scaricare ({len(d.righe)}, al massimo {MAX_RIGHE})")
    if len(d.righe) * colonne > MAX_CELLE:
        raise _troppo(f"Tabella troppo grande ({len(d.righe)} righe per {colonne} colonne, al massimo {MAX_CELLE} celle)")
    if any(len(r) > colonne for r in d.righe):
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Una riga ha più celle delle intestazioni")
    righe = [[valore(v) for v in r] for r in d.righe]
    contenuto = await asyncio.to_thread(fogli.scrivi, d.formato, d.intestazioni, righe, d.titolo)
    return allegato(contenuto, fogli.FORMATI[d.formato], f"{nome_file(d.titolo)}_{date.today():%Y%m%d}.{d.formato}")
