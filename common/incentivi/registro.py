"""Incentivi tecnici – regole prima di salvare una riga dalla griglia (come common/affitti/registro.py)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from common.dati_ente.modelli import Contratto
from common.energia.registro import RegolaViolata
from common.incentivi import modelli as M
from common.incentivi import norme as N

_BLOCCATI = ("fondo_id", "persona_id", "funzione", "parte", "svolta_dal", "svolta_al")  # dopo l'attestazione
_FISSI = ("persona_id", "contratto_id", "funzione", "anno", "lordo", "oneri", "irap")  # di una riga nata da un prospetto
_PERCENTUALI = ("quota_personale", "quota_innovazione", "oneri", "irap", "aliquota", "quota", "riduzione", "parte")


async def _altri(sessione, modello, attuale, *condizioni) -> list:
    q = select(modello).where(modello.valido_al.is_(None), *condizioni)
    if attuale is not None:
        q = q.where(modello.id != attuale.id)
    return list((await sessione.scalars(q)).all())


def _intervallo(a: Any, b: Any, testo: str) -> None:
    if a is not None and b is not None and b < a:
        raise RegolaViolata(testo)


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    def v(campo: str):
        if campo in valori:
            return valori[campo]
        if attuale is not None:
            return getattr(attuale, campo, None)
        predefinito = M.TABELLE[tabella].modello.__table__.columns[campo].default
        return predefinito.arg if predefinito is not None and predefinito.is_scalar else None

    def cambia(*campi: str) -> bool:
        return any(c in valori and valori[c] != getattr(attuale, c) for c in campi)

    for c, x in valori.items():
        if c in _PERCENTUALI and tabella != "incentivi_liquidazioni" and x is not None and not 0 <= x <= 100:
            raise RegolaViolata("Una percentuale va da 0 a 100")
        if isinstance(x, Decimal) and x < 0:
            raise RegolaViolata("Un importo o una percentuale non può essere negativo")
    if tabella == "incentivi_regolamenti":
        _intervallo(v("dal"), v("al"), "La data «al» viene prima della data «dal»")
        if v("quota_personale") + v("quota_innovazione") != 100:
            raise RegolaViolata("Personale e innovazione devono fare 100% (art. 45, commi 3 e 5: 80 e 20)")
        for r in await _altri(sessione, M.Regolamento, attuale):
            if (v("al") is None or r.dal <= v("al")) and (r.al is None or v("dal") <= r.al):
                raise RegolaViolata(f"Il periodo si sovrappone a «{r.nome}»: scrivi prima la sua data «al»")
    elif tabella == "incentivi_aliquote":
        _intervallo(v("oltre"), v("fino"), "«Fino a» è più basso di «Oltre»")
        massimo = max(x.massimo for x in N.LIMITI)
        if v("aliquota") > massimo:
            raise RegolaViolata(f"L'aliquota supera il {massimo}% (art. 45, comma 2)")
        for r in await _altri(sessione, M.Aliquota, attuale, M.Aliquota.regolamento_id == v("regolamento_id"), M.Aliquota.settore == v("settore")):
            if (v("fino") is None or r.oltre < v("fino")) and (r.fino is None or v("oltre") < r.fino):
                raise RegolaViolata("Questa fascia si sovrappone a un'altra dello stesso settore")
    elif tabella == "incentivi_funzioni":
        altre = await _altri(sessione, M.QuotaFunzione, attuale, M.QuotaFunzione.regolamento_id == v("regolamento_id"), M.QuotaFunzione.settore == v("settore"))
        if any(r.funzione == v("funzione") for r in altre):
            raise RegolaViolata("Questa funzione ha già la sua quota")
        if (tot := sum((r.quota for r in altre), Decimal(0)) + v("quota")) > 100:
            raise RegolaViolata(f"Le quote del settore farebbero {tot.normalize():f}%: abbassa prima un'altra funzione")
    elif tabella == "incentivi_fondi":
        if attuale is not None and cambia("contratto_id"):
            raise RegolaViolata("Il contratto del fondo non si cambia: crea un altro fondo")
        if await _altri(sessione, M.Fondo, attuale, M.Fondo.contratto_id == v("contratto_id")):
            raise RegolaViolata("Questo contratto ha già il suo fondo")
        valori["codice"] = await sessione.scalar(select(Contratto.codice).where(Contratto.id == v("contratto_id")))
    elif tabella == "incentivi_limiti":
        if await _altri(sessione, M.Limite, attuale, M.Limite.persona_id == v("persona_id"), M.Limite.anno == v("anno")):
            raise RegolaViolata("Questa persona ha già il limite di quest'anno")
    elif tabella == "incentivi_incarichi":
        if attuale is not None and attuale.attestata_il is not None and cambia(*_BLOCCATI):
            raise RegolaViolata("L'attività è già attestata: annulla prima l'attestazione")
        _intervallo(v("svolta_dal"), v("svolta_al"), "La fine dell'attività viene prima dell'inizio")
        persona = await sessione.get(M.Persona, v("persona_id"))
        if persona is None or not persona.dipendente:
            raise RegolaViolata("Gli incentivi sono solo per il personale dell'ente: questa persona non è segnata come dipendente")
        altri = await _altri(sessione, M.Incarico, attuale, M.Incarico.fondo_id == v("fondo_id"), M.Incarico.funzione == v("funzione"))
        if (tot := sum((r.parte for r in altri), Decimal(0)) + v("parte")) > 100:
            raise RegolaViolata(f"Le parti di questa funzione farebbero {tot.normalize():f}%: abbassa prima quella di un'altra persona")
    elif tabella == "incentivi_liquidazioni":
        if attuale is not None and attuale.incarico_id is not None and cambia(*_FISSI):
            raise RegolaViolata("La riga viene da un prospetto: si scrivono solo atto, data di liquidazione e note")
        if v("data_liquidazione") and v("data_liquidazione") > date.today():
            raise RegolaViolata("La data di liquidazione è nel futuro")
    return valori


async def dopo(sessione, tabella: str, oggetto) -> None:
    """Nessun aggiornamento collegato."""


async def prima_di_eliminare(sessione, tabella: str, o) -> None:
    async def usato(modello, *condizioni) -> bool:
        return bool(await sessione.scalar(select(func.count(modello.id)).where(modello.valido_al.is_(None), *condizioni)))

    if tabella == "incentivi_incarichi" and o.attestata_il is not None:
        raise RegolaViolata("L'attività è già attestata: annulla prima l'attestazione")
    if tabella == "incentivi_liquidazioni" and o.data_liquidazione is not None:
        raise RegolaViolata("Questa quota è già liquidata: togli prima la data di liquidazione")
    if tabella == "incentivi_fondi" and await usato(M.Incarico, M.Incarico.fondo_id == o.id):
        raise RegolaViolata("Il fondo ha un gruppo di lavoro: togli prima gli incarichi")
    if tabella == "incentivi_persone":
        for m in (M.Incarico, M.Liquidazione):
            if await usato(m, m.persona_id == o.id):
                raise RegolaViolata("La persona ha incarichi o quote: non si può eliminare")
