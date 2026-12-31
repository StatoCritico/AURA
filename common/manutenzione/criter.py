"""CRITER (funzione del 23/12/2026): impianti termici nel catasto regionale, generatori e controlli.

Un impianto (una targa) può avere più generatori: le soglie di potenza guardano la SOMMA delle potenze utili dei
generatori e delle macchine frigorifere che servono lo stesso impianto, la cadenza dipende dal tipo di ogni generatore.
Le regole che cambiano da regione a regione stanno tutte in `RegoleCatasto`; quelle in uso sono dell'Emilia-Romagna
(regolamento regionale 3/4/2017 n. 1 e s.m.i.: art. 3 esclusioni, art. 9 terzo responsabile, art. 15 controllo di
efficienza energetica, Allegato B periodicità)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Numeric, SmallInteger, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione import figlie as F
from common.manutenzione import inail_impianti as INAIL
from common.manutenzione.base import STATI_IMPIANTO, Impianto, RegolaViolata, Tabella, data, unito
from common.dati_ente.modelli import BaseDati, _fk, _i, _id, _Sistema

GAS = "generatore a gas (metano o GPL)"
LIQUIDO_SOLIDO = "generatore a combustibile liquido o solido"
FRIGO = "macchina frigorifera o pompa di calore"  # elettrica, o ad assorbimento a fiamma diretta
PDC_MOTORE = "pompa di calore a motore endotermico"
PDC_ASSORBIMENTO = "pompa di calore ad assorbimento (energia termica)"
TELERISCALDAMENTO = "scambiatore di teleriscaldamento"
COGENERATORE = "cogeneratore"


@dataclass(frozen=True)
class Fascia:
    """Cadenza da [da] (compreso) in su; [primo]: mesi dall'installazione entro cui fare il primo controllo periodico."""

    da: Decimal
    mesi: int
    primo: int | None = None


@dataclass(frozen=True)
class RegoleCatasto:
    """Regole regionali dei controlli di efficienza energetica (un'altra regione: un altro oggetto come questo)."""

    fasce: dict[str, tuple[Fascia, ...]]
    rapporto: dict[str, str]
    # potenza complessiva da cui il controllo è obbligatorio, e quella con acqua calda sanitaria centralizzata
    soglia: dict[str, Decimal]
    soglia_acs: Decimal
    attivo_dal: date
    giorni_invio: int
    giorni_invio_anomalie: int
    a_potenza_elettrica: frozenset[str] = field(default_factory=lambda: frozenset({COGENERATORE}))


def _f(da: int, mesi: int, primo: int | None = None) -> Fascia:
    return Fascia(Decimal(da), mesi, primo)


# Allegato B: P = potenza termica utile nominale complessiva dell'impianto (nota 3), Pel = elettrica (nota 2).
# Note 4 e 5: generatori a gas nuovi, primo controllo dopo 4 anni (P < 35 kW) o 2 anni (P >= 35 kW), poi la cadenza.
# Soglie: l'art. 15 dice «maggiore di» 10 e 12 kW: a 10 e 12 kW esatti il controllo non è dovuto (utente, 25/12/2026). L'acqua
# calda sanitaria centralizzata resta esclusa solo «sotto» i 5 kW.
REGOLE = RegoleCatasto(
    fasce={
        LIQUIDO_SOLIDO: (_f(0, 12),),
        GAS: (_f(0, 24, 48), _f(35, 12, 24)),
        FRIGO: (_f(0, 48), _f(100, 24)),
        PDC_MOTORE: (_f(0, 48),),
        PDC_ASSORBIMENTO: (_f(0, 24),),
        TELERISCALDAMENTO: (_f(0, 48),),
        COGENERATORE: (_f(0, 48), _f(50, 24)),
    },
    rapporto={GAS: "1", LIQUIDO_SOLIDO: "1", FRIGO: "2", PDC_MOTORE: "2", PDC_ASSORBIMENTO: "2", TELERISCALDAMENTO: "3",
              COGENERATORE: "4"},
    soglia={GAS: Decimal(10), LIQUIDO_SOLIDO: Decimal(10), TELERISCALDAMENTO: Decimal(10), FRIGO: Decimal(12),
            PDC_MOTORE: Decimal(12), PDC_ASSORBIMENTO: Decimal(12), COGENERATORE: Decimal(0)},
    soglia_acs=Decimal(5),
    attivo_dal=date(2017, 6, 1),
    giorni_invio=90,
    giorni_invio_anomalie=30,
)  # fmt: skip
TIPI_GENERATORE = tuple(REGOLE.fasce)
ACQUA_CALDA, VAPORE = "acqua calda", "vapore"
FLUIDI = (ACQUA_CALDA, VAPORE, "altro")
A_COMBUSTIONE = (GAS, LIQUIDO_SOLIDO)
DENUNCIA_KW = Decimal(35)  # D.M. 1/12/1975, art. 18: oltre 35 kW

RESPONSABILI = ("ente", "terzo responsabile", "altro (es. proprietario)")
EFFICIENZA = "efficienza energetica"
MANUTENZIONE = "manutenzione"
ENTRAMBI = "manutenzione ed efficienza energetica"
TIPI_CONTROLLO = (EFFICIENZA, MANUTENZIONE, ENTRAMBI)
ESITI = ("positivo", "con raccomandazioni", "con prescrizioni", "negativo")
CHIEDONO_LAVORI = ("con prescrizioni", "negativo")


class ImpiantoTermico(_Sistema, Impianto, BaseDati):
    __tablename__ = "mt_criter_impianti"

    id: Mapped[int] = _id()
    targa: Mapped[str | None] = mapped_column(String(40), info=_i(
        "Targa dell'impianto", aiuto="Codice di targatura del catasto regionale: uno per impianto, resta anche se si cambia il generatore"))
    libretto_del: Mapped[date | None] = mapped_column(Date, info=_i("Libretto registrato il", aiuto="Registrazione del libretto nel catasto"))
    acs_centralizzata: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Acqua calda sanitaria centralizzata", aiuto="Con produzione centralizzata il controllo è dovuto anche sotto i 10 kW (esclusi sotto i 5)"))
    di_processo: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Solo di processo", aiuto="Impianto inserito in un ciclo di processo (es. vapore per sterilizzazione o lavanderia): escluso, art. 3"))
    disattivato_dal: Mapped[date | None] = mapped_column(Date, info=_i(
        "Disattivazione comunicata il", aiuto="Con la data i controlli sono sospesi: si toglie alla riattivazione"))
    responsabile: Mapped[str] = mapped_column(String(30), default="ente", info=_i("Responsabile", tipo="scelta", opzioni=list(RESPONSABILI)))
    terzo_responsabile: Mapped[str | None] = mapped_column(String(150), info=_i(
        "Terzo responsabile", aiuto="Impresa incaricata. Oltre 350 kW servono ISO 9001 o SOA OG 11/OS 28 (art. 9)"))
    incarico_dal: Mapped[date | None] = mapped_column(Date, info=_i("Incarico dal"))
    incarico_al: Mapped[date | None] = mapped_column(Date, info=_i("Incarico al"))
    incarico_comunicato: Mapped[date | None] = mapped_column(Date, info=_i(
        "Incarico comunicato il", aiuto="Lo comunica il terzo responsabile alla Regione entro 10 giorni lavorativi (revoca: 2 giorni)"))
    potenza_totale_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i(
        "Potenza complessiva (kW)", sola_lettura=True, aiuto="Somma delle potenze utili dei generatori non dismessi: decide soglie e cadenze"))
    prossimo_termine: Mapped[date | None] = mapped_column(Date, info=_i(
        "Prossimo termine", sola_lettura=True, aiuto="Il più vicino fra controllo di efficienza, manutenzione e prescrizioni da chiudere"))
    termine_di: Mapped[str | None] = mapped_column(String(150), info=_i("Che cosa scade", sola_lettura=True))
    da_fare: Mapped[str | None] = mapped_column(String(500), info=_i("Da sistemare", sola_lettura=True, aiuto="Dati e adempimenti mancanti"))


class Generatore(_Sistema, BaseDati):
    __tablename__ = "mt_criter_generatori"

    id: Mapped[int] = _id()
    impianto_id: Mapped[int] = _fk("mt_criter_impianti", "Impianto", nullable=False, fisso=True)
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione", aiuto="Es. Caldaia 1, marca, modello, matricola"))
    tipo: Mapped[str] = mapped_column(String(60), info=_i(
        "Tipo di generatore", tipo="scelta", opzioni=list(TIPI_GENERATORE),
        aiuto="Decide rapporto e cadenza. Macchina frigorifera o pompa di calore: elettrica o ad assorbimento a fiamma diretta"))
    fluido: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Fluido", tipo="scelta", opzioni=list(FLUIDI), aiuto="Solo per le caldaie. Vapore: AURA aggiunge la caldaia in PED; "
        "acqua calda, oltre 35 kW complessivi: aggiunge la denuncia in INAIL, se manca"))
    potenza_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i(
        "Potenza termica utile (kW)", aiuto="Nominale. Macchina reversibile: la maggiore fra riscaldamento e raffrescamento"))
    potenza_elettrica_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i(
        "Potenza elettrica (kW)", aiuto="Solo per i cogeneratori: la cadenza cambia a 50 kW elettrici"))
    installato_il: Mapped[date | None] = mapped_column(Date, info=_i(
        "Installato il", aiuto="Generatore a gas nuovo: primo controllo periodico dopo 4 anni (sotto 35 kW) o 2 anni (da 35 kW)"))
    stato: Mapped[str] = mapped_column(String(20), default="in esercizio", info=_i(
        "Stato", tipo="scelta", opzioni=list(STATI_IMPIANTO), aiuto="«dismesso»: non conta nella potenza e non ha scadenze"))
    cadenza_diversa_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Cadenza diversa (mesi)", minimo=1, massimo=240, aiuto="Solo se diversa da quella calcolata (altra regione, regola cambiata)"))
    manutenzione_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Manutenzione ogni (mesi)", minimo=1, massimo=240, aiuto="Dalle istruzioni dell'installatore o del fabbricante: la norma non fissa un numero"))
    cadenza_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Controllo di efficienza ogni (mesi)", sola_lettura=True, aiuto="Allegato B del regolamento, sulla potenza complessiva dell'impianto"))
    ultimo_controllo: Mapped[date | None] = mapped_column(Date, info=_i("Ultimo controllo di efficienza", sola_lettura=True))
    prossimo_controllo: Mapped[date | None] = mapped_column(Date, info=_i("Prossimo controllo di efficienza", sola_lettura=True))
    prossima_manutenzione: Mapped[date | None] = mapped_column(Date, info=_i("Prossima manutenzione", sola_lettura=True))


class ControlloTermico(_Sistema, BaseDati):
    __tablename__ = "mt_criter_controlli"

    id: Mapped[int] = _id()
    generatore_id: Mapped[int] = _fk("mt_criter_generatori", "Generatore", nullable=False, fisso=True)
    data: Mapped[date] = mapped_column(Date, info=_i("Data"))
    tipo: Mapped[str] = mapped_column(String(40), default=EFFICIENZA, info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_CONTROLLO)))
    rapporto: Mapped[str | None] = mapped_column(String(1), info=_i(
        "Rapporto tipo", tipo="scelta", opzioni=["1", "2", "3", "4"],
        aiuto="1 gruppi termici, 2 gruppi frigo, 3 scambiatori, 4 cogeneratori. Se manca: quello del generatore"))
    bollino: Mapped[str | None] = mapped_column(String(100), info=_i(
        "Bollino", aiuto="Bollino calore pulito: senza il versamento il rapporto di efficienza non è valido"))
    esito: Mapped[str] = mapped_column(String(30), default="positivo", info=_i("Esito", tipo="scelta", opzioni=list(ESITI)))
    raccomandazioni: Mapped[str | None] = mapped_column(Text, info=_i("Raccomandazioni", tipo="testo_lungo"))
    prescrizioni: Mapped[str | None] = mapped_column(Text, info=_i("Prescrizioni", tipo="testo_lungo"))
    prescrizioni_entro: Mapped[date | None] = mapped_column(Date, info=_i(
        "Prescrizioni da chiudere entro", aiuto="Rendimento sotto i limiti e non recuperabile: 180 giorni dal controllo (art. 15 c. 18)"))
    prescrizioni_chiuse: Mapped[date | None] = mapped_column(Date, info=_i("Prescrizioni chiuse il"))
    impresa: Mapped[str | None] = mapped_column(String(150), info=_i("Impresa"))
    trasmettere_entro: Mapped[date | None] = mapped_column(Date, info=_i(
        "Trasmettere entro", sola_lettura=True, aiuto="Lo fa l'impresa: 90 giorni; 30 con raccomandazioni o prescrizioni (art. 15 c. 11)"))
    trasmesso_il: Mapped[date | None] = mapped_column(Date, info=_i("Trasmesso il", aiuto="Registrazione del rapporto nel catasto regionale"))


# --------------------------------------------------------------------------- regole

def potenza_totale(generatori: list[Any]) -> Decimal | None:
    potenze = [F.numero(g.potenza_kw) for g in generatori if g.stato != "dismesso" and g.potenza_kw is not None]
    return sum(potenze, Decimal(0)) if potenze else None


def regola(g: Any, totale: Decimal | None, acs: bool = False, regole: RegoleCatasto = REGOLE) -> tuple[bool | None, Fascia | None]:
    """(obbligato, fascia) del generatore in un impianto di potenza complessiva [totale]; (None, None): dati mancanti."""
    if totale is None and g.tipo not in regole.a_potenza_elettrica:
        return None, None
    soglia = regole.soglia[g.tipo]
    if acs and g.tipo in (GAS, LIQUIDO_SOLIDO, TELERISCALDAMENTO):  # le sole pompe di calore restano escluse sotto i 12 kW (art. 3)
        soglia = regole.soglia_acs
        if totale is not None and totale < soglia:
            return False, None
    elif totale is not None and soglia and totale <= soglia:
        return False, None
    p = F.numero(g.potenza_elettrica_kw) if g.tipo in regole.a_potenza_elettrica else totale
    if p is None:
        return None, None
    return True, [f for f in regole.fasce[g.tipo] if p >= f.da][-1]


def stato_generatore(g: Any, controlli: list[Any], totale: Decimal | None, *, acs: bool = False, escluso: bool = False,
                     regole: RegoleCatasto = REGOLE) -> dict[str, Any]:  # fmt: skip
    """Cadenza e scadenze calcolate da capo su tutti i controlli validi. [escluso]: impianto di processo o disattivato."""
    efficienza = max((c.data for c in controlli if c.tipo in (EFFICIENZA, ENTRAMBI)), default=None)
    manutenzione = max((c.data for c in controlli if c.tipo in (MANUTENZIONE, ENTRAMBI)), default=None)
    r = {"cadenza_mesi": None, "ultimo_controllo": efficienza, "prossimo_controllo": None, "prossima_manutenzione": None}
    if g.stato == "dismesso" or escluso:
        return r
    r["prossima_manutenzione"] = F.dopo_mesi(manutenzione or g.installato_il, g.manutenzione_mesi)
    obbligato, fascia = regola(g, totale, acs, regole)
    mesi = g.cadenza_diversa_mesi or (fascia.mesi if obbligato and fascia else None)
    if not mesi:
        return r
    r["cadenza_mesi"] = mesi
    prossimo = F.dopo_mesi(efficienza or g.installato_il, mesi)
    if fascia and fascia.primo and not g.cadenza_diversa_mesi and g.installato_il:
        # generatore a gas nuovo: il controllo della messa in esercizio non anticipa il primo controllo periodico
        primo = F.dopo_mesi(g.installato_il, fascia.primo)
        prossimo = max(F.dopo_mesi(efficienza, mesi), primo) if efficienza else primo
    r["prossimo_controllo"] = prossimo
    return r


def invio_entro(tipo: str, esito: str, giorno: date, raccomandazioni: Any = None, prescrizioni: Any = None,
                regole: RegoleCatasto = REGOLE) -> date | None:  # fmt: skip
    """Termine per trasmettere il rapporto; quelli di sola manutenzione solo con anomalie (art. 14 c. 5)."""
    if tipo in (EFFICIENZA, ENTRAMBI):
        anomalie = esito != "positivo" or raccomandazioni or prescrizioni
        return giorno + timedelta(days=regole.giorni_invio_anomalie if anomalie else regole.giorni_invio)
    return giorno + timedelta(days=regole.giorni_invio_anomalie) if esito in CHIEDONO_LAVORI or prescrizioni else None


async def ricalcola(sessione, impianto_id: int) -> None:
    from common.dati_ente import scrittura

    imp = await scrittura.leggi(sessione, ImpiantoTermico, impianto_id, anche_chiusi=False)
    if imp is None:
        return
    generatori = await F.valide(sessione, Generatore, "impianto_id", impianto_id)
    totale = potenza_totale(generatori)
    fuori = imp.stato == "dismesso"
    escluso = fuori or bool(imp.di_processo) or imp.disattivato_dal is not None
    termini: list[tuple[date | None, str]] = []
    note: list[str] = []
    if not fuori:
        if not imp.targa and not imp.di_processo:
            note.append("manca la targa")
        if imp.responsabile == "terzo responsabile":
            if not imp.terzo_responsabile:
                note.append("manca il nome del terzo responsabile")
            if not imp.incarico_comunicato:
                note.append("incarico del terzo responsabile da comunicare")
            if imp.incarico_al:
                note.append(f"incarico del terzo responsabile fino al {F.gma(imp.incarico_al)}")
        if not generatori:
            note.append("nessun generatore")
    for g in generatori:
        nome = (g.descrizione or g.tipo)[:60]
        controlli = await F.valide(sessione, ControlloTermico, "generatore_id", g.id)
        s = stato_generatore(g, controlli, totale, acs=bool(imp.acs_centralizzata), escluso=escluso)
        F.imposta(g, s)
        if g.stato == "dismesso" or escluso:
            continue
        termini += [(s["prossimo_controllo"], f"controllo di efficienza: {nome}"), (s["prossima_manutenzione"], f"manutenzione: {nome}")]
        if g.potenza_kw is None:
            note.append(f"{nome}: manca la potenza (la somma è parziale)")
        elif regola(g, totale)[0] is None:
            note.append(f"{nome}: manca la potenza elettrica")
        if s["cadenza_mesi"] and not s["ultimo_controllo"]:
            if g.installato_il is None:
                note.append(f"{nome}: servono la data d'installazione o l'ultimo controllo")
            elif g.installato_il >= REGOLE.attivo_dal:
                note.append(f"{nome}: manca il controllo della prima messa in esercizio")
        for c in controlli:
            if (c.esito in CHIEDONO_LAVORI or c.prescrizioni) and not c.prescrizioni_chiuse:
                if c.prescrizioni_entro:
                    termini.append((c.prescrizioni_entro, f"prescrizioni: {nome}"))
                else:
                    note.append(f"{nome}: prescrizioni del {F.gma(c.data)} aperte")
            if c.trasmettere_entro and not c.trasmesso_il:
                note.append(f"{nome}: rapporto del {F.gma(c.data)} da trasmettere entro il {F.gma(c.trasmettere_entro)}")
            if c.tipo in (EFFICIENZA, ENTRAMBI) and not c.bollino:
                note.append(f"{nome}: rapporto del {F.gma(c.data)} senza bollino")
    quando, cosa = F.primo_termine(termini)
    F.imposta(imp, {"potenza_totale_kw": totale, "prossimo_termine": quando, "termine_di": cosa, "da_fare": F.testo(note)})
    await sessione.flush()


async def prepara_impianto(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    await INAIL.controlla_sede(sessione, valori, attuale)
    u = unito(valori, attuale, "incarico_dal", "incarico_al", "targa")
    if u["incarico_dal"] and u["incarico_al"] and data(u["incarico_al"]) < data(u["incarico_dal"]):
        raise RegolaViolata("L'incarico del terzo responsabile finisce prima di cominciare")
    if valori.get("targa"):
        valori["targa"] = valori["targa"].strip().upper()
        doppio = await sessione.scalar(select(ImpiantoTermico.id).where(
            ImpiantoTermico.targa == valori["targa"], ImpiantoTermico.valido_al.is_(None),
            ImpiantoTermico.id != (attuale.id if attuale is not None else 0)).limit(1))
        if doppio is not None:
            raise RegolaViolata(f"La targa {valori['targa']} è già dell'impianto {doppio}: ogni impianto ha la sua")
    return valori


async def prepara_generatore(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    if attuale is None:
        await F.padre(sessione, ImpiantoTermico, valori.get("impianto_id"), "Impianto")
    F.non_negativi(valori, potenza_kw="Potenza termica", potenza_elettrica_kw="Potenza elettrica")
    return valori


async def prepara_controllo(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    g = await F.padre(sessione, Generatore, valori.get("generatore_id") if attuale is None else attuale.generatore_id, "Generatore")
    F.non_futura(valori, data="Controllo", trasmesso_il="Trasmissione", prescrizioni_chiuse="Prescrizioni chiuse")
    u = unito(valori, attuale, "data", "tipo", "esito", "raccomandazioni", "prescrizioni", "prescrizioni_entro", "prescrizioni_chiuse",
              "trasmesso_il", "rapporto")
    giorno = data(u["data"])
    for campo, nome in (("prescrizioni_entro", "Il termine delle prescrizioni"), ("prescrizioni_chiuse", "La chiusura delle prescrizioni"),
                        ("trasmesso_il", "La trasmissione")):
        if u[campo] and data(u[campo]) < giorno:
            raise RegolaViolata(f"{nome} è prima del controllo")
    tipo = u["tipo"] or EFFICIENZA
    if tipo in (EFFICIENZA, ENTRAMBI) and not u["rapporto"]:
        valori["rapporto"] = REGOLE.rapporto[g.tipo]
    valori["trasmettere_entro"] = invio_entro(tipo, u["esito"] or "positivo", giorno, u["raccomandazioni"], u["prescrizioni"])
    return valori


async def dopo_impianto(sessione, o) -> None:
    await ricalcola(sessione, o.id)


async def collega_pressione(sessione, impianto_id: int) -> None:
    """Caldaie a vapore → attrezzature a pressione (PED); ad acqua calda oltre 35 kW complessivi → denuncia INAIL dell'impianto
    (indicazione dell'utente, 25/12/2026). Una riga sola per generatore o impianto: se c'è già, o è stata tolta a mano, non si rifà."""
    from common.manutenzione.inail import DA_PRESENTARE, RISCALDAMENTO, PraticaInail
    from common.manutenzione.inail_impianti import aggiungi, conta
    from common.manutenzione.tecnici import DICO, LIBRETTO, Pressione
    from common.dati_ente import scrittura

    imp = await scrittura.leggi(sessione, ImpiantoTermico, impianto_id, anche_chiusi=False)
    if imp is None or imp.stato == "dismesso":
        return
    caldaie = [g for g in await F.valide(sessione, Generatore, "impianto_id", impianto_id) if g.stato != "dismesso" and g.tipo in A_COMBUSTIONE]
    nota = "Riga creata da AURA da CRITER"
    for g in caldaie:
        if g.fluido == VAPORE and await sessione.scalar(select(Pressione.id).where(Pressione.generatore_id == g.id).limit(1)) is None:
            sessione.add(Pressione(
                sede_id=imp.sede_id, padiglione_id=imp.padiglione_id, tipo="generatore di vapore", descrizione=g.descrizione or imp.descrizione,
                ubicazione=imp.ubicazione, codice_impianto=imp.codice_impianto, stato=g.stato, messa_in_servizio=g.installato_il, fluido="vapore d'acqua",
                gruppo_fluido="2", generatore_id=g.id, doc_mancanti=f"{DICO}, {LIBRETTO}", origine="aura", creato_da=g.modificato_da or g.creato_da, note=nota))
    acqua = [g for g in caldaie if g.fluido == ACQUA_CALDA]
    if acqua and (potenza_totale(acqua) or 0) > DENUNCIA_KW:
        # anche una denuncia scritta a mano per lo stesso padiglione vale: non se ne aggiunge una seconda
        stessa = select(PraticaInail.id).where((PraticaInail.impianto_termico_id == imp.id) | (
            (PraticaInail.sede_id == imp.sede_id) & (PraticaInail.riguarda == RISCALDAMENTO) & PraticaInail.valido_al.is_(None)
            & PraticaInail.impianto_termico_id.is_(None)
            & ((PraticaInail.padiglione_id == imp.padiglione_id) if imp.padiglione_id else PraticaInail.padiglione_id.is_(None))))
        if await sessione.scalar(stessa.limit(1)) is None:
            pratica = PraticaInail(
                sede_id=imp.sede_id, padiglione_id=imp.padiglione_id, riguarda=RISCALDAMENTO, tipo="denuncia dell'impianto", stato=DA_PRESENTARE,
                oggetto=(imp.descrizione or imp.ubicazione or imp.targa or "centrale termica")[:255], codice_impianto=imp.codice_impianto, impianto_termico_id=imp.id,
                origine="aura", creato_da=acqua[0].modificato_da or acqua[0].creato_da,
                note=nota + ": se la denuncia c'è già, scrivi data, matricola e stato «accolta»")
            sessione.add(pratica)
            await sessione.flush()
            await aggiungi(sessione, pratica, "mt_criter_impianti", imp, pratica.creato_da, "aura")
            await conta(sessione, [pratica.id])
    await sessione.flush()


async def dopo_generatore(sessione, o) -> None:
    await ricalcola(sessione, o.impianto_id)
    await collega_pressione(sessione, o.impianto_id)


async def dopo_controllo(sessione, o) -> None:
    from common.dati_ente import scrittura

    g = await scrittura.leggi(sessione, Generatore, o.generatore_id)
    await ricalcola(sessione, g.impianto_id)


async def eliminato_impianto(sessione, o) -> None:
    await INAIL.eliminato_impianto("mt_criter_impianti")(sessione, o)
    for g in await F.chiudi_figlie(sessione, Generatore, "impianto_id", o):
        await F.chiudi_figlie(sessione, ControlloTermico, "generatore_id", g)


async def eliminato_generatore(sessione, o) -> None:
    await F.chiudi_figlie(sessione, ControlloTermico, "generatore_id", o)
    await ricalcola(sessione, o.impianto_id)


def etichetta_impianto(o: ImpiantoTermico) -> str:
    return " – ".join(x for x in (o.targa, o.descrizione or o.ubicazione, o.codice_impianto) if x)[:120] or f"impianto {o.id}"


def etichetta_generatore(o: Generatore) -> str:
    return f"{o.descrizione or o.tipo} (impianto {o.impianto_id})"[:120]


TABELLE = [
    Tabella("mt_criter_impianti", ImpiantoTermico, "manutenzione.criter", "criter", "Impianti termici", etichetta_impianto,
            ordine="prossimo_termine", scadenza="prossimo_termine", prepara=prepara_impianto, dopo=dopo_impianto,
            dopo_elimina=eliminato_impianto),
    Tabella("mt_criter_generatori", Generatore, "manutenzione.criter", "criter", "Generatori", etichetta_generatore,
            ordine="impianto_id", scadenza="prossimo_controllo", prepara=prepara_generatore, dopo=dopo_generatore,
            dopo_elimina=eliminato_generatore),
    Tabella("mt_criter_controlli", ControlloTermico, "manutenzione.criter", "criter", "Controlli degli impianti termici",
            lambda o: f"{o.tipo} del {F.gma(o.data)}", ordine="data", decrescente=True, prepara=prepara_controllo,
            dopo=dopo_controllo, dopo_elimina=dopo_controllo),
]  # fmt: skip
