"""Strumenti del server MCP mcp-protocollo (progettazione/aura_corrispondenza.md). Sola lettura.

- `cerca_corrispondenza`      scambi per contratto, verso, periodo e parole;
- `cronologia_contratto`      tutta la corrispondenza di un contratto in ordine di data, con le risposte collegate;
- `scheda_protocollo`         una registrazione collegata a un contratto di AURA;
- `verifica_protocollo`       il numero esiste nel protocollo? la data concorda? (in linea, senza oggetto né nomi);
- `lettere_senza_risposta`    lettere in ingresso o in uscita che nessuna lettera successiva cita;
- `stato_protocollo`          collegamento, ultimo giro, quante righe sono da verificare.

Il protocollo dell'ente contiene pratiche di cittadini, pazienti e dipendenti: gli strumenti mostrano solo ciò che è
collegato a un contratto. Di un numero qualsiasi si dice soltanto se esiste, mai di che cosa tratta.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common import atti_aura as aa
from common.corrispondenza import elenco as E
from common.corrispondenza import modelli as M
from common.mcp_server.protocollo import ErroreStrumento
from common.protocollo.maggioli import ErroreProtocollo, Protocollo
from common.ricerca_documenti import TUTTI, Permessi

AVVISO = ("Corrispondenza ricostruita dai documenti delle cartelle e, se collegato, dal protocollo: una lettera non archiviata e non "
          "collegata non compare. Le righe «da_verificare» hanno verso o data incerti.")  # fmt: skip


@dataclass
class Ambito:
    ente_id: str
    ente_codice: str
    dbn: AsyncSession | None = None
    protocollo: Callable[[M.ProtocolloImpostazioni], Protocollo | None] = lambda _imp: None


@dataclass
class Definizione:
    nome: str
    titolo: str
    descrizione: str
    schema: dict[str, Any]
    funzione: Callable[[AsyncSession, Ambito, dict[str, Any]], Awaitable[dict[str, Any]]]


def _permessi(amb: Ambito) -> Permessi:
    return Permessi(amb.ente_id, "", TUTTI)


async def _contratto(db: AsyncSession, amb: Ambito, codice: str) -> dict[str, Any]:
    if amb.dbn is None:
        raise ErroreStrumento("I contratti di AURA non sono disponibili per questo ente")
    from common.corrispondenza.aggiorna import dati_contratti

    cercato = codice.strip().upper()
    for i, d in (await dati_contratti(amb.dbn)).items():
        if cercato in ((d.codice or "").upper(), d.cig):
            return {"id": i, "codice": d.codice, "titolo": d.titolo, "operatore": d.operatore}
    raise ErroreStrumento(f"Nessun contratto di AURA con codice o CIG «{codice}»")


def _giorno(a: dict[str, Any], nome: str) -> date | None:
    try:
        return date.fromisoformat(a[nome]) if a.get(nome) else None
    except ValueError as e:
        raise ErroreStrumento(f"{nome}: data non valida, usare AAAA-MM-GG") from e


def _riga(r: dict[str, Any], per_id: dict[int, dict], etichette: dict[str, str] | None = None) -> dict[str, Any]:
    origine = per_id.get(r["in_risposta_a"])
    v = {"data": r["data_testo"], "verso": E.VERSI.get(r["verso"], "da verificare"), "protocollo": r["protocollo"], "corrispondente": r["corrispondente"],
         "oggetto": r["oggetto"], "in_risposta_a": (origine["protocollo"] or origine["data_testo"]) if origine else None,
         "documenti": [d["nome"] for d in r["documenti"]], "nel_protocollo": {M.TROVATO: True, M.NON_TROVATO: False}.get(r["esito_protocollo"]),
         "da_verificare": r["da_verificare"] or None, "contratto": (etichette or {}).get(r["contratto_id"])}  # fmt: skip
    return {k: x for k, x in v.items() if x not in (None, [], "")}


async def cerca_corrispondenza(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    contratto = await _contratto(db, amb, a["contratto"]) if a.get("contratto") else None
    verso = {"ingresso": "E", "uscita": "U", "interna": "I"}.get(a.get("verso") or "")
    limite = a.get("limite") or 50
    r = await E.elenco(db, _permessi(amb), contratto_id=contratto["id"] if contratto else None, verso=verso, dal=_giorno(a, "dal"),
                       al=_giorno(a, "al"), testo=a.get("testo"), massimo=E.MASSIMO if contratto else limite)  # fmt: skip
    etichette = {} if contratto or amb.dbn is None else {c["id"]: c["etichetta"] for c in await aa.contratti(db, amb.ente_id, dbn=amb.dbn) or []}
    per_id = {x["id"]: x for x in r["righe"]}
    return {"ente": amb.ente_codice, "contratto": contratto and contratto["codice"], "trovate": len(r["righe"]), "altre": r["limitato"] or len(r["righe"]) > limite,
            "corrispondenza": [_riga(x, per_id, etichette) for x in r["righe"][:limite]], "avviso": AVVISO}  # fmt: skip


async def cronologia_contratto(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    contratto = await _contratto(db, amb, a["contratto"])
    r = await E.elenco(db, _permessi(amb), contratto_id=contratto["id"])
    per_id = {x["id"]: x for x in r["righe"]}
    return {"ente": amb.ente_codice, **{k: v for k, v in contratto.items() if k != "id"}, "ingresso": r["conteggi"]["E"], "uscita": r["conteggi"]["U"],
            "da_verificare": r["da_verificare"], "corrispondenza": [_riga(x, per_id) for x in r["righe"][:500]],
            "troncata": len(r["righe"]) > 500, "avviso": AVVISO}  # fmt: skip


async def scheda_protocollo(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    righe = (await db.scalars(select(M.Corrispondenza).where(M.Corrispondenza.ente_id == amb.ente_id, M.Corrispondenza.anno == a["anno"],
                                                             M.Corrispondenza.numero == a["numero"], M.Corrispondenza.esclusa.is_(False)))).all()  # fmt: skip
    if not righe:
        raise ErroreStrumento(f"Il protocollo {a['numero']}/{a['anno']} non è collegato a nessun contratto di AURA: usa verifica_protocollo per "
                              "sapere se esiste")  # fmt: skip
    etichette = {} if amb.dbn is None else {c["id"]: c["etichetta"] for c in await aa.contratti(db, amb.ente_id, dbn=amb.dbn) or []}
    complete = await E._complete(db, amb.ente_id, list(righe))
    return {"ente": amb.ente_codice, "protocollo": f"{a['numero']}/{a['anno']}", "in_contratti": [
        _riga(x, {}, etichette) | {"allegati_nel_protocollo": [y["nome"] for y in x["allegati_protocollo"]], "riservato": x["riservato"]} for x in complete]}  # fmt: skip


async def verifica_protocollo(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    base = {"ente": amb.ente_codice, "protocollo": f"{a['numero']}/{a['anno']}"}
    giorno = _giorno(a, "data")
    imp = await M.impostazioni(db, amb.ente_id)
    try:
        p = amb.protocollo(imp) if imp is not None and imp.attivo else None
        if p is None:
            raise ErroreStrumento("Il collegamento al protocollo non è attivo: Archivi → Server MCP → Protocollo")
        r = await p.leggi(a["anno"], a["numero"])
    except ErroreProtocollo as e:  # non si sa: mai «non esiste»
        return base | {"avviso": f"Verifica non riuscita: {e}"}
    collegato = await db.scalar(select(func.count(M.Corrispondenza.id)).where(M.Corrispondenza.ente_id == amb.ente_id, M.Corrispondenza.anno == a["anno"],
                                                                              M.Corrispondenza.numero == a["numero"]))  # fmt: skip
    if r is None:
        return base | {"esiste": False}
    esito = base | {"esiste": True, "data": r.data.date().isoformat() if r.data else None, "verso": E.VERSI.get(r.verso), "collegato_a_un_contratto": bool(collegato)}
    if giorno and r.data:
        esito["data_concorda"] = r.data.date() == giorno
    return esito


async def lettere_senza_risposta(db: AsyncSession, amb: Ambito, a: dict[str, Any]) -> dict[str, Any]:
    contratto = await _contratto(db, amb, a["contratto"])
    r = await E.elenco(db, _permessi(amb), contratto_id=contratto["id"])
    verso = {"ingresso": "E", "uscita": "U"}[a.get("verso") or "ingresso"]
    limite = (date.today() - timedelta(days=a.get("giorni") or 0)).isoformat()
    senza = [x for x in r["righe"] if x["verso"] == verso and not x["risposte"] and (x["data"] or "9") <= limite]
    return {"ente": amb.ente_codice, "contratto": contratto["codice"], "trovate": len(senza), "lettere": [_riga(x, {}) for x in senza[:200]],
            "avviso": "Una risposta si riconosce solo se cita il numero di protocollo della lettera: controllare prima di dire che manca. " + AVVISO}  # fmt: skip


async def stato_protocollo(db: AsyncSession, amb: Ambito, _a: dict[str, Any]) -> dict[str, Any]:
    imp = await M.impostazioni(db, amb.ente_id)
    K = M.Corrispondenza
    esiti = dict((await db.execute(select(K.esito_protocollo, func.count(K.id)).where(K.ente_id == amb.ente_id, K.esclusa.is_(False))
                                   .group_by(K.esito_protocollo))).tuples().all())  # fmt: skip
    return {"ente": amb.ente_codice, "collegamento_attivo": bool(imp and imp.attivo and imp.url), "ultimo_giro": imp.ultimo_giro.isoformat() if imp and imp.ultimo_giro else None,
            "messaggio": imp.messaggio if imp else None, "scambi": sum(esiti.values()), "trovati_nel_protocollo": esiti.get(M.TROVATO, 0),
            "non_trovati": esiti.get(M.NON_TROVATO, 0), "non_concordanti": esiti.get(M.DIVERSO, 0), "avviso": AVVISO}  # fmt: skip


def _schema(proprieta: dict[str, Any], *obbligatori: str) -> dict[str, Any]:
    return {"type": "object", "properties": proprieta, "required": list(obbligatori), "additionalProperties": False}


_CONTRATTO = {"type": "string", "description": "Codice del contratto in AURA (es. 25L07) o CIG", "minLength": 3, "maxLength": 20}
_ANNO = {"type": "integer", "minimum": 1990, "maximum": 2100}
_NUMERO = {"type": "integer", "minimum": 1, "maximum": 99999999}
_DATA = {"type": "string", "description": "AAAA-MM-GG", "maxLength": 10}

STRUMENTI = [
    Definizione("cerca_corrispondenza", "Cerca nella corrispondenza", "Lettere, PEC ed e-mail dei contratti, in ingresso e in uscita, per contratto, verso, "
                "periodo e parole di oggetto, corrispondente, numero di protocollo o nome del file.",
                _schema({"contratto": _CONTRATTO, "verso": {"type": "string", "enum": ["ingresso", "uscita", "interna"]}, "dal": _DATA, "al": _DATA,
                         "testo": {"type": "string", "maxLength": 200}, "limite": {"type": "integer", "minimum": 1, "maximum": 200}}), cerca_corrispondenza),
    Definizione("cronologia_contratto", "Corrispondenza di un contratto", "Tutti gli scambi di un contratto in ordine di data, con protocollo, mittente o "
                "destinatario, oggetto, file e la lettera a cui rispondono.", _schema({"contratto": _CONTRATTO}, "contratto"), cronologia_contratto),
    Definizione("scheda_protocollo", "Registrazione di protocollo", "Dati di un numero di protocollo collegato a un contratto di AURA.",
                _schema({"anno": _ANNO, "numero": _NUMERO}, "anno", "numero"), scheda_protocollo),
    Definizione("verifica_protocollo", "Verifica un numero di protocollo", "Chiede al protocollo se il numero esiste e se la data concorda. Non dice di che cosa tratta.",
                _schema({"anno": _ANNO, "numero": _NUMERO, "data": _DATA}, "anno", "numero"), verifica_protocollo),
    Definizione("lettere_senza_risposta", "Lettere senza risposta", "Lettere di un contratto (ricevute, o inviate con verso «uscita») che nessuna lettera successiva cita.",
                _schema({"contratto": _CONTRATTO, "verso": {"type": "string", "enum": ["ingresso", "uscita"]},
                         "giorni": {"type": "integer", "minimum": 0, "maximum": 3650, "description": "solo quelle di almeno tanti giorni fa"}}, "contratto"), lettere_senza_risposta),
    Definizione("stato_protocollo", "Stato del collegamento", "Collegamento al protocollo, ultimo aggiornamento, righe trovate e da verificare.", _schema({}), stato_protocollo),
]  # fmt: skip
