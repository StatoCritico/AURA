"""AURA – Energia: rotte dell'area forniture (common/energia/forniture.py, consumi.py, moduli_adesione.py).

- importazione dei consumi dal foglio dell'ufficio (anteprima e conferma);
- punti di una convenzione: elenco dei contatori del vettore con quelli aderenti, scelta in blocco;
- modulo Excel di adesione: analisi, controllo e compilazione del file caricato (il file non si conserva: il browser
  lo rimanda a ogni richiesta);
- elenco Excel delle agevolazioni IVA e accise (i moduli delle agevolazioni non si compilano).
"""

from __future__ import annotations

import base64
import binascii
import logging
import re
from datetime import date
from http import HTTPStatus
from typing import Any, Literal

from auth.gruppi import richiede_voce
from deps import db, db_dati, ente, richiede_ente_dati, utente
from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import select
from web import ErroreApi, allegato, corpo

from common.energia import consumi as C
from common.energia import importa as I
from common.energia import moduli_adesione as M
from common.energia.forniture import (
    ELETTRICITA,
    GAS,
    Contatore,
    Convenzione,
    PuntoConvenzione,
)
from common.energia.importa_forniture import leggi_consumi
from common.models import Ente
from common.dati_ente import scrittura
from common.dati_ente.modelli import Sede
from common.patrimonio import fogli
from common.patrimonio.in_costruzione import condizione
from common.patrimonio.tabelle import serializza

log = logging.getLogger("atti_api.energia")
bp = Blueprint("energia_forniture", __name__, url_prefix="/api/v1/energia/forniture")
XLSX = fogli.FORMATI["xlsx"]
CAMPI_ENTE = {"nome": "Denominazione", "partita_iva": "Partita IVA", "codice_fiscale": "Codice fiscale", "toponimo": "Toponimo",
              "indirizzo": "Indirizzo (senza toponimo e civico)", "civico": "Civico", "cap": "CAP", "comune": "Comune",
              "provincia": "Provincia", "pec": "PEC"}  # fmt: skip
# dati del contatore che i moduli chiedono (stessi nomi di moduli_adesione.yaml)
CAMPI_CONTATORE = (
    "codice", "toponimo", "indirizzo", "civico", "cap", "comune", "provincia", "remi", "tensione_v", "potenza_impegnata_kw",
    "potenza_disponibile_kw", "distributore", "trifase", "matricola", "cifre_contatore", "matricola_correttore",
    "cifre_correttore", "classe_misuratore", "categoria_uso", "tipo_utilizzo", "disalimentabile", "cogeneratore",
    "capacita_giornaliera", "centro_costo", "fornitore", "cuu", "aliquota_iva", "accise",
)  # fmt: skip
CAMPI_CONVENZIONE = ("numero_ordine", "lotto", "determina", "data_determina", "data_inizio", "data_fine", "cig_derivato")


# ------------------------------------------------------------------ consumi


@bp.post("/consumi/importa")
@richiede_voce("energia.contatori", "usa")
async def importa_consumi():
    """Foglio dei consumi (`file`): anteprima; con `conferma=1` salva. I contatori devono esserci già."""
    richiede_ente_dati()
    f = request.files.get("file")
    if f is None or not f.filename:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Scegli un file .xlsx, .xls o .csv")
    try:
        contenuto = I.leggi_fogli(f.read(), f.filename)
    except Exception as e:
        log.info("Importazione dei consumi: file non leggibile (%s)", type(e).__name__)
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Il file non si legge come foglio di calcolo .xlsx, .xls o .csv") from e
    letti = leggi_consumi(contenuto)
    if not letti.righe:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "Nessun consumo riconosciuto: servono i fogli delle fatture di energia "
                        "elettrica o gas, i consumi mensili del gas o i consumi annui dell'acqua")  # fmt: skip
    return await C.importa(db_dati(), letti, utente().username, request.form.get("conferma") == "1")


# ------------------------------------------------------------------ punti di una convenzione


async def _convenzione(id_: int) -> Convenzione:
    richiede_ente_dati()
    z = await db_dati().get(Convenzione, id_)
    if z is None or z.valido_al is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Convenzione non trovata")
    return z


def _descrizione(z: Convenzione) -> dict[str, Any]:
    return {"id": z.id, "nome": z.nome, "lotto": z.lotto, "vettore": z.vettore, "stato": z.stato, "fornitore": z.fornitore,
            "classe_tensione": z.classe_tensione,
            "data_inizio": serializza(z.data_inizio), "data_fine": serializza(z.data_fine), "mappatura": z.mappatura or {}}  # fmt: skip


@bp.get("/convenzioni/<int:convenzione_id>/punti")
@richiede_voce("energia.utenze", "mostra")
async def punti(convenzione_id: int):
    """Contatori attivi del vettore della convenzione (e quelli aderenti anche se cessati), con i volumi noti."""
    z = await _convenzione(convenzione_id)
    s = db_dati()
    aderenti = {p.contatore_id: p for p in (await s.scalars(select(PuntoConvenzione).where(
        PuntoConvenzione.convenzione_id == z.id, PuntoConvenzione.valido_al.is_(None)))).all()}  # fmt: skip
    righe = (await s.execute(select(Contatore, Sede.codice, Sede.denominazione).outerjoin(Sede, Sede.id == Contatore.sede_id).where(
        Contatore.vettore == z.vettore, Contatore.valido_al.is_(None)).order_by(Contatore.comune, Contatore.codice))).all()  # fmt: skip
    righe = [r for r in righe if r[0].stato == "attivo" or r[0].id in aderenti]
    noti = await C.volumi(s, [r[0].id for r in righe])
    return {"convenzione": _descrizione(z), "contatori": [{
        "id": c.id, "codice": c.codice, "stato": c.stato, "sede": f"{sede} – {nome}" if sede else None,
        "indirizzo": " ".join(x for x in (c.toponimo, c.indirizzo, c.civico) if x), "comune": c.comune,
        "consumo_annuo": serializza(c.consumo_annuo), "ultimo_consumo": noti[c.id].totale, "ultimo_anno": noti[c.id].anno_totale,
        "potenza_impegnata_kw": serializza(c.potenza_impegnata_kw), "tensione_v": c.tensione_v, "classe_tensione": _classe(c),
        "aderente": c.id in aderenti,
        "volume_stimato": serializza(aderenti[c.id].volume_stimato) if c.id in aderenti else None,
    } for c, sede, nome in righe]}  # fmt: skip


def _classe(c: Contatore) -> str | None:
    return M.classe_tensione(c.tensione_v) if c.tensione_v else None


class PuntiIn(BaseModel):
    contatori: list[int] = Field(max_length=5000)


@bp.put("/convenzioni/<int:convenzione_id>/punti")
@richiede_voce("energia.utenze", "usa")
async def scegli_punti(convenzione_id: int):
    """Contatori aderenti: quelli tolti si chiudono (nessuna riga si cancella), quelli rimessi si riaprono."""
    z = await _convenzione(convenzione_id)
    s, scelti, chi = db_dati(), set(corpo(PuntiIn).contatori), utente().username
    validi = set((await s.scalars(select(Contatore.id).where(
        Contatore.id.in_(scelti), Contatore.vettore == z.vettore, Contatore.valido_al.is_(None)))).all())  # fmt: skip
    if scelti - validi:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"{len(scelti - validi)} contatori non esistono o non sono di {z.vettore.lower()}")
    righe = {p.contatore_id: p for p in (await s.scalars(select(PuntoConvenzione).where(PuntoConvenzione.convenzione_id == z.id))).all()}
    aggiunti = tolti = 0
    for c, p in righe.items():
        if c in scelti and p.valido_al is not None:
            p.valido_al = None
            scrittura.segna_modifica(p, chi)
            aggiunti += 1
        elif c not in scelti and p.valido_al is None:
            scrittura.chiudi(p, chi)
            tolti += 1
    for c in sorted(scelti - set(righe)):
        await scrittura.inserisci(s, PuntoConvenzione, chi, {"convenzione_id": z.id, "contatore_id": c})
        aggiunti += 1
    await s.commit()
    return {"aggiunti": aggiunti, "tolti": tolti, "totale": len(scelti)}


# ------------------------------------------------------------------ moduli di adesione


class ModuloIn(BaseModel):
    convenzione_id: int
    file_base64: str = Field(max_length=40_000_000)
    nome: str = Field(default="modulo.xlsx", max_length=200)


class Mappatura(BaseModel):
    """Scelte dell'utente per il modulo di una convenzione, ricordate per l'anno dopo."""

    valori: dict[str, str | int | float | None] = Field(default_factory=dict)  # chiave della colonna → valore uguale per tutti
    campi: dict[str, str] = Field(default_factory=dict)  # chiave della colonna → campo ("" = nessuno)
    ente: dict[str, str] = Field(default_factory=dict)  # dati dell'ente che il Profilo non ha
    consumi: Literal["annuo", "mensili"] = "annuo"  # ultimo anno completo: diviso 12 o mese per mese


class CompilaIn(ModuloIn):
    mappatura: Mappatura = Field(default_factory=Mappatura)
    solo_controllo: bool = False


def _modulo(dati: ModuloIn) -> M.Modulo:
    try:
        return M.Modulo(base64.b64decode(dati.file_base64, validate=True))
    except binascii.Error as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "file_base64 non valido") from e
    except M.ModuloNonValido as e:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(e)) from e


async def _dati_ente(mappatura: dict[str, Any] | None) -> dict[str, str]:
    """Dati dell'ente: Profilo dell'ente (nome, codice fiscale) e dati per i modelli (Amministrazione), poi quelli
    scritti nella mappatura della convenzione."""
    e = await db().get(Ente, ente().id)
    dati = {k: v for k, v in (e.dati_json or {}).items() if k in CAMPI_ENTE and isinstance(v, str)}
    dati |= {"nome": e.nome, "codice_fiscale": e.codice_fiscale}
    dati |= {k: v for k, v in ((mappatura or {}).get("ente") or {}).items() if k in CAMPI_ENTE and v}
    return {k: v for k, v in dati.items() if v}


def _campi() -> list[dict[str, str]]:
    """Dati di AURA che una colonna del modulo può prendere."""
    def di(modello, nomi, titolo: str) -> list[dict[str, str]]:
        return [{"campo": c, "etichetta": f"{titolo}: {modello.__table__.columns[c].info['etichetta'].lower()}"} for c in nomi]

    return [*di(Contatore, (*CAMPI_CONTATORE, "consumo_annuo"), "Contatore"), *di(Convenzione, CAMPI_CONVENZIONE, "Convenzione"),
            *({"campo": f"ente.{c}", "etichetta": f"Ente: {e.lower()}"} for c, e in CAMPI_ENTE.items())]  # fmt: skip


@bp.post("/moduli/analizza")
@richiede_voce("energia.utenze", "usa")
async def analizza():
    """Colonne del modulo caricato, dato di AURA corrispondente, obblighi e valori proposti."""
    dati = corpo(ModuloIn)
    z = await _convenzione(dati.convenzione_id)
    m = _modulo(dati)
    if (atteso := {"POD": ELETTRICITA, "PDR": GAS}[m.int.tipo]) != z.vettore:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, f"Il modulo chiede i {m.int.tipo} ({atteso.lower()}) ma la convenzione è di "
                        f"{z.vettore.lower()}")  # fmt: skip
    mappatura = z.mappatura
    if not (mappatura or {}).get("ente"):  # dati dell'ente già scritti per un'altra convenzione
        altre = (await db_dati().scalars(select(Convenzione.mappatura).where(
            Convenzione.mappatura.is_not(None), Convenzione.valido_al.is_(None)).order_by(Convenzione.id.desc()))).all()  # fmt: skip
        dell_ente = next((x["ente"] for x in altre if x and x.get("ente")), {})
        mappatura = {**(mappatura or {}), "ente": dell_ente}
    d = m.descrivi()
    avvisi = []
    if d["anni_mesi"] and z.data_inizio and z.data_inizio.year not in d["anni_mesi"]:
        avvisi.append(f"Le colonne dei mesi sono del {', '.join(map(str, d['anni_mesi']))} e la fornitura comincia nel {z.data_inizio.year}: "
                      "controlla che il modulo sia quello giusto")  # fmt: skip
    return {**d, "convenzione": _descrizione(z), "mappatura": Mappatura(**mappatura).model_dump(), "dati_ente": await _dati_ente(mappatura),
            "campi": _campi(), "campi_ente": [{"campo": c, "etichetta": e} for c, e in CAMPI_ENTE.items()], "avvisi": avvisi}  # fmt: skip


@bp.put("/convenzioni/<int:convenzione_id>/mappatura")
@richiede_voce("energia.utenze", "usa")
async def salva_mappatura(convenzione_id: int):
    z = await _convenzione(convenzione_id)
    z.mappatura = corpo(Mappatura).model_dump()
    scrittura.segna_modifica(z, utente().username)
    await db_dati().commit()
    return {"mappatura": z.mappatura}


@bp.post("/moduli/compila")
@richiede_voce("energia.utenze", "usa")
async def compila():
    """Compila il modulo con i punti della convenzione. Con `solo_controllo` risponde l'elenco dei dati obbligatori
    mancanti e degli avvisi; altrimenti il file Excel."""
    dati = corpo(CompilaIn)
    z = await _convenzione(dati.convenzione_id)
    m = _modulo(dati)
    da_scrivere, avvisi = await _punti_da_scrivere(z, dati.mappatura.consumi, m)
    comuni: dict[str, Any] = {c: getattr(z, c) for c in CAMPI_CONVENZIONE}
    if z.determina:
        comuni["determina_e_data"] = f"n. {z.determina}" + (f" del {z.data_determina:%d/%m/%Y}" if z.data_determina else "")
    comuni |= {f"ente.{k}": v for k, v in (await _dati_ente(dati.mappatura.model_dump())).items()}
    comuni = {k: v for k, v in comuni.items() if v not in (None, "")}
    try:
        e = m.compila(da_scrivere, comuni, valori=dati.mappatura.valori, campi=dati.mappatura.campi)
    except M.ModuloNonValido as x:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, str(x)) from x
    if dati.solo_controllo:
        return {"punti": e.punti, "mancanti": e.mancanti, "avvisi": avvisi + e.avvisi,
                "testata": [{k: v for k, v in t.items() if k != "presente"} for t in e.testata]}  # fmt: skip
    nome = re.sub(r"[^\w.-]+", "_", re.sub(r"\.xls[xm]$", "", dati.nome, flags=re.IGNORECASE), flags=re.ASCII)[:120]
    macro = dati.nome.lower().endswith(".xlsm")
    return allegato(e.contenuto, "application/vnd.ms-excel.sheet.macroEnabled.12" if macro else XLSX,
                    f"{nome}_compilato.{'xlsm' if macro else 'xlsx'}")  # fmt: skip


async def _punti_da_scrivere(z: Convenzione, modo: str, m: M.Modulo) -> tuple[list[M.Punto], list[str]]:
    s = db_dati()
    righe = (await s.execute(select(PuntoConvenzione, Contatore).join(Contatore, Contatore.id == PuntoConvenzione.contatore_id).where(
        PuntoConvenzione.convenzione_id == z.id, PuntoConvenzione.valido_al.is_(None), Contatore.valido_al.is_(None))
        .order_by(Contatore.comune, Contatore.indirizzo, Contatore.codice))).all()  # fmt: skip
    if not righe:
        raise ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, "La convenzione non ha punti: scegli prima i contatori")
    ha_mesi = any(str(c.campo).startswith("mese:") for c in m.int.colonne.values())
    noti = await C.volumi(s, [c.id for _, c in righe])
    uscita, avvisi, anni, anni_totale, ripiego, a_mano = [], [], set(), set(), 0, 0
    senza_mesi, stimati, senza_consumo = [], [], []
    distributori = M.regole()["distributori_pod"]
    cessati = [c.codice for _, c in righe if c.stato == "cessato"]
    for p, c in righe:
        v: dict[str, Any] = {k: getattr(c, k) for k in CAMPI_CONTATORE}
        if not c.distributore and c.vettore == ELETTRICITA and (d := distributori.get(c.codice[2:5])):
            v["distributore"] = d
            ripiego += 1
        v |= {k: getattr(p, k) for k in ("data_inizio", "data_fine") if getattr(p, k)}
        n = noti[c.id]
        # ufficio, 23/12/2026: volume scritto a mano sul punto, ultimo anno completo, stima del contatore
        if p.volume_stimato is not None:
            annuo = float(p.volume_stimato)
            a_mano += 1
        elif n.totale:
            annuo = n.totale
            anni_totale.add(n.anno_totale)
        else:
            annuo = float(c.consumo_annuo) if c.consumo_annuo is not None else None
            (stimati if annuo is not None else senza_consumo).append(c.codice)
        if ha_mesi:
            if modo == "mensili" and n.mensili:
                anni.add(n.anno_mensili)
                if p.volume_stimato is None:
                    mesi, annuo = n.mensili, round(sum(n.mensili), 3)
                else:  # il volume scritto a mano prevale, con l'andamento dei mesi dell'ultimo anno
                    mesi = in_proporzione(annuo, n.mensili)
            else:
                mesi = dodicesimi(annuo) if annuo is not None else []
                if modo == "mensili":
                    senza_mesi.append(c.codice)
            v |= {f"mese:{i}": x for i, x in enumerate(mesi, start=1)}
        v["consumo_annuo"] = annuo
        uscita.append(M.Punto(c.codice, v))
    if cessati:
        avvisi.append(f"{len(cessati)} contatori cessati fra i punti: {_elenco(cessati)}")
    if z.classe_tensione:
        if altra := [f"{c.codice} ({k})" for _, c in righe if (k := _classe(c)) and k != z.classe_tensione]:
            avvisi.append(f"Il lotto è in {z.classe_tensione} ma {len(altra)} punti sono di un'altra classe di tensione: {_elenco(altra)}")
        if ignota := [c.codice for _, c in righe if not c.tensione_v]:
            avvisi.append(f"{len(ignota)} punti senza la tensione: controlla che siano in {z.classe_tensione} ({_elenco(ignota)})")
    if anni:
        avvisi.append(f"Consumi mensili dell'ultimo anno completo noto ({', '.join(map(str, sorted(anni)))})")
    if senza_mesi:
        avvisi.append(f"{len(senza_mesi)} punti senza un anno completo di consumi mensili: usato il consumo annuo diviso per 12 "
                      f"({_elenco(senza_mesi)})")  # fmt: skip
    if anni_totale and not (anni and modo == "mensili"):
        avvisi.append(f"Consumo annuo dell'ultimo anno completo noto ({', '.join(map(str, sorted(anni_totale)))})"
                      + (", diviso per 12 nei mesi" if ha_mesi else ""))  # fmt: skip
    if stimati:
        avvisi.append(f"{len(stimati)} punti senza un anno completo di consumi: usato il consumo stimato del contatore ({_elenco(stimati)})")
    if senza_consumo:
        avvisi.append(f"{len(senza_consumo)} punti senza alcun consumo noto: {_elenco(senza_consumo)}")
    if a_mano:
        avvisi.append(f"{a_mano} punti con il volume scritto a mano nella convenzione: prevale sui consumi")
    if ripiego and any(c.campo == "distributore" for c in m.int.colonne.values()):
        avvisi.append(f"{ripiego} punti senza distributore: ricavato dalle cifre del POD")
    return uscita, avvisi


def dodicesimi(annuo: float) -> list[float]:
    """Dodici mesi uguali con due decimali; il resto sull'ultimo, così la somma è esatta."""
    mese = round(annuo / 12, 2)
    return [mese] * 11 + [round(annuo - mese * 11, 2)]


def in_proporzione(annuo: float, mesi: list[float]) -> list[float]:
    """[annuo] diviso come i [mesi]; il resto dell'arrotondamento sull'ultimo."""
    primi = [round(annuo * x / sum(mesi), 2) for x in mesi[:11]]
    return [*primi, round(annuo - sum(primi), 2)]


def _elenco(codici: list[str], quanti: int = 10) -> str:
    return ", ".join(codici[:quanti]) + (f" e altri {len(codici) - quanti}" if len(codici) > quanti else "")


# ------------------------------------------------------------------ agevolazioni


@bp.get("/agevolazioni")
@richiede_voce("energia.contatori", "usa")
async def agevolazioni():
    """Elenco Excel dei contatori con accise agevolate o esenti, o con l'IVA diversa dall'aliquota ordinaria del 22%. Serve
    per comunicare a fornitori e dogane: senza le sedi e i padiglioni in costruzione."""
    richiede_ente_dati()
    s = db_dati()
    righe = (await s.execute(select(Contatore, Sede.codice).outerjoin(Sede, Sede.id == Contatore.sede_id).where(
        Contatore.valido_al.is_(None), Contatore.stato == "attivo", await condizione(s, Contatore.sede_id, Contatore.padiglione_id),
        Contatore.accise.in_(("Agevolate", "Esente")) | (Contatore.aliquota_iva.is_not(None) & (Contatore.aliquota_iva != 22)))
        .order_by(Contatore.vettore, Contatore.comune, Contatore.codice))).all()  # fmt: skip
    titoli = ["Vettore", "Codice (POD/PDR)", "Ubicazione", "Comune", "Provincia", "Attività esercitata nel sito", "Aliquota IVA (%)", "Accise",
              "Licenza", "Ufficio delle dogane", "Matricola", "Fornitore", "Sede"]  # fmt: skip
    dati = [[c.vettore, c.codice, " ".join(x for x in (c.toponimo, c.indirizzo, c.civico) if x), c.comune, c.provincia, c.attivita_agevolata,
             c.aliquota_iva, c.accise, c.licenza, c.ufficio_adm, c.matricola, c.fornitore, sede] for c, sede in righe]  # fmt: skip
    return allegato(fogli.scrivi("xlsx", titoli, dati, "Agevolazioni"), XLSX, f"agevolazioni_{date.today():%Y-%m-%d}.xlsx")
