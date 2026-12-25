"""Acqua e legionella (23/12/2026): valutazioni del rischio, campionamenti e misure correttive per ogni impianto idrico di una sede. Le sanificazioni
non le gestisce l'ufficio tecnico: non ci sono (utente, 25/12/2026).

AURA ordina i dati e riporta la tabella delle linee guida: NON decide. Le azioni le decide il gruppo multidisciplinare (o il
CIO e la direzione sanitaria), e la decisione si scrive nella campagna.

Norme (controllate il 23/12/2026):
- Linee guida regionali dell'Emilia-Romagna, D.G.R. 828 del 12/6/2017 (testo letto il 25/12/2026): par. 7.4.1, valutazione almeno
  annuale; campionamento almeno ogni sei mesi, ogni tre nei reparti con pazienti a rischio molto elevato, dove la Legionella deve
  essere assente. Tabella 13: reti delle strutture sanitarie senza casi, acqua calda e fredda a parte; Tabella 5: reti con casi;
  Tabelle 9 e 6: torri evaporative senza e con casi;
- procedura aziendale (utente, 25/12/2026): sei mesi anche nelle sedi senza ricovero, due per le torri evaporative, tre per i riuniti;
  il team locale legionella (TLL) può decidere frequenze più strette, anche dopo un evento;
- D.Lgs. 18/2023, art. 6 c. 8 e art. 9 (con il D.Lgs. 102/2025): il gestore della distribuzione interna (GIDI) degli edifici
  prioritari valuta il rischio la prima volta entro il 12/1/2029 e la riesamina almeno ogni sei anni; Allegato VIII: classe A
  strutture con ricovero (piano di sicurezza dell'acqua, team multidisciplinare), B senza ricovero (piano di autocontrollo)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Integer, Numeric, SmallInteger, String, Text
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
)
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema

SCHEDA = "manutenzione.acqua"
RETE = "rete idrico-sanitaria"
TORRE, RIUNITO = "torre o condensatore evaporativo", "riunito odontoiatrico"
TIPI_IMPIANTO = (RETE, TORRE, "piscina o vasca", RIUNITO, "altro")
CLASSI = ("A", "B", "C", "D", "nessuna")
LEGIONELLA, DISTRIBUZIONE = "rischio legionella", "distribuzione interna (D.Lgs. 18/2023)"
PERIODICA, DOPO_DISINFEZIONE = "periodica", "dopo disinfezione"
MOTIVI = (PERIODICA, "ricampionamento", DOPO_DISINFEZIONE, "caso di legionellosi", "riapertura di un reparto", "altro")
ACQUE = ("calda", "fredda", "altro")
PRIMA_VALUTAZIONE = date(2029, 1, 12)
FASCE = ("fino a 100", "101-1.000", "1.001-10.000", "oltre 10.000")
FILTRI = ("con filtro", "senza filtro")
PUNTI = ("utenza (senza scorrimento)", "impianto (dopo scorrimento)")
RIFERIMENTO = "Riferimento: D.G.R. Emilia-Romagna 828/2017. Decidono il responsabile della struttura e il team locale legionella (TLL), non AURA."


class ImpiantoIdrico(_Sistema, Impianto, BaseNocobase):
    __tablename__ = "mt_acqua_impianti"

    id: Mapped[int] = _id()
    tipo: Mapped[str] = mapped_column(String(40), default=RETE, info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_IMPIANTO)))
    classe: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Classe dell'edificio", tipo="scelta", opzioni=list(CLASSI), aiuto="Allegato VIII D.Lgs. 18/2023. A: strutture con ricovero; B: senza ricovero; "
        "C: ricettive, ristorazione, mense; D: caserme, sport, piscine; nessuna: edificio non prioritario"))
    rischio_molto_elevato: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Pazienti a rischio molto elevato", aiuto="Trapianti, oncologie, ematologie, terapia intensiva neonatale, vasche per il parto (D.G.R. 828/2017): l'acqua deve essere priva di Legionella"))
    gidi: Mapped[str | None] = mapped_column(String(100), info=_i("GIDI", aiuto="Gestore idrico della distribuzione interna (D.Lgs. 18/2023)"))
    responsabile: Mapped[str | None] = mapped_column(String(100), info=_i("Team leader o responsabile"))
    valutazione_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Revisione della valutazione ogni (mesi)", aiuto="Proposta: 12, la valutazione si rivede almeno ogni anno"))
    campionamento_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Campionamento ogni (mesi)", aiuto="Proposta: 6; 3 con pazienti a rischio molto elevato e per i riuniti; 2 per le torri evaporative"))
    tll_mesi: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Frequenza del TLL (mesi)", aiuto="Più stretta di quella ordinaria, decisa dal team locale legionella; vuoto se non c'è"))
    tll_dal: Mapped[date | None] = mapped_column(Date, info=_i("Decisa il"))
    tll_fino_al: Mapped[date | None] = mapped_column(Date, info=_i("Valida fino al", aiuto="Poi si torna alla frequenza ordinaria; vuoto: fino a nuova decisione"))
    tll_motivo: Mapped[str | None] = mapped_column(String(255), info=_i("Motivo della frequenza", aiuto="Es. evento n. 5 del registro, verbale del TLL"))
    ultima_valutazione: Mapped[date | None] = mapped_column(Date, info=_i("Ultima valutazione", sola_lettura=True))
    prossima_valutazione: Mapped[date | None] = mapped_column(Date, info=_i("Prossima revisione", sola_lettura=True))
    prossima_distribuzione: Mapped[date | None] = mapped_column(Date, info=_i(
        "Valutazione D.Lgs. 18/2023 entro", sola_lettura=True, aiuto="Prima entro il 12/1/2029, poi almeno ogni 6 anni (art. 6 c. 8)"))
    ultimo_campionamento: Mapped[date | None] = mapped_column(Date, info=_i("Ultimo campionamento periodico", sola_lettura=True))
    prossimo_campionamento: Mapped[date | None] = mapped_column(Date, info=_i("Prossimo campionamento", sola_lettura=True))
    misure_aperte: Mapped[int] = mapped_column(Integer, default=0, info=_i("Misure aperte", sola_lettura=True))
    prossima_scadenza: Mapped[date | None] = mapped_column(Date, info=_i("Prossima scadenza", sola_lettura=True))
    prossimo_adempimento: Mapped[str | None] = mapped_column(String(120), info=_i("Che cosa scade", sola_lettura=True))
    da_completare: Mapped[str | None] = mapped_column(String(255), info=_i("Da completare", sola_lettura=True))


class Valutazione(_Sistema, BaseNocobase):
    __tablename__ = "mt_acqua_valutazioni"

    id: Mapped[int] = _id()
    impianto_id: Mapped[int] = _fk("mt_acqua_impianti", "Impianto idrico", nullable=False)
    tipo: Mapped[str] = mapped_column(String(50), default=LEGIONELLA, info=_i("Valutazione", tipo="scelta", opzioni=[LEGIONELLA, DISTRIBUZIONE]))
    data: Mapped[date] = mapped_column(Date, info=_i("Data"))
    redatta_da: Mapped[str | None] = mapped_column(String(100), info=_i("Redatta da"))
    livello: Mapped[str | None] = mapped_column(String(50), info=_i("Livello di rischio", aiuto="Come scritto nel documento"))
    documento: Mapped[str | None] = mapped_column(String(100), info=_i("Documento o protocollo"))


class Campagna(_Sistema, BaseNocobase):
    __tablename__ = "mt_acqua_campagne"

    id: Mapped[int] = _id()
    impianto_id: Mapped[int] = _fk("mt_acqua_impianti", "Impianto idrico", nullable=False)
    data: Mapped[date] = mapped_column(Date, info=_i("Data del prelievo"))
    motivo: Mapped[str] = mapped_column(String(40), default=PERIODICA, info=_i(
        "Motivo", tipo="scelta", opzioni=list(MOTIVI), aiuto="Solo la campagna periodica sposta il prossimo campionamento"))
    casi: Mapped[bool] = mapped_column(Boolean, default=False, info=_i("Casi di legionellosi", aiuto="Casi associati alla struttura: si applicano le Tabelle 5 e 6 al posto della 13 e della 9"))
    laboratorio: Mapped[str | None] = mapped_column(String(100), info=_i("Laboratorio"))
    rapporto: Mapped[str | None] = mapped_column(String(100), info=_i("Rapporto di prova"))
    n_campioni: Mapped[int] = mapped_column(Integer, default=0, info=_i("Campioni", sola_lettura=True, aiuto="Con il risultato"))
    n_positivi: Mapped[int] = mapped_column(Integer, default=0, info=_i("Oltre 100 UFC/L", sola_lettura=True))
    massimo: Mapped[int | None] = mapped_column(Integer, info=_i("Massimo (UFC/L)", sola_lettura=True))
    indicazione: Mapped[str | None] = mapped_column(Text, info=_i("Indicazione delle linee guida", sola_lettura=True, aiuto=RIFERIMENTO))
    decisione: Mapped[str | None] = mapped_column(Text, info=_i("Decisione del TLL", aiuto="Che cosa hanno deciso il responsabile della struttura e il team locale legionella"))
    deciso_il: Mapped[date | None] = mapped_column(Date, info=_i("Deciso il"))


class Campione(_Sistema, BaseNocobase):
    __tablename__ = "mt_acqua_campioni"

    id: Mapped[int] = _id()
    campagna_id: Mapped[int] = _fk("mt_acqua_campagne", "Campagna", nullable=False)
    punto: Mapped[str] = mapped_column(String(150), info=_i("Punto di prelievo"))
    acqua: Mapped[str] = mapped_column(String(10), default="calda", info=_i("Acqua", tipo="scelta", opzioni=list(ACQUE)))
    rischio_molto_elevato: Mapped[bool] = mapped_column(Boolean, default=False, info=_i(
        "Reparto a rischio molto elevato", aiuto="Fuori dalla tabella: qui la Legionella non deve essere rilevabile"))
    punto_tipo: Mapped[str | None] = mapped_column(String(30), info=_i("Che cosa misura", tipo="scelta", opzioni=list(PUNTI)))
    filtro: Mapped[str | None] = mapped_column(String(15), info=_i("Filtro assoluto", tipo="scelta", opzioni=list(FILTRI), aiuto="Vuoto se il punto non ha filtri"))
    temperatura: Mapped[Decimal | None] = mapped_column(Numeric(4, 1), info=_i("Temperatura (°C)"))
    ufc_l: Mapped[int | None] = mapped_column(Integer, info=_i("Legionella (UFC/L)", aiuto="0 se non rilevata; vuoto finché manca il risultato"))
    limite: Mapped[int | None] = mapped_column(Integer, info=_i("Limite di rilevabilità (UFC/L)", minimo=0, aiuto="Con «<50» nel rapporto: Legionella 0 e limite 50"))
    biocida_mg_l: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), info=_i("Biocida (mg/L)", aiuto="Cloro, biossido o monoclorammina al prelievo"))
    specie: Mapped[str | None] = mapped_column(String(80), info=_i("Specie e sierogruppo"))
    rapporto: Mapped[str | None] = mapped_column(String(60), info=_i("Rapporto di prova"))
    fascia: Mapped[str | None] = mapped_column(String(20), info=_i("Fascia (UFC/L)", sola_lettura=True))
    file: Mapped[str | None] = mapped_column(String(700), info=_i("File letto", sola_lettura=True, aiuto="Il PDF da cui AURA ha importato il campione"))


class Misura(_Sistema, BaseNocobase):
    __tablename__ = "mt_acqua_misure"

    id: Mapped[int] = _id()
    impianto_id: Mapped[int] = _fk("mt_acqua_impianti", "Impianto idrico", nullable=False)
    campagna_id: Mapped[int | None] = _fk("mt_acqua_campagne", "Campagna", aiuto="Facoltativa: il campionamento che l'ha richiesta")
    misura: Mapped[str] = mapped_column(String(255), info=_i("Misura correttiva"))
    responsabile: Mapped[str | None] = mapped_column(String(100), info=_i("Responsabile"))
    termine: Mapped[date | None] = mapped_column(Date, info=_i("Entro"))
    chiusa_il: Mapped[date | None] = mapped_column(Date, info=_i("Chiusa il"))
    esito: Mapped[str | None] = mapped_column(String(255), info=_i("Esito"))
    stato: Mapped[str | None] = mapped_column(String(10), info=_i("Stato", sola_lettura=True))


# ------------------------------------------------------------------ regole

def fascia(ufc: int | None) -> str | None:
    """Fasce della Tabella 11: 100, 1.000 e 10.000 stanno nella fascia più bassa."""
    if ufc is None:
        return None
    return FASCE[0] if ufc <= 100 else FASCE[1] if ufc <= 1000 else FASCE[2] if ufc <= 10000 else FASCE[3]


def azioni(massimo: int, positivi: int, campioni: int, casi: bool) -> str:
    """Reti idriche: Tabella 13 (senza casi) o 5 (con casi). Al 30% (o 20%) esatto la tabella tace: vale l'indicazione più severa."""
    f = fascia(massimo)
    if f == FASCE[3]:
        return "disinfezione con sostituzione dei terminali positivi, revisione della valutazione del rischio, nuovo prelievo almeno dai punti positivi"
    if casi:
        if f == FASCE[2]:
            return "disinfezione e revisione della valutazione del rischio; nuovo prelievo almeno dai punti positivi"
        if massimo == 0:
            return "verifica che le misure della valutazione del rischio siano in atto"
        return ("verifica delle misure in atto e nuovo prelievo; se confermato, disinfezione e revisione della valutazione del rischio "
                "(disinfezione subito se la fonte è identificata, l'impianto ha carenze o ci sono altre persone a rischio elevato)")  # fmt: skip
    if f == FASCE[0]:
        return "nessun intervento previsto dalla tabella"
    soglia = 30 if f == FASCE[1] else 20
    sotto = positivi * 100 < soglia * campioni
    parte = f"positivi sotto il {soglia}%: " if sotto else f"positivi dal {soglia}% in su: "
    if sotto:
        return parte + "verifica delle pratiche di controllo e nuovo prelievo almeno dai punti positivi; se confermato, revisione della valutazione del rischio"
    if f == FASCE[1]:
        return parte + "verifica delle pratiche di controllo e nuovo prelievo; se confermato, disinfezione e revisione della valutazione del rischio"
    return parte + ("disinfezione, revisione della valutazione del rischio, nuovo prelievo almeno dai punti positivi; più sorveglianza clinica "
                    "ed evitare docce e usi che producono aerosol")  # fmt: skip


def azioni_torre(massimo: int, casi: bool) -> str:
    """Torri e condensatori evaporativi: Tabella 9 (senza casi) o 6 (con casi)."""
    if massimo <= 1000:
        return "verifica che le pratiche di controllo siano applicate"
    if massimo <= 10000:
        return ("verifica delle pratiche di controllo, più biocida e nuovo prelievo; se confermato, "
                + ("disinfezione, " if casi else "") + "revisione della valutazione del rischio")  # fmt: skip
    if massimo <= 100000:
        return "disinfezione con biocida, revisione della valutazione del rischio, eventuale pulizia meccanica del bacino" + ("; nuovo prelievo dopo la disinfezione" if casi else "")
    return "fermo dell'impianto, disinfezione con biocida, revisione della valutazione del rischio; si riavvia quando il prelievo dopo la disinfezione è sotto 1.000 UFC/L"


def indicazione(tipo: str | None, classe: str | None, casi: bool, campioni: list[tuple[str, bool, int | None]]) -> str | None:
    """Testo per la campagna da (acqua, reparto a rischio molto elevato, UFC/L). Acqua calda e fredda valutate a parte."""
    noti = [c for c in campioni if c[2] is not None]
    if not noti:
        return None
    righe = []
    elevato = [u for _, r, u in noti if r]
    if any(u > 0 for u in elevato):
        righe.append(f"Reparti a rischio molto elevato: Legionella rilevata (massimo {max(elevato)} UFC/L), mentre deve essere assente. "
                     "Avvisare subito la direzione sanitaria e il gruppo multidisciplinare.")
    elif elevato:
        righe.append("Reparti a rischio molto elevato: Legionella non rilevata.")
    altri = [(a, u) for a, r, u in noti if not r]
    if altri and tipo == TORRE:
        massimo = max(u for _, u in altri)
        righe.append(f"Torre evaporativa (massimo {massimo} UFC/L): {azioni_torre(massimo, casi)}.")
    elif altri and tipo != RETE:
        righe.append("La tabella vale per gli impianti idrico-sanitari: per questo impianto vedere le parti specifiche delle linee guida.")
    elif altri and classe in ("C", "D", "nessuna"):
        righe.append(f"Tabella delle strutture sanitarie non applicata: edificio di classe «{classe}».")
    elif altri:
        for acqua in ACQUE:
            valori = [u for a, u in altri if a == acqua]
            if valori:
                positivi, massimo = sum(u > 100 for u in valori), max(valori)
                nome = f"Acqua {acqua}" if acqua != "altro" else "Altri punti"
                righe.append(f"{nome} (massimo {massimo} UFC/L, {positivi} su {len(valori)} oltre 100): {azioni(massimo, positivi, len(valori), casi)}.")
    if len(noti) < len(campioni):
        righe.append(f"Provvisoria: mancano {len(campioni) - len(noti)} risultati.")
    return "\n".join([*righe, RIFERIMENTO])


def periodicita_proposta(tipo: str | None, molto_elevato: bool) -> tuple[int, int]:
    """(revisione della valutazione, campionamento) in mesi: ogni sei mesi in tutte le sedi, più spesso dove il rischio è maggiore."""
    return 12, 2 if tipo == TORRE else 3 if molto_elevato or tipo == RIUNITO else 6


def prossimo_periodico(ultimo: date | None, mesi: int | None, tll_mesi: int | None, tll_fino_al: date | None) -> date | None:
    """Con la frequenza del TLL finché vale; il primo prelievo oltre la sua fine torna alla frequenza ordinaria."""
    if ultimo is None:
        return None
    if tll_mesi:
        d = aggiungi_mesi(ultimo, tll_mesi)
        if tll_fino_al is None or d <= tll_fino_al:
            return d
    return aggiungi_mesi(ultimo, mesi) if mesi else None


async def ricalcola_impianto(sessione, impianto_id: int) -> None:
    o = await sessione.get(ImpiantoIdrico, impianto_id)
    if o is None:
        return
    valutazioni = await figlie(sessione, Valutazione, "impianto_id", o.id)
    campagne = await figlie(sessione, Campagna, "impianto_id", o.id)
    aperte = [m for m in await figlie(sessione, Misura, "impianto_id", o.id) if m.chiusa_il is None]
    o.ultima_valutazione = max((v.data for v in valutazioni if v.tipo == LEGIONELLA), default=None)
    o.prossima_valutazione = aggiungi_mesi(o.ultima_valutazione, o.valutazione_mesi) if o.ultima_valutazione and o.valutazione_mesi else None
    distribuzione = max((v.data for v in valutazioni if v.tipo == DISTRIBUZIONE), default=None)
    o.prossima_distribuzione = None
    if o.tipo == RETE and o.classe in ("A", "B", "C", "D"):
        o.prossima_distribuzione = aggiungi_mesi(distribuzione, 72) if distribuzione else PRIMA_VALUTAZIONE
    o.ultimo_campionamento = max((c.data for c in campagne if c.motivo == PERIODICA), default=None)
    o.prossimo_campionamento = prossimo_periodico(o.ultimo_campionamento, o.campionamento_mesi, o.tll_mesi, o.tll_fino_al)
    o.misure_aperte = len(aperte)
    if o.stato == "dismesso":
        o.prossima_scadenza = o.prossimo_adempimento = o.da_completare = None
        return
    o.prossima_scadenza, testo = prima_scadenza([
        (o.prossima_valutazione, "revisione della valutazione del rischio legionella"),
        (o.prossima_distribuzione, "valutazione della distribuzione interna (D.Lgs. 18/2023)"),
        (o.prossimo_campionamento, "campionamento periodico"),
        *((m.termine, f"misura correttiva: {m.misura}") for m in aperte)])  # fmt: skip
    o.prossimo_adempimento = testo[:120] if testo else None
    mancanti = [t for v, t in (
        (o.classe is None, "classe dell'edificio"), (o.ultima_valutazione is None, "valutazione del rischio legionella"),
        (o.valutazione_mesi is None, "periodicità della revisione"),
        (o.campionamento_mesi and o.ultimo_campionamento is None, "primo campionamento"),
        (any(m.termine is None for m in aperte), "termine di una misura aperta")) if v]  # fmt: skip
    o.da_completare = "; ".join(mancanti) or None


async def ricalcola_campagna(sessione, campagna_id: int) -> None:
    c = await sessione.get(Campagna, campagna_id)
    if c is None:
        return
    imp = await sessione.get(ImpiantoIdrico, c.impianto_id)
    campioni = await figlie(sessione, Campione, "campagna_id", c.id)
    noti = [x.ufc_l for x in campioni if x.ufc_l is not None]
    c.n_campioni, c.n_positivi, c.massimo = len(noti), sum(u > 100 for u in noti), max(noti, default=None)
    c.indicazione = indicazione(imp.tipo if imp else None, imp.classe if imp else None, bool(c.casi),
                                [(x.acqua, bool(x.rischio_molto_elevato), x.ufc_l) for x in campioni])  # fmt: skip


async def prepara_impianto(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    mesi_positivi(valori, "valutazione_mesi", "campionamento_mesi")
    mesi_positivi(valori, "tll_mesi")
    non_futura(valori, "tll_dal", "Frequenza decisa il")
    u = unito(valori, attuale, "tipo", "rischio_molto_elevato")
    nuove = periodicita_proposta(u["tipo"] or RETE, bool(u["rischio_molto_elevato"]))
    vecchie = periodicita_proposta(attuale.tipo, bool(attuale.rischio_molto_elevato)) if attuale is not None else (None, None)
    for i, campo in enumerate(("valutazione_mesi", "campionamento_mesi")):
        # si propone in una riga nuova, o se cambia la proposta e il valore era ancora quello proposto prima
        if valori.get(campo) is None and (attuale is None or (campo not in valori and nuove[i] != vecchie[i] and getattr(attuale, campo) == vecchie[i])):
            valori[campo] = nuove[i]
    t = unito(valori, attuale, "campionamento_mesi", "tll_mesi", "tll_dal", "tll_fino_al")
    if t["tll_mesi"] and t["campionamento_mesi"] and t["tll_mesi"] >= t["campionamento_mesi"]:
        raise RegolaViolata(f"La frequenza del TLL deve essere più stretta di quella ordinaria ({t['campionamento_mesi']} mesi)")
    if t["tll_dal"] and t["tll_fino_al"] and data(t["tll_fino_al"]) < data(t["tll_dal"]):
        raise RegolaViolata("La frequenza del TLL finisce prima di cominciare")
    return valori


async def _figlia(sessione, valori, attuale):
    await controlla_padre(sessione, valori, attuale, "impianto_id", ImpiantoIdrico, "Impianto idrico")


async def prepara_evento(sessione, valori, attuale=None):
    await _figlia(sessione, valori, attuale)
    non_futura(valori, "data", "Data")
    return valori


async def prepara_campagna(sessione, valori, attuale=None):
    await prepara_evento(sessione, valori, attuale)
    non_futura(valori, "deciso_il", "Deciso il")
    u = unito(valori, attuale, "data", "deciso_il")
    if u["deciso_il"] and u["data"] and data(u["deciso_il"]) < data(u["data"]):
        raise RegolaViolata("La decisione è prima del prelievo")
    return valori


async def prepara_campione(sessione, valori, attuale=None):
    await controlla_padre(sessione, valori, attuale, "campagna_id", Campagna, "Campagna")
    u = unito(valori, attuale, "ufc_l")["ufc_l"]
    if u is not None and u < 0:
        raise RegolaViolata("Legionella: UFC/L non può essere negativo (0 se non rilevata)")
    valori["fascia"] = fascia(u)
    return valori


async def prepara_misura(sessione, valori, attuale=None):
    await _figlia(sessione, valori, attuale)
    non_futura(valori, "chiusa_il", "Chiusa il")
    u = unito(valori, attuale, "impianto_id", "campagna_id", "chiusa_il")
    if u["campagna_id"]:
        c = await sessione.get(Campagna, int(u["campagna_id"]))
        if c is None or c.impianto_id != u["impianto_id"]:
            raise RegolaViolata("La campagna è di un altro impianto idrico")
    valori["stato"] = "chiusa" if u["chiusa_il"] else "aperta"
    return valori


async def dopo_impianto(sessione, o) -> None:
    await ricalcola_impianto(sessione, o.id)
    for c in await figlie(sessione, Campagna, "impianto_id", o.id):  # tipo e classe decidono se la tabella si applica
        await ricalcola_campagna(sessione, c.id)


async def dopo_figlia(sessione, r) -> None:
    for i in da_ricalcolare(sessione, ImpiantoIdrico, r.impianto_id):
        await ricalcola_impianto(sessione, i)


async def dopo_campagna(sessione, c) -> None:
    await ricalcola_campagna(sessione, c.id)
    await dopo_figlia(sessione, c)


async def dopo_campione(sessione, r) -> None:
    for i in da_ricalcolare(sessione, Campagna, r.campagna_id):
        await ricalcola_campagna(sessione, i)


def _del(o) -> str:
    return f"{data(o.data):%d/%m/%Y}"


TABELLE = [
    Tabella("mt_acqua_impianti", ImpiantoIdrico, SCHEDA, "acqua", "Impianti idrici",
            lambda o: " – ".join(x for x in (o.descrizione or o.codice_impianto, o.tipo) if x)[:120] + f" (n. {o.id})",
            ordine="sede_id", scadenza="prossima_scadenza", prepara=prepara_impianto, dopo=dopo_impianto),
    Tabella("mt_acqua_valutazioni", Valutazione, SCHEDA, "acqua", "Valutazioni del rischio", lambda o: f"{o.tipo} del {_del(o)}",
            ordine="data", decrescente=True, prepara=prepara_evento, dopo=dopo_figlia, dopo_elimina=dopo_figlia),
    Tabella("mt_acqua_campagne", Campagna, SCHEDA, "acqua", "Campagne di campionamento", lambda o: f"{_del(o)} – {o.motivo} (n. {o.id})",
            ordine="data", decrescente=True, prepara=prepara_campagna, dopo=dopo_campagna, dopo_elimina=dopo_figlia),
    Tabella("mt_acqua_campioni", Campione, SCHEDA, "acqua", "Campioni", lambda o: o.punto, ordine="campagna_id", decrescente=True,
            prepara=prepara_campione, dopo=dopo_campione, dopo_elimina=dopo_campione),
    Tabella("mt_acqua_misure", Misura, SCHEDA, "acqua", "Misure correttive", lambda o: o.misura[:120], ordine="termine",
            prepara=prepara_misura, dopo=dopo_figlia, dopo_elimina=dopo_figlia),
]  # fmt: skip
