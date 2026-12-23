"""Dichiarazioni di assenza di conflitto di interessi dei dichiaranti di un contratto, dal modello unico
`AURA_DICH_CONFLITTO` (pacchetto pacchetto/aura_dichiarazioni, 21/12/2026).

Quando l'attivatore crea il contratto da un Nuovo affidamento (Contratti → Nuovi affidamenti), AURA scrive
nella cartella `01_Istruttoria` una dichiarazione per ogni **persona**:

    01_DichiarazioneConflittoRUP_<codice>.docx        RUP (sempre dipendente)
    01_DichiarazioneConflittoDEC_<codice>.docx        DEC (servizi e forniture) o DL (lavori), dipendente o esterno
    01_DichiarazioneConflittoCSE_<codice>.docx        CSE (lavori, se indicato), dipendente o esterno
    01_DichiarazioneConflittoRUP-DEC_<codice>.docx    una sola dichiarazione per chi ha più ruoli

Chi ha più ruoli si riconosce dall'e-mail o dal nome (senza accenti, maiuscole e titoli).

**Dati del dichiarante.** I documenti creati da AURA contengono i dati veri, perché il dichiarante li firma
così come sono (decisione dell'utente del 21/12/2026; il modello del pacchetto invece ha solo segnaposto):
- dipendenti: dall'anagrafica dei RUP (tabella `rup` + `rup_anagrafica`, common/contratti/rup_anagrafica.py),
  cercati per e-mail e poi per nome: titolo e nome, luogo e data di nascita, codice fiscale (decifrati con
  CHIAVE_CIFRATURA), struttura di servizio, forma (il sottoscritto/la sottoscritta);
- professionisti esterni: da Operatori (stesso nome): codice fiscale, ordine professionale, numero di iscrizione.
**Carta intestata e formato (23/12/2026).** Le dichiarazioni dei dipendenti vanno sulla carta intestata dell'ente con i
dati dell'unità operativa dell'affidamento (common/contratti/unita.py), quelle dei professionisti esterni su un foglio
senza intestazione; il formato è quello dell'ente (docx se non cambiato: Dati per gli atti).
Ciò che AURA non ha resta «……», da completare prima della firma. Nessuno di questi dati va al modello
linguistico: il documento si compone con le regole del modello (common/modelli.py), senza IA.

Senza il modello nel database (pacchetto non importato) si usa il vecchio segnaposto di
common/contratti/moduli_avvio.py, con un avviso.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from common import odt
from common.modelli import DatiBozza, Valutazione, leggi_modello

CODICE_MODELLO = "AURA_DICH_CONFLITTO"
PACCHETTO = "Dichiarazione conflitto di interessi AURA"
NOME_FILE = "01_DichiarazioneConflitto{ruoli}_{codice}.{estensione}"
RUP, DEC, DL, CSE = "rup", "dec", "dl", "cse"
ORDINE_RUOLI = (RUP, DEC, DL, CSE)
AVVISO_SENZA_MODELLO = (f"Modello {CODICE_MODELLO} non presente: dichiarazioni scritte con il segnaposto. Importa il "
                        f"pacchetto «{PACCHETTO}» in Amministrazione → Pacchetti")  # fmt: skip

# campi del modello con i dati del dichiarante (anche per Atti → Crea atto con un contratto)
CAMPI_DICHIARANTE = (
    "dichiarante_nome", "dichiarante_luogo_nascita", "dichiarante_data_nascita", "dichiarante_codice_fiscale",
    "dichiarante_qualifica", "dichiarante_servizio", "albo", "albo_provincia", "albo_numero", "albo_data",
    "albo_sezione", "atto_incarico",
)  # fmt: skip


@dataclass
class Dichiarante:
    """Una persona che dichiara, con tutti i suoi ruoli nel contratto."""

    nome: str | None
    email: str | None
    esterno: bool
    ruoli: list[str] = field(default_factory=list)

    def sigla(self) -> str:
        return "-".join(r.upper() for r in ORDINE_RUOLI if r in self.ruoli)

    def nome_file(self, codice: str | None, estensione: str = "odt") -> str:
        return NOME_FILE.format(ruoli=self.sigla(), codice=codice or "senza_codice", estensione=estensione)


def _chiave_nome(testo: str | None) -> str:
    """Nome confrontabile: senza titoli (Ing., Arch., Dott....), accenti, maiuscole e spazi doppi."""
    from common.contratti.rup_anagrafica import chiave_nome

    parole = [p for p in (testo or "").replace(".", ". ").split() if not p.endswith(".")]
    return chiave_nome(" ".join(parole))


def _stessa_persona(a: Dichiarante, nome: str | None, email: str | None) -> bool:
    if a.email and email and a.email.strip().lower() == email.strip().lower():
        return True
    return bool(_chiave_nome(a.nome) and _chiave_nome(a.nome) == _chiave_nome(nome))


def dichiaranti(d: Mapping[str, Any]) -> list[Dichiarante]:
    """Le persone che dichiarano, dai dati del modulo [d]: rup_nome, rup_email, natura (lavori → DL),
    dec_nome, dec_email, dec_esterno, cse_nome, cse_email, cse_esterno. Il RUP è sempre interno: chi è anche RUP
    dichiara come dipendente; DL e CSE della stessa persona dichiarano una volta sola."""
    from common.contratti.proposte import LAVORI

    elenco: list[Dichiarante] = [Dichiarante(d.get("rup_nome"), d.get("rup_email"), False, [RUP])]
    direttore = DL if d.get("natura") == LAVORI else DEC
    altri = [(direttore, d.get("dec_nome"), d.get("dec_email"), d.get("dec_esterno"))]
    if d.get("natura") == LAVORI:
        altri.append((CSE, d.get("cse_nome"), d.get("cse_email"), d.get("cse_esterno")))
    for ruolo, nome, email, esterno in altri:
        nome = (nome or "").strip() or None
        if not nome and not email:
            continue
        stesso = next((x for x in elenco if _stessa_persona(x, nome, email)), None)
        if stesso is not None:
            stesso.ruoli.append(ruolo)
            stesso.email = stesso.email or email
            if RUP not in stesso.ruoli and esterno is not None:
                stesso.esterno = bool(esterno)
            continue
        elenco.append(Dichiarante(nome, (email or "").strip() or None, bool(esterno), [ruolo]))
    return elenco


def _genere(forma: str | None) -> str:
    from common.contratti import rup_import as ri

    return {ri.MASCHILE: "m", ri.FEMMINILE: "f"}.get(forma or "", "n")


def dati_da_anagrafica(scheda: Mapping[str, Any], unita: list[dict[str, Any]] | None = None,
                       struttura_id: str | None = None) -> dict[str, Any]:  # fmt: skip
    """Valori del modello da una scheda dell'anagrafica dei RUP (Scheda.dati con i riservati). [unita]: le sue unità
    operative; [struttura_id]: quella dell'affidamento, nominata anche se la dirige ad interim."""
    from common.contratti.unita import testo_servizio

    from common.contratti import rup_anagrafica as ra

    s = ra.segnaposto(dict(scheda))
    articolo = scheda.get("articolo_uo") if scheda.get("articolo_uo") is not None else "l’"
    uo = scheda.get("unita_operativa")
    return {
        "dichiarante_nome": s["rup_nome_completo"] or scheda.get("nome_firma") or scheda.get("nome_rup"),
        "dichiarante_luogo_nascita": s["rup_luogo_nascita"] or None,
        "dichiarante_data_nascita": s["rup_data_nascita"] or None,
        "dichiarante_codice_fiscale": s["rup_codice_fiscale"] or None,
        "dichiarante_qualifica": scheda.get("qualifica"),
        "dichiarante_servizio": testo_servizio(f"{articolo}{uo}" if uo else None, unita or [], struttura_id),
        "_genere": _genere(scheda.get("forma")),
    }


def dati_da_operatore(o: Any) -> dict[str, Any]:
    """Valori del modello da un operatore (professionista esterno)."""
    return {
        "dichiarante_nome": getattr(o, "denominazione", None),
        "dichiarante_codice_fiscale": (getattr(o, "codice_fiscale", None) or "").strip().upper() or None,
        "albo": getattr(o, "ordine_professionale", None) or None,
        "albo_numero": getattr(o, "numero_iscrizione", None) or None,
    }


async def scheda_dipendente(db: AsyncSession, dbn: AsyncSession | None, ente_id: str, nome: str | None,
                            email: str | None, chiave: str | None) -> dict[str, Any] | None:  # fmt: skip
    """La scheda dell'anagrafica dei RUP del dipendente: per e-mail, altrimenti per nome (nome della tabella
    RUP, nome per i documenti o nome e cognome dell'anagrafica). Codice fiscale e data di nascita in chiaro solo
    con la [chiave]."""
    from common.cifratura import ErroreCifratura
    from common.contratti import rup_anagrafica as ra

    if dbn is None:
        return None

    def vista(sch: Any) -> dict[str, Any]:
        try:
            return sch.dati(chiave, riservati=bool(chiave))
        except ErroreCifratura:
            return sch.dati(None, riservati=False)

    if email:
        trovate = await ra.schede(db, dbn, ente_id, email=email)
        if trovate:
            return vista(trovate[0])
    cercato = _chiave_nome(nome)
    if not cercato:
        return None
    for sch in await ra.schede(db, dbn, ente_id):
        a = sch.anagrafica
        nomi = (sch.rup.nome, sch.nome_firma(), " ".join(x for x in ((a.nome, a.cognome) if a else ()) if x))
        if any(_chiave_nome(n) == cercato for n in nomi if n):
            return vista(sch)
    return None


async def operatore_esterno(dbn: AsyncSession | None, nome: str | None) -> Any | None:
    """L'operatore con lo stesso nome (denominazione), preferendo i professionisti."""
    from common.nocobase.modelli import Operatore

    cercato = _chiave_nome(nome)
    if dbn is None or not cercato:
        return None
    parole = [p for p in (nome or "").split() if not p.endswith(".")]
    q = select(Operatore).where(func.lower(Operatore.denominazione).like(f"%{(parole[-1] if parole else nome).lower()}%"))
    candidati = [o for o in (await dbn.scalars(q.limit(200))).all() if _chiave_nome(o.denominazione) == cercato]
    candidati.sort(key=lambda o: o.tipo != "professionista")
    return candidati[0] if candidati else None


def risposte_e_valori(persona: Dichiarante, contratto: Mapping[str, Any], dati: Mapping[str, Any]) -> tuple[dict, dict]:
    """Risposte (ruoli, esterno, genere) e valori del modello per [persona]: [contratto] con oggetto_esteso,
    cig, cup; [dati] dal dichiarante (dati_da_anagrafica / dati_da_operatore)."""
    risposte: dict[str, Any] = {"ruoli": [r for r in ORDINE_RUOLI if r in persona.ruoli],
                                "genere": dati.get("_genere") or "n"}  # fmt: skip
    if RUP not in persona.ruoli:
        risposte["esterno"] = persona.esterno
    cig = contratto.get("cig")
    valori: dict[str, Any] = {
        "oggetto_contratto": contratto.get("oggetto_esteso") or contratto.get("titolo"),
        "cig": ", ".join(cig) if isinstance(cig, (list, tuple)) else cig,
        "cup": contratto.get("cup"),
        "dichiarante_nome": persona.nome,
    }
    for k in CAMPI_DICHIARANTE:
        if dati.get(k):
            valori[k] = dati[k]
    return risposte, {k: v for k, v in valori.items() if v not in (None, "")}


def componi(definizione: Mapping[str, Any] | str, risposte: dict, valori: dict, ente: Mapping[str, Any],
            carta: bytes, fissi: dict[str, str] | None = None) -> bytes:  # fmt: skip
    """[fissi]: dati dell'unità operativa nella carta. Il documento ODT del modello con risposte e valori, nella carta intestata dell'ente (come Atti)."""
    v = Valutazione(leggi_modello(definizione), DatiBozza(risposte=risposte, valori=valori, ente=dict(ente or {})))
    return odt.compila(carta, v.parti(), impagina=True, fissi=fissi)


def gia_presente(file: Path) -> Path | None:
    """Il documento con questo nome in uno dei formati di AURA: chi l'ha già (magari firmato) non ne riceve un altro."""
    return next((x for x in (file, *(file.with_suffix(e) for e in (".docx", ".odt", ".pdf"))) if x.exists()), None)


def scrivi(cartella: Path, persone: list[tuple[Dichiarante, bytes]], codice: str | None, estensione: str = "odt") -> tuple[list[Path], list[str]]:
    """Scrive i documenti in [cartella] (che deve esistere); un file che esiste già non si sovrascrive."""
    scritti: list[Path] = []
    avvisi: list[str] = []
    for persona, contenuto in persone:
        file = cartella / persona.nome_file(codice, estensione)
        if (c := gia_presente(file)) is not None:
            file = c
            avvisi.append(f"Il documento {file.name} esisteva già: non è stato sovrascritto")
        else:
            try:
                file.write_bytes(contenuto)
            except OSError as e:
                avvisi.append(f"Documento {file.name} non scritto: {e.strerror or e}")
                continue
        scritti.append(file)
    return scritti, avvisi
