"""Una sede inventata in SQLite e un piccolo assemblatore, per provare DOCFAP, DIP e dossier senza il motore delle relazioni."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from common.affitti.modelli import LocazioneAttiva
from common.bim.modelli import BimModello
from common.contabilita.modelli import QuadroEconomico, VoceQuadro
from common.dati_ente.db import azzera_cache
from common.dati_ente.modelli import Ambito, BaseDati, Catasto, Comune, Contratto, Intervento, Operatore, Padiglione, Sede
from common.energia.edifici import Ape, Diagnosi
from common.manutenzione import registri  # noqa: F401  (registra le tabelle)
from common.manutenzione.autorizzazioni import Autorizzazione
from common.models import Base, Ente
from common.patrimonio.modelli import CatastoVisura
from common.prevenzione_incendi.modelli import AttivitaPI, SedeAttivitaPI
from common.prevenzione_incendi.strategia import InterventoPI, Struttura
from common.redazione.base import Contesto, Raccolta
from common.relazioni import html_relazione

ENTE = "e1"
CONDUTTORE, CF = "Bar Tigli di Ugo Esempio", "SMPGUO80A01H501U"


async def prepara():
    azzera_cache()
    motore = create_async_engine("sqlite+aiosqlite://")
    async with motore.begin() as c:
        await c.run_sync(Base.metadata.create_all)
        await c.run_sync(BaseDati.metadata.create_all)
    s = AsyncSession(motore, expire_on_commit=False)
    s.add_all([
        Ente(id=ENTE, codice="prova", nome="Ente di prova", dati_json={}, moduli_json=[]),
        Ambito(id=1, numero=1, nome="Nord"), Comune(id=1, codice_istat="099001", denominazione="Borgo Alto", provincia="AT", ambito_id=1),
        Sede(id=5, codice="1TIG", denominazione="Poliambulatorio dei Tigli", tipo="edificio", ambito_id=1, comune_id=1, destinazione="Ambulatori", possesso="proprieta",
             indirizzo="Viale dei Tigli, 10", superficie_interna_mq=Decimal(2000), superficie_lorda_mq=Decimal(2300), dismessa=False, latitudine=Decimal("44.9"), longitudine=Decimal("8.2")),
        Sede(id=6, codice="1VUO", denominazione="Sede vuota", tipo="edificio", ambito_id=1, dismessa=False),
        Padiglione(id=1, codice="A", nome="Padiglione A", sede_id=5, superficie_interna_mq=Decimal(1500)),
        Catasto(id=1, sede_id=5, foglio="12", particella="345", subalterno="2", tipo_catasto="F", categoria="B/2", superficie_catastale_mq=Decimal(1200)),
        Catasto(id=2, sede_id=5, foglio="12", particella="346", tipo_catasto="T", superficie_terreno_mq=Decimal(5000)),
        Operatore(id=1, denominazione="Impresa Finta S.r.l.", tipo="impresa"),
        Contratto(id=7, codice="26L001", anno=2026, categoria="L", sigla_operatore="XX", oggetto_breve="Prova", titolo="Rifacimento della centrale termica", stato="esecuzione",
                  operatore_id=1, importo=Decimal("250000"), data_inizio=date(2026, 1, 1), data_fine=date(2026, 6, 30)),
        Intervento(id=1, titolo="Centrale", categoria="Lavori", contratto_id=7, sede_id=5),
        LocazioneAttiva(id=1, riferimento="L1", sede_id=5, porzione="Piano terra", controparte=CONDUTTORE, controparte_cf=CF, contatti="ugo@example.it", superficie_mq=Decimal(60),
                        data_decorrenza=date(2019, 1, 1), data_scadenza=date(2025, 1, 1), canone_annuo=Decimal(6000), stato="In corso"),
        Struttura(id=1, sede_id=5, denominazione="Poliambulatorio dei Tigli", tipologia="Altra", stato="Non allineata", nel_documento=True),
        InterventoPI(id=1, struttura_id=1, descrizione="Compartimentazioni", stato="Da programmare", importo=Decimal(80000), compreso_altrove=False),
        AttivitaPI(id=1, codice="68.3.B", numero=68, sottoclasse=3, categoria="B", descrizione="Strutture sanitarie", rinnovo_anni=5, in_evidenza=False),
        SedeAttivitaPI(id=1, sede_id=5, attivita_id=1, stato="attiva", tipo_permesso="SCIA", data_scia=date(2018, 5, 1), prossimo_rinnovo=date(2023, 5, 1)),
        Ape(id=1, sede_id=5, data_redazione=date(2014, 1, 1), data_scadenza=date(2024, 1, 1), classe_energetica="E", stato="Valido"),
        Diagnosi(id=1, sede_id=5, data_redazione=date(2025, 3, 1), stato="Vigente", consumo_elettrico_kwh=Decimal(210000)),
        Autorizzazione(id=1, sede_id=5, materia="aua", tipo="AUA", stato="rilasciata", scadenza=date(2026, 3, 1), termine_rinnovo=date(2025, 9, 1)),
        BimModello(id="b1", ente_id=ENTE, sede_id=5, titolo="Architettonico", disciplina="architettonico"),
    ])  # fmt: skip
    await s.flush()
    s.add_all([
        CatastoVisura(ente_id=ENTE, catasto_id=1, catasto_uuid="u1", titolarita="Proprietà per 1/1", intestata_ente=False, data_visura=date(2020, 1, 1)),
        QuadroEconomico(id="q1", ente_id=ENTE, contratto_id=7, versione=1, nome="Iniziale", tipo="lavori", fase="iniziale", vigente=True),
    ])  # fmt: skip
    await s.flush()
    s.add_all([
        VoceQuadro(quadro_id="q1", codice="A1", sezione="A", descrizione="Lavori", importo=Decimal(2500000), aliquota_iva=Decimal(10), contrattuale=True, ordine=0),
        VoceQuadro(quadro_id="q1", codice="B5", sezione="B", descrizione="Imprevisti", importo=Decimal(300000), aliquota_iva=Decimal(10), contrattuale=False, ordine=1),
    ])  # fmt: skip
    await s.commit()
    return motore, s


def contesto(s, senza: tuple[str, ...] = ()) -> Contesto:
    """Chi chiede vede tutto, tranne le schede [senza] (anche una voce intera: «affitti»)."""

    async def permesso(voce: str) -> bool:
        return not any(voce == x or voce.startswith(x + ".") for x in senza)

    return Contesto(sessione=s, dbd=s, ente_id=ENTE, utente=SimpleNamespace(id="u"), permesso=permesso)


def risposte(domande, **valori) -> dict:
    """Come le prepara il motore: ogni codice presente, le ipotesi convertite e segnate in `_ipotesi`."""
    out: dict = {"_ipotesi": []}
    for q in domande:
        v = valori.get(q.codice)
        if v is None and q.ipotesi is not None:
            out["_ipotesi"].append(q.codice)
            v = Decimal(q.ipotesi) if q.tipo == "numero" else q.ipotesi == "si" if q.tipo == "si_no" else q.ipotesi
        out[q.codice] = v
    return out


async def rispondi(tipo, c: Contesto, soggetto: dict, **valori) -> dict:
    """Domande e risposte a giri, finché non ne arrivano di nuove."""
    date_finora: dict = {}
    for _ in range(4):
        elenco = await tipo.domande(c, {**soggetto, "risposte": date_finora, "domande": []})
        nuove = risposte(elenco, **valori)
        if set(nuove) == set(date_finora):
            return nuove
        date_finora = nuove
    raise AssertionError("le domande non finiscono")


def scrivi(v) -> str:
    if v is None:
        return ""
    if isinstance(v, Decimal):
        return f"{v:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")
    return v.strftime("%d/%m/%Y") if isinstance(v, date) else str(v)


def assembla(r: Raccolta) -> str:
    """Il documento senza modello: il testo di ripiego di ogni sezione, le tabelle e i mancanti."""
    sezioni = [{"titolo": s.titolo, "testo": "\n".join([s.testo, *s.da_verificare]),
                "tabelle": [{**t.per_api(), "righe": [[scrivi(x) for x in riga] for riga in t.righe]} for t in s.tabelle]} for s in r.sezioni]  # fmt: skip
    return html_relazione(r.titolo, r.sottotitolo, [*sezioni, {"titolo": "Mancanti", "testo": "\n".join(r.mancanti)}])
