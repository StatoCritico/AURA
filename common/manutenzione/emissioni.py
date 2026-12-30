"""AUA ed emissioni in atmosfera (23/12/2026): impianti di combustione e punti di emissione, analisi e comunicazioni.
I titoli (AUA, adesione ad autorizzazione generale) stanno in mt_autorizzazioni, materia «aua».

Norme (D.Lgs. 152/2006, Parte quinta; testo controllato il 23/12/2026: il D.Lgs. 28/9/2026 n. 197 tocca gli artt. 273, 275,
298-bis e gli allegati II e IV, non gli articoli usati qui):
- art. 268 c. 1 gg-bis: medio impianto di combustione = potenza termica nominale da 1 MW a meno di 50 MW; esistente se in
  esercizio prima del 20/12/2018 (o autorizzato prima del 19/12/2017 e in esercizio entro il 20/12/2018);
- art. 273-bis c. 5: limiti per gli esistenti dall'1/1/2025, fino a 5 MW (compresi) dall'1/1/2030; c. 6 e 7: domanda, o
  comunicazione se l'autorizzazione è già conforme, almeno due anni prima;
- art. 273-bis c. 8 e c. 10 q-bis, artt. 270 e 272 c. 1: aggregazione. La valuta l'autorità competente: AURA la segnala
  (riepilogo), la applica solo se l'utente scrive la potenza aggregata;
- art. 273-bis c. 15 e 16: esenzione fino a 500 ore operative l'anno; ore comunicate entro l'1 marzo dal secondo anno
  civile dopo il rilascio (esistenti) o dal primo (nuovi);
- artt. 282-286: impianto termico civile (solo riscaldamento, climatizzazione, acqua sanitaria) sotto 3 MW: Titolo II; medio
  impianto termico civile da 1 MW: esistente, atto per il registro entro il 31/10/2028 (art. 284 c. 2-ter) e valori
  dall'1/1/2029 (art. 286 c. 1-bis); nuovo, atto almeno 60 giorni prima della messa in esercizio (art. 284 c. 2-bis)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Numeric, SmallInteger, String, select
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.base import (
    Impianto,
    RegolaViolata,
    Tabella,
    aggiungi_mesi,
    data,
    unito,
)
from common.manutenzione.eventi import (
    controlla_padre,
    da_ricalcolare,
    figlie,
    mesi_positivi,
    non_futura,
    prima_scadenza,
    valida,
)
from common.dati_ente.modelli import BaseDati, Sede, _fk, _i, _id, _Sistema
from common.patrimonio.in_costruzione import Esclusioni, esclusioni

SCHEDA = "manutenzione.autorizzazioni"
TIPI = ("caldaia", "generatore di vapore", "cogeneratore", "gruppo elettrogeno", "altro")
COMBUSTIBILI = ("metano", "gasolio", "GPL", "biogas o biometano", "biomassa", "olio combustibile", "altro")
CIVILE = "impianto termico civile"
USI = (CIVILE, "altro uso")
SERVIZI = ("ordinario", "riserva", "emergenza")
ESENZIONE = ("da chiedere", "sì", "no")
ADEGUAMENTI = ("da valutare", "domanda presentata", "conformità comunicata", "adeguato", "non dovuto")
TIPI_CONTROLLO = ("analisi alle emissioni", "comunicazione ore di funzionamento", "controllo dell'ente", "altro")

NUOVO_DAL = date(2018, 12, 20)
MEDIO, GRANDE, SOGLIA_5, SOGLIA_CIVILE = Decimal(1), Decimal(50), Decimal(5), Decimal(3)


class ImpiantoEmissioni(_Sistema, Impianto, BaseDati):
    __tablename__ = "mt_emissioni_impianti"

    id: Mapped[int] = _id()
    sigla: Mapped[str | None] = mapped_column(String(30), info=_i("Punto di emissione", aiuto="Sigla nell'autorizzazione (es. E1)"))
    tipo: Mapped[str] = mapped_column(String(30), info=_i("Tipo", tipo="scelta", opzioni=list(TIPI)))
    combustibile: Mapped[str | None] = mapped_column(String(30), info=_i("Combustibile", tipo="scelta", opzioni=list(COMBUSTIBILI)))
    potenza_mw: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), info=_i(
        "Potenza termica nominale (MW)", aiuto="Al focolare, in MW (1.200 kW = 1,2), non la potenza elettrica: art. 268 c. 1 hh D.Lgs. 152/2006"))
    potenza_aggregata_mw: Mapped[Decimal | None] = mapped_column(Numeric(8, 3), info=_i(
        "Potenza aggregata (MW)", aiuto="Solo se l'autorizzazione o l'ente considera più impianti come uno solo (art. 273-bis c. 8, "
        "art. 270): non se ciascuno è sotto 1 MW e non hanno un camino comune (c. 10 q-bis)"))
    uso: Mapped[str] = mapped_column(String(30), default="altro uso", info=_i(
        "Uso", tipo="scelta", opzioni=list(USI), aiuto="Impianto termico civile: solo riscaldamento, climatizzazione e acqua sanitaria "
        "(art. 283); vapore per sterilizzazione o cucine e cogenerazione: altro uso"))
    servizio: Mapped[str] = mapped_column(String(20), default="ordinario", info=_i(
        "Servizio", tipo="scelta", opzioni=list(SERVIZI), aiuto="Riserva: funziona solo al posto di un altro spento. Emergenza: gruppi di soccorso"))
    data_esercizio: Mapped[date | None] = mapped_column(Date, info=_i(
        "Messa in esercizio", aiuto="Prima del 20/12/2018: impianto esistente (art. 268 c. 1 gg-bis)"))
    autorizzazione_id: Mapped[int | None] = _fk("mt_autorizzazioni", "Autorizzazione", aiuto="Facoltativa: il titolo che comprende l'impianto")
    frequenza_analisi_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Analisi ogni (mesi)", aiuto="Come scritto nell'autorizzazione; vuoto se non prevista"))
    esenzione_500: Mapped[str | None] = mapped_column(String(15), info=_i(
        "Usa l'esenzione 500 ore", tipo="scelta", opzioni=list(ESENZIONE), aiuto="Per i gruppi di riserva o emergenza da 1 MW: AURA lo chiede finché non si sa"))
    esenzione_ore_dal: Mapped[date | None] = mapped_column(Date, info=_i(
        "Esenzione 500 ore: atto del", aiuto="Data dell'autorizzazione che riconosce l'esenzione (art. 273-bis c. 15 e 16): da qui le "
        "comunicazioni delle ore entro l'1 marzo. Non è automatica per gli impianti di emergenza"))
    adeguamento: Mapped[str] = mapped_column(String(30), default="da valutare", info=_i(
        "Adeguamento", tipo="scelta", opzioni=list(ADEGUAMENTI), aiuto="Domanda o comunicazione dell'art. 273-bis c. 6-7, o atto per il registro dell'art. 284"))
    classificazione: Mapped[str | None] = mapped_column(String(60), info=_i("Classificazione", sola_lettura=True))
    esistente: Mapped[str | None] = mapped_column(String(20), info=_i("Esistente o nuovo", sola_lettura=True))
    termine_domanda: Mapped[date | None] = mapped_column(Date, info=_i(
        "Domanda entro", sola_lettura=True, aiuto="Due anni prima dei nuovi limiti (art. 273-bis c. 6); 31/10/2028 per i medi impianti termici civili esistenti"))
    termine_limiti: Mapped[date | None] = mapped_column(Date, info=_i(
        "Nuovi limiti dal", sola_lettura=True, aiuto="1/1/2025, 1/1/2030 fino a 5 MW (art. 273-bis c. 5); 1/1/2029 per i termici civili (art. 286 c. 1-bis)"))
    ultima_analisi: Mapped[date | None] = mapped_column(Date, info=_i("Ultima analisi", sola_lettura=True, aiuto="Dai controlli registrati"))
    prossima_analisi: Mapped[date | None] = mapped_column(Date, info=_i("Prossima analisi", sola_lettura=True))
    prossima_comunicazione: Mapped[date | None] = mapped_column(Date, info=_i("Comunicare le ore entro", sola_lettura=True))
    prossima_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Prossima scadenza", sola_lettura=True))
    prossimo_adempimento: Mapped[str | None] = mapped_column(String(120), info=_i("Che cosa scade", sola_lettura=True))
    da_completare: Mapped[str | None] = mapped_column(String(255), info=_i("Da completare", sola_lettura=True))


class ControlloEmissioni(_Sistema, BaseDati):
    __tablename__ = "mt_emissioni_controlli"

    id: Mapped[int] = _id()
    impianto_id: Mapped[int] = _fk("mt_emissioni_impianti", "Impianto", nullable=False)
    tipo: Mapped[str] = mapped_column(String(40), default=TIPI_CONTROLLO[0], info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_CONTROLLO)))
    data: Mapped[date] = mapped_column(Date, info=_i("Data", aiuto="Del campionamento, o dell'invio della comunicazione"))
    esito: Mapped[str | None] = mapped_column(String(30), info=_i("Esito", tipo="scelta", opzioni=["conforme", "non conforme", "in attesa"]))
    ore_operative: Mapped[int | None] = mapped_column(SmallInteger, info=_i("Ore operative", aiuto="Dell'anno precedente, per la comunicazione delle ore"))
    laboratorio: Mapped[str | None] = mapped_column(String(100), info=_i("Laboratorio o ente"))
    rapporto: Mapped[str | None] = mapped_column(String(100), info=_i("Rapporto di prova o protocollo"))


# ------------------------------------------------------------------ regole

def classifica(potenza, uso: str | None, esercizio: date | None, aggregata=None) -> dict[str, Any]:
    """Classificazione, esistente o nuovo, termine della domanda e data dei nuovi limiti."""
    r: dict[str, Any] = dict.fromkeys(("classificazione", "esistente", "termine_domanda", "termine_limiti"))
    if potenza is None and aggregata is None:
        return r
    p = Decimal(str(aggregata if aggregata is not None else potenza))
    if p < MEDIO:
        return r | {"classificazione": "sotto 1 MW"}
    if p >= GRANDE:
        return r | {"classificazione": "grande impianto di combustione (da 50 MW)"}
    civile = uso == CIVILE and p < SOGLIA_CIVILE
    r["classificazione"] = "medio impianto termico civile" if civile else "medio impianto di combustione"
    if esercizio is None:
        return r
    if esercizio == NUOVO_DAL and not civile:  # esistente solo se autorizzato prima del 19/12/2017
        return r | {"esistente": "da verificare"}
    if esercizio >= NUOVO_DAL:
        return r | {"esistente": "nuovo", "termine_domanda": esercizio - timedelta(days=60) if civile else None}
    r["esistente"] = "esistente"
    if civile:
        return r | {"termine_domanda": date(2028, 10, 31), "termine_limiti": date(2029, 1, 1)}
    limiti = date(2030, 1, 1) if p <= SOGLIA_5 else date(2025, 1, 1)
    return r | {"termine_domanda": aggiungi_mesi(limiti, -24), "termine_limiti": limiti}


def comunicazione_ore(atto: date | None, esistente: str | None, comunicate: list[date]) -> date | None:
    """Prossimo 1 marzo per le ore operative dell'anno prima: dopo l'ultima comunicazione, o il primo dovuto."""
    if atto is None:
        return None
    anno = atto.year + (1 if esistente == "nuovo" else 2)
    if comunicate:
        anno = max(anno, max(comunicate).year + 1)
    return date(anno, 3, 1)


def da_chiedere(servizio: str | None, classificazione: str | None, risposta: str | None, atto: date | None) -> bool:
    """Riserva o emergenza, medio impianto (o potenza non nota): va chiesto se usa l'esenzione delle 500 ore (utente, 25/12/2026)."""
    return (servizio in ("riserva", "emergenza") and risposta in (None, "da chiedere") and atto is None
            and (classificazione is None or classificazione.startswith("medio impianto di")))


async def ricalcola(sessione, impianto_id: int) -> None:
    o = await sessione.get(ImpiantoEmissioni, impianto_id)
    if o is None:
        return
    controlli = await figlie(sessione, ControlloEmissioni, "impianto_id", o.id, ControlloEmissioni.data)
    for k, v in classifica(o.potenza_mw, o.uso, o.data_esercizio, o.potenza_aggregata_mw).items():
        setattr(o, k, v)
    o.ultima_analisi = max((c.data for c in controlli if c.tipo == TIPI_CONTROLLO[0]), default=None)
    o.prossima_analisi = aggiungi_mesi(o.ultima_analisi, o.frequenza_analisi_mesi) if o.ultima_analisi and o.frequenza_analisi_mesi else None
    o.prossima_comunicazione = comunicazione_ore(o.esenzione_ore_dal, o.esistente, [c.data for c in controlli if c.tipo == TIPI_CONTROLLO[1]])
    mancanti = []
    if o.potenza_mw is None:
        mancanti.append("potenza termica")
    elif o.classificazione and o.classificazione.startswith("medio") and o.data_esercizio is None:
        mancanti.append("data di messa in esercizio")
    if o.esistente == "da verificare":
        mancanti.append("in esercizio dal 20/12/2018: esistente solo se autorizzato prima del 19/12/2017")
    if da_chiedere(o.servizio, o.classificazione, o.esenzione_500, o.esenzione_ore_dal):
        mancanti.append("chiedere se si usa l'esenzione delle 500 ore")
    elif o.esenzione_500 == "sì" and o.esenzione_ore_dal is None:
        mancanti.append("atto che riconosce l'esenzione delle 500 ore")
    if o.frequenza_analisi_mesi and o.ultima_analisi is None:
        mancanti.append("ultima analisi")
    if o.stato == "dismesso":
        o.prossima_scadenza = o.prossimo_adempimento = o.da_completare = None
        return
    termini = [(o.prossima_analisi, "analisi alle emissioni"), (o.prossima_comunicazione, "comunicazione delle ore operative")]
    if o.adeguamento == "da valutare":
        termini.append((o.termine_domanda, "atto per il registro dei medi impianti termici civili (art. 284)" if o.classificazione == "medio impianto termico civile"
                        else "domanda o comunicazione di adeguamento (art. 273-bis)"))  # fmt: skip
    elif o.adeguamento in ("domanda presentata", "conformità comunicata"):
        termini.append((o.termine_limiti if o.adeguamento == "domanda presentata" else None, "rispetto dei nuovi limiti"))
    o.prossima_scadenza, o.prossimo_adempimento = prima_scadenza(termini)
    o.da_completare = "; ".join(mancanti)[:255] or None


async def prepara_impianto(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    u = unito(valori, attuale, "potenza_mw", "potenza_aggregata_mw")
    for v in u.values():
        if v is not None and not 0 < v < 1000:
            raise RegolaViolata("La potenza termica è in MW (1.200 kW = 1,2) e deve essere maggiore di zero")
    if u["potenza_mw"] is not None and u["potenza_aggregata_mw"] is not None and u["potenza_aggregata_mw"] < u["potenza_mw"]:
        raise RegolaViolata("La potenza aggregata comprende l'impianto: non può essere minore della sua potenza")
    mesi_positivi(valori, "frequenza_analisi_mesi")
    return valori


async def prepara_controllo(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    await controlla_padre(sessione, valori, attuale, "impianto_id", ImpiantoEmissioni, "Impianto")
    non_futura(valori, "data", "Data")
    ore = valori.get("ore_operative")
    if ore is not None and not 0 <= ore <= 8784:
        raise RegolaViolata("Le ore operative di un anno vanno da 0 a 8.784")
    return valori


async def dopo_impianto(sessione, o) -> None:
    await ricalcola(sessione, o.id)


async def dopo_controllo(sessione, c) -> None:
    for i in da_ricalcolare(sessione, ImpiantoEmissioni, c.impianto_id):
        await ricalcola(sessione, i)


async def riepilogo(sessione, es: Esclusioni | None = None) -> list[dict[str, Any]]:
    """Per sede: impianti non dismessi, potenza sommata (senza le riserve) e se c'è un'aggregazione da valutare: almeno due
    impianti che insieme arrivano a 1 MW, o a cambiare fascia, e nessuna potenza aggregata indicata. È la base di domande e
    comunicazioni per l'AUA: senza le sedi in costruzione, che chi chiama trova in [es]."""
    es = es or await esclusioni(sessione)
    m = ImpiantoEmissioni
    q = (select(m, Sede.codice, Sede.denominazione).join(Sede, Sede.id == m.sede_id)
         .where(valida(m), m.stato != "dismesso").order_by(Sede.codice, m.id))  # fmt: skip
    sedi: dict[int, dict[str, Any]] = {}
    for o, codice, nome in (await sessione.execute(q)).all():
        if not es.tiene(o.sede_id, o.padiglione_id):
            continue
        s = sedi.setdefault(o.sede_id, {"sede_id": o.sede_id, "sede": f"{codice} – {nome}", "impianti": 0, "contati": 0, "senza_potenza": 0,
                                        "somma": Decimal(0), "massima": Decimal(0), "aggregata": False, "medi": 0, "prossima_scadenza": None})  # fmt: skip
        s["impianti"] += 1
        s["medi"] += bool(o.classificazione and o.classificazione.startswith("medio"))
        s["aggregata"] |= o.potenza_aggregata_mw is not None
        if o.potenza_mw is None:
            s["senza_potenza"] += 1
        elif o.servizio != "riserva":
            s["contati"] += 1
            s["somma"] += o.potenza_mw
            s["massima"] = max(s["massima"], o.potenza_mw)
        if o.prossima_scadenza and (s["prossima_scadenza"] is None or o.prossima_scadenza < s["prossima_scadenza"]):
            s["prossima_scadenza"] = o.prossima_scadenza

    def gradino(p: Decimal) -> int:
        return (p >= MEDIO) + (p > SOGLIA_5) + (p >= GRANDE)

    return [{
        "sede_id": s["sede_id"], "sede": s["sede"], "impianti": s["impianti"], "medi": s["medi"], "senza_potenza": s["senza_potenza"],
        "potenza_mw": float(s["somma"]),
        "aggregazione_da_valutare": s["contati"] > 1 and not s["aggregata"] and gradino(s["somma"]) > gradino(s["massima"]),
        "prossima_scadenza": s["prossima_scadenza"].isoformat() if s["prossima_scadenza"] else None,
    } for s in sedi.values()]  # fmt: skip


def etichetta_impianto(o: ImpiantoEmissioni) -> str:
    return " – ".join(x for x in (o.sigla, o.tipo, o.descrizione or o.codice_impianto) if x)[:120] + f" (n. {o.id})"


TABELLE = [
    Tabella("mt_emissioni_impianti", ImpiantoEmissioni, SCHEDA, "aua", "Impianti di combustione e punti di emissione",
            etichetta_impianto, ordine="sede_id", scadenza="prossima_scadenza", prepara=prepara_impianto, dopo=dopo_impianto),
    Tabella("mt_emissioni_controlli", ControlloEmissioni, SCHEDA, "aua", "Analisi e comunicazioni sulle emissioni",
            lambda o: f"{o.tipo} del {data(o.data):%d/%m/%Y}", ordine="data", decrescente=True,
            prepara=prepara_controllo, dopo=dopo_controllo, dopo_elimina=dopo_controllo),
]  # fmt: skip
