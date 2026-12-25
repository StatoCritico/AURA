"""AURA – Contabilità: fatture XML e PDF (23/12/2026, progettazione/aura_contabilita.md). Quadro economico e avanzamento sono in
contabilita_quadro.py, sullo stesso blueprint.

Gli importi viaggiano come testo con il punto. L'IBAN non esce mai intero, se non nel file originale. Registrare lo stato di
una fattura in AURA è una nota dell'ufficio: accettazione e rifiuto si fanno nel canale da cui la fattura arriva."""

from __future__ import annotations

import asyncio
import csv
import io
import uuid
from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from http import HTTPStatus
from typing import Annotated, Any

from flask import Blueprint, request
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from sqlalchemy import String, cast, delete, func, or_, select

from auth.gruppi import richiede_voce
from deps import audit, db, db_nocobase, ente_id, impostazioni, richiede_ente_nocobase, risorse, utente
from routers.contabilita_comune import intestazione, rispondi
from web import ErroreApi, allegato, corpo, nessun_contenuto
from common import archivio
from common.contabilita import controlli_fatture as CF
from common.contabilita import fatture as F
from common.contabilita import fatturapa as FP
from common.contabilita.contratti_dati import blocchi, dati_contratti
from common.contabilita.documenti import Documento, Tabella
from common.contabilita.modelli import (
    STATI_FATTURA,
    Fattura,
    ImpostazioniFatture,
    PagamentoFattura,
    QuotaFattura,
    RigaFattura,
)
from common.contabilita.numeri import cent, d, euro, somma, testo
from common.contabilita.quadro_dati import quadri_di
from common.contratti.cig import cig_valido, cup_valido, messaggio_cig, normalizza
from common.contratti.modelli import OrdineLavoro
from common.models import Gruppo, Ruolo
from common.riservatezza.rilevatore import piva_valida

bp = Blueprint("contabilita_fatture", __name__, url_prefix="/api/v1/contabilita")

SCHEDA = "contabilita.fatture"
MASSIMO_ESPORTAZIONE = 20_000
STATI = {"ricevuta": "Ricevuta", "verificata": "Verificata", "contestata": "Contestata", "rifiutata": "Rifiutata", "liquidata": "Liquidata", "pagata": "Pagata"}
ORDINI = {"data": Fattura.data, "fornitore": Fattura.fornitore, "importo": Fattura.imponibile, "scadenza": Fattura.data_scadenza}


def _importo(v: Any) -> Decimal | None:
    x = cent(d(v))
    if x is not None and abs(x) > FP.MASSIMO_IMPORTO:
        raise ValueError("importo troppo grande")
    return x


Importo = Annotated[Decimal | None, BeforeValidator(_importo)]


def non_valido(messaggio: str) -> ErroreApi:
    return ErroreApi(HTTPStatus.UNPROCESSABLE_ENTITY, messaggio)


class _In(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


# --------------------------------------------------------------------------- elenco


def _giorno(nome: str) -> date | None:
    v = request.args.get(nome)
    try:
        return date.fromisoformat(v) if v else None
    except ValueError as e:
        raise non_valido(f"Data non valida: {v}") from e


def _si(nome: str) -> bool:
    return request.args.get(nome) in ("1", "true")


def _filtri() -> list[Any]:
    """q (parole in fornitore, numero, partita IVA, causale, CIG, CUP), stato, dal, al, contratto_id, senza_contratto, scadute,
    da_confermare, con_avvisi, da_abbinare (proposte da confermare)."""
    q = [Fattura.ente_id == ente_id(), Fattura.eliminato_il.is_(None)]
    for parola in (request.args.get("q") or "").split()[:6]:
        p = f"%{parola}%"
        codice = f"%{parola.upper()}%"
        q.append(or_(Fattura.fornitore.like(p), Fattura.numero.like(p), Fattura.fornitore_piva.like(p), Fattura.causale.like(p),
                     cast(Fattura.cig, String).like(codice), cast(Fattura.cup, String).like(codice)))  # fmt: skip
    if stato := request.args.get("stato"):
        stati = [x for x in stato.split(",") if x in STATI_FATTURA]
        if not stati:
            raise non_valido(f"Stato non previsto: {stato}")
        q.append(Fattura.stato.in_(stati))
    if dal := _giorno("dal"):
        q.append(Fattura.data >= dal)
    if al := _giorno("al"):
        q.append(Fattura.data <= al)
    con_quote = select(QuotaFattura.fattura_id)
    if contratto := request.args.get("contratto_id"):
        if not contratto.isdigit():
            raise non_valido("Contratto non valido")
        q.append(Fattura.id.in_(con_quote.where(QuotaFattura.contratto_id == int(contratto))))
    if _si("senza_contratto"):
        q.append(Fattura.id.not_in(con_quote))
    if _si("da_abbinare"):
        q.append(Fattura.id.in_(con_quote.where(QuotaFattura.proposta.is_(True))))
    if _si("scadute"):
        q += [Fattura.data_scadenza < date.today(), Fattura.stato.not_in(("pagata", "rifiutata")), Fattura.segno > 0]
    if _si("da_confermare"):
        q.append(Fattura.da_confermare.is_(True))
    if _si("con_avvisi"):
        q.append(or_(cast(Fattura.avvisi, String).like('%"attenzione"%'), cast(Fattura.avvisi, String).like('%"errore"%')))
    return q


def _breve(f: Fattura) -> dict[str, Any]:
    return {
        "id": f.id, "numero": f.numero, "data": f.data, "tipo_documento": f.tipo_documento, "tipo": FP.TIPI_DOCUMENTO.get(f.tipo_documento or ""),
        "segno": f.segno, "fornitore": f.fornitore, "fornitore_piva": f.fornitore_piva, "cig": f.cig or [], "cup": f.cup or [],
        "imponibile": testo(f.imponibile), "iva": testo(f.iva), "totale": testo(f.totale), "netto_a_pagare": testo(f.netto_a_pagare),
        "stato": f.stato, "data_scadenza": f.data_scadenza, "scaduta": _scaduta(f), "origine": f.origine, "da_confermare": f.da_confermare,
        "livello": CF.peggiore(f.avvisi or []), "avvisi": sum(v["livello"] in (CF.ATTENZIONE, CF.ERRORE) for v in f.avvisi or []),
        "ha_pdf": bool(f.percorso_pdf or f.origine == "pdf"),
    }  # fmt: skip


def _scaduta(f: Fattura) -> bool:
    return bool(f.data_scadenza and f.data_scadenza < date.today() and f.segno > 0 and f.stato not in ("pagata", "rifiutata"))


async def _contratti_di(fatture: list[Fattura]) -> dict[str, list[dict[str, Any]]]:
    """{fattura: [{id, codice, proposta}]}."""
    quote = []
    for b in blocchi(f.id for f in fatture):
        quote += (await db().execute(select(QuotaFattura.fattura_id, QuotaFattura.contratto_id, QuotaFattura.proposta).where(QuotaFattura.fattura_id.in_(b)))).all()
    contratti = await dati_contratti(db_nocobase(), {q.contratto_id for q in quote}) if quote else {}
    out: dict[str, list[dict[str, Any]]] = {}
    for q in quote:
        c = contratti.get(q.contratto_id) or {}
        voce = {"id": q.contratto_id, "codice": c.get("codice") or f"n. {q.contratto_id}", "titolo": c.get("titolo"), "proposta": q.proposta}
        if voce not in out.setdefault(q.fattura_id, []):
            out[q.fattura_id].append(voce)
    return out


@bp.get("/fatture")
@richiede_voce(SCHEDA, "mostra")
async def elenco_fatture():
    """Fatture con i filtri di `_filtri`; pagina, per_pagina (50, massimo 200), ordina (data, fornitore, importo, scadenza), verso
    (giu, su). I totali sono di tutto il risultato, con le note di credito sottratte e senza le rifiutate e i PDF da confermare."""
    richiede_ente_nocobase()
    filtri = _filtri()
    try:
        pagina, per_pagina = max(int(request.args.get("pagina", 1)), 1), min(max(int(request.args.get("per_pagina", 50)), 1), 200)
    except ValueError as e:
        raise non_valido("Pagina non valida") from e
    colonna = ORDINI.get(request.args.get("ordina") or "data", Fattura.data)
    ordine = colonna.asc() if request.args.get("verso") == "su" else colonna.desc()
    righe = list((await db().scalars(select(Fattura).where(*filtri).order_by(ordine, Fattura.numero, Fattura.id)
                                     .limit(per_pagina).offset((pagina - 1) * per_pagina))).all())  # fmt: skip
    tutte = (await db().execute(select(Fattura.segno, Fattura.imponibile, Fattura.iva, Fattura.stato, Fattura.da_confermare).where(*filtri))).all()
    contate = [x for x in tutte if x.stato != "rifiutata" and not x.da_confermare]
    contratti = await _contratti_di(righe)
    return {
        "fatture": [{**_breve(f), "contratti": contratti.get(f.id, [])} for f in righe], "totale": len(tutte), "pagina": pagina, "per_pagina": per_pagina,
        "somme": {k: testo(somma(x.segno * getattr(x, k) for x in contate if getattr(x, k) is not None)) for k in ("imponibile", "iva")},
        "per_stato": Counter(x.stato for x in tutte), "da_confermare": sum(x.da_confermare for x in tutte),
    }  # fmt: skip


def _csv(titoli: list[str], righe: list[list[Any]]) -> bytes:
    """CSV per Excel in italiano: punto e virgola, virgola decimale, un testo non diventa mai una formula."""
    def cella(v: Any) -> str:
        if isinstance(v, Decimal):
            return str(v).replace(".", ",")
        if isinstance(v, date):
            return f"{v:%d/%m/%Y}"
        t = "" if v is None else " ".join(str(v).split())
        return "'" + t if t[:1] in ("=", "+", "-", "@") else t

    b = io.StringIO()
    csv.writer(b, delimiter=";").writerows([titoli, *([cella(v) for v in r] for r in righe)])
    return b.getvalue().encode("utf-8-sig")


async def _esporta(nome: str, titolo: str, colonne: list[tuple[str, str]], righe: list[list[Any]], totali: list[list[Any]], larghezze: list[float],
                   dati: list[tuple[str, Any]]):  # fmt: skip
    if (request.args.get("formato") or "xlsx") == "csv":
        return allegato(_csv([c for c, _ in colonne], righe), "text/csv; charset=utf-8", f"{nome}.csv")
    return await rispondi(Documento(titolo=titolo, intestazione=intestazione(), dati=dati, orizzontale=True, foglio=titolo,
                                    tabelle=[Tabella(colonne, righe, totali=totali, larghezze=larghezze)]), nome)  # fmt: skip


@bp.get("/fatture/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta_fatture():
    """L'elenco con gli stessi filtri: `formato` xlsx, ods, pdf o csv. Le note di credito hanno importi negativi."""
    richiede_ente_nocobase()
    fatture = list((await db().scalars(select(Fattura).where(*_filtri()).order_by(Fattura.data, Fattura.numero).limit(MASSIMO_ESPORTAZIONE + 1))).all())
    if len(fatture) > MASSIMO_ESPORTAZIONE:
        raise non_valido(f"Più di {MASSIMO_ESPORTAZIONE} fatture: restringi i filtri")
    contratti = await _contratti_di(fatture)
    pagati: dict[str, Decimal] = {}
    for b in blocchi(f.id for f in fatture):
        for i, x in (await db().execute(select(PagamentoFattura.fattura_id, PagamentoFattura.importo).where(PagamentoFattura.fattura_id.in_(b)))).all():
            pagati[i] = pagati.get(i, Decimal(0)) + x

    def s(f: Fattura, v: Decimal | None) -> Decimal | None:
        return None if v is None else f.segno * v

    righe = [[f.data, f.numero, f.tipo_documento, f.fornitore, f.fornitore_piva, ", ".join(c["codice"] for c in contratti.get(f.id, [])), ", ".join(f.cig or []),
              s(f, f.imponibile), s(f, f.iva), s(f, f.totale), s(f, f.netto_a_pagare), STATI[f.stato], f.data_scadenza, pagati.get(f.id),
              "da confermare" if f.da_confermare else None] for f in fatture]  # fmt: skip
    colonne = [("Data", "data"), ("Numero", "testo"), ("Tipo", "testo"), ("Fornitore", "testo"), ("Partita IVA", "testo"), ("Contratto", "testo"), ("CIG", "testo"),
               ("Imponibile", "importo"), ("IVA", "importo"), ("Totale", "importo"), ("Netto da pagare", "importo"), ("Stato", "testo"), ("Scadenza", "data"),
               ("Pagato", "importo"), ("Nota", "testo")]  # fmt: skip
    totali = [["Totale", *[None] * 6, *[somma(r[i] for r in righe) for i in (7, 8, 9, 10)], None, None, somma(r[13] for r in righe), None]]
    return await _esporta("fatture", "Fatture", colonne, righe, totali, [11, 16, 7, 32, 14, 14, 13, 14, 13, 14, 14, 12, 11, 14, 14], [("Fatture", len(righe))])


# --------------------------------------------------------------------------- scadenzario e impostazioni

FASCE = (("scadute", "Scadute"), ("7", "Entro 7 giorni"), ("30", "Entro 30 giorni"), ("oltre", "Oltre 30 giorni"), ("senza", "Senza scadenza"))


def _fascia(f: Fattura, oggi: date) -> str:
    if f.data_scadenza is None:
        return "senza"
    giorni = (f.data_scadenza - oggi).days
    return "scadute" if giorni < 0 else "7" if giorni <= 7 else "30" if giorni <= 30 else "oltre"


async def _aperte() -> list[dict[str, Any]]:
    """Fatture da pagare: per ognuna quanto resta (netto meno pagamenti)."""
    q = select(Fattura).where(Fattura.ente_id == ente_id(), Fattura.eliminato_il.is_(None), Fattura.stato.not_in(("pagata", "rifiutata")), Fattura.segno > 0,
                              Fattura.da_confermare.is_(False))  # fmt: skip
    if contratto := request.args.get("contratto_id"):
        q = q.where(Fattura.id.in_(select(QuotaFattura.fattura_id).where(QuotaFattura.contratto_id == int(contratto) if contratto.isdigit() else False)))
    fatture = list((await db().scalars(q.order_by(Fattura.data_scadenza.is_(None), Fattura.data_scadenza, Fattura.numero).limit(MASSIMO_ESPORTAZIONE))).all())
    contratti = await _contratti_di(fatture)
    pagati: dict[str, Decimal] = {}
    for b in blocchi(f.id for f in fatture):
        for i, x in (await db().execute(select(PagamentoFattura.fattura_id, PagamentoFattura.importo).where(PagamentoFattura.fattura_id.in_(b)))).all():
            pagati[i] = pagati.get(i, Decimal(0)) + x
    oggi = date.today()
    return [{"f": f, "contratti": contratti.get(f.id, []), "fascia": _fascia(f, oggi), "giorni": (f.data_scadenza - oggi).days if f.data_scadenza else None,
             "resta": None if f.netto_a_pagare is None else f.netto_a_pagare - pagati.get(f.id, Decimal(0))} for f in fatture]  # fmt: skip


@bp.get("/fatture/scadenzario")
@richiede_voce(SCHEDA, "mostra")
async def scadenzario():
    richiede_ente_nocobase()
    aperte = await _aperte()
    return {
        "fasce": [{"codice": k, "nome": n, "fatture": sum(x["fascia"] == k for x in aperte), "importo": testo(somma(x["resta"] for x in aperte if x["fascia"] == k))}
                  for k, n in FASCE],
        "fatture": [{**_breve(x["f"]), "contratti": x["contratti"], "fascia": x["fascia"], "giorni": x["giorni"], "resta": testo(x["resta"]),
                     "scadenza_fonte": (x["f"].dati or {}).get("scadenza_fonte")} for x in aperte[:500]],
        "totale": len(aperte),
    }  # fmt: skip


@bp.get("/fatture/scadenzario/esporta")
@richiede_voce(SCHEDA, "usa")
async def esporta_scadenzario():
    richiede_ente_nocobase()
    nomi = dict(FASCE)
    righe = [[x["f"].data_scadenza, x["giorni"], nomi[x["fascia"]], x["f"].fornitore, x["f"].numero, x["f"].data, ", ".join(c["codice"] for c in x["contratti"]),
              STATI[x["f"].stato], x["resta"]] for x in await _aperte()]  # fmt: skip
    colonne = [("Scadenza", "data"), ("Giorni", "intero"), ("Fascia", "testo"), ("Fornitore", "testo"), ("Numero", "testo"), ("Data", "data"), ("Contratto", "testo"),
               ("Stato", "testo"), ("Da pagare", "importo")]  # fmt: skip
    return await _esporta("scadenzario_fatture", "Scadenzario delle fatture", colonne, righe, [["Totale", *[None] * 7, somma(r[8] for r in righe)]],
                          [12, 9, 17, 36, 16, 12, 16, 13, 15], [("Situazione al", date.today())])  # fmt: skip


class ImpostazioniIn(_In):
    giorni_pagamento: int = Field(ge=1, le=365)
    tolleranza: Importo
    fine_mese: bool = True
    scadenza_dal_file: bool = False


def _vista_impostazioni(x: F.Impostazioni) -> dict[str, Any]:
    return {"giorni_pagamento": x.giorni_pagamento, "tolleranza": testo(x.tolleranza), "partita_iva": x.partita_iva,
            "fine_mese": x.fine_mese, "scadenza_dal_file": x.scadenza_dal_file}


@bp.get("/fatture/impostazioni")
@richiede_voce(SCHEDA, "mostra")
async def leggi_impostazioni():
    return _vista_impostazioni(await F.impostazioni_ente(db(), ente_id()))


@bp.put("/fatture/impostazioni")
@richiede_voce(SCHEDA, "usa")
async def scrivi_impostazioni():
    """Termine di pagamento e tolleranza delle quadrature: solo Amministrativi e Admin. La partita IVA dell'ente si scrive in
    Amministrazione → Organizzazione → Dati per gli atti (PUT /ente). Le scadenze delle fatture non pagate si
    ricalcolano, tranne quelle scritte a mano."""
    if Ruolo.ADMIN not in (utente().ruoli or []):
        gruppo = await db().get(Gruppo, utente().gruppo_id) if utente().gruppo_id else None
        if gruppo is None or gruppo.codice != "AMMINISTRATIVI":
            raise ErroreApi(HTTPStatus.FORBIDDEN, "I termini di pagamento li cambiano solo Amministrativi e Admin")
    dati = corpo(ImpostazioniIn)
    if dati.tolleranza is None or not 0 <= dati.tolleranza <= 1000:
        raise non_valido("La tolleranza va da 0 a 1.000 euro")
    r = await db().get(ImpostazioniFatture, ente_id())
    if r is None:
        r = ImpostazioniFatture(ente_id=ente_id())
        db().add(r)
    r.giorni_pagamento, r.tolleranza, r.aggiornato_da = dati.giorni_pagamento, dati.tolleranza, utente().username
    r.fine_mese, r.scadenza_dal_file = dati.fine_mese, dati.scadenza_dal_file
    await db().flush()
    nuove = await F.impostazioni_ente(db(), ente_id())
    pagati = dict((await db().execute(select(PagamentoFattura.fattura_id, func.sum(PagamentoFattura.importo)).join(Fattura, Fattura.id == PagamentoFattura.fattura_id)
                                      .where(Fattura.ente_id == ente_id()).group_by(PagamentoFattura.fattura_id))).all())  # fmt: skip
    for f in (await db().scalars(select(Fattura).where(Fattura.ente_id == ente_id(), Fattura.eliminato_il.is_(None), Fattura.stato.not_in(("pagata", "rifiutata"))))).all():
        F.calcola_scadenza(f, pagati.get(f.id) or Decimal(0), nuove)
    audit(db(), utente(), "fatture_impostazioni", ente_id(), "MODIFICATE", _vista_impostazioni(nuove))
    await db().commit()
    return _vista_impostazioni(nuove)


# --------------------------------------------------------------------------- caricamento e inserimento


@bp.post("/fatture/carica")
@richiede_voce(SCHEDA, "usa")
async def carica_fatture():
    """Uno o più file nel campo `file` (XML, .p7m, zip, PDF); `contratto_id` facoltativo, per le fatture senza un CIG riconosciuto.
    Un esito per documento; i file che non si leggono non fermano gli altri."""
    richiede_ente_nocobase()
    file = [f for f in request.files.getlist("file") if f and f.filename]
    if not file:
        raise non_valido("Nessun file nel campo 'file'")
    if len(file) > 100:
        raise non_valido("Al massimo 100 file per volta: per di più usa uno zip")
    contratto_id = request.form.get("contratto_id")
    if contratto_id and (not contratto_id.isdigit() or int(contratto_id) not in await dati_contratti(db_nocobase(), [int(contratto_id)])):
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    limite = impostazioni().upload_max_mb * 1024 * 1024
    letti, metadati = [], {}
    for f in file:
        contenuto = f.read(limite + 1)
        letti.append((f.filename, contenuto))
        if b"IdentificativoSdI" in contenuto[:20_000]:  # metadati caricati insieme alle fatture
            try:
                metadati.update(FP.leggi_file(contenuto, f.filename).metadati)
            except FP.FatturaNonLeggibile:
                pass
    esiti = []
    for nome, contenuto in letti:
        if len(contenuto) > limite:
            esiti.append(F.Esito(nome, F.SCARTATA, f"File troppo grande: il massimo è {impostazioni().upload_max_mb} MB"))
            continue
        esiti += await F.registra(db(), ente_id(), contenuto, nome, "file", utente().username, sessione_dati=db_nocobase(), archivio_dir=impostazioni().archivio_dir,
                                  llm=risorse().llm, contratto_id=int(contratto_id) if contratto_id else None, massimo=limite * 5,
                                  identificativo_sdi=metadati.get(FP.radice_nome(nome)))  # fmt: skip
        # un file per volta: se uno dei prossimi va storto i precedenti restano, e il modello di IA non tiene aperta la transazione
        await db().commit()
    for e in esiti:
        if e.esito in (F.NUOVA, F.AGGIORNATA):
            audit(db(), utente(), "fattura", e.fattura_id, "CARICATA" if e.esito == F.NUOVA else "AGGIORNATA_DA_FILE", {"file": e.file[:200], "numero": e.numero})
    await db().commit()
    contratti = await dati_contratti(db_nocobase(), {c for e in esiti for c in e.contratti})
    return {"esiti": [{**e.__dict__, "contratti": [{"id": c, "codice": contratti[c]["codice"]} for c in e.contratti if c in contratti]} for e in esiti],
            "conteggi": Counter(e.esito for e in esiti)}  # fmt: skip


class DatiIn(_In):
    """I dati essenziali, scritti a mano o confermati accanto al PDF."""

    tipo_documento: str | None = Field(None, pattern=r"^TD\d{2}$")
    numero: str = Field(min_length=1, max_length=60)
    data: date
    fornitore: str = Field(min_length=1, max_length=255)
    fornitore_piva: str | None = Field(None, max_length=28)
    fornitore_cf: str | None = Field(None, max_length=16)
    causale: str | None = Field(None, max_length=5000)
    cig: list[str] = Field(default_factory=list, max_length=50)
    cup: list[str] = Field(default_factory=list, max_length=50)
    imponibile: Importo
    iva: Importo
    totale: Importo
    ritenuta: Importo = None
    cassa: Importo = None
    bollo: Importo = None
    split_payment: bool | None = None
    data_scadenza: date | None = None


def _controlla(dati: DatiIn, conferma_differenze: bool) -> None:
    for nome, v in (("imponibile", dati.imponibile), ("IVA", dati.iva), ("totale", dati.totale)):
        if v is None:
            raise non_valido(f"Manca l'importo: {nome}")
        if v < 0:
            raise non_valido(f"L'importo {nome} si scrive positivo: per una nota di credito scegli il tipo TD04")
    piva = (dati.fornitore_piva or "").upper().replace(" ", "").removeprefix("IT")
    if piva.isdigit() and not piva_valida(piva):
        raise non_valido("La partita IVA del fornitore non è valida: controlla le cifre")
    dati.fornitore_piva = piva or None
    dati.cig, dati.cup = ([x for c in elenco if (x := normalizza(c))] for elenco in (dati.cig, dati.cup))
    for c in dati.cig:
        if not cig_valido(c) and not conferma_differenze:
            raise ErroreApi(HTTPStatus.CONFLICT, {"messaggio": f"CIG {c}: {messaggio_cig(c)}", "conferma": True})
    for c in dati.cup:
        if not cup_valido(c):
            raise non_valido(f"CUP {c}: una lettera, due cifre, una lettera e undici cifre")
    if dati.iva and dati.split_payment is None:
        raise non_valido("Indica se l'IVA è in scissione dei pagamenti")
    scarto = dati.totale - dati.imponibile - dati.iva
    if abs(scarto) > Decimal("0.01") and abs(scarto - (dati.bollo or 0)) > Decimal("0.01") and not conferma_differenze:
        raise ErroreApi(HTTPStatus.CONFLICT, {"messaggio": f"Imponibile più IVA fa {euro(dati.imponibile + dati.iva)}, il totale è {euro(dati.totale)}",
                                              "conferma": True})  # fmt: skip


async def _applica_dati(f: Fattura, dati: DatiIn) -> None:
    f.tipo_documento, f.segno = dati.tipo_documento or "TD01", -1 if dati.tipo_documento == FP.NOTA_CREDITO else 1
    for k in ("numero", "data", "fornitore", "fornitore_piva", "fornitore_cf", "cig", "cup", "imponibile", "iva", "totale", "ritenuta", "cassa", "bollo", "split_payment"):
        setattr(f, k, getattr(dati, k))
    f.causale = FP.senza_iban(dati.causale)
    f.netto_a_pagare = F.netto_a_pagare(dati.imponibile, dati.iva, dati.split_payment, dati.ritenuta)
    nuova = F.chiave(f.fornitore_piva, f.fornitore_cf, f.fornitore, f.numero, f.data, f.segno, f.id)
    if nuova != f.chiave:
        altra = (await db().scalars(select(Fattura).where(Fattura.ente_id == ente_id(), Fattura.chiave == nuova, Fattura.id != f.id))).first()
        if altra is not None:
            raise ErroreApi(HTTPStatus.CONFLICT, {"messaggio": f"C'è già la fattura {altra.numero} di {altra.fornitore} con la stessa data: questa è un doppione",
                                                  "fattura_id": altra.id})  # fmt: skip
        f.chiave = nuova
    letta = FP.FatturaLetta(**{k: getattr(f, k) for k in ("numero", "tipo_documento", "segno", "data", "cig", "cup", "imponibile", "iva", "totale", "ritenuta", "bollo",
                                                         "split_payment", "netto_a_pagare")})  # fmt: skip
    f.dati = {**(f.dati or {}), "controlli": CF.controlli_documento(letta)}
    if dati.data_scadenza:
        f.data_scadenza = dati.data_scadenza
        f.dati = {**f.dati, "scadenza_fonte": "utente"}
    f.da_confermare = False


@bp.post("/fatture")
@richiede_voce(SCHEDA, "usa")
async def nuova_fattura():
    """Fattura scritta a mano (es. un documento che non è elettronico). `conferma_differenze` = accetta un totale che non torna."""
    richiede_ente_nocobase()
    grezzi = request.get_json(silent=True) or {}
    dati = corpo(DatiIn)
    _controlla(dati, grezzi.get("conferma_differenze") is True)
    f = Fattura(id=str(uuid.uuid4()), ente_id=ente_id(), origine="manuale", chiave="?", stato="ricevuta", dati={}, creato_da=utente().username)
    await _applica_dati(f, dati)
    db().add(f)
    await db().flush()
    await F.abbina(db(), db_nocobase(), f, grezzi.get("contratto_id") if isinstance(grezzi.get("contratto_id"), int) else None, utente().username)
    await F.rivedi(db(), db_nocobase(), f)
    audit(db(), utente(), "fattura", f.id, "CREATA", {"numero": f.numero, "fornitore": f.fornitore})
    await db().commit()
    return await _scheda(f), HTTPStatus.CREATED


# --------------------------------------------------------------------------- scheda della fattura


async def _fattura(fattura_id: str) -> Fattura:
    richiede_ente_nocobase()
    f = await db().get(Fattura, fattura_id)
    if f is None or f.ente_id != ente_id() or f.eliminato_il is not None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Fattura non trovata")
    return f


async def _scheda(f: Fattura, controlli: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    await db().refresh(f)
    righe = (await db().scalars(select(RigaFattura).where(RigaFattura.fattura_id == f.id).order_by(RigaFattura.id))).all()
    quote = await F.quote_di(db(), f.id)
    pagamenti = await F.pagamenti_di(db(), f.id)
    dati = f.dati or {}
    contratti = await dati_contratti(db_nocobase(), {*(q.contratto_id for q in quote), *dati.get("contratti_possibili", [])})
    certificati = await F.certificati_di(db(), ente_id(), {q.contratto_id for q in quote})
    ordini = {o.id: o for o in (await db().scalars(select(OrdineLavoro).where(OrdineLavoro.id.in_([q.ordine_id for q in quote if q.ordine_id])))).all()}
    voci = list(f.avvisi or []) if controlli is None else controlli
    if scadenza := CF.controllo_scadenza(f.data_scadenza, f.stato, date.today(), f.segno):
        voci = [*voci, scadenza]
    pagato = somma(p.importo for p in pagamenti)
    return {
        **_breve(f), "causale": f.causale, "fornitore_cf": f.fornitore_cf, "cassa": testo(f.cassa), "ritenuta": testo(f.ritenuta), "bollo": testo(f.bollo),
        "split_payment": f.split_payment, "riepiloghi": f.riepiloghi or [], "note": f.note, "data_ricezione": f.data_ricezione,
        "identificativo_sdi": f.identificativo_sdi, "riferimento_esterno": f.riferimento_esterno, "nome_file": f.nome_file, "creato_da": f.creato_da,
        "ha_originale": f.percorso is not None, "stato_nome": STATI[f.stato], "stati": STATI, "cause_rifiuto": CF.CAUSE_RIFIUTO,
        "dati": {k: v for k, v in dati.items() if k not in ("controlli", "contratti_possibili", "cig_per_riga")},
        "righe": [{"numero": r.numero, "descrizione": r.descrizione, "quantita": testo(r.quantita), "um": r.um, "prezzo": testo(r.prezzo), "totale": testo(r.totale),
                   "aliquota": testo(r.aliquota), "natura": r.natura} for r in righe],
        "quote": [{"id": q.id, "contratto_id": q.contratto_id, "contratto": _nome_contratto(contratti.get(q.contratto_id), q.contratto_id), "ordine_id": q.ordine_id,
                   "ordine": f"OdL {ordini[q.ordine_id].numero:02d}" if q.ordine_id in ordini else None, "certificato_id": q.certificato_id,
                   "certificato": f"Certificato n. {certificati[q.certificato_id]['numero']}" if q.certificato_id in certificati else None,
                   "voce_quadro": q.voce_quadro, "imponibile": testo(q.imponibile), "iva": testo(q.iva), "proposta": q.proposta} for q in quote],
        "contratti_possibili": [{"id": i, "contratto": _nome_contratto(contratti[i], i)} for i in dati.get("contratti_possibili", []) if i in contratti],
        "pagamenti": [{"id": p.id, "data": p.data, "importo": testo(p.importo), "riferimento": p.riferimento, "origine": p.origine} for p in pagamenti],
        "pagato": testo(pagato), "resta": testo(f.netto_a_pagare - pagato) if f.netto_a_pagare is not None and f.segno > 0 else None, "controlli": voci,
    }  # fmt: skip


def _nome_contratto(c: dict[str, Any] | None, ident: int) -> str:
    return " – ".join(x for x in (c["codice"], c["titolo"]) if x) if c else f"Contratto n. {ident} (non più valido)"


@bp.get("/fatture/<fattura_id>")
@richiede_voce(SCHEDA, "mostra")
async def leggi_fattura(fattura_id: str):
    """La scheda completa, con i controlli rifatti sui dati di adesso (il contratto o il certificato possono essere cambiati)."""
    f = await _fattura(fattura_id)
    controlli = await F.rivedi(db(), db_nocobase(), f)
    await db().commit()
    return await _scheda(f, controlli)


@bp.put("/fatture/<fattura_id>")
@richiede_voce(SCHEDA, "usa")
async def modifica_fattura(fattura_id: str):
    """Conferma o correzione dei dati di un PDF o di una fattura scritta a mano. Di una fattura elettronica si cambiano solo
    note, data di ricezione e scadenza: gli altri dati sono quelli del file."""
    f = await _fattura(fattura_id)
    grezzi = request.get_json(silent=True) or {}
    if f.origine in ("pdf", "manuale") and "numero" in grezzi:
        dati = corpo(DatiIn)
        _controlla(dati, grezzi.get("conferma_differenze") is True)
        prima = f.da_confermare
        await _applica_dati(f, dati)
        quote = await F.quote_di(db(), f.id)
        if not quote:
            await F.abbina(db(), db_nocobase(), f, None, utente().username)
        elif len(quote) == 1:  # la quota segue l'imponibile confermato
            quote[0].imponibile, quote[0].iva = f.imponibile, f.iva
        azione = "CONFERMATA" if prima else "MODIFICATA"
    else:
        azione = "MODIFICATA"
        try:
            for campo in ("data_ricezione", "data_scadenza"):
                if campo in grezzi:
                    setattr(f, campo, date.fromisoformat(grezzi[campo]) if grezzi[campo] else None)
        except (TypeError, ValueError) as e:
            raise non_valido("Data non valida") from e
        if "data_scadenza" in grezzi:
            f.dati = {**(f.dati or {}), "scadenza_fonte": "utente" if grezzi["data_scadenza"] else None}
    if "note" in grezzi:
        f.note = str(grezzi["note"] or "").strip()[:5000] or None
    controlli = await F.rivedi(db(), db_nocobase(), f)
    audit(db(), utente(), "fattura", f.id, azione, {"numero": f.numero})
    await db().commit()
    return await _scheda(f, controlli)


@bp.delete("/fatture/<fattura_id>")
@richiede_voce(SCHEDA, "usa")
async def elimina_fattura(fattura_id: str):
    """La toglie dagli elenchi e dai conti; il file resta nell'archivio e la stessa fattura si può ricaricare."""
    f = await _fattura(fattura_id)
    f.eliminato_il = datetime.now().replace(microsecond=0)
    f.chiave = f"{f.chiave[:150]}|{f.id}"
    await db().execute(delete(QuotaFattura).where(QuotaFattura.fattura_id == f.id))
    audit(db(), utente(), "fattura", f.id, "ELIMINATA", {"numero": f.numero, "fornitore": f.fornitore})
    await db().commit()
    return nessun_contenuto()


class StatoIn(_In):
    stato: str
    motivo: str | None = Field(None, max_length=2000)
    causa: str | None = None  # per il rifiuto: una di CAUSE_RIFIUTO


@bp.post("/fatture/<fattura_id>/stato")
@richiede_voce(SCHEDA, "usa")
async def cambia_stato(fattura_id: str):
    f = await _fattura(fattura_id)
    dati = corpo(StatoIn)
    if dati.stato not in STATI_FATTURA:
        raise non_valido(f"Stato non previsto: {', '.join(STATI_FATTURA)}")
    if f.da_confermare and dati.stato not in ("ricevuta", "contestata", "rifiutata"):
        raise ErroreApi(HTTPStatus.CONFLICT, "Prima conferma i dati letti dal PDF")
    if dati.stato == "rifiutata" and dati.causa not in CF.CAUSE_RIFIUTO:
        raise non_valido("Per il rifiuto serve una delle cause ammesse (D.M. 132/2020). Per un importo sbagliato si contesta e si chiede una nota di credito")
    if dati.stato == "contestata" and not dati.motivo:
        raise non_valido("Scrivi il motivo della contestazione")
    motivo = "; ".join(x for x in (CF.CAUSE_RIFIUTO.get(dati.causa or "") if dati.stato == "rifiutata" else None, dati.motivo) if x) or None
    prima, f.stato = f.stato, dati.stato
    storia = [*(f.dati or {}).get("storia_stati", []), {"da": prima, "a": dati.stato, "il": datetime.now().isoformat(timespec="minutes"), "utente": utente().username,
                                                       "motivo": motivo}]  # fmt: skip
    f.dati = {**(f.dati or {}), "storia_stati": storia[-50:], "motivo_stato": motivo}
    controlli = await F.rivedi(db(), db_nocobase(), f)
    f.stato = dati.stato  # la scelta dell'utente vale più dello stato calcolato dai pagamenti
    audit(db(), utente(), "fattura", f.id, "STATO", {"da": prima, "a": dati.stato})
    await db().commit()
    return await _scheda(f, controlli)


# --------------------------------------------------------------------------- quote


class QuotaIn(_In):
    contratto_id: int
    ordine_id: str | None = None
    certificato_id: str | None = None
    voce_quadro: str | None = Field(None, max_length=20)
    imponibile: Importo


class QuoteIn(_In):
    quote: list[QuotaIn] = Field(max_length=200)


@bp.get("/fatture/contratto/<int:contratto_id>/scelte")
@richiede_voce(SCHEDA, "mostra")
async def scelte_del_contratto(contratto_id: int):
    """Ciò a cui si può collegare una quota: OdL, certificati emessi e voci del quadro vigente."""
    richiede_ente_nocobase()
    c = (await dati_contratti(db_nocobase(), [contratto_id])).get(contratto_id)
    if c is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
    ordini = (await db().scalars(select(OrdineLavoro).where(OrdineLavoro.ente_id == ente_id(), OrdineLavoro.contratto_id == contratto_id,
                                                            OrdineLavoro.stato != "annullato").order_by(OrdineLavoro.numero))).all()  # fmt: skip
    certificati = (await F.certificati_di(db(), ente_id(), [contratto_id])).values()
    vigente = next((q for q in reversed((await quadri_di(db(), ente_id(), [contratto_id])).get(contratto_id, [])) if q["vigente"]), None)
    return {"contratto": _nome_contratto(c, contratto_id), "ordini": [{"id": o.id, "nome": f"OdL {o.numero:02d}" + (f" – {o.oggetto[:80]}" if o.oggetto else "")} for o in ordini],
            "certificati": [{"id": x["id"], "ordine_id": x["ordine_id"], "nome": f"Certificato n. {x['numero']} – {euro(x['importo'])} €", "importo": testo(x["importo"])}
                            for x in certificati],
            "voci": [{"codice": v["codice"], "nome": f"{v['codice']} – {v['descrizione']}"} for v in (vigente or {"voci": []})["voci"]]}  # fmt: skip


@bp.put("/fatture/<fattura_id>/quote")
@richiede_voce(SCHEDA, "usa")
async def scrivi_quote(fattura_id: str):
    """Sostituisce tutte le quote; quelle scritte dall'utente sono confermate. La somma non supera l'imponibile. IVA in proporzione,
    l'ultima quota prende i centesimi che restano."""
    f = await _fattura(fattura_id)
    dati = corpo(QuoteIn).quote
    if f.imponibile is None:
        raise ErroreApi(HTTPStatus.CONFLICT, "Prima conferma gli importi della fattura")
    contratti = await dati_contratti(db_nocobase(), {q.contratto_id for q in dati})
    certificati = await F.certificati_di(db(), ente_id(), contratti)
    ordini = {o.id: o.contratto_id for o in (await db().scalars(select(OrdineLavoro).where(
        OrdineLavoro.ente_id == ente_id(), OrdineLavoro.id.in_([q.ordine_id for q in dati if q.ordine_id])))).all()}  # fmt: skip
    for q in dati:
        if q.contratto_id not in contratti:
            raise ErroreApi(HTTPStatus.NOT_FOUND, "Contratto non trovato")
        if q.imponibile is None or q.imponibile <= 0:
            raise non_valido("Ogni quota ha un importo maggiore di zero")
        if q.ordine_id and ordini.get(q.ordine_id) != q.contratto_id:
            raise non_valido("L'ordine di lavoro non è di quel contratto")
        if q.certificato_id and (certificati.get(q.certificato_id) or {}).get("contratto_id") != q.contratto_id:
            raise non_valido("Il certificato non è di quel contratto, o non è emesso")
    totale = somma(q.imponibile for q in dati)
    if totale > f.imponibile:
        raise non_valido(f"Le quote fanno {euro(totale)}, più dell'imponibile ({euro(f.imponibile)})")
    await db().execute(delete(QuotaFattura).where(QuotaFattura.fattura_id == f.id))
    iva = [F.iva_della_quota(f, q.imponibile) for q in dati]
    if dati and totale == f.imponibile and f.iva is not None:
        iva[-1] = f.iva - somma(iva[:-1])
    for q, x in zip(dati, iva, strict=True):
        db().add(QuotaFattura(fattura_id=f.id, contratto_id=q.contratto_id, ordine_id=q.ordine_id or (certificati[q.certificato_id]["ordine_id"] if q.certificato_id else None),
                              certificato_id=q.certificato_id or None, voce_quadro=q.voce_quadro or None, imponibile=q.imponibile, iva=x, proposta=False,
                              creato_da=utente().username))  # fmt: skip
    f.dati = {k: v for k, v in (f.dati or {}).items() if k != "contratti_possibili"}
    controlli = await F.rivedi(db(), db_nocobase(), f)
    audit(db(), utente(), "fattura", f.id, "QUOTE", {"quote": [{"contratto_id": q.contratto_id, "imponibile": testo(q.imponibile)} for q in dati]})
    await db().commit()
    return await _scheda(f, controlli)


@bp.post("/fatture/<fattura_id>/abbina")
@richiede_voce(SCHEDA, "usa")
async def riabbina(fattura_id: str):
    """Cerca di nuovo il contratto dal CIG o dal CUP (es. dopo aver aggiunto il CIG al contratto): solo se non ha quote."""
    f = await _fattura(fattura_id)
    if await F.quote_di(db(), f.id):
        raise ErroreApi(HTTPStatus.CONFLICT, "La fattura è già collegata a un contratto")
    await F.abbina(db(), db_nocobase(), f, None, utente().username)
    controlli = await F.rivedi(db(), db_nocobase(), f)
    await db().commit()
    return await _scheda(f, controlli)


@bp.post("/fatture/abbina")
@richiede_voce(SCHEDA, "usa")
async def riabbina_tutte():
    """Lo stesso per tutte le fatture senza contratto."""
    richiede_ente_nocobase()
    q = select(Fattura).where(Fattura.ente_id == ente_id(), Fattura.eliminato_il.is_(None), Fattura.stato != "rifiutata",
                              Fattura.id.not_in(select(QuotaFattura.fattura_id))).limit(2000)  # fmt: skip
    fatture, abbinate = (await db().scalars(q)).all(), 0
    regole = await F.impostazioni_ente(db(), ente_id())
    for f in fatture:
        await F.abbina(db(), db_nocobase(), f, None, utente().username)
        if await F.quote_di(db(), f.id):
            abbinate += 1
            await F.rivedi(db(), db_nocobase(), f, regole)
    audit(db(), utente(), "fattura", ente_id(), "ABBINA_TUTTE", {"abbinate": abbinate})
    await db().commit()
    return {"esaminate": len(fatture), "abbinate": abbinate}


@bp.post("/fatture/<fattura_id>/conferma-abbinamento")
@richiede_voce(SCHEDA, "usa")
async def conferma_abbinamento(fattura_id: str):
    f = await _fattura(fattura_id)
    for q in await F.quote_di(db(), f.id):
        q.proposta = False
    controlli = await F.rivedi(db(), db_nocobase(), f)
    audit(db(), utente(), "fattura", f.id, "ABBINAMENTO_CONFERMATO")
    await db().commit()
    return await _scheda(f, controlli)


# --------------------------------------------------------------------------- pagamenti


class PagamentoIn(_In):
    data: date
    importo: Importo
    riferimento: str | None = Field(None, max_length=60)


@bp.post("/fatture/<fattura_id>/pagamenti")
@richiede_voce(SCHEDA, "usa")
async def aggiungi_pagamento(fattura_id: str):
    """Mandato di pagamento già emesso dalla ragioneria: AURA lo annota, non paga niente."""
    f = await _fattura(fattura_id)
    dati = corpo(PagamentoIn)
    if f.da_confermare:
        raise ErroreApi(HTTPStatus.CONFLICT, "Prima conferma i dati letti dal PDF")
    if dati.importo is None or dati.importo <= 0:
        raise non_valido("L'importo del pagamento deve essere maggiore di zero")
    if dati.riferimento and any(p.riferimento == dati.riferimento for p in await F.pagamenti_di(db(), f.id)):
        raise ErroreApi(HTTPStatus.CONFLICT, f"Il mandato {dati.riferimento} è già registrato per questa fattura")
    db().add(PagamentoFattura(fattura_id=f.id, data=dati.data, importo=dati.importo, riferimento=dati.riferimento or None, origine="manuale"))
    controlli = await F.rivedi(db(), db_nocobase(), f)
    audit(db(), utente(), "fattura", f.id, "PAGAMENTO", {"importo": testo(dati.importo), "riferimento": dati.riferimento})
    await db().commit()
    return await _scheda(f, controlli), HTTPStatus.CREATED


@bp.delete("/fatture/<fattura_id>/pagamenti/<pagamento_id>")
@richiede_voce(SCHEDA, "usa")
async def togli_pagamento(fattura_id: str, pagamento_id: str):
    f = await _fattura(fattura_id)
    p = await db().get(PagamentoFattura, pagamento_id)
    if p is None or p.fattura_id != f.id:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Pagamento non trovato")
    await db().delete(p)
    await db().flush()
    if f.stato == "pagata" and not await F.pagamenti_di(db(), f.id):
        f.stato = "liquidata"
    await F.rivedi(db(), db_nocobase(), f)
    audit(db(), utente(), "fattura", f.id, "PAGAMENTO_TOLTO", {"importo": testo(p.importo), "riferimento": p.riferimento})
    await db().commit()
    return nessun_contenuto()


# --------------------------------------------------------------------------- file


async def _file(percorso: str | None) -> bytes:
    if percorso is None:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "La fattura non ha questo file")
    try:
        return await asyncio.to_thread(archivio.leggi, impostazioni().archivio_dir, percorso)
    except archivio.FileNonInArchivio as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, "Il file non è più nell'archivio") from e


@bp.get("/fatture/<fattura_id>/originale")
@richiede_voce(SCHEDA, "usa")
async def originale(fattura_id: str):
    """Il file com'è arrivato (nei lotti contiene anche le altre fatture)."""
    f = await _fattura(fattura_id)
    mime = "application/pdf" if (f.percorso or "").endswith(".pdf") else "application/pkcs7-mime" if (f.percorso or "").endswith(".p7m") else "application/xml"
    return allegato(await _file(f.percorso), mime, F.nome_originale(f))


@bp.get("/fatture/<fattura_id>/pdf")
@richiede_voce(SCHEDA, "mostra")
async def pdf_della_fattura(fattura_id: str):
    """Il PDF caricato, o quello che il fornitore ha incorporato nell'XML, da vedere accanto ai dati."""
    f = await _fattura(fattura_id)
    return allegato(await _file(f.percorso_pdf or (f.percorso if (f.percorso or "").endswith(".pdf") else None)), "application/pdf", "fattura.pdf", in_linea=True)


@bp.get("/fatture/<fattura_id>/allegati/<int:indice>")
@richiede_voce(SCHEDA, "usa")
async def allegato_della_fattura(fattura_id: str, indice: int):
    f = await _fattura(fattura_id)
    try:
        xml, _ = await asyncio.to_thread(FP.sbusta, await _file(f.percorso))
        nome, contenuto = await asyncio.to_thread(FP.allegato, xml, (f.dati or {}).get("posizione", 1), indice)
    except FP.FatturaNonLeggibile as e:
        raise ErroreApi(HTTPStatus.NOT_FOUND, str(e)) from e
    nome = "".join(c if c.isascii() and (c.isalnum() or c in "._- ") else "_" for c in nome) or "allegato"
    return allegato(contenuto, "application/octet-stream", nome)


@bp.get("/fatture/<fattura_id>/riepilogo")
@richiede_voce(SCHEDA, "usa")
async def riepilogo(fattura_id: str):
    """La fattura leggibile, i controlli, le quote e i pagamenti in un documento (`formato` pdf, xlsx, ods)."""
    f = await _fattura(fattura_id)
    controlli = await F.rivedi(db(), db_nocobase(), f)
    x = await _scheda(f, controlli)
    await db().commit()
    n = lambda v: None if v is None else Decimal(v)  # noqa: E731
    tabelle = []
    if x["righe"]:
        tabelle.append(Tabella([("N.", "intero"), ("Descrizione", "testo"), ("Quantità", "quantita"), ("Prezzo", "quantita"), ("Totale", "importo"), ("IVA %", "percento")],
                               [[r["numero"], r["descrizione"], n(r["quantita"]), n(r["prezzo"]), n(r["totale"]), n(r["aliquota"])] for r in x["righe"]],
                               "Righe", larghezze=[7, 62, 13, 15, 15, 10]))  # fmt: skip
    tabelle += [Tabella([(k, t) for k, t in colonne], righe, titolo) for titolo, colonne, righe in (
        ("Riepilogo IVA", (("Aliquota %", "percento"), ("Natura o esigibilità", "testo"), ("Imponibile", "importo"), ("Imposta", "importo")),
         [[n(r["aliquota"]), r["natura"] or {"S": "Scissione dei pagamenti", "I": "Immediata", "D": "Differita"}.get(r["esigibilita"] or ""), n(r["imponibile"]), n(r["imposta"])]
          for r in x["riepiloghi"]]),
        ("Contratti", (("Contratto", "testo"), ("OdL o certificato", "testo"), ("Voce del quadro", "testo"), ("Imponibile", "importo"), ("IVA", "importo")),
         [[q["contratto"], ", ".join(t for t in (q["ordine"], q["certificato"]) if t), q["voce_quadro"], n(q["imponibile"]), n(q["iva"])] for q in x["quote"]]),
        ("Pagamenti", (("Data", "data"), ("Mandato", "testo"), ("Importo", "importo")), [[p["data"], p["riferimento"], n(p["importo"])] for p in x["pagamenti"]]),
        ("Controlli di AURA", (("Esito", "testo"), ("Controllo", "testo")), [[v["livello"].capitalize(), v["messaggio"]] for v in x["controlli"]]),
    ) if righe]  # fmt: skip
    importi = [("Imponibile", f.imponibile), ("IVA", f.iva), ("Totale", f.totale), ("Ritenuta d'acconto", f.ritenuta), ("Cassa", f.cassa), ("Netto da pagare", f.netto_a_pagare)]
    doc = Documento(
        titolo=f"{x['tipo'] or 'Fattura'} n. {f.numero or '–'}", intestazione=intestazione(), foglio="Fattura", bozza=f.da_confermare,
        dati=[("Data", f.data or "–"), ("Fornitore", f.fornitore or "–"), ("Partita IVA", f.fornitore_piva or "–"), ("CIG", ", ".join(f.cig or []) or "–"),
              ("CUP", ", ".join(f.cup or []) or "–"), ("Causale", f.causale or "–"), *((k, f"{euro(v)} €") for k, v in importi if v is not None),
              ("Scadenza", f.data_scadenza or "–"), ("Stato", STATI[f.stato])],
        tabelle=tabelle, note=["Riepilogo prodotto da AURA per la lettura: il documento che vale è il file originale della fattura elettronica."])  # fmt: skip
    return await rispondi(doc, "fattura_" + "".join(c if c.isascii() and c.isalnum() else "_" for c in f.numero or "senza_numero"))


from routers import contabilita_quadro  # noqa: E402,F401 - rotte del quadro economico sullo stesso blueprint
