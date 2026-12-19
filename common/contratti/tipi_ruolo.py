"""Tipi di ruolo dei contratti (Contratti → Tipi di ruolo, progettazione/aura_contratti.md).

Dove stanno:
- la tabella `tipi_ruolo` dell'archivio: creata da NocoBase con il servizio di documenti 1.2.0
  (`estendi_documenti.py`, piano di sviluppo, D74 del 18/10/2026) e portata nel database di AURA con
  la fusione del 29/11/2026 (deploy/datitec/fusione/tabelle_dati.txt). AURA non ne conosce in anticipo
  le colonne (non ne altera la struttura): le legge dallo schema reale e usa quelle che trova
  (nome, codice, `nomi_bitrix`, fonte);
- la colonna `ruoli.tipo_ruolo`: il nome del tipo copiato da Bitrix24 (processo «Tipi di ruolo»
  1042) dalle copie notturne, in ogni ruolo.

Prima del 18/12/2026 la scheda leggeva soltanto i valori distinti di `ruoli.tipo_ruolo`: con lo
specchio dei ruoli ancora vuoto la scheda era vuota. Ora unisce la tabella, i valori dei ruoli e
l'elenco di riferimento qui sotto; l'amministratore aggiunge alla tabella quelli che mancano con
«Importa i tipi di ruolo» (anteprima, poi conferma; nessuna riga si modifica o si cancella).

Elenco di riferimento (`RIFERIMENTO`), con la fonte di ciascuna voce:
- gli 8 tipi iniziali della tabella decisi nel piano di sviluppo (D74, 18/10/2026: impresa
  affidataria, RUP, DLL, DEC, CSE, CSP, progettista, collaudatore); i nomi di DLL e CSE sono quelli
  d'esempio del commento di `ruoli.tipo_ruolo` (01_struttura.sql, dizionario dei dati);
- direttore operativo, ispettore di cantiere e verificatore: i tipi che AURA proponeva già
  (DOMANDE_contratti.md, punto 4).
Il riferimento normativo indicato è quello del D.Lgs. 36/2023 (e del D.Lgs. 81/2008 per i
coordinatori della sicurezza).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from sqlalchemy import column, func, insert, select, table
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession

from common.nocobase.modelli import Ruolo

TABELLA = "tipi_ruolo"


@dataclass(frozen=True)
class TipoRiferimento:
    codice: str
    nome: str
    fonte: str
    alias: tuple[str, ...] = ()


RIFERIMENTO: tuple[TipoRiferimento, ...] = (
    TipoRiferimento("IMP", "Impresa affidataria", "Piano di sviluppo D74 (operatore economico del contratto)",
                    ("Impresa", "Appaltatore", "Operatore economico affidatario")),
    TipoRiferimento("RUP", "Responsabile unico del progetto", "Piano di sviluppo D74; D.Lgs. 36/2023, art. 15",
                    ("RUP", "Responsabile unico del procedimento")),
    TipoRiferimento("DLL", "Direttore dei lavori", "Piano di sviluppo D74; D.Lgs. 36/2023, art. 114 e allegato II.14",
                    ("DL", "Direttore lavori", "Direzione dei lavori", "Direzione lavori")),
    TipoRiferimento("DEC", "Direttore dell'esecuzione del contratto",
                    "Piano di sviluppo D74; D.Lgs. 36/2023, art. 114 e allegato II.14",
                    ("Direttore dell'esecuzione", "Direttore esecuzione contratto")),
    TipoRiferimento("CSP", "Coordinatore per la sicurezza in progettazione",
                    "Piano di sviluppo D74; D.Lgs. 81/2008, artt. 89 e 91",
                    ("Coordinatore per la sicurezza in fase di progettazione", "Coordinatore per la progettazione")),
    TipoRiferimento("CSE", "Coordinatore per la sicurezza in esecuzione",
                    "Piano di sviluppo D74; D.Lgs. 81/2008, artt. 89 e 92",
                    ("Coordinatore per la sicurezza in fase di esecuzione", "Coordinatore per l'esecuzione dei lavori")),
    TipoRiferimento("PROG", "Progettista", "Piano di sviluppo D74; D.Lgs. 36/2023, art. 41 e allegato I.7"),
    TipoRiferimento("COLL", "Collaudatore", "Piano di sviluppo D74; D.Lgs. 36/2023, art. 116 e allegato II.14",
                    ("Collaudo", "Commissione di collaudo")),
    TipoRiferimento("DO", "Direttore operativo", "AURA (DOMANDE_contratti.md); D.Lgs. 36/2023, allegato II.14",
                    ("Direttore operativo dei lavori",)),
    TipoRiferimento("IC", "Ispettore di cantiere", "AURA (DOMANDE_contratti.md); D.Lgs. 36/2023, allegato II.14"),
    TipoRiferimento("VER", "Verificatore del progetto", "AURA (DOMANDE_contratti.md); D.Lgs. 36/2023, art. 42 e allegato I.7",
                    ("Verificatore", "Verifica del progetto")),
)

# colonne della tabella reale, in ordine di preferenza
COLONNE_NOME = ("denominazione", "nome", "titolo", "descrizione", "etichetta", "title", "name")
COLONNE_CODICE = ("codice", "sigla", "code")
COLONNE_ALIAS = ("nomi_bitrix",)
COLONNE_FONTE = ("fonte",)
COLONNE_DATA = ("createdAt", "created_at", "updatedAt", "updated_at")
COLONNE_UTENTE = ("creato_da", "modificato_da")
COLONNE_ORDINE = ("sort", "ordine")

_PAROLE_VUOTE = {"di", "del", "dei", "della", "delle", "dello", "degli", "per", "la", "il", "lo", "le", "gli",
                 "in", "e", "a", "al", "alla", "da", "fase", "l", "d"}  # fmt: skip


def pulisci(nome: Any) -> str:
    """Nome normalizzato per la tabella: spazi (anche non separabili) ridotti a uno, apostrofi
    tipografici semplici, prima lettera maiuscola (il resto com'è: le sigle restano sigle)."""
    testo = re.sub(r"\s+", " ", str(nome or "").replace("\u00a0", " ").replace("’", "'")).strip()
    return testo[:1].upper() + testo[1:]


def chiave(nome: Any) -> str:
    """Chiave di confronto: senza maiuscole, punti, apostrofi e spazi in più («D.L.» = «dl»)."""
    testo = pulisci(nome).casefold().replace(".", "").replace("'", " ")
    return re.sub(r"\s+", " ", testo).strip()


def leggi_alias(valore: Any) -> list[str]:
    """`nomi_bitrix`: elenco JSON o testo separato da virgole, punti e virgola, barre o a capo."""
    if valore is None:
        return []
    if isinstance(valore, (list, tuple)):
        return [pulisci(v) for v in valore if pulisci(v)]
    testo = str(valore).strip()
    if testo.startswith("["):
        try:
            return leggi_alias(json.loads(testo))
        except ValueError:
            pass
    return [pulisci(v) for v in re.split(r"[,;|\n]", testo) if pulisci(v)]


def sigla_da_nome(nome: str, usate: set[str]) -> str:
    """Sigla per un tipo nuovo preso dai ruoli: iniziali delle parole che contano (massimo 6),
    con un numero in fondo se è già usata."""
    parole = [p for p in re.split(r"[\s'.\-/]+", chiave(nome)) if p and p not in _PAROLE_VUOTE]
    base = ("".join(p[0] for p in parole)[:6] or "R").upper()
    sigla, n = base, 2
    while sigla.casefold() in usate:
        sigla, n = f"{base}{n}", n + 1
    usate.add(sigla.casefold())
    return sigla


# --- schema reale ------------------------------------------------------------------------------


@dataclass
class Schema:
    """Colonne della tabella reale `tipi_ruolo` (None: la tabella non c'è)."""

    colonne: dict[str, dict] = field(default_factory=dict)
    dialetto: str = ""

    def prima(self, candidate: tuple[str, ...]) -> str | None:
        return next((c for c in candidate if c in self.colonne), None)

    @property
    def nome(self) -> str | None:
        return self.prima(COLONNE_NOME)

    @property
    def codice(self) -> str | None:
        return self.prima(COLONNE_CODICE)

    @property
    def alias(self) -> str | None:
        return self.prima(COLONNE_ALIAS)

    @property
    def fonte(self) -> str | None:
        return self.prima(COLONNE_FONTE)

    @property
    def chiave_primaria(self) -> str | None:
        return next((n for n, c in self.colonne.items() if c.get("primaria")), None)

    def gestite(self) -> set[str]:
        usate = {self.nome, self.codice, self.alias, self.fonte, *COLONNE_DATA, *COLONNE_UTENTE, *COLONNE_ORDINE}
        return {c for c in usate if c}

    def obbligatorie_scoperte(self) -> list[str]:
        """Colonne NOT NULL senza valore predefinito che AURA non saprebbe riempire."""
        out = []
        for n, c in self.colonne.items():
            if c["nullable"] or c["default"] is not None or n in self.gestite():
                continue
            if c.get("primaria") and (c.get("autoincrement") or self.dialetto != "mysql"):
                continue
            if c.get("primaria") and self._intera(n):
                continue  # id senza auto_increment: AURA mette il successivo
            out.append(n)
        return out

    def _intera(self, nome: str) -> bool:
        return "INT" in str(self.colonne[nome]["tipo"]).upper()

    def id_da_assegnare(self) -> bool:
        pk = self.chiave_primaria
        return bool(pk and self.dialetto == "mysql" and not self.colonne[pk].get("autoincrement") and self._intera(pk))

    def alias_json(self) -> bool:
        return bool(self.alias and "JSON" in str(self.colonne[self.alias]["tipo"]).upper())

    def descrivi(self) -> dict:
        return {"nome": self.nome, "codice": self.codice, "alias": self.alias, "fonte": self.fonte,
                "tutte": sorted(self.colonne)}  # fmt: skip


def _leggi_schema(conn) -> dict[str, dict] | None:
    ispettore = sa_inspect(conn)
    if not ispettore.has_table(TABELLA):
        return None
    pk = set((ispettore.get_pk_constraint(TABELLA) or {}).get("constrained_columns") or [])
    return {
        c["name"]: {"tipo": c["type"], "nullable": c.get("nullable", True), "default": c.get("default"),
                    "autoincrement": c.get("autoincrement") is True, "primaria": c["name"] in pk}
        for c in ispettore.get_columns(TABELLA)
    }  # fmt: skip


async def schema(sessione: AsyncSession) -> Schema | None:
    conn = await sessione.connection()
    colonne = await conn.run_sync(_leggi_schema)
    if colonne is None:
        return None
    return Schema(colonne, conn.dialect.name)


# --- lettura -------------------------------------------------------------------------------------


@dataclass
class Voce:
    nome: str
    codice: str | None = None
    alias: list[str] = field(default_factory=list)
    fonte: str | None = None
    id: int | None = None
    dove: str = "archivio"  # archivio, ruoli, riferimento
    ruoli: int = 0

    def chiavi(self) -> set[str]:
        return {k for k in (chiave(self.nome), chiave(self.codice), *(chiave(a) for a in self.alias)) if k}

    def vista(self, id_: int) -> dict:
        etichette = {"archivio": "Tabella dell'archivio", "ruoli": "Solo nei ruoli (Bitrix24)",
                     "riferimento": "Da importare (elenco di riferimento)"}  # fmt: skip
        return {"id": self.id if self.id is not None else id_, "nome": self.nome, "codice": self.codice,
                "nomi_bitrix": ", ".join(self.alias), "fonte": self.fonte, "ruoli": self.ruoli,
                "dove": self.dove, "stato": etichette[self.dove], "in_archivio": self.dove == "archivio"}  # fmt: skip


async def voci_archivio(sessione: AsyncSession, sch: Schema | None) -> list[Voce]:
    if sch is None or not sch.nome:
        return []
    t = table(TABELLA, *[column(c) for c in sch.colonne])
    righe = (await sessione.execute(select(t))).mappings().all()
    pk = sch.chiave_primaria
    out = []
    oggi = datetime.now().date()
    for r in righe:
        nome = pulisci(r[sch.nome])
        if not nome:
            continue
        chiusa = r.get("valido_al") if "valido_al" in sch.colonne else None
        if chiusa is not None and (chiusa if isinstance(chiusa, date) else date.fromisoformat(str(chiusa)[:10])) <= oggi:
            continue  # voce chiusa da «Elimina»
        out.append(Voce(nome=nome, codice=(str(r[sch.codice]).strip() or None) if sch.codice and r[sch.codice] else None,
                        alias=leggi_alias(r[sch.alias]) if sch.alias else [],
                        fonte=r[sch.fonte] if sch.fonte else None,
                        id=r[pk] if pk and isinstance(r[pk], int) else None))  # fmt: skip
    return sorted(out, key=lambda v: chiave(v.nome))


async def usati_nei_ruoli(sessione: AsyncSession) -> dict[str, tuple[str, int]]:
    """{chiave: (nome normalizzato, quanti ruoli)} dai valori di `ruoli.tipo_ruolo`."""
    righe = await sessione.execute(
        select(Ruolo.tipo_ruolo, func.count()).where(Ruolo.tipo_ruolo.is_not(None)).group_by(Ruolo.tipo_ruolo))
    out: dict[str, tuple[str, int]] = {}
    for nome, n in righe.all():
        k = chiave(nome)
        if not k:
            continue
        prima = out.get(k)
        out[k] = (prima[0] if prima else pulisci(nome), (prima[1] if prima else 0) + n)
    return out


def _trova(voci: list[Voce], chiavi: set[str]) -> Voce | None:
    return next((v for v in voci if v.chiavi() & chiavi), None)


def unisci(archivio: list[Voce], ruoli: dict[str, tuple[str, int]]) -> list[Voce]:
    """Elenco della scheda: le voci della tabella; i tipi dei ruoli che non vi corrispondono; le
    voci di riferimento che mancano. Il numero dei ruoli va alla voce corrispondente."""
    voci = list(archivio)
    riferimento = []
    for r in RIFERIMENTO:
        v = Voce(r.nome, r.codice, list(r.alias), r.fonte, dove="riferimento")
        if _trova(voci, v.chiavi()) is None:
            riferimento.append(v)
    for k, (nome, n) in sorted(ruoli.items()):
        v = _trova(voci, {k}) or _trova(riferimento, {k})
        if v is None:
            voci.append(Voce(nome, dove="ruoli", ruoli=n))
        else:
            v.ruoli += n
    return voci + riferimento


async def elenco(sessione: AsyncSession) -> tuple[list[Voce], Schema | None]:
    sch = await schema(sessione)
    return unisci(await voci_archivio(sessione, sch), await usati_nei_ruoli(sessione)), sch


def nomi(voci: list[Voce]) -> list[str]:
    """Nomi per i menu a tendina: prima quelli in uso (tabella e ruoli), poi i riferimenti."""
    return sorted({v.nome for v in voci}, key=chiave)


# --- importazione --------------------------------------------------------------------------------


class ErroreImportazione(Exception):
    pass


def da_importare(voci: list[Voce]) -> list[Voce]:
    """Voci che mancano nella tabella: dai ruoli e dall'elenco di riferimento, con la sigla."""
    usate = {v.codice.casefold() for v in voci if v.codice}
    out = []
    for v in voci:
        if v.dove == "archivio":
            continue
        nuovo = Voce(v.nome, v.codice, list(v.alias), v.fonte, dove=v.dove, ruoli=v.ruoli)
        if not nuovo.codice:
            nuovo.codice = sigla_da_nome(v.nome, usate)
            nuovo.fonte = "Valori di ruoli.tipo_ruolo (Bitrix24)"
        out.append(nuovo)
    return out


def controlla(sch: Schema | None) -> None:
    if sch is None:
        raise ErroreImportazione("Nell'archivio non c'è la tabella tipi_ruolo (la crea il servizio di documenti di "
                                 "NocoBase): i tipi di ruolo si vedono ma non si possono importare")  # fmt: skip
    if not sch.nome:
        raise ErroreImportazione("La tabella tipi_ruolo non ha una colonna per il nome (cercate: "
                                 + ", ".join(COLONNE_NOME) + ")")
    if scoperte := sch.obbligatorie_scoperte():
        raise ErroreImportazione("La tabella tipi_ruolo ha colonne obbligatorie che AURA non sa riempire: "
                                 + ", ".join(scoperte))


def _limita(sch: Schema, colonna: str, valore: str) -> str:
    lunghezza = getattr(sch.colonne[colonna]["tipo"], "length", None)
    return valore[:lunghezza] if lunghezza else valore


async def importa(sessione: AsyncSession, sch: Schema, nuove: list[Voce], utente: str) -> int:
    """INSERT delle voci nuove nella tabella reale (solo righe nuove, nessuna modifica). Senza commit."""
    controlla(sch)
    if not nuove:
        return 0
    t = table(TABELLA, *[column(c) for c in sch.colonne])
    adesso = datetime.now().replace(microsecond=0)
    prossimo: dict[str, int] = {}
    for c in [x for x in (*COLONNE_ORDINE, sch.chiave_primaria if sch.id_da_assegnare() else None) if x in sch.colonne]:
        prossimo[c] = int(await sessione.scalar(select(func.max(column(c))).select_from(t)) or 0) + 1
    for v in nuove:
        valori: dict[str, Any] = {sch.nome: _limita(sch, sch.nome, v.nome)}
        if sch.codice and v.codice:
            valori[sch.codice] = _limita(sch, sch.codice, v.codice)
        if sch.alias and v.alias:
            valori[sch.alias] = json.dumps(v.alias, ensure_ascii=False) if sch.alias_json() else ", ".join(v.alias)
        if sch.fonte and v.fonte:
            valori[sch.fonte] = _limita(sch, sch.fonte, v.fonte)
        for c in COLONNE_DATA:
            if c in sch.colonne:
                valori[c] = adesso
        for c in COLONNE_UTENTE:
            if c in sch.colonne:
                valori[c] = (utente or "aura")[:60]
        for c in prossimo:
            valori[c] = prossimo[c]
            prossimo[c] += 1
        await sessione.execute(insert(t).values(**valori))
    return len(nuove)


# --- modifica dalla scheda (18/12/2026: tabelle modificabili in AURA) ---------------------------------
#
# Si scrivono le colonne riconosciute dallo schema reale: nome, codice, nomi in Bitrix24 (alias) e
# fonte, più chi e quando. Una voce nuova si aggiunge come l'importazione (stessi controlli);
# «Elimina» chiude la riga se la tabella ha `valido_al`, altrimenti la cancella solo se nessun ruolo
# usa quel tipo (ruoli.tipo_ruolo è testo: un tipo usato resterebbe orfano).

CAMPI_MODIFICABILI = ("nome", "codice", "nomi_bitrix", "fonte")


def _riga_tabella(sch: Schema):
    return table(TABELLA, *[column(c) for c in sch.colonne])


async def _leggi_riga(sessione: AsyncSession, sch: Schema, id_: int) -> dict | None:
    pk = sch.chiave_primaria
    if not pk:
        raise ErroreImportazione("La tabella tipi_ruolo non ha una chiave primaria: le voci non si modificano")
    t = _riga_tabella(sch)
    r = (await sessione.execute(select(t).where(column(pk) == id_))).mappings().first()
    return dict(r) if r else None


def _valori_voce(sch: Schema, dati: dict[str, Any], *, nuova: bool) -> dict[str, Any]:
    estranei = sorted(set(dati) - set(CAMPI_MODIFICABILI) - {"id"})
    if estranei:
        raise ValueError(f"Campi non modificabili: {', '.join(estranei)}")
    valori: dict[str, Any] = {}
    if "nome" in dati or nuova:
        nome = pulisci(dati.get("nome"))
        if not nome:
            raise ValueError("Tipo di ruolo: il nome è obbligatorio")
        valori[sch.nome] = _limita(sch, sch.nome, nome)
    if "codice" in dati:
        if not sch.codice:
            raise ValueError("La tabella tipi_ruolo non ha una colonna per il codice")
        codice = (str(dati.get("codice") or "").strip().upper()) or None
        valori[sch.codice] = _limita(sch, sch.codice, codice) if codice else None
    if "nomi_bitrix" in dati:
        if not sch.alias:
            raise ValueError("La tabella tipi_ruolo non ha la colonna nomi_bitrix")
        alias = leggi_alias(dati.get("nomi_bitrix"))
        valori[sch.alias] = (json.dumps(alias, ensure_ascii=False) if sch.alias_json() else ", ".join(alias)) if alias else None
    if "fonte" in dati:
        if not sch.fonte:
            raise ValueError("La tabella tipi_ruolo non ha la colonna fonte")
        fonte = str(dati.get("fonte") or "").strip() or None
        valori[sch.fonte] = _limita(sch, sch.fonte, fonte) if fonte else None
    return valori


async def _doppione(sessione: AsyncSession, sch: Schema, valori: dict[str, Any], escluso: int | None) -> None:
    """Nome o codice già usati da un'altra voce della tabella (confronto senza maiuscole e punti)."""
    voci = await voci_archivio(sessione, sch)
    for v in voci:
        if escluso is not None and v.id == escluso:
            continue
        if sch.nome in valori and chiave(v.nome) == chiave(valori[sch.nome]):
            raise ErroreImportazione(f"Tipo di ruolo «{v.nome}» già presente")
        if sch.codice and valori.get(sch.codice) and v.codice and v.codice.casefold() == valori[sch.codice].casefold():
            raise ErroreImportazione(f"Codice {v.codice} già usato da «{v.nome}»")


async def aggiungi(sessione: AsyncSession, sch: Schema | None, dati: dict[str, Any], utente: str) -> None:
    """Una voce nuova (stesse regole dell'importazione). Senza commit."""
    controlla(sch)
    valori = _valori_voce(sch, dati, nuova=True)
    await _doppione(sessione, sch, valori, None)
    voce = Voce(nome=valori[sch.nome], codice=valori.get(sch.codice) if sch.codice else None,
                alias=leggi_alias(dati.get("nomi_bitrix")), fonte=valori.get(sch.fonte) if sch.fonte else None)  # fmt: skip
    if sch.codice and not voce.codice:
        voce.codice = sigla_da_nome(voce.nome, {v.codice.casefold() for v in await voci_archivio(sessione, sch) if v.codice})
    await importa(sessione, sch, [voce], utente)


async def modifica(sessione: AsyncSession, sch: Schema | None, id_: int, dati: dict[str, Any], utente: str) -> list[str]:
    """Modifica una voce della tabella (id della chiave primaria). Senza commit."""
    controlla(sch)
    if await _leggi_riga(sessione, sch, id_) is None:
        raise LookupError("Tipo di ruolo non trovato nella tabella (le voci «Da importare» si aggiungono prima)")
    valori = _valori_voce(sch, dati, nuova=False)
    if not valori:
        return []
    await _doppione(sessione, sch, valori, id_)
    adesso = datetime.now().replace(microsecond=0)
    for c in ("updatedAt", "updated_at"):
        if c in sch.colonne:
            valori[c] = adesso
    if "modificato_da" in sch.colonne:
        valori["modificato_da"] = (utente or "aura")[:60]
    t = _riga_tabella(sch)
    from sqlalchemy import update

    await sessione.execute(update(t).where(column(sch.chiave_primaria) == id_).values(**valori))
    return sorted(dati)


async def elimina(sessione: AsyncSession, sch: Schema | None, id_: int, utente: str) -> str:
    """Chiude (valido_al) o cancella una voce non usata nei ruoli. Restituisce "chiusa" o "eliminata"."""
    controlla(sch)
    riga = await _leggi_riga(sessione, sch, id_)
    if riga is None:
        raise LookupError("Tipo di ruolo non trovato nella tabella")
    t = _riga_tabella(sch)
    pk = column(sch.chiave_primaria)
    if "valido_al" in sch.colonne:
        from sqlalchemy import update

        valori: dict[str, Any] = {"valido_al": datetime.now().date()}
        if "modificato_da" in sch.colonne:
            valori["modificato_da"] = (utente or "aura")[:60]
        await sessione.execute(update(t).where(pk == id_).values(**valori))
        return "chiusa"
    voce = Voce(nome=pulisci(riga[sch.nome]), codice=riga.get(sch.codice) if sch.codice else None,
                alias=leggi_alias(riga.get(sch.alias)) if sch.alias else [])  # fmt: skip
    nomi = voce.chiavi()  # nome, codice e nomi in Bitrix24
    usati = await usati_nei_ruoli(sessione)
    n = sum(quanti for k, (_nome, quanti) in usati.items() if k in nomi)
    if n:
        raise ErroreImportazione(f"Tipo di ruolo usato da {n} ruoli: non si elimina")
    from sqlalchemy import delete

    await sessione.execute(delete(t).where(pk == id_))
    return "eliminata"


# --- persone con un ruolo attivo (autocompletamento di DL e CSE nei Nuovi affidamenti) -----------

# valori di `ruoli.stato` (testo libero da Bitrix24 o fase) che dicono che il ruolo non è più in corso
STATI_RUOLO_CHIUSI = {"chiusura", "chiuso", "chiusa", "revoca", "revocato", "concluso", "conclusa", "terminato",
                      "cessato", "annullato", "inattivo", "non attivo"}  # fmt: skip
# fasi del contratto del professionista che chiudono l'incarico
FASI_CONTRATTO_CHIUSE = ("chiusura", "revoca")


async def chiavi_tipo(sessione: AsyncSession, codice: str) -> set[str]:
    """Le chiavi di confronto (`chiave()`) con cui un tipo di ruolo compare in `ruoli.tipo_ruolo`: nome,
    sigla e alias dell'elenco di riferimento (es. DLL: «Direttore dei lavori», «DL», «Direzione lavori»)
    più nome, codice e nomi Bitrix24 delle voci della tabella `tipi_ruolo` che vi corrispondono."""
    rif = next((r for r in RIFERIMENTO if r.codice == codice), None)
    if rif is None:
        return set()
    chiavi = Voce(rif.nome, rif.codice, list(rif.alias)).chiavi()
    try:
        archivio = await voci_archivio(sessione, await schema(sessione))
    except Exception:  # noqa: BLE001 - tabella dell'archivio illeggibile: basta il riferimento
        archivio = []
    for v in archivio:
        if v.chiavi() & chiavi:
            chiavi |= v.chiavi()
    return chiavi


def ruolo_attivo(stato: Any, data_fine: date | None, oggi: date | None = None) -> bool:
    """Ruolo in corso: stato non di chiusura e data di fine non passata."""
    oggi = oggi or date.today()
    if chiave(stato) in STATI_RUOLO_CHIUSI:
        return False
    return data_fine is None or data_fine >= oggi
