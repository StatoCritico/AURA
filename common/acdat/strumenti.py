"""Strumenti MCP dei collegamenti con ACDat esterni (servizio mcp-acdat, progettazione/aura_acdat.md). Sola lettura.

- `elenca_collegamenti`  gli ACDat dell'ente e che cosa offrono davvero (capacità verificate);
- `progetti`             progetti associati a sedi e contratti, con l'ultimo allineamento;
- `cerca_documenti`      documenti presi, proposti o inviati: quelli che AURA conosce;
- `stato_documento`      un documento con le sue versioni nell'ACDat e in AURA;
- `segnalazioni`         segnalazioni BCF scambiate, con i conflitti;
- `stato`                verifiche, code, conflitti da risolvere.

**Legge il database di AURA, non l'ACDat**: nessun token, nessuna richiesta all'esterno, nessuna CHIAVE_CIFRATURA nel servizio.
I dati sono quindi quelli dell'ultimo allineamento, e ogni risposta ne dice la data. Se l'ACDat non ha una capacità lo strumento
lo dice, con il motivo, invece di dare un elenco vuoto.

Permessi, testo non fidato e nomi di persona: come common/bim/strumenti.py, di cui si usano le stesse funzioni."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.acdat import capacita as K
from common.acdat import modelli as M
from common.acdat import segnalazioni as S
from common.acdat.cliente import schermo
from common.bim.modelli import BimSegnalazione
from common.bim.strumenti import AVVISO_PERSONE, Ambito, Definizione, _senza_persone, risposta
from common.mcp_server.protocollo import ErroreStrumento
from common.patrimonio.in_costruzione import SUFFISSO, segnata

MASSIMO, PREDEFINITO = 100, 25
COPIA = "Dati copiati in AURA all'ultimo allineamento: nell'ACDat può essere cambiato qualcosa dopo."
SENZA_RICERCA = ("La Documents API di OpenCDE non ha una ricerca: qui ci sono solo i documenti presi, proposti o inviati da AURA. Per gli altri si usa "
                 "«Scegli nell'ACDat» in BIM → ACDat.")  # fmt: skip
_STATI = {M.MAI: "mai verificato", M.OK: "funziona", M.PARZIALE: "funziona in parte", M.DA_COLLEGARE: "serve collegare un account",
          M.NON_RAGGIUNGIBILE: "non raggiungibile", M.NON_VALIDO: "non utilizzabile"}  # fmt: skip


async def _collegamenti(db: AsyncSession, amb: Ambito, cercato: str | None = None) -> list[M.AcdatCollegamento]:
    righe = (await db.scalars(select(M.AcdatCollegamento).where(M.AcdatCollegamento.ente_id == amb.ente_id, M.AcdatCollegamento.eliminato_il.is_(None))
                              .order_by(M.AcdatCollegamento.nome))).all()  # fmt: skip
    if not cercato:
        return list(righe)
    t = cercato.strip().lower()
    trovati = [c for c in righe if c.id == t or c.nome.lower() == t] or [c for c in righe if t in c.nome.lower()]
    if not trovati:
        raise ErroreStrumento(f"Nessun collegamento corrisponde a «{cercato[:80]}»: usare elenca_collegamenti")
    return trovati


def _mancanze(collegamenti: list[M.AcdatCollegamento], *chiavi: str) -> list[str]:
    """Per ogni ACDat che non ha una delle capacità, che cosa manca e perché."""
    fuori = []
    for c in collegamenti:
        if not c.attivo:
            fuori.append(f"«{c.nome}» è disattivato: i suoi dati non si aggiornano.")
            continue
        if not c.capacita:
            fuori.append(f"«{c.nome}»: capacità mai verificate ({c.esito or 'nessuna verifica riuscita'}).")
            continue
        matrice = K.con_prove(c)
        fuori += [f"«{c.nome}» non lo permette – {K.CAPACITA[k]}: {matrice[k]['motivo'] or 'non disponibile'}." for k in chiavi if not matrice[k]["usabile"]]
    return fuori


def _pagina(a: dict[str, Any]) -> tuple[int, int]:
    limite = min(int(a.get("limite") or PREDEFINITO), MASSIMO)
    return limite, (max(1, int(a.get("pagina") or 1)) - 1) * limite


async def elenca_collegamenti(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    righe = await _collegamenti(db, amb, a.get("collegamento"))
    togli = await _senza_persone(db, amb)
    return risposta(amb, {"collegamenti": [{
        "nome": c.nome, "indirizzo": schermo(c.url_base), "attivo": c.attivo, "stato": _STATI.get(c.stato, c.stato), "motivo": togli(c.esito),
        "verificato_il": c.verificato_il, "ultima_verifica_riuscita": c.riuscito_il,
        "api": [f"{d['api']} {d['versione']}" + ("" if d["usabile"] else f" (non usata: {d['motivo']})") for d in (c.capacita or {}).get("dichiarate") or []],
        "capacita": [{"nome": K.CAPACITA[k], "esito": {"si": "sì", "no": "no"}.get(v["esito"], "non verificabile"),
                      "motivo": None if k == "accesso.account" else v["motivo"]} for k, v in K.con_prove(c).items()],
    } for c in righe]}, [] if righe else ["Nessun ACDat collegato (BIM → ACDat)."])  # fmt: skip


async def progetti(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    collegamenti = await _collegamenti(db, amb, a.get("collegamento"))
    nomi = {c.id: c.nome for c in collegamenti}
    righe = (await db.scalars(select(M.AcdatProgetto).where(M.AcdatProgetto.collegamento_id.in_(nomi), M.AcdatProgetto.eliminato_il.is_(None))
                              .order_by(M.AcdatProgetto.nome).limit(MASSIMO))).all()  # fmt: skip
    conti: dict[str, dict[str, int]] = {}
    for p, stato, n in (await db.execute(select(M.AcdatSegnalazione.progetto_id, M.AcdatSegnalazione.stato, func.count()).where(
            M.AcdatSegnalazione.ente_id == amb.ente_id).group_by(M.AcdatSegnalazione.progetto_id, M.AcdatSegnalazione.stato))).all():  # fmt: skip
        conti.setdefault(p, {})[stato] = n
    sedi = await _sedi(amb, {p.sede_id for p in righe})
    return risposta(amb, {"progetti": [{
        "progetto": p.id, "nome": p.nome, "acdat": nomi[p.collegamento_id], "sede": sedi.get(p.sede_id), "contratto_id": p.contratto_id,
        "segnalazioni": conti.get(p.id), "allineato_il": p.allineato_il, "ogni_minuti": p.ogni_minuti or "solo a mano", "problema": p.esito,
    } for p in righe]}, _mancanze(collegamenti, "bcf.progetti"))  # fmt: skip


async def _sedi(amb: Ambito, ids: set[int | None]) -> dict[int, str]:
    ids.discard(None)
    if amb.dbn is None or not ids:
        return {}
    from common.dati_ente.modelli import Sede
    from common.dati_ente.scrittura import seleziona

    q = (await seleziona(amb.dbn, Sede, anche_chiusi=True)).where(Sede.id.in_(ids))
    return {s.id: f"{s.codice} – {s.denominazione}{SUFFISSO if segnata(s) else ''}" for s in (await amb.dbn.scalars(q)).all()}


def _documento(d: M.AcdatDocumento, nome: str | None) -> dict[str, Any]:
    return {"documento": d.esterno_id, "titolo": d.titolo, "file": d.nome_file, "versione": d.versione_esterna, "acdat": nome,
            "direzione": "inviato da AURA" if d.direzione == M.USCITA else "dall'ACDat", "stato": d.stato, "problema": d.errore, "byte": d.dimensione,
            "del": d.creato_esterno, "modello_bim": d.modello_id, "versione_bim": d.versione_id, "sha256": d.sha256}  # fmt: skip


async def cerca_documenti(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    collegamenti = await _collegamenti(db, amb, a.get("collegamento"))
    nomi = {c.id: c.nome for c in collegamenti}
    q = select(M.AcdatDocumento).where(M.AcdatDocumento.collegamento_id.in_(nomi), M.AcdatDocumento.stato != M.IGNORATO)
    for parola in (a.get("testo") or "").split()[:8]:
        p = "%" + parola.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        q = q.where(or_(M.AcdatDocumento.titolo.ilike(p, escape="\\"), M.AcdatDocumento.nome_file.ilike(p, escape="\\")))
    if a.get("stato"):
        q = q.where(M.AcdatDocumento.stato == a["stato"])
    limite, salta = _pagina(a)
    totale = await db.scalar(select(func.count()).select_from(q.subquery()))
    righe = (await db.scalars(q.order_by(M.AcdatDocumento.creato_il.desc(), M.AcdatDocumento.titolo).limit(limite).offset(salta))).all()
    return risposta(amb, {"totale": totale, "documenti": [_documento(d, nomi.get(d.collegamento_id)) for d in righe]},
                    [SENZA_RICERCA, COPIA, *_mancanze(collegamenti, "documenti.selezione", "documenti.scaricamento")])  # fmt: skip


async def stato_documento(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    cercato = a["documento"].strip()
    righe = (await db.scalars(select(M.AcdatDocumento).where(M.AcdatDocumento.ente_id == amb.ente_id, or_(
        M.AcdatDocumento.esterno_id == cercato, M.AcdatDocumento.versione_id == cercato, M.AcdatDocumento.modello_id == cercato))
        .order_by(M.AcdatDocumento.indice_esterno.desc()).limit(MASSIMO))).all()  # fmt: skip
    if not righe:
        raise ErroreStrumento("Documento non conosciuto da AURA: cercarlo con cerca_documenti (vale anche l'id di un modello o di una versione BIM)")
    collegamenti = [c for c in await _collegamenti(db, amb) if c.id in {d.collegamento_id for d in righe}]
    nomi, togli = {c.id: c.nome for c in collegamenti}, await _senza_persone(db, amb)
    presi = [d for d in righe if d.stato in (M.IMPORTATO, M.INVIATO)]
    nuove = [d for d in righe if d.stato in (M.PROPOSTO, M.IN_CODA, M.IN_CORSO, M.ERRORE)]
    p = await db.get(M.AcdatProgetto, righe[0].progetto_id) if righe[0].progetto_id else None
    return risposta(amb, {
        "ultima_in_aura": presi[0].versione_esterna if presi else None, "piu_nuove_non_prese": [d.versione_esterna for d in nuove] or None,
        "versioni_nuove_controllate": righe[0].segue, "ultimo_controllo": p.allineato_il if p else None,
        "versioni": [{**_documento(d, nomi.get(d.collegamento_id)), "metadati": {m["nome"]: ", ".join(m["valore"]) for m in togli(d.metadati or [])}} for d in righe],
    }, [COPIA, AVVISO_PERSONE, *_mancanze(collegamenti, "documenti.versioni")])  # fmt: skip


async def segnalazioni(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    collegamenti = await _collegamenti(db, amb, a.get("collegamento"))
    q = (select(M.AcdatSegnalazione, M.AcdatProgetto, BimSegnalazione).join(M.AcdatProgetto, M.AcdatProgetto.id == M.AcdatSegnalazione.progetto_id)
         .outerjoin(BimSegnalazione, BimSegnalazione.id == M.AcdatSegnalazione.segnalazione_id)
         .where(M.AcdatProgetto.collegamento_id.in_([c.id for c in collegamenti]), M.AcdatProgetto.eliminato_il.is_(None)))  # fmt: skip
    if a.get("stato"):
        q = q.where(M.AcdatSegnalazione.stato == a["stato"])
    if a.get("progetto"):
        q = q.where(or_(M.AcdatProgetto.id == a["progetto"], M.AcdatProgetto.nome == a["progetto"]))
    limite, salta = _pagina(a)
    totale = await db.scalar(select(func.count()).select_from(q.with_only_columns(M.AcdatSegnalazione.id).subquery()))
    togli = await _senza_persone(db, amb)
    fuori = []
    for s, p, locale in (await db.execute(q.order_by(BimSegnalazione.numero.desc()).limit(limite).offset(salta))).all():
        campi = S.da_aura(locale) if locale is not None else dict(s.remota or {})
        campi.pop("assegnato_a", None)
        voce = {"numero": locale.numero if locale is not None else None, "id_acdat": s.id_server, "progetto": p.nome, "scambio": s.stato, **togli(campi),
                "allineata_il": s.allineata_il}  # fmt: skip
        if s.stato == M.CONFLITTO:
            voce["conflitto"] = [{k: x[k] for k in ("nome", "aura", "acdat")} for x in togli(S.confronto(s, locale)) if x["campo"] != "assegnato_a"]
        fuori.append(voce)
    return risposta(amb, {"totale": totale, "segnalazioni": fuori}, [COPIA, AVVISO_PERSONE, *_mancanze(collegamenti, "bcf.segnalazioni")])


async def stato(db: AsyncSession, amb: Ambito, _a: dict[str, Any]) -> dict[str, Any]:
    collegamenti = await _collegamenti(db, amb)

    async def conta(classe) -> dict[str, int]:
        return dict((await db.execute(select(classe.stato, func.count()).where(classe.ente_id == amb.ente_id).group_by(classe.stato))).all())

    return risposta(amb, {"collegamenti": [{"nome": c.nome, "attivo": c.attivo, "stato": _STATI.get(c.stato, c.stato), "verificato_il": c.verificato_il}
                                           for c in collegamenti], "documenti": await conta(M.AcdatDocumento),
                          "segnalazioni": await conta(M.AcdatSegnalazione)}, _mancanze(collegamenti))  # fmt: skip


def _schema(obbligatori: tuple[str, ...] = (), **campi: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "properties": campi, "required": list(obbligatori), "additionalProperties": False}


_COLLEGAMENTO = {"type": "string", "maxLength": 150, "description": "Nome (anche parziale) dell'ACDat; senza: tutti"}
_LIMITE = {"type": "integer", "minimum": 1, "maximum": MASSIMO, "description": f"Righe per pagina (predefinito {PREDEFINITO})"}
_PAGINA = {"type": "integer", "minimum": 1, "maximum": 10_000}

STRUMENTI: list[Definizione] = [
    Definizione("elenca_collegamenti", "ACDat collegati", "ACDat (CDE) esterni dell'ente e che cosa offrono davvero: capacità verificate, con il motivo di "
                "quelle che mancano.", _schema(collegamento=_COLLEGAMENTO), elenca_collegamenti),
    Definizione("progetti", "Progetti associati", "Progetti degli ACDat associati a sedi e contratti di AURA, con le segnalazioni per stato e l'ultimo "
                "allineamento.", _schema(collegamento=_COLLEGAMENTO), progetti),
    Definizione("cerca_documenti", "Cerca documenti", "Documenti scambiati con gli ACDat, per parole del titolo o del nome del file. Non cerca dentro l'ACDat: lo "
                "standard non lo prevede.", _schema(testo={"type": "string", "maxLength": 200}, collegamento=_COLLEGAMENTO, limite=_LIMITE, pagina=_PAGINA,
                                                    stato={"type": "string", "enum": [M.PROPOSTO, M.IN_CODA, M.IN_CORSO, M.IMPORTATO, M.ERRORE, M.INVIATO]}),
                cerca_documenti),
    Definizione("stato_documento", "Stato di un documento", "Le versioni di un documento: quale ha AURA, se nell'ACDat ce ne sono di più nuove, metadati.",
                _schema(("documento",), documento={"type": "string", "minLength": 1, "maxLength": 255,
                                                   "description": "Identificativo da cerca_documenti, o id di un modello o versione BIM"}), stato_documento),
    Definizione("segnalazioni", "Segnalazioni scambiate", "Segnalazioni BCF scambiate con gli ACDat; stato «conflitto» = cambiate da tutte e due le parti, da "
                "risolvere a mano.", _schema(collegamento=_COLLEGAMENTO, progetto={"type": "string", "maxLength": 255}, limite=_LIMITE, pagina=_PAGINA,
                                             stato={"type": "string", "enum": [M.ALLINEATA, M.MODIFICATA_QUI, M.CONFLITTO, M.ELIMINATA_QUI, M.SPARITA]}),
                segnalazioni),
    Definizione("stato", "Stato dei collegamenti", "Riepilogo: esito dell'ultima verifica di ogni ACDat, documenti e segnalazioni per stato.", _schema(), stato),
]  # fmt: skip
