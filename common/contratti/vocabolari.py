"""Tabelle di riferimento di Contratti modificabili in AURA (18/12/2026, decisione dell'utente:
«nocobase va lasciato fuori, quindi le tabelle devono essere tutte modificabili in AURA»; e
«aura deve essere autonoma anche da bitrix24»). progettazione/aura_contratti.md, «Tabelle
modificabili, Global e Gare – 18/12/2026».

Per ogni tabella: campi scrivibili, controlli coerenti con i vincoli del database (lunghezze,
NOT NULL, chiavi uniche), e regole di chiusura:

- `tipi` (tipi_contratto): sigla, denominazione, note, attivo. Le sigle AQ, CA, GS e BG decidono il
  codice nei trigger (migrazione 0109) e le famiglie: non si rinominano né si chiudono, e nessun
  altro tipo può prenderle. Una sigla già usata da contratti non si cambia (cambierebbe la
  famiglia di quei contratti). «Elimina» chiude la validità (valido_al): niente si cancella.
- `classificazioni`: sigla, denominazione, criterio, ordine, note, attivo; sigla fissa se usata da
  contratti o interventi; si chiude.
- `codici` (codici_appalti, senza valido_al): codice, denominazione, date di vigenza, riferimento
  normativo e URN (se le colonne ci sono), note; si cancella solo se nessun contratto lo usa (e il
  database non ha altri collegamenti: un rifiuto del database torna come 409).
- `tipi-ruolo` (tipi_ruolo, colonne lette dallo schema reale): common/contratti/tipi_ruolo.py.
- `categorie`: non è una tabella ma il vincolo ck_contratti_categoria e la lettera del codice
  AAXNN (trigger): resta di sola lettura.

Le funzioni non fanno commit: lo fa il chiamante (con l'audit).
"""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.nocobase import scrittura
from common.nocobase.db import colonne_presenti, colonne_tabella
from common.nocobase.modelli import (
    SIGLA_AQ,
    SIGLA_BG,
    SIGLA_CA,
    SIGLA_GS,
    Classificazione,
    CodiceAppalti,
    Contratto,
    Intervento,
    TipoContratto,
)

# sigle che i trigger del codice e le famiglie usano: fisse
SIGLE_DI_SISTEMA = (SIGLA_AQ, SIGLA_CA, SIGLA_GS, SIGLA_BG)
_SIGLA = re.compile(r"^[A-Z0-9]{1,10}$")
TABELLE_MODIFICABILI = ("tipi", "classificazioni", "codici", "tipi-ruolo")
TABELLE_SOLA_LETTURA = {
    "categorie": "Le categorie sono la lettera del codice AAXNN: valori fissati dal vincolo ck_contratti_categoria "
                 "e dai trigger del codice del database (si cambiano solo con una migrazione)",
}  # fmt: skip


class ErroreVoce(ValueError):
    """Valore non valido (422) o, con `conflitto`, voce in uso o doppione (409)."""

    def __init__(self, messaggio: str, conflitto: bool = False):
        super().__init__(messaggio)
        self.conflitto = conflitto


# --- conversioni ------------------------------------------------------------------------------------


def _testo(dati: dict, campo: str, etichetta: str, massimo: int | None, obbligatorio: bool = False) -> str | None:
    v = dati.get(campo)
    v = None if v is None else str(v).strip() or None
    if v is None and obbligatorio:
        raise ErroreVoce(f"{etichetta}: obbligatorio")
    if v is not None and massimo and len(v) > massimo:
        raise ErroreVoce(f"{etichetta}: al massimo {massimo} caratteri")
    return v


def _sigla(dati: dict, campo: str = "sigla") -> str:
    v = (_testo(dati, campo, "Sigla", 10, obbligatorio=True) or "").upper()
    if not _SIGLA.match(v):
        raise ErroreVoce("Sigla: lettere maiuscole e cifre, senza spazi (al massimo 10)")
    return v


def _intero(dati: dict, campo: str, etichetta: str) -> int | None:
    v = dati.get(campo)
    if v in (None, ""):
        return None
    try:
        n = int(v)
    except (TypeError, ValueError) as e:
        raise ErroreVoce(f"{etichetta}: numero intero") from e
    if not -32768 <= n <= 32767:
        raise ErroreVoce(f"{etichetta}: fuori dall'intervallo ammesso")
    return n


def _data(dati: dict, campo: str, etichetta: str) -> date | None:
    v = dati.get(campo)
    if v in (None, ""):
        return None
    if isinstance(v, date):
        return v
    testo = str(v).strip()[:10]
    for forma in (r"^(\d{4})-(\d{2})-(\d{2})$", r"^(\d{2})/(\d{2})/(\d{4})$"):
        if m := re.match(forma, testo):
            g = m.groups()
            try:
                return date(int(g[0]), int(g[1]), int(g[2])) if len(g[0]) == 4 else date(int(g[2]), int(g[1]), int(g[0]))
            except ValueError:
                break
    raise ErroreVoce(f"{etichetta}: data non valida (gg/mm/aaaa)")


def _attivo(dati: dict) -> bool | None:
    v = dati.get("attivo")
    if v is None:
        return None
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "si", "sì", "vero")
    return bool(v)


def _solo(dati: dict, ammessi: tuple[str, ...]) -> None:
    estranei = sorted(set(dati) - set(ammessi) - {"id"})
    if estranei:
        raise ErroreVoce(f"Campi non modificabili: {', '.join(estranei)}")


# --- tipi di contratto --------------------------------------------------------------------------------

CAMPI_TIPI = ("sigla", "denominazione", "nome", "codice", "note", "attivo", "macro")


async def _contratti_del_tipo(s: AsyncSession, tipo_id: int) -> int:
    return await s.scalar(select(func.count(Contratto.id)).where(Contratto.tipo_contratto_id == tipo_id)) or 0


async def _sigla_libera(s: AsyncSession, modello, sigla: str, escluso: int | None = None) -> None:
    q = select(modello.id).where(func.upper(modello.sigla) == sigla)
    if escluso is not None:
        q = q.where(modello.id != escluso)
    if await s.scalar(q) is not None:
        raise ErroreVoce(f"Sigla {sigla} già usata (anche da una voce chiusa)", conflitto=True)


def _alias(dati: dict) -> dict:
    """Nomi dell'app (codice/nome) come sigla/denominazione; la colonna calcolata «macro» si ignora."""
    d = dict(dati)
    d.pop("macro", None)
    if "codice" in d and "sigla" not in d:
        d["sigla"] = d.pop("codice")
    if "nome" in d and "denominazione" not in d:
        d["denominazione"] = d.pop("nome")
    d.pop("codice", None)
    d.pop("nome", None)
    return d


async def nuovo_tipo(s: AsyncSession, dati: dict, utente: str) -> int:
    _solo(dati, CAMPI_TIPI)
    d = _alias(dati)
    sigla = _sigla(d)
    await _sigla_libera(s, TipoContratto, sigla)
    campi = {"sigla": sigla, "denominazione": _testo(d, "denominazione", "Denominazione", 100, obbligatorio=True),
             "note": _testo(d, "note", "Note", None)}  # fmt: skip
    if _attivo(d) is False:
        campi["valido_al"] = date.today()
    return await scrittura.inserisci(s, TipoContratto, utente, campi)


async def modifica_tipo(s: AsyncSession, t: TipoContratto, dati: dict, utente: str) -> list[str]:
    _solo(dati, CAMPI_TIPI)
    d = _alias(dati)
    cambiati = []
    if "sigla" in d:
        sigla = _sigla(d)
        if sigla != (t.sigla or "").upper():
            if (t.sigla or "").upper() in SIGLE_DI_SISTEMA:
                raise ErroreVoce(f"La sigla {t.sigla} decide il codice e la famiglia dei contratti: non si cambia", conflitto=True)
            if sigla in SIGLE_DI_SISTEMA:
                raise ErroreVoce(f"La sigla {sigla} è riservata (accordi quadro, applicativi, global service, gare)", conflitto=True)
            if n := await _contratti_del_tipo(s, t.id):
                raise ErroreVoce(f"Tipo usato da {n} contratti: la sigla non si cambia (cambierebbe la loro sottovoce)",
                                 conflitto=True)  # fmt: skip
            await _sigla_libera(s, TipoContratto, sigla, escluso=t.id)
            t.sigla = sigla
            cambiati.append("sigla")
    if "denominazione" in d:
        t.denominazione = _testo(d, "denominazione", "Denominazione", 100, obbligatorio=True)
        cambiati.append("denominazione")
    if "note" in d:
        t.note = _testo(d, "note", "Note", None)
        cambiati.append("note")
    if (attivo := _attivo(d)) is not None:
        if not attivo and (t.sigla or "").upper() in SIGLE_DI_SISTEMA:
            raise ErroreVoce(f"Il tipo {t.sigla} serve ai trigger del codice: non si chiude", conflitto=True)
        t.valido_al = None if attivo else (t.valido_al or date.today())
        cambiati.append("attivo")
    if cambiati:
        scrittura.segna_modifica(t, utente)
    return cambiati


async def chiudi_tipo(s: AsyncSession, t: TipoContratto, utente: str) -> None:
    if (t.sigla or "").upper() in SIGLE_DI_SISTEMA:
        raise ErroreVoce(f"Il tipo {t.sigla} serve ai trigger del codice: non si chiude", conflitto=True)
    scrittura.chiudi(t, utente)


# --- classificazioni ----------------------------------------------------------------------------------

CAMPI_CLASSIFICAZIONI = ("sigla", "denominazione", "nome", "codice", "criterio", "ordine", "note", "attivo")


async def _uso_classificazione(s: AsyncSession, c_id: int) -> int:
    n = 0
    if "classificazione_id" in await colonne_presenti(s, Contratto):
        n += await s.scalar(select(func.count(Contratto.id)).where(Contratto.classificazione_id == c_id)) or 0
    if await colonne_tabella(s, "interventi"):
        n += await s.scalar(select(func.count(Intervento.id)).where(Intervento.classificazione_id == c_id)) or 0
    return n


async def nuova_classificazione(s: AsyncSession, dati: dict, utente: str) -> int:
    _solo(dati, CAMPI_CLASSIFICAZIONI)
    d = _alias(dati)
    sigla = _sigla(d)
    await _sigla_libera(s, Classificazione, sigla)
    campi = {"sigla": sigla, "denominazione": _testo(d, "denominazione", "Denominazione", 100, obbligatorio=True),
             "criterio": _testo(d, "criterio", "Criterio", None), "ordine": _intero(d, "ordine", "Ordine"),
             "note": _testo(d, "note", "Note", None)}  # fmt: skip
    if _attivo(d) is False:
        campi["valido_al"] = date.today()
    return await scrittura.inserisci(s, Classificazione, utente, campi)


async def modifica_classificazione(s: AsyncSession, c: Classificazione, dati: dict, utente: str) -> list[str]:
    _solo(dati, CAMPI_CLASSIFICAZIONI)
    d = _alias(dati)
    cambiati = []
    if "sigla" in d:
        sigla = _sigla(d)
        if sigla != (c.sigla or "").upper():
            if n := await _uso_classificazione(s, c.id):
                raise ErroreVoce(f"Classificazione usata da {n} contratti o interventi: la sigla non si cambia", conflitto=True)
            await _sigla_libera(s, Classificazione, sigla, escluso=c.id)
            c.sigla = sigla
            cambiati.append("sigla")
    for campo, etichetta, massimo, obbl in (("denominazione", "Denominazione", 100, True), ("criterio", "Criterio", None, False),
                                            ("note", "Note", None, False)):  # fmt: skip
        if campo in d:
            setattr(c, campo, _testo(d, campo, etichetta, massimo, obbl))
            cambiati.append(campo)
    if "ordine" in d:
        c.ordine = _intero(d, "ordine", "Ordine")
        cambiati.append("ordine")
    if (attivo := _attivo(d)) is not None:
        c.valido_al = None if attivo else (c.valido_al or date.today())
        cambiati.append("attivo")
    if cambiati:
        scrittura.segna_modifica(c, utente)
    return cambiati


# --- codici degli appalti -----------------------------------------------------------------------------

# nome dell'app -> colonna (l'app usa ancora ccnn e vigenza_*)
_CODICI_ALIAS = {"ccnn": "codice", "vigenza_inizio": "vigente_dal", "vigenza_fine": "vigente_al"}
CAMPI_CODICI = ("codice", "denominazione", "vigente_dal", "vigente_al", "riferimento_normativo", "urn_normattiva", "note")


def _codici_campi(dati: dict) -> dict:
    d = {_CODICI_ALIAS.get(k, k): v for k, v in dati.items() if k != "id"}
    _solo(d, CAMPI_CODICI)
    return d


async def _valori_codice(s: AsyncSession, d: dict, attuale: CodiceAppalti | None) -> dict[str, Any]:
    presenti = set(await colonne_presenti(s, CodiceAppalti))
    v: dict[str, Any] = {}
    for campo, etichetta, massimo in (("codice", "Codice", 255), ("denominazione", "Denominazione", 255),
                                      ("riferimento_normativo", "Riferimento normativo", 255),
                                      ("urn_normattiva", "URN Normattiva", 255), ("note", "Note", None)):  # fmt: skip
        if campo in d:
            if campo not in presenti:
                raise ErroreVoce(f"{etichetta}: colonna assente nella tabella dei codici dell'archivio")
            v[campo] = _testo(d, campo, etichetta, massimo, obbligatorio=campo == "codice")
    for campo, etichetta in (("vigente_dal", "Vigente dal"), ("vigente_al", "Vigente fino al")):
        if campo in d:
            v[campo] = _data(d, campo, etichetta)
    if attuale is None and not v.get("codice"):
        raise ErroreVoce("Codice: obbligatorio")
    dal = v.get("vigente_dal", attuale.vigente_dal if attuale else None)
    al = v.get("vigente_al", attuale.vigente_al if attuale else None)
    if dal and al and al < dal:
        raise ErroreVoce("La fine della vigenza precede l'inizio")
    if v.get("codice"):
        q = select(CodiceAppalti.id).where(func.upper(CodiceAppalti.codice) == v["codice"].upper())
        if attuale is not None:
            q = q.where(CodiceAppalti.id != attuale.id)
        if await s.scalar(q) is not None:
            raise ErroreVoce(f"Codice {v['codice']} già presente", conflitto=True)
    return v


async def nuovo_codice(s: AsyncSession, dati: dict, utente: str) -> int:
    v = await _valori_codice(s, _codici_campi(dati), None)
    return await scrittura.inserisci(s, CodiceAppalti, utente, v)


async def modifica_codice(s: AsyncSession, c: CodiceAppalti, dati: dict, utente: str) -> list[str]:
    v = await _valori_codice(s, _codici_campi(dati), c)
    if v:
        await scrittura.aggiorna_campi(s, CodiceAppalti, c.id, utente, v)
    return sorted(v)


async def elimina_codice(s: AsyncSession, c: CodiceAppalti) -> None:
    """La tabella non ha valido_al: si cancella, ma solo se nessun contratto usa il codice."""
    if "codice_appalti_id" in await colonne_presenti(s, Contratto):
        n = await s.scalar(select(func.count(Contratto.id)).where(Contratto.codice_appalti_id == c.id)) or 0
        if n:
            raise ErroreVoce(f"Codice assegnato a {n} contratti: non si elimina (si può chiudere con «Vigente fino al»)",
                             conflitto=True)  # fmt: skip
    await s.execute(delete(CodiceAppalti.__table__).where(CodiceAppalti.__table__.c.id == c.id))
