"""Strumenti MCP di AURA (progettazione/aura_mcp.md): funzioni B3, B4 e A3 della relazione rev. 2.

Tutti di sola lettura. Ogni strumento dichiara le voci del menu che servono (basta «Mostra» su una);
li esegue routers/mcp.py dentro una richiesta in cui `g.utente` e `g.ente` sono l'utente della chiave
e il suo ente, così valgono le stesse regole dell'interfaccia (ambito di «I miei atti» per gli atti,
ente dei dati, norme manuali dell'ente). Ogni risultato riporta `fonte` e `data_ora`.

- libreria normativa: articolo_vigente, verifica_riferimento;
- patrimonio: cerca_sedi, sede; contratti e atti: contratto, atti_del_contratto;
- calcoli (common/calcoli): calcola_termine, revisione_prezzi, energia_fasce, converti_gas, converti;
- fonti esterne (common/fonti_esterne): eurlex_atto, eurlex_cerca, giustizia_amministrativa_cerca.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import httpx
from sqlalchemy import func, or_, select

import ambito_bozze as ab
from deps import db, db_dati, ente, ente_id, ente_dei_dati, impostazioni, risorse, utente
from common import atti_aura as aa
from common.calcoli import ErroreCalcolo
from common.calcoli import conversioni, energia, revisione_prezzi, termini
from common.estrazione import estrai_riferimenti
from common.fonti_esterne import eurlex, openga
from common.fonti_esterne.rete import FonteNonRaggiunta
from common.libreria import articolo_alla_data, trova_partizione
from common.mcp_server.protocollo import ErroreStrumento, FonteNonDisponibile, Strumento
from common.models import Bozza, Fase, Modulo, NormaAtto, Ruolo, User
from common.dati_ente import scrittura
from common.dati_ente.db import colonne_presenti
from common.dati_ente.modelli import Comune, Contratto, Padiglione, Sede
from common.normattiva import ATTRIBUZIONE, AttoNonTrovato, NormattivaError, RisultatoAmbiguo, Urn
from common.normattiva.citazioni import citazione_riferimento
from common.normattiva.urn import AUTORITA_LOCALE, e_manuale
from common.patrimonio import tabelle
from common.patrimonio.in_costruzione import NOTA as NOTA_COSTRUZIONE
from common.patrimonio.in_costruzione import NOTA_PADIGLIONE
from common.patrimonio.in_costruzione import segnata
# _risolvi_urn: la stessa risoluzione degli estremi incompleti («d.lgs. 36/2023») della verifica degli atti
from common.verifica import _risolvi_urn, abrogazione, verifica_riferimenti

MAX_TESTO_ARTICOLO = 30_000
MAX_TESTO_VERIFICA = 5_000
MAX_SEDI = 25
MAX_ATTI = 100

HTTP_FONTI: httpx.AsyncClient | None = None  # i test lo sostituiscono con risposte registrate

FONTE_NORMATTIVA = {"nome": "Normattiva (libreria normativa di AURA)", "licenza": "CC BY 4.0",
                    "attribuzione": ATTRIBUZIONE, "url": "https://www.normattiva.it"}
FONTE_PATRIMONIO = {"nome": "AURA – Patrimonio (sedi, catasto e padiglioni dell'ente)"}
FONTE_CONTRATTI = {"nome": "AURA – Contratti (contratti dell'ente)"}
FONTE_ATTI = {"nome": "AURA – I miei atti (bozze degli atti)"}
FONTE_CALCOLI = {"nome": "AURA – calcoli deterministici (common/calcoli, senza IA)"}
FONTE_EURLEX = {"nome": eurlex.NOME, "licenza": eurlex.LICENZA, "url": "https://eur-lex.europa.eu"}
FONTE_OPENGA = {"nome": openga.NOME, "licenza": openga.LICENZA, "url": openga.BASE}


def _ora() -> str:
    return datetime.now(impostazioni().tz).replace(microsecond=0).isoformat()


def _oggi() -> date:
    return datetime.now(impostazioni().tz).date()


def _con_fonte(dati: dict[str, Any], fonte: dict[str, Any]) -> dict[str, Any]:
    return {**dati, "fonte": fonte, "data_ora": _ora()}


def _data(valore: str | None, nome: str = "data") -> date:
    if not valore:
        return _oggi()
    try:
        return date.fromisoformat(str(valore).strip()[:10])
    except ValueError as e:
        raise ErroreStrumento(f"{nome}: data non valida (AAAA-MM-GG)") from e


def _link_normattiva(urn_atto: str, articolo: str | None, giorno: date) -> str | None:
    if e_manuale(urn_atto):
        return None
    try:
        u = Urn.parse(urn_atto)
    except ValueError:
        return None
    if articolo:
        u = u.con_articolo(articolo)
    return f"https://www.normattiva.it/uri-res/N2Ls?{u.alla_data(giorno)}"


# --- libreria normativa ---------------------------------------------------------------------------------


def _urn_dell_ente(u: Urn) -> None:
    """Le norme inserite a mano sono visibili solo all'ente che le ha caricate (come routers/norme.py)."""
    if e_manuale(u.atto) and u.autorita != f"{AUTORITA_LOCALE}.{ente().codice}":
        raise ErroreStrumento("Norma non trovata")


async def _da_estremi(estremi: str, giorno: date) -> tuple[str, str, str | None, str | None]:
    """(urn dell'atto, articolo, comma, lettera) dagli estremi scritti (es. «art. 50, comma 1, lett. b),
    d.lgs. 36/2023»), con il riconoscimento delle citazioni della verifica degli atti."""
    trovati = estrai_riferimenti(estremi)
    if not trovati:
        raise ErroreStrumento("Estremi non riconosciuti: indicare ad es. «art. 50 d.lgs. 36/2023» o l'URN")
    rif = trovati[0]
    if not rif.articolo:
        raise ErroreStrumento("Negli estremi manca l'articolo (es. «art. 50 del d.lgs. 36/2023»)")
    try:
        urn = await _risolvi_urn(db(), risorse().normattiva, rif, giorno)
    except AttoNonTrovato as e:
        raise ErroreStrumento("Atto non trovato su Normattiva") from e
    except NormattivaError as e:
        raise FonteNonDisponibile(f"Normattiva non raggiunta: {e}") from e
    return urn, rif.articolo, rif.comma, rif.lettera


async def articolo_vigente(a: dict[str, Any]) -> dict[str, Any]:
    giorno = _data(a.get("data"))
    comma, lettera = a.get("comma"), a.get("lettera")
    if a.get("urn"):
        try:
            u = Urn.parse(a["urn"])
        except ValueError as e:
            raise ErroreStrumento(str(e)) from e
        if not u.articolo:
            raise ErroreStrumento("Nell'URN manca l'articolo (~artN)")
        urn_atto, articolo = u.atto, u.articolo
    elif a.get("estremi"):
        urn_atto, articolo, c2, l2 = await _da_estremi(a["estremi"], giorno)
        comma, lettera = comma or c2, lettera or l2
    else:
        raise ErroreStrumento("Indicare l'URN (con ~artN) oppure gli estremi dell'articolo")
    _urn_dell_ente(Urn.parse(urn_atto))
    sessione = db()
    try:
        versione = await articolo_alla_data(sessione, risorse().normattiva, urn_atto, articolo, giorno)
    except AttoNonTrovato as e:
        raise ErroreStrumento(f"Articolo non trovato o non vigente al {giorno:%d/%m/%Y}") from e
    except RisultatoAmbiguo as e:
        raise ErroreStrumento("Più testi corrispondenti su Normattiva: indicare l'URN completa") from e
    except NormattivaError as e:
        raise FonteNonDisponibile(f"Normattiva non raggiunta: {e}") from e
    atto = await sessione.get(NormaAtto, urn_atto)
    trovato, testo = trova_partizione(versione.struttura_json or {}, comma, lettera)
    if not trovato:
        raise ErroreStrumento(f"Il comma o la lettera indicati non esistono nel testo vigente al {giorno:%d/%m/%Y}")
    avvisi = []
    if dicitura := abrogazione(testo):
        avvisi.append(f"Norma abrogata al {giorno:%d/%m/%Y}: {dicitura}")
    testo = testo or ""
    if len(testo) > MAX_TESTO_ARTICOLO:
        testo = testo[:MAX_TESTO_ARTICOLO]
        avvisi.append(f"Testo troncato ai primi {MAX_TESTO_ARTICOLO} caratteri: leggerlo per intero su Normattiva")
    manuale = e_manuale(urn_atto)
    return _con_fonte({
        "urn_atto": urn_atto,
        "urn": str(Urn.parse(urn_atto).con_articolo(articolo)),
        "citazione": citazione_riferimento(urn_atto, articolo, comma, lettera),
        "titolo_atto": atto.titolo if atto else None,
        "articolo": articolo, "comma": comma, "lettera": lettera,
        "rubrica": versione.rubrica,
        "data_richiesta": giorno.isoformat(),
        "vigenza_inizio": versione.vigenza_inizio and versione.vigenza_inizio.isoformat(),
        "vigenza_fine": versione.vigenza_fine and versione.vigenza_fine.isoformat(),
        "abrogato": bool(avvisi and avvisi[0].startswith("Norma abrogata")),
        "testo": testo,
        "avvisi": avvisi,
        "link": _link_normattiva(urn_atto, articolo, giorno),
    }, {"nome": "Norma inserita manualmente dall'ente (libreria di AURA)"} if manuale else FONTE_NORMATTIVA)  # fmt: skip


async def verifica_riferimento(a: dict[str, Any]) -> dict[str, Any]:
    testo = (a.get("testo") or "").strip()
    if not testo:
        raise ErroreStrumento("Indicare il testo con i riferimenti normativi")
    if len(testo) > MAX_TESTO_VERIFICA:
        raise ErroreStrumento(f"Testo troppo lungo: al massimo {MAX_TESTO_VERIFICA} caratteri")
    giorno = _data(a.get("data"))
    riferimenti = await verifica_riferimenti(db(), risorse().normattiva, testo, giorno, ente_id())
    uscita = [{k: r.get(k) for k in ("testo", "citazione", "urn_atto", "articolo", "comma", "lettera", "esito",
                                     "vigenza_inizio", "vigenza_fine", "avvisi", "titolo_atto", "nel_complesso")
               if r.get(k) is not None} for r in riferimenti]  # fmt: skip
    for r in uscita:
        if r.get("urn_atto"):
            r["link"] = _link_normattiva(r["urn_atto"], r.get("articolo"), giorno)
    return _con_fonte({
        "data": giorno.isoformat(),
        "riferimenti": uscita,
        "esiti_possibili": {"VIGENTE": "esiste ed è vigente", "PARTIZIONE_INESISTENTE": "comma o lettera inesistenti",
                            "NON_TROVATO": "norma non trovata o non vigente alla data", "ABROGATO": "abrogata",
                            "ERRORE_VERIFICA": "verifica non riuscita (fonte non raggiunta o risultato ambiguo)"},
        "nota": "Verifica formale (esistenza, vigenza, comma, lettera) come in Controllo atti, senza IA."
                + ("" if uscita else " Nessun riferimento normativo riconosciuto nel testo."),
    }, FONTE_NORMATTIVA)  # fmt: skip


# --- patrimonio -------------------------------------------------------------------------------------------


def _richiede_dati() -> None:
    if not ente_dei_dati():
        raise ErroreStrumento("Dati del patrimonio e dei contratti non disponibili per questo ente")


_CAMPI_SEDE = ("codice", "denominazione", "tipo", "categoria", "destinazione", "indirizzo", "localita", "possesso",
               "dismessa", "in_costruzione", "fine_lavori_prevista", "in_manutenzione")


async def cerca_sedi(a: dict[str, Any]) -> dict[str, Any]:
    _richiede_dati()
    testo = " ".join((a.get("testo") or "").split())
    comune = " ".join((a.get("comune") or "").split())
    if len(testo) < 2 and len(comune) < 2:
        raise ErroreStrumento("Indicare almeno due caratteri del testo o del comune")
    s = db_dati()
    presenti = set(await colonne_presenti(s, Sede))
    q = await scrittura.seleziona(s, Sede)
    if testo:
        simile = f"%{testo.lower()}%"
        colonne = [getattr(Sede, c) for c in ("codice", "denominazione", "indirizzo", "localita", "destinazione")
                   if c in presenti]  # fmt: skip
        q = q.where(or_(*[func.lower(c).like(simile) for c in colonne]))
    comuni = {c.id: c for c in await s.scalars(await scrittura.seleziona(s, Comune, anche_chiusi=True))}
    if comune:
        ids = [i for i, c in comuni.items() if comune.lower() in (c.denominazione or "").lower()]
        q = q.where(Sede.comune_id.in_(ids or [-1]))
    totale = await scrittura.conta(s, q)
    sedi = (await s.scalars(q.order_by(Sede.codice).limit(MAX_SEDI))).all()
    righe = []
    for o in sedi:
        r = tabelle.riga(o, presenti)
        voce = {k: r.get(k) for k in _CAMPI_SEDE if k in r}
        c = comuni.get(getattr(o, "comune_id", None)) if "comune_id" in presenti else None
        voce["comune"] = c.denominazione if c else None
        righe.append(voce)
    return _con_fonte({"totale": totale, "sedi": righe,
                       "nota": f"Al massimo {MAX_SEDI} sedi: restringere la ricerca se il totale è maggiore."
                       if totale > MAX_SEDI else None}, FONTE_PATRIMONIO)  # fmt: skip


async def sede(a: dict[str, Any]) -> dict[str, Any]:
    _richiede_dati()
    codice = (a.get("codice") or "").strip().upper()
    s = db_dati()
    presenti = set(await colonne_presenti(s, Sede))
    o = (await s.scalars((await scrittura.seleziona(s, Sede, anche_chiusi=True)).where(Sede.codice == codice))).first()
    if o is None:
        raise ErroreStrumento(f"Sede {codice} non trovata")
    riga = tabelle.riga(o, presenti)
    for campo in ("uuid", "creato_da", "modificato_da", "bitrix_id"):
        riga.pop(campo, None)
    if "comune_id" in presenti and o.comune_id:
        c = await scrittura.leggi(s, Comune, o.comune_id)
        riga["comune"] = c.denominazione if c else None
    q = (await scrittura.seleziona(s, Padiglione)).where(Padiglione.sede_id == o.id).order_by(Padiglione.codice)
    pad_presenti = set(await colonne_presenti(s, Padiglione))
    padiglioni = [{k: v for k, v in tabelle.riga(p, pad_presenti).items() if k in ("codice", "nome", "descrizione",
                                                                                   "indirizzo", "localita", "in_costruzione",
                                                                                   "fine_lavori_prevista")}
                  for p in (await s.scalars(q.limit(200))).all()]  # fmt: skip
    chiusa = getattr(o, "valido_al", None) is not None and o.valido_al <= date.today()
    return _con_fonte({"sede": riga, "padiglioni": padiglioni, "chiusa": chiusa,
                       **({"nota": NOTA_COSTRUZIONE} if segnata(o) else
                          {"nota": NOTA_PADIGLIONE} if any(p.get("in_costruzione") for p in padiglioni) else {})}, FONTE_PATRIMONIO)


# --- contratti e atti -------------------------------------------------------------------------------------


async def _contratto_per_codice(codice: str) -> Contratto:
    _richiede_dati()
    c = (codice or "").strip().upper()
    s = db_dati()
    o = (await s.scalars((await scrittura.seleziona(s, Contratto, anche_chiusi=True)).where(Contratto.codice == c))).first()
    if o is None:
        raise ErroreStrumento(f"Contratto {c} non trovato")
    return o


async def contratto(a: dict[str, Any]) -> dict[str, Any]:
    from routers.contratti import _Nomi, _vista_contratto  # stessa vista della scheda di Contratti

    c = await _contratto_per_codice(a.get("codice"))
    padre = await scrittura.leggi(db_dati(), Contratto, c.padre_id) if c.padre_id else None
    nomi = await _Nomi.carica([c] + ([padre] if padre else []))
    vista = _vista_contratto(c, nomi)
    for campo in ("uuid", "bitrix_id", "creato_da", "modificato_da", "parent_id", "tipo_id", "oggetto",
                  "importo_contrattuale", "codice_appalti_aura_id", "schede"):
        vista.pop(campo, None)  # nomi tenuti per la vecchia app e campi tecnici
    vista["padre"] = {"codice": padre.codice, "titolo": padre.titolo} if padre else None
    return _con_fonte({"contratto": vista}, FONTE_CONTRATTI)


async def atti_del_contratto(a: dict[str, Any]) -> dict[str, Any]:
    c = await _contratto_per_codice(a.get("codice"))
    sessione = db()
    ambito = await ab.ambito(sessione)
    query = select(Bozza).where(Bozza.ente_id == ente_id(), Bozza.contratto_id == str(c.id))
    condizione, _ = await ab.filtro_visibili(sessione, ambito)
    if condizione is not None:
        query = query.where(condizione)
    bozze = list((await sessione.scalars(query.order_by(Bozza.updated_at.desc()).limit(MAX_ATTI))).unique().all())
    fasi = {f.id: f for f in await aa.fasi_ente(sessione, ente_id(), anche_inattive=True)}
    autori_id = {b.owner_id for b in bozze}
    autori = {u.id: u.nome_completo or u.username
              for u in (await sessione.scalars(select(User).where(User.id.in_(autori_id)))).all()} if autori_id else {}
    atti = []
    for b in bozze:
        f: Fase | None = fasi.get(b.fase_id) if b.fase_id else None
        atti.append({
            "oggetto": b.oggetto, "modello": b.modello.titolo if b.modello else None,
            "tipologia_atto": b.tipologia_atto, "fase": f"{f.codice} {f.nome}" if f else None,
            "data_adozione_prevista": b.data_adozione_prevista and b.data_adozione_prevista.isoformat(),
            "aggiornato_il": b.updated_at and b.updated_at.isoformat(timespec="minutes"),
            "autore": autori.get(b.owner_id), "proprio": b.owner_id == utente().id,
            "ultimo_file": b.ultimo_file,
        })  # fmt: skip
    regola = {aa.AMBITO_TUTTI: "tutti gli atti dell'ente", aa.AMBITO_RUP: "gli atti dei contratti di cui sei RUP "
              "o assistente al RUP e i tuoi", aa.AMBITO_PROPRI: "solo i tuoi atti"}[ambito.modalita]  # fmt: skip
    return _con_fonte({"contratto": {"codice": c.codice, "titolo": c.titolo}, "atti": atti,
                       "visibilita": f"Come in «I miei atti»: vedi {regola}."}, FONTE_ATTI)  # fmt: skip


# --- calcoli ----------------------------------------------------------------------------------------------


def _calcolo(funzione, **parametri) -> dict[str, Any]:
    try:
        return _con_fonte(funzione(**parametri), FONTE_CALCOLI)
    except ErroreCalcolo as e:
        raise ErroreStrumento(str(e)) from e


async def calcola_termine(a: dict[str, Any]) -> dict[str, Any]:
    return _calcolo(termini.calcola_termine, data_inizio=_data(a.get("data_inizio"), "data_inizio"),
                    giorni=a.get("giorni"), tipo=a.get("tipo") or "naturali",
                    regola_scadenza_festiva=a.get("regola_scadenza_festiva", True),
                    sabato_lavorativo=a.get("sabato_lavorativo", False), patrono=a.get("santo_patrono"),
                    sospensione_feriale=a.get("sospensione_feriale", False))  # fmt: skip


async def calcola_revisione_prezzi(a: dict[str, Any]) -> dict[str, Any]:
    return _calcolo(revisione_prezzi.revisione_prezzi, importo=a.get("importo"), indice_base=a.get("indice_base"),
                    indice_corrente=a.get("indice_corrente"), tipo=a.get("tipo") or "lavori", soglia=a.get("soglia"),
                    quota=a.get("quota"))  # fmt: skip


async def calcola_energia_fasce(a: dict[str, Any]) -> dict[str, Any]:
    return _calcolo(energia.energia_fasce, serie=a.get("serie"), minuti=a.get("minuti") or 15,
                    riferimento=a.get("riferimento") or "inizio", numerazione_ore=a.get("numerazione_ore") or "1-24",
                    unita=a.get("unita") or "kWh")  # fmt: skip


async def calcola_converti_gas(a: dict[str, Any]) -> dict[str, Any]:
    return _calcolo(conversioni.converti_gas, pcs_kwh_per_smc=a.get("pcs_kwh_per_smc"), smc=a.get("smc"),
                    kwh=a.get("kwh"), fonte_coefficiente=a.get("fonte_coefficiente"))  # fmt: skip


async def calcola_converti(a: dict[str, Any]) -> dict[str, Any]:
    return _calcolo(conversioni.converti, valore=a.get("valore"), coefficiente=a.get("coefficiente"),
                    unita_da=a.get("unita_da"), unita_a=a.get("unita_a"),
                    fonte_coefficiente=a.get("fonte_coefficiente"))  # fmt: skip


# --- fonti esterne ----------------------------------------------------------------------------------------


async def _con_http(funzione, *args):
    try:
        if HTTP_FONTI is not None:
            return await funzione(HTTP_FONTI, *args)
        async with httpx.AsyncClient() as client:
            return await funzione(client, *args)
    except FonteNonRaggiunta as e:
        raise FonteNonDisponibile(f"Fonte non raggiunta: {e.fonte} ({e.motivo}). Nessun risultato inventato: "
                                  "riprovare più tardi o consultare il portale.") from e
    except ValueError as e:
        raise ErroreStrumento(str(e)) from e


async def eurlex_atto(a: dict[str, Any]) -> dict[str, Any]:
    return _con_fonte(await _con_http(eurlex.atto, a.get("celex")), FONTE_EURLEX)


async def eurlex_cerca(a: dict[str, Any]) -> dict[str, Any]:
    return _con_fonte(await _con_http(eurlex.cerca, a.get("testo"), a.get("tipo"), a.get("limite") or 10), FONTE_EURLEX)


async def giustizia_amministrativa_cerca(a: dict[str, Any]) -> dict[str, Any]:
    return _con_fonte(await _con_http(openga.cerca, a.get("testo"), a.get("anno"), a.get("sede"),
                                      a.get("limite") or 10), FONTE_OPENGA)  # fmt: skip


# --- elenco ----------------------------------------------------------------------------------------------

_DATA = {"type": "string", "description": "Data AAAA-MM-GG (predefinita: oggi)", "maxLength": 10}


def _schema(proprieta: dict[str, Any], obbligatori: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"type": "object", "properties": proprieta, "required": list(obbligatori), "additionalProperties": False}


VOCI_LIBRERIA = ("atti.libreria", "atti.controllo", "atti.assistente")
VOCI_CALCOLI = ("strumenti",)
VOCI_ENERGIA = ("energia", "strumenti")

STRUMENTI: list[Strumento] = [
    Strumento(
        "articolo_vigente", "Articolo vigente",
        "Testo di un articolo di legge vigente alla data, dalla libreria normativa di AURA (Normattiva, CC BY 4.0): "
        "URN, intervallo di vigenza, avviso se abrogato. Indicare l'URN NIR con l'articolo "
        "(urn:nir:stato:decreto.legislativo:2023-03-31;36~art50) oppure gli estremi (es. «art. 50, comma 1, d.lgs. "
        "36/2023»).",
        _schema({"urn": {"type": "string", "maxLength": 300}, "estremi": {"type": "string", "maxLength": 300},
                 "comma": {"type": "string", "maxLength": 20}, "lettera": {"type": "string", "maxLength": 10},
                 "data": _DATA}),
        articolo_vigente, voci=VOCI_LIBRERIA, modulo=Modulo.REDAZIONE),
    Strumento(
        "verifica_riferimento", "Verifica dei riferimenti normativi",
        "Verifica formale dei riferimenti normativi citati in un testo (esistenza, vigenza alla data, comma, "
        "lettera), come in Controllo atti, senza IA. Esiti: VIGENTE, PARTIZIONE_INESISTENTE, NON_TROVATO, ABROGATO, "
        "ERRORE_VERIFICA.",
        _schema({"testo": {"type": "string", "maxLength": MAX_TESTO_VERIFICA}, "data": _DATA}, ("testo",)),
        verifica_riferimento, voci=VOCI_LIBRERIA, modulo=Modulo.REDAZIONE),
    Strumento(
        "cerca_sedi", "Cerca sedi",
        "Sedi del patrimonio dell'ente (codice, es. 1OSP, denominazione, indirizzo, comune) che contengono il testo "
        "nel codice, nel nome, nell'indirizzo o nella località; comune facoltativo.",
        _schema({"testo": {"type": "string", "maxLength": 100}, "comune": {"type": "string", "maxLength": 100}}),
        cerca_sedi, voci=("patrimonio.sedi",)),
    Strumento(
        "sede", "Scheda della sede",
        "Scheda di una sede del patrimonio per codice (es. 1OSP): dati, comune e padiglioni.",
        _schema({"codice": {"type": "string", "maxLength": 10}}, ("codice",)),
        sede, voci=("patrimonio.sedi",)),
    Strumento(
        "contratto", "Scheda del contratto",
        "Scheda di un contratto per codice (AAXNN es. 25L07, AQNN, AQNNCANN, GSNN, gara AAGNN es. 27G01): titolo, fase, operatore, importo, CIG, CUP, RUP, "
        "date, codice degli appalti.",
        _schema({"codice": {"type": "string", "maxLength": 10}}, ("codice",)),
        contratto, voci=("contratti.contratti",)),
    Strumento(
        "atti_del_contratto", "Atti del contratto",
        "Atti (bozze di «I miei atti») collegati a un contratto per codice (AAXNN, AQNN, GSNN, AAGNN...), con le stesse regole di "
        "visibilità dell'interfaccia (Admin e Amministrativi tutti, il RUP e il suo assistente quelli dei loro contratti, gli altri i "
        "propri).",
        _schema({"codice": {"type": "string", "maxLength": 10}}, ("codice",)),
        atti_del_contratto, voci=("atti.miei_atti",), ruoli=(Ruolo.REDATTORE,), modulo=Modulo.REDAZIONE),
    Strumento(
        "calcola_termine", "Calcolo di un termine",
        "Scadenza di un termine a giorni naturali o lavorativi: giorno iniziale escluso, proroga al primo giorno "
        "lavorativo se scade in un giorno festivo (festività nazionali, dal 2026 anche il 4 ottobre), santo patrono "
        "facoltativo (GG/MM), sabato lavorativo o no, sospensione feriale di agosto solo se chiesta. Calcolo di "
        "supporto: verificare.",
        _schema({"data_inizio": {"type": "string", "maxLength": 10, "description": "AAAA-MM-GG, giorno dell'evento"},
                 "giorni": {"type": "integer", "minimum": 1, "maximum": termini.MAX_GIORNI},
                 "tipo": {"type": "string", "enum": ["naturali", "lavorativi"]},
                 "regola_scadenza_festiva": {"type": "boolean"}, "sabato_lavorativo": {"type": "boolean"},
                 "santo_patrono": {"type": "string", "maxLength": 5, "description": "GG/MM, es. 24/06"},
                 "sospensione_feriale": {"type": "boolean"}}, ("data_inizio", "giorni")),
        calcola_termine, voci=VOCI_CALCOLI),
    Strumento(
        "revisione_prezzi", "Revisione prezzi (art. 60 D.Lgs. 36/2023)",
        "Variazione percentuale tra due indici e importo riconosciuto oltre la soglia: lavori soglia 3% e quota 90%, "
        "servizi e forniture 5% e 80% (art. 60 D.Lgs. 36/2023 come modificato dal D.Lgs. 209/2024), modificabili. "
        "Indice e modalità (Allegato II.2-bis) li sceglie il RUP. Soglia e quota come frazione (0.03) o percentuale "
        "(3). Calcolo di supporto: verificare.",
        _schema({"importo": {"type": ["number", "string"]}, "indice_base": {"type": ["number", "string"]},
                 "indice_corrente": {"type": ["number", "string"]},
                 "tipo": {"type": "string", "enum": ["lavori", "servizi_forniture"]},
                 "soglia": {"type": ["number", "string"]}, "quota": {"type": ["number", "string"]}},
                ("importo", "indice_base", "indice_corrente")),
        calcola_revisione_prezzi, voci=VOCI_CALCOLI),
    Strumento(
        "energia_fasce", "Consumi per fasce ARERA",
        "Ripartizione di una serie oraria o quartoraria di consumi nelle fasce ARERA F1, F2, F3. Ogni riga: "
        "{data_ora: 'AAAA-MM-GGTHH:MM' (inizio dell'intervallo, ora locale), valore} oppure {data, ora (1-24, ora 1 = "
        "00-01), valore}. Festivi nazionali come nel calcolo dei termini. Calcolo di supporto: verificare.",
        _schema({"serie": {"type": "array", "maxItems": energia.MAX_RIGHE},
                 "minuti": {"type": "integer", "enum": [15, 60]},
                 "riferimento": {"type": "string", "enum": ["inizio", "fine"]},
                 "numerazione_ore": {"type": "string", "enum": ["1-24", "0-23"]},
                 "unita": {"type": "string", "maxLength": 20}}, ("serie",)),
        calcola_energia_fasce, voci=VOCI_ENERGIA),
    Strumento(
        "converti_gas", "Conversione del gas (Smc ↔ kWh)",
        "Smc → kWh (o kWh → Smc) con il potere calorifico superiore passato come parametro (kWh/Smc, es. quello "
        "della bolletta): nessun valore predefinito.",
        _schema({"pcs_kwh_per_smc": {"type": ["number", "string"]}, "smc": {"type": ["number", "string"]},
                 "kwh": {"type": ["number", "string"]}, "fonte_coefficiente": {"type": "string", "maxLength": 200}},
                ("pcs_kwh_per_smc",)),
        calcola_converti_gas, voci=VOCI_ENERGIA),
    Strumento(
        "converti", "Conversione con coefficiente",
        "Conversione generica valore × coefficiente, con le unità e la fonte del coefficiente indicate da chi chiede "
        "(nessun coefficiente predefinito).",
        _schema({"valore": {"type": ["number", "string"]}, "coefficiente": {"type": ["number", "string"]},
                 "unita_da": {"type": "string", "maxLength": 30}, "unita_a": {"type": "string", "maxLength": 30},
                 "fonte_coefficiente": {"type": "string", "maxLength": 200}},
                ("valore", "coefficiente", "unita_da", "unita_a")),
        calcola_converti, voci=VOCI_ENERGIA),
    Strumento(
        "eurlex_atto", "EUR-Lex: atto per CELEX",
        "Metadati di un atto dell'Unione europea per numero CELEX (es. 32016R0679): titolo in italiano, data, tipo, "
        "in vigore, ELI e link a EUR-Lex (endpoint SPARQL di CELLAR). Se la fonte non risponde lo dice.",
        _schema({"celex": {"type": "string", "maxLength": 40}}, ("celex",)),
        eurlex_atto, voci=VOCI_LIBRERIA, esterno=True),
    Strumento(
        "eurlex_cerca", "EUR-Lex: ricerca",
        "Atti dell'Unione europea con tutte le parole nel titolo italiano, dal più recente; tipo facoltativo: "
        f"{', '.join(eurlex.TIPI)}.",
        _schema({"testo": {"type": "string", "maxLength": 200}, "tipo": {"type": "string", "enum": list(eurlex.TIPI)},
                 "limite": {"type": "integer", "minimum": 1, "maximum": eurlex.MAX_RISULTATI}}, ("testo",)),
        eurlex_cerca, voci=VOCI_LIBRERIA, esterno=True),
    Strumento(
        "giustizia_amministrativa_cerca", "Giustizia amministrativa: sentenze (OpenGA)",
        "Sentenze di TAR e Consiglio di Stato dagli open data OpenGA (CC BY 4.0): ricerca nei METADATI (oggetto del "
        "ricorso, esito, numeri, date), non nel testo delle sentenze. Sede: codice o parte del nome (es. «tar-lazio-roma», "
        "«cds»); senza sede quelle predefinite dell'installazione (il TAR della regione dell'ente e il Consiglio di "
        "Stato, oppure solo il Consiglio di Stato). Anno facoltativo.",
        _schema({"testo": {"type": "string", "maxLength": 200}, "anno": {"type": "integer", "minimum": 2000,
                                                                          "maximum": 2100},
                 "sede": {"type": "string", "maxLength": 60},
                 "limite": {"type": "integer", "minimum": 1, "maximum": openga.MAX_RISULTATI}}, ("testo",)),
        giustizia_amministrativa_cerca, voci=VOCI_LIBRERIA, esterno=True),
]

ISTRUZIONI = (
    "Strumenti di sola lettura dell'ufficio tecnico dell'ente (AURA). Ogni risultato riporta la fonte e la data/ora: "
    "citale. I calcoli sono di supporto e vanno verificati. Se una fonte esterna non risponde lo strumento lo dice: "
    "non inventare il risultato. Gli strumenti disponibili dipendono dal gruppo dell'utente della chiave."
)
