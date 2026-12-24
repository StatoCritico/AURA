"""Interfaccia unica verso la fonte delle fatture: web service SOAP o cartella di file.

Per chi la usa: `elenca` (fatture disponibili), `leggi` (il file di una fattura), `stato` (liquidazione e mandato). Si apre con
`collegamento.apri(sessione, ente_id, impostazioni)`, che sceglie la fonte configurata e chiude le connessioni.

`capacita` dice che cosa la fonte sa fare: una funzione non abbinata nella mappatura risponde [NonConfigurato], mai un
elenco vuoto che sembrerebbe «nessuna fattura».
"""

from __future__ import annotations

import hashlib
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from common import percorsi
from common.contabilita.gestionale import mappatura as MA
from common.contabilita.gestionale.soap import ClienteSoap, ErroreSoap

MANCANO = ("Riferimenti del gestionale contabile non ancora disponibili: mancano il WSDL, le credenziali o l'abbinamento delle operazioni "
           "(Contabilità → Gestionale contabile)")  # fmt: skip


class NonConfigurato(ErroreSoap):
    pass


@dataclass
class Documento:
    """Una fattura nella fonte. `id` va passato a `leggi` e `stato`; gli altri dati mancano se la fonte non li dà nell'elenco (la cartella
    dà solo id e nome: il resto si ricava dal file con common/contabilita/fatturapa.py)."""

    id: str
    nome_file: str | None = None
    numero: str | None = None
    data: date | None = None
    fornitore: str | None = None
    partita_iva: str | None = None
    cig: list[str] = field(default_factory=list)
    totale: Decimal | None = None
    stato: str | None = None


class Adattatore(ABC):
    tipo: str  # cartella | soap

    @abstractmethod
    def capacita(self) -> set[str]:
        """Nomi delle funzioni neutre (mappatura.FUNZIONI) utilizzabili: elenco_fatture, fattura_xml, stato_fattura..."""

    @abstractmethod
    async def esegui(self, funzione: str, **valori: Any) -> MA.Letto:
        """Funzione neutra di lettura, con le righe come dizionari."""

    async def elenca(self, *, cig: str | None = None, partita_iva: str | None = None, dal: date | None = None, al: date | None = None,
                     stato: str | None = None) -> tuple[list[Documento], list[str]]:  # fmt: skip
        """(documenti, avvisi). La fonte può ignorare un filtro (lo dice negli avvisi): chi chiama controlla i dati della fattura."""
        r = await self.esegui("elenco_fatture", cig=cig, partita_iva=partita_iva, dal=dal, al=al, stato=stato)
        doc = [Documento(**{k: x.get(k) for k in ("nome_file", "numero", "data", "fornitore", "partita_iva", "totale", "stato")}, id=str(x["id"]),
                         cig=separa_cig(x.get("cig"))) for x in r.righe if x.get("id")]  # fmt: skip
        return doc, r.avvisi

    async def leggi(self, id_: str) -> tuple[bytes, str]:
        """(contenuto, nome) del file di una fattura: XML o p7m com'è nella fonte."""
        r = await self.esegui("fattura_xml", id=id_)
        if not r.righe or not r.righe[0].get("contenuto"):
            raise ErroreSoap("Il gestionale non ha restituito il file della fattura" + (f": {r.avvisi[0]}" if r.avvisi else ""))
        contenuto = r.righe[0]["contenuto"]
        nome = Path(str(r.righe[0].get("nome_file") or "").replace("\\", "/")).name
        if not nome:
            nome = f"{hashlib.sha256(contenuto).hexdigest()[:16]}.xml{'' if contenuto.lstrip()[:1] == b'<' else '.p7m'}"
        return contenuto, nome[:200]

    async def stato(self, id_: str) -> dict[str, Any]:
        """Stato nella fonte: stato, liquidazione_numero, liquidazione_data, importo_liquidato, mandato_numero, mandato_data, importo_pagato (solo
        quelli presenti). NonConfigurato se la fonte non lo sa dire (cartella)."""
        r = await self.esegui("stato_fattura", id=id_)
        return r.righe[0] if r.righe else {}


def separa_cig(v: Any) -> list[str]:
    return [x for x in str(v or "").upper().replace(";", " ").replace(",", " ").split() if x]


class AdattatoreSoap(Adattatore):
    tipo = "soap"

    def __init__(self, mappa: MA.Mappatura, struttura: dict[str, Any] | None, cliente: ClienteSoap | None):
        self.mappa, self.struttura, self.cliente = mappa, struttura, cliente

    def capacita(self) -> set[str]:
        if self.struttura is None or self.cliente is None:
            return set()
        return set(self.mappa.funzioni) - set(MA.problemi(self.mappa, self.struttura))

    async def esegui(self, funzione: str, **valori: Any) -> MA.Letto:
        if self.struttura is None or self.cliente is None or funzione not in self.mappa.funzioni:
            raise NonConfigurato(f"{MANCANO}. Manca: «{MA.FUNZIONI[funzione].titolo}»")
        return await MA.esegui(funzione, self.mappa, self.struttura, self.cliente, valori)


MAX_FILE = 5000
MAX_LIVELLI = 4


class AdattatoreCartella(Adattatore):
    """File XML e p7m (o zip) deposti in una sottocartella dell'archivio, da un'esportazione del gestionale o a mano. I file non si
    toccano; l'identificativo è il percorso nella cartella. I dati si leggono dal file, quindi qui l'elenco dà solo i nomi."""

    tipo = "cartella"

    def __init__(self, radice: Path, max_byte: int):
        self.radice, self.max_byte = radice, max_byte
        self.avvisi: list[str] = []

    def capacita(self) -> set[str]:
        return {"elenco_fatture", "fattura_xml"} if self.radice.is_dir() else set()

    async def esegui(self, funzione: str, **valori: Any) -> MA.Letto:
        import asyncio

        if funzione not in ("elenco_fatture", "fattura_xml"):
            raise NonConfigurato(f"La cartella contiene solo i file delle fatture: «{MA.FUNZIONI[funzione].titolo}» arriverà dal web service del gestionale")
        if funzione == "fattura_xml":
            contenuto = await asyncio.to_thread(self._contenuto, str(valori.get("id") or ""))
            return MA.Letto([{"contenuto": contenuto, "nome_file": Path(str(valori["id"])).name}])
        return await asyncio.to_thread(self._elenco)

    def _contenuto(self, id_: str) -> bytes:
        base = self.radice.resolve()
        f = (base / id_).resolve()
        if base not in f.parents or not f.is_file():
            raise ErroreSoap(f"File non trovato nella cartella: {id_[:200]}")
        if f.stat().st_size > self.max_byte:
            raise ErroreSoap(f"File oltre {self.max_byte // 1048576} MB: {id_[:200]}")
        try:
            return f.read_bytes()
        except OSError as e:
            raise ErroreSoap(f"File non leggibile: {id_[:200]}") from e

    def _elenco(self) -> MA.Letto:
        if not self.radice.is_dir():
            raise ErroreSoap(f"La cartella «{self.radice.name}» non c'è nell'archivio o non è raggiungibile")
        uscita = MA.Letto()
        for cartella, sotto, nomi in os.walk(self.radice, onerror=lambda e: uscita.avvisi.append(f"Cartella non leggibile: {Path(e.filename or '').name}")):
            rel = Path(cartella).relative_to(self.radice)
            sotto[:] = sorted(s for s in sotto if not s.startswith((".", "~"))) if len(rel.parts) < MAX_LIVELLI else []
            for n in sorted(nomi):
                if n.startswith((".", "~")) or not n.lower().endswith((".xml", ".p7m", ".zip")):
                    continue
                if len(uscita.righe) >= MAX_FILE:
                    uscita.avvisi.append(f"La cartella ha più di {MAX_FILE} file: letti solo i primi. Dividila in cartelle per anno")
                    return uscita
                uscita.righe.append({"id": (rel / n).as_posix(), "nome_file": n})
        return uscita


def cartella(sottocartella: str) -> Path:
    """Cartella nell'archivio (AURA_ARCHIVIO_CONTRATTI), PercorsoNonValido se il nome non va bene."""
    sotto = percorsi.normalizza(sottocartella)
    if sotto == percorsi.RADICE_STESSA:
        raise percorsi.PercorsoNonValido("Indica una sottocartella dedicata alle fatture, non tutto l'archivio")
    return percorsi.radice() / sotto
