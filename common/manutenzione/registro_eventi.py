"""Registro degli eventi della legionella (25/12/2026): casi, cluster e campioni positivi di ogni sede, con interventi correttivi,
campionamenti ed esiti. È l'allegato del programma di controllo (D.G.R. Emilia-Romagna 828/2017, par. 7.4; modulo dell'ufficio
letto il 25/12/2026): stesse colonne, così si importa il foglio che c'è e si scarica nella stessa forma.

Un evento (numero progressivo nella sede) ha più righe: la prima è la segnalazione, poi gli interventi e gli esiti. Il periodo resta
scritto come nel foglio («dal 28/08 al 07/09»), con la data d'inizio a parte per ordinare. Niente dati di pazienti."""

from __future__ import annotations

import io
import re
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, SmallInteger, String, Text, func, select
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.acqua import ImpiantoIdrico
from common.manutenzione.base import InSede, RegolaViolata, Tabella, data, unito
from common.manutenzione.eventi import controlla_padre, da_ricalcolare, figlie, non_futura
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema

SCHEDA = "manutenzione.registro_eventi"
POSITIVO = "campione positivo"
TIPI = ("caso sospetto", "caso accertato", "cluster", POSITIVO, "altro")
INTERVENTO, CAMPIONAMENTO, NEGATIVO, POSITIVO_ANCORA, ESITO = "intervento correttivo", "campionamento", "campione negativo", "campione positivo", "esito"
AZIONI = (INTERVENTO, CAMPIONAMENTO, NEGATIVO, POSITIVO_ANCORA, ESITO, "convocazione del TLL", "documenti inviati", "altro")
COLONNE = ("N", "Data/Periodo", "Tipologia", "Descrizione Evento, interventi correttivi ed Esiti", "Ubicazione / Impresa", "Documentazione di Riferimento")


class EventoLegionella(_Sistema, InSede, BaseNocobase):
    __tablename__ = "mt_legionella_eventi"

    id: Mapped[int] = _id()
    numero: Mapped[int | None] = mapped_column(SmallInteger, info=_i("N.", minimo=1, aiuto="Progressivo nella sede: se manca lo mette AURA"))
    periodo: Mapped[str | None] = mapped_column(String(60), info=_i("Data o periodo", aiuto="Come nel registro, es. dal 28/08/2025 al 07/09/2025; se manca: la data"))
    dal: Mapped[date | None] = mapped_column(Date, info=_i("Dal"))
    tipo: Mapped[str] = mapped_column(String(30), info=_i("Tipologia", tipo="scelta", opzioni=list(TIPI)))
    descrizione: Mapped[str] = mapped_column(Text, info=_i("Descrizione", tipo="testo_lungo", aiuto="Mai nomi o dati di pazienti"))
    ubicazione: Mapped[str | None] = mapped_column(String(255), info=_i("Ubicazione", aiuto="Reparto, codice del locale, torre"))
    documentazione: Mapped[str | None] = mapped_column(String(255), info=_i("Documentazione di riferimento"))
    impianto_id: Mapped[int | None] = _fk("mt_acqua_impianti", "Impianto idrico", aiuto="Facoltativo")
    chiuso_il: Mapped[date | None] = mapped_column(Date, info=_i("Chiuso il"))
    stato: Mapped[str | None] = mapped_column(String(10), info=_i("Stato", sola_lettura=True))
    ultima_azione: Mapped[str | None] = mapped_column(String(150), info=_i("Ultima riga", sola_lettura=True))


class AzioneLegionella(_Sistema, BaseNocobase):
    __tablename__ = "mt_legionella_azioni"

    id: Mapped[int] = _id()
    evento_id: Mapped[int] = _fk("mt_legionella_eventi", "Evento", nullable=False)
    periodo: Mapped[str | None] = mapped_column(String(60), info=_i("Data o periodo", aiuto="Se manca: la data"))
    dal: Mapped[date | None] = mapped_column(Date, info=_i("Dal"))
    tipo: Mapped[str] = mapped_column(String(30), default=INTERVENTO, info=_i("Tipologia", tipo="scelta", opzioni=list(AZIONI)))
    descrizione: Mapped[str] = mapped_column(Text, info=_i("Descrizione", tipo="testo_lungo"))
    impresa: Mapped[str | None] = mapped_column(String(255), info=_i("Ubicazione o impresa"))
    documentazione: Mapped[str | None] = mapped_column(String(255), info=_i("Documentazione di riferimento"))


# ------------------------------------------------------------------ regole

async def prossimo_numero(sessione, sede_id: int) -> int:
    return int(await sessione.scalar(select(func.max(EventoLegionella.numero)).where(
        EventoLegionella.sede_id == sede_id, EventoLegionella.valido_al.is_(None))) or 0) + 1  # fmt: skip


def _periodo(valori: dict[str, Any], attuale) -> None:
    u = unito(valori, attuale, "periodo", "dal")
    if not u["periodo"] and u["dal"]:
        valori["periodo"] = f"{data(u['dal']):%d/%m/%Y}"
    elif u["periodo"] and not u["dal"]:
        valori["dal"] = prima_data(u["periodo"])
    non_futura(valori, "dal", "Dal")


async def prepara_evento(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    _periodo(valori, attuale)
    non_futura(valori, "chiuso_il", "Chiuso il")
    u = unito(valori, attuale, "sede_id", "numero", "dal", "chiuso_il", "impianto_id")
    if u["dal"] and u["chiuso_il"] and data(u["chiuso_il"]) < data(u["dal"]):
        raise RegolaViolata("La chiusura è prima dell'evento")
    if u["impianto_id"] and ("impianto_id" in valori or "sede_id" in valori):
        i = await sessione.get(ImpiantoIdrico, int(u["impianto_id"]))
        if i is None or i.sede_id != u["sede_id"]:
            raise RegolaViolata("L'impianto idrico è di un'altra sede")
    if not u["numero"]:
        valori["numero"] = await prossimo_numero(sessione, u["sede_id"])
    elif attuale is None or valori.get("numero", attuale.numero) != attuale.numero or valori.get("sede_id", attuale.sede_id) != attuale.sede_id:
        doppio = await sessione.scalar(select(EventoLegionella.id).where(
            EventoLegionella.sede_id == u["sede_id"], EventoLegionella.numero == u["numero"], EventoLegionella.valido_al.is_(None),
            EventoLegionella.id != (attuale.id if attuale is not None else 0)).limit(1))
        if doppio is not None:
            raise RegolaViolata(f"L'evento n. {u['numero']} c'è già in questa sede")
    valori["stato"] = "chiuso" if u["chiuso_il"] else "aperto"
    return valori


async def prepara_azione(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    await controlla_padre(sessione, valori, attuale, "evento_id", EventoLegionella, "Evento")
    _periodo(valori, attuale)
    return valori


async def dopo_azione(sessione, r) -> None:
    for i in da_ricalcolare(sessione, EventoLegionella, r.evento_id):
        o = await sessione.get(EventoLegionella, i)
        if o is not None:
            righe = await figlie(sessione, AzioneLegionella, "evento_id", i)
            u = max(righe, key=lambda a: (a.dal or date.min, a.id), default=None)
            o.ultima_azione = " – ".join(x for x in (u.periodo, u.tipo) if x)[:150] if u else None


def etichetta(o: EventoLegionella) -> str:
    return f"n. {o.numero} – {o.tipo}" + (f" – {o.periodo}" if o.periodo else "") + (f" – {o.ubicazione}" if o.ubicazione else "")[:60]


TABELLE = [
    Tabella("mt_legionella_eventi", EventoLegionella, SCHEDA, "acqua", "Registro degli eventi", etichetta, ordine="dal", decrescente=True, prepara=prepara_evento),
    Tabella("mt_legionella_azioni", AzioneLegionella, SCHEDA, "acqua", "Interventi ed esiti", lambda o: " – ".join(x for x in (o.periodo, o.tipo) if x)[:120],
            ordine="dal", decrescente=True, prepara=prepara_azione, dopo=dopo_azione, dopo_elimina=dopo_azione),
]  # fmt: skip


# ------------------------------------------------------------------ il foglio dell'ufficio

_DATA = re.compile(r"(?<![\d/.])(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})\b")
_DAL_AL = re.compile(r"(?<![\d/.])(\d{1,2})[/.](\d{1,2})\s*(?:[-–]|al?)\s*(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d{2})\b")


def prima_data(testo: Any) -> date | None:
    """La prima data completa scritta in un periodo («dal 28/08/2025 al…»); None se manca l'anno o non è una data."""
    if isinstance(testo, datetime):
        return testo.date()
    if isinstance(testo, date):
        return testo
    t = str(testo or "")
    if p := _DAL_AL.search(t):  # «29/08-10/09/2025»: l'anno è scritto solo alla fine
        g, mese, anno = int(p[1]), int(p[2]), p[5]
        cambio = mese > int(p[4])
    elif m := _DATA.search(t):
        g, mese, anno, cambio = int(m[1]), int(m[2]), m[3], False
    else:
        return None
    try:
        return date(int(anno) + (2000 if len(anno) == 2 else 0) - cambio, mese, g)
    except ValueError:
        return None


def _t(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime | date):
        return f"{v:%d/%m/%Y}"
    return "\n".join(r.strip() for r in str(v).strip().splitlines() if r.strip()) or None


def _tipo_evento(testo: str) -> str:
    t = testo.lower().strip()
    return t if t in TIPI else next((k for k, parola in (("cluster", "cluster"), ("caso accertato", "accertat"), ("caso sospetto", "sospett"), (POSITIVO, "positiv"),
                                     ("caso sospetto", "caso")) if parola in t), "altro")  # fmt: skip


def _tipo_azione(testo: str, descrizione: str) -> str:
    t = testo.lower().strip()
    if t in AZIONI:  # scritto da AURA
        return t
    if "neg/pos" in t or "positiv" in t:
        return POSITIVO_ANCORA
    if "negativ" in t:
        return NEGATIVO
    if "esito" in t:
        return ESITO
    d = descrizione.lower()
    if d.startswith(("effettuati campionamenti", "effettuato campionamento", "campionament")):
        return CAMPIONAMENTO
    if "inviata documentazione" in d or "inviati documenti" in d:
        return "documenti inviati"
    return INTERVENTO


def leggi_foglio(contenuto: bytes) -> dict[str, Any]:
    """Il registro in Excel dell'ufficio → {titolo, eventi: [{..., azioni: []}], avvisi}. Una riga con il numero apre un evento, le altre
    lo continuano; la tipologia unita su più righe vale fino alla successiva. Le date impossibili si segnalano e restano scritte com'erano."""
    from openpyxl import load_workbook

    try:
        ws = load_workbook(io.BytesIO(contenuto), data_only=True).active
    except Exception as e:  # noqa: BLE001 - file di altri: qualsiasi errore vuol dire che non è un foglio leggibile
        raise RegolaViolata("Il file non è un foglio Excel (.xlsx) leggibile") from e
    righe = [[c.value for c in r[:6]] + [None] * (6 - len(r[:6])) for r in ws.iter_rows()]
    testa = next((i for i, r in enumerate(righe) if str(r[0] or "").strip().rstrip(".").upper() == "N" and "descrizione" in str(r[3] or "").lower()), None)
    if testa is None:
        raise RegolaViolata("Non trovo le colonne del registro: N, Data/Periodo, Tipologia, Descrizione, Ubicazione / Impresa, Documentazione")
    eventi: list[dict[str, Any]] = []
    avvisi: list[str] = []
    precedente = ""
    for i, (n, periodo, tipo, descrizione, dove, doc) in enumerate(righe[testa + 1:], testa + 2):
        testo_tipo, desc = _t(tipo), _t(descrizione)
        if not any((testo_tipo, desc, _t(periodo), _t(dove), _t(doc))):
            continue
        quando, dal = _t(periodo), prima_data(periodo)
        if quando:
            quando = quando.replace("\n", " ")
            if dal is None:
                avvisi.append(f"Riga {i}: data «{quando}» senza un giorno, mese e anno leggibili; resta scritta così")
            elif dal > date.today():
                avvisi.append(f"Riga {i}: la data {dal:%d/%m/%Y} è nel futuro; resta scritta nel periodo")
                dal = None
        comune = {"periodo": (quando or "")[:60] or None, "dal": dal, "descrizione": desc or testo_tipo or "–", "documentazione": (_t(doc) or "")[:255] or None}
        if n not in (None, "") or not eventi:
            numero = int(float(n)) if re.fullmatch(r"\d+(\.0)?", str(n or "").strip()) else None
            eventi.append({**comune, "numero": numero, "tipo": _tipo_evento(testo_tipo or ""),
                           "ubicazione": (_t(dove) or "").replace("\n", ", ")[:255] or None, "azioni": []})  # fmt: skip
            precedente = ""
        else:
            precedente = testo_tipo or precedente
            eventi[-1]["azioni"].append({**comune, "tipo": _tipo_azione(precedente, desc or ""), "impresa": (_t(dove) or "").replace("\n", " ")[:255] or None})
    for e in eventi:
        date_ = [a["dal"] for a in e["azioni"] if a["dal"]]
        if e["dal"] and date_ and min(date_) < e["dal"].replace(year=e["dal"].year - 1 if (e["dal"].month, e["dal"].day) != (2, 29) else e["dal"].year):
            avvisi.append(f"Evento n. {e['numero']}: inizia il {e['dal']:%d/%m/%Y} ma ha righe di oltre un anno prima: controlla l'anno")
    return {"titolo": _t(righe[0][0]) if testa else None, "eventi": eventi, "avvisi": avvisi}


def foglio(titolo: str, eventi: Iterable[tuple[EventoLegionella, list[AzioneLegionella]]]) -> bytes:
    """Il registro di una sede nella forma dell'allegato: titolo, sei colonne, una riga per evento e per azione."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()
    ws = wb.active
    ws.title = "Registro eventi"
    ws.append([titolo])
    ws.merge_cells("A1:F1")
    ws.append(list(COLONNE))
    for e, azioni in eventi:
        ws.append([e.numero, e.periodo, e.tipo.upper(), e.descrizione, e.ubicazione, e.documentazione])
        for a in sorted(azioni, key=lambda a: (a.dal or date.min, a.id)):
            ws.append([None, a.periodo, a.tipo[0].upper() + a.tipo[1:], a.descrizione, a.impresa, a.documentazione])
    linea = Side(style="thin", color="999999")
    for i, r in enumerate(ws.iter_rows(min_row=1, max_col=6), 1):
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            c.border = Border(linea, linea, linea, linea)
            if isinstance(c.value, str) and c.value[:1] in "=+-@":
                c.data_type = "s"
            if i <= 2 or r[0].value is not None:
                c.font = Font(bold=True)
            if i == 2:
                c.fill = PatternFill("solid", fgColor="DDE6F0")
    for col, larghezza in zip("ABCDEF", (5, 22, 22, 70, 38, 38), strict=True):
        ws.column_dimensions[col].width = larghezza
    ws.freeze_panes = "A3"
    ws.page_setup.orientation, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = "landscape", 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:2"
    uscita = io.BytesIO()
    wb.save(uscita)
    return uscita.getvalue()
