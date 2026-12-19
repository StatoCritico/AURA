r"""AURA - Atti: fasi del contratto, contratti, codici dei contratti pubblici e cartelle
dell'archivio in cui si salvano gli atti (progettazione/aura_atti.md).

Un atto (bozza) nasce per un contratto oppure "libero". Il documento prodotto si salva:

    contratto   <radice CONTRATTI>/<contratti.percorso_cartella>/<NN_Fase>/
    libero      <percorso configurato scelto>/<sottocartella indicata>/

I contratti sono la tabella `contratti` di NocoBase (common/nocobase, sessione `dbn`): la cartella
è `percorso_cartella` (CONTRATTI\AA\X\AAXNN_SIGLA_OggettoBreve, regole v04) relativa alla
radice montata AURA_ARCHIVIO_CONTRATTI (chiave "contratti" di common/percorsi.py); le fasi sono le
cartelle di fase v06 (00_Corrisp ... 99_Archivio, common/fasi_contratti.py). I codici dei contratti
pubblici sono la tabella unica `codici_appalti` di NocoBase e il codice di ciascun contratto è
contratti.codice_appalti_id (decisione del 29/11/2026).
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from common import fasi_contratti as FC
from common.models import Fase

# --- fasi -----------------------------------------------------------------------------------

# Fasi delle cartelle CONTRATTI: dal 18/12/2026 le v06 (common/fasi_contratti.py, file
# progettazione/fasi/fasi_contratti_v06.xlsx, migrazione 0108). Le v04 qui sotto restano solo come
# storia: la migrazione 0108 le converte e common/fasi_contratti riconosce le loro cartelle sul disco.
FASI_V06 = FC.FASI_V06

# Fasi v04 (12_CONTRATTI/regole_cartelle_contratti_v04.md, D108, 9/11/2026; migrazione 0063).
FASI_V04: list[tuple[str, str, str]] = [
    ("01", "Istruttoria", "Scheda istruttoria, dichiarazioni RUP/DEC (conflitto d'interessi), CSA, disciplinare, elaborati progettuali posti a base dell'affidamento"),
    ("02", "Normative", "Normativa, circolari, esempi di atti riferiti al contratto"),
    ("03", "Invito", "Lettera/mail d'invito, richiesta di preventivo, disponibilità, busta amministrativa dell'operatore (DGUE, dichiarazioni, patto di integrità, tracciabilità)"),
    ("04", "Deroghe", "Richieste e autorizzazioni di deroga"),
    ("05", "Offerte", "Offerte e preventivi ricevuti; se più d'una, una sottocartella per offerente"),
    ("07", "Controlli", "Controlli dei requisiti presso altri enti: casellario, DURC, Agenzia delle Entrate, casse previdenziali, ANAC, visura camerale"),
    ("09", "Atto", "Atto di affidamento: determina, provvedimento, delibera, decreto"),
    ("10", "AccessoAtti", "Richieste di accesso agli atti e relativi riscontri; solo se c'è una richiesta, in qualsiasi momento"),
    ("11", "Contratto", "Contratto/lettera contratto, cauzione, polizze"),
    ("13", "Professionisti", "Riferimenti a progettista, CSE, DL, collaudatore ecc. (solo lavori)"),
    ("15", "Modifiche", "Modifiche contrattuali"),
    ("16", "Opzioni", "Attivazione di opzioni e integrazioni previste dal contratto"),
    ("17", "Varianti", "Varianti"),
    ("18", "Moduli", "Modulistica specifica del contratto (es. modulistica delle utenze)"),
    ("19", "Ordini", "Ordinativi aggiuntivi (es. ordini integrativi sotto una convenzione)"),
    ("20", "Fatture", "Fatture e pagamenti del contratto (per i lavori la contabilità resta in 45_Contab)"),
    ("21", "PFTE", "Progetto di fattibilità tecnico-economica (anche preliminare e definitivo dei codici precedenti)"),
    ("23", "Esecutivo", "Progetto esecutivo"),
    ("25", "Verifica", "Verifica del progetto (rapporti di verifica, controdeduzioni)"),
    ("27", "Validazione", "Validazione del progetto"),
    ("29", "Pareri", "Pareri di enti"),
    ("41", "Consegna", "Verbale di consegna lavori / avvio"),
    ("43", "Esecuzione", "Ordini di servizio, corrispondenza, verbali, documenti di esecuzione"),
    ("45", "Contab", "Contabilità: certificati di pagamento, SAL, fatture"),
    ("46", "Subaffidamenti", "Subaffidamenti (comunicati); le cartelle storiche miste restano in 47"),
    ("47", "Subappalti", "Subappalti (verificati); i subaffidamenti dal 9/11/2026 in 46"),
    ("48", "Proroghe", "Proroghe dei termini"),
    ("49", "Sospensioni", "Verbali di sospensione e ripresa"),
    ("51", "Ultimazione", "Certificato di ultimazione"),
    ("53", "Allacci", "Richieste e pratiche di allaccio"),
    ("55", "SciaVVF", "SCIA e pratiche Vigili del Fuoco"),
    ("57", "DocTecnica", "Solo documentazione tecnica: DiCo, as-built"),
    ("59", "Controlli", "Controlli in corso di esecuzione e verifiche manuali (es. fatture da liquidare)"),
    ("91", "CRE", "Certificato di regolare esecuzione"),
    ("93", "RegEsec", "Regolare esecuzione in chiusura: atti e documenti collegati"),
    ("95", "Collaudo", "Collaudo / verifica di conformità, svincolo cauzione"),
    ("97", "ConsegnaFinale", "Consegna finale all'impresa di manutenzione: verbale, istruzioni, schede e documenti per la manutenzione"),
    ("98", "Revoca", "Revoca o annullamento della procedura"),
    ("99", "Archivio", "Versioni superate, materiale obsoleto"),
]  # fmt: skip
FASI_V03 = [f for f in FASI_V04 if f[0] not in ("10", "46")]


# Gruppi di primo livello delle fasi (common/fasi_contratti.GRUPPI): da, a, chiave, nome, contenuto.
# Dal 18/12/2026: 00-29 Affidamento (era «Amministrazione» 00-20), 30-39 Progettazione, 40-60
# Esecuzione, 61-90 Altre fasi, 91-98 Chiusura, 99 Archivio.
GRUPPI_FASI = FC.GRUPPI


def gruppo_fase(codice: str | None) -> str | None:
    """Chiave del gruppo di primo livello della fase dal suo codice ("23" -> "affidamento")."""
    return FC.gruppo(codice)


def gestione_fase(codice: str | None) -> str | None:
    """Chi gestisce ed elimina gli atti della fase dal suo codice ("41" -> "Mista"), colonna «Gestione»
    del file delle fasi (common/fasi_contratti.gestione)."""
    return FC.gestione(codice)


def gruppi_fasi_out() -> list[dict]:
    return [{"codice": chiave, "nome": nome, "descrizione": descr, "da": da, "a": a}
            for da, a, chiave, nome, descr in GRUPPI_FASI]  # fmt: skip


def sottocartella_fase(codice: str, nome: str) -> str:
    """Nome della cartella di fase: "23_Aggiudicazione", "12_Busta_Amm" (trattino basso nei nomi
    composti, regole v06)."""
    return f"{codice}_{'_'.join(nome.split())}"


CODICE_FASE = re.compile(r"^\d\d$")  # 00-99 (00_Corrisp dalla v06)


async def fasi_ente(db: AsyncSession, ente_id: str, *, anche_inattive: bool = False) -> list[Fase]:
    """Le fasi dell'ente in ordine; al primo uso, se non ce n'è nessuna, le fasi v06 (la
    migrazione 0108 le porta negli enti già presenti)."""
    tutte = list(
        (await db.scalars(select(Fase).where(Fase.ente_id == ente_id).order_by(Fase.ordine, Fase.codice))).all()
    )
    if not tutte:
        for f in FASI_V06:
            db.add(Fase(ente_id=ente_id, codice=f.codice, nome=f.nome, nome_sottocartella=f.cartella,
                        descrizione=f.descrizione, bitrix_lavori=f.bitrix_lavori,
                        bitrix_servizi=f.bitrix_servizi, ordine=f.ordine, attiva=True, provvisoria=False))  # fmt: skip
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
        "gruppo": gruppo_fase(f.codice),
        "gestione": gestione_fase(f.codice),
        "bitrix_lavori": f.bitrix_lavori,
        "bitrix_servizi": f.bitrix_servizi,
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


_C_CODICI = {
    "nome": ("denominazione", "nome", "sigla", "ccnn", "codice"),
    "ccnn": ("ccnn", "codice"),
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


async def disponibilita(db: AsyncSession, dbn: AsyncSession | None = None) -> Disponibilita:
    return Disponibilita(
        contratti=dbn is not False and bool(await _colonne(dbn or db, "contratti")),
        codici=bool(await _colonne(db, "codici_appalti")),
    )


def _contratto_out(c: dict) -> dict:
    etichetta = " - ".join(str(x) for x in (c.get("numero"), c.get("oggetto")) if x) or c["id"]
    return {**c, "etichetta": etichetta, "data": (d := _data(c.get("data"))) and d.isoformat()}


def cartella_derivata(codice: str | None, sigla: str | None, oggetto_breve: str | None,
                      cartella_padre: str | None = None) -> str | None:
    """Cartella ricavata dal contratto quando percorso_cartella è vuoto (regole v04):
    AA/X/AAXNN_SIGLA_OggettoBreve (es. 25/L/25L07_DV_CaldaiaOspedale); accordo quadro nella radice,
    AQNN_OggettoBreve (o AQNN_Aggiudicatario dopo l'aggiudicazione: vale percorso_cartella);
    contratto applicativo dentro il suo AQ, <cartella dell'AQ>/AQNNCANN_OggettoBreve, senza sigla."""
    if not codice or len(codice) < 3 or not oggetto_breve:
        return None
    from common.nocobase.modelli import SIGLA_AQ, SIGLA_CA, SIGLA_GS, tipo_da_codice

    tipo = tipo_da_codice(codice)
    if tipo in (SIGLA_AQ, SIGLA_GS):  # global service GSNN nella radice come gli AQ (0109); gare AAGNN come AAXNN
        return f"{codice}_{oggetto_breve}"
    if tipo == SIGLA_CA:
        return f"{cartella_padre}/{codice}_{oggetto_breve}" if cartella_padre else None
    return f"{codice[:2]}/{codice[2]}/{codice}_{sigla or 'XX'}_{oggetto_breve}"


def relativa_contratti(percorso: str | None) -> str | None:
    """percorso_cartella di NocoBase («CONTRATTI\\25\\L\\25L07_DV_Caldaia», «CONTRATTI\\AQ03_Opere\\
    AQ03CA08_...», anche UNC o con la lettera di unità) relativo alla radice CONTRATTI."""
    if not percorso or not str(percorso).strip():
        return None
    parti = [p for p in re.split(r"[\\/]+", str(percorso).strip()) if p and not re.fullmatch(r"[A-Za-z]:", p)]
    indici = [i for i, p in enumerate(parti) if p.upper() == "CONTRATTI"]
    if indici:
        parti = parti[indici[-1] + 1:]
    return "/".join(parti) or None


relativa_v03 = relativa_contratti  # nome precedente


async def _ccnn_contratti(dbn: AsyncSession, righe: list) -> dict[int, int]:
    """{id del contratto: id del codice degli appalti} da contratti.codice_appalti_id di NocoBase
    (tabella unica dei codici, 29/11/2026); vuoto se la colonna non c'è."""
    from common.nocobase.db import ha_colonna
    from common.nocobase.modelli import Contratto

    if not await ha_colonna(dbn, Contratto, "codice_appalti_id"):
        return {}
    return {c.id: c.codice_appalti_id for c in righe if c.codice_appalti_id is not None}


async def _leggi_contratti(db: AsyncSession, dbn: AsyncSession, ente_id: str, contratto_id: int | None = None) -> list[dict]:
    from common.contratti import famiglia
    from common.nocobase import scrittura
    from common.nocobase.db import colonne_presenti
    from common.nocobase.modelli import Contratto, Operatore, TipoContratto

    q = await scrittura.seleziona(dbn, Contratto, anche_chiusi=contratto_id is not None)
    if contratto_id is not None:
        q = q.where(Contratto.id == contratto_id)
    righe = list((await dbn.scalars(q)).all())
    if not righe:
        return []
    colonne = set(await colonne_presenti(dbn, Contratto))
    tipi = {t.id: t.sigla for t in (await dbn.scalars(await scrittura.seleziona(dbn, TipoContratto, anche_chiusi=True))).all()}
    ids_op = {c.operatore_id for c in righe if c.operatore_id}
    operatori = {}
    if ids_op:
        qo = (await scrittura.seleziona(dbn, Operatore, anche_chiusi=True)).where(Operatore.id.in_(ids_op))
        operatori = {o.id: o.denominazione for o in (await dbn.scalars(qo)).all()}
    ccnn = await _ccnn_contratti(dbn, righe)
    # cartelle degli accordi quadro, per i contratti applicativi senza percorso_cartella
    ids_padre = {c.padre_id for c in righe if c.padre_id}
    padri = {c.id: c for c in righe if c.id in ids_padre}
    mancanti = ids_padre - set(padri)
    if mancanti:
        qp = (await scrittura.seleziona(dbn, Contratto, anche_chiusi=True)).where(Contratto.id.in_(mancanti))
        padri.update({p.id: p for p in (await dbn.scalars(qp)).all()})

    def cartella(c) -> str | None:
        p = padri.get(c.padre_id) if c.padre_id else None
        cp = (relativa_contratti(p.percorso_cartella) or cartella_derivata(p.codice, p.sigla_operatore, p.oggetto_breve)) if p else None
        return relativa_contratti(c.percorso_cartella) or cartella_derivata(c.codice, c.sigla_operatore, c.oggetto_breve, cp)

    elenco = []
    for c in righe:
        avvio = c.data_avvio_procedura if "data_avvio_procedura" in colonne else None
        elenco.append(_contratto_out({
            "id": str(c.id), "numero": c.codice, "codice": c.codice, "oggetto": c.titolo, "cig": c.cig, "cup": c.cup,
            "tipo": famiglia(c.categoria, tipi.get(c.tipo_contratto_id), c.padre_id), "categoria": c.categoria,
            "cartella": cartella(c),
            "percorso_cartella": c.percorso_cartella,
            "codice_id": str(ccnn[c.id]) if c.id in ccnn else None,
            "data": avvio or c.determina_data or c.data_inizio,
            "operatore": operatori.get(c.operatore_id), "stato": c.stato, "rup_email": c.rup_email,
        }))  # fmt: skip
    return elenco


async def contratti(db: AsyncSession, ente_id: str, q: str | None = None, *,
                    dbn: AsyncSession | None = None) -> list[dict] | None:  # fmt: skip
    """Contratti validi di NocoBase per il filtro e la scelta in "Nuovo atto"; None se la tabella
    non c'è o l'ente non ne vede i dati. `dbn`: sessione di NocoBase (None = stessa di `db`)."""
    dbn = dbn if dbn is not None else db
    if not await _colonne(dbn, "contratti"):
        return None
    elenco = await _leggi_contratti(db, dbn, ente_id)
    if q:
        q = q.lower()
        elenco = [c for c in elenco if q in " ".join(str(v) for v in c.values() if v).lower()]
    return sorted(elenco, key=lambda c: (c["data"] or "", c["etichetta"]), reverse=True)


async def contratto(db: AsyncSession, ente_id: str, contratto_id: str, *, dbn: AsyncSession | None = None) -> dict | None:
    dbn = dbn if dbn is not None else db
    if not await _colonne(dbn, "contratti"):
        return None
    try:
        numero = int(str(contratto_id))
    except ValueError:
        return None
    righe = await _leggi_contratti(db, dbn, ente_id, numero)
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


async def codici(db: AsyncSession, ente_id: str, *, dbn: AsyncSession | None = None) -> tuple[list[dict], bool]:
    """Codici dei contratti pubblici (dal più recente) e se vengono dalla tabella. La tabella è
    quella unica di NocoBase (`dbn`, 29/11/2026); senza NocoBase, quella di `db` se c'è (prove),
    altrimenti l'elenco predefinito."""
    db = dbn if dbn is not None else db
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
# sottocartella dell'archivio CONTRATTI se common/percorsi.py non c'è ("." = la radice)
CHIAVE_CONTRATTI = "contratti"
PERCORSI_PREDEFINITI = {
    CHIAVE_CONTRATTI: ".",
    "catasto": "Catasto",
    "energia": "Energia",
}


def radice_contratti() -> Path | None:
    valore = os.environ.get("AURA_ARCHIVIO_CONTRATTI", "").strip()
    return Path(valore) if valore else None


def _modulo_percorsi():
    try:
        from common import (
            percorsi,  # type: ignore[attr-defined]  # area Amministrazione
        )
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
    if radice is None or not nome:
        return None
    return radice if nome == "." else radice / nome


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
    """Cartella del contratto: <radice CONTRATTI>/<percorso_cartella relativo> (regole v04); se
    percorso_cartella è vuoto, quella ricavata da codice, sigla e oggetto breve. None se non si
    può stabilire o se la radice CONTRATTI non è configurata."""
    relativa = c.get("cartella")
    if not relativa:
        return None
    base = await percorso(db, CHIAVE_CONTRATTI, ente_id) or radice_contratti()
    if base is None:
        return None
    return base / sottocartella_sicura(relativa)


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


# --- I miei atti: filtro per RUP --------------------------------------------------------------

# Chi vede gli atti dell'elenco "I miei atti" (deciso dal server, il parametro `rup` non lo allarga):
#   tutti   Admin e Amministrativi: gli atti di tutti gli utenti dell'ente; filtro per RUP libero,
#           predefinito "Tutti";
#   rup     chi è RUP (gruppo RUP e/o e-mail nella tabella `rup` di NocoBase): gli atti dei
#           contratti di cui è RUP o assistente al RUP (dal 19/12/2026), di chiunque siano, più i
#           propri; filtro bloccato su di lui;
#   propri  gli altri gruppi (Tecnici, Energia, Provveditore, Visitatori), come prima del filtro:
#           solo i propri atti; il filtro per RUP restringe soltanto i propri.
AMBITO_TUTTI = "tutti"
AMBITO_RUP = "rup"
AMBITO_PROPRI = "propri"
GRUPPI_TUTTI_GLI_ATTI = ("ADMIN", "AMMINISTRATIVI")
GRUPPO_RUP = "RUP"


@dataclass
class AmbitoAtti:
    modalita: str  # AMBITO_*
    gruppo: str | None = None  # codice del gruppo dell'utente
    rup_email: str | None = None  # AMBITO_RUP: e-mail del RUP (None: RUP non trovato nella tabella)
    rup_nome: str | None = None
    rup: list[dict] | None = None  # RUP tra cui scegliere [{email, nome}]
    admin: bool = False  # elimina anche gli atti degli altri

    @property
    def bloccato(self) -> bool:
        return self.modalita == AMBITO_RUP

    def out(self) -> dict:
        messaggio = None
        if self.modalita == AMBITO_RUP and not self.rup_email:
            messaggio = ("Sei nel gruppo RUP ma la tua e-mail non è nella tabella dei RUP: "
                         "vedi solo i tuoi atti. Chiedi all'amministratore di allinearla.")  # fmt: skip
        return {
            "modalita": self.modalita,
            "bloccato": self.bloccato,
            "gruppo": self.gruppo,
            "rup": {"email": self.rup_email, "nome": self.rup_nome} if self.rup_email else None,
            "elenco": self.rup or [],
            "messaggio": messaggio,
            "elimina_altrui": self.admin,
        }


def rup_dell_utente(email: str | None, username: str | None, elenco: list[dict]) -> dict | None:
    """Il RUP della tabella `rup` che corrisponde all'utente AURA: per e-mail (senza badare alle
    maiuscole), poi per username uguale all'e-mail o alla sua parte prima della @ (utenti di
    Active Directory "nome.cognome"), solo se la corrispondenza è unica."""
    def norm(x: str | None) -> str:
        return (x or "").strip().lower()

    for chiave in (norm(email), norm(username)):
        if chiave and "@" in chiave:
            trovati = [r for r in elenco if norm(r.get("email")) == chiave]
            if len(trovati) == 1:
                return trovati[0]
    utente = norm(username)
    if utente and "@" not in utente:
        trovati = [r for r in elenco if norm(r.get("email")).split("@")[0] == utente]
        if len(trovati) == 1:
            return trovati[0]
    return None


async def elenco_rup(dbn: AsyncSession | None) -> list[dict]:
    """RUP della tabella `rup` di NocoBase [{email, nome, attivo}] (vuoto se non disponibile)."""
    if dbn is None or not await _colonne(dbn, "rup"):
        return []
    from common.nocobase import scrittura
    from common.nocobase.modelli import Rup

    righe = (await dbn.scalars(await scrittura.seleziona(dbn, Rup))).all()
    elenco = [{"email": r.email, "nome": r.nome or r.email, "attivo": r.attivo is not False} for r in righe if r.email]
    return sorted(elenco, key=lambda r: chiave_cognome(r["nome"]))


def chiave_cognome(nome: str | None) -> tuple[str, str]:
    """Ordinamento per cognome dei nomi scritti «Nome Cognome» (tabella rup): l'ultima parola,
    poi il resto («Paolo Bianco» → ("bianco", "paolo")). Senza titoli («ing.», «arch.»)."""
    parole = [p for p in (nome or "").replace(",", " ").split()
              if p.lower().rstrip(".") not in ("ing", "arch", "geom", "dott", "per", "ind", "dr", "avv")]  # fmt: skip
    if not parole:
        return ("", "")
    return (parole[-1].lower(), " ".join(parole[:-1]).lower())


async def ambito_atti(db: AsyncSession, dbn: AsyncSession | None, user) -> AmbitoAtti:
    """Quali atti vede l'utente in "I miei atti" e come si comporta il filtro per RUP."""
    from common import gruppi as G
    from common.models import Ruolo

    codice = (await G.gruppo_effettivo(db, user)).codice
    elenco = await elenco_rup(dbn)
    scelta = [{"email": r["email"], "nome": r["nome"]} for r in elenco]
    admin = Ruolo.ADMIN in (user.ruoli or [])
    if codice in GRUPPI_TUTTI_GLI_ATTI or admin:
        return AmbitoAtti(AMBITO_TUTTI, codice, rup=scelta, admin=admin)
    r = rup_dell_utente(user.email, user.username, elenco)
    if r is not None or codice == GRUPPO_RUP:
        return AmbitoAtti(AMBITO_RUP, codice, rup_email=r and r["email"], rup_nome=r and r["nome"],
                          rup=[{"email": r["email"], "nome": r["nome"]}] if r else [])  # fmt: skip
    return AmbitoAtti(AMBITO_PROPRI, codice, rup=scelta)


def puo_eliminare(ambito: AmbitoAtti, *, autore: bool, del_rup: bool, gestione: str | None) -> bool:
    """Chi elimina un atto (decisione dell'utente del 30/11/2026, per fase dal 18/12/2026):
    - Admin: tutti gli atti;
    - Amministrativi: gli atti delle fasi con gestione «Amministrativi» (Affidamento 00-29, 44 Ordini,
      45 Fatture) o «Mista» (41 Modifiche, 42 Opzioni, 43 Varianti), di qualunque contratto;
    - RUP: gli atti dei contratti di cui è RUP oggi, o assistente al RUP (dal 19/12/2026, stessi
      poteri), e i propri senza contratto, nelle fasi con gestione «RUP» o «Mista» e negli atti senza fase;
    - gli altri gruppi: i propri atti (come in atti-pa).
    `gestione` è la colonna «Gestione» della fase dell'atto (gestione_fase), None se senza fase.
    Prima del 18/12/2026 la regola andava per gruppo: Amministrativi = gruppo Affidamento, RUP = il resto."""
    if ambito.admin:
        return True
    if ambito.modalita == AMBITO_TUTTI:
        return gestione in (FC.AMM, FC.MISTA)
    if ambito.modalita == AMBITO_RUP:
        return (del_rup or autore) and gestione != FC.AMM
    return autore


async def contratti_del_rup(dbn: AsyncSession | None, email: str | None, *, anche_assistente: bool = True) -> set[str]:
    """Id (stringa, come Bozza.contratto_id) dei contratti di NocoBase con quel RUP, anche chiusi.
    Con [anche_assistente] (predefinito) anche quelli di cui è assistente al RUP: l'assistente ha
    gli stessi poteri del RUP (decisione dell'utente del 19/12/2026, common/contratti/assistenti.py).
    Il filtro «per RUP» di Admin e Amministrativi in I miei atti passa False (conta il RUP)."""
    if dbn is None or not email or not await _colonne(dbn, "contratti"):
        return set()
    from common.contratti import assistenti

    return await assistenti.ids_del_rup(dbn, email, anche_assistente=anche_assistente)


async def contratti_come_assistente(dbn: AsyncSession | None, email: str | None) -> set[str]:
    """Contratti in cui l'utente ha i poteri solo come assistente al RUP (per l'audit)."""
    if dbn is None or not email or not await _colonne(dbn, "contratti"):
        return set()
    from common.contratti import assistenti

    return await assistenti.ids_come_assistente(dbn, email)
