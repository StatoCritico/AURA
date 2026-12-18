"""Regioni dell'assistente specialistico (normativa regionale, 11/12/2026).

Le regioni arrivano dal pacchetto (`specialistica/regioni.yaml` → spec_regioni, per ente). Finché il
pacchetto non è stato importato valgono le 19 regioni e le 2 province autonome qui sotto (senza
fonti). `elenchi` è vero se il pacchetto lo dichiara o se l'ente ha già elenchi regionali attivi
della regione. La regione dell'ente sta in spec_impostazioni.regione (predefinita l'Emilia-Romagna).
"""

from __future__ import annotations

from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.specialistica import modelli as M

# codice, nome (stessi codici di pacchetto/specialistica/regioni.yaml)
REGIONI = (
    ("abruzzo", "Abruzzo"), ("basilicata", "Basilicata"), ("calabria", "Calabria"), ("campania", "Campania"),
    ("emilia_romagna", "Emilia-Romagna"), ("friuli_venezia_giulia", "Friuli Venezia Giulia"), ("lazio", "Lazio"),
    ("liguria", "Liguria"), ("lombardia", "Lombardia"), ("marche", "Marche"), ("molise", "Molise"),
    ("piemonte", "Piemonte"), ("puglia", "Puglia"), ("sardegna", "Sardegna"), ("sicilia", "Sicilia"),
    ("toscana", "Toscana"), ("trentino_bolzano", "Provincia autonoma di Bolzano"),
    ("trentino_trento", "Provincia autonoma di Trento"), ("umbria", "Umbria"), ("valle_d_aosta", "Valle d'Aosta"),
    ("veneto", "Veneto"),
)  # fmt: skip


async def _con_elenchi(db: AsyncSession, ente_id: str) -> set[str]:
    righe = await db.scalars(select(M.SpecElencoRegionale.regione).where(
        M.SpecElencoRegionale.ente_id == ente_id, M.SpecElencoRegionale.attivo.is_(True)).distinct())  # fmt: skip
    return set(righe.all())


async def elenco(db: AsyncSession, ente_id: str, con_fonti: bool = True) -> list[dict]:
    """[{codice, nome, elenchi, fonti: [{nome, url}]}] nell'ordine del pacchetto (o alfabetico)."""
    righe = (await db.scalars(select(M.SpecRegione).where(M.SpecRegione.ente_id == ente_id)
                              .order_by(M.SpecRegione.ordine, M.SpecRegione.nome))).all()  # fmt: skip
    con_elenchi = await _con_elenchi(db, ente_id)
    if righe:
        uscita = [{"codice": r.codice, "nome": r.nome, "elenchi": bool(r.elenchi) or r.codice in con_elenchi,
                   "fonti": [{"nome": f.get("nome"), "url": f.get("url")} for f in r.fonti or []]} for r in righe]  # fmt: skip
    else:
        uscita = [{"codice": c, "nome": n, "elenchi": c in con_elenchi, "fonti": []} for c, n in REGIONI]
    if not con_fonti:
        for r in uscita:
            r.pop("fonti")
    return uscita


async def codici(db: AsyncSession, ente_id: str) -> set[str]:
    righe = (await db.scalars(select(M.SpecRegione.codice).where(M.SpecRegione.ente_id == ente_id))).all()
    return set(righe) or {c for c, _ in REGIONI}


async def nome(db: AsyncSession, ente_id: str, codice: str) -> str:
    riga = await db.scalar(select(M.SpecRegione.nome).where(M.SpecRegione.ente_id == ente_id,
                                                             M.SpecRegione.codice == codice))  # fmt: skip
    return riga or dict(REGIONI).get(codice, codice)


async def regione_ente(db: AsyncSession, ente_id: str) -> str:
    imp = await M.impostazioni(db, ente_id)
    return (imp.regione if imp is not None and imp.regione else None) or M.REGIONE_PREDEFINITA


async def ha_elenchi(db: AsyncSession, argomento_id: str, regione: str) -> bool:
    """L'argomento ha l'elenco della regione (importato e attivo) o fonti regionali aggiunte a mano."""
    riga = await db.scalar(select(M.SpecElencoRegionale.id).where(
        M.SpecElencoRegionale.argomento_id == argomento_id, M.SpecElencoRegionale.regione == regione,
        M.SpecElencoRegionale.attivo.is_(True)).limit(1))  # fmt: skip
    if riga is not None:
        return True
    fonte = await db.scalar(select(M.SpecFonte.id).where(
        M.SpecFonte.argomento_id == argomento_id, M.SpecFonte.regione == regione, M.SpecFonte.valido_al.is_(None),
        M.SpecFonte.confermata.is_(True)).limit(1))  # fmt: skip
    return fonte is not None


async def domini(db: AsyncSession, ente_id: str, regione: str) -> list[str]:
    """Domini dei siti ufficiali della regione (per la ricerca web)."""
    riga = await db.scalar(select(M.SpecRegione).where(M.SpecRegione.ente_id == ente_id,
                                                        M.SpecRegione.codice == regione))  # fmt: skip
    uscita: list[str] = []
    for f in (riga.fonti or []) if riga is not None else []:
        host = (urlsplit(str(f.get("url") or "")).hostname or "").lower()
        host = host[4:] if host.startswith("www.") else host
        if host and host not in uscita:
            uscita.append(host)
    return uscita
