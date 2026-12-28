"""Le superfici di una sede, tutte insieme e ciascuna con la sua definizione (scheda «Superfici» di Patrimonio → Sedi,
28/12/2026).

Nel database la stessa parola indica cose diverse: metri quadri calpestabili, lordi, catastali, di terreno, locati,
riscaldati. Qui ogni voce dice che cosa misura, che cosa comprende e da dove viene; l'app le disegna su uno schema con la
stessa chiave (`ui/patrimonio/schema_superfici.dart`). Una voce nuova si aggiunge a [VOCI] e, se si vede, al disegno.

Le voci di altre aree (locazioni, diagnosi, antincendio) si leggono solo se il gruppo dell'utente le vede.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.dati_ente.db import colonne_presenti, colonne_tabella
from common.dati_ente.modelli import Catasto, Padiglione, Sede

EDIFICIO, SUOLO, CATASTO, USI = "edificio", "suolo", "catasto", "usi"
GRUPPI = {
    EDIFICIO: "Dell'edificio",
    SUOLO: "All'aperto e in copertura",
    CATASTO: "Al catasto",
    USI: "Parti dell'edificio secondo l'uso",
}


@dataclass(frozen=True)
class Voce:
    chiave: str
    nome: str
    gruppo: str
    misura: str  # che cosa si misura, in una frase
    comprende: str
    esclude: str
    fonte: str  # dove si modifica
    campo: str | None = None  # colonna di `sedi`: si modifica dalla scheda


VOCI = (
    Voce("interna", "Superficie interna", EDIFICIO,
         "I metri quadri dentro i muri, sommati su tutti i piani.",
         "locali, corridoi, scale, seminterrati e locali tecnici", "muri, balconi, terrazze, portici",
         "Patrimonio → Sedi", "superficie_interna_mq"),
    Voce("lorda", "Superficie lorda", EDIFICIO,
         "Come la interna, ma misurata al filo esterno dei muri: è sempre più grande.",
         "muri esterni e interni, vani scala e ascensore", "balconi, terrazze, aree esterne",
         "Patrimonio → Sedi", "superficie_lorda_mq"),
    Voce("padiglioni_interna", "Interna dei padiglioni", EDIFICIO,
         "La somma delle superfici interne scritte sui padiglioni della sede.",
         "solo i padiglioni in cui è compilata", "le parti della sede che non sono padiglioni",
         "Patrimonio → Padiglioni"),
    Voce("padiglioni_lorda", "Lorda dei padiglioni", EDIFICIO,
         "La somma delle superfici lorde scritte sui padiglioni della sede.",
         "solo i padiglioni in cui è compilata", "le parti della sede che non sono padiglioni",
         "Patrimonio → Padiglioni"),
    Voce("scoperta", "Superficie scoperta", SUOLO,
         "Le coperture su cui si cammina: né interne né esterne.",
         "terrazze, lastrici praticabili, balconi", "tetti non praticabili, cortili, giardini",
         "Patrimonio → Sedi", "superficie_scoperta_mq"),
    Voce("pavimentata", "Superficie pavimentata", SUOLO,
         "Il suolo esterno con una pavimentazione.",
         "parcheggi, strade interne, cortili, marciapiedi", "l'area sotto l'edificio, le aree verdi",
         "Patrimonio → Sedi", "superficie_pavimentata_mq"),
    Voce("verde", "Superficie verde", SUOLO,
         "Il suolo esterno a verde.",
         "prati, aiuole, alberature", "l'area sotto l'edificio, le aree pavimentate",
         "Patrimonio → Sedi", "superficie_verde_mq"),
    Voce("catastale", "Superficie catastale", CATASTO,
         "Un valore convenzionale dell'Agenzia delle Entrate per i fabbricati (D.P.R. 138/1998), non una misura di cantiere.",
         "muri e, in percentuale, balconi, terrazze e pertinenze", "il terreno intorno all'edificio",
         "Patrimonio → Catasto (somma delle unità)"),
    Voce("terreno", "Superficie dei terreni", CATASTO,
         "L'area delle particelle del Catasto Terreni collegate alla sede.",
         "tutto il suolo della particella, anche quello sotto l'edificio", "i piani dell'edificio",
         "Patrimonio → Catasto (somma delle particelle)"),
    Voce("utile_energia", "Superficie utile della diagnosi", USI,
         "I metri quadri climatizzati considerati dalla diagnosi energetica vigente.",
         "i locali riscaldati o raffrescati", "autorimesse, depositi e locali senza impianto",
         "Energia → Diagnosi"),
    Voce("antincendio", "Superficie della struttura antincendio", USI,
         "La parte della sede considerata nel piano di adeguamento antincendio.",
         "le strutture del documento di strategia", "le parti non soggette",
         "Prev. incendi → Adeguamento"),
    Voce("compartimento", "Compartimento più grande", USI,
         "Il compartimento antincendio più esteso: una sola parte dell'edificio, non un totale.",
         "lo spazio fra pareti e porte tagliafuoco (tutto l'edificio, se non è diviso)", "gli altri compartimenti",
         "Patrimonio → Sedi", "max_comparto"),
    Voce("locata_attiva", "Data in locazione", USI,
         "La parte affittata ad altri con i contratti in corso.",
         "la superficie scritta nel contratto", "i contratti chiusi",
         "Affitti → Locazioni attive"),
    Voce("locata_passiva", "Presa in locazione", USI,
         "La parte che l'ente ha in affitto con i contratti in corso.",
         "la superficie scritta nel contratto", "i contratti chiusi",
         "Affitti → Locazioni passive"),
)  # fmt: skip

Vede = Callable[[str], Awaitable[bool]]


def _somma(valori: list[Decimal | float | None]) -> tuple[float | None, int]:
    pieni = [float(v) for v in valori if v is not None]
    return (round(sum(pieni), 2) if pieni else None), len(pieni)


async def _righe(s: AsyncSession, modello, sede_id: int, colonna: str, *condizioni) -> list[Any]:
    """I valori di [colonna] nelle righe valide della sede; vuoto se la tabella o la colonna non ci sono ancora."""
    reali = await colonne_tabella(s, modello.__tablename__)
    if not reali or colonna not in reali:
        return []
    q = select(getattr(modello, colonna)).where(modello.sede_id == sede_id, *condizioni)
    if "valido_al" in reali:
        q = q.where(modello.valido_al.is_(None))
    return list((await s.scalars(q)).all())


async def leggi(s: AsyncSession, sede: Sede, vede: Vede) -> dict[str, Any]:
    """Tutte le voci con valore, righe sommate e definizione; `controlli`: i conti che non tornano, in parole."""
    from common.affitti.modelli import LocazioneAttiva, LocazionePassiva
    from common.energia.edifici import Diagnosi
    from common.prevenzione_incendi.strategia import Struttura

    presenti = set(await colonne_presenti(s, Sede))
    valori: dict[str, dict[str, Any]] = {}

    def metti(chiave: str, righe: list[Any]) -> None:
        somma, piene = _somma(righe)
        valori[chiave] = {"valore": somma, "righe": piene, "senza_dato": len(righe) - piene}

    for v in VOCI:
        if v.campo and v.campo in presenti:
            n = getattr(sede, v.campo)
            valori[v.chiave] = {"valore": None if n is None else float(n), "righe": None, "senza_dato": 0}

    metti("padiglioni_interna", await _righe(s, Padiglione, sede.id, "superficie_interna_mq"))
    metti("padiglioni_lorda", await _righe(s, Padiglione, sede.id, "superficie_lorda_mq"))
    # una riga di catasto è un fabbricato o un terreno: quella dell'altro tipo non è un dato che manca
    metti("catastale", [x for x in await _righe(s, Catasto, sede.id, "superficie_catastale_mq") if x is not None])
    metti("terreno", [x for x in await _righe(s, Catasto, sede.id, "superficie_terreno_mq") if x is not None])
    if await vede("energia.diagnosi"):
        metti("utile_energia", await _righe(s, Diagnosi, sede.id, "superficie_utile_mq", Diagnosi.stato == "Vigente"))
    if await vede("prevenzione_incendi.adeguamento"):
        metti("antincendio", await _righe(s, Struttura, sede.id, "superficie_mq"))
    for chiave, voce, m in (("locata_attiva", "affitti.attive", LocazioneAttiva), ("locata_passiva", "affitti.passive", LocazionePassiva)):
        if await vede(voce):
            metti(chiave, await _righe(s, m, sede.id, "superficie_mq", m.stato == "In corso"))

    voci = [{**asdict(v), **valori[v.chiave]} for v in VOCI if v.chiave in valori]
    return {"gruppi": [{"chiave": k, "nome": n} for k, n in GRUPPI.items()], "voci": voci,
            "controlli": controlli({k: x["valore"] for k, x in valori.items()})}  # fmt: skip


def _it(n: float) -> str:
    return f"{n:,.2f}".rstrip("0").rstrip(".").replace(",", "§").replace(".", ",").replace("§", ".")


def controlli(v: dict[str, float | None]) -> list[str]:
    """Le incoerenze fra le superfici: nessuna corregge niente, servono a chi compila."""
    out = []
    interna, lorda = v.get("interna"), v.get("lorda")
    if interna and lorda and lorda < interna:
        out.append(f"La lorda ({_it(lorda)} m²) è più piccola della interna ({_it(interna)} m²): probabilmente sono scambiate.")
    if not interna:
        out.append("Manca la superficie interna: la usano gli elenchi delle sedi e gli obblighi di APE e diagnosi.")
    padiglioni = v.get("padiglioni_interna")
    if interna and padiglioni and padiglioni > interna * 1.01:
        out.append(f"I padiglioni sommati ({_it(padiglioni)} m²) superano la superficie interna della sede ({_it(interna)} m²).")
    terreno = v.get("terreno")
    fuori = (v.get("pavimentata") or 0) + (v.get("verde") or 0)
    if terreno and fuori > terreno * 1.01:
        out.append(f"Pavimentata e verde insieme ({_it(fuori)} m²) superano i terreni al catasto ({_it(terreno)} m²): "
                   "può mancare una particella.")  # fmt: skip
    for chiave, nome in (("utile_energia", "la superficie utile della diagnosi"), ("compartimento", "il compartimento più grande")):
        x = v.get(chiave)
        limite = max(interna or 0, lorda or 0)
        if x and limite and x > limite * 1.05:
            out.append(f"{nome[0].upper()}{nome[1:]} ({_it(x)} m²) supera la superficie della sede ({_it(limite)} m²).")
    return out
