"""I dati del contratto con cui si confronta l'atto."""

from __future__ import annotations

from sqlalchemy import select

from common import atti_aura as aa
from common.controllo_firma.controlli import DatiContratto
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import Cig, Contratto, ContrattoCup, Cup, Operatore
from common.models import TestoDocumento


async def del_contratto(db, ente_id: str, contratto_id: str | None) -> DatiContratto | None:
    """None se l'atto non ha un contratto o non si trova."""
    base = await aa.contratto(db, ente_id, contratto_id) if contratto_id else None
    if base is None:
        return None
    presenti = set(await colonne_presenti(db, Contratto))
    c = await scrittura.leggi(db, Contratto, int(contratto_id))
    ids_operatori = [i for i in (c.operatore_id, c.esecutrice_id if "esecutrice_id" in presenti else None) if i]
    operatori = {o.id: o.denominazione for o in (await db.scalars(
        (await scrittura.seleziona(db, Operatore, anche_chiusi=True)).where(Operatore.id.in_(ids_operatori)))).all()}  # fmt: skip
    cig = [base["cig"], *(await db.scalars(select(Cig.cig).where(Cig.contratto_id == c.id, Cig.stato != "annullato"))).all()]
    cup = [base["cup"], *(await db.scalars(select(Cup.codice).join(ContrattoCup, ContrattoCup.cup_id == Cup.id).where(ContrattoCup.contratto_id == c.id))).all()]
    rup = next((r["nome"] for r in await aa.elenco_rup(db) if r["email"].lower() == (c.rup_email or "").lower()), None) if c.rup_email else None
    return DatiContratto(
        codice=base["codice"] or "", cig=_codici(cig), cup=_codici(cup), importo=c.importo, operatori=[operatori[i] for i in ids_operatori if i in operatori],
        rup=rup, determina_numero=c.determina_numero, determina_data=c.determina_data, inizio=c.data_inizio, fine=c.data_fine)  # fmt: skip


def _codici(elenco: list[str | None]) -> list[str]:
    return list(dict.fromkeys(x.replace(" ", "").upper() for x in elenco if x))


async def file_del_contratto(db, ente_id: str, contratto_id: str) -> list[str]:
    """I nomi dei file del fascicolo registrati da AURA (common/testi_documenti.py)."""
    q = select(TestoDocumento.nome).where(TestoDocumento.ente_id == ente_id, TestoDocumento.contratto_id == str(contratto_id), TestoDocumento.origine == "contratti")
    return list((await db.scalars(q)).all())
