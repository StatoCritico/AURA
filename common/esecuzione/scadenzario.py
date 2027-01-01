"""Le scadenze dell'esecuzione dei lavori per lo scadenzario (common/scadenzario/base.py): termine dei lavori, sospensioni aperte, certificati
dei materiali e documenti delle imprese. Le regole restano dove sono: calendario.verbali e esecuzione.scadenze."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import select

from common.dati_ente import scrittura
from common.dati_ente.modelli import Contratto
from common.scadenzario.base import Scadenza

VOCE = "procedimento.esecuzione"


async def scadenze(s, dbd, ente_id: str, entro: int) -> list[Scadenza]:
    from common import calendario as C
    from common.esecuzione import scadenze as SC

    fine = date.today() + timedelta(days=entro)
    aperti = {c.id: c for c in await dbd.scalars((await scrittura.seleziona(dbd, Contratto)).where(Contratto.valido_al.is_(None)))}
    out = []
    for e in await C.verbali(s, dbd, ente_id, None):
        id_ = int(e.uid.split("-")[1])  # «lavori-<contratto>-…»
        if e.data <= fine:
            out.append(_riga(aperti, id_, e.uid, e.data, e.titolo, e.dettaglio.replace("\n", ". "), "Verbali e ordini", "alto"))
    for r in await SC.scadenze(s, ente_id, sorted(aperti)):
        if r["data"] <= fine:
            out.append(_riga(aperti, r["contratto_id"], f"documento:{r['documento_id']}", r["data"], r["titolo"], r["dettaglio"] or "", r["scheda"], "normale"))
    return out


def _riga(contratti, id_: int, chiave: str, quando: date, titolo: str, dettaglio: str, scheda: str, peso: str) -> Scadenza:
    c = contratti.get(id_)
    return Scadenza("esecuzione", chiave, quando, titolo, VOCE, " ".join(x for x in (c.codice, c.titolo) if x) if c else f"Contratto {id_}", dettaglio, ("Esecuzione", scheda),
                    id_, contratto_id=id_, responsabile=c.rup_email if c else None, peso=peso)  # fmt: skip
