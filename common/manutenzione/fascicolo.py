"""Fascicolo di una sede per un controllo (funzione 6, 23/12/2026): titoli, impianti, ultime verifiche, scadenze e
documenti presi in modo generico da tutti i registri (REGISTRI, comprese le tabelle figlie), con le righe senza
documento, e un archivio ZIP con l'indice in Excel, il riepilogo da stampare e i file per materia.

Le funzioni sono di sola lettura; quali tabelle si possono vedere lo decide chi chiama (`schede`)."""

from __future__ import annotations

import io
import os
import zipfile
from collections.abc import Iterable
from datetime import date, datetime
from typing import IO, Any

from sqlalchemy import Date, select

from common.manutenzione import archivio
from common.manutenzione import documenti as D
from common.manutenzione import stato as S
from common.manutenzione.base import MATERIE, PREAVVISO_GIORNI, Tabella, esito_scadenza
from common.dati_ente.modelli import Padiglione, Sede

# Ente che controlla -> materie proposte (l'utente le può cambiare). INAIL e azienda sanitaria come indicato dall'utente (23/12/2026), le altre sono ipotesi.
ENTI: dict[str, tuple[str, tuple[str, ...]]] = {
    "inail": ("INAIL", ("inail", "ped", "impianti_terra")),
    "vigilanza": ("Azienda sanitaria – verifica degli impianti e vigilanza", ("ascensori", "impianti_terra", "scariche_atm", "ped", "locali_medici", "acqua", "sanitaria")),
    # i Vigili del fuoco controllano solo la prevenzione incendi: pratiche e documenti sono in Prev. incendi
    "arpae": ("Agenzia per l'ambiente", ("aua", "scarichi", "fgas", "energia")),
    "regione": ("Regione – catasto degli impianti termici (CRITER)", ("criter", "fgas")),
    "comune": ("Comune", ("ascensori", "scarichi", "aua", "sanitaria")),
    "dogane": ("Agenzia delle dogane", ("energia",)),
}  # fmt: skip
# tabelle le cui righe non chiedono un documento (sta nel registro dell'impianto)
SENZA_DOCUMENTI = frozenset({"mt_nuovi_impianti", "mt_adempimenti"})
MAX_FILE_MB = 500  # dimensione massima dei file nello ZIP (AURA_FASCICOLO_MAX_MB)
ESITI = {"scaduta": "scaduta", "in_scadenza": f"entro {PREAVVISO_GIORNI} giorni", "ok": "a posto", "senza_data": "senza data", "chiusa": "chiusa"}


def max_byte() -> int:
    try:
        return max(1, int(os.environ.get("AURA_FASCICOLO_MAX_MB") or MAX_FILE_MB)) * 1024 * 1024
    except ValueError:
        return MAX_FILE_MB * 1024 * 1024


def tabelle(schede: Iterable[str] | None = None) -> list[Tabella]:
    ammesse = None if schede is None else set(schede)
    return [t for t in S.registri().values() if ammesse is None or t.scheda in ammesse]


def _data_riga(t: Tabella, r: Any) -> date | None:
    """Data dell'evento di una riga figlia (verifica, controllo): la colonna d'ordine se è una data, o la prima data."""
    colonne = t.modello.__table__.columns
    c = colonne.get(t.ordine)
    if c is None or not isinstance(c.type, Date):
        c = next((x for x in colonne if isinstance(x.type, Date) and x.name != t.scadenza and not (x.info or {}).get("sistema")), None)
    return getattr(r, c.name) if c is not None else None


async def _righe(sessione, t: Tabella, sede_id: int, note: dict[str, list[Any]]) -> list[Any]:
    """Righe valide della tabella nella sede: dalla sua colonna `sede_id` o dalle righe già lette del registro padre."""
    m = t.modello
    q = select(m).where(D.valido(m)).order_by(m.id)
    if "sede_id" in m.__table__.columns:
        return list((await sessione.scalars(q.where(m.sede_id == sede_id))).all())
    p = D.padre(t)
    if p is None:
        return []
    ids = [r.id for r in note.get(p[1], [])]
    uscita: list[Any] = []
    for i in range(0, len(ids), 500):
        uscita += (await sessione.scalars(q.where(getattr(m, p[0]).in_(ids[i:i + 500])))).all()
    return uscita


async def raccogli(sessione, sede_id: int, materie: Iterable[str] | None = None, schede: Iterable[str] | None = None,
                   oggi: date | None = None, padiglione_id: int | None = None) -> dict[str, Any]:  # fmt: skip
    """Tutto ciò che i registri sanno della sede, per materia. Serve al riepilogo a video e allo ZIP. Con [padiglione_id]: le
    righe del padiglione e quelle che valgono per tutta la sede (senza padiglione)."""
    oggi = oggi or date.today()
    scelte = set(materie) if materie else None
    visibili = tabelle(schede)
    # i padri prima dei figli: le righe figlie si trovano da quelle del padre (anche se la materia non è fra le scelte)
    note: dict[str, list[Any]] = {}
    da_fare = list(S.registri().values())
    while da_fare:
        rimaste = []
        for t in da_fare:
            p = None if "sede_id" in t.modello.__table__.columns else D.padre(t)
            if p is not None and p[1] not in note and any(x.nome == p[1] for x in da_fare):
                rimaste.append(t)
                continue
            note[t.nome] = await _righe(sessione, t, sede_id, note)
        if len(rimaste) == len(da_fare):  # riferimenti in cerchio: non succede, ma niente giri infiniti
            break
        da_fare = rimaste
    vere = {t.nome: note.get(t.nome, []) for t in visibili}
    doc = await D.delle_righe(sessione, {n: [r.id for r in rr] for n, rr in vere.items() if rr})
    padiglioni = {p.id: (f"{p.codice} – {p.nome}" if p.nome else p.codice)
                  for p in (await sessione.scalars(select(Padiglione).where(Padiglione.sede_id == sede_id))).all()}  # fmt: skip
    voci: list[dict[str, Any]] = []
    for t in visibili:
        p = D.padre(t)
        madre = {r.id: r for r in note.get(p[1], [])} if p else {}
        for r in vere[t.nome]:
            origine = madre.get(getattr(r, p[0])) if p else None
            if padiglione_id and (getattr(r, "padiglione_id", None) or getattr(origine, "padiglione_id", None)) not in (None, padiglione_id):
                continue
            materia = D.materia(t, r)
            if scelte is not None and materia not in scelte:
                continue
            chiusa = S.chiusa(t, r)
            scadenza = getattr(r, t.scadenza) if t.scadenza else None
            esito = "chiusa" if chiusa else esito_scadenza(scadenza, oggi) if t.scadenza else None
            file = []
            for d in doc.get((t.nome, r.id), []):
                c_e, byte, motivo = archivio.presente(d.percorso)
                file.append({"id": d.id, "nome": d.nome, "tipo": d.tipo, "data": d.data, "scadenza": d.scadenza, "percorso": d.percorso,
                             "presente": c_e, "byte": byte, "motivo": motivo})  # fmt: skip
            voci.append({
                "materia": materia, "tabella": t.nome, "registro": t.titolo, "scheda": t.scheda, "id": r.id,
                "etichetta": t.etichetta(r) or f"{t.titolo} {r.id}",
                "di": S.registri()[p[1]].etichetta(origine) or None if p and origine is not None else None,
                "padiglione": padiglioni.get(getattr(r, "padiglione_id", None) or getattr(origine, "padiglione_id", None)),
                "stato": getattr(r, "stato", None), "chiusa": chiusa, "scadenza": scadenza, "esito": esito,
                "data": _data_riga(t, r) if p else None, "figlia": bool(p) and "sede_id" not in t.modello.__table__.columns,
                "padre": (p[1], getattr(r, p[0])) if p else None, "documenti": file,
                "senza_documento": not chiusa and (bool(r.doc_mancanti) if t.attesi else not file and t.nome not in SENZA_DOCUMENTI),
                "mancano": getattr(r, "doc_mancanti", None), "riga": r,
            })  # fmt: skip
    ultime: dict[tuple[str, int], tuple[date, str]] = {}
    for v in voci:
        if v["figlia"] and v["data"] and v["padre"]:
            if v["padre"] not in ultime or v["data"] > ultime[v["padre"]][0]:
                ultime[v["padre"]] = (v["data"], v["etichetta"])
    for v in voci:
        u = ultime.get((v["tabella"], v["id"]))
        v["ultima"] = {"data": u[0], "etichetta": u[1]} if u else None
    ordine = list(MATERIE)
    posto = {t.nome: i for i, t in enumerate(visibili)}
    voci.sort(key=lambda v: (ordine.index(v["materia"]) if v["materia"] in ordine else 99, posto[v["tabella"]], v["chiusa"], str(v["scadenza"] or "9999"), v["id"]))
    return {"voci": voci, "oggi": oggi}


def _iso(v: Any) -> Any:
    return v.isoformat() if isinstance(v, date) else v


def _conti(voci: list[dict[str, Any]]) -> dict[str, Any]:
    st = S.Stato()
    for v in voci:
        if v["figlia"]:  # la scadenza di una riga figlia è già quella del suo impianto
            continue
        if v["esito"] in ("scaduta", "in_scadenza", "ok", "senza_data"):
            e = v["esito"]
            st.aggiungi(e == "scaduta", e == "in_scadenza", e == "ok", e == "senza_data", False, v["scadenza"])
    file = {d["percorso"]: d for v in voci for d in v["documenti"]}.values()
    return {**st.json(), "righe": len(voci), "documenti": len(file), "senza_documento": sum(v["senza_documento"] for v in voci),
            "mancanti": sum(not d["presente"] for d in file), "byte": sum(d["byte"] for d in file)}  # fmt: skip


def riepilogo(r: dict[str, Any]) -> dict[str, Any]:
    """Il riepilogo per la pagina: materie con le voci e i conteggi."""
    materie: dict[str, list[dict[str, Any]]] = {}
    for v in r["voci"]:
        materie.setdefault(v["materia"], []).append(v)
    campi = ("tabella", "registro", "scheda", "id", "etichetta", "di", "padiglione", "stato", "chiusa", "scadenza", "esito", "data",
             "figlia", "senza_documento", "mancano")  # fmt: skip
    totale = _conti(r["voci"])
    return {
        **totale, "max_byte": max_byte(), "troppo_grande": totale["byte"] > max_byte(),
        "materie": [{
            "materia": k, "etichetta": MATERIE.get(k, k), **_conti(vv),
            "voci": [{**{c: _iso(v[c]) for c in campi},
                      "ultima": v["ultima"] and {"data": _iso(v["ultima"]["data"]), "etichetta": v["ultima"]["etichetta"]},
                      "documenti": [{c: _iso(d[c]) for c in ("id", "nome", "tipo", "data", "scadenza", "presente", "motivo", "byte")}
                                    for d in v["documenti"]]} for v in vv],
        } for k, vv in materie.items()],
    }  # fmt: skip


# ----------------------------------------------------------------------------------------------------------------- ZIP

def _posti(voci: list[dict[str, Any]]) -> dict[str, str]:
    """percorso salvato -> nome nello ZIP (`<Materia>/<Registro>/<file>`), senza doppioni; un file una volta sola."""
    posti: dict[str, str] = {}
    usati: set[str] = set()
    for v in voci:
        for d in v["documenti"]:
            if not d["presente"] or d["percorso"] in posti:
                continue
            cartella = f"{archivio.pulisci(MATERIE.get(v['materia'], v['materia']))}/{archivio.pulisci(v['registro'], 40)}"
            nome = archivio.pulisci(d["nome"], 150) or f"documento {d['id']}"
            punto = nome.rfind(".")
            stelo, est = (nome[:punto], nome[punto:]) if punto > 0 else (nome, "")
            n, candidato = 1, f"{cartella}/{nome}"
            while candidato.lower() in usati:
                n += 1
                candidato = f"{cartella}/{stelo}_{n}{est}"
            usati.add(candidato.lower())
            posti[d["percorso"]] = candidato
    return posti


def _g(v: date | None) -> str:
    return f"{v:%d/%m/%Y}" if v else ""


def indice_xlsx(titolo: str, r: dict[str, Any], posti: dict[str, str]) -> bytes:
    """Indice (una riga per documento, o per riga senza documento) e un foglio per registro con tutte le colonne."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    from common.patrimonio import tabelle as T

    wb = Workbook()
    ws = wb.active
    ws.title = "Indice"
    evidenza = PatternFill("solid", fgColor="FFF2CC")
    ws.append([titolo])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    testata = ["Materia", "Registro", "Voce", "Riferita a", "Padiglione", "Stato", "Data", "Scadenza", "Esito", "Documento", "Tipo",
               "Data del documento", "Scadenza del documento", "File nel fascicolo"]  # fmt: skip
    ws.append(testata)

    def sicuro(v: Any) -> Any:  # niente formule da testi scritti dagli utenti
        return "'" + v if isinstance(v, str) and v.startswith("=") else v

    def riga(foglio, valori: list[Any], evidenzia: bool = False) -> None:
        foglio.append([sicuro(v) for v in valori])
        for c in foglio[foglio.max_row]:
            if isinstance(c.value, date):
                c.number_format = "dd/mm/yyyy"
            if evidenzia:
                c.fill = evidenza

    for v in r["voci"]:
        base = [MATERIE.get(v["materia"], v["materia"]), v["registro"], v["etichetta"], v["di"], v["padiglione"], v["stato"], v["data"],
                v["scadenza"], ESITI.get(v["esito"])]  # fmt: skip
        if not v["documenti"]:
            riga(ws, [*base, (f"MANCANO: {v['mancano']}" if v["mancano"] else "SENZA DOCUMENTO") if v["senza_documento"] else None, None, None, None, None], v["senza_documento"])
        for d in v["documenti"]:
            dove = posti.get(d["percorso"]) or f"FILE MANCANTE: {d['motivo']} ({d['percorso']})"
            riga(ws, [*base, d["nome"], d["tipo"], d["data"], d["scadenza"], dove], not d["presente"])
    for c in ws[3]:
        c.font = Font(bold=True)
    ws.freeze_panes = "A4"
    for i, larghezza in enumerate((22, 26, 44, 36, 22, 14, 12, 12, 16, 40, 24, 14, 14, 60)):
        ws.column_dimensions[chr(65 + i)].width = larghezza
    usati = {"indice"}
    per_tabella: dict[str, list[dict[str, Any]]] = {}
    for v in r["voci"]:
        per_tabella.setdefault(v["tabella"], []).append(v)
    for nome, voci in per_tabella.items():
        colonne = [c for c in T.descrivi(nome) if not c["sistema"]]
        base = "".join(" " if ch in "[]:*?/\\" else ch for ch in voci[0]["registro"])[:28].strip() or nome[:28]
        t, n = base, 1
        while t.lower() in usati:
            n += 1
            t = f"{base} {n}"
        usati.add(t.lower())
        f = wb.create_sheet(t)
        riga(f, ["Materia", "Voce", *[c["etichetta"] for c in colonne]])
        for c in f[1]:
            c.font = Font(bold=True)
        for v in voci:
            valori = []
            for c in colonne:
                x = getattr(v["riga"], c["campo"])
                if c["campo"] == "padiglione_id":
                    x = v["padiglione"]
                elif c["tipo"] == "rif" and v["padre"] and c["rif"] == v["padre"][0]:
                    x = v["di"]
                valori.append("sì" if x is True else "no" if x is False else x if isinstance(x, int | float | date | datetime | type(None)) else str(x) if not hasattr(x, "as_tuple") else float(x))
            riga(f, [MATERIE.get(v["materia"], v["materia"]), v["etichetta"], *valori])
        f.freeze_panes = "C2"
        for i in range(1, len(colonne) + 3):
            f.column_dimensions[f.cell(row=1, column=i).column_letter].width = 22
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def html(titolo: str, sottotitolo: str, r: dict[str, Any], avvisi: list[str] | None = None) -> str:
    """Riepilogo da stampare (lo stesso HTML delle relazioni di AURA, che il convertitore trasforma in PDF)."""
    from common.relazioni import html_relazione

    s = riepilogo(r)
    sezioni = [{"titolo": "In breve", "testo": "\n".join([
        f"Scadenze: {s['testo']}.", f"Righe dei registri: {s['righe']}. Documenti: {s['documenti']}. Righe senza documento: {s['senza_documento']}. "
        f"File mancanti sul disco: {s['mancanti']}.", *(avvisi or []),
        "Il riepilogo contiene ciò che è scritto nei registri: un impianto o un titolo non registrato non compare."])}]  # fmt: skip
    for m in s["materie"]:
        principali = [v for v in m["voci"] if not v["figlia"]]
        figlie = [v for v in m["voci"] if v["figlia"]]
        tab = []

        def documenti(v: dict[str, Any]) -> str:
            if not v["documenti"]:
                return (f"MANCANO: {v['mancano']}" if v["mancano"] else "SENZA DOCUMENTO") if v["senza_documento"] else "—"
            return "; ".join(d["nome"] + ("" if d["presente"] else " (FILE MANCANTE)") for d in v["documenti"])

        def quando(iso: str | None) -> str:
            return _g(date.fromisoformat(iso)) if iso else ""

        if principali:
            tab.append({"titolo": "Titoli e impianti", "intestazioni": ["Registro", "Voce", "Padiglione", "Stato", "Scadenza", "Ultima verifica", "Documenti"],
                        "righe": [[v["registro"], v["etichetta"], v["padiglione"] or "", v["stato"] or "",
                                   " – ".join(x for x in (quando(v["scadenza"]), ESITI.get(v["esito"])) if x),
                                   f"{quando(v['ultima']['data'])} {v['ultima']['etichetta']}" if v["ultima"] else "", documenti(v)] for v in principali]})  # fmt: skip
        if figlie:
            tab.append({"titolo": "Verifiche, controlli e pratiche", "intestazioni": ["Data", "Registro", "Voce", "Riferita a", "Documenti"],
                        "righe": [[quando(v["data"]), v["registro"], v["etichetta"], v["di"] or "", documenti(v)]
                                  for v in sorted(figlie, key=lambda v: v["data"] or "", reverse=True)]})  # fmt: skip
        sezioni.append({"titolo": m["etichetta"], "testo": f"{m['testo']}; righe senza documento: {m['senza_documento']}.", "tabelle": tab})
    return html_relazione(titolo, sottotitolo, sezioni).replace("<style>", "<style>@page{size:A4 landscape;margin:12mm}", 1)


def scrivi_zip(uscita: IO[bytes], titolo: str, r: dict[str, Any], extra: dict[str, bytes]) -> None:
    """Scrive lo ZIP (sincrono: va in un thread). [extra]: file già pronti nella radice (riepilogo HTML e PDF).
    Un file sparito fra il riepilogo e la copia finisce nell'indice come mancante."""
    posti = _posti(r["voci"])
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for percorso, nome in list(posti.items()):
            try:
                z.write(archivio.file_salvato(percorso), nome)
            except (OSError, ValueError) as e:
                del posti[percorso]
                for v in r["voci"]:
                    for d in v["documenti"]:
                        if d["percorso"] == percorso:
                            d.update(presente=False, motivo=f"non copiato: {e}")
        z.writestr("Indice.xlsx", indice_xlsx(titolo, r, posti))
        for nome, contenuto in extra.items():
            z.writestr(nome, contenuto)


async def sede(sessione, sede_id: int) -> Sede | None:
    from common.dati_ente import scrittura

    return await scrittura.leggi(sessione, Sede, sede_id)
