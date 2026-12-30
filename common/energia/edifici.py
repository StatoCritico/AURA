"""Energia – edifici: APE, diagnosi energetiche e clienti nascosti (migrazione 0141; vedi common/energia/registro.py).

- energia_ape, energia_diagnosi: più d'uno per sede. Un documento con il padiglione vale solo per quel padiglione: un
  padiglione «autonomo per l'energia» (o che ha un suo documento) ha la sua riga nella copertura (23/12/2026). Obbligo secondo le soglie dell'ufficio
  (23/12/2026): APE dalle sedi di 250 m² di superficie interna in su, diagnosi da 500 m². Superficie mancante = «da
  verificare», mai un'ipotesi. La periodicità delle diagnosi non è un automatismo: DA VERIFICARE con l'ufficio.
- energia_clienti_nascosti: utenze di terzi dentro le sedi, con la separazione elettrica e catastale. La sede è
  facoltativa: alcune righe riguardano luoghi senza codice di sede.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Boolean, Date, Numeric, String, select
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.importa import (
    Importatore,
    RigaImportata,
    codice_testo,
    intestazioni,
)
from common.energia.importa import pod as _pod
from common.energia.registro import RegolaViolata, Sezione, Tabella
from common.dati_ente.modelli import (
    IMPORTO,
    BaseDati,
    Padiglione,
    Sede,
    _fk,
    _i,
    _id,
    _Sistema,
)
from common.patrimonio.in_costruzione import Esclusioni, esclusioni, rendicontabile, segnata

SOGLIA_APE_MQ = 250
SOGLIA_DIAGNOSI_MQ = 500
ANNI_APE = 10
ANNI_DIAGNOSI = 10  # la diagnosi non scade: oltre si segnala (ufficio, 23/12/2026)
MESI_IN_SCADENZA = 12
STATI_APE = ("Valido", "Da aggiornare", "Redazione", "Annullato")
STATI_DIAGNOSI = ("Vigente", "Da verificare", "Superata")
CLASSI_APE = ("A4", "A3", "A2", "A1", "B", "C", "D", "E", "F", "G")

# percorsi di file e cartelle: relativi alla cartella «energia» o di rete, mai con «..»
# nome dei file di APE e diagnosi (ufficio, 23/12/2026): una cartella per ambito, codice della sede e data di emissione davanti
NOME_FILE = "NXXX_AAMMGG_DE… o NXXX_AAMMGG_APE…, nella cartella dell'ambito"
PERCORSO = {"formato": r'^(?!.*(^|[\\/])\.\.([\\/]|$))[^<>"|?*]+$',
            "aiuto": "Percorso relativo alla cartella «energia» di AURA, oppure percorso di rete completo"}  # fmt: skip


class Ape(_Sistema, BaseDati):
    """Attestato di prestazione energetica di una sede o di una sua parte."""

    __tablename__ = "energia_ape"

    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione", aiuto="Facoltativo: se l'APE riguarda un padiglione")
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    data_redazione: Mapped[date | None] = mapped_column(Date, info=_i("Data di redazione"))
    data_scadenza: Mapped[date | None] = mapped_column(Date, info=_i(
        "Data di scadenza", aiuto=f"Se vuota: {ANNI_APE} anni dalla redazione"))
    stato: Mapped[str] = mapped_column(String(20), default="Valido", info=_i("Stato", tipo="scelta", opzioni=list(STATI_APE)))
    codice_sace: Mapped[str | None] = mapped_column(String(40), info=_i(
        "Codice SACE", aiuto="Codice dell'attestato nel catasto energetico regionale"))
    professionista: Mapped[str | None] = mapped_column(String(200), info=_i("Professionista"))
    classe_energetica: Mapped[str | None] = mapped_column(String(4), info=_i(
        "Classe energetica", tipo="scelta", opzioni=list(CLASSI_APE)))
    epgl: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i("EPgl,nren", aiuto="kWh/m² anno"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento", **PERCORSO | {"aiuto": f"Percorso nella cartella «energia». Nome del file: {NOME_FILE}"}))


class Diagnosi(_Sistema, BaseDati):
    """Diagnosi energetica di una sede o di una sua parte."""

    __tablename__ = "energia_diagnosi"

    id: Mapped[int] = _id()
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)
    padiglione_id: Mapped[int | None] = _fk("padiglioni", "Padiglione", aiuto="Facoltativo: se riguarda un padiglione")
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione"))
    data_redazione: Mapped[date | None] = mapped_column(Date, info=_i(
        "Data di redazione", aiuto="Se il documento porta solo il mese: il primo giorno del mese"))
    stato: Mapped[str] = mapped_column(String(15), default="Vigente", info=_i(
        "Stato", tipo="scelta", opzioni=list(STATI_DIAGNOSI), aiuto="Le superate restano in archivio ma non contano per l'obbligo"))
    revisione: Mapped[str | None] = mapped_column(String(20), info=_i("Revisione", aiuto="Es. REV01"))
    data_revisione: Mapped[date | None] = mapped_column(Date, info=_i("Data della revisione"))
    professionista: Mapped[str | None] = mapped_column(String(200), info=_i("Professionista"))
    superficie_utile_mq: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Superficie utile m²", aiuto="Come nella diagnosi"))
    volume_lordo_mc: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), info=_i("Volume lordo riscaldato m³"))
    consumo_termico_kwh: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), info=_i(
        "Consumo termico kWh/anno", aiuto="Consumo reale riportato nella diagnosi, non quello del modello"))
    consumo_elettrico_kwh: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), info=_i(
        "Consumo elettrico kWh/anno", aiuto="Consumo reale riportato nella diagnosi"))
    relazione_tecnica: Mapped[bool | None] = mapped_column(Boolean, info=_i("Relazione tecnica (RT)"))
    documento: Mapped[str | None] = mapped_column(String(400), info=_i("Documento", **PERCORSO | {"aiuto": f"Percorso nella cartella «energia». Nome del file: {NOME_FILE}"}))


class ClienteNascosto(_Sistema, BaseDati):
    """Utenza di terzi alimentata dentro una sede (cliente finale nascosto)."""

    __tablename__ = "energia_clienti_nascosti"

    id: Mapped[int] = _id()
    sede_id: Mapped[int | None] = _fk("sedi", "Sede", aiuto="Vuota per i luoghi che non sono una sede di AURA")
    riferimento_sede: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Codice nel file", aiuto="Codice della sede (o sigla dell'ambito) scritto nel file dell'ufficio"))
    separato: Mapped[bool | None] = mapped_column(Boolean, info=_i("OK", aiuto="Situazione a posto: separata o separazione non necessaria"))
    uso: Mapped[str] = mapped_column(String(120), info=_i("Uso", aiuto="Es. bar, edicola, mensa"))
    destinatario: Mapped[str | None] = mapped_column(String(200), info=_i("Destinatario"))
    comune: Mapped[str | None] = mapped_column(String(100), info=_i("Comune"))
    indirizzo: Mapped[str | None] = mapped_column(String(200), info=_i("Indirizzo"))
    fornitore: Mapped[str | None] = mapped_column(String(120), info=_i("Fornitore"))
    potenza_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i("Potenza kW"))
    data_allacciamento: Mapped[date | None] = mapped_column(Date, info=_i("Data di allacciamento"))
    lettura_kwh: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), info=_i("Lettura kWh"))
    pod: Mapped[str | None] = mapped_column(String(15), info=_i("POD"))
    pod_note: Mapped[str | None] = mapped_column(String(255), info=_i(
        "POD: indicazioni", aiuto="Quando il POD non c'è: es. POD dedicato, non necessario"))
    codice_contatore: Mapped[str | None] = mapped_column(String(40), info=_i("Codice contatore"))
    data_voltura: Mapped[date | None] = mapped_column(Date, info=_i("Data della voltura"))
    voltura_stato: Mapped[str | None] = mapped_column(String(60), info=_i("Stato della voltura", aiuto="Es. ok, da fare"))
    foglio: Mapped[str | None] = mapped_column(String(10), info=_i("Foglio"))
    particella: Mapped[str | None] = mapped_column(String(20), info=_i("Particella"))
    subalterno: Mapped[str | None] = mapped_column(String(20), info=_i("Subalterno"))
    categoria: Mapped[str | None] = mapped_column(String(10), info=_i("Categoria catastale"))
    classe: Mapped[str | None] = mapped_column(String(10), info=_i("Classe catastale"))
    rendita: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Rendita €"))
    attivita: Mapped[str | None] = mapped_column(String(255), info=_i("Attività in corso / da fare"))
    stima_costi: Mapped[Decimal | None] = mapped_column(IMPORTO, info=_i("Stima dei costi €"))
    riferimento: Mapped[str | None] = mapped_column(String(120), info=_i("Riferimento", aiuto="Chi segue la pratica"))


def _gg(d: date | None) -> str | None:
    return f"{d:%d/%m/%Y}" if d else None


TABELLE: dict[str, Tabella] = {
    "energia_ape": Tabella(Ape, "ape", "data_scadenza",
                           lambda o: " – ".join(x for x in ("APE", o.codice_sace, o.descrizione, _gg(o.data_redazione)) if x)),
    "energia_diagnosi": Tabella(Diagnosi, "diagnosi", "data_redazione",
                                lambda o: " – ".join(x for x in ("Diagnosi", o.descrizione, o.revisione, _gg(o.data_redazione)) if x)),
    "energia_clienti_nascosti": Tabella(ClienteNascosto, "clienti_nascosti", "riferimento_sede",
                                        lambda o: " – ".join(x for x in (o.uso, o.destinatario, o.comune) if x)),
}  # fmt: skip


# --------------------------------------------------------------------------- regole

def aggiungi_anni(d: date, anni: int) -> date:
    try:
        return d.replace(year=d.year + anni)
    except ValueError:  # 29 febbraio
        return d.replace(year=d.year + anni, day=28)


def unito(valori: dict[str, Any], attuale, *campi: str) -> dict[str, Any]:
    """Valori della riga dopo il salvataggio: quelli attuali con sopra quelli nuovi."""
    return {c: valori[c] if c in valori else getattr(attuale, c, None) for c in campi}


async def controlla_padiglione(sessione, valori: dict[str, Any], attuale) -> None:
    """Il padiglione scelto deve essere della sede della riga."""
    if not {"sede_id", "padiglione_id"} & set(valori):
        return
    u = unito(valori, attuale, "sede_id", "padiglione_id")
    if u["padiglione_id"]:
        sede = await sessione.scalar(select(Padiglione.sede_id).where(Padiglione.id == u["padiglione_id"]))
        if sede != u["sede_id"]:
            raise RegolaViolata("Il padiglione non è della sede scelta")


def controlla_pod(valori: dict[str, Any]) -> None:
    """POD in maiuscolo e senza spazi; un testo che non è un POD si rifiuta."""
    if valori.get("pod"):
        p = _pod(valori["pod"])
        if p is None:
            raise RegolaViolata(f"«{valori['pod']}» non è un POD (IT + 3 cifre + E + 8 cifre)")
        valori["pod"] = p


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    if tabella in ("energia_ape", "energia_diagnosi"):
        await controlla_padiglione(sessione, valori, attuale)
    if tabella == "energia_ape":
        u = unito(valori, attuale, "data_redazione", "data_scadenza")
        if u["data_redazione"] and (u["data_scadenza"] is None or _predefinita_da_spostare(valori, attuale)):
            valori["data_scadenza"] = aggiungi_anni(u["data_redazione"], ANNI_APE)
        elif u["data_redazione"] and u["data_scadenza"] < u["data_redazione"]:
            raise RegolaViolata("La scadenza dell'APE è prima della redazione")
    if tabella == "energia_clienti_nascosti":
        controlla_pod(valori)
    return valori


def _predefinita_da_spostare(valori: dict[str, Any], attuale) -> bool:
    """Cambia solo la redazione e la scadenza era quella predefinita: la scadenza la segue."""
    return (attuale is not None and "data_redazione" in valori and "data_scadenza" not in valori
            and attuale.data_redazione is not None
            and attuale.data_scadenza == aggiungi_anni(attuale.data_redazione, ANNI_APE))  # fmt: skip


# --------------------------------------------------------------------------- obbligo e copertura delle sedi

ETICHETTE_STATO = {
    "valido": "valido", "in_scadenza": "in scadenza", "scaduto": "scaduto", "da_aggiornare": "da aggiornare",
    "redazione": "in redazione", "senza_data": "senza data", "presente": "presente", "oltre_10_anni": "più di 10 anni",
    "in_verifica": "presente, revisione da verificare", "mancante": "mancante",
    "da_verificare": "da verificare", "non_dovuto": "non dovuto", "per_padiglioni": "valutata per padiglioni",
}  # fmt: skip
_ORDINE_APE = ("valido", "in_scadenza", "senza_data", "da_aggiornare", "scaduto", "redazione")


def superficie_di(sede) -> tuple[float | None, str | None]:
    """Superficie per le soglie: quella interna o, se manca, la lorda totale (ufficio, 23/12/2026), e quale delle due."""
    for campo, nome in (("superficie_interna_mq", "interna"), ("superficie_lorda_mq", "lorda")):
        v = getattr(sede, campo, None)
        if v is not None and v > 0:
            return float(v), nome
    return None, None


def obbligo(superficie, soglia: int) -> str:
    """«si», «no» o «da_verificare» (nessuna superficie indicata)."""
    if superficie is None or superficie <= 0:
        return "da_verificare"
    return "si" if superficie >= soglia else "no"


def stato_ape(a, oggi: date | None = None) -> str | None:
    """Stato di un APE a oggi; None se annullato. La data vince sullo stato scritto: un «Valido» scaduto è scaduto."""
    oggi = oggi or date.today()
    if a.stato == "Annullato":
        return None
    if a.stato == "Redazione":
        return "redazione"
    if a.data_scadenza and a.data_scadenza < oggi:
        return "scaduto"
    if a.stato == "Da aggiornare":
        return "da_aggiornare"
    if a.data_scadenza is None:
        return "senza_data"
    return "in_scadenza" if a.data_scadenza <= aggiungi_anni(oggi, MESI_IN_SCADENZA // 12) else "valido"


def esito(tipo: str, superficie, righe: list, oggi: date | None = None) -> dict[str, Any]:
    """Obbligo e situazione di una sede: `tipo` = ape | diagnosi, `righe` = i suoi documenti validi in archivio.
    Per gli APE conta il migliore (un attestato nuovo supera quello vecchio); gli altri si contano a parte."""
    soglia = SOGLIA_APE_MQ if tipo == "ape" else SOGLIA_DIAGNOSI_MQ
    dovuto = obbligo(superficie, soglia)
    riferimento, altri = None, 0
    if tipo == "ape":
        voti = [(s, r) for r in righe if (s := stato_ape(r, oggi))]
        voti.sort(key=lambda x: (_ORDINE_APE.index(x[0]), -(x[1].data_scadenza or date.min).toordinal()))
        if voti:
            stato, riferimento = voti[0]
            altri = sum(1 for s, _ in voti[1:] if s in ("scaduto", "da_aggiornare"))
        numero = len(voti)
    else:
        righe = [r for r in righe if getattr(r, "stato", None) != "Superata"]
        numero = len(righe)
        if righe:
            riferimento = max(righe, key=lambda r: (r.data_redazione or date.min, getattr(r, "data_revisione", None) or date.min))
            data = riferimento.data_redazione
            # la diagnosi non scade: AURA segnala solo quelle con più di 10 anni
            stato = "oltre_10_anni" if data and aggiungi_anni(data, ANNI_DIAGNOSI) < (oggi or date.today()) else "presente"
            if stato == "presente" and getattr(riferimento, "stato", None) == "Da verificare":
                stato = "in_verifica"
    if riferimento is None:
        stato = {"si": "mancante", "no": "non_dovuto"}.get(dovuto, "da_verificare")
    return {"obbligo": dovuto, "stato": stato, "numero": numero, "altri_da_aggiornare": altri,
            "data_redazione": getattr(riferimento, "data_redazione", None),
            "data_scadenza": getattr(riferimento, "data_scadenza", None)}  # fmt: skip


def riguarda(sede) -> bool:
    """Le soglie valgono per gli edifici in uso, non per terreni, raggruppamenti e sedi dismesse o in costruzione."""
    return sede.tipo == "edificio" and not sede.dismessa and rendicontabile(sede)


async def copertura(sessione, tipo: str, oggi: date | None = None, es: Esclusioni | None = None) -> list[dict[str, Any]]:
    """Una riga per ogni edificio in uso, con l'obbligo e la situazione dell'APE o della diagnosi. Con [es] chi chiama sa quali
    sedi in costruzione sono rimaste fuori."""
    from common.dati_ente.db import colonne_presenti

    es = es or await esclusioni(sessione)
    modello = Ape if tipo == "ape" else Diagnosi
    padiglioni: dict[int, list] = {}
    presenti = set(await colonne_presenti(sessione, Padiglione))
    campi = [getattr(Padiglione, c) for c in _CAMPI_PADIGLIONE if c in presenti]
    for p in (await sessione.execute(select(*campi).where(Padiglione.valido_al.is_(None)).order_by(Padiglione.codice))).all():
        padiglioni.setdefault(p.sede_id, []).append(p)
    per_sede: dict[int, list] = {}
    for r in (await sessione.scalars(select(modello).where(modello.valido_al.is_(None)))).all():
        per_sede.setdefault(r.sede_id, []).append(r)
    sedi = (await sessione.execute(
        select(Sede.id, Sede.codice, Sede.denominazione, Sede.tipo, Sede.dismessa, Sede.superficie_interna_mq, Sede.superficie_lorda_mq)
        .where(Sede.valido_al.is_(None)).order_by(Sede.codice))).all()  # fmt: skip
    uscita = []
    for s in sedi:
        if riguarda(s) and es.tiene(s.id):
            for p, mq, quale, e in situazioni(tipo, s, per_sede.get(s.id, []), padiglioni.get(s.id, []), oggi):
                if p is not None and not es.tiene(s.id, p.id):  # la superficie della sede resta quella intera
                    continue
                uscita.append({"sede_id": s.id, "padiglione_id": p.id if p else None, "codice": p.codice if p else s.codice,
                               "denominazione": (p.nome or p.descrizione or "padiglione") if p else s.denominazione,
                               "superficie_mq": mq, "superficie_tipo": quale, **e})  # fmt: skip
    return uscita


_CAMPI_PADIGLIONE = ("id", "sede_id", "codice", "nome", "descrizione", "energia_autonoma", "superficie_interna_mq", "superficie_lorda_mq")


def situazioni(tipo: str, sede, righe: list, padiglioni: list, oggi: date | None = None) -> list[tuple[Any, float | None, str | None, dict]]:
    """(padiglione o None, superficie, quale, esito): prima la sede, con i suoi documenti senza padiglione, poi i padiglioni
    autonomi o con un documento loro. Una sede fatta solo di padiglioni autonomi non ha un obbligo suo."""
    con_documento = {r.padiglione_id for r in righe if r.padiglione_id}
    propri = [p for p in padiglioni if getattr(p, "energia_autonoma", None) or p.id in con_documento]
    della_sede = [r for r in righe if not r.padiglione_id]
    mq, quale = superficie_di(sede)
    e = esito(tipo, mq, della_sede, oggi)
    if not della_sede and padiglioni and all(getattr(p, "energia_autonoma", None) for p in padiglioni):
        e |= {"obbligo": "no", "stato": "per_padiglioni"}
    uscita = [(None, mq, quale, e)]
    for p in propri:
        mq, quale = superficie_di(p)
        uscita.append((p, mq, quale, esito(tipo, mq, [r for r in righe if r.padiglione_id == p.id], oggi)))
    return uscita


# --------------------------------------------------------------------------- scheda della sede

_LIVELLO = {"valido": "ok", "presente": "ok", "in_verifica": "ok", "mancante": "manca", "scaduto": "attenzione", "in_scadenza": "attenzione",
            "da_aggiornare": "attenzione", "oltre_10_anni": "attenzione", "redazione": "attenzione", "senza_data": "attenzione",
            "da_verificare": "attenzione"}  # fmt: skip


def _messaggio(tipo: str, e: dict[str, Any]) -> str:
    nome, soglia = ("APE", SOGLIA_APE_MQ) if tipo == "ape" else ("Diagnosi", SOGLIA_DIAGNOSI_MQ)
    dovuto = {"si": f"obbligo dai {soglia} m²", "no": f"sotto i {soglia} m²: non dovuto",
              "da_verificare": f"superficie interna e lorda non indicate: obbligo (dai {soglia} m²) da verificare"}[e["obbligo"]]  # fmt: skip
    if e["stato"] == "per_padiglioni":
        return f"{nome}: ogni padiglione ha il suo"
    testo = f"{nome}: {ETICHETTE_STATO[e['stato']]}; {dovuto}" if e["stato"] not in ("non_dovuto", "da_verificare") else dovuto.capitalize()
    if e["altri_da_aggiornare"]:
        testo += f"; altri {e['altri_da_aggiornare']} attestati scaduti o da aggiornare"
    return testo


async def padiglioni_di(sessione, sede_id: int) -> list[Padiglione]:
    from common.dati_ente import scrittura

    q = (await scrittura.seleziona(sessione, Padiglione)).where(Padiglione.sede_id == sede_id, Padiglione.valido_al.is_(None))
    return list((await sessione.scalars(q.order_by(Padiglione.codice))).all())


def con_padiglione(z: Sezione, codici: list[str | None]) -> None:
    """Prima colonna «Padiglione», solo se almeno una riga ne ha uno."""
    if any(codici):
        z.colonne = ["Padiglione", *z.colonne]
        z.righe = [[c or "sede", *r] for c, r in zip(codici, z.righe, strict=True)]


async def scheda_sede(sessione, sede) -> list[Sezione]:
    uscita = []

    async def righe(modello, ordine):
        return list((await sessione.scalars(select(modello).where(
            modello.sede_id == sede.id, modello.valido_al.is_(None)).order_by(ordine, modello.id))).all())  # fmt: skip

    ape = await righe(Ape, Ape.data_redazione.desc())
    diagnosi = await righe(Diagnosi, Diagnosi.data_redazione.desc())
    padiglioni = await padiglioni_di(sessione, sede.id)
    codici = {p.id: p.codice for p in padiglioni}
    for tipo, titolo, dati in (("ape", "Attestati di prestazione energetica (APE)", ape), ("diagnosi", "Diagnosi energetiche", diagnosi)):
        if not dati and not riguarda(sede):
            continue
        voci = situazioni(tipo, sede, dati, padiglioni)
        if not dati and all(e["obbligo"] == "no" and e["stato"] != "per_padiglioni" for *_, e in voci):
            continue
        livelli = [_LIVELLO.get(e["stato"], "informazione") for p, *_, e in voci if not segnata(p)]
        z = Sezione(titolo, tipo, next((x for x in ("manca", "attenzione", "ok") if x in livelli), "informazione"))
        if riguarda(sede):
            z.messaggio = " · ".join(
                f"Padiglione {p.codice}: in costruzione, l'obbligo si valuta quando entra in uso" if segnata(p) else
                (f"Padiglione {p.codice}: " if p else "") + _messaggio(tipo, e) + (" (superficie lorda)" if quale == "lorda" else "")
                for p, _, quale, e in voci)  # fmt: skip
        elif not rendicontabile(sede):
            z.stato, z.messaggio = "informazione", "Sede in costruzione: l'obbligo si valuta quando l'edificio entra in uso"
        if tipo == "ape":
            z.colonne = ["Descrizione", "Redazione", "Scadenza", "Situazione", "Classe", "Codice SACE", "Professionista"]
            z.righe = [[a.descrizione, a.data_redazione, a.data_scadenza, ETICHETTE_STATO.get(stato_ape(a), "annullato"),
                        a.classe_energetica, a.codice_sace, a.professionista] for a in dati]  # fmt: skip
        else:
            z.colonne = ["Descrizione", "Redazione", "Revisione", "Stato", "Termico kWh", "Elettrico kWh", "Professionista"]
            z.righe = [[d.descrizione, d.data_redazione, d.revisione, d.stato, d.consumo_termico_kwh, d.consumo_elettrico_kwh,
                        d.professionista] for d in dati]  # fmt: skip
        con_padiglione(z, [codici.get(d.padiglione_id) for d in dati])
        uscita.append(z)
    clienti = await righe(ClienteNascosto, ClienteNascosto.uso)
    if clienti:
        aperti = sum(1 for c in clienti if not c.separato)
        uscita.append(Sezione(
            "Clienti nascosti", "clienti_nascosti", "attenzione" if aperti else "ok",
            f"{aperti} su {len(clienti)} ancora da sistemare" if aperti else "Tutti a posto",
            colonne=["Uso", "Destinatario", "POD", "Potenza kW", "OK", "Attività", "Stima dei costi €"],
            righe=[[c.uso, c.destinatario, c.pod or c.pod_note, c.potenza_kw, bool(c.separato), c.attivita, c.stima_costi]
                   for c in clienti]))  # fmt: skip
    return uscita


# --------------------------------------------------------------------------- importatori

def cella(riga: list[Any], col: dict[str, int], nome: str) -> Any:
    """Cella della colonna [nome]: None se la colonna non c'è, la riga è più corta o la cella è vuota."""
    j = col.get(nome)
    v = riga[j] if j is not None and j < len(riga) else None
    if isinstance(v, str):
        v = re.sub(r"\s+", " ", v).strip()
    return None if v == "" else v


def data_cella(v: Any, nome: str, avvisi: list[str]) -> date | None:
    """Data di una cella; un testo che non è una data plausibile non si inventa: None con un avviso."""
    if v is None:
        return None
    scritta = v.strftime("%d/%m/%Y") if isinstance(v, date) else v
    if isinstance(v, datetime):
        v = v.date()
    if not isinstance(v, date):
        m = re.fullmatch(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", str(v).strip())
        try:
            v = date(int(m[3]), int(m[2]), int(m[1])) if m else None
        except ValueError:
            v = None
    if v is None or not 1950 <= v.year <= 2100:
        avvisi.append(f"{nome} illeggibile («{scritta}»): importata senza data, da completare in AURA")
        return None
    return v


def numero_cella(v: Any) -> float | None:
    """Numero di una cella (anche scritto all'italiana); None se è un testo."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, int | float):
        return float(v)
    t = str(v).strip()
    if not re.fullmatch(r"-?[\d.,]+", t):
        return None
    from common.patrimonio.tabelle import (  # pigro: tabelle legge il registro
        ValoreNonValido,
        numero_italiano,
    )

    try:
        return numero_italiano(t)
    except ValoreNonValido:
        return None


_COL_APE = {"cod", "sede", "data redazione", "codice_sace"}
_COL_DE = {"cod", "sede", "data redazione", "rt"}


def righe_foglio(fogli, colonne: set[str]):
    for nome, righe in fogli.items():
        if trovata := intestazioni(righe, colonne, 5):
            i, col = trovata
            for n, r in enumerate(righe[i + 1:], start=i + 2):
                yield nome, n, r, col


def _leggi_ape(fogli) -> list[RigaImportata]:
    uscita = []
    for nome, n, r, col in righe_foglio(fogli, _COL_APE):
        codice = codice_testo(cella(r, col, "cod"))
        if not codice:
            continue
        avvisi: list[str] = []
        sace = codice_testo(cella(r, col, "codice_sace"))
        valori = {
            "sede_codice": codice, "padiglione_codice": codice_testo(cella(r, col, "padiglione")), "descrizione": cella(r, col, "sede"),
            "data_redazione": data_cella(cella(r, col, "data redazione"), "Data di redazione", avvisi),
            "data_scadenza": data_cella(cella(r, col, "data scadenza"), "Data di scadenza", avvisi),
            "stato": cella(r, col, "stato"), "codice_sace": sace, "professionista": cella(r, col, "professionista"),
        }  # fmt: skip
        chiave = ("codice_sace",) if sace else ("sede_id", "descrizione", "data_redazione")
        uscita.append(RigaImportata("energia_ape", valori, chiave, f"{nome} riga {n}", avvisi))
    return uscita


def _leggi_diagnosi(fogli) -> list[RigaImportata]:
    uscita = []
    for nome, n, r, col in righe_foglio(fogli, _COL_DE):
        codice = codice_testo(cella(r, col, "cod"))
        if not codice:
            continue
        avvisi: list[str] = []
        data = data_cella(cella(r, col, "data redazione"), "Data di redazione", avvisi)
        revisione = codice_testo(cella(r, col, "revisione"))
        del_ = data_cella(cella(r, col, "data revisione"), "Data della revisione", avvisi)
        valori = {"sede_codice": codice, "padiglione_codice": codice_testo(cella(r, col, "padiglione")),
                  "descrizione": cella(r, col, "sede"), "data_redazione": data,
                  "professionista": cella(r, col, "professionista"), "relazione_tecnica": cella(r, col, "rt"),
                  "stato": cella(r, col, "stato"), "revisione": revisione, "data_revisione": del_,
                  "superficie_utile_mq": numero_cella(cella(r, col, "superficie utile m²")),
                  "volume_lordo_mc": numero_cella(cella(r, col, "volume lordo m³")),
                  "consumo_termico_kwh": numero_cella(cella(r, col, "consumo termico kwh")),
                  "consumo_elettrico_kwh": numero_cella(cella(r, col, "consumo elettrico kwh")),
                  "documento": cella(r, col, "documento"), "note": cella(r, col, "note")}  # fmt: skip
        # con le date nella chiave una diagnosi nuova si aggiunge a quella vecchia, senza sovrascriverla; la revisione ha
        # anche la sua data perché lo stesso numero può comparire su due consegne diverse
        chiave = ("sede_id", "descrizione", *(("data_redazione",) if data else ()),
                  *(("revisione", "data_revisione") if revisione or del_ else ()))  # fmt: skip
        uscita.append(RigaImportata("energia_diagnosi", valori, chiave, f"{nome} riga {n}", avvisi))
    return uscita


_COL_CLIENTI = {"cod", "ok", "uso", "destinatario", "pod", "partic"}


def _categoria(v: Any) -> str | None:
    """«C01» e «C/1» sono la stessa categoria catastale."""
    t = codice_testo(v)
    m = re.fullmatch(r"([A-F])0?(\d{1,2})", t.upper()) if t else None
    return f"{m[1]}/{m[2]}" if m else t


def _leggi_clienti(fogli) -> list[RigaImportata]:
    uscita, viste = [], {}
    for nome, n, r, col in righe_foglio(fogli, _COL_CLIENTI):
        codice, uso = codice_testo(cella(r, col, "cod")), cella(r, col, "uso")
        if not codice or not uso:
            continue
        avvisi: list[str] = []
        note_pod = []
        valori: dict[str, Any] = {"riferimento_sede": codice, "comune": cella(r, col, "comune")}
        if re.fullmatch(r"\d[A-Za-z0-9]{1,4}", codice):  # le sigle degli ambiti (es. «XX») non sono sedi
            valori["sede_codice"] = codice
        else:
            avvisi.append(f"«{codice}» non è un codice di sede: riga senza sede")
        chiave = (codice, uso.lower(), str(valori["comune"]).lower())
        viste[chiave] = viste.get(chiave, 0) + 1
        if viste[chiave] > 1:
            uso = f"{uso} ({viste[chiave]})"
            avvisi.append("Stesso codice, uso e comune di un'altra riga: importata a parte, con un numero")
        potenza = cella(r, col, "pot kw")
        if potenza is not None and numero_cella(potenza) is None:
            note_pod.append(f"separazione: {potenza}")
        pod = cella(r, col, "pod")
        if pod and not _pod(pod):
            note_pod.insert(0, str(pod))
        voltura = cella(r, col, "data voltura")
        data_vera = isinstance(voltura, date) or bool(re.fullmatch(r"\d{1,2}[/.-]\d{1,2}[/.-]\d{4}", str(voltura or "")))
        if cella(r, col, "ok") is not None:
            valori["separato"] = cella(r, col, "ok")
        valori.update({
            "uso": uso, "destinatario": cella(r, col, "destinatario"), "indirizzo": cella(r, col, "indirizzo"),
            "fornitore": cella(r, col, "fornitore"), "potenza_kw": numero_cella(potenza),
            "data_allacciamento": data_cella(cella(r, col, "data allacciam"), "Data di allacciamento", avvisi),
            "lettura_kwh": numero_cella(cella(r, col, "lettura kwh")), "pod": _pod(pod), "pod_note": "; ".join(note_pod) or None,
            "codice_contatore": codice_testo(cella(r, col, "codice contat")),
            "data_voltura": data_cella(voltura, "Data della voltura", avvisi) if data_vera else None,
            "voltura_stato": None if data_vera else codice_testo(voltura),
            "foglio": codice_testo(cella(r, col, "foglio")), "particella": codice_testo(cella(r, col, "partic")),
            "subalterno": codice_testo(cella(r, col, "sub")), "categoria": _categoria(cella(r, col, "cat")),
            "classe": codice_testo(cella(r, col, "classe")), "rendita": numero_cella(cella(r, col, "rendita")),
            "attivita": cella(r, col, "in corso / da fare"), "stima_costi": numero_cella(cella(r, col, "stima costi")),
            "riferimento": cella(r, col, "riferim"), "note": cella(r, col, "note"),
        })  # fmt: skip
        uscita.append(RigaImportata("energia_clienti_nascosti", valori, ("riferimento_sede", "uso", "comune"),
                                    f"{nome} riga {n}", avvisi))  # fmt: skip
    return uscita


def riconosce(colonne: set[str], entro: int = 5):
    return lambda fogli: any(intestazioni(r, colonne, entro) for r in fogli.values())


IMPORTATORI = [
    Importatore("ape", "Elenco degli APE", "ape", riconosce(_COL_APE), _leggi_ape),
    Importatore("diagnosi", "Elenco delle diagnosi energetiche", "diagnosi", riconosce(_COL_DE), _leggi_diagnosi),
    Importatore("clienti_nascosti", "Clienti finali nascosti", "clienti_nascosti", riconosce(_COL_CLIENTI), _leggi_clienti),
]
