"""AURA – Procedimento → Prezzi (23/12/2026, progettazione/aura_contabilita.md): dal file di contabilità (xlsx, xls, csv, ods, xpwe)
all'adeguamento straordinario dei prezzi e all'importo del periodo per la revisione; indici TOL. Le revisioni dell'art. 60 si
salvano con routers/contabilita_revisione.py. Regole in common/contabilita/adeguamento.py, revisione.py e indici_tol.py."""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date
from decimal import Decimal
from http import HTTPStatus
from typing import Any

from flask import Blueprint, request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from auth.gruppi import richiede_voce
from deps import audit, db, ente_id, impostazioni, utente
from routers.contabilita_comune import contratto, intestazione, rispondi
from web import ErroreApi, allegato, corpo, file_caricato, nessun_contenuto
from common.contabilita import adeguamento as A
from common.contabilita import foglio_lavori as F
from common.contabilita import indici_tol as I
from common.contabilita import prezzari as P
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.modelli import Adeguamento, IndiceTol, Prezzario, VocePrezzario
from common.contabilita.numeri import testo

bp = Blueprint("procedimento_prezzi", __name__, url_prefix="/api/v1/procedimento/prezzi")
SCHEDA = "procedimento.revisione"
# gli strumenti che servono anche alla scheda Contabilità → Revisione prezzi
COMUNE = (SCHEDA, "contabilita.revisione")
_NON_VALIDO = HTTPStatus.UNPROCESSABLE_ENTITY


def _file() -> tuple[bytes, str]:
    f, massimo = file_caricato(), impostazioni().upload_max_mb
    contenuto = f.read(massimo * 1024 * 1024 + 1)
    if len(contenuto) > massimo * 1024 * 1024:
        raise ErroreApi(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, f"File più grande di {massimo} MB")
    return contenuto, (f.filename or "file").replace("\\", "/").rsplit("/", 1)[-1][:255]


def _data(nome: str) -> date | None:
    try:
        return date.fromisoformat(request.args[nome]) if request.args.get(nome) else None
    except ValueError as e:
        raise ErroreApi(_NON_VALIDO, "Data non valida") from e


# --------------------------------------------------------------------------- regole e file


@bp.get("/regole")
@richiede_voce(COMUNE, "mostra")
async def regole():
    """Che cosa si applica: `offerte` = termine delle offerte (adeguamento), `avvio` = avvio della procedura (revisione), `lavori` = 0 per
    servizi e forniture."""
    offerte, lavori = _data("offerte"), request.args.get("lavori") != "0"
    adeguamento = None
    if not lavori:
        adeguamento = {"si_applica": False, "testo": "L'adeguamento straordinario riguarda solo i lavori"}
    elif offerte is not None:
        try:
            q = A.quota(offerte)
            adeguamento = {"si_applica": True, "testo": f"Si applica alle lavorazioni dal 1/1/2026 fino alla fine dei lavori: {q}% dei maggiori importi (L. 199/2025, c. 490)"}
        except A.DatiNonValidi as e:
            adeguamento = {"si_applica": False, "testo": str(e)}
    return {"adeguamento": adeguamento, "revisione": A.regola_revisione(_data("avvio"), lavori)}


@bp.post("/file")
@richiede_voce(COMUNE, "mostra")
async def leggi_file():
    """Le lavorazioni di un `file`; `opzioni` JSON: {mappa: {colonna: campo}, foglio}. Il file non si archivia."""
    contenuto, nome = _file()
    try:
        o = json.loads(request.form.get("opzioni") or "{}")
        mappa, foglio = o.get("mappa"), o.get("foglio")
        if not (mappa is None or isinstance(mappa, dict)) or not (foglio is None or isinstance(foglio, str)):
            raise ValueError
    except (ValueError, AttributeError) as e:
        raise ErroreApi(_NON_VALIDO, "Opzioni non valide") from e
    try:
        letto = await asyncio.to_thread(F.leggi, contenuto, nome, {k: v for k, v in mappa.items() if v} if mappa is not None else None, foglio)
    except F.FileNonValido as e:
        raise ErroreApi(_NON_VALIDO, str(e)) from e
    return {**letto, "nome_file": nome, "campi": F.CAMPI}


class Riga(BaseModel):
    n: int = Field(ge=1)
    codice: str = Field(default="", max_length=80)
    descrizione: str = Field(default="", max_length=2000)
    um: str = Field(default="", max_length=30)
    quantita: Decimal | None = None
    prezzo: Decimal | None = None
    importo: Decimal | None = None
    data: str | None = Field(default=None, max_length=10)
    sicurezza: bool = False
    categoria: str = Field(default="", max_length=300)


class Periodo(BaseModel):
    righe: list[Riga] = Field(min_length=1, max_length=F.MASSIMO_RIGHE)
    da_voce: int | None = None
    a_voce: int | None = None
    ribasso: str | None = Field(default=None, max_length=30)
    prezzi_ribassati: bool = False


class Scelta(BaseModel):
    voce_id: int | None = None
    prezzo: str | None = Field(default=None, max_length=30)
    escludi: bool = False


class DatiAdeguamento(Periodo):
    prezzario_id: str = Field(max_length=36)
    offerte_entro: str | None = Field(default=None, max_length=10)
    periodo_dal: str | None = Field(default=None, max_length=10)
    periodo_al: str | None = Field(default=None, max_length=10)
    gia_riconosciuto: str | None = Field(default=None, max_length=30)
    scelte: dict[str, Scelta] = Field(default_factory=dict, max_length=F.MASSIMO_RIGHE)
    copertura: dict[str, str | None] | None = None


class Salva(BaseModel):
    titolo: str = Field(min_length=1, max_length=150)
    sal_numero: int | None = Field(default=None, ge=1, le=9999)
    nome_file: str | None = Field(default=None, max_length=255)
    note: str | None = Field(default=None, max_length=5000)
    dati: DatiAdeguamento


@bp.post("/importo")
@richiede_voce(COMUNE, "mostra")
async def importo():
    """Importo del periodo ai prezzi di contratto, dalle righe di un file: la base della revisione."""
    d = corpo(Periodo).model_dump(mode="json")
    try:
        return A.importo_periodo(d["righe"], d)
    except A.DatiNonValidi as e:
        raise ErroreApi(_NON_VALIDO, str(e)) from e


# --------------------------------------------------------------------------- adeguamento


async def _calcola(dati: DatiAdeguamento) -> tuple[dict[str, Any], dict[str, Any]]:
    p = await db().get(Prezzario, dati.prezzario_id)
    if p is None or p.ente_id != ente_id() or p.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Scegli il prezzario con i prezzi aggiornati")
    d = dati.model_dump(mode="json")
    indice = await P.indice(db(), p.id, [r["codice"] for r in d["righe"]])
    ids = {s["voce_id"] for s in d["scelte"].values() if s["voce_id"]}
    # una voce scelta a mano può venire da un altro prezzario dell'ente (per esempio i nuovi prezzi del contratto)
    a_mano = {v.id: v for v in (await db().scalars(select(VocePrezzario).join(Prezzario, Prezzario.id == VocePrezzario.prezzario_id).where(
        VocePrezzario.id.in_(ids), Prezzario.ente_id == ente_id(), Prezzario.eliminato_il.is_(None)))).all()} if ids else {}  # fmt: skip
    try:
        esito = A.calcola(d, lambda codice, voce_id: a_mano.get(voce_id) if voce_id else indice.trova(codice) if codice else None)
    except A.DatiNonValidi as e:
        raise ErroreApi(_NON_VALIDO, str(e)) from e
    anni = {x[:4] for x in (d["periodo_dal"], d["periodo_al"])}
    if p.tipo != P.REGIONALE:
        esito["avvisi"].append("Il prezzario scelto non è un prezzario regionale: la norma chiede quello regionale o quello speciale vigente")
    elif p.anno and {str(p.anno)} != anni:
        esito["avvisi"].append(f"Il prezzario è del {p.anno}, le lavorazioni sono del {' e del '.join(sorted(anni))}: controlla che sia l'edizione da usare")
    return d, {**esito, "prezzario": p.nome, "stati": A.STATI}


@bp.post("/adeguamento/calcola")
@richiede_voce(COMUNE, "mostra")
async def calcola():
    return (await _calcola(corpo(DatiAdeguamento)))[1]


def _vista(a: Adeguamento, intero: bool = True) -> dict[str, Any]:
    out = {"id": a.id, "titolo": a.titolo, "sal_numero": a.sal_numero, "nome_file": a.nome_file, "note": a.note, "importo": testo(a.importo),
           "periodo_dal": a.dati.get("periodo_dal"), "periodo_al": a.dati.get("periodo_al"), "completo": a.calcolo.get("completo"),
           "prezzario": a.calcolo.get("prezzario"), "creato_da": a.creato_da}  # fmt: skip
    return {**out, "dati": a.dati, "calcolo": a.calcolo} if intero else out


async def _leggi(id_: str) -> Adeguamento:
    a = await db().get(Adeguamento, id_)
    if a is None or a.ente_id != ente_id() or a.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Adeguamento non trovato")
    return a


async def _applica(a: Adeguamento, s: Salva) -> None:
    await contratto(a.contratto_id)
    if not s.titolo.strip():
        raise ErroreApi(_NON_VALIDO, "Scrivi un titolo")
    a.dati, a.calcolo = await _calcola(s.dati)
    a.titolo, a.sal_numero, a.nome_file, a.note = s.titolo.strip(), s.sal_numero, s.nome_file, (s.note or "").strip() or None
    a.prezzario_id, a.importo = s.dati.prezzario_id, Decimal(a.calcolo["riconosciuto"])


@bp.get("/adeguamento/contratto/<int:contratto_id>")
@richiede_voce(COMUNE, "mostra")
async def elenco(contratto_id: int):
    c = await contratto(contratto_id)
    righe = (await db().scalars(select(Adeguamento).where(Adeguamento.ente_id == ente_id(), Adeguamento.contratto_id == c.id, Adeguamento.eliminato_il.is_(None))
                                .order_by(Adeguamento.sal_numero, Adeguamento.created_at))).all()  # fmt: skip
    return {"adeguamenti": [_vista(a, False) for a in righe], "totale": testo(sum((a.importo or 0 for a in righe), Decimal(0)))}


@bp.post("/adeguamento/contratto/<int:contratto_id>")
@richiede_voce(COMUNE, "usa")
async def nuovo(contratto_id: int):
    a = Adeguamento(ente_id=ente_id(), contratto_id=contratto_id, creato_da=utente().username)
    await _applica(a, corpo(Salva))
    db().add(a)
    await db().flush()
    audit(db(), utente(), "contab_adeguamento", a.id, "CREATO", {"contratto_id": contratto_id, "importo": testo(a.importo)})
    await db().commit()
    return _vista(a), HTTPStatus.CREATED


@bp.get("/adeguamento/<id_>")
@richiede_voce(COMUNE, "mostra")
async def leggi(id_: str):
    return _vista(await _leggi(id_))


@bp.put("/adeguamento/<id_>")
@richiede_voce(COMUNE, "usa")
async def modifica(id_: str):
    a = await _leggi(id_)
    await _applica(a, corpo(Salva))
    audit(db(), utente(), "contab_adeguamento", a.id, "MODIFICATO", {"importo": testo(a.importo)})
    await db().commit()
    return _vista(a)


@bp.delete("/adeguamento/<id_>")
@richiede_voce(COMUNE, "usa")
async def elimina(id_: str):
    a = await _leggi(id_)
    a.eliminato_il = func.now()
    audit(db(), utente(), "contab_adeguamento", a.id, "ELIMINATO")
    await db().commit()
    return nessun_contenuto()


def _csv(k: dict[str, Any]) -> bytes:
    import csv
    import io

    f = io.StringIO()
    w = csv.writer(f, delimiter=";", lineterminator="\r\n")
    w.writerow(["N.", "Codice", "Descrizione", "U.M.", "Quantità", "Prezzo di contratto", "Codice aggiornato", "Prezzo aggiornato", "Importo di contratto", "Importo aggiornato", "Stato"])
    sicuro = lambda t: f"'{t}" if str(t or "")[:1] in "=+-@" and t else t or ""  # noqa: E731 - un testo non diventa una formula
    it = lambda v: (v or "").replace(".", ",")  # noqa: E731
    for r in k["righe"]:
        w.writerow([r["n"], sicuro(r["codice"]), sicuro(r["descrizione"]), sicuro(r["um"]), it(r["quantita"]), it(r["prezzo"]), sicuro(r["nuovo_codice"]),
                    it(r["nuovo_prezzo"]), it(r["importo"]), it(r["nuovo_importo"]), A.STATI[r["stato"]]])  # fmt: skip
    return ("\ufeff" + f.getvalue()).encode()


@bp.get("/adeguamento/<id_>/documento")
@richiede_voce(COMUNE, "usa")
async def documento(id_: str):
    """Prospetto (`formato` = pdf, xlsx, ods) o le sole righe (csv)."""
    a = await _leggi(id_)
    c, k, x = await contratto(a.contratto_id), a.calcolo, a.dati
    nome = re.sub(r"[^\w.-]+", "_", f"adeguamento_prezzi_{c.codice or c.id}_{a.sal_numero or a.id[:8]}")
    if request.args.get("formato") == "csv":
        return allegato(_csv(k), "text/csv; charset=utf-8", f"{nome}.csv")
    n = lambda v: Decimal(v) if v is not None else None  # noqa: E731
    giorno = lambda v: date.fromisoformat(v[:10]) if v else "–"  # noqa: E731
    righe = [[r["n"], r["codice"], r["descrizione"], r["um"], n(r["quantita"]), n(r["prezzo"]), n(r["nuovo_prezzo"]), n(r["importo"]), n(r["nuovo_importo"]),
              "" if r["stato"] == A.ABBINATA else A.STATI[r["stato"]]] for r in k["righe"]]  # fmt: skip
    passaggi = [["Lavorazioni ai prezzi di contratto, al netto del ribasso (€)", n(k["contratto"])], ["Stesse lavorazioni ai prezzi aggiornati, al netto del ribasso (€)", n(k["aggiornato"])],
                ["Saldo (€)", n(k["differenza"])], ["Quota riconosciuta (%)", n(k["quota"])], ["Maggior importo (€)", n(k["lordo"])],
                ["Già riconosciuto (€)", n(k["gia_riconosciuto"])]]  # fmt: skip
    tabelle = [Tabella([("Passaggio", "testo"), ("Valore", "importo")], passaggi, "Calcolo", [["Adeguamento, IVA esclusa (€)", n(k["riconosciuto"])]], [64, 24])]
    if cop := k.get("copertura"):
        tabelle.append(Tabella([("Risorse", "testo"), ("Valore", "importo")], [["Imprevisti utilizzabili, entro il 70% (€)", n(cop["imprevisti_usabili"])],
                               ["Totale disponibile (€)", n(cop["disponibile"])], ["Residuo dopo l'adeguamento (€)", n(cop["residuo"])]], "Copertura", [], [64, 24]))  # fmt: skip
    voci = (Tabella([("N.", "intero"), ("Codice", "testo"), ("Descrizione", "testo"), ("U.M.", "testo"), ("Quantità", "quantita"), ("Prezzo contratto", "quantita"),
                            ("Prezzo aggiornato", "quantita"), ("Importo contratto", "importo"), ("Importo aggiornato", "importo"), ("Nota", "testo")],
                           righe, "Lavorazioni (importi lordi, prima del ribasso)", [], [6, 20, 50, 8, 12, 12, 12, 14, 14, 18]))  # fmt: skip
    doc = Documento(
        titolo="Prospetto di adeguamento dei prezzi (SAL revisionale)", intestazione=intestazione(), bozza=True, foglio="Adeguamento prezzi",
        dati=[("Contratto", " – ".join(t for t in (c.codice, c.titolo) if t)), ("CIG", c.cig or "–"), ("CUP", c.cup or "–"), ("Oggetto", a.titolo),
              ("SAL n.", a.sal_numero if a.sal_numero is not None else "–"), ("Termine delle offerte", giorno(x.get("offerte_entro"))),
              ("Lavorazioni dal", giorno(x.get("periodo_dal"))), ("al", giorno(x.get("periodo_al"))), ("Ribasso %", (x.get("ribasso") or "0").replace(".", ",")),
              ("Prezzario", k.get("prezzario") or "–"), ("File", a.nome_file or "–")],
        tabelle=tabelle,
        note=[k["messaggio"] + ".", *k["avvisi"], "Calcolo secondo l'art. 1, commi 490-494, della L. 199/2025 e la circolare MIT 22107 del 4/11/2026. Le voci senza un prezzo "
              "aggiornato contano con differenza zero.", *([a.note] if a.note else [])],
        firme=["Il direttore dei lavori", "Il RUP"])  # fmt: skip
    # le voci in un secondo foglio: tabelle con larghezze diverse
    return await rispondi([doc, Documento(titolo=f"Lavorazioni – {a.titolo}", tabelle=[voci], orizzontale=True, foglio="Voci", bozza=True)], nome)


# --------------------------------------------------------------------------- indici TOL


async def _salvati() -> dict[tuple[int, str], IndiceTol]:
    return {(i.tol, i.mese): i for i in (await db().scalars(select(IndiceTol).where(IndiceTol.ente_id == ente_id()))).all()}


@bp.get("/indici")
@richiede_voce(COMUNE, "mostra")
async def indici():
    """Tutti gli indici noti: quelli dell'ente prevalgono su quelli di AURA. `valori` = {tol: {mese: valore}}."""
    salvati = await _salvati()
    tutti = {**I.NOTI, **{k: v.valore for k, v in salvati.items()}}
    valori: dict[str, dict[str, str]] = {str(n): {} for n in I.TOL}
    for (n, mese), v in sorted(tutti.items()):
        valori[str(n)][mese] = format(v.normalize(), "f")
    return {"tol": [{"n": n, "nome": f"TOL.{n} {t}"} for n, t in I.TOL.items()], "mesi": sorted({m for _, m in tutti}), "valori": valori,
            "fonti": sorted({*( [I.FONTE] if any(k not in salvati for k in I.NOTI) else []), *(v.fonte or "scritti a mano" for v in salvati.values())})}  # fmt: skip


async def _metti(nuovi: dict[tuple[int, str], Decimal], fonte: str) -> dict[str, int]:
    salvati, conta = await _salvati(), {"nuovi": 0, "cambiati": 0, "uguali": 0}
    for (n, mese), valore in nuovi.items():
        prima = salvati.get((n, mese))
        noto = prima.valore if prima is not None else I.NOTI.get((n, mese))
        conta["nuovi" if noto is None else "uguali" if noto == valore else "cambiati"] += 1
        if prima is None:
            db().add(IndiceTol(ente_id=ente_id(), tol=n, mese=mese, valore=valore, fonte=fonte[:255], modificato_da=utente().username))
        else:
            prima.valore, prima.fonte, prima.modificato_da = valore, fonte[:255], utente().username
    audit(db(), utente(), "contab_indici_tol", ente_id(), "AGGIORNATI", {"fonte": fonte, **conta})
    await db().commit()
    return conta


@bp.post("/indici/importa")
@richiede_voce(COMUNE, "usa")
async def importa_indici():
    contenuto, nome = _file()
    try:
        letti = await asyncio.to_thread(I.leggi, contenuto, nome)
    except I.IndiciNonValidi as e:
        raise ErroreApi(_NON_VALIDO, str(e)) from e
    mesi = sorted({m for _, m in letti})
    return {**await _metti(letti, f"File «{nome}»"), "valori": len(letti), "dal": mesi[0], "al": mesi[-1]}


class DatiIndice(BaseModel):
    tol: int = Field(ge=1, le=20)
    mese: str = Field(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")
    valore: Decimal = Field(gt=0, lt=1000, max_digits=9, decimal_places=3)


@bp.put("/indici")
@richiede_voce(COMUNE, "usa")
async def scrivi_indice():
    i = corpo(DatiIndice)
    return await _metti({(i.tol, i.mese): i.valore}, "Scritto a mano")
