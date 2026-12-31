"""Tutto ciò che AURA sa di una sede, per DOCFAP, DIP e dossier dell'immobile (31/12/2026).

Solo letture, senza IA e senza rete. Ogni fonte si legge se chi chiede ha «Mostra» sulla sua scheda, altrimenti finisce in
`nascoste` (e nei mancanti del documento). Ogni riga è un dizionario dei soli campi elencati qui: codici fiscali, contatti e dati
grezzi delle visure non escono da questo modulo.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import select

from common.bim.modelli import BimModello
from common.dati_ente.db import colonne_tabella
from common.dati_ente.modelli import Catasto, Comune, Contratto, Intervento, Operatore, Padiglione, Sede
from common.dati_ente.scrittura import seleziona
from common.energia.edifici import Ape, Diagnosi, stato_ape
from common.energia.interventi import Intervento as InterventoEnergia
from common.manutenzione import stato as stato_manutenzione
from common.patrimonio import superfici as SUP
from common.patrimonio.modelli import CatastoVisura, Visura
from common.prevenzione_incendi.modelli import AttivitaPI, SedeAttivitaPI
from common.prevenzione_incendi.strategia import InterventoPI, Struttura
from common.redazione.base import Contesto, Fonte

NON_VISIBILE = "non visibile con i tuoi permessi"
CHIUSI = ("chiusura", "revoca")
ANNI_RECENTI = 5  # contratti finiti da più tempo non entrano nei documenti

CAMPI_LOCAZIONE = ("id", "riferimento", "porzione", "tipo", "stato", "controparte", "uso", "superficie_mq", "data_stipula", "data_decorrenza",
                   "data_scadenza", "rinnovo", "rinnovo_anni", "preavviso_mesi", "data_disdetta", "canone_annuo", "registrazione",
                   "data_registrazione", "registro_modo")  # fmt: skip


@dataclass
class DatiSede:
    sede: dict[str, Any] = field(default_factory=dict)
    comune: str | None = None
    provincia: str | None = None
    padiglioni: list[dict] = field(default_factory=list)
    superfici: dict[str, float] = field(default_factory=dict)  # chiave di SUP.VOCI -> m²
    controlli_superfici: list[str] = field(default_factory=list)
    catasto: list[dict] = field(default_factory=list)
    titolarita: dict[int, dict] = field(default_factory=dict)  # id dell'unità -> dati dell'ultima visura allineata
    visure: list[dict] = field(default_factory=list)
    attive: list[dict] = field(default_factory=list)
    passive: list[dict] = field(default_factory=list)
    strutture_pi: list[dict] = field(default_factory=list)
    interventi_pi: list[dict] = field(default_factory=list)
    attivita_pi: list[dict] = field(default_factory=list)
    ape: list[dict] = field(default_factory=list)
    diagnosi: list[dict] = field(default_factory=list)
    interventi_energia: list[dict] = field(default_factory=list)
    manutenzione: dict[str, Any] = field(default_factory=dict)  # common/manutenzione/stato.della_sede
    contratti: list[dict] = field(default_factory=list)
    bim: list[dict] = field(default_factory=list)
    nascoste: dict[str, str] = field(default_factory=dict)  # chiave della fonte -> nome per l'utente

    @property
    def nome(self) -> str:
        s = self.sede
        return " – ".join(str(x) for x in (s.get("codice"), s.get("denominazione")) if x) or "Sede"

    @property
    def indirizzo(self) -> str:
        comune = f"{self.comune} ({self.provincia})" if self.comune and self.provincia else self.comune
        return ", ".join(x for x in (self.sede.get("indirizzo"), self.sede.get("localita"), comune) if x)

    def visibile(self, chiave: str) -> bool:
        return chiave not in self.nascoste

    def mancanti_permessi(self) -> list[str]:
        return [f"{nome}: {NON_VISIBILE}" for nome in self.nascoste.values()]

    def fonte(self, voce: str = "patrimonio.sedi", etichetta: str | None = None) -> Fonte:
        return Fonte(etichetta or f"Sede {self.sede.get('codice') or self.sede.get('id')}", voce, self.sede.get("id"))


# chiave, nome per l'utente, scheda che dà il permesso
FONTI: tuple[tuple[str, str, str], ...] = (
    ("sede", "Scheda della sede", "patrimonio.sedi"),
    ("padiglioni", "Padiglioni", "patrimonio.padiglioni"),
    ("catasto", "Catasto", "patrimonio.catasto"),
    ("visure", "Visure", "patrimonio.visure"),
    ("attive", "Locazioni attive", "affitti.attive"),
    ("passive", "Locazioni passive", "affitti.passive"),
    ("adeguamento", "Adeguamento antincendio", "prevenzione_incendi.adeguamento"),
    ("attivita_pi", "Attività soggette alla prevenzione incendi", "prevenzione_incendi.sedi"),
    ("ape", "APE", "energia.ape"),
    ("diagnosi", "Diagnosi energetiche", "energia.diagnosi"),
    ("interventi_energia", "Interventi di efficienza energetica", "energia.interventi"),
    ("contratti", "Contratti", "contratti.contratti"),
    ("bim", "Modelli BIM", "bim.modelli"),
)


def _dict(riga: Any, campi: Iterable[str]) -> dict[str, Any]:
    """Solo i campi letti: una colonna che il database non ha ancora vale None."""
    letti = riga.__dict__
    return {c: letti.get(c) for c in campi}


async def _righe(s, modello, *condizioni, campi: Iterable[str], ordine=None) -> list[dict[str, Any]]:
    if await colonne_tabella(s, modello.__tablename__) is None:
        return []
    q = (await seleziona(s, modello)).where(*condizioni)
    return [_dict(r, campi) for r in (await s.scalars(q.order_by(ordine if ordine is not None else modello.id))).all()]


async def leggi(c: Contesto, sede_id: int, oggi: date | None = None) -> DatiSede:
    """Le fonti di [sede_id] che chi chiede può vedere. LookupError se la sede non c'è."""
    oggi = oggi or date.today()
    s, a = c.dbd, c.sessione
    sede = (await s.scalars((await seleziona(s, Sede, anche_chiusi=True)).where(Sede.id == sede_id))).first()
    if sede is None:
        raise LookupError("Sede non trovata")
    vede = {k: await c.permesso(voce) for k, _, voce in FONTI}
    d = DatiSede(nascoste={k: nome for k, nome, _ in FONTI if not vede[k]})
    d.sede = {"id": sede.id, "codice": sede.codice, "denominazione": sede.denominazione}
    if vede["sede"]:
        d.sede = _dict(sede, ("id", "codice", "denominazione", "tipo", "destinazione", "categoria", "possesso", "possesso_dettaglio", "data_affidamento",
                              "anno_affidamento", "indirizzo", "localita", "dismessa", "in_costruzione", "fine_lavori_prevista", "posti_letto",
                              "planimetrie", "latitudine", "longitudine", "comune_id", "modificato_il"))  # fmt: skip
        if sede.comune_id and (k := await s.get(Comune, sede.comune_id)) is not None:
            d.comune, d.provincia = k.denominazione, k.provincia
        sup = await SUP.leggi(s, sede, c.permesso)
        nascoste = ({"padiglioni_interna", "padiglioni_lorda"} if not vede["padiglioni"] else set()) | ({"catastale", "terreno"} if not vede["catasto"] else set())
        d.superfici = {v["chiave"]: v["valore"] for v in sup["voci"] if v["valore"] is not None and v["chiave"] not in nascoste}
        d.controlli_superfici = SUP.controlli(d.superfici)
    if vede["padiglioni"]:
        d.padiglioni = await _righe(s, Padiglione, Padiglione.sede_id == sede_id, campi=("id", "codice", "nome", "descrizione", "in_costruzione"))
    if vede["catasto"]:
        d.catasto = await _righe(s, Catasto, Catasto.sede_id == sede_id, campi=(
            "id", "tipo_catasto", "belfiore", "sezione", "foglio", "particella", "subalterno", "categoria", "superficie_catastale_mq",
            "superficie_terreno_mq", "rendita_euro", "agenzia_visto_il"))  # fmt: skip
    if vede["visure"]:
        await _visure(a, c.ente_id, sede_id, d)
    await _locazioni(s, sede_id, vede, d)
    await _antincendio(s, sede_id, vede, d)
    await _energia(s, sede_id, vede, d, oggi)
    await _manutenzione(c, sede_id, d, oggi)
    if vede["contratti"]:
        await _contratti(s, sede_id, d, oggi)
    if vede["bim"]:
        q = select(BimModello).where(BimModello.ente_id == c.ente_id, BimModello.sede_id == sede_id, BimModello.eliminato_il.is_(None))
        d.bim = [_dict(m, ("id", "titolo", "disciplina", "fase", "creato_il", "aggiornato_il")) for m in (await a.scalars(q.order_by(BimModello.titolo))).all()]
    return d


async def _visure(a, ente_id: str, sede_id: int, d: DatiSede) -> None:
    q = select(Visura).where(Visura.ente_id == ente_id, Visura.sede_id == sede_id).order_by(Visura.data_visura.desc())
    d.visure = [_dict(v, ("id", "catasto", "foglio", "particella", "subalterno", "stato", "data_visura")) for v in (await a.scalars(q)).all()]
    ids = [x["id"] for x in d.catasto]
    if ids:
        q = select(CatastoVisura).where(CatastoVisura.ente_id == ente_id, CatastoVisura.catasto_id.in_(ids))
        d.titolarita = {v.catasto_id: _dict(v, ("titolarita", "intestata_ente", "soppressa", "data_visura", "visura_id")) for v in (await a.scalars(q)).all()}


async def _locazioni(s, sede_id: int, vede: dict[str, bool], d: DatiSede) -> None:
    from common.affitti.modelli import LocazioneAttiva, LocazionePassiva

    if vede["attive"]:
        d.attive = await _righe(s, LocazioneAttiva, LocazioneAttiva.sede_id == sede_id, campi=CAMPI_LOCAZIONE)
    if vede["passive"]:
        d.passive = await _righe(s, LocazionePassiva, LocazionePassiva.sede_id == sede_id, campi=CAMPI_LOCAZIONE)


async def _antincendio(s, sede_id: int, vede: dict[str, bool], d: DatiSede) -> None:
    if vede["adeguamento"]:
        d.strutture_pi = await _righe(s, Struttura, Struttura.sede_id == sede_id, campi=(
            "id", "denominazione", "tipologia", "percorso", "stato", "step_raggiunto", "percentuale", "data_scia_finale", "prossima_scadenza", "superficie_mq"))  # fmt: skip
        ids = [x["id"] for x in d.strutture_pi]
        d.interventi_pi = await _righe(s, InterventoPI, InterventoPI.struttura_id.in_(ids), campi=(
            "id", "descrizione", "categoria", "step", "importo", "stato", "data_prevista")) if ids else []  # fmt: skip
    if vede["attivita_pi"] and await colonne_tabella(s, "sedi_attivita_pi") is not None:
        q = (select(SedeAttivitaPI, AttivitaPI.codice, AttivitaPI.descrizione).join(AttivitaPI, AttivitaPI.id == SedeAttivitaPI.attivita_id)
             .where(SedeAttivitaPI.sede_id == sede_id, SedeAttivitaPI.valido_al.is_(None), SedeAttivitaPI.stato != "cessata").order_by(AttivitaPI.codice))  # fmt: skip
        for r, codice, nome in (await s.execute(q)).all():
            d.attivita_pi.append({"codice": codice, "attivita": nome, **_dict(r, (
                "id", "descrizione", "stato", "tipo_permesso", "riferimenti", "data_scia", "data_rinnovo", "prossimo_rinnovo"))})  # fmt: skip


async def _energia(s, sede_id: int, vede: dict[str, bool], d: DatiSede, oggi: date) -> None:
    if vede["ape"] and await colonne_tabella(s, "energia_ape") is not None:
        for r in (await s.scalars((await seleziona(s, Ape)).where(Ape.sede_id == sede_id).order_by(Ape.data_redazione.desc()))).all():
            if (stato := stato_ape(r, oggi)) is not None:
                d.ape.append({"situazione": stato, **_dict(r, ("id", "descrizione", "data_redazione", "data_scadenza", "classe_energetica", "epgl", "padiglione_id"))})
    if vede["diagnosi"]:
        d.diagnosi = await _righe(s, Diagnosi, Diagnosi.sede_id == sede_id, Diagnosi.stato == "Vigente", campi=(
            "id", "descrizione", "data_redazione", "data_revisione", "superficie_utile_mq", "consumo_termico_kwh", "consumo_elettrico_kwh"))  # fmt: skip
    if vede["interventi_energia"]:
        d.interventi_energia = await _righe(s, InterventoEnergia, InterventoEnergia.sede_id == sede_id, campi=("id", "intervento", "anno", "stato", "costo"))


async def _manutenzione(c: Contesto, sede_id: int, d: DatiSede, oggi: date) -> None:
    """Impianti e autorizzazioni: lo stato dei registri visibili, con le righe scadute o vicine."""
    schede = {t.scheda for t in stato_manutenzione.con_scadenza()}
    ammesse = [x for x in sorted(schede) if await c.permesso(x)]
    if len(ammesse) < len(schede):
        d.nascoste["manutenzione"] = "Impianti e autorizzazioni di Manutenzione" + (f" ({len(schede) - len(ammesse)} registri)" if ammesse else "")
    tabelle = [t.nome for t in stato_manutenzione.con_scadenza(ammesse)]
    if ammesse and all([await colonne_tabella(c.dbd, n) is not None for n in tabelle]):
        d.manutenzione = await stato_manutenzione.della_sede(c.dbd, sede_id, ammesse, oggi)


async def _contratti(s, sede_id: int, d: DatiSede, oggi: date) -> None:
    """Contratti con un intervento sulla sede, aperti o finiti da poco, dal più recente."""
    ids = set((await s.scalars(select(Intervento.contratto_id).where(
        Intervento.sede_id == sede_id, Intervento.contratto_id.is_not(None), Intervento.valido_al.is_(None)))).all())  # fmt: skip
    if not ids:
        return
    campi = ("id", "codice", "titolo", "stato", "natura", "cig", "cup", "importo", "data_inizio", "data_fine", "operatore_id")
    righe = await _righe(s, Contratto, Contratto.id.in_(ids), campi=campi, ordine=Contratto.data_inizio.desc())
    nomi = dict((await s.execute(select(Operatore.id, Operatore.denominazione).where(Operatore.id.in_({r["operatore_id"] for r in righe} - {None})))).all())
    for r in righe:
        r["operatore"], r["aperto"] = nomi.get(r.pop("operatore_id")), r["stato"] not in CHIUSI
        if r["aperto"] or r["data_fine"] is None or (oggi - r["data_fine"]).days <= ANNI_RECENTI * 366:
            d.contratti.append(r)


def giorno(v: Any) -> date | None:
    return v.date() if isinstance(v, datetime) else v
