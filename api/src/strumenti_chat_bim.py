"""Strumenti della Chat AI sui modelli BIM (25/12/2026, progettazione/aura_bim_2.md): sola lettura.

Le letture sono quelle di common/bim/strumenti.py, usate anche dal server MCP; qui si aggiungono i permessi dell'utente (le
`voci` di ogni strumento: chi non vede la scheda non ha lo strumento) e la scelta dei modelli:
- la sede si dice, o si ricava dal modello; se le sedi possibili sono più d'una si risponde quali sono, senza sceglierne una;
- di ogni modello si legge l'ultima versione pronta, e la risposta dice sempre modello, versione, data e se ce n'è una più nuova.
Conti e somme li fa AURA. Con ogni risultato va all'app (PER_APP, non al modello di IA) che cosa si è letto e quali elementi si
possono aprire nel visualizzatore. Gli indici si leggono dalla memoria di routers/bim.py, in un thread, entro SECONDI."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sqlalchemy import func, select

import strumenti_mcp as M
from common.bim import archivio as A
from common.bim import classi as K
from common.bim import codici as C
from common.bim import esplora as X
from common.bim import modelli as BM
from common.bim import strumenti as S
from common.bim.modelli_codici import BimCodici
from common.mcp_server.protocollo import ErroreStrumento, Strumento
from deps import db, db_dati_ente, ente
from routers import bim as B

PER_APP = "_per_app"
RIGHE, MAX_RIGHE = 15, 30
MAX_MODELLI = 10
MAX_GUID = 500  # elementi da evidenziare nel visualizzatore
SECONDI = 40
VEDE_ELEMENTI = ("bim.esplora", "bim.visualizzatore")


async def _ambito(indici: bool = True) -> S.Ambito:
    dbn = db_dati_ente()

    async def libera() -> None:
        for s in {db(), dbn} - {None}:
            await s.commit()

    try:
        base = await B._base() if indici else None
    except A.ErroreArchivio as e:
        raise ErroreStrumento(str(e)) from e
    return S.Ambito(ente().id, ente().codice, base, dbn, B._indici(), S.Lettura(libera, SECONDI, MAX_MODELLI, MAX_GUID))


def _data(v: Any) -> str:
    return f"{v:%d/%m/%Y}" if v else "data sconosciuta"


async def _scegli(amb: S.Ambito, a: dict[str, Any]) -> dict[str, Any]:
    """I filtri `sede` e `modello` per common/bim/strumenti.py, se indicano una sede sola; altrimenti l'errore dice quali ci sono."""
    scelta = {k: a[k] for k in ("sede", "modello") if a.get(k)}
    if amb.dbn is None:
        scelta.pop("sede", None)
    trovati = await S._modelli(db(), amb, scelta)
    if not trovati:
        raise ErroreStrumento("Nessun modello BIM con questa sede e questo titolo: la tabella bim_modelli li elenca")
    if not (pronti := [m for m in trovati if m.versione is not None]):
        raise ErroreStrumento("I modelli ci sono ma nessuno è pronto: la conversione è in coda o non è riuscita")
    sedi = {m.modello.sede_id: m.sede or "senza sede" for m in pronti}
    if len(sedi) > 1:
        nomi = sorted(sedi.values())
        raise ErroreStrumento(f"Indica la sede: ci sono modelli di {len(nomi)} sedi ({'; '.join(nomi[:15])}{'; …' if len(nomi) > 15 else ''}). "
                              "Se l'utente non l'ha detta, chiedigliela")  # fmt: skip
    return scelta


async def _dichiara(modelli: list[S._Modello]) -> list[str]:
    """«Architettonico, versione 2 del 03/12/2026 (stato di fatto)», e se ce n'è una più nuova che non si è potuta leggere."""
    W = BM.BimVersione
    ultime = dict((await db().execute(select(W.modello_id, func.max(W.numero)).where(W.modello_id.in_([m.modello.id for m in modelli]))
                                      .group_by(W.modello_id))).all()) if modelli else {}  # fmt: skip
    return [f"{m.modello.titolo}, versione {m.versione.numero} del {_data(m.versione.creato_il)} ({m.modello.fase.replace('_', ' ')})"
            + (f": la versione {ultime[m.modello.id]} non è ancora pronta" if ultime.get(m.modello.id, 0) > m.versione.numero else "")
            for m in modelli]  # fmt: skip


async def _per_app(modelli: list[S._Modello], elementi: list[dict[str, Any]], righe: int | None, filtri: list[str], letti: list[str]) -> dict[str, Any]:
    usate = {e["versione"] for e in elementi}
    aperti = [m for m in modelli if m.versione and m.versione.id in usate]
    sede = None
    if aperti and aperti[0].modello.sede_id is not None and (dbn := db_dati_ente()) is not None:
        from common.dati_ente.modelli import Sede

        s = (await dbn.execute(select(Sede.id, Sede.codice, Sede.denominazione).where(Sede.id == aperti[0].modello.sede_id))).first()
        sede = {"id": s[0], "codice": s[1], "nome": s[2]} if s else None
    return {"righe": righe, "filtri": filtri, "fonte": letti, "bim": {
        "sede": sede, "elementi": elementi,
        "modelli": [{"versione": m.versione.id, "modello": m.modello.id, "titolo": m.modello.titolo, "disciplina": m.modello.disciplina,
                     "numero": m.versione.numero} for m in aperti]} if sede and elementi else None}  # fmt: skip


def _classi(testo: str) -> list[str]:
    """Le classi IFC (con le sottoclassi) di un nome IFC o italiano: «IfcWall», «porta», «porte»."""
    if ifc := K.nome_ifc(testo.replace(" ", "")) or K.nome_ifc("Ifc" + testo.replace(" ", "")):
        scelte = [ifc]
    else:
        t = C._piatto(testo)
        nomi = {k: C._piatto(v) for k, v in K.nomi_italiani().items()}
        scelte = [k for k, v in nomi.items() if v == t] or [k for k, v in nomi.items() if len(t) > 3 and v[:-1] == t[:-1]]
    return list(dict.fromkeys(d for c in scelte for v in ("IFC4", "IFC4X3") for d in K.discendenti(c, v)))


async def _filtra(amb: S.Ambito, a: dict[str, Any], scelta: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """(argomenti per common/bim/strumenti.py, filtri in parole)."""
    filtri, parole = [], [f"{k} {scelta[k]}" for k in ("sede", "modello") if scelta.get(k)]
    if a.get("classe"):
        presenti: dict[str, int] = {}
        for m in await S._modelli(db(), amb, scelta):
            for k, n in (((m.versione.statistiche or {}).get("classi") or {}) if m.versione else {}).items():
                nome = K.nome_ifc(k) or k
                presenti[nome] = presenti.get(nome, 0) + n
        if not (classi := _classi(a["classe"])):
            elenco = ", ".join(sorted(presenti, key=lambda k: -presenti[k])[:25])
            raise ErroreStrumento(f"«{a['classe'][:60]}» non è una classe IFC." + (f" Classi nei modelli: {elenco}" if elenco else ""))
        amb.lettura.classi = {c.upper() for c in classi}
        parole.append(f"classe {classi[0]}")
    for k, campo in (("testo", "nome"), ("piano", "piano"), ("materiale", "materiale")):
        if a.get(k):
            filtri.append({"campo": campo, "op": "contiene", "valore": a[k]})
            parole.append(f"{campo} «{a[k]}»")
    if a.get("campo"):
        campo, op = a["campo"].strip(), a.get("operatore") or ("=" if a.get("valore") else "esiste")
        if campo not in X.SEMPLICI and not campo.startswith(("pset.", "quantita.")):
            campo = f"pset.*.{campo}"  # il nome della sola proprietà
        filtri.append({"campo": campo, "op": op, "valore": a.get("valore")})
        parole.append(f"{campo.removeprefix('pset.*.')} {op} {a.get('valore') or ''}".strip())
    return {**scelta, "filtri": filtri}, parole


async def _elementi(funzione: Callable[..., Awaitable[dict[str, Any]]], a: dict[str, Any], altri: dict[str, Any], totale: str) -> dict[str, Any]:
    amb = await _ambito()
    argomenti, parole = await _filtra(amb, a, await _scegli(amb, a))
    r = await funzione(db(), amb, argomenti | altri)
    letti = await _dichiara(amb.lettura.modelli)
    r.pop("ente", None)
    r.pop("modelli", None)
    if altri.get("raggruppa"):
        parole.append(f"per {altri['raggruppa']}")
    return {"modelli_letti": letti, **r, PER_APP: await _per_app(amb.lettura.modelli, amb.lettura.elementi, r[totale], parole, letti)}


async def bim_elementi(a: dict[str, Any]) -> dict[str, Any]:
    return await _elementi(S.cerca_elementi, a, {"limite": a.get("limite") or RIGHE, "pagina": a.get("pagina") or 1}, "trovati")


async def bim_quantita(a: dict[str, Any]) -> dict[str, Any]:
    raggruppa = (a.get("raggruppa_per") or "classe").strip()
    if raggruppa not in X.SEMPLICI and not raggruppa.startswith(("pset.", "quantita.")):
        raggruppa = f"pset.*.{raggruppa}"
    r = await _elementi(S.quantita, a, {"raggruppa": raggruppa}, "elementi")
    if len(r["gruppi"]) > MAX_RIGHE:
        r["avvisi"] = [*r.get("avvisi", []), f"Mostrati {MAX_RIGHE} gruppi su {len(r['gruppi'])}, i più numerosi."]
        r["gruppi"] = r["gruppi"][:MAX_RIGHE]
    return r


async def bim_elemento(a: dict[str, Any]) -> dict[str, Any]:
    if not a.get("guid") and not a.get("codice"):
        raise ErroreStrumento("Indica il guid o il codice dell'elemento")
    amb = await _ambito()
    scelta = await _scegli(amb, a)
    parole = [str(a.get("codice") or a["guid"])]
    if not (guid := a.get("guid")):
        modelli = await S._pronti(db(), amb, scelta, [])
        riga = await db().get(BimCodici, ente().id)
        campi = {"nome", "codice", "nome_lungo", *(r["campo"] for r in (riga.dati if riga else C.VUOTA)["regole"])}
        chiave = C.normale(a["codice"])

        def cerca() -> dict[str, tuple[str, str]]:
            return {e["guid"]: (f"{e.get('classe')} {e.get('nome') or ''}".strip(), versione)
                    for versione, elementi in S._sorgenti(amb, modelli) for _, e in elementi
                    if e.get("guid") and any(C.normale(v) == chiave for k in campi for v in X.valori(e, k, {}) if isinstance(v, str))}  # fmt: skip

        trovati = await S._leggi(amb, cerca)
        if not trovati:
            raise ErroreStrumento(f"Nessun elemento con codice «{a['codice'][:60]}» in: " + "; ".join(await _dichiara(modelli)))
        if len(trovati) > 1:
            letti = await _dichiara(modelli)
            elementi = [{"versione": v, "guid": g} for g, (_, v) in list(trovati.items())[:MAX_GUID]]
            return {"modelli_letti": letti, "elementi_con_questo_codice": len(trovati),
                    "elementi": [{"guid": g, "elemento": n} for g, (n, _) in list(trovati.items())[:RIGHE]],
                    PER_APP: await _per_app(modelli, elementi, len(trovati), parole, letti)}  # fmt: skip
        guid = next(iter(trovati))
    r = await S.scheda_elemento(db(), amb, scelta | {"guid": guid})
    r.pop("ente", None)
    versioni = {e["versione"] for e in amb.lettura.elementi}
    letti = await _dichiara([m for m in amb.lettura.modelli if m.versione.id in versioni])
    return {"modelli_letti": letti, **r, PER_APP: await _per_app(amb.lettura.modelli, amb.lettura.elementi, len(r["elementi"]), parole, letti)}


def _solo_nota(r: dict[str, Any]) -> dict[str, Any]:
    r.pop("ente", None)
    return r


def _filtri_in_parole(a: dict[str, Any]) -> list[str]:
    return [f"{k} {v}".replace("_", " ") for k, v in a.items() if k not in ("limite", "pagina", "verifica")]


async def bim_segnalazioni(a: dict[str, Any]) -> dict[str, Any]:
    amb = await _ambito(indici=False)
    r = _solo_nota(await S.segnalazioni(db(), amb, {"limite": RIGHE} | a))
    return {**r, PER_APP: {"righe": r["trovate"], "filtri": _filtri_in_parole(a), "fonte": [], "bim": None}}


async def bim_verifiche(a: dict[str, Any]) -> dict[str, Any]:
    amb = await _ambito(indici=False)
    r = _solo_nota(await S.esiti_verifica(db(), amb, {"limite": RIGHE} | a))
    if not a.get("verifica"):
        return {**r, PER_APP: {"righe": r["trovate"], "filtri": _filtri_in_parole(a), "fonte": [], "bim": None}}
    versioni = await db().scalar(select(BM.BimVerifica.versioni).where(BM.BimVerifica.id == a["verifica"], BM.BimVerifica.ente_id == ente().id)) or []
    B_, W = BM.BimModello, BM.BimVersione
    righe = (await db().execute(select(B_, W).join(W, W.modello_id == B_.id).where(W.id.in_(versioni), W.ente_id == ente().id))).all()
    modelli = [S._Modello(m, v, None) for m, v in righe]
    elementi = []
    for e in r["esiti"]:
        for x in (e.get("a"), e.get("b")) if e.get("a") or e.get("b") else (e,):
            if isinstance(x, dict) and x.get("guid"):
                n = x.get("modello")
                versione = x.get("versione") or (versioni[n] if isinstance(n, int) and n < len(versioni) else versioni[-1] if versioni else None)
                elementi.append({"versione": versione, "guid": x["guid"]})
    letti = await _dichiara(modelli)
    app = await _per_app(modelli, elementi, r["trovati"], [r.get("titolo") or "", *_filtri_in_parole(a)], letti)
    return {"modelli_verificati": letti, **r, PER_APP: app}


# --- definizioni: corte, perché il modello interno le rilegge a ogni passo ---------------------------------------------


def _s(descrizione: str = "", **altro: Any) -> dict[str, Any]:
    return {"type": "string", "maxLength": 200, **({"description": descrizione} if descrizione else {}), **altro}


_SCELTA = {"sede": _s("Codice o nome della sede"), "modello": _s("Titolo del modello; vuoto = tutti quelli della sede")}
_LIMITE = {"type": "integer", "minimum": 1, "maximum": MAX_RIGHE}
_FILTRO = _SCELTA | {
    "classe": _s("Classe IFC o nome italiano: IfcDoor, porta"), "testo": _s("Parte del nome"), "piano": _s(), "materiale": _s(),
    "campo": _s("Proprietà da filtrare, es. FireRating"), "operatore": _s(enum=list(X.OPERATORI)), "valore": _s()}  # fmt: skip

STRUMENTI: list[Strumento] = [
    Strumento("bim_elementi", "Elementi dei modelli BIM", "Cerca elementi nei modelli BIM di una sede: quanti sono (trovati) e le prime righe.",
              M._schema({**_FILTRO, "limite": _LIMITE, "pagina": {"type": "integer", "minimum": 1}}), bim_elementi, voci=VEDE_ELEMENTI),
    Strumento("bim_quantita", "Quantità dei modelli BIM", "Conta gli elementi dei modelli BIM di una sede e somma aree, volumi e lunghezze, per gruppi.",
              M._schema({**_FILTRO, "raggruppa_per": _s("classe, piano, materiale, tipo o una proprietà")}), bim_quantita, voci=VEDE_ELEMENTI),
    Strumento("bim_elemento", "Scheda di un elemento BIM", "Tutti i dati di un elemento dei modelli BIM, dal codice o dal guid.",
              M._schema({"codice": _s("Codice del locale o dell'asset"), "guid": _s(maxLength=64), **_SCELTA}), bim_elemento, voci=VEDE_ELEMENTI),
    Strumento("bim_segnalazioni", "Segnalazioni sui modelli BIM", "Segnalazioni sui modelli BIM; con numero anche i commenti.",
              M._schema({"sede": _SCELTA["sede"], "numero": {"type": "integer"}, "testo": _s(), "stato": _s(), "limite": _LIMITE}),
              bim_segnalazioni, voci=("bim.cantiere",)),
    Strumento("bim_verifiche", "Verifiche dei modelli BIM", "Verifiche dei modelli BIM (interferenze, IDS, confronti, codici); con verifica (id) i suoi esiti.",
              M._schema({"sede": _SCELTA["sede"], "tipo": _s(enum=list(BM.TIPI_VERIFICA)), "verifica": _s(maxLength=36),
                         "stato": _s("Stato degli esiti", enum=list(BM.STATI_ESITO)), "limite": _LIMITE}), bim_verifiche, voci=("bim.verifica",)),
]  # fmt: skip
