"""IDS (Information Delivery Specification 1.0 di buildingSMART): lettura difesa del file, specifiche in italiano,
archivio dell'ente e messa in coda delle verifiche eseguite dal servizio `bim` (POST /api/ids, bim/src/server/ids.js).

- [leggi] trasforma il file nella forma che usa il servizio: un vincolo è {"valore": "..."} oppure {"base", "enumeration",
  "pattern", "minInclusive"...} con i testi così come sono scritti. Ciò che non si capisce non si scarta: finisce in
  `problemi` della specifica, che il servizio dichiara «non eseguita».
- L'archivio (bim_ids, bim_ids_versioni) tiene il file com'è arrivato, compresso; ogni file nuovo è una versione.
- [ONTOLOGIA] al posto dell'id: l'IDS ricavato dall'ontologia dell'ente nel momento in cui si esegue."""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
import re
import uuid
from typing import Any

from lxml import etree
from sqlalchemy import func, select
from sqlalchemy.orm import defer

from common.bim import classi as K
from common.bim import ontologia as O
from common.bim import ontologia_formati as F
from common.bim.modelli import IN_CODA, PRONTO, BimModello, BimVerifica, BimVersione, adesso
from common.bim.modelli_automazioni import BimIds, BimIdsVersione
from common.bim.verifiche import VerificaNonValida

ONTOLOGIA = "ontologia"
TITOLO_ONTOLOGIA = "Requisiti dell'ontologia dell'ente"
FILE_ONTOLOGIA = "ontologia_bim.ids"
MAX_FILE = 10 * 1024 * 1024
MAX_SPECIFICHE, MAX_FACCETTE = 2000, 200
FACCETTE = ("entity", "attribute", "property", "classification", "material", "partOf")
CARDINALITA = ("required", "optional", "prohibited")
RELAZIONI = {
    "IFCRELAGGREGATES": "è un componente di", "IFCRELASSIGNSTOGROUP": "è nel gruppo", "IFCRELCONTAINEDINSPATIALSTRUCTURE": "si trova in",
    "IFCRELNESTS": "è annidato in", "IFCRELVOIDSELEMENT IFCRELFILLSELEMENT": "riempie o fora", "": "fa parte di",
}  # fmt: skip
_NUMERI = ("minInclusive", "minExclusive", "maxInclusive", "maxExclusive")
_LUNGHEZZE = ("length", "minLength", "maxLength")
_CAMPI = {"entity": ("name", "predefinedType"), "attribute": ("name", "value"), "property": ("propertySet", "baseName", "value"),
          "classification": ("system", "value"), "material": ("value",), "partOf": ("entity",)}  # fmt: skip
_OBBLIGATORI = {"entity": ("name",), "attribute": ("name",), "property": ("propertySet", "baseName"), "classification": ("system",),
                "material": (), "partOf": ("entity",)}  # fmt: skip


class IdsNonValido(VerificaNonValida):
    """Messaggio per l'utente."""


# --- lettura ----------------------------------------------------------------------------------------


def _xml(contenuto: bytes):
    if not contenuto.strip():
        raise IdsNonValido("Il file è vuoto")
    if len(contenuto) > MAX_FILE:
        raise IdsNonValido(f"Il file IDS supera {MAX_FILE // (1024 * 1024)} MB")
    if not contenuto.startswith((b"\xff\xfe", b"\xfe\xff")):
        contenuto = contenuto.lstrip(b"\xef\xbb\xbf \t\r\n")
    parser = etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False, dtd_validation=False, huge_tree=False,
                             remove_comments=True, remove_pis=True)  # fmt: skip
    try:
        radice = etree.fromstring(contenuto, parser)
    except (etree.XMLSyntaxError, ValueError) as e:
        raise IdsNonValido("Il file non è un XML leggibile: controllare che sia un IDS (.ids)") from e
    if radice.getroottree().docinfo.doctype:
        raise IdsNonValido("Il file contiene un DTD (DOCTYPE): negli IDS non è ammesso")
    if _nome(radice) != "ids":
        raise IdsNonValido("Il file non è un IDS: manca l'elemento <ids>")
    return radice


def in_utf8(contenuto: bytes) -> bytes:
    """Lo stesso IDS in UTF-8, per il visualizzatore: i file possono essere in UTF-16 o ISO-8859-1."""
    return etree.tostring(_xml(contenuto), xml_declaration=True, encoding="UTF-8")


def _nome(e) -> str:
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _figli(e, nome: str) -> list:
    return [f for f in e if _nome(f) == nome] if e is not None else []


def _figlio(e, nome: str):
    return next(iter(_figli(e, nome)), None)


def _testo(e, massimo: int = 5000) -> str:
    return " ".join("".join(e.itertext()).split())[:massimo] if e is not None else ""


def _vincolo(e, dove: str, problemi: list[str]) -> dict[str, Any] | None:
    """Il valore richiesto da <name>, <value>...: testo semplice o restrizione XSD."""
    if (s := _figlio(e, "simpleValue")) is not None:
        return {"valore": "".join(s.itertext()).strip()}
    r = _figlio(e, "restriction")
    if r is None:
        problemi.append(f"{dove}: valore richiesto non leggibile")
        return None
    v: dict[str, Any] = {"base": (r.get("base") or "xs:string").rsplit(":", 1)[-1]}
    for f in r:
        nome, valore = _nome(f), f.get("value")
        if nome == "annotation":
            continue
        if valore is None or nome not in ("enumeration", "pattern", *_NUMERI, *_LUNGHEZZE):
            problemi.append(f"{dove}: vincolo «{nome}» non previsto")
        elif nome in ("enumeration", "pattern"):
            v.setdefault(nome, []).append(valore)
        elif nome in _NUMERI:
            if _numero(valore) is None and v["base"] not in ("date", "dateTime", "time"):
                problemi.append(f"{dove}: {nome} «{valore}» non è un numero")
            v[nome] = valore.strip()
        elif valore.strip().isdigit():
            v[nome] = int(valore)
        else:
            problemi.append(f"{dove}: {nome} «{valore}» non è un numero intero")
    if len(v) == 1:
        problemi.append(f"{dove}: restrizione senza nessun vincolo")
    return v


def _numero(v: str) -> float | None:
    try:
        return float(v.strip())
    except ValueError:
        return None


def _faccetta(e, requisito: bool, problemi: list[str]) -> dict[str, Any]:
    tipo = _nome(e)
    f: dict[str, Any] = {"tipo": tipo}
    for campo in _CAMPI[tipo]:
        figlio = _figlio(e, campo)
        if figlio is None:
            if campo in _OBBLIGATORI[tipo]:
                problemi.append(f"{tipo}: manca <{campo}>")
        elif tipo == "partOf":
            f["name"] = _vincolo(n, "partOf.name", problemi) if (n := _figlio(figlio, "name")) is not None else None
            if f["name"] is None:
                problemi.append("partOf: manca la classe dell'insieme")
            if (p := _figlio(figlio, "predefinedType")) is not None:
                f["predefinedType"] = _vincolo(p, "partOf.predefinedType", problemi)
        else:
            f[campo] = _vincolo(figlio, f"{tipo}.{campo}", problemi)
    if tipo == "property" and e.get("dataType"):
        f["dataType"] = e.get("dataType").strip().upper()
    if tipo == "partOf":
        f["relazione"] = " ".join((e.get("relation") or "").upper().split())
        if f["relazione"] not in RELAZIONI:
            problemi.append(f"partOf: relazione «{f['relazione'][:80]}» non prevista")
    if e.get("uri"):
        f["uri"] = e.get("uri")
    if requisito:
        f["cardinalita"] = e.get("cardinality") or "required"
        if f["cardinalita"] not in CARDINALITA:
            problemi.append(f"{tipo}: cardinalità «{f['cardinalita'][:40]}» non prevista")
        if e.get("instructions"):
            f["istruzioni"] = e.get("instructions")[:2000]
    return f


def _faccette(e, requisito: bool, problemi: list[str]) -> list[dict[str, Any]]:
    fuori = []
    for x in e if e is not None else ():
        if _nome(x) not in FACCETTE:
            problemi.append(f"«{_nome(x)}» non è una condizione prevista da IDS 1.0")
            continue
        fuori.append(_faccetta(x, requisito, problemi))
    if len(fuori) > MAX_FACCETTE:
        raise IdsNonValido(f"Una specifica ha più di {MAX_FACCETTE} condizioni")
    return fuori


def _specifica(e, n: int) -> dict[str, Any]:
    nome, versioni = (e.get("name") or "").strip(), (e.get("ifcVersion") or "").split()
    if not nome or not versioni:
        raise IdsNonValido(f"La specifica {n} non ha {'il nome' if not nome else 'la versione IFC (ifcVersion)'}")
    problemi: list[str] = []
    app, req = _figlio(e, "applicability"), _figlio(e, "requirements")
    if app is None:
        problemi.append("manca la parte che dice a quali elementi si applica (applicability)")
    # attributi assenti: come gli altri programmi, almeno un elemento e nessun massimo
    minimo, massimo = (app.get("minOccurs", "1"), app.get("maxOccurs", "unbounded")) if app is not None else ("0", "unbounded")
    if (minimo, massimo) not in (("1", "unbounded"), ("0", "unbounded"), ("0", "0")):
        problemi.append(f"obbligatorietà non prevista (minOccurs «{minimo[:10]}», maxOccurs «{massimo[:10]}»)")
    s = {
        "nome": nome, "descrizione": (e.get("description") or "").strip(), "istruzioni": (e.get("instructions") or "").strip(),
        "identificativo": (e.get("identifier") or "").strip(), "versioni_ifc": versioni,
        "requisiti": (req.get("description") or "").strip() if req is not None else "",
        "obbligo": {("1", "unbounded"): "required", ("0", "0"): "prohibited"}.get((minimo, massimo), "optional"),
        "applicabilita": _faccette(app, False, problemi), "condizioni": _faccette(req, True, problemi),
    }  # fmt: skip
    if app is not None and not s["applicabilita"]:
        problemi.append("non dice a quali elementi si applica")
    s["problemi"] = list(dict.fromkeys(problemi))
    return s


def leggi(contenuto: bytes) -> dict[str, Any]:
    """{titolo, descrizione, autore, data, versione, scopo, specifiche: [...]}; IdsNonValido se non è un IDS."""
    radice = _xml(contenuto)
    info = _figlio(radice, "info")
    dati = {k: _testo(_figlio(info, n), 2000) for k, n in (("titolo", "title"), ("descrizione", "description"), ("autore", "author"),
                                                           ("data", "date"), ("versione", "version"), ("scopo", "purpose"))}  # fmt: skip
    specifiche = _figli(_figlio(radice, "specifications"), "specification")
    if not specifiche:
        raise IdsNonValido("Nel file IDS non c'è nessuna specifica")
    if len(specifiche) > MAX_SPECIFICHE:
        raise IdsNonValido(f"Il file IDS ha {len(specifiche)} specifiche: al massimo {MAX_SPECIFICHE}")
    return {**dati, "specifiche": [_specifica(s, n) for n, s in enumerate(specifiche, 1)]}


def impronta(ids: dict[str, Any]) -> str:
    """Impronta delle sole specifiche: due file con le stesse specifiche nello stesso ordine danno esiti confrontabili."""
    return hashlib.sha256(json.dumps(ids["specifiche"], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# --- in italiano -------------------------------------------------------------------------------------


def _classe(v: str) -> str:
    ifc = K.nome_ifc(v)
    it = K.nomi_italiani().get(ifc or "")
    return f"{it} ({ifc})" if ifc and it else ifc or v


def dice(v: dict[str, Any] | None, classe: bool = False) -> str:
    """Un vincolo in parole: «REI 120», uno fra «A» e «B», da 0 a 10..."""
    if not v:
        return "qualsiasi"
    scrivi = _classe if classe else lambda x: f"«{x}»"
    if "valore" in v:
        return scrivi(v["valore"])
    parti = []
    if e := v.get("enumeration"):
        mostrati = [scrivi(x) for x in e[:12]] + ([f"altri {len(e) - 12} valori"] if len(e) > 12 else [])
        parti.append(mostrati[0] if len(mostrati) == 1 else "uno fra " + ", ".join(mostrati[:-1]) + " e " + mostrati[-1])
    if p := v.get("pattern"):
        parti.append("scritto secondo il modello " + " oppure ".join(f"«{x}»" for x in p))
    segni = {"minInclusive": "almeno", "minExclusive": "maggiore di", "maxInclusive": "al massimo", "maxExclusive": "minore di"}
    parti += [f"{segni[k]} {v[k].replace('.', ',')}" for k in _NUMERI if k in v]
    if "length" in v:
        parti.append(f"lungo {v['length']} caratteri")
    lunghezze = [f"{testo} {v[k]}" for k, testo in (("minLength", "almeno"), ("maxLength", "al massimo")) if k in v]
    if lunghezze:
        parti.append(" e ".join(lunghezze) + " caratteri")
    return " e ".join(parti) or "qualsiasi"


def frase(f: dict[str, Any]) -> str:
    """Una condizione in italiano, con il suo obbligo."""
    c = f.get("cardinalita", "required")
    valore = f.get("value")
    match f["tipo"]:
        case "entity":
            t = f"classe {dice(f.get('name'), True)}" + (f", tipo predefinito {dice(f['predefinedType'])}" if f.get("predefinedType") else "")
        case "attribute":
            t = f"attributo {dice(f.get('name'))} " + (f"= {dice(valore)}" if valore else "compilato")
        case "property":
            t = f"proprietà {dice(f.get('baseName'))} del gruppo {dice(f.get('propertySet'))} " + (f"= {dice(valore)}" if valore else "compilata")
            t += f" (tipo {f['dataType']})" if f.get("dataType") else ""
        case "classification":
            t = f"classificazione nel sistema {dice(f.get('system'))}" + (f", codice {dice(valore)}" if valore else "")
        case "material":
            t = "materiale " + (dice(valore) if valore else "indicato")
        case _:
            t = f"{RELAZIONI.get(f.get('relazione', ''), 'fa parte di')} {dice(f.get('name'), True)}"
            t += f", tipo predefinito {dice(f['predefinedType'])}" if f.get("predefinedType") else ""
    if c == "prohibited":
        return f"Vietato: {t}"
    if c == "optional":
        return f"Se c'è: {t}"
    return t[0].upper() + t[1:]


OBBLIGHI = {"required": "Deve esserci almeno un elemento", "optional": "Vale per gli elementi che ci sono",
            "prohibited": "Nel modello non deve esserci nessun elemento così"}  # fmt: skip


def in_italiano(ids: dict[str, Any]) -> list[dict[str, Any]]:
    """L'elenco delle specifiche per l'interfaccia."""
    return [{"nome": s["nome"], "descrizione": s["descrizione"] or s["istruzioni"], "requisiti": s["requisiti"], "versioni_ifc": s["versioni_ifc"],
             "obbligo": s["obbligo"], "obbligo_testo": OBBLIGHI[s["obbligo"]], "si_applica_a": [frase(f) for f in s["applicabilita"]],
             "richiede": [frase(f) for f in s["condizioni"]], "istruzioni": [f["istruzioni"] for f in s["condizioni"] if f.get("istruzioni")],
             "problemi": s["problemi"]} for s in ids["specifiche"]]  # fmt: skip


# --- archivio ------------------------------------------------------------------------------------------


def riassunto(ids: dict[str, Any]) -> dict[str, Any]:
    """Ciò che serve all'elenco, senza rileggere il file."""
    return {**{k: ids[k][:500] for k in ("titolo", "autore", "data", "versione")}, "specifiche": len(ids["specifiche"]),
            "con_problemi": sum(bool(s["problemi"]) for s in ids["specifiche"]), "impronta": impronta(ids),
            "versioni_ifc": sorted({v for s in ids["specifiche"] for v in s["versioni_ifc"]})}  # fmt: skip


def versione_nuova(ids_id: str, numero: int, nome_file: str, contenuto: bytes, chi: str | None, nota: str | None = None) -> BimIdsVersione:
    """Legge e controlla il file (IdsNonValido) e prepara la riga della versione."""
    letto = leggi(contenuto)
    return BimIdsVersione(id=str(uuid.uuid4()), ids_id=ids_id, numero=numero, nome_file=nome_file[:255], sha256=hashlib.sha256(contenuto).hexdigest(),
                          dimensione=len(contenuto), contenuto=gzip.compress(contenuto, 6, mtime=0), riassunto=riassunto(letto), nota=nota,
                          creato_da=chi, creato_il=adesso())  # fmt: skip


def contenuto(v: BimIdsVersione) -> bytes:
    return gzip.decompress(v.contenuto)


async def dall_ontologia(db, ente_id: str) -> tuple[bytes, list[str]]:
    """(file IDS, avvisi); IdsNonValido se l'ontologia non ha nulla da chiedere."""
    o = await O.carica(db, ente_id)
    try:
        return await asyncio.to_thread(F.a_ids, o, TITOLO_ONTOLOGIA)
    except O.ErroreOntologia as e:
        raise IdsNonValido(str(e)) from e


async def trova(db, ente_id: str, ids_id: str) -> BimIds | None:
    return await db.scalar(select(BimIds).where(BimIds.id == ids_id, BimIds.ente_id == ente_id, BimIds.eliminato_il.is_(None)))



def saltate(riepilogo: dict[str, Any]) -> list[str]:
    """Le specifiche che nessuno ha controllato. Un IDS può avere la stessa specifica una volta per schema (IFC4 e IFC4X3, come quello
    dell'ontologia): se quella dello schema del modello è stata eseguita, l'altra non è una mancanza."""
    voci = riepilogo.get("specifiche") or []
    eseguite = {s.get("nome") for s in voci if s.get("esito") != "non_eseguita"}
    return [s["nome"] for s in voci if s.get("esito") == "non_eseguita"
            and not (s.get("nome") in eseguite and "schema diverso" in (s.get("nota") or ""))]  # la nota è di bim/src/server/ids.js


async def ultima_versione(db, ids_id: str, numero: int | None = None, con_file: bool = False) -> BimIdsVersione | None:
    q = select(BimIdsVersione).where(BimIdsVersione.ids_id == ids_id).order_by(BimIdsVersione.numero.desc()).limit(1)
    if numero is not None:
        q = q.where(BimIdsVersione.numero == numero)
    return await db.scalar(q if con_file else q.options(defer(BimIdsVersione.contenuto, raiseload=True)))


async def avvia(db, *, ente_id: str, ids_id: str, versioni: list[str], sede_id: int | None = None, titolo: str | None = None,
                creato_da: str | None = None) -> str:  # fmt: skip
    """Mette in coda la verifica di un IDS sulle [versioni] pronte (insieme, come nel visualizzatore), senza commit; id della
    verifica. Riprende gli stati dall'ultima verifica dello stesso IDS sugli stessi modelli."""
    righe = {v.id: (v, m) for v, m in (await db.execute(select(BimVersione, BimModello).join(BimModello, BimModello.id == BimVersione.modello_id).where(
        BimVersione.id.in_(versioni), BimVersione.ente_id == ente_id, BimModello.eliminato_il.is_(None)))).all()}  # fmt: skip
    versioni = list(dict.fromkeys(versioni))
    if not versioni or any(i not in righe for i in versioni):
        raise IdsNonValido("Un modello scelto non c'è più")
    if any(righe[i][0].stato != PRONTO for i in versioni):
        raise IdsNonValido("Un modello scelto non è ancora pronto: la conversione è in coda o non è riuscita")
    parametri: dict[str, Any] = {"ids": ids_id, "modelli": sorted(righe[i][1].id for i in versioni)}
    if ids_id == ONTOLOGIA:
        dati, _ = await dall_ontologia(db, ente_id)  # se non c'è niente da chiedere si dice subito
        nome, parametri["impronta"] = TITOLO_ONTOLOGIA, impronta(await asyncio.to_thread(leggi, dati))
    else:
        riga = await trova(db, ente_id, ids_id)
        v = await ultima_versione(db, ids_id) if riga is not None else None
        if v is None:
            raise IdsNonValido("L'IDS non è più nell'archivio")
        nome, parametri["ids_versione"], parametri["impronta"] = riga.titolo, v.numero, (v.riassunto or {}).get("impronta")
    if precedente := await precedente_di(db, ente_id, "ids", parametri):
        parametri["riprende"] = precedente
    if titolo is None:
        prima = righe[versioni[0]]
        titolo = f"{nome} – {prima[1].titolo} (v{prima[0].numero})" if len(versioni) == 1 else f"{nome} – {len(versioni)} modelli"
    verifica = BimVerifica(id=str(uuid.uuid4()), ente_id=ente_id, tipo="ids", titolo=titolo[:255], versioni=versioni, parametri=parametri, stato=IN_CODA,
                           sede_id=sede_id if sede_id is not None else righe[versioni[0]][1].sede_id, creato_da=creato_da, creato_il=adesso())  # fmt: skip
    db.add(verifica)
    await db.flush()
    return verifica.id


async def precedente_di(db, ente_id: str, tipo: str, parametri: dict[str, Any]) -> str | None:
    """L'ultima verifica finita con lo stesso controllo sugli stessi modelli. Le chiavi degli esiti di un IDS contengono la
    posizione della specifica: se le specifiche sono cambiate (`impronta`) i due elenchi non si possono confrontare."""
    chiavi = ("ids", "controllo", "modelli", "impronta")
    q = select(BimVerifica.id, BimVerifica.parametri).where(BimVerifica.ente_id == ente_id, BimVerifica.tipo == tipo, BimVerifica.stato == PRONTO,
                                                            BimVerifica.eliminato_il.is_(None)).order_by(BimVerifica.finita_il.desc(), BimVerifica.creato_il.desc())  # fmt: skip
    for id_, p in (await db.execute(q.limit(500))).all():
        if p and p.get("modelli") and all(p.get(k) == parametri.get(k) for k in chiavi):
            return id_
    return None


async def per_verifica(db, ente_id: str, parametri: dict[str, Any]) -> tuple[dict[str, Any], str, dict[str, Any]]:
    """(IDS letto, nome del file, provenienza da scrivere nel riepilogo) di una verifica in coda."""
    ids_id = str(parametri.get("ids") or "")
    if ids_id == ONTOLOGIA:
        dati, avvisi = await dall_ontologia(db, ente_id)
        letto = await asyncio.to_thread(leggi, dati)
        return letto, FILE_ONTOLOGIA, {"id": ids_id, "versione": None, "impronta": impronta(letto), "avvisi": avvisi[:50]}
    # anche se nel frattempo l'IDS è stato tolto dall'archivio: la verifica era già stata chiesta
    v = await db.scalar(select(BimIdsVersione).join(BimIds, BimIds.id == BimIdsVersione.ids_id).where(
        BimIds.id == ids_id, BimIds.ente_id == ente_id, BimIdsVersione.numero == parametri.get("ids_versione")))  # fmt: skip
    if v is None:
        raise IdsNonValido("L'IDS della verifica non è nell'archivio")
    letto = await asyncio.to_thread(leggi, contenuto(v))
    return letto, v.nome_file, {"id": ids_id, "versione": v.numero, "impronta": impronta(letto)}


async def numero_successivo(db, ids_id: str) -> int:
    """Con la riga di bim_ids bloccata: due caricamenti insieme non prendono lo stesso numero. FOR UPDATE anche sul massimo: senza, MySQL
    lo legge com'era all'inizio della transazione."""
    await db.execute(select(BimIds.id).where(BimIds.id == ids_id).with_for_update())
    return (await db.scalar(select(func.max(BimIdsVersione.numero)).where(BimIdsVersione.ids_id == ids_id).with_for_update()) or 0) + 1


def nome_scaricato(titolo: str, numero: int) -> str:
    return (re.sub(r"[^\w.-]+", "_", titolo, flags=re.ASCII).strip("_")[:80] or "requisiti") + f"_v{numero}.ids"
