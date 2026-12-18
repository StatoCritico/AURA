"""Costruzione e parsing delle URN NIR usate da Normattiva.

Formato (specifica API OpenData):
    urn:nir:<autorita>:<denominazione>:<estremi>[<art>][<versione>]
    estremi  ::= yyyy-mm-dd;numero | yyyy;numero | yyyy-mm-dd (atti senza numero)

AURA (11/12/2026): decreti ministeriali e interministeriali. Nella forma NIR l'autorità è il ministero
(`urn:nir:ministero.sviluppo.economico:decreto:2008-01-22;37`), ma le API di Normattiva la rifiutano
(HTTP 400, «urn assente o non valido», provato l'11/12/2026) e accettano solo l'emettitore «stato»:
`urn:nir:stato:decreto:2008-01-22;37` (DM 37/2008, trovato). Come per i D.P.R., la forma ministeriale si
legge e diventa quella accettata; l'autorità originale resta in `emettitore` (per la citazione e per
riscrivere la URN com'era, `nir`). Le URN senza numero (`...:decreto:2018-01-17`) si leggono, ma
Normattiva pubblica solo gli atti numerati (la ricerca per data non trova i DM senza numero, es. le NTC
2018 o il Codice di prevenzione incendi del 3/8/2015): il client li cerca per data e, se non ci sono,
risponde «atto non trovato».
    art      ::= ~art<n> | :<allegato>~art<n>
    versione ::= @originale | !vig=yyyy-mm-dd
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from datetime import date

# Denominazione leggibile -> (autorità, denominazione URN)
TIPI_ATTO: dict[str, tuple[str, str]] = {
    "legge": ("stato", "legge"),
    "legge costituzionale": ("stato", "legge.costituzionale"),
    "decreto legislativo": ("stato", "decreto.legislativo"),
    "decreto-legge": ("stato", "decreto.legge"),
    "decreto legge": ("stato", "decreto.legge"),
    # le API di Normattiva rifiutano la forma NIR "presidente.repubblica:decreto" (HTTP 400)
    # e accettano solo quella con emettitore "stato"
    "decreto del presidente della repubblica": ("stato", "decreto.del.presidente.della.repubblica"),
    "decreto del presidente del consiglio dei ministri": (
        "stato",
        "decreto.del.presidente.del.consiglio.dei.ministri",
    ),
    "regio decreto": ("stato", "regio.decreto"),
    "costituzione": ("stato", "costituzione"),
    # AURA: decreti ministeriali e interministeriali, su Normattiva «DECRETO» con emettitore «stato»
    "decreto": ("stato", "decreto"),
    "decreto ministeriale": ("stato", "decreto"),
    "decreto interministeriale": ("stato", "decreto"),
}

# Abbreviazioni ricorrenti negli atti amministrativi
ABBREVIAZIONI: dict[str, str] = {
    "l.": "legge",
    "d.lgs.": "decreto legislativo",
    "d.lgs": "decreto legislativo",
    "dlgs": "decreto legislativo",
    "d.l.": "decreto-legge",
    "dl": "decreto-legge",
    "d.p.r.": "decreto del presidente della repubblica",
    "dpr": "decreto del presidente della repubblica",
    "d.p.c.m.": "decreto del presidente del consiglio dei ministri",
    "dpcm": "decreto del presidente del consiglio dei ministri",
    "r.d.": "regio decreto",
    "d.m.": "decreto ministeriale",
    "dm": "decreto ministeriale",
    "d.i.": "decreto interministeriale",
    "di": "decreto interministeriale",
}

# Norme inserite manualmente (regolamenti interni, leggi regionali, altre fonti non
# presenti su Normattiva): URN "urn:nir:locale.<ente>:<tipo>:<data>;<numero>" (il codice
# dell'ente distingue i regolamenti di enti diversi con gli stessi estremi), mai inviate a
# Normattiva. Tipo URN -> descrizione.
AUTORITA_LOCALE = "locale"
TIPI_MANUALI: dict[str, str] = {
    "regolamento": "Regolamento",
    "statuto": "Statuto",
    "legge.regionale": "Legge regionale",
    "regolamento.regionale": "Regolamento regionale",
    "deliberazione": "Deliberazione",
    "decreto": "Decreto",
    "circolare": "Circolare",
    "altro": "Altro atto",
}


def e_manuale(urn: str) -> bool:
    """True per le norme inserite manualmente (da non cercare su Normattiva)."""
    return urn.startswith((f"urn:nir:{AUTORITA_LOCALE}:", f"urn:nir:{AUTORITA_LOCALE}."))


def autorita_locale(autorita: str) -> bool:
    return autorita == AUTORITA_LOCALE or autorita.startswith(f"{AUTORITA_LOCALE}.")


_SUFFISSI = "bis|ter|quater|quinquies|sexies|septies|octies|novies|decies"
_ARTICOLO_SUFFISSO = re.compile(rf"^(\d+)\s*-?\s*({_SUFFISSI})$", re.IGNORECASE)


def articolo_canonico(articolo: str) -> str:
    """Forma interna del numero di articolo: "6bis", "6 bis", "6-bis" -> "6-bis"."""
    return _ARTICOLO_SUFFISSO.sub(r"\1-\2", articolo.strip()).lower()


def articolo_urn(articolo: str) -> str:
    """Forma usata da Normattiva nelle URN: "147-bis" -> "147bis"."""
    return re.sub(r"[\s-]", "", articolo)


# Forma NIR standard -> forma accettata da Normattiva (URN scritte a mano o salvate prima)
_FORME_EQUIVALENTI = {
    ("presidente.repubblica", "decreto"): TIPI_ATTO["decreto del presidente della repubblica"],
    ("presidente.consiglio.ministri", "decreto"): TIPI_ATTO[
        "decreto del presidente del consiglio dei ministri"
    ],
}

# AURA: autorità della forma NIR dei decreti ministeriali (ministero.*, e le altre amministrazioni centrali
# che emanano decreti) e denominazioni di quei decreti: diventano ("stato", "decreto")
PREFISSI_AUTORITA_DECRETI = ("ministero.", "ministeri.", "presidenza.consiglio.ministri.dipartimento.",
                             "agenzia.", "commissario.")  # fmt: skip
DENOMINAZIONI_DECRETI = ("decreto", "decreto.ministeriale", "decreto.interministeriale")


def autorita_decreto(autorita: str, denominazione: str) -> bool:
    """Forma NIR di un decreto ministeriale o interministeriale (autorità diversa da «stato»)."""
    return denominazione in DENOMINAZIONI_DECRETI and (
        autorita.startswith(PREFISSI_AUTORITA_DECRETI) or "+" in autorita)  # fmt: skip


_URN_RE = re.compile(
    r"^urn:nir:(?P<autorita>[a-z0-9.+]+):(?P<denominazione>[a-z.]+):"
    r"(?P<data>\d{4}(?:-\d{2}-\d{2})?)(?:;(?P<numero>[\w-]+))?"
    r"(?::(?P<allegato>\d+))?"
    r"(?:~art(?P<articolo>[\w-]+))?"
    r"(?P<versione>@originale|!vig=\d{4}-\d{2}-\d{2})?$"
)


@dataclass(frozen=True)
class Urn:
    autorita: str
    denominazione: str
    data: str  # "yyyy-mm-dd" oppure "yyyy"
    numero: str
    articolo: str | None = None
    allegato: str | None = None
    vigenza: date | None = None
    originale: bool = False
    # AURA: autorità della forma NIR (es. ministero.interno) quando è diversa da quella accettata da
    # Normattiva; non conta nei confronti
    emettitore: str | None = field(default=None, compare=False)

    @classmethod
    def per_tipo(
        cls,
        tipo: str,
        data: date | str,
        numero: int | str,
        articolo: int | str | None = None,
    ) -> Urn:
        """Costruisce una URN da tipo leggibile o abbreviato (es. "d.lgs.", "legge")."""
        chiave = tipo.strip().lower()
        chiave = ABBREVIAZIONI.get(chiave, chiave)
        if chiave not in TIPI_ATTO:
            raise ValueError(f"Tipo di atto non supportato: {tipo!r}")
        autorita, denominazione = TIPI_ATTO[chiave]
        data_str = data.isoformat() if isinstance(data, date) else data
        return cls(
            autorita=autorita,
            denominazione=denominazione,
            data=data_str,
            numero=str(numero),
            articolo=str(articolo) if articolo is not None else None,
        )

    @classmethod
    def manuale(cls, tipo: str, data: date, numero: str, ente: str) -> Urn:
        """URN di una norma inserita manualmente dall'ente (codice); il numero diventa un
        identificativo."""
        if tipo not in TIPI_MANUALI:
            raise ValueError(f"Tipo di norma non supportato: {tipo!r}")
        identificativo = re.sub(r"[^\w-]+", "-", numero.strip().lower()).strip("-_")
        if not identificativo:
            raise ValueError("Numero non valido")
        return cls(f"{AUTORITA_LOCALE}.{ente}", tipo, data.isoformat(), identificativo)

    @classmethod
    def da_metadati(cls, atto: dict) -> Urn | None:
        """URN dell'atto da un elemento `listaAtti` delle API di ricerca.

        Restituisce None per tipi di atto non gestiti (es. decreti ministeriali).
        """
        try:
            giorno = date(
                int(atto["annoProvvedimento"]),
                int(atto["meseProvvedimento"]),
                int(atto["giornoProvvedimento"]),
            )
            return cls.per_tipo(atto["denominazioneAtto"], giorno, atto["numeroProvvedimento"])
        except (KeyError, TypeError, ValueError):
            return None

    @classmethod
    def parse(cls, valore: str) -> Urn:
        m = _URN_RE.match(valore.strip())
        if not m:
            raise ValueError(f"URN non valida: {valore!r}")
        versione = m["versione"] or ""
        autorita, denominazione = _FORME_EQUIVALENTI.get(
            (m["autorita"], m["denominazione"]), (m["autorita"], m["denominazione"])
        )
        emettitore = None
        if autorita_decreto(autorita, denominazione):
            emettitore, autorita, denominazione = autorita, "stato", "decreto"
        elif (autorita, denominazione) in (("stato", "decreto.ministeriale"), ("stato", "decreto.interministeriale")):
            denominazione = "decreto"  # Normattiva: «decreto.ministeriale» non trovato (HTTP 404)
        if not m["numero"] and len(m["data"]) != 10:
            raise ValueError(f"URN non valida: {valore!r} (senza numero serve la data completa)")
        return cls(
            autorita=autorita,
            denominazione=denominazione,
            data=m["data"],
            numero=m["numero"] or "",
            emettitore=emettitore,
            articolo=articolo_canonico(m["articolo"]) if m["articolo"] else None,
            allegato=m["allegato"],
            vigenza=date.fromisoformat(versione[5:]) if versione.startswith("!vig=") else None,
            originale=versione == "@originale",
        )

    @property
    def atto(self) -> str:
        """URN dell'atto, senza articolo né versione."""
        numero = f";{self.numero}" if self.numero else ""
        return f"urn:nir:{self.autorita}:{self.denominazione}:{self.data}{numero}"

    @property
    def nir(self) -> str:
        """URN dell'atto nella forma NIR originale (es. con l'autorità ministeriale)."""
        if not self.emettitore:
            return self.atto
        numero = f";{self.numero}" if self.numero else ""
        return f"urn:nir:{self.emettitore}:{self.denominazione}:{self.data}{numero}"

    @property
    def con_numero(self) -> bool:
        return bool(self.numero)

    def con_articolo(self, articolo: int | str, allegato: str | None = None) -> Urn:
        return replace(self, articolo=articolo_canonico(str(articolo)), allegato=allegato)

    def alla_data(self, vigenza: date) -> Urn:
        return replace(self, vigenza=vigenza, originale=False)

    def __str__(self) -> str:
        s = self.atto
        if self.allegato:
            s += f":{self.allegato}"
        if self.articolo:
            s += f"~art{articolo_urn(self.articolo)}"
        if self.originale:
            s += "@originale"
        elif self.vigenza:
            s += f"!vig={self.vigenza.isoformat()}"
        return s
