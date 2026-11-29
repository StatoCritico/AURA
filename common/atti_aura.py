"""AURA - Atti: fasi del contratto, contratti, codici dei contratti pubblici e cartelle
dell'archivio in cui si salvano gli atti (progettazione/aura_atti.md).

Un atto (bozza) nasce per un contratto oppure "libero". Il documento prodotto si salva:

    contratto   <cartella del contratto>/<sottocartella della fase>/
    libero      <percorso configurato scelto>/<sottocartella indicata>/

Le tabelle `contratti` e `codici_appalti` sono dell'area Contratti (migrazioni 0050-0059) e
i percorsi dell'archivio dell'area Amministrazione (`common/percorsi.py`, `percorso(chiave)`):
qui si leggono in modo tollerante (colonne riconosciute per nome, tabella o modulo assenti =
funzione non disponibile), così l'area Atti funziona anche prima che le altre siano pronte.
"""

from __future__ import annotations

import inspect as _inspect
import os
import re
import tempfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from common.models import Fase

# --- fasi -----------------------------------------------------------------------------------

# Elenco PROVVISORIO (uguale a deploy/k8s/sql/0060_fasi.sql): ciclo di un appalto pubblico di
# lavori o servizi secondo il D.Lgs. 36/2023, da sostituire con l'elenco reale dell'ufficio.
FASI_PROVVISORIE: list[tuple[str, str, str]] = [
    ("01", "Programmazione", "Programma triennale dei lavori e degli acquisti, piano investimenti, DOCFAP (art. 37, allegato I.5)"),
    ("02", "Nomine", "Nomina del RUP e dei responsabili di fase, gruppo di lavoro, incentivi (artt. 15 e 45, allegato I.2)"),
    ("03", "Progettazione", "Incarichi di progettazione, progetto di fattibilità tecnico-economica ed esecutivo (art. 41, allegato I.7)"),
    ("04", "Verifica e approvazione progetto", "Verifica e validazione (art. 42), pareri, approvazione del progetto e del quadro economico"),
    ("05", "Affidamento", "Decisione di contrarre, procedura di scelta del contraente, offerte, verbali (artt. 17, 50, 71-76)"),
    ("06", "Aggiudicazione", "Proposta di aggiudicazione, verifica dei requisiti, aggiudicazione ed efficacia (art. 17, commi 5 e 6)"),
    ("07", "Contratto", "Garanzie, polizze, stipula del contratto (artt. 18, 53, 117)"),
    ("08", "Sicurezza", "Coordinatori, PSC, POS, notifica preliminare, DUVRI (D.Lgs. 81/2008)"),
    ("09", "Esecuzione", "Consegna dei lavori o avvio dell'esecuzione, ordini di servizio, sospensioni e riprese, subappalti (artt. 114-121)"),
    ("10", "Contabilità e pagamenti", "Anticipazione, stati di avanzamento, certificati di pagamento, liquidazioni (art. 125, allegato II.14)"),
    ("11", "Varianti e modifiche", "Modifiche del contratto in corso di esecuzione, perizie di variante (art. 120)"),
    ("12", "Collaudo e verifica di conformità", "Fine lavori, certificato di regolare esecuzione o collaudo, verifica di conformità (art. 116, allegato II.14)"),
    ("13", "Chiusura", "Rata di saldo, svincolo delle garanzie, conto finale, archiviazione"),
    ("14", "Contenzioso e riserve", "Riserve, accordo bonario, penali, risoluzione, contenzioso (artt. 122, 126, 210, 212)"),
    ("99", "Varie", "Corrispondenza e documenti non attribuibili alle altre fasi"),
]  # fmt: skip

CODICE_FASE = re.compile(r"^(0[1-9]|[1-9]\d)$")


async def fasi_ente(db: AsyncSession, ente_id: str, *, anche_inattive: bool = False) -> list[Fase]:
    """Le fasi dell'ente in ordine; al primo uso, se non ce n'è nessuna, l'elenco provvisorio
    (la migrazione 0060 lo inserisce solo per gli enti già presenti)."""
    tutte = list(
        (await db.scalars(select(Fase).where(Fase.ente_id == ente_id).order_by(Fase.ordine, Fase.codice))).all()
    )
    if not tutte:
        for i, (codice, nome, descrizione) in enumerate(FASI_PROVVISORIE):
            db.add(Fase(ente_id=ente_id, codice=codice, nome=nome, nome_sottocartella=f"{codice} {nome}",
                        descrizione=descrizione, ordine=990 if codice == "99" else (i + 1) * 10,
                        attiva=True, provvisoria=True))  # fmt: skip
        await db.commit()
        return await fasi_ente(db, ente_id, anche_inattive=anche_inattive)
    return tutte if anche_inattive else [f for f in tutte if f.attiva]


def fase_out(f: Fase) -> dict:
    return {
        "id": f.id,
        "codice": f.codice,
        "nome": f.nome,
        "nome_sottocartella": f.nome_sottocartella,
        "descrizione": f.descrizione,
        "ordine": f.ordine,
        "attiva": f.attiva,
        "provvisoria": f.provvisoria,
    }


# --- lettura tollerante delle tabelle delle altre aree ---------------------------------------


async def _colonne(db: AsyncSession, tabella: str) -> list[str] | None:
    """Colonne della tabella, None se non esiste."""

    def leggi(conn) -> list[str] | None:
        ispettore = inspect(conn)
        if not ispettore.has_table(tabella):
            return None
        return [c["name"] for c in ispettore.get_columns(tabella)]

    conn = await db.connection()
    return await conn.run_sync(leggi)


def _prima(colonne: list[str], *candidati: str) -> str | None:
    return next((c for c in candidati if c in colonne), None)


def _data(valore: Any) -> date | None:
    if valore is None or valore == "":
        return None
    if isinstance(valore, datetime):
        return valore.date()
    if isinstance(valore, date):
        return valore
    try:
        return date.fromisoformat(str(valore)[:10])
    except ValueError:
        return None


# colonne riconosciute, in ordine di preferenza (vedi DOMANDE_atti.md)
_C_CONTRATTI = {
    "oggetto": ("oggetto", "titolo", "descrizione", "denominazione", "nome"),
    "numero": ("numero", "codice", "numero_contratto", "repertorio", "identificativo"),
    "cig": ("cig",),
    "cup": ("cup",),
    "tipo": ("tipo_percorso", "chiave_percorso", "tipo", "tipologia", "tipo_affidamento", "tipo_procedura", "categoria"),
    "cartella": ("percorso_cartella", "percorso", "cartella", "nome_cartella", "cartella_archivio"),
    "codice_id": ("codice_id", "codice_appalti_id", "codice_appalto_id"),
    "data": ("data_nascita", "data_stipula", "data_contratto", "data_inizio", "data_affidamento", "data"),
    "operatore": ("operatore_economico", "contraente", "fornitore", "ditta", "impresa"),
}  # fmt: skip
_C_CODICI = {
    "nome": ("denominazione", "nome", "sigla", "ccnn", "codice"),
    "ccnn": ("ccnn",),
    "descrizione": ("riferimento_normativo", "descrizione", "titolo", "estremi"),
    "dal": ("vigenza_inizio", "vigente_dal", "data_inizio_vigenza", "inizio_vigenza", "data_inizio", "valido_dal", "dal", "data_vigenza"),
    "al": ("vigenza_fine", "vigente_al", "data_fine_vigenza", "fine_vigenza", "data_fine", "valido_al", "al"),
}  # fmt: skip

# Codici dei contratti pubblici se la tabella codici_appalti non c'è ancora (date di efficacia).
CODICI_PREDEFINITI = [
    {"id": "dlgs-163-2006", "nome": "D.Lgs. 163/2006", "descrizione": "Codice dei contratti pubblici relativi a lavori, servizi e forniture",
     "dal": date(2006, 7, 1), "al": date(2016, 4, 18)},
    {"id": "dlgs-50-2016", "nome": "D.Lgs. 50/2016", "descrizione": "Codice dei contratti pubblici",
     "dal": date(2016, 4, 19), "al": date(2023, 6, 30)},
    {"id": "dlgs-36-2023", "nome": "D.Lgs. 36/2023", "descrizione": "Codice dei contratti pubblici",
     "dal": date(2023, 7, 1), "al": None},
]  # fmt: skip


def _mappa(riga: dict, colonne: list[str], schema: dict[str, tuple[str, ...]]) -> dict:
    risultato = {"id": str(riga["id"])}
    for chiave, candidati in schema.items():
        colonna = _prima(colonne, *candidati)
        risultato[chiave] = riga.get(colonna) if colonna else None
    return risultato


async def _righe(db: AsyncSession, tabella: str, colonne: list[str], ente_id: str | None,
                 dove: str = "", parametri: dict | None = None) -> list[dict]:  # fmt: skip
    condizioni, valori = [], dict(parametri or {})
    if ente_id and "ente_id" in colonne:
        condizioni.append("ente_id = :ente_id")
        valori["ente_id"] = ente_id
    if dove:
        condizioni.append(dove)
    sql = f"SELECT * FROM {tabella}" + (f" WHERE {' AND '.join(condizioni)}" if condizioni else "")
    return [dict(r._mapping) for r in (await db.execute(text(sql), valori)).all()]


@dataclass
class Disponibilita:
    contratti: bool
    codici: bool


async def disponibilita(db: AsyncSession) -> Disponibilita:
    return Disponibilita(
        contratti=bool(await _colonne(db, "contratti")), codici=bool(await _colonne(db, "codici_appalti"))
    )


def _contratto_out(c: dict) -> dict:
    etichetta = " - ".join(str(x) for x in (c.get("numero"), c.get("oggetto")) if x) or c["id"]
    return {**c, "etichetta": etichetta, "data": (d := _data(c.get("data"))) and d.isoformat()}


# famiglia del tipo di contratto (area Contratti, tipi_contratto.macro) -> chiave del percorso
MACRO_PERCORSO = {
    "affidamento": "affidamenti_diretti",
    "accordo_quadro": "accordi_quadro",
    "contratto_applicativo": "accordi_quadro",
    "gara": "gare",
}


async def _macro_tipi(db: AsyncSession) -> dict[str, str]:
    colonne = await _colonne(db, "tipi_contratto")
    if "macro" not in colonne:
        return {}
    righe = (await db.execute(text("SELECT id, macro FROM tipi_contratto"))).all()
    return {str(r[0]): r[1] for r in righe}


async def _leggi_contratti(db: AsyncSession, colonne: list[str], ente_id: str,
                           dove: str = "", parametri: dict | None = None) -> list[dict]:  # fmt: skip
    righe = await _righe(db, "contratti", colonne, ente_id, dove, parametri)
    macro = await _macro_tipi(db) if "tipo_id" in colonne else {}
    elenco = []
    for r in righe:
        c = _mappa(r, colonne, _C_CONTRATTI)
        if c.get("tipo") is None and r.get("tipo_id") is not None:
            c["tipo"] = MACRO_PERCORSO.get(macro.get(str(r["tipo_id"]), ""))
        elenco.append(_contratto_out(c))
    return elenco


async def contratti(db: AsyncSession, ente_id: str, q: str | None = None) -> list[dict] | None:
    """Contratti per il filtro e la scelta in "Nuovo atto"; None se la tabella non c'è."""
    colonne = await _colonne(db, "contratti")
    if not colonne or "id" not in colonne:
        return None
    elenco = await _leggi_contratti(db, colonne, ente_id)
    if q:
        q = q.lower()
        elenco = [c for c in elenco if q in " ".join(str(v) for v in c.values() if v).lower()]
    return sorted(elenco, key=lambda c: (c["data"] or "", c["etichetta"]), reverse=True)


async def contratto(db: AsyncSession, ente_id: str, contratto_id: str) -> dict | None:
    colonne = await _colonne(db, "contratti")
    if not colonne or "id" not in colonne:
        return None
    righe = await _leggi_contratti(db, colonne, ente_id, "id = :id", {"id": contratto_id})
    return righe[0] if righe else None


def _codice_out(c: dict) -> dict:
    return {
        "id": str(c["id"]),
        "nome": c.get("nome") or str(c["id"]),
        "ccnn": c.get("ccnn"),
        "descrizione": c.get("descrizione"),
        "dal": (d := _data(c.get("dal"))) and d.isoformat(),
        "al": (a := _data(c.get("al"))) and a.isoformat(),
    }


async def codici(db: AsyncSession, ente_id: str) -> tuple[list[dict], bool]:
    """Codici dei contratti pubblici (dal più recente) e se vengono dalla tabella."""
    colonne = await _colonne(db, "codici_appalti")
    if not colonne or "id" not in colonne:
        elenco = [_codice_out(c) for c in CODICI_PREDEFINITI]
        da_tabella = False
    else:
        elenco = [_codice_out(_mappa(r, colonne, _C_CODICI)) for r in await _righe(db, "codici_appalti", colonne, ente_id)]
        da_tabella = True
    return sorted(elenco, key=lambda c: c["dal"] or "", reverse=True), da_tabella


def codice_vigente(elenco: list[dict], giorno: date) -> dict | None:
    """Il codice in vigore nel giorno (il più recente se più d'uno)."""
    validi = [
        c for c in elenco
        if (_data(c["dal"]) or date.min) <= giorno and (c["al"] is None or giorno <= (_data(c["al"]) or date.max))
    ]  # fmt: skip
    return max(validi, key=lambda c: c["dal"] or "", default=None)


# --- percorsi dell'archivio -----------------------------------------------------------------

# chiavi dei percorsi (Archivi -> Percorsi, area Amministrazione) e nome predefinito della
# sottocartella dell'archivio CONTRATTI se common/percorsi.py non c'è ancora
PERCORSI_PREDEFINITI = {
    "affidamenti_diretti": "Affidamenti diretti",
    "accordi_quadro": "Accordi quadro",
    "gare": "Gare",
    "catasto": "Catasto",
    "energia": "Energia",
}


def radice_contratti() -> Path | None:
    valore = os.environ.get("AURA_ARCHIVIO_CONTRATTI", "").strip()
    return Path(valore) if valore else None


def _modulo_percorsi():
    try:
        from common import percorsi  # type: ignore[attr-defined]  # area Amministrazione
    except ImportError:
        return None
    return percorsi


async def percorso(db: AsyncSession, chiave: str, ente_id: str | None = None) -> Path | None:
    """Cartella configurata per la chiave (common/percorsi.py: Archivi -> Percorsi dell'ente),
    altrimenti <AURA_ARCHIVIO_CONTRATTI>/<nome predefinito>."""
    modulo = _modulo_percorsi()
    if modulo is not None and hasattr(modulo, "percorso_ente"):
        try:
            if ente_id:
                return await modulo.percorso_ente(db, ente_id, chiave)
            return modulo.percorso(chiave)
        except (KeyError, LookupError, ValueError):
            return None
    radice = radice_contratti()
    nome = PERCORSI_PREDEFINITI.get(chiave)
    return radice / nome if radice is not None and nome else None


def _chiavi_percorsi() -> dict[str, str]:
    modulo = _modulo_percorsi()
    for nome in ("ETICHETTE", "CHIAVI", "PERCORSI"):
        valore = getattr(modulo, nome, None) if modulo else None
        if isinstance(valore, dict) and valore:
            return {str(k): str(v[0] if isinstance(v, (tuple, list)) else v) for k, v in valore.items()}
        if isinstance(valore, (list, tuple)) and valore:
            return {str(k): PERCORSI_PREDEFINITI.get(str(k), str(k)) for k in valore}
    return dict(PERCORSI_PREDEFINITI)


async def percorsi_configurati(db: AsyncSession, ente_id: str | None = None) -> list[dict]:
    risultato = []
    for chiave, etichetta in _chiavi_percorsi().items():
        p = await percorso(db, chiave, ente_id)
        if p is not None:
            risultato.append({"chiave": chiave, "etichetta": etichetta, "percorso": str(p), "esiste": p.is_dir()})
    return risultato


async def radici_consentite(db: AsyncSession, ente_id: str | None = None) -> list[Path]:
    """Cartelle sotto cui l'API può scrivere gli atti."""
    radici = [Path(p["percorso"]) for p in await percorsi_configurati(db, ente_id)]
    if (r := radice_contratti()) is not None:
        radici.append(r)
    modulo = _modulo_percorsi()
    if modulo is not None and hasattr(modulo, "radice"):
        radici.append(Path(modulo.radice()))
    return radici


class CartellaNonValida(ValueError):
    pass


_NON_AMMESSI = re.compile(r'[<>:"|?*\x00-\x1f]')


def sottocartella_sicura(relativa: str | None) -> Path:
    """Percorso relativo indicato dall'utente: niente assoluti, "..", caratteri non ammessi."""
    relativa = (relativa or "").strip().replace("\\", "/").strip("/")
    if not relativa:
        return Path()
    parti = [p.strip() for p in relativa.split("/") if p.strip()]
    for p in parti:
        if p in (".", "..") or _NON_AMMESSI.search(p) or p.endswith("."):
            raise CartellaNonValida(f"Nome di cartella non ammesso: {p!r}")
    return Path(*parti)


def dentro(cartella: Path, radici: list[Path]) -> bool:
    try:
        pieno = cartella.resolve()
    except OSError:
        return False
    return any(pieno == r.resolve() or r.resolve() in pieno.parents for r in radici)


async def cartella_contratto(db: AsyncSession, c: dict, ente_id: str | None = None) -> Path | None:
    """Cartella del contratto: assoluta se il contratto la indica così, altrimenti sotto il
    percorso del suo tipo (o la radice CONTRATTI); None se il contratto non ne ha."""
    cartella = (c.get("cartella") or "").strip() if isinstance(c.get("cartella"), str) else None
    if cartella and Path(cartella).is_absolute():
        return Path(cartella)
    base = await percorso(db, str(c["tipo"]), ente_id) if c.get("tipo") else None
    base = base or radice_contratti()
    if base is None or not cartella:
        return None
    return base / sottocartella_sicura(cartella)


# --- salvataggio del documento --------------------------------------------------------------


def nome_file(oggetto: str | None, giorno: date, estensione: str, prefisso: str | None = None) -> str:
    """Nome leggibile e sicuro: "AAAA-MM-GG <prefisso> <oggetto>.<ext>"."""
    testo = " ".join(x for x in (prefisso, oggetto) if x) or "atto"
    testo = _NON_AMMESSI.sub(" ", testo.replace("/", "-").replace("\\", "-"))
    testo = re.sub(r"\s+", " ", testo).strip(" .")[:100].rstrip(" .")
    return f"{giorno.isoformat()} {testo or 'atto'}.{estensione}"


def salva_documento(cartella: Path, nome: str, contenuto: bytes) -> Path:
    """Scrive il file nella cartella (creata se manca) senza sovrascrivere: se il nome
    esiste si aggiunge " (2)", " (3)"... Scrittura atomica (temporaneo e rinomina)."""
    cartella.mkdir(parents=True, exist_ok=True)
    base, est = os.path.splitext(nome)
    destinazione, n = cartella / nome, 1
    while destinazione.exists():
        n += 1
        destinazione = cartella / f"{base} ({n}){est}"
    fd, temporaneo = tempfile.mkstemp(dir=cartella, prefix=".aura-", suffix=est)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(contenuto)
        os.link(temporaneo, destinazione)  # fallisce se nel frattempo il nome è stato preso
    except FileExistsError:
        return salva_documento(cartella, nome, contenuto)
    except OSError:
        os.replace(temporaneo, destinazione)  # filesystem senza link (es. SMB): rinomina
        return destinazione
    finally:
        if os.path.exists(temporaneo):
            os.unlink(temporaneo)
    return destinazione
