"""Energia – letture da Elyx ed Ento: consumi mensili, curve quartorarie e produzione degli impianti, da
[ClienteEnergia] agli archivi di AURA. Scritte contro l'interfaccia e provate con un cliente finto: funzionano appena un
cliente vero è documentato (common/energia/cliente.py).

- consumi    → `energia_consumi`, una serie per fonte (consumi.importa): fonti diverse non si sovrascrivono;
- curve      → archivio delle curve del POD (curve.registra), con la regola della fonte che prevale (fonti.py);
- produzione → come le curve, sul punto `IMP<id>` dell'impianto. L'impianto della fonte si riconosce dall'abbinamento
  salvato (`energia_codici_impianto`), poi dai codici (GAUDÌ, CENSIMP), poi dal POD se ha un solo impianto; altrimenti
  lo sceglie l'utente.

Senza `conferma` si dice soltanto che cosa cambierebbe. Un errore ferma il suo punto, non gli altri.
"""

from __future__ import annotations

from datetime import UTC, date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from common.energia import cliente as C
from common.energia import curve as CU
from common.energia import curve_dati as CD
from common.energia.produzione import Impianto
from common.energia.registro import RegolaViolata, Tabella
from common.nocobase import scrittura
from common.nocobase.modelli import BaseNocobase, _fk, _i, _id, _Sistema

COSE = {"consumi": "Consumi mensili", "curve": "Curve di carico", "produzione": "Produzione degli impianti"}
MAX_GIORNI = 550  # 18 mesi
_ENERGIA = ("kWh", "kWh t")


class CodiceImpianto(_Sistema, BaseNocobase):
    """Riferimento di un impianto di produzione in un'altra fonte."""

    __tablename__ = "energia_codici_impianto"
    __table_args__ = (UniqueConstraint("fonte", "riferimento", name="uq_energia_codici_impianto"),)

    id: Mapped[int] = _id()
    fonte: Mapped[str] = mapped_column(String(10), info=_i("Fonte", tipo="scelta", opzioni=["elyx", "ento"]))
    riferimento: Mapped[str] = mapped_column(String(200), info=_i("Riferimento", aiuto="Codice o nome usato dalla fonte"))
    impianto_id: Mapped[int] = _fk("energia_impianti", "Impianto", nullable=False)


TABELLE = {"energia_codici_impianto": Tabella(CodiceImpianto, "collegamenti", "riferimento", lambda o: f"{o.fonte}: {o.riferimento}")}


def serie(valori: list[C.ValoreCurva], dal: date, al: date) -> CD.Serie:
    """Misure della fonte controllate: con il fuso orario, ogni 15 minuti, senza ripetizioni; quelle fuori dal periodo
    chiesto non si usano."""
    uscita: CD.Serie = {}
    inizio, fine = CD._mezzanotte(dal), CD._mezzanotte(al + timedelta(days=1))
    for x in valori:
        if x.inizio.tzinfo is None:
            raise CD.CurvaNonValida("misure senza fuso orario")
        t = x.inizio.astimezone(UTC)
        if t.minute % CD.PASSO or t.second or t.microsecond:
            raise CD.CurvaNonValida(f"misure non ogni {CD.PASSO} minuti")
        if t in uscita:
            raise CD.CurvaNonValida("intervallo ripetuto")
        v = Decimal(str(x.valore))
        if not v.is_finite():
            raise CD.CurvaNonValida("valore non numerico")
        if inizio <= t < fine:
            uscita[t] = v
    return uscita


def _periodo(dal: date, al: date) -> None:
    if al < dal:
        raise RegolaViolata("La data finale viene prima di quella iniziale")
    if (al - dal).days >= MAX_GIORNI:
        raise RegolaViolata("Periodo troppo lungo: al massimo 18 mesi per volta")


async def consumi(s, fonte: str, cliente: C.ClienteEnergia, anni: list[int], utente: str, conferma: bool) -> dict[str, Any]:
    """Consumi degli anni chiesti per i contatori collegati alla fonte (`id_elyx`, `id_ento`)."""
    from common.energia import consumi as CO
    from common.energia.forniture import Contatore, unita
    from common.energia.importa_forniture import ConsumiLetti, ConsumoLetto

    collegati = {getattr(c, f"id_{fonte}"): c for c in (await s.scalars(select(Contatore).where(Contatore.valido_al.is_(None)))).all()
                 if getattr(c, f"id_{fonte}")}  # fmt: skip
    letti, scartati, ignoti, visti = ConsumiLetti(), [], set(), set()
    for anno in sorted(set(anni)):
        for x in await cliente.consumi_mensili(anno):
            c = collegati.get(x.punto)
            if c is None:
                ignoti.add(x.punto)
                continue
            nome, mia = f"{c.vettore} {c.codice}, {x.anno}/{x.mese:02d}", unita(c.vettore)
            fattore = 1 if x.unita == mia else 1000 if x.unita == "MWh" and mia in _ENERGIA else None
            motivo = ("mese o anno non valido" if not 0 <= x.mese <= 12 or x.anno != anno else
                      "riga ripetuta" if (c.id, x.anno, x.mese) in visti else
                      f"unità «{x.unita}» diversa da {mia}" if fattore is None else None)  # fmt: skip
            if motivo:
                scartati.append(f"{nome}: {motivo}")
                continue
            visti.add((c.id, x.anno, x.mese))
            valori = {k: getattr(x, k) for k in CO._CAMPI}
            for k in ("consumo", "f1", "f2", "f3"):
                valori[k] = valori[k] * fattore if valori[k] is not None else None
            letti.righe.append(ConsumoLetto(c.vettore, c.codice, x.anno, x.mese, valori))
    if ignoti:
        letti.avvisi.append(f"{len(ignoti)} punti della fonte non sono collegati a un contatore: prima sincronizza i contatori")
    if scartati:
        letti.avvisi.append(f"{len(scartati)} righe non usate: {'; '.join(scartati[:10])}{'…' if len(scartati) > 10 else ''}")
    return await CO.importa(s, letti, utente, conferma, fonte)


async def _archivia(s, radice: Path, punto: CU.Punto, grandezza: str, valori: list[C.ValoreCurva], dal: date, al: date, fonte: str,
                    utente: str, conferma: bool) -> dict[str, Any]:  # fmt: skip
    r: dict[str, Any] = {"codice": punto.codice, "descrizione": punto.descrizione, "grandezza": grandezza, "mesi": [], "errore": None}
    try:
        r["mesi"] = await CU.registra(s, radice, punto, grandezza, serie(valori, dal, al), fonte, utente, prova=not conferma)
    except CD.CurvaNonValida as e:
        r["errore"] = str(e)
    return r


async def curve(s, fonte: str, cliente: C.ClienteEnergia, radice: Path, grandezze: list[str], dal: date, al: date, utente: str,
                conferma: bool, codici: list[str] | None = None) -> dict[str, Any]:  # fmt: skip
    """Curve dei POD collegati alla fonte (tutti, o i soli `codici`). Il commit lo fa il chiamante."""
    from common.energia.forniture import ELETTRICITA, Contatore

    _periodo(dal, al)
    if not grandezze or any(g not in CD.GRANDEZZE or g == "produzione" for g in grandezze):
        raise RegolaViolata("Grandezza non valida")
    esiti, senza = [], []
    for c in (await s.scalars(select(Contatore).where(Contatore.valido_al.is_(None), Contatore.vettore == ELETTRICITA)
                              .order_by(Contatore.codice))).all():  # fmt: skip
        rif, pod = getattr(c, f"id_{fonte}"), CU._pod(c.codice)
        if not rif or pod is None or (codici and pod not in codici):
            continue
        for g in grandezze:
            if valori := await cliente.curve(rif, g, dal, al):
                esiti.append(await _archivia(s, radice, CU.Punto(pod, "pod", c.descrizione or "", c.sede_id), g, valori, dal, al,
                                             fonte, utente, conferma))  # fmt: skip
            else:
                senza.append(f"{pod} ({CD.GRANDEZZE[g][0].lower()})")
    return {"punti": esiti, "senza_dati": senza, "da_abbinare": []}


async def produzione(s, fonte: str, cliente: C.ClienteEnergia, radice: Path, dal: date, al: date, utente: str, conferma: bool,
                     scelti: dict[str, int] | None = None) -> dict[str, Any]:  # fmt: skip
    """Produzione quartoraria degli impianti della fonte. `scelti`: impianti indicati dall'utente {riferimento: id}; alla
    conferma si ricordano."""
    _periodo(dal, al)
    nostri = {i.id: i for i in (await s.scalars(select(Impianto).where(Impianto.valido_al.is_(None)))).all()}
    salvati = {r.riferimento: r for r in (await s.scalars(select(CodiceImpianto).where(CodiceImpianto.fonte == fonte))).all()}
    scelti = {k: v for k, v in (scelti or {}).items() if v in nostri}
    esiti, senza, da_abbinare, usati = [], [], [], {}
    della_fonte = await cliente.impianti()
    for x in della_fonte:
        r = salvati.get(x.riferimento)
        i = scelti.get(x.riferimento) or (r.impianto_id if r is not None and r.valido_al is None and r.impianto_id in nostri else None)
        proposte, certo = _riconosci(x, list(nostri.values()), della_fonte)
        if i is None and certo and len(proposte) == 1:
            i = proposte[0].id
        if i is None or i in usati:
            motivo = f"L'impianto è già abbinato a «{usati[i]}»" if i else "Impianto da scegliere"
            da_abbinare.append({"riferimento": x.riferimento, "descrizione": x.descrizione(), "messaggio": motivo,
                                "proposte": [{"id": p.id, "etichetta": p.denominazione} for p in proposte]})  # fmt: skip
            continue
        usati[i] = x.descrizione()
        if conferma:
            await _ricorda(s, fonte, x.riferimento, i, r, utente)
        valori = await cliente.produzione(x.riferimento, dal, al)
        m = nostri[i]
        if not valori:
            senza.append(m.denominazione)
            continue
        punto = CU.Punto(CU.codice_impianto(i), "impianto", m.denominazione, m.sede_id, i)
        esiti.append(await _archivia(s, radice, punto, "produzione", valori, dal, al, fonte, utente, conferma))
    return {"punti": esiti, "senza_dati": senza, "da_abbinare": da_abbinare}


def _riconosci(x: C.Impianto, nostri: list[Impianto], della_fonte: list[C.Impianto]) -> tuple[list[Impianto], bool]:
    """Impianti di AURA con lo stesso codice GAUDÌ o CENSIMP, altrimenti quelli sullo stesso POD; e se l'abbinamento è
    certo. Sullo stesso POD possono stare più impianti: è certo solo se anche la fonte ne ha uno solo."""

    def pulito(v: Any) -> str:
        return "".join(str(v or "").upper().split())

    codici = {pulito(x.gaudi), pulito(x.censimp)} - {""}
    if trovati := [i for i in nostri if codici & {pulito(i.gaudi_impianto), pulito(i.gaudi_up), pulito(i.censimp)}]:
        return trovati, True
    pod = CU._pod(x.pod)
    return [i for i in nostri if pod and CU._pod(i.pod) == pod], sum(CU._pod(y.pod) == pod for y in della_fonte) == 1


async def _ricorda(s, fonte: str, riferimento: str, impianto_id: int, riga: CodiceImpianto | None, utente: str) -> None:
    if riga is None:
        await scrittura.inserisci(s, CodiceImpianto, utente, {"fonte": fonte, "riferimento": riferimento, "impianto_id": impianto_id})
    elif riga.impianto_id != impianto_id or riga.valido_al is not None:
        riga.impianto_id, riga.valido_al = impianto_id, None
        scrittura.segna_modifica(riga, utente)
