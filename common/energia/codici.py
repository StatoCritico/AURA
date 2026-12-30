"""Energia – abbinamento dei riferimenti esterni alle sedi (codici vecchi, denominazioni dei file, siti di Elyx ed
Ento): tabella `energia_codici_sede`, usata dalle importazioni e dai collegamenti."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy import String, UniqueConstraint, select
from sqlalchemy.orm import Mapped, mapped_column

from common.energia.importa import Importatore, RigaImportata, codice_testo, intestazioni
from common.energia.registro import Tabella
from common.dati_ente import scrittura
from common.dati_ente.modelli import BaseDati, Sede, _fk, _i, _id, _Sistema
from common.patrimonio import codici_sede
from common.patrimonio.catasto_agenzia import e_sede_ambito

FONTI = ("file", "elyx", "ento", "altro")


class CodiceSede(_Sistema, BaseDati):
    """Riferimento di una sede in un'altra fonte."""

    __tablename__ = "energia_codici_sede"
    __table_args__ = (UniqueConstraint("fonte", "riferimento", name="uq_energia_codici_sede"),)

    id: Mapped[int] = _id()
    fonte: Mapped[str] = mapped_column(String(10), default="file", info=_i("Fonte", tipo="scelta", opzioni=list(FONTI)))
    riferimento: Mapped[str] = mapped_column(String(200), info=_i("Riferimento", aiuto="Codice o nome usato dalla fonte"))
    sede_id: Mapped[int] = _fk("sedi", "Sede", nullable=False)


TABELLE = {"energia_codici_sede": Tabella(CodiceSede, "collegamenti", "riferimento", lambda o: f"{o.fonte}: {o.riferimento}")}


async def ricorda(sessione, riferimento: str, sede_id: int, chi: str) -> None:
    """Abbina il riferimento dei file alla sede: vale per le importazioni successive."""
    c = (await sessione.scalars(select(CodiceSede).where(CodiceSede.fonte == "file", CodiceSede.riferimento == riferimento))).first()
    if c is None:
        await scrittura.inserisci(sessione, CodiceSede, chi, {"fonte": "file", "riferimento": riferimento, "sede_id": sede_id})
    else:
        c.sede_id, c.valido_al = sede_id, None
        scrittura.segna_modifica(c, chi)


def _parole(t: str) -> set[str]:
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return {p for p in re.findall(r"[a-z0-9]+", t) if len(p) > 2 and p not in ("ospedale", "via", "viale", "dell", "della")}


def chiave_codice(t: Any) -> str:
    """Codice di sede per il confronto: maiuscolo, solo lettere e cifre, senza zeri iniziali; vuoto se non è un codice."""
    return codici_sede.scritto(t) or ""


def _codici_possibili(testo: str) -> list[str]:
    """Come una fonte può scrivere il codice di una sede: da solo («1abc», «1 ABC», «01ABC») o davanti al nome
    («1ABC - nome», «1 ABC – nome», «1ABC_nome», «1ABC nome»). Un codice in mezzo al testo non vale."""
    t = " ".join(testo.split())
    pezzi = [t, re.split(r"\s[-–—]|[:|/_(\[]", t, maxsplit=1)[0], re.split(r"[^A-Za-z0-9]", t.lstrip("([ "), maxsplit=1)[0]]
    return list(dict.fromkeys(k for p in pezzi if (k := chiave_codice(p))))


class Sedi:
    """Risolve i riferimenti dei file: codice attuale, abbinamento confermato, altrimenti proposte."""

    def __init__(self, sedi: list[Sede], abbinati: dict[str, int]):
        self.sedi = sedi
        self.per_codice = {s.codice.upper(): s.id for s in sedi}
        self.di_ambito = {s.id: codici_sede.ambito(s.codice) for s in sedi if e_sede_ambito(s.codice)}  # sede NXXX -> numero dell'ambito
        self.per_chiave: dict[str, set[int]] = {}
        for s in sedi:
            self.per_chiave.setdefault(chiave_codice(s.codice), set()).add(s.id)
        self.abbinati = {k.strip().upper(): v for k, v in abbinati.items()}

    @classmethod
    async def carica(cls, sessione, scelti: dict[str, int] | None = None) -> Sedi:
        sedi = list((await sessione.scalars(select(Sede).where(Sede.valido_al.is_(None)))).all())
        righe = (await sessione.scalars(select(CodiceSede).where(CodiceSede.valido_al.is_(None), CodiceSede.fonte == "file"))).all()
        return cls(sedi, {**{r.riferimento: r.sede_id for r in righe}, **(scelti or {})})

    def id(self, riferimento: Any) -> int | None:
        r = str(riferimento or "").strip().upper()
        return self.per_codice.get(r) or self.abbinati.get(r)

    def id_da_codice(self, codice: Any, nome: Any = None) -> int | None:
        """Sede dal codice di AURA conservato da un'altra fonte (Elyx, Ento), oppure dal nome che comincia con quel codice
        se la fonte non dà un codice. Solo se corrisponde a UNA sede valida: altrimenti sceglie l'utente."""
        testo = str(codice or "").strip() or str(nome or "").strip()
        trovate = [self.per_chiave[k] for k in _codici_possibili(testo) if k in self.per_chiave]
        unite = set().union(*trovate) if trovate else set()
        return next(iter(unite)) if len(unite) == 1 else None

    def proposte(self, riferimento: Any, quante: int = 3) -> list[dict[str, Any]]:
        r = str(riferimento or "").strip()
        parole = _parole(r)
        voti = []
        for s in self.sedi:
            if s.id in self.di_ambito:  # si propone una sede vera
                continue
            v = 0.0
            if re.fullmatch(r"\d[A-Za-z0-9]{1,4}", r):
                v = 1.0 if s.codice.upper().startswith(r.upper()) else 0.0
            elif parole:
                v = len(parole & _parole(f"{s.denominazione} {s.localita or ''} {s.indirizzo or ''}")) / len(parole)
            if v >= 0.5:
                voti.append((v, s))
        voti.sort(key=lambda x: (-x[0], x[1].codice))
        return [{"id": s.id, "etichetta": f"{s.codice} – {s.denominazione}"} for _, s in voti[:quante]]


_COLONNE = {"codice", "vecchio", "comune", "indirizzo"}


def _riconosce(fogli) -> bool:
    return any(intestazioni(r, _COLONNE, 3) for r in fogli.values())


def _leggi(fogli) -> list[RigaImportata]:
    """Foglio con i codici delle sedi vecchi e nuovi: «vecchio» → l'ultima colonna «nuovoN» compilata, se diversa."""
    uscita = []
    for nome, righe in fogli.items():
        trovata = intestazioni(righe, _COLONNE, 3)
        if not trovata:
            continue
        i, col = trovata
        nuove = [col[k] for k in sorted(col) if re.fullmatch(r"nuovo\d*", k)]
        for n, r in enumerate(righe[i + 1:], start=i + 2):
            vecchio = codice_testo(r[col["vecchio"]]) if col["vecchio"] < len(r) else None
            nuovo = next((codice_testo(r[j]) for j in reversed(nuove) if j < len(r) and codice_testo(r[j])), None)
            if vecchio and nuovo and vecchio.upper() != nuovo.upper():
                uscita.append(RigaImportata("energia_codici_sede", {"fonte": "file", "riferimento": vecchio, "sede_codice": nuovo},
                                            ("fonte", "riferimento"), f"{nome} riga {n}"))  # fmt: skip
    return uscita


IMPORTATORI = [Importatore("codici_sedi", "Codici vecchi e nuovi delle sedi", "collegamenti", _riconosce, _leggi)]
