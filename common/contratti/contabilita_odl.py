"""Contabilità degli ordini di lavoro (decisione dell'utente del 19/12/2026, progettazione/aura_contratti.md).

«Gli OdL ci sono dappertutto. Nei CA non hanno contabilità propria, negli altri casi sì.» Negli OdL dei
contratti che non sono applicativi (affidamenti, gare, global service, servizi professionali) ogni OdL ha:

  a) la sua sottocartella dentro la cartella di fase della contabilità del contratto:
     <cartella del contratto>/49_Contab/OdL 02/ (common/contratti/odl.cartella_odl);
  b) gli atti contabili (SAL, certificati di pagamento, liquidazioni...) collegati all'OdL
     (`bozze.ordine_id`, migrazione 0114) con la numerazione propria: «Numero dello stato di
     avanzamento» e «Numero del certificato di pagamento» ripartono da 1 per ogni OdL;
  c) gli importi separati: importo dell'OdL, contabilizzato (importo progressivo dell'ultimo SAL
     collegato), liquidato (somma dei pagamenti degli atti collegati), residuo.

Nei contratti applicativi SAL e certificati di pagamento seguono il contratto applicativo: niente
sottocartelle né numerazione per OdL; l'OdL resta un incarico con importo, inizio e fine dei lavori.
Le funzioni qui sono pure; le letture dal database sono in fondo (`atti_per_ordine`).
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from common.contratti import MACRO_ACCORDO_QUADRO, MACRO_APPLICATIVO
from common.contratti.odl import cartella_odl, nome_odl

# fase v06 della contabilità (common/fasi_contratti.py: 49_Contab)
CODICE_FASE_CONTABILITA = "49"
# campi dei modelli con la numerazione per OdL (pacchetto/aura/modelli/aura_liquidazione_sal.yaml)
CAMPI_NUMERAZIONE = ("numero_sal", "numero_certificato")
# campi da cui si leggono gli importi degli atti collegati
CAMPO_PROGRESSIVO = "importo_progressivo"
CAMPO_PAGAMENTO = "importo_pagamento"
# segnaposto dell'OdL: un modello che ha campi con questi nomi li trova già compilati
SEGNAPOSTO_ODL = ("odl_nome", "odl_numero", "odl_oggetto", "odl_progetto", "odl_importo", "odl_data_avvio",
                  "odl_data_fine", "odl_cup", "odl_capitolo", "odl_cartella")  # fmt: skip


def contabilita_per_odl(macro: str | None) -> bool:
    """L'OdL ha contabilità propria: in tutte le famiglie tranne i contratti applicativi (e gli
    accordi quadro, che non hanno OdL)."""
    return macro not in (MACRO_APPLICATIVO, MACRO_ACCORDO_QUADRO, None)


def sottocartella_contabile(numero: int) -> str:
    """Percorso relativo alla cartella di fase 49_Contab: «OdL 02»."""
    return cartella_odl(numero)


def importo(valore: Any) -> Decimal | None:
    """Importo da un valore della bozza: numeri, «12.345,67», «12345.67», «€ 1.000», vuoto → None."""
    if valore is None or isinstance(valore, bool):
        return None
    if isinstance(valore, (int, float, Decimal)):
        return Decimal(str(valore))
    testo = re.sub(r"[^\d,.\-]", "", str(valore))
    if not re.search(r"\d", testo):
        return None
    if "," in testo:  # forma italiana: punti delle migliaia, virgola dei decimali
        testo = testo.replace(".", "").replace(",", ".")
    elif testo.count(".") > 1 or re.search(r"\.\d{3}$", testo):  # «12.345» o «1.234.567»: migliaia
        testo = testo.replace(".", "")
    try:
        return Decimal(testo)
    except InvalidOperation:
        return None


def _intero(valore: Any) -> int | None:
    try:
        return int(str(valore).strip())
    except (TypeError, ValueError):
        return None


def valori_atto(risposte: dict | None, valori: dict | None) -> dict:
    """Risposte alle domande e valori dei campi di una bozza insieme (i valori prevalgono)."""
    return {**(risposte or {}), **(valori or {})}


def prossimi_numeri(atti: list[dict]) -> dict[str, int]:
    """Il prossimo numero di SAL e di certificato di pagamento: il più alto già usato negli atti
    collegati (all'OdL, o al contratto senza OdL) più uno; 1 se non ce ne sono."""
    return {campo: max((n for a in atti if (n := _intero(a.get(campo))) is not None), default=0) + 1
            for campo in CAMPI_NUMERAZIONE}  # fmt: skip


def importi(importo_odl: Any, atti: list[dict]) -> dict:
    """Importi separati dell'OdL: contabilizzato = importo progressivo più alto tra gli atti collegati
    (il SAL più recente), liquidato = somma degli importi pagati, residuo = importo − contabilizzato."""
    progressivi = [x for a in atti if (x := importo(a.get(CAMPO_PROGRESSIVO))) is not None]
    pagati = [x for a in atti if (x := importo(a.get(CAMPO_PAGAMENTO))) is not None]
    contabilizzato = max(progressivi, default=Decimal(0))
    liquidato = sum(pagati, Decimal(0))
    base = importo(importo_odl)
    return {"atti_contabili": len(atti), "contabilizzato": float(contabilizzato), "liquidato": float(liquidato),
            "residuo_contabile": float(base - contabilizzato) if base is not None else None}  # fmt: skip


def _data(v: date | None) -> str | None:
    return v.strftime("%d/%m/%Y") if v else None


def _euro(v: Any) -> str | None:
    x = importo(v)
    if x is None:
        return None
    return f"{x:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")


def segnaposto(ordine, codice_contratto: str | None, *, contabilita_propria: bool) -> dict[str, str]:
    """Valori dei segnaposto dell'OdL (SEGNAPOSTO_ODL) per precompilare gli atti; `ordine` è un
    OrdineLavoro (o un oggetto con gli stessi attributi)."""
    valori = {
        "odl_nome": nome_odl(codice_contratto, ordine.numero),
        "odl_numero": f"{ordine.numero:02d}",
        "odl_oggetto": ordine.oggetto,
        "odl_progetto": ordine.progetto,
        "odl_importo": _euro(ordine.importo),
        "odl_data_avvio": _data(ordine.data_avvio),
        "odl_data_fine": _data(ordine.data_fine),
        "odl_cup": ordine.cup,
        "odl_capitolo": ordine.capitolo,
        "odl_cartella": sottocartella_contabile(ordine.numero) if contabilita_propria else None,
    }
    return {k: str(v) for k, v in valori.items() if v not in (None, "")}


# --- letture dal database ---------------------------------------------------------------------


async def atti_per_ordine(db, ente_id: str, contratto_id: int | str, ordini_ids: list[str] | None = None) -> dict[str | None, list[dict]]:
    """{ordine_id (None = atti del contratto senza OdL): [valori degli atti]} delle bozze del contratto."""
    from sqlalchemy import select

    from common.models import Bozza

    q = select(Bozza.ordine_id, Bozza.risposte_json, Bozza.valori_json).where(
        Bozza.ente_id == ente_id, Bozza.contratto_id == str(contratto_id))
    if ordini_ids is not None:
        q = q.where(Bozza.ordine_id.in_(ordini_ids))
    out: dict[str | None, list[dict]] = {}
    for ordine_id, risposte, valori in (await db.execute(q)).all():
        out.setdefault(ordine_id, []).append(valori_atto(risposte, valori))
    return out
