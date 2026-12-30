"""Energia – comunità energetiche rinnovabili (CER) a cui l'ente aderisce, con cabine primarie, ruoli dell'ente e POD
(migrazione 0145).

Il codice della cabina primaria è quello dell'area convenzionale della mappa del GSE (11 caratteri). Ogni punto di
connessione può stare in una sola configurazione: un POD presente in due CER nello stesso periodo si segnala, non si
rifiuta (può essere un passaggio da una CER all'altra ancora da chiudere).
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, Numeric, String
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.importa import pod as leggi_pod
from common.energia.registro import RegolaViolata, Sezione, Tabella
from common.energia.riferimenti import attivi, finale, in_ordine, rif, sovrapposti
from common.dati_ente.modelli import BaseDati, _fk, _i, _id, _Sistema
from common.patrimonio.in_costruzione import esclusioni

STATI = ("in valutazione", "in costituzione", "attiva", "recesso", "cessata")
RUOLI = ("socio fondatore", "prosumer", "produttore", "consumer")
RUOLI_POD = RUOLI[1:]  # «socio fondatore» è un ruolo dell'ente, non di un punto di connessione
LINK = r"^https?://\S+$"


class Cer(_Sistema, BaseDati):
    """Comunità energetica a cui l'ente aderisce."""

    __tablename__ = "energia_cer"

    id: Mapped[int] = _id()
    denominazione: Mapped[str] = mapped_column(String(200), info=_i("Denominazione"))
    forma_giuridica: Mapped[str | None] = mapped_column(String(80), info=_i(
        "Forma giuridica", aiuto="Es. associazione, cooperativa, fondazione di partecipazione"))
    codice_fiscale: Mapped[str | None] = mapped_column(String(11), info=_i(
        "Codice fiscale", formato=r"^[0-9]{11}$", aiuto="11 cifre, quello della comunità"))
    referente: Mapped[str | None] = mapped_column(String(200), info=_i("Referente", aiuto="Referente della CER e recapito"))
    data_costituzione: Mapped[date | None] = mapped_column(Date, info=_i("Data di costituzione"))
    data_adesione: Mapped[date | None] = mapped_column(Date, info=_i("Adesione dell'ente"))
    stato: Mapped[str] = mapped_column(String(20), default="attiva", info=_i("Stato", tipo="scelta", opzioni=list(STATI)))
    atto_adesione: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Atto di adesione", aiuto="Tipo, numero e data (es. deliberazione n. 1 del 01/01/2026)"))
    atto_link: Mapped[str | None] = mapped_column(String(500), info=_i(
        "Link all'atto", formato=LINK, aiuto="Indirizzo che comincia con http:// o https://"))
    cartella_documenti: Mapped[str | None] = mapped_column(String(400), info=_i(
        "Cartella documenti", aiuto="Percorso della cartella con statuto, regolamento, contratti"))
    documenti_link: Mapped[str | None] = mapped_column(String(500), info=_i(
        "Link ai documenti", formato=LINK, aiuto="Indirizzo che comincia con http:// o https://"))
    sito: Mapped[str | None] = mapped_column(String(255), info=_i(
        "Sito", formato=LINK, aiuto="Indirizzo che comincia con http:// o https://"))


class CerCabina(_Sistema, BaseDati):
    """Cabina primaria (area convenzionale) in cui opera una CER."""

    __tablename__ = "energia_cer_cabine"

    id: Mapped[int] = _id()
    cer_id: Mapped[int] = _fk("energia_cer", "CER", nullable=False)
    codice_ac: Mapped[str] = mapped_column(String(11), info=_i(
        "Codice cabina primaria", formato=r"^[A-Z0-9]{11}$",
        aiuto="Codice dell'area convenzionale nella mappa del GSE: 11 caratteri, lettere maiuscole e cifre"))
    denominazione: Mapped[str | None] = mapped_column(String(150), info=_i("Denominazione", aiuto="Nome o zona della cabina"))


class CerRuolo(_Sistema, BaseDati):
    """Ruolo dell'ente in una CER (anche più d'uno)."""

    __tablename__ = "energia_cer_ruoli"

    id: Mapped[int] = _id()
    cer_id: Mapped[int] = _fk("energia_cer", "CER", nullable=False)
    ruolo: Mapped[str] = mapped_column(String(20), info=_i("Ruolo dell'ente", tipo="scelta", opzioni=list(RUOLI)))
    dal: Mapped[date | None] = mapped_column(Date, info=_i("Dal"))
    al: Mapped[date | None] = mapped_column(Date, info=_i("Al"))


class CerPod(_Sistema, BaseDati):
    """POD dell'ente presente in una CER."""

    __tablename__ = "energia_cer_pod"

    id: Mapped[int] = _id()
    cer_id: Mapped[int] = _fk("energia_cer", "CER", nullable=False)
    pod: Mapped[str] = mapped_column(String(15), info=_i("POD", aiuto="Es. IT001E00000001"))
    ruolo: Mapped[str] = mapped_column(String(20), info=_i("Ruolo del POD", tipo="scelta", opzioni=list(RUOLI_POD)))
    cabina_id: Mapped[int | None] = _fk("energia_cer_cabine", "Cabina primaria", aiuto="Una delle cabine della stessa CER")
    sede_id: Mapped[int | None] = _fk(
        "sedi", "Sede", aiuto="Se vuota, AURA la prende dal contatore o dall'impianto con lo stesso POD")
    contatore_id: Mapped[int | None] = rif("energia_contatori", "Contatore")
    impianto_id: Mapped[int | None] = rif("energia_impianti", "Impianto", aiuto="Per prosumer e produttori")
    potenza_kw: Mapped[Decimal | None] = mapped_column(Numeric(12, 3), info=_i("Potenza dell'impianto kW"))
    dal: Mapped[date | None] = mapped_column(Date, info=_i("Dal"))
    al: Mapped[date | None] = mapped_column(Date, info=_i("Al"))


TABELLE: dict[str, Tabella] = {
    "energia_cer": Tabella(Cer, "cer", "denominazione", lambda o: o.denominazione),
    "energia_cer_cabine": Tabella(CerCabina, "cer", "codice_ac", lambda o: " – ".join(x for x in (o.codice_ac, o.denominazione) if x)),
    "energia_cer_ruoli": Tabella(CerRuolo, "cer", "cer_id", lambda o: o.ruolo),
    "energia_cer_pod": Tabella(CerPod, "cer", "pod", lambda o: f"{o.pod} ({o.ruolo})"),
}


async def prepara(sessione, tabella: str, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    v = dict(valori)
    altra = [] if attuale is None else [lambda m: m.id != attuale.id]
    cer_id = finale(v, attuale, "cer_id")
    if tabella == "energia_cer":
        in_ordine(finale(v, attuale, "data_costituzione"), finale(v, attuale, "data_adesione"),
                  "L'adesione dell'ente è precedente alla costituzione della CER")
        return v
    dal, al = finale(v, attuale, "dal"), finale(v, attuale, "al")
    in_ordine(dal, al, "«Al» è precedente a «Dal»")
    if tabella == "energia_cer_cabine":
        codice = finale(v, attuale, "codice_ac")
        if await attivi(sessione, tabella, lambda m: m.cer_id == cer_id, lambda m: m.codice_ac == codice, *altra):
            raise RegolaViolata(f"La cabina {codice} è già registrata in questa CER")
        if attuale is not None and cer_id != attuale.cer_id and await attivi(
                sessione, "energia_cer_pod", lambda m: m.cabina_id == attuale.id):
            raise RegolaViolata("La cabina ha già dei POD: non si può spostare in un'altra CER")
    elif tabella == "energia_cer_ruoli":
        ruolo = finale(v, attuale, "ruolo")
        for r in await attivi(sessione, tabella, lambda m: m.cer_id == cer_id, lambda m: m.ruolo == ruolo, *altra):
            if sovrapposti(dal, al, r.dal, r.al):
                raise RegolaViolata(f"Il ruolo «{ruolo}» è già registrato in questa CER nello stesso periodo")
    elif tabella == "energia_cer_pod":
        await _prepara_pod(sessione, v, attuale, cer_id, altra)
    return v


async def _prepara_pod(sessione, v: dict[str, Any], attuale, cer_id: int, altra: list) -> None:
    pod = leggi_pod(finale(v, attuale, "pod"))
    if pod is None:
        raise RegolaViolata("POD non valido: IT, 3 cifre, E, 8 cifre (es. IT001E00000001)")
    if "pod" in v:
        v["pod"] = pod
    cabina_id = finale(v, attuale, "cabina_id")
    if cabina_id and not await attivi(sessione, "energia_cer_cabine", lambda m: m.id == cabina_id, lambda m: m.cer_id == cer_id):
        raise RegolaViolata("La cabina primaria scelta non è di questa CER")
    for p in await attivi(sessione, "energia_cer_pod", lambda m: m.cer_id == cer_id, lambda m: m.pod == pod, *altra):
        if sovrapposti(finale(v, attuale, "dal"), finale(v, attuale, "al"), p.dal, p.al):
            raise RegolaViolata(f"Il POD {pod} è già in questa CER nello stesso periodo")
    if attuale is not None and "pod" not in v:
        return
    # contatore, impianto e sede con lo stesso POD, solo dove l'utente non ha scritto e se la corrispondenza è una sola
    for campo, tab, colonna in (("contatore_id", "energia_contatori", "codice"), ("impianto_id", "energia_impianti", "pod")):
        if finale(v, attuale, campo) is None:
            trovati = await attivi(sessione, tab, lambda m, c=colonna: getattr(m, c) == pod)
            if len(trovati) == 1:
                v[campo] = trovati[0].id
                if finale(v, attuale, "sede_id") is None and trovati[0].sede_id:
                    v["sede_id"] = trovati[0].sede_id


async def pod_in_piu_cer(sessione) -> dict[str, list[str]]:
    """POD presenti in più CER nello stesso periodo: POD -> nomi delle CER."""
    nomi = {c.id: c.denominazione for c in await attivi(sessione, "energia_cer")}
    per_pod = defaultdict(list)
    for p in await attivi(sessione, "energia_cer_pod", lambda m: m.cer_id.in_(list(nomi))):
        per_pod[p.pod].append(p)
    uscita = {}
    for pod, righe in sorted(per_pod.items()):
        doppi = {x.cer_id for i, a in enumerate(righe) for b in righe[i + 1:]
                 if a.cer_id != b.cer_id and sovrapposti(a.dal, a.al, b.dal, b.al) for x in (a, b)}  # fmt: skip
        if doppi:
            uscita[pod] = sorted(nomi[i] for i in doppi)
    return uscita


async def _padiglioni_dei_pod(sessione, punti: list[CerPod]) -> dict[int, int]:
    """id della riga -> padiglione del suo contatore o, se manca, del suo impianto."""
    uscita: dict[int, int] = {}
    for tabella, campo in (("energia_impianti", "impianto_id"), ("energia_contatori", "contatore_id")):  # il contatore vince
        if ids := {i for p in punti if (i := getattr(p, campo))}:
            di = {o.id: o.padiglione_id for o in await attivi(sessione, tabella, lambda m, ids=ids: m.id.in_(ids))}
            uscita |= {p.id: pad for p in punti if (pad := di.get(getattr(p, campo)))}
    return uscita


async def riepilogo(sessione, oggi: date | None = None) -> dict[str, Any]:
    """Ogni CER con ruoli dell'ente, cabine e POD di oggi, più gli avvisi. I POD delle sedi e dei padiglioni in costruzione non si contano
    (`in_costruzione`); gli avvisi sono verifiche di lavoro e li comprendono."""
    es = await esclusioni(sessione)
    oggi = oggi or date.today()

    def vale(o) -> bool:
        return sovrapposti(o.dal, o.al, oggi, oggi)

    elenco = sorted(await attivi(sessione, "energia_cer"), key=lambda c: c.denominazione.lower())
    cabine, ruoli, punti = defaultdict(list), defaultdict(list), defaultdict(list)
    for c in await attivi(sessione, "energia_cer_cabine"):
        cabine[c.cer_id].append(TABELLE["energia_cer_cabine"].etichetta(c))
    for r in await attivi(sessione, "energia_cer_ruoli"):
        if vale(r):
            ruoli[r.cer_id].append(r.ruolo)
    for p in await attivi(sessione, "energia_cer_pod"):
        if vale(p):
            punti[p.cer_id].append(p)
    avvisi = [f"Il POD {p} è in più CER nello stesso periodo: {', '.join(n)}" for p, n in (await pod_in_piu_cer(sessione)).items()]
    uscita = []
    padiglioni = await _padiglioni_dei_pod(sessione, [p for v in punti.values() for p in v]) if es.padiglioni else {}
    for c in elenco:
        miei = punti[c.id]
        senza = sum(p.cabina_id is None for p in miei)
        if senza:
            avvisi.append(f"{c.denominazione}: {senza} POD senza cabina primaria")
        miei = es.filtra(miei, padiglione_di=lambda p: padiglioni.get(p.id))
        uscita.append({
            "id": c.id, "denominazione": c.denominazione, "stato": c.stato, "atto_adesione": c.atto_adesione,
            "atto_link": c.atto_link, "documenti_link": c.documenti_link, "cartella_documenti": c.cartella_documenti,
            "sito": c.sito, "cabine": sorted(cabine[c.id]), "ruoli": sorted(set(ruoli[c.id]), key=RUOLI.index),
            "pod": len(miei), "pod_per_ruolo": {r: n for r in RUOLI_POD if (n := sum(p.ruolo == r for p in miei))},
            "potenza_kw": float(sum(p.potenza_kw or 0 for p in miei)),
        })  # fmt: skip
    return {"cer": uscita, "avvisi": avvisi, "in_costruzione": es.come_dict()}


async def scheda_sede(sessione, sede) -> list[Sezione]:
    punti = await attivi(sessione, "energia_cer_pod", lambda m: m.sede_id == sede.id)
    if not punti:
        return []
    nomi = {c.id: c.denominazione for c in await attivi(sessione, "energia_cer")}
    cabine = {c.id: c.codice_ac for c in await attivi(sessione, "energia_cer_cabine")}
    doppi = sorted({p.pod for p in punti} & set(await pod_in_piu_cer(sessione)))
    return [Sezione("Comunità energetiche", "cer", "attenzione" if doppi else "ok",
                    f"POD in più CER nello stesso periodo: {', '.join(doppi)}" if doppi else None,
                    colonne=["CER", "POD", "Ruolo", "Cabina primaria", "Potenza kW", "Dal", "Al"],
                    righe=[[nomi.get(p.cer_id), p.pod, p.ruolo, cabine.get(p.cabina_id), p.potenza_kw, p.dal, p.al] for p in punti])]
