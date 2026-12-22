"""Formato degli elenchi dell'assistente specialistico (pacchetto/specialistica/*.yaml): lettura e
controllo. Il formato è quello del contratto comune (progettazione/aura_specialistica.md):

    specialistica/argomenti.yaml     versione e argomenti (codice, nome, ordine, descrizione)
    specialistica/<codice>.yaml      elenco nazionale di un argomento (norme statali e UE, norme
                                     tecniche, documenti): norme, documenti, fonti_aggiornamento
    specialistica/regioni.yaml       regioni e province autonome (codice, nome, fonti, elenchi)
    specialistica/regioni/<regione>/<codice>.yaml
                                     elenco regionale di un argomento (11/12/2026): stesso formato
                                     con in più `regione:`; le norme regionali (leggi, regolamenti,
                                     DGR, delibere dell'Assemblea, determinazioni, piani...) stanno
                                     solo qui

Bandi (documenti con `tipo: bando`): `scadenza` (aaaa-mm-gg, null se a sportello senza data),
`apertura`, `destinatari` (enti_pubblici, imprese...), `stato_bando` (aperto | chiuso | in_arrivo),
`programma`, `dotazione`; l'assistente usa solo i bandi aperti o in arrivo per gli enti pubblici con
la scadenza non passata.

Errori (l'elenco non si importa): YAML non valido, campi o valori non ammessi, chiavi ripetute,
URN o CELEX non validi, documenti senza URL, file di un argomento che non c'è in argomenti.yaml.
Avvisi (l'elenco si importa lo stesso): campi sconosciuti, norme di Normattiva senza URN, norme
abrogate senza `sostituito_da`, argomenti senza elenco, norme regionali negli elenchi nazionali,
elenchi di una regione con `elenchi: false`, bandi senza destinatari.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from common.fonti_esterne.eurlex import valida_celex
from common.normattiva import Urn

CARTELLA = "specialistica"
FILE_ARGOMENTI = f"{CARTELLA}/argomenti.yaml"
FILE_REGIONI = f"{CARTELLA}/regioni.yaml"
CARTELLA_REGIONI = f"{CARTELLA}/regioni"

TIPI_NORMA = (
    "legge", "decreto_legge", "decreto_legislativo", "dpr", "dpcm", "dm", "di", "regio_decreto", "regolamento_ue",
    "direttiva_ue", "decisione_ue", "legge_regionale", "regolamento_regionale", "dgr", "circolare",
    "linee_guida", "norma_tecnica", "delibera_assemblea_legislativa", "determinazione_regionale",
    "piano_regionale",
)  # fmt: skip
# norme che stanno solo negli elenchi regionali (specialistica/regioni/<regione>/<codice>.yaml)
TIPI_REGIONALI = (
    "legge_regionale", "regolamento_regionale", "dgr", "delibera_assemblea_legislativa",
    "determinazione_regionale", "piano_regionale",
)  # fmt: skip
TIPI_UE = ("regolamento_ue", "direttiva_ue", "decisione_ue")
TIPI_DOCUMENTO = (
    "sentenza_corte_conti", "parere_mit", "regola_tecnica_gse", "sentenza_cassazione",
    "sentenza_consiglio_stato", "parere_anac", "circolare_vvf", "prassi", "bando",
)  # fmt: skip
FONTI = ("normattiva", "eurlex", "regione_er", "gu", "vvf", "mase", "mit", "gse", "uni", "cei", "altra",
         "burert", "demetra", "arpae", "fesr_er")  # fmt: skip
STATI = ("vigente", "abrogato", "da_verificare")
RACCOGLITORI = ("corte_conti", "mit_pareri", "gse_regole_tecniche", "cassazione_ambiente",
                "burert", "demetra", "fesr_er_bandi", "arpae_normativa", "vvf_prevenzione", "portali",
                "eurlex_novita")  # fmt: skip
# ambito delle fonti: nazionale (Stato, norme tecniche, documenti), ue, regionale
AMBITI = ("nazionale", "ue", "regionale")
# bandi
BANDO = "bando"
STATI_BANDO = ("aperto", "chiuso", "in_arrivo")
ENTI_PUBBLICI = "enti_pubblici"
DESTINATARI = ("enti_pubblici", "imprese", "cittadini", "terzo_settore", "universita_ricerca", "scuole",
               "professionisti", "altri")  # fmt: skip

CHIAVE = re.compile(r"^[a-z0-9]+(?:[._-][a-z0-9]+)*$")
CODICE = re.compile(r"^[a-z][a-z_]*$")
DATA = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
GIORNO = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class SpecialisticaNonValida(ValueError):
    def __init__(self, errori: list[str]):
        self.errori = errori
        super().__init__("Elenchi dell'assistente specialistico non validi:\n- " + "\n- ".join(errori))


def _testo(v: Any) -> Any:
    """YAML legge 2025-03-01 come data e 2026.12 come numero: si riportano a testo."""
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    return v


def _url(v: str | None) -> str | None:
    if v is None:
        return None
    v = v.strip()
    if not v:
        return None
    if not re.match(r"^https?://\S+$", v):
        raise ValueError(f"indirizzo non valido: {v}")
    return v


class _Voce(BaseModel):
    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)

    chiave: str = Field(min_length=2, max_length=120)
    estremi: str = Field(min_length=3, max_length=500)
    titolo: str | None = None
    stato: Literal["vigente", "abrogato", "da_verificare"] = "vigente"
    etichette: list[str] = []

    @field_validator("chiave")
    @classmethod
    def _chiave(cls, v: str) -> str:
        if not CHIAVE.match(v):
            raise ValueError(f"chiave «{v}» non valida: minuscole, cifre e trattini")
        return v

    @field_validator("etichette", mode="before")
    @classmethod
    def _etichette(cls, v: Any) -> Any:
        return [] if v is None else [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else v

    def impronta(self) -> str:
        """Impronta della voce come nel pacchetto (cambia se cambia un qualunque campo)."""
        dati = self.model_dump(mode="json")
        return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class NormaIn(_Voce):
    tipo: Literal[TIPI_NORMA]  # type: ignore[valid-type]
    breve: str | None = Field(None, max_length=300)
    urn: str | None = None
    celex: str | None = None
    url: str | None = None
    fonte: Literal[FONTI] = "normattiva"  # type: ignore[valid-type]
    sostituito_da: str | None = Field(None, max_length=300)
    tecnodb: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("urn")
    @classmethod
    def _urn(cls, v: str | None) -> str | None:
        if not v:
            return None
        try:
            Urn.parse(v)
        except ValueError as e:
            raise ValueError(f"URN non valida: {v} ({e})") from e
        # si conserva com'è scritta (anche la forma NIR dei decreti ministeriali, es.
        # urn:nir:ministero.interno:decreto:2015-08-03): Urn.parse la riporta alla forma di Normattiva
        return v.strip()

    @field_validator("celex")
    @classmethod
    def _celex(cls, v: str | None) -> str | None:
        return valida_celex(v) if v else None

    @field_validator("url")
    @classmethod
    def _url(cls, v: str | None) -> str | None:
        return _url(v)

    @field_validator("tecnodb", mode="before")
    @classmethod
    def _tecnodb(cls, v: Any) -> Any:
        return [] if v is None else v


def _giorno(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.date().isoformat()
    v = _testo(v)
    if v in (None, ""):
        return None
    if not isinstance(v, str) or not GIORNO.match(v.strip()):
        raise ValueError(f"data non valida: {v} (aaaa-mm-gg)")
    try:
        return date.fromisoformat(v.strip()).isoformat()
    except ValueError as e:
        raise ValueError(f"data inesistente: {v}") from e


class DocumentoIn(_Voce):
    tipo: Literal[TIPI_DOCUMENTO]  # type: ignore[valid-type]
    data: str | None = None
    url: str
    # bandi (tipo: bando); ignorati per gli altri documenti
    scadenza: str | None = None
    apertura: str | None = None
    destinatari: list[str] = []
    stato_bando: Literal[STATI_BANDO] | None = None  # type: ignore[valid-type]
    programma: str | None = Field(None, max_length=200)
    dotazione: str | None = Field(None, max_length=500)

    @field_validator("scadenza", "apertura", mode="before")
    @classmethod
    def _giorni(cls, v: Any) -> Any:
        return _giorno(v)

    @field_validator("destinatari", mode="before")
    @classmethod
    def _destinatari(cls, v: Any) -> Any:
        if v is None:
            return []
        if isinstance(v, str):
            v = [v]
        return [str(x).strip().lower().replace(" ", "_") for x in v if str(x).strip()] if isinstance(v, list) else v

    @model_validator(mode="after")
    def _bando(self):
        if self.tipo == BANDO:
            if self.stato_bando is None:
                self.stato_bando = "aperto"
        else:
            if self.scadenza or self.apertura or self.destinatari or self.stato_bando or self.programma or self.dotazione:
                raise ValueError("scadenza, apertura, destinatari, stato_bando, programma e dotazione valgono solo per "
                                 "i bandi (tipo: bando)")
        if self.scadenza and self.apertura and self.apertura > self.scadenza:
            raise ValueError(f"apertura ({self.apertura}) successiva alla scadenza ({self.scadenza})")
        return self

    @field_validator("data", mode="before")
    @classmethod
    def _data(cls, v: Any) -> Any:
        v = _testo(v)
        if v in (None, ""):
            return None
        if not isinstance(v, str) or not DATA.match(v.strip()):
            raise ValueError(f"data non valida: {v} (aaaa, aaaa-mm o aaaa-mm-gg)")
        return v.strip()

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        u = _url(v)
        if not u:
            raise ValueError("l'indirizzo (url) dei documenti è obbligatorio")
        return u


class FonteAggiornamentoIn(BaseModel):
    model_config = ConfigDict(extra="allow")

    raccoglitore: Literal[RACCOGLITORI]  # type: ignore[valid-type]
    parole_chiave: list[str] = []
    # pagine da sorvegliare (es. le pagine di normativa di Arpae), per i raccoglitori che le leggono
    pagine: list[str] = []
    # la prima lettura delle pagine fa solo da riferimento: entrano gli atti che compaiono dopo. Per le pagine
    # già censite quando si è fatto l'elenco (22/12/2026)
    solo_novita: bool = False

    @field_validator("parole_chiave", mode="before")
    @classmethod
    def _parole(cls, v: Any) -> Any:
        return [] if v is None else [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else v

    @field_validator("pagine", mode="before")
    @classmethod
    def _pagine(cls, v: Any) -> Any:
        if v is None:
            return []
        return [_url(str(x)) for x in v if str(x).strip()] if isinstance(v, list) else v


class ElencoArgomento(BaseModel):
    """Il file specialistica/<codice>.yaml (nazionale) o specialistica/regioni/<regione>/<codice>.yaml
    (regionale, con `regione`)."""

    model_config = ConfigDict(extra="allow")

    argomento: str
    regione: str | None = None
    versione: str = Field(min_length=1, max_length=50)
    norme: list[NormaIn] = []
    documenti: list[DocumentoIn] = []
    fonti_aggiornamento: list[FonteAggiornamentoIn] = []

    @field_validator("versione", mode="before")
    @classmethod
    def _versione(cls, v: Any) -> Any:
        return _testo(v)

    @field_validator("norme", "documenti", "fonti_aggiornamento", mode="before")
    @classmethod
    def _vuoto(cls, v: Any) -> Any:
        return [] if v is None else v

    @model_validator(mode="after")
    def _chiavi_uniche(self):
        chiavi = [v.chiave for v in [*self.norme, *self.documenti]]
        ripetute = sorted({c for c in chiavi if chiavi.count(c) > 1})
        if ripetute:
            raise ValueError(f"chiavi usate più volte: {', '.join(ripetute)}")
        return self


class SottoargomentoDef(BaseModel):
    """Parte di un argomento (sottoargomenti.py): le fonti si riconoscono dalle `parole`."""

    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)

    codice: str = Field(min_length=2, max_length=40)
    nome: str = Field(min_length=2, max_length=100)
    parole: list[str] = Field(min_length=1, max_length=100)
    # chiavi delle norme di base dell'argomento, usate anche se le parole non le trovano
    sempre: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("codice")
    @classmethod
    def _codice(cls, v: str) -> str:
        if not CODICE.match(v):
            raise ValueError(f"codice «{v}» non valido: minuscole e trattini bassi")
        return v


class ArgomentoDef(BaseModel):
    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)

    codice: str = Field(min_length=2, max_length=40)
    nome: str = Field(min_length=2, max_length=100)
    ordine: int = 0
    descrizione: str | None = None
    # i pacchetti senza sottoargomenti restano validi: nell'Assistente il menu non c'è
    sottoargomenti: list[SottoargomentoDef] = Field(default_factory=list, max_length=40)

    @field_validator("codice")
    @classmethod
    def _codice(cls, v: str) -> str:
        if not CODICE.match(v):
            raise ValueError(f"codice «{v}» non valido: minuscole e trattini bassi")
        return v

    @field_validator("sottoargomenti")
    @classmethod
    def _senza_doppioni(cls, v: list[SottoargomentoDef]) -> list[SottoargomentoDef]:
        codici = [s.codice for s in v]
        if len(codici) != len(set(codici)):
            raise ValueError("sottoargomenti con lo stesso codice")
        return v


class FonteRegioneDef(BaseModel):
    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)

    nome: str = Field(min_length=2, max_length=200)
    url: str
    raccoglitore: str | None = None  # raccoglitore notturno che legge la fonte (se c'è)

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        u = _url(v)
        if not u:
            raise ValueError("l'indirizzo (url) della fonte è obbligatorio")
        return u


class RegioneDef(BaseModel):
    model_config = ConfigDict(extra="allow", str_strip_whitespace=True)

    codice: str = Field(min_length=2, max_length=40)
    nome: str = Field(min_length=2, max_length=100)
    ordine: int = 0
    elenchi: bool = False  # esistono gli elenchi regionali degli argomenti
    fonti: list[FonteRegioneDef] = []

    @field_validator("codice")
    @classmethod
    def _codice(cls, v: str) -> str:
        if not CODICE.match(v):
            raise ValueError(f"codice «{v}» non valido: minuscole e trattini bassi")
        return v

    @field_validator("fonti", mode="before")
    @classmethod
    def _fonti(cls, v: Any) -> Any:
        return [] if v is None else v


class FileRegioni(BaseModel):
    """Il file specialistica/regioni.yaml."""

    model_config = ConfigDict(extra="allow")

    versione: str = Field(min_length=1, max_length=50)
    regioni: list[RegioneDef] = Field(min_length=1)

    @field_validator("versione", mode="before")
    @classmethod
    def _versione(cls, v: Any) -> Any:
        return _testo(v)

    @model_validator(mode="after")
    def _codici_unici(self):
        codici = [r.codice for r in self.regioni]
        ripetuti = sorted({c for c in codici if codici.count(c) > 1})
        if ripetuti:
            raise ValueError(f"regioni ripetute: {', '.join(ripetuti)}")
        return self

    def impronta(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
                              .encode()).hexdigest()  # fmt: skip


class FileArgomenti(BaseModel):
    model_config = ConfigDict(extra="allow")

    versione: str = Field(min_length=1, max_length=50)
    argomenti: list[ArgomentoDef] = Field(min_length=1)

    @field_validator("versione", mode="before")
    @classmethod
    def _versione(cls, v: Any) -> Any:
        return _testo(v)

    @model_validator(mode="after")
    def _codici_unici(self):
        codici = [a.codice for a in self.argomenti]
        ripetuti = sorted({c for c in codici if codici.count(c) > 1})
        if ripetuti:
            raise ValueError(f"argomenti ripetuti: {', '.join(ripetuti)}")
        return self


@dataclass
class PacchettoSpecialistica:
    versione: str
    argomenti: list[ArgomentoDef]
    elenchi: dict[str, ElencoArgomento]  # codice -> elenco nazionale (anche vuoto)
    avvisi: list[str] = field(default_factory=list)
    regioni: FileRegioni | None = None  # specialistica/regioni.yaml, se c'è
    # (regione, codice dell'argomento) -> elenco regionale
    regionali: dict[tuple[str, str], ElencoArgomento] = field(default_factory=dict)

    def impronta_regionale(self, regione: str, codice: str) -> str:
        dati = self.regionali[(regione, codice)].model_dump(mode="json")
        return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def regione(self, codice: str) -> RegioneDef | None:
        return next((r for r in self.regioni.regioni if r.codice == codice), None) if self.regioni else None

    def impronta(self, codice: str) -> str:
        """Impronta dell'argomento: dati dell'argomento ed elenco."""
        a = next(x for x in self.argomenti if x.codice == codice)
        dati = {"argomento": a.model_dump(mode="json"), "elenco": self.elenchi[codice].model_dump(mode="json")}
        return hashlib.sha256(json.dumps(dati, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def argomento(self, codice: str) -> ArgomentoDef:
        return next(x for x in self.argomenti if x.codice == codice)

    def conteggi(self) -> dict[str, dict[str, int]]:
        return {c: {"norme": len(e.norme), "documenti": len(e.documenti)} for c, e in self.elenchi.items()}

    def conteggi_regionali(self) -> dict[str, dict[str, int]]:
        return {f"{r}/{c}": {"norme": len(e.norme), "documenti": len(e.documenti)}
                for (r, c), e in sorted(self.regionali.items())}  # fmt: skip


def _messaggio(e: ValidationError) -> str:
    righe = []
    for err in e.errors():
        dove = ".".join(str(x) for x in err.get("loc", ()))
        righe.append(f"{dove}: {err.get('msg')}" if dove else str(err.get("msg")))
    return "; ".join(righe[:10]) + (f" (e altri {len(righe) - 10})" if len(righe) > 10 else "")


def _yaml(percorso: str, testo: str) -> Any:
    try:
        return yaml.safe_load(testo) or {}
    except yaml.YAMLError as e:
        raise SpecialisticaNonValida([f"{percorso}: YAML non valido ({e})"]) from e


def file_specialistica(percorso: str) -> bool:
    """File degli elenchi: specialistica/*.yaml e specialistica/regioni/<regione>/*.yaml."""
    p = PurePosixPath(percorso)
    if p.suffix != ".yaml":
        return False
    return str(p.parent) == CARTELLA or (str(p.parent.parent) == CARTELLA_REGIONI and bool(CODICE.match(p.parent.name)))


def file_regionale(percorso: str) -> bool:
    return file_specialistica(percorso) and str(PurePosixPath(percorso).parent.parent) == CARTELLA_REGIONI


def _avvisi_elenco(percorso: str, elenco: ElencoArgomento) -> list[str]:
    avvisi = []
    regionale = elenco.regione is not None
    for n in elenco.norme:
        if not regionale and n.tipo in TIPI_REGIONALI:
            avvisi.append(f"{percorso}: {n.chiave} è una norma regionale ({n.tipo}): va spostata in "
                          f"{CARTELLA_REGIONI}/<regione>/{elenco.argomento}.yaml")  # fmt: skip
        if regionale and (n.tipo in TIPI_UE or n.fonte in ("normattiva", "eurlex")) and n.tipo not in TIPI_REGIONALI:
            avvisi.append(f"{percorso}: {n.chiave} è una norma statale o UE ({n.tipo}): sta negli elenchi nazionali")
    for d in elenco.documenti:
        if d.tipo == BANDO and not d.destinatari:
            avvisi.append(f"{percorso}: il bando {d.chiave} non indica i destinatari: l'assistente non lo usa "
                          f"(servono {ENTI_PUBBLICI} tra i destinatari)")  # fmt: skip
    for n in elenco.norme:
        if n.fonte == "normattiva" and not n.urn:
            avvisi.append(f"{percorso}: {n.chiave} è di Normattiva ma non ha l'URN: il testo non si scarica")
        if n.urn and not Urn.parse(n.urn).numero:
            avvisi.append(f"{percorso}: {n.chiave} ha una URN senza numero: Normattiva pubblica di norma solo gli "
                          "atti numerati, se il testo non si trova indicare anche l'indirizzo (url)")  # fmt: skip
        if n.fonte == "eurlex" and not n.celex:
            avvisi.append(f"{percorso}: {n.chiave} è di EUR-Lex ma non ha il CELEX: il testo non si scarica")
        if n.stato == "abrogato" and not n.sostituito_da:
            avvisi.append(f"{percorso}: {n.chiave} è abrogata ma non indica la norma che la sostituisce")
    for v in [*elenco.norme, *elenco.documenti, elenco]:
        extra = sorted((v.model_extra or {}).keys())
        if extra:
            nome = getattr(v, "chiave", "elenco")
            avvisi.append(f"{percorso}: {nome}: campi non previsti, ignorati ({', '.join(extra)})")
    return avvisi


def _elenco(percorso: str, testo: str, errori: list[str]) -> ElencoArgomento | None:
    try:
        return ElencoArgomento.model_validate(_yaml(percorso, testo))
    except SpecialisticaNonValida as e:
        errori += e.errori
    except ValidationError as e:
        errori.append(f"{percorso}: {_messaggio(e)}")
    return None


def leggi(file: dict[str, str]) -> PacchettoSpecialistica | None:
    """Gli elenchi dai file di un pacchetto ({percorso: testo}); None se il pacchetto non ha la
    cartella specialistica/. Solleva SpecialisticaNonValida con l'elenco degli errori."""
    percorsi = sorted(p for p in file if file_specialistica(p))
    if not percorsi:
        return None
    if FILE_ARGOMENTI not in file:
        raise SpecialisticaNonValida([f"manca {FILE_ARGOMENTI}"])
    errori: list[str] = []
    try:
        argomenti = FileArgomenti.model_validate(_yaml(FILE_ARGOMENTI, file[FILE_ARGOMENTI]))
    except ValidationError as e:
        raise SpecialisticaNonValida([f"{FILE_ARGOMENTI}: {_messaggio(e)}"]) from e
    regioni: FileRegioni | None = None
    if FILE_REGIONI in file:
        try:
            regioni = FileRegioni.model_validate(_yaml(FILE_REGIONI, file[FILE_REGIONI]))
        except ValidationError as e:
            errori.append(f"{FILE_REGIONI}: {_messaggio(e)}")
        except SpecialisticaNonValida as e:
            errori += e.errori
    codici = {a.codice for a in argomenti.argomenti}
    elenchi: dict[str, ElencoArgomento] = {}
    regionali: dict[tuple[str, str], ElencoArgomento] = {}
    avvisi: list[str] = []
    for percorso in percorsi:
        if percorso in (FILE_ARGOMENTI, FILE_REGIONI):
            continue
        p = PurePosixPath(percorso)
        codice = p.stem
        regione = p.parent.name if file_regionale(percorso) else None
        elenco = _elenco(percorso, file[percorso], errori)
        if elenco is None:
            continue
        if elenco.argomento != codice:
            errori.append(f"{percorso}: argomento «{elenco.argomento}» diverso dal nome del file")
            continue
        if codice not in codici:
            errori.append(f"{percorso}: argomento «{codice}» non presente in {FILE_ARGOMENTI}")
            continue
        if regione is None:
            if elenco.regione is not None:
                errori.append(f"{percorso}: un elenco nazionale non indica la regione (gli elenchi regionali stanno "
                              f"in {CARTELLA_REGIONI}/<regione>/)")  # fmt: skip
                continue
            avvisi += _avvisi_elenco(percorso, elenco)
            elenchi[codice] = elenco
            continue
        if elenco.regione != regione:
            errori.append(f"{percorso}: regione «{elenco.regione}» diversa dalla cartella «{regione}»")
            continue
        if regioni is None:
            errori.append(f"{percorso}: manca {FILE_REGIONI} con l'elenco delle regioni")
            continue
        definita = next((r for r in regioni.regioni if r.codice == regione), None)
        if definita is None:
            errori.append(f"{percorso}: regione «{regione}» non presente in {FILE_REGIONI}")
            continue
        if not definita.elenchi:
            avvisi.append(f"{percorso}: la regione {definita.nome} ha «elenchi: false» in {FILE_REGIONI}: "
                          "l'elenco si importa ma conviene correggere il flag")  # fmt: skip
        avvisi += _avvisi_elenco(percorso, elenco)
        regionali[(regione, codice)] = elenco
    if errori:
        raise SpecialisticaNonValida(errori)
    for a in argomenti.argomenti:
        if a.codice not in elenchi:
            avvisi.append(f"{CARTELLA}/{a.codice}.yaml mancante: l'argomento {a.nome} non ha ancora fonti")
            elenchi[a.codice] = ElencoArgomento(argomento=a.codice, versione=argomenti.versione)
    if regioni is not None:
        for r in regioni.regioni:
            if r.elenchi and not any(reg == r.codice for reg, _ in regionali):
                avvisi.append(f"{FILE_REGIONI}: la regione {r.nome} ha «elenchi: true» ma non ci sono file in "
                              f"{CARTELLA_REGIONI}/{r.codice}/")  # fmt: skip
    return PacchettoSpecialistica(argomenti.versione, sorted(argomenti.argomenti, key=lambda a: a.ordine), elenchi,
                                  avvisi, regioni, regionali)  # fmt: skip
