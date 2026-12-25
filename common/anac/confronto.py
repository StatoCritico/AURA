"""Confronto dei contratti di AURA con la copia locale dei dati ANAC: usato da Popola da banche dati (anteprima e
importazione) e dagli strumenti di mcp-anac.

Per ogni CIG presente in AURA (contratti.cig e tabella `cig`):
- **mancanti**: campi vuoti in AURA che ANAC ha;
- **differenze**: campi scritti in AURA con un valore diverso da ANAC. Non si sa chi ha ragione: ANAC pubblica
  ciò che la stazione appaltante ha comunicato, errori compresi.

Importi, date e operatore stanno sul contratto: si confrontano solo se il contratto ha UN CIG attivo, perché con
più CIG il dato di ANAC è di una parte. Se per lo stesso CIG ci sono più aggiudicazioni (rettifiche, accordi quadro
con più operatori) importo aggiudicato, date e operatore non si propongono.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.anac import modelli as M
from common.anac.aggiorna import giorno, numero
from common.archivi.anac import norma_cf
from common.cpv.codici import separa
from common.cpv.modelli import CodiceCpv
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti, colonne_tabella
from common.dati_ente.modelli import Cig, Contratto, ContrattoCup, Cup, Operatore

ETICHETTE = {
    "importo": "importo contrattuale €", "importo_base": "importo a base €", "importo_sicurezza": "oneri della sicurezza €",
    "data_stipula": "data di stipula", "data_inizio": "data di inizio", "data_fine": "data di fine", "cpv": "CPV",
    "cui": "CUI", "operatore_id": "operatore", "cup": "CUP", "cig.numero_gara": "numero di gara",
    "cig.id_appalto": "ID appalto", "cig.cig_accordo_quadro": "CIG dell'accordo quadro", "cig.cpv": "CPV del CIG",
    "cig.oggetto": "oggetto del CIG", "cig.importo": "importo del CIG €",
    "cig.importo_sicurezza": "sicurezza del CIG €", "cig.data_acquisizione": "data del CIG",
}  # fmt: skip
TOLLERANZA = Decimal("1.00")  # arrotondamenti
CAMPI_CIG = ("numero_gara", "id_appalto", "cig_accordo_quadro", "cpv", "oggetto", "importo", "importo_sicurezza",
             "data_acquisizione")  # fmt: skip


@dataclass
class Voce:
    """Un CIG di AURA con ciò che ne dice ANAC."""

    cig: str
    contratto: Contratto | None
    riga_cig: Cig | None
    unico: bool  # è l'unico CIG attivo del contratto
    operatore: Operatore | None = None  # del contratto
    cup: set[str] = field(default_factory=set)  # CUP del contratto in AURA
    anac: M.AnacCig | None = None
    schede: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    mancanti: dict[str, Any] = field(default_factory=dict)
    differenze: dict[str, list[Any]] = field(default_factory=dict)
    note: list[str] = field(default_factory=list)

    @property
    def nome(self) -> str:
        c = self.contratto
        return f"{c.codice or '—'} – {c.titolo}" if c is not None else "CIG senza contratto"


async def schede_di(db: AsyncSession, ente_id: str, cig: list[str], tipi: list[str] | None = None) -> dict[str, dict[str, list[dict]]]:
    """{cig: {tipo: [dati]}}"""
    risultato: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for i in range(0, len(cig), 500):
        q = select(M.AnacScheda).where(M.AnacScheda.ente_id == ente_id, M.AnacScheda.cig.in_(cig[i:i + 500]))
        if tipi:
            q = q.where(M.AnacScheda.tipo.in_(tipi))
        for s in (await db.scalars(q.order_by(M.AnacScheda.id))).all():
            risultato[s.cig][s.tipo].append(s.dati)
    return risultato


async def cig_di(db: AsyncSession, ente_id: str, cig: list[str]) -> dict[str, M.AnacCig]:
    trovati: dict[str, M.AnacCig] = {}
    for i in range(0, len(cig), 500):
        trovati |= {x.cig: x for x in (await db.scalars(select(M.AnacCig).where(
            M.AnacCig.ente_id == ente_id, M.AnacCig.cig.in_(cig[i:i + 500])))).all()}  # fmt: skip
    return trovati


async def cig_di_aura(dbn: AsyncSession) -> list[Voce]:
    """I CIG dei contratti di AURA (attivi), con il contratto a cui appartengono."""
    contratti = {c.id: c for c in (await dbn.scalars(await scrittura.seleziona(dbn, Contratto))).all()}
    righe: list[Cig] = []
    if await colonne_tabella(dbn, "cig") is not None:
        righe = [x for x in (await dbn.scalars(await scrittura.seleziona(dbn, Cig))).all() if x.stato != "annullato"]
    voci: dict[str, Voce] = {}
    for x in righe:
        voci[x.cig.strip().upper()] = Voce(x.cig.strip().upper(), contratti.get(x.contratto_id), x, False)
    for c in contratti.values():
        codice = (c.cig or "").strip().upper()
        if codice and codice not in voci:
            voci[codice] = Voce(codice, c, None, False)
    conta: dict[int, int] = defaultdict(int)
    for v in voci.values():
        if v.contratto is not None:
            conta[v.contratto.id] += 1
    operatori = {o.id: o for o in (await dbn.scalars(await scrittura.seleziona(dbn, Operatore, anche_chiusi=True))).all()}
    cup: dict[int, set[str]] = defaultdict(set)
    if await colonne_tabella(dbn, "contratti_cup") is not None:
        codici = {u.id: u.codice for u in (await dbn.scalars(await scrittura.seleziona(dbn, Cup, anche_chiusi=True))).all()}
        for x in (await dbn.scalars(await scrittura.seleziona(dbn, ContrattoCup))).all():
            if x.cup_id in codici:
                cup[x.contratto_id].add(codici[x.cup_id].upper())
    for v in voci.values():
        if v.contratto is not None:
            v.unico = conta[v.contratto.id] == 1
            v.operatore = operatori.get(v.contratto.operatore_id)
            v.cup = cup[v.contratto.id] | ({v.contratto.cup.strip().upper()} if v.contratto.cup else set())
    return sorted(voci.values(), key=lambda v: ((v.contratto.codice or "") if v.contratto else "~", v.cig))


async def controlli_cpv(db: AsyncSession) -> dict[str, str]:
    """{8 cifre: cifra di controllo} dal vocabolario CPV di AURA. ANAC spesso pubblica il codice senza la cifra, e
    quella calcolata è sbagliata per il 6% dei codici."""
    return {c: x for c, x in (await db.execute(select(CodiceCpv.codice, CodiceCpv.controllo))).all()}


def cpv_completo(codice: str | None, controlli: dict[str, str]) -> str | None:
    """"45331110-0"; None se la cifra di controllo non è nota."""
    parti = separa(codice)
    if parti is None:
        return None
    controllo = controlli.get(parti[0]) or parti[1]
    return f"{parti[0]}-{controllo}" if controllo else None


def riassunto(anac: M.AnacCig | None, schede: dict[str, list[dict]], controlli: dict[str, str] | None = None) -> dict[str, Any]:
    """I dati di ANAC su un CIG nei campi di AURA (solo quelli certi) e le note sui casi dubbi."""
    r: dict[str, Any] = {}
    note: list[str] = []
    if anac is not None:
        r |= {"importo_base": anac.importo, "importo_sicurezza": anac.importo_sicurezza or None,
              "cui": anac.cui if len(anac.cui or "") <= 21 else None,
              "cpv": cpv_completo(anac.cpv, controlli or {}), "oggetto": anac.oggetto, "data": anac.data_pubblicazione,
              "cig_accordo_quadro": anac.cig_accordo_quadro, "procedura": anac.procedura, "numero": anac.numero_gara}  # fmt: skip
    aggiudicazioni = {a.get("id_aggiudicazione") for a in schede.get("aggiudicazioni", [])}
    if len(aggiudicazioni) == 1:
        r["aggiudicato"] = numero(schede["aggiudicazioni"][0].get("importo_aggiudicazione")) or None
        avvii = schede.get("avvio-contratto", [])
        if len(avvii) == 1:
            r |= {"data_stipula": giorno(avvii[0].get("data_stipula_contratto")),
                  "data_inizio": giorno(avvii[0].get("data_inizio_effettiva")),
                  "data_fine": giorno(avvii[0].get("data_termine_contrattuale"))}  # fmt: skip
    elif len(aggiudicazioni) > 1:
        note.append(f"{len(aggiudicazioni)} aggiudicazioni in ANAC per questo CIG: importo aggiudicato, date e operatore da vedere a mano")
    if len(aggiudicazioni) <= 1:
        r["aggiudicatari"] = [
            {"codice_fiscale": norma_cf(a.get("codice_fiscale")), "denominazione": a.get("denominazione") or "",
             "ruolo": a.get("ruolo") or "", "tipo_soggetto": a.get("tipo_soggetto") or ""}
            for a in schede.get("aggiudicatari", []) if a.get("codice_fiscale")]  # fmt: skip
    r["cup"] = sorted({c["cup"].upper() for c in schede.get("cup", []) if c.get("cup")})
    r["note"] = note
    return {k: v for k, v in r.items() if v not in (None, "", [])}


def _diverso(prima: Any, dopo: Any) -> bool:
    if isinstance(dopo, Decimal):
        return abs(Decimal(str(prima)) - dopo) > TOLLERANZA
    if isinstance(dopo, date):
        return prima != dopo
    return str(prima).strip().upper() != str(dopo).strip().upper()


def confronta_voce(v: Voce, indice_operatori: dict[str, Operatore], colonne: set[str], colonne_cig: set[str],
                   controlli: dict[str, str] | None = None) -> None:  # fmt: skip
    """Riempie mancanti, differenze e note di [v]. [colonne]: quelle reali di `contratti`."""
    a = riassunto(v.anac, v.schede, controlli)
    v.note += a.get("note", [])

    def confronta(campo: str, prima: Any, dopo: Any) -> None:
        if dopo in (None, ""):
            return
        if prima in (None, ""):
            v.mancanti[campo] = dopo
        elif _diverso(*((prima[:8], dopo[:8]) if campo == "cpv" else (prima, dopo))):
            v.differenze[campo] = [prima, dopo]

    c = v.contratto
    if c is not None and v.unico:
        # SmartCIG: ANAC ha solo l'importo del lotto, che per un affidamento diretto è quello affidato
        smart = v.anac is not None and v.anac.smartcig
        valori = {"importo": a.get("aggiudicato") or (a.get("importo_base") if smart else None),
                  "importo_base": None if smart else a.get("importo_base"), "importo_sicurezza": a.get("importo_sicurezza"),
                  "data_stipula": a.get("data_stipula"), "data_inizio": a.get("data_inizio"),
                  "data_fine": a.get("data_fine"), "cpv": a.get("cpv"), "cui": a.get("cui")}  # fmt: skip
        for campo, dopo in valori.items():
            if campo in colonne:
                confronta(campo, getattr(c, campo), dopo)
        aggiudicatari = a.get("aggiudicatari") or []
        codici = {x["codice_fiscale"] for x in aggiudicatari}
        if codici:
            attuale = {norma_cf(x) for x in ((v.operatore.partita_iva, v.operatore.codice_fiscale) if v.operatore else ()) if x}
            if not attuale & codici:
                mandataria = sorted(aggiudicatari, key=lambda x: 0 if "MANDATARI" in x["ruolo"].upper() else 1)
                in_anagrafica = next((indice_operatori[x["codice_fiscale"]] for x in mandataria
                                      if x["codice_fiscale"] in indice_operatori), None)  # fmt: skip
                nomi = ", ".join(x["denominazione"] for x in aggiudicatari)[:200]
                if in_anagrafica is None:
                    v.note.append(f"aggiudicatario ANAC non fra gli operatori di AURA: {nomi}")
                elif v.operatore is None:
                    v.mancanti["operatore_id"] = in_anagrafica
                elif attuale:
                    v.differenze["operatore_id"] = [v.operatore, in_anagrafica]
        cup = a.get("cup") or []
        if cup and not v.cup and len(cup) == 1:
            v.mancanti["cup"] = cup[0]
        elif cup and not v.cup & set(cup):
            if len(cup) == 1:
                v.differenze["cup"] = [", ".join(sorted(v.cup)), cup[0]]
            else:
                v.note.append(f"più CUP in ANAC, nessuno è in AURA: {', '.join(cup)}")
    if v.riga_cig is not None and v.anac is not None:
        gara = a.get("numero") or ""
        valori = {"numero_gara": gara if len(gara) <= 20 and gara != v.cig else None,
                  "id_appalto": gara.strip() if len(gara) > 20 else None, "cig_accordo_quadro": a.get("cig_accordo_quadro"),
                  "cpv": a.get("cpv"), "oggetto": a.get("oggetto"), "importo": a.get("importo_base"),
                  "importo_sicurezza": a.get("importo_sicurezza"), "data_acquisizione": a.get("data")}  # fmt: skip
        for campo, dopo in valori.items():  # solo completamenti: le differenze utili sono già sul contratto
            if campo in colonne_cig and getattr(v.riga_cig, campo) in (None, "") and dopo not in (None, ""):
                v.mancanti[f"cig.{campo}"] = dopo


async def confronta(db: AsyncSession, dbn: AsyncSession, ente_id: str) -> list[Voce]:
    """Tutti i CIG di AURA confrontati con ANAC."""
    voci = await cig_di_aura(dbn)
    codici = [v.cig for v in voci]
    anac = await cig_di(db, ente_id, codici)
    schede = await schede_di(db, ente_id, codici, ["aggiudicazioni", "aggiudicatari", "avvio-contratto", "fine-contratto", "cup"])
    indice: dict[str, Operatore] = {}
    for o in (await dbn.scalars(await scrittura.seleziona(dbn, Operatore))).all():
        for codice in (o.partita_iva, o.codice_fiscale):
            if codice:
                indice.setdefault(norma_cf(codice), o)
    colonne = set(await colonne_presenti(dbn, Contratto))
    colonne_cig = set(await colonne_presenti(dbn, Cig)) if await colonne_tabella(dbn, "cig") is not None else set()
    controlli = await controlli_cpv(db)
    for v in voci:
        v.anac, v.schede = anac.get(v.cig), schede.get(v.cig, {})
        confronta_voce(v, indice, colonne, colonne_cig, controlli)
    return voci


def leggibile(valore: Any) -> Any:
    """Valore per JSON e per l'anteprima."""
    if isinstance(valore, Operatore):
        return valore.denominazione
    if isinstance(valore, Decimal):
        return float(valore)
    if isinstance(valore, date):
        return valore.isoformat()
    return valore


async def _collega_cup(dbn: AsyncSession, c: Contratto, codice: str, utente: str | None) -> None:
    if await colonne_tabella(dbn, "contratti_cup") is not None:
        cup_id = await dbn.scalar(select(Cup.id).where(Cup.codice == codice))
        if cup_id is None:
            cup_id = await scrittura.inserisci(dbn, Cup, utente, {"codice": codice})
        for x in (await dbn.scalars((await scrittura.seleziona(dbn, ContrattoCup, anche_chiusi=True)).where(
                ContrattoCup.contratto_id == c.id))).all():  # fmt: skip
            if x.cup_id == cup_id:
                x.principale, x.valido_al = True, None
                scrittura.segna_modifica(x, utente)
                break
            if x.principale:
                x.principale = False
                scrittura.segna_modifica(x, utente)
        else:
            await scrittura.inserisci(dbn, ContrattoCup, utente, {"contratto_id": c.id, "cup_id": cup_id, "principale": True})
    c.cup = codice


async def applica(dbn: AsyncSession, v: Voce, campi: dict[str, Any], utente: str | None) -> None:
    """Scrive in AURA i [campi] ({campo: valore di ANAC}) del CIG, con la nota sul contratto."""
    c = v.contratto
    for campo, valore in campi.items():
        if campo.startswith("cig."):
            setattr(v.riga_cig, campo[4:], valore)
            scrittura.segna_modifica(v.riga_cig, utente)
        elif campo == "cup":
            await _collega_cup(dbn, c, valore, utente)
        elif campo == "operatore_id":
            c.operatore_id = valore.id
        else:
            setattr(c, campo, valore)
    del_contratto = [ETICHETTE[k] for k in campi if not k.startswith("cig.")]
    if c is not None and del_contratto:
        nota = f"Da ANAC (CIG {v.cig}, {date.today():%d/%m/%Y}): {', '.join(del_contratto)}"
        c.note = f"{c.note} | {nota}" if c.note else nota
        scrittura.segna_modifica(c, utente)
    await dbn.flush()
