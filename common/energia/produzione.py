"""Energia – autoproduzione e officine elettriche (migrazione 0142; vedi common/energia/registro.py).

- energia_impianti: gli impianti di produzione delle sedi, dallo studio alla dismissione. Il fotovoltaico ha la
  tipologia (tetto, terra, pensilina); l'anno di avvio della pratica dei certificati bianchi vale solo per gli
  impianti che possono essere CAR. `geometria` la scrive solo la mappa (routers/energia_impianti.py).
- energia_officine: le officine elettriche e la loro licenza. Le fonti sono PDF: si compilano dalla griglia.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Date,
    Numeric,
    SmallInteger,
    String,
    UniqueConstraint,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column

from common.energia import edifici as E
from common.energia.importa import (
    Importatore,
    RigaImportata,
    codice_testo,
    intestazioni,
    norma,
)
from common.energia.importa import pdr as _pdr
from common.energia.importa import pod as _pod
from common.energia.registro import RegolaViolata, Sezione, Tabella, testo
from common.nocobase.modelli import IMPORTO, BaseNocobase, _fk, _i, _id, _Sistema

FOTOVOLTAICO = "Fotovoltaico"
TIPI = (FOTOVOLTAICO, "Cogenerazione", "Trigenerazione", "Fuel cell", "Solare termico", "Altro")
TIPI_CAR = ("Cogenerazione", "Trigenerazione", "Fuel cell")  # possono avere la pratica CB per la CAR
FV_TIPOLOGIE = ("tetto", "terra", "pensilina")
STATI = ("studio", "progetto", "lavori", "allacciamento", "esercizio", "dismesso")
PROPRIETA = ("Azienda", "Terzi")
TIPI_OFFICINA = ("Produzione", "Trasformazione", "Acquisto", "Solo fotovoltaico")
STATI_OFFICINA = ("In corso", "Attiva", "Sospesa", "Cessata")
# ufficio, 23/12/2026: oltre 20 kW il fotovoltaico ha l'officina elettrica; ogni cogeneratore ce l'ha
SOGLIA_OFFICINA_FV_KW = 20


class Officina(_Sistema, BaseNocobase):
    """Officina elettrica: licenza (o autorizzazione) dell'Agenzia delle Dogane e dei Monopoli."""

    __tablename__ = "energia_officine"

    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    denominazione: Mapped[str] = mapped_column(String(200), info=_i("Denominazione"))
    codice_ditta: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Codice ditta", formato=r"(?i)(IT\d{2})?[A-Z]{3}\d{5}[A-Z]",
        aiuto="Codice della licenza: 9 caratteri (es. ABE00000X) o 13 con IT00 davanti"))
    tipo: Mapped[str | None] = mapped_column(String(20), info=_i("Tipo", tipo="scelta", opzioni=list(TIPI_OFFICINA)))
    articolo_tua: Mapped[str | None] = mapped_column(String(60), info=_i(
        "Articolo del TUA", aiuto="Articolo del testo unico delle accise (D.Lgs. 504/1995) indicato nella licenza"))
    codice_tributo: Mapped[str | None] = mapped_column(String(20), info=_i("Codice tributo"))
    ufficio_adm: Mapped[str | None] = mapped_column(String(120), info=_i("Ufficio ADM", aiuto="Ufficio delle dogane competente"))
    provincia: Mapped[str | None] = mapped_column(String(2), info=_i("Provincia", formato=r"^[A-Za-z]{2}$", aiuto="Sigla di 2 lettere"))
    pod: Mapped[str | None] = mapped_column(String(15), info=_i("POD"))
    data_licenza: Mapped[date | None] = mapped_column(Date, info=_i("Data della licenza"))
    stato: Mapped[str] = mapped_column(String(20), default="Attiva", info=_i("Stato", tipo="scelta", opzioni=list(STATI_OFFICINA)))
    matricola_contatore: Mapped[str | None] = mapped_column(String(60), info=_i("Matricola del contatore di prelievo"))
    uso_agevolazioni: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Uso per le agevolazioni", aiuto="Uso dichiarato nelle agevolazioni sulle accise"))
    cartella_documenti: Mapped[str | None] = mapped_column(String(400), info=_i("Cartella dei documenti", **E.PERCORSO))


class Impianto(_Sistema, BaseNocobase):
    """Impianto di autoproduzione di una sede."""

    __tablename__ = "energia_impianti"
    __table_args__ = (UniqueConstraint("codice", name="uq_energia_impianti_codice"),)

    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione", aiuto="Facoltativo: il padiglione dove si trova")
    codice: Mapped[str | None] = mapped_column(String(30), info=_i("Codice interno", aiuto="Facoltativo, unico"))
    denominazione: Mapped[str] = mapped_column(String(200), info=_i("Denominazione"))
    tipo: Mapped[str] = mapped_column(String(20), default=FOTOVOLTAICO, info=_i("Tipo", tipo="scelta", opzioni=list(TIPI)))
    fv_tipologia: Mapped[str | None] = mapped_column(String(10), info=_i(
        "Tipologia FV", tipo="scelta", opzioni=list(FV_TIPOLOGIE), aiuto="Solo per il fotovoltaico: tetto, terra o pensilina"))
    copertura: Mapped[str | None] = mapped_column(String(100), info=_i("Copertura", aiuto="Es. piano, falda lamiera, falda tegole"))
    ubicazione: Mapped[str | None] = mapped_column(String(255), info=_i("Ubicazione", aiuto="Indirizzo, locale o blocco"))
    riferimento_sede: Mapped[str | None] = mapped_column(String(200), info=_i(
        "Luogo nel file", sola_lettura=True, aiuto="Edificio o luogo scritto nel file importato: AURA lo ricorda quando si associa la sede"))
    potenza_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i(
        "Potenza elettrica kW", aiuto="kWp per il fotovoltaico"))
    potenza_termica_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i("Potenza termica kW"))
    combustibile: Mapped[str | None] = mapped_column(String(60), info=_i("Combustibile"))
    pod: Mapped[str | None] = mapped_column(String(15), info=_i("POD", aiuto="IT + 3 cifre + E + 8 cifre"))
    pdr: Mapped[str | None] = mapped_column(String(14), info=_i("PDR", aiuto="14 cifre"))
    gaudi_impianto: Mapped[str | None] = mapped_column(String(40), info=_i("GAUDÌ: codice impianto"))
    gaudi_up: Mapped[str | None] = mapped_column(String(40), info=_i("GAUDÌ: unità di produzione", aiuto="Codice UP"))
    censimp: Mapped[str | None] = mapped_column(String(40), info=_i("CENSIMP"))
    stato: Mapped[str] = mapped_column(String(20), default="progetto", info=_i(
        "Stato", tipo="scelta", opzioni=list(STATI),
        aiuto="Se vuoto in una riga nuova: esercizio con la data di esercizio già passata, altrimenti progetto"))
    data_esercizio: Mapped[date | None] = mapped_column(Date, info=_i("Data di entrata in esercizio"))
    anno_pratica_cb: Mapped[int | None] = mapped_column(SmallInteger, info=_i(
        "Anno di avvio pratica CB (CAR)", minimo=1990, massimo=2100,
        aiuto="Certificati bianchi per la cogenerazione ad alto rendimento: solo cogenerazione, trigenerazione, fuel cell"))
    proprieta: Mapped[str] = mapped_column(String(10), default="Azienda", info=_i("Proprietà", tipo="scelta", opzioni=list(PROPRIETA)))
    proprietario: Mapped[str | None] = mapped_column(String(200), info=_i("Proprietario", aiuto="Se di terzi"))
    titolo_finanziamento: Mapped[str | None] = mapped_column(String(60), info=_i(
        "Finanziamento", aiuto="Es. PNRR, PNC, Kyoto, art. 20"))
    cup: Mapped[str | None] = mapped_column(String(15), info=_i("CUP"))
    rup: Mapped[str | None] = mapped_column(String(200), info=_i("RUP"))
    valore: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Valore €"))
    officina_id: Mapped[int | None] = _fk("energia_officine", "Officina elettrica")
    cartella_documenti: Mapped[str | None] = mapped_column(String(400), info=_i("Cartella dei documenti", **E.PERCORSO))
    geometria: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), info=_i(
        "Disegno sulla mappa", nascosta=True, aiuto="Superfici o punto, scritti dalla scheda Mappa"))


def _nome_impianto(o) -> str:
    return " – ".join(x for x in (o.codice, o.denominazione, f"{testo(o.potenza_kw)} kW" if o.potenza_kw else None) if x)


TABELLE: dict[str, Tabella] = {
    "energia_officine": Tabella(Officina, "officine", "denominazione",
                                lambda o: f"{o.codice_ditta} – {o.denominazione}" if o.codice_ditta else o.denominazione),
    "energia_impianti": Tabella(Impianto, "autoproduzione", "denominazione", _nome_impianto),
}  # fmt: skip


# --------------------------------------------------------------------------- regole

async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    E.controlla_pod(valori)
    if tabella == "energia_officine":
        for c in ("codice_ditta", "provincia"):
            if valori.get(c):
                valori[c] = valori[c].upper()
        return valori
    await E.controlla_padiglione(sessione, valori, attuale)
    if valori.get("pdr"):
        p = _pdr(re.sub(r"\s", "", valori["pdr"]))
        if p is None:
            raise RegolaViolata(f"«{valori['pdr']}» non è un PDR (14 cifre)")
        valori["pdr"] = p
    if (valori.get("potenza_kw") or 0) < 0 or (valori.get("potenza_termica_kw") or 0) < 0:
        raise RegolaViolata("La potenza non può essere negativa")
    if attuale is None:
        valori.setdefault("tipo", FOTOVOLTAICO)
        if not valori.get("stato"):
            valori["stato"] = stato_iniziale(valori.get("data_esercizio"), valori.get("note"))
    u = E.unito(valori, attuale, "tipo", "fv_tipologia", "anno_pratica_cb")
    if u["fv_tipologia"] and u["tipo"] != FOTOVOLTAICO:
        raise RegolaViolata("La tipologia tetto, terra o pensilina vale solo per il fotovoltaico")
    if u["anno_pratica_cb"] and u["tipo"] not in TIPI_CAR:
        raise RegolaViolata("L'anno della pratica CB (CAR) vale solo per cogenerazione, trigenerazione e fuel cell")
    if attuale is not None and attuale.geometria and (u["tipo"] == FOTOVOLTAICO) != (attuale.tipo == FOTOVOLTAICO):
        raise RegolaViolata("L'impianto è già disegnato sulla mappa: cancella il disegno prima di cambiare il tipo")
    return valori


def stato_iniziale(data_esercizio: date | None, note: str | None = None) -> str:
    """Stato di una riga nuova che non lo indica. Gli importatori non lo scrivono, così reimportare un file vecchio
    non riporta indietro un impianto andato avanti."""
    if data_esercizio and data_esercizio <= date.today():
        return "esercizio"
    return "lavori" if "in corso" in norma(note) else "progetto"


# --------------------------------------------------------------------------- scheda della sede

def senza_officina(i: Impianto) -> bool:
    """In esercizio, senza un'officina collegata, FV oltre la soglia o cogenerazione e simili. AURA lo segnala soltanto."""
    if i.stato != "esercizio" or i.officina_id:
        return False
    return i.tipo in TIPI_CAR or i.tipo == FOTOVOLTAICO and (i.potenza_kw or 0) > SOGLIA_OFFICINA_FV_KW


async def scheda_sede(sessione, sede) -> list[Sezione]:
    uscita = []
    officine = list((await sessione.scalars(select(Officina).where(
        Officina.sede_id == sede.id, Officina.valido_al.is_(None)).order_by(Officina.denominazione))).all())  # fmt: skip
    impianti = list((await sessione.scalars(select(Impianto).where(
        Impianto.sede_id == sede.id, Impianto.valido_al.is_(None)).order_by(Impianto.tipo, Impianto.denominazione))).all())  # fmt: skip
    if impianti:
        # l'officina collegata può essere di un'altra sede
        ids = {i.officina_id for i in impianti} - {None}
        nomi = {o.id: o.codice_ditta or o.denominazione for o in (await sessione.scalars(
            select(Officina).where(Officina.id.in_(ids)))).all()} if ids else {}  # fmt: skip
        fuori = [i for i in impianti if senza_officina(i)]
        attivi = [i for i in impianti if i.stato == "esercizio"]
        z = Sezione("Autoproduzione", "autoproduzione", "attenzione" if fuori else "ok" if attivi else "informazione")
        if fuori:
            z.messaggio = (f"In esercizio senza officina elettrica collegata: {len(fuori)} (cogenerazione, o fotovoltaico "
                           f"oltre {SOGLIA_OFFICINA_FV_KW} kW)")  # fmt: skip
        z.campi = [("In esercizio", f"{len(attivi)} impianti"),
                   ("Fotovoltaico in esercizio kWp", sum((i.potenza_kw or 0 for i in attivi if i.tipo == FOTOVOLTAICO), Decimal(0))),
                   ("Altri impianti in esercizio kW", sum((i.potenza_kw or 0 for i in attivi if i.tipo in TIPI_CAR), Decimal(0)))]  # fmt: skip
        z.colonne = ["Impianto", "Tipo", "Tipologia", "Potenza kW", "Stato", "Esercizio dal", "Pratica CB", "Officina", "POD",
                     "GAUDÌ", "Cartella"]  # fmt: skip
        z.righe = [[i.denominazione, i.tipo, i.fv_tipologia, i.potenza_kw, i.stato, i.data_esercizio, i.anno_pratica_cb,
                    nomi.get(i.officina_id), i.pod, i.gaudi_impianto, i.cartella_documenti] for i in impianti]  # fmt: skip
        uscita.append(z)
    if officine:
        uscita.append(Sezione(
            "Officine elettriche", "officine", "ok" if any(o.stato == "Attiva" for o in officine) else "informazione",
            colonne=["Officina", "Codice ditta", "Tipo", "Articolo TUA", "Ufficio ADM", "Stato", "Licenza del", "POD"],
            righe=[[o.denominazione, o.codice_ditta, o.tipo, o.articolo_tua, o.ufficio_adm, o.stato, o.data_licenza, o.pod]
                   for o in officine]))  # fmt: skip
    return uscita


# --------------------------------------------------------------------------- importatori

_COL_FV = {"edificio", "ubicazione", "pot (kwp)", "tipologia", "anno costruzione"}


def _tipologia(v: str | None) -> tuple[str | None, str | None]:
    """«Tetto a falda - lamiera» → (tetto, falda - lamiera); «Pensilina» → (pensilina, None); altro → (None, testo)."""
    t = norma(v)
    if not t:
        return None, None
    for nome in FV_TIPOLOGIE:
        if t == nome or t.startswith((nome + " ", nome + "-")):
            resto = re.sub(r"^a\s+", "", t[len(nome):].strip(" -"))
            return nome, resto or None
    return None, v


def _leggi_riepilogo(fogli) -> list[RigaImportata]:
    """Foglio con due blocchi (fotovoltaico e cogenerazione), ciascuno con titolo e intestazioni. Senza nome
    dell'edificio non c'è riga: si saltano totali e prezzi unitari."""
    uscita, viste = [], set()
    for nome, righe in fogli.items():
        if not intestazioni(righe, _COL_FV, 10):
            continue
        tipo, col = FOTOVOLTAICO, None
        for n, r in enumerate(righe, start=1):
            prima = norma(r[0]) if r else ""
            if prima.startswith("impianti "):
                tipo, col = ("Cogenerazione" if "cogener" in prima else FOTOVOLTAICO), None
                continue
            if trovata := intestazioni([r], _COL_FV, 1):
                col = trovata[1]
                if "valore" in col:  # il secondo blocco ha le note nella stessa colonna, ma senza intestazione
                    col.setdefault("note", col["valore"] + 1)
                continue
            edificio = E.cella(r, col, "edificio") if col else None
            if not edificio:
                continue
            potenza = E.numero_cella(E.cella(r, col, "pot (kwp)"))
            if potenza is None:
                continue
            avvisi: list[str] = []
            nota = E.cella(r, col, "note")
            anno = E.cella(r, col, "anno costruzione")
            valori: dict[str, Any] = {
                "sede_codice": str(edificio), "denominazione": str(edificio), "tipo": tipo, "potenza_kw": potenza,
                "ubicazione": E.cella(r, col, "ubicazione"), "valore": E.numero_cella(E.cella(r, col, "valore")), "note": nota,
            }  # fmt: skip
            tipologia = E.cella(r, col, "tipologia")
            if tipo == FOTOVOLTAICO:
                valori["fv_tipologia"], valori["copertura"] = _tipologia(tipologia)
                if tipologia and not valori["fv_tipologia"]:
                    avvisi.append(f"Tipologia «{tipologia}» non riconosciuta: scegli tetto, terra o pensilina")
            elif tipologia:
                valori["ubicazione"] = " – ".join(str(x) for x in (tipologia, valori["ubicazione"]) if x)
            if "non di propriet" in norma(nota):
                valori["proprieta"] = "Terzi"
            if isinstance(anno, int | float) and not isinstance(anno, bool):
                avvisi.append(f"Solo l'anno {codice_testo(anno)}: manca la data di esercizio")
                anno = None
            data = E.data_cella(anno, "Data", avvisi)
            if "in corso" in norma(nota) and not (data and data <= date.today()):
                avvisi.append("In corso di completamento: riga nuova in «lavori»")
            elif data and data > date.today():
                avvisi.append(f"Data futura ({data:%d/%m/%Y}): non importata, riga nuova in «progetto»")
            elif data:
                valori["data_esercizio"] = data  # riga nuova: stato «esercizio» (stato_iniziale)
                if "in corso" in norma(nota):  # ufficio, 23/12/2026: gli impianti con la data già passata sono finiti
                    avvisi.append(f"Nota «in corso» ma data passata ({data:%d/%m/%Y}): importato in esercizio, controlla la data")
            else:
                avvisi.append("Stato non ricavabile: importato come «progetto»")
            _doppione((tipo, str(edificio).lower()), viste, avvisi)
            uscita.append(RigaImportata("energia_impianti", valori, ("tipo", "denominazione"), f"{nome} riga {n}", avvisi,
                                        tuple(str(x) for x in (edificio, valori["ubicazione"]) if x)))  # fmt: skip
    return uscita


def _doppione(chiave: tuple, viste: set, avvisi: list[str]) -> None:
    if chiave in viste:
        avvisi.append("Stesso tipo e stesso nome di un'altra riga del file: aggiorna quella, rinominale nel file")
    viste.add(chiave)


_COL_PROGETTI = {"tipo", "cup", "rup", "intervento", "luogo", "potenza kwp", "pod"}


def tipo_dal_testo(t: Any) -> str:
    t = norma(t)
    if "fuel cell" in t or "celle a combustibile" in t or "cella a combustibile" in t:
        return "Fuel cell"
    if "trigener" in t:
        return "Trigenerazione"
    if "cogener" in t:
        return "Cogenerazione"
    return "Solare termico" if "solare termico" in t else FOTOVOLTAICO


def _leggi_progetti(fogli) -> list[RigaImportata]:
    uscita, viste = [], set()
    luoghi: dict[str, set[str]] = {}
    for nome, n, r, col in E.righe_foglio(fogli, _COL_PROGETTI):
        intervento, luogo = E.cella(r, col, "intervento"), E.cella(r, col, "luogo")
        if not intervento:
            continue
        avvisi = ["Stato non indicato: riga nuova in «progetto»"]
        intervento = str(intervento)
        denominazione = intervento if len(intervento) <= 200 else intervento[:199] + "…"
        grezzo = E.cella(r, col, "pod")
        pod = _pod(grezzo)
        if grezzo and not pod:
            avvisi.append(f"«{grezzo}» non è un POD: ignorato")
        if pod:
            luoghi.setdefault(pod, set()).add(norma(luogo))
        cup = codice_testo(E.cella(r, col, "cup"))
        officina = E.cella(r, col, "officina adm")
        ambito = E.cella(r, col, "ambito")
        valori = {
            "denominazione": denominazione, "tipo": tipo_dal_testo(intervento),
            "potenza_kw": E.numero_cella(E.cella(r, col, "potenza kwp")), "pod": pod,
            "titolo_finanziamento": codice_testo(E.cella(r, col, "tipo")), "cup": cup,
            "rup": E.cella(r, col, "rup"), "ubicazione": f"{luogo} ({ambito})" if luogo and ambito else luogo,
            "note": f"Officina ADM nel file: {officina}" if officina else None,
        }  # fmt: skip
        if luogo:
            valori["sede_codice"] = str(luogo)
        if officina and norma(officina) == "esistente":
            avvisi.append("Officina esistente: collega l'officina elettrica all'impianto")
        _doppione((valori["tipo"], denominazione.lower()), viste, avvisi)
        uscita.append(RigaImportata("energia_impianti", valori, ("tipo", "denominazione"), f"{nome} riga {n}", avvisi,
                                    tuple(str(x) for x in (luogo, intervento) if x), str(ambito) if ambito else None))  # fmt: skip
    for r in uscita:  # lo stesso POD in luoghi diversi: errore di copiatura nel file
        if len(luoghi.get(r.valori["pod"] or "", ())) > 1:
            r.avvisi.append(f"POD {r.valori['pod']} indicato per luoghi diversi: da controllare")
    return uscita


IMPORTATORI = [
    Importatore("impianti_riepilogo", "Riepilogo di fotovoltaico e cogenerazione", "autoproduzione",
                E.riconosce(_COL_FV, 10), _leggi_riepilogo),
    Importatore("impianti_progetti", "Impianti in progetto (PNRR, PNC, Kyoto…)", "autoproduzione", E.riconosce(_COL_PROGETTI),
                _leggi_progetti),
]  # fmt: skip
