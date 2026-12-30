"""Serie di tavole (25/12/2026, progettazione/aura_bim_2.md): validazione del foglio e del cartiglio, valori che il cartiglio
compila da solo, indici delle revisioni, nomi dei file, posti nell'archivio. Il contratto del foglio è bim/src/web/dati/foglio.ts.

    <bim>/_tavole/revisioni/<tavola_id>/<ordine>_<uuid>.pdf     i PDF delle revisioni emesse: non si toccano più
    <bim>/_tavole/stampe/<stampa_id>/{<tavola_id>.pdf, file/…}  stampe: si tolgono da sole dopo GIORNI_STAMPE giorni

Le funzioni sui file sono sincrone: dall'API vanno chiamate con asyncio.to_thread."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import os
import re
import shutil
import unicodedata
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Any, BinaryIO, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator, model_validator

from common.bim import archivio as A

FORMATI = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}
MAX_FOGLIO = 8 * 1024 * 1024  # JSON
MAX_IMMAGINE = 2 * 1024 * 1024
MAX_IMMAGINI = 6 * 1024 * 1024
MAX_FINESTRE, MAX_ANNOTAZIONI, MAX_PUNTI = 60, 2000, 20_000
MAX_PDF = 200 * 1024 * 1024  # una tavola
MAX_MINIATURA = 400 * 1024
GIORNI_STAMPE = 7
RADICE, REVISIONI, STAMPE = "_tavole", "_tavole/revisioni", "_tavole/stampe"
_ID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")


class TavolaNonValida(ValueError):
    pass


# --- foglio e cartiglio -----------------------------------------------------------------------------------------

_HTML = re.compile(r"</?[a-zA-Z][^<>]*>|<!--|&#\w+;")
_CONTROLLO = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff]")


def _pulito(v: str) -> str:
    if _CONTROLLO.search(v):
        raise ValueError("ci sono caratteri di controllo")
    if _HTML.search(v):
        raise ValueError("non si può scrivere HTML")
    return v


def immagine(dati: str, massimo: int = MAX_IMMAGINE) -> tuple[str, bytes]:
    """(tipo, byte) di un'immagine «data:»: solo PNG e JPEG veri."""
    m = re.fullmatch(r"data:image/(png|jpeg);base64,([A-Za-z0-9+/=]+)", dati)
    if not m:
        raise ValueError("immagine non valida: servono PNG o JPEG")
    if len(m[2]) > massimo * 4 // 3 + 4:
        raise ValueError(f"immagine troppo grande: al massimo {massimo // 1024} kB")
    try:
        grezzi = base64.b64decode(m[2], validate=True)
    except binascii.Error as e:
        raise ValueError("immagine non valida") from e
    if not grezzi.startswith(b"\x89PNG\r\n\x1a\n" if m[1] == "png" else b"\xff\xd8\xff"):
        raise ValueError("l'immagine non è del tipo dichiarato")
    return m[1], grezzi


def _imm(v: str) -> str:
    immagine(v)
    return v


Mm = Annotated[float, Field(ge=-20_000, le=20_000, allow_inf_nan=False)]
Lato = Annotated[float, Field(gt=0, le=20_000, allow_inf_nan=False)]
Metri = Annotated[float, Field(ge=-1e8, le=1e8, allow_inf_nan=False)]
Gradi = Annotated[float, Field(ge=-3600, le=3600, allow_inf_nan=False)]
AltoTesto = Annotated[float, Field(ge=0.5, le=300, allow_inf_nan=False)]
Spessore = Annotated[float, Field(ge=0, le=10, allow_inf_nan=False)]
Colore = Annotated[str, StringConstraints(pattern=r"^#[0-9a-fA-F]{6}$")]
Chiave = Annotated[str, StringConstraints(min_length=1, max_length=100)]
Vec2 = tuple[Metri, Metri]
Vec3 = tuple[Metri, Metri, Metri]


class _Dato(BaseModel):
    """I campi in più (l'editor può aggiungerne di facoltativi) si tengono solo se sono valori semplici o elenchi di testi."""

    model_config = ConfigDict(extra="allow", strict=False)

    @model_validator(mode="after")
    def _altri(self):
        extra = self.model_extra or {}
        if len(extra) > 12:
            raise ValueError("troppi campi non previsti")
        for k, v in extra.items():
            voci = v if isinstance(v, list) else [v]
            if len(k) > 60 or len(voci) > 2000 or not all(x is None or isinstance(x, bool | int | float | str) for x in voci):
                raise ValueError(f"campo non previsto: {k[:60]}")
            for x in voci:
                if isinstance(x, float) and not math.isfinite(x):
                    raise ValueError(f"{k[:60]}: numero non finito")
                if isinstance(x, str):
                    if len(x) > 1000:
                        raise ValueError(f"{k[:60]}: testo troppo lungo")
                    _pulito(x)
        for k in type(self).model_fields:
            v = getattr(self, k)
            if isinstance(v, str) and k != "dati":
                _pulito(v)
        return self


class Margini(_Dato):
    sinistra: Annotated[float, Field(ge=0, le=500)]
    destra: Annotated[float, Field(ge=0, le=500)]
    alto: Annotated[float, Field(ge=0, le=500)]
    basso: Annotated[float, Field(ge=0, le=500)]


class Carta(_Dato):
    nome: Annotated[str, Field(min_length=1, max_length=40)]
    larga: Annotated[float, Field(ge=50, le=5000, allow_inf_nan=False)]  # oltre i 5 m i PDF non arrivano
    alta: Annotated[float, Field(ge=50, le=5000, allow_inf_nan=False)]
    margini: Margini

    @model_validator(mode="after")
    def _utile(self):
        m = self.margini
        if self.larga - m.sinistra - m.destra < 20 or self.alta - m.alto - m.basso < 20:
            raise ValueError("i margini non lasciano spazio al disegno")
        return self


class Pianta(_Dato):
    tipo: Literal["pianta"]
    piano: Annotated[str, Field(max_length=255)]
    quota: Metri
    taglio: Metri
    profondita: Metri


class Prospetto(_Dato):
    tipo: Literal["prospetto"]
    lato: Literal["fronte", "retro", "sinistra", "destra"]


class Sezione(_Dato):
    tipo: Literal["sezione"]
    nome: Annotated[str, Field(max_length=255)]
    da: Vec3
    a: Vec3
    profondita: Metri
    altezza: Vec2 | None = None


class PianoTaglio(_Dato):
    nome: Annotated[str, Field(max_length=255)]
    normale: Vec3
    punto: Vec3
    attiva: bool


class Assonometria(_Dato):
    tipo: Literal["assonometria"]
    direzione: Vec3
    sezioni: Annotated[list[PianoTaglio], Field(max_length=20)] = []


class Vuota(_Dato):
    tipo: Literal["vuota"]


class Quota(_Dato):
    id: Chiave
    a: Vec2
    b: Vec2
    distanza: Metri
    testo: Annotated[str, Field(max_length=200)] | None = None


class Finestra(_Dato):
    id: Chiave
    soggetto: Annotated[Pianta | Prospetto | Sezione | Assonometria | Vuota, Field(discriminator="tipo")]
    versioni: Annotated[list[Annotated[str, StringConstraints(pattern=_ID.pattern)]], Field(max_length=20)]
    x: Mm
    y: Mm
    larga: Lato
    alta: Lato
    scala: Annotated[float, Field(gt=0, le=1e6, allow_inf_nan=False)]
    ruota: Gradi = 0
    centro: Vec2 | None = None
    titolo: Annotated[str, Field(max_length=255)] = ""
    mostra_titolo: bool = True
    cornice: bool = False
    bloccata: bool = False
    nascoste: bool = False
    classi_spente: Annotated[list[Annotated[str, Field(max_length=120)]], Field(max_length=2000)] = []
    lente: Annotated[str, Field(max_length=36)] | None = None
    quote: Annotated[list[Quota], Field(max_length=500)] = []


class _Segno(_Dato):
    id: Chiave


class Testo(_Segno):
    tipo: Literal["testo"]
    x: Mm
    y: Mm
    testo: Annotated[str, Field(max_length=5000)]
    alto: AltoTesto
    grassetto: bool = False
    ruota: Gradi | None = None
    larga: Lato | None = None


class Linea(_Segno):
    tipo: Literal["linea", "freccia"]
    punti: Annotated[list[tuple[Mm, Mm]], Field(min_length=2, max_length=2000)]


class Rettangolo(_Segno):
    tipo: Literal["rettangolo", "nuvola"]
    x: Mm
    y: Mm
    larga: Lato
    alta: Lato
    revisione: Annotated[str, Field(max_length=10)] | None = None


class Nord(_Segno):
    tipo: Literal["nord"]
    x: Mm
    y: Mm
    angolo: Gradi
    alto: AltoTesto


class ScalaGrafica(_Segno):
    tipo: Literal["scala_grafica"]
    x: Mm
    y: Mm
    finestra: Chiave


class Legenda(_Segno):
    tipo: Literal["legenda"]
    x: Mm
    y: Mm
    larga: Lato
    lente: Chiave


class Immagine(_Segno):
    tipo: Literal["immagine"]
    x: Mm
    y: Mm
    larga: Lato
    alta: Lato
    dati: str
    _dati = field_validator("dati")(_imm)


class Appuntata(_Segno):
    tipo: Literal["segnalazione"]
    x: Mm
    y: Mm
    segnalazione: Chiave
    numero: int


Annotazione = Annotated[Testo | Linea | Rettangolo | Nord | ScalaGrafica | Legenda | Immagine | Appuntata, Field(discriminator="tipo")]


class Penna(_Dato):
    spessore: Spessore
    colore: Colore
    tratteggio: Annotated[list[Annotated[float, Field(ge=0, le=200)]], Field(max_length=12)] | None = None


class Penne(_Dato):
    sezione: Penna
    proiezione: Penna
    nascoste: Penna
    quote: Penna
    testi: Penna
    segni: Penna
    squadratura: Penna


class Foglio(_Dato):
    formato: Literal[1]
    carta: Carta
    cartiglio: Annotated[str, Field(max_length=36)] | None = None
    campi: dict[Annotated[str, Field(max_length=60)], Annotated[str, Field(max_length=1000)]] = {}
    finestre: Annotated[list[Finestra], Field(max_length=MAX_FINESTRE)] = []
    annotazioni: Annotated[list[Annotazione], Field(max_length=MAX_ANNOTAZIONI)] = []
    penne: Penne
    colori: Literal["bn", "grigi", "colori"] | None = None

    @model_validator(mode="after")
    def _insieme(self):
        if len(self.campi) > 60:
            raise ValueError("troppi campi del cartiglio")
        for v in self.campi.values():
            _pulito(v)
        ids = [x.id for x in [*self.finestre, *self.annotazioni]]
        if len(ids) != len(set(ids)):
            raise ValueError("due elementi del foglio hanno lo stesso id")
        if sum(len(a.punti) for a in self.annotazioni if isinstance(a, Linea)) > MAX_PUNTI:
            raise ValueError("troppi punti nelle linee")
        if sum(len(a.dati) for a in self.annotazioni if isinstance(a, Immagine)) > MAX_IMMAGINI * 4 // 3:
            raise ValueError(f"le immagini del foglio superano {MAX_IMMAGINI // 1024 // 1024} MB in tutto")
        return self


class LineaCartiglio(_Dato):
    da: tuple[Mm, Mm]
    a: tuple[Mm, Mm]
    spessore: Spessore


class TestoCartiglio(_Dato):
    x: Mm
    y: Mm
    testo: Annotated[str, Field(max_length=500)]
    alto: AltoTesto
    grassetto: bool = False


class CampoCartiglio(_Dato):
    chiave: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{1,60}$")]
    etichetta: Annotated[str, Field(max_length=100)] = ""
    x: Mm
    y: Mm
    larga: Lato
    alto: AltoTesto
    grassetto: bool = False
    righe: Annotated[int, Field(ge=1, le=10)] | None = None


class LogoCartiglio(_Dato):
    x: Mm
    y: Mm
    larga: Lato
    alta: Lato
    dati: str
    _dati = field_validator("dati")(_imm)


class RevisioniCartiglio(_Dato):
    x: Mm
    y: Mm
    larga: Lato
    riga: Annotated[float, Field(ge=2, le=50)]
    righe: Annotated[int, Field(ge=1, le=30)]


class Cartiglio(_Dato):
    larga: Annotated[float, Field(ge=10, le=2000)]
    alta: Annotated[float, Field(ge=5, le=2000)]
    linee: Annotated[list[LineaCartiglio], Field(max_length=300)] = []
    testi: Annotated[list[TestoCartiglio], Field(max_length=200)] = []
    campi: Annotated[list[CampoCartiglio], Field(max_length=100)] = []
    logo: LogoCartiglio | None = None
    revisioni: RevisioniCartiglio | None = None


def _controlla(schema: type[BaseModel], dati: Any, cosa: str) -> dict[str, Any]:
    if not isinstance(dati, dict):
        raise TavolaNonValida(f"{cosa}: serve un oggetto JSON")
    try:
        return schema.model_validate(dati).model_dump(mode="json", exclude_none=False)
    except ValidationError as e:
        righe = []
        for x in e.errors(include_url=False, include_context=False, include_input=False)[:5]:
            righe.append(f"{'.'.join(map(str, x['loc'])) or cosa}: {x['msg'].removeprefix('Value error, ')}")
        raise TavolaNonValida(f"{cosa} non valido. " + "; ".join(righe)) from e


def controlla_foglio(dati: Any) -> dict[str, Any]:
    """Il foglio, controllato: misure finite, quantità, immagini, niente HTML. I campi facoltativi vuoti restano nulli."""
    fuori = _controlla(Foglio, dati, "Foglio")
    if len(json.dumps(fuori, ensure_ascii=False).encode()) > MAX_FOGLIO:
        raise TavolaNonValida(f"Foglio troppo grande: al massimo {MAX_FOGLIO // 1024 // 1024} MB, immagini comprese")
    # il TypeScript distingue «manca» da null solo per i facoltativi: qui si tolgono quelli
    for a in fuori["annotazioni"]:
        for k in ("ruota", "larga", "revisione"):
            if k in a and a[k] is None:
                del a[k]
    if fuori.get("colori") is None:
        fuori.pop("colori", None)
    for p in fuori["penne"].values():
        if isinstance(p, dict) and p.get("tratteggio") is None:
            p.pop("tratteggio", None)
    return fuori


def controlla_cartiglio(dati: Any) -> dict[str, Any]:
    return _controlla(Cartiglio, dati, "Cartiglio")


def controlla_miniatura(dati: str) -> str:
    try:
        if immagine(dati, MAX_MINIATURA)[0] != "png":
            raise ValueError("serve un PNG")
    except ValueError as e:
        raise TavolaNonValida(f"Miniatura: {e}") from e
    return dati


def cartiglio_aura() -> dict[str, Any]:
    return json.loads((Path(__file__).parent / "dati" / "cartiglio_aura.json").read_text("utf-8"))


def carta(nome: str, margine: float = 10) -> dict[str, Any]:
    larga, alta = FORMATI[nome]
    return {"nome": nome, "larga": larga, "alta": alta,
            "margini": {"sinistra": 20, "destra": margine, "alto": margine, "basso": margine}}  # fmt: skip


def foglio_vuoto(formato: str = "A3", cartiglio: str | None = None) -> dict[str, Any]:
    return {"formato": 1, "carta": carta(formato), "cartiglio": cartiglio, "campi": {}, "finestre": [], "annotazioni": [],
            "penne": {"sezione": {"spessore": 0.4, "colore": "#000000"}, "proiezione": {"spessore": 0.13, "colore": "#4a525c"},
                      "nascoste": {"spessore": 0.1, "colore": "#8c939b", "tratteggio": [1, 1]}, "quote": {"spessore": 0.13, "colore": "#1f4e79"},
                      "testi": {"spessore": 0.18, "colore": "#000000"}, "segni": {"spessore": 0.25, "colore": "#d03238"},
                      "squadratura": {"spessore": 0.5, "colore": "#000000"}}}  # fmt: skip


def testo_scala(scala: float) -> str:
    return "1:" + f"{scala:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def scale_foglio(foglio: dict[str, Any]) -> str:
    """Le scale delle finestre con un disegno, dalla più usata: «1:100», «1:100, 1:20», «varie»."""
    conti: dict[float, int] = {}
    for f in foglio.get("finestre") or []:
        if f["soggetto"]["tipo"] != "vuota":
            conti[f["scala"]] = conti.get(f["scala"], 0) + 1
    scale = [testo_scala(s) for s, _ in sorted(conti.items(), key=lambda x: (-x[1], x[0]))]
    return "varie" if len(scale) > 3 else ", ".join(scale)


def versioni_foglio(foglio: dict[str, Any]) -> list[str]:
    return list(dict.fromkeys(v for f in foglio.get("finestre") or [] for v in f.get("versioni") or []))


# --- numeri e indici --------------------------------------------------------------------------------------------


def numero_dopo(numero: str) -> str:
    """«A-101» → «A-102», «T09» → «T10», «Pianta» → «Pianta 2»."""
    m = re.fullmatch(r"(.*?)(\d+)(\D*)", numero, re.S)
    if not m:
        return f"{numero} 2"
    return f"{m[1]}{int(m[2]) + 1:0{len(m[2])}d}{m[3]}"


def numero_libero(numero: str, usati: Iterable[str]) -> str:
    presi = {u.casefold() for u in usati}
    while numero.casefold() in presi:
        numero = numero_dopo(numero)
    return numero


def indice_dopo(indice: str | None, modo: str = "numeri") -> str:
    """Indice della revisione successiva: 00, 01… 99, 100 oppure A, B… Z, AA."""
    if not indice:
        return "00" if modo == "numeri" else "A"
    if indice.isdigit():
        return f"{int(indice) + 1:0{max(2, len(indice))}d}"
    if re.fullmatch(r"[A-Z]+", indice):
        n = 0
        for c in indice:
            n = n * 26 + ord(c) - 64
        n, fuori = n + 1, ""
        while n:
            n, r = divmod(n - 1, 26)
            fuori = chr(65 + r) + fuori
        return fuori
    return numero_dopo(indice)[:10]


# --- valori del cartiglio ---------------------------------------------------------------------------------------


def data_it(d: Any) -> str:
    return f"{d:%d/%m/%Y}" if d else ""


def valori_cartiglio(*, ente: str, serie: Any, stato: str, tavola: Any, posizione: int, totale: int, sede: Any = None,
                     comune: str | None = None, contratto: Any = None, revisione: Any = None, oggi: Any = None) -> dict[str, str]:  # fmt: skip
    """I campi che si compilano da soli. Titolo, numero e quelli scritti a mano nella serie o nel foglio vengono dopo; scala e
    formato li mette il disegno, che li conosce anche mentre il foglio si modifica."""
    g = lambda o, k: str(getattr(o, k, None) or "") if o is not None else ""
    valori = {
        "ente": ente, "sede": " – ".join(x for x in (g(sede, "codice"), g(sede, "denominazione")) if x), "sede_codice": g(sede, "codice"),
        "sede_nome": g(sede, "denominazione"), "indirizzo": g(sede, "indirizzo"), "comune": comune or "",
        "contratto": g(contratto, "codice"), "oggetto": g(contratto, "titolo"), "cig": g(contratto, "cig"), "cup": g(contratto, "cup"),
        "serie": serie.titolo, "codice_serie": serie.codice or "", "disciplina": (serie.disciplina or "").replace("_", " ").capitalize(),
        "titolo": tavola.titolo, "numero": tavola.numero, "foglio_di": f"{posizione} di {totale}", "stato": stato,
        "revisione": revisione.indice if revisione else "", "data": data_it(revisione.data if revisione else oggi),
        "descrizione_revisione": revisione.descrizione if revisione else "",
    }  # fmt: skip
    return {**valori, **{k: str(v) for k, v in (serie.campi or {}).items() if str(v).strip()}}


# --- nomi dei file ----------------------------------------------------------------------------------------------

SEGNAPOSTO = ("numero", "titolo", "revisione", "serie", "codice_serie", "sede", "sede_codice", "formato", "scala", "data", "contratto",
              "cig", "posizione")  # fmt: skip
NOME_PREDEFINITO = "{numero}_{titolo}_rev{revisione}"
_RISERVATI = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", re.I)


def ripulisci(nome: str, massimo: int = 120) -> str:
    """Un nome di file che va bene ovunque: niente barre né caratteri vietati da Windows, spazi singoli, non troppo lungo."""
    nome = unicodedata.normalize("NFC", nome)
    nome = re.sub(r"\s*[/\\:|]\s*", "-", nome)
    nome = re.sub(r'[<>"?*\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\ufeff]', "", nome)
    nome = re.sub(r"\s+", " ", nome)
    nome = re.sub(r"_{2,}", "_", nome).strip(" ._-")[:massimo].rstrip(" ._-")
    return f"_{nome}" if _RISERVATI.match(nome) else nome or "tavola"


def controlla_modello_nome(modello: str) -> str:
    ignoti = [s for s in re.findall(r"\{([^{}]*)\}", modello) if s not in SEGNAPOSTO]
    if ignoti:
        raise TavolaNonValida(f"Segnaposto non conosciuto nel nome dei file: {{{ignoti[0]}}}. Si possono usare: "
                              + ", ".join(f"{{{s}}}" for s in SEGNAPOSTO))  # fmt: skip
    if not re.search(r"\{[^{}]+\}", modello):
        raise TavolaNonValida("Nel nome dei file serve almeno un segnaposto, per esempio {numero}")
    return modello


def nomi_file(modello: str, valori: list[dict[str, Any]], estensione: str = ".pdf") -> list[str]:
    """Un nome per ogni tavola, tutti diversi (anche dove maiuscole e minuscole non contano)."""
    presi: set[str] = set()
    fuori = []
    for v in valori:
        testo = modello if v.get("revisione") else re.sub(r"[\s_-]*rev\.?\s*\{revisione\}", "", modello, flags=re.I)  # niente «_rev» senza indice
        base = ripulisci(re.sub(r"\{(\w+)\}", lambda m, v=v: str(v.get(m[1]) or "").replace("_", " "), testo))
        nome, n = base, 1
        while nome.casefold() in presi:
            n += 1
            nome = f"{base}_{n}"
        presi.add(nome.casefold())
        fuori.append(nome + estensione)
    return fuori


# --- archivio ---------------------------------------------------------------------------------------------------


def _id(v: str) -> str:
    if not _ID.match(v or ""):
        raise A.ErroreArchivio("Non trovato", 404)
    return v


def cartella_stampa(base: Path, stampa_id: str) -> Path:
    return A.dentro(base, f"{STAMPE}/{_id(stampa_id)}")


def pdf_stampa(base: Path, stampa_id: str, tavola_id: str) -> Path:
    return A.dentro(base, f"{STAMPE}/{_id(stampa_id)}/{_id(tavola_id)}.pdf")


def scrivi_pezzo(base: Path, stampa_id: str, tavola_id: str, da: int, flusso: BinaryIO, massimo: int) -> int:
    """Accoda un pezzo del PDF di una tavola a partire dal byte [da] (0 = si ricomincia). Restituisce la lunghezza raggiunta."""
    destinazione = pdf_stampa(base, stampa_id, tavola_id)
    parziale = destinazione.with_suffix(".parte")
    try:
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        if da == 0:
            A.controlla_spazio(base, massimo)
            destinazione.unlink(missing_ok=True)
        elif not parziale.is_file() or parziale.stat().st_size < da:
            raise A.ErroreArchivio("Caricamento interrotto: ricominciare dal primo pezzo", 409)
        with open(parziale, "r+b" if da else "wb") as f:
            f.seek(da)
            f.truncate()
            n = da
            while blocco := flusso.read(A.BLOCCO):
                n += len(blocco)
                if n > MAX_PDF:
                    raise A.ErroreArchivio(f"PDF troppo grande: al massimo {MAX_PDF // 1024 // 1024} MB per tavola", 413)
                f.write(blocco)
    except OSError as e:
        raise A.spiega(e, base) from e
    return n


def chiudi_pdf(base: Path, stampa_id: str, tavola_id: str, dimensione: int, sha256: str) -> None:
    """Il PDF è arrivato tutto? Impronta giusta e file leggibile, poi prende il suo nome."""
    from common.bim import tavole_pdf as P

    destinazione = pdf_stampa(base, stampa_id, tavola_id)
    parziale = destinazione.with_suffix(".parte")
    try:
        if not parziale.is_file() or parziale.stat().st_size != dimensione or A.impronta(parziale) != sha256.lower():
            raise A.ErroreArchivio("Il PDF arrivato non è uguale a quello di partenza: rimandarlo", 409)
        P.controlla(parziale)
        os.replace(parziale, destinazione)
    except P.PdfNonValido as e:
        parziale.unlink(missing_ok=True)
        raise A.ErroreArchivio(str(e)) from e
    except OSError as e:
        raise A.spiega(e, base) from e


def archivia_revisione(base: Path, stampa_id: str, tavola_id: str, ordine: int, atteso: str) -> tuple[str, int, str]:
    """Copia il PDF nel posto definitivo, in sola lettura: (percorso relativo, dimensione, sha256)."""
    relativo = f"{REVISIONI}/{_id(tavola_id)}/{ordine:03d}_{uuid.uuid4()}.pdf"
    destinazione, sorgente = A.dentro(base, relativo), pdf_stampa(base, stampa_id, tavola_id)
    prov = destinazione.with_suffix(".tmp")
    h, n = hashlib.sha256(), 0
    try:
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(sorgente, "rb") as da, open(prov, "wb") as a:
                while blocco := da.read(A.BLOCCO):
                    h.update(blocco)
                    n += len(blocco)
                    a.write(blocco)
                a.flush()
                os.fsync(a.fileno())
            if h.hexdigest() != atteso:
                raise A.ErroreArchivio("Il PDF da emettere è cambiato nell'archivio: rifare l'emissione", 409)
            os.replace(prov, destinazione)
            try:
                destinazione.chmod(0o444)
            except OSError:  # le condivisioni di rete spesso non lo ammettono: resta il controllo dell'impronta
                pass
        finally:
            prov.unlink(missing_ok=True)
    except OSError as e:
        raise A.spiega(e, base) from e
    return relativo, n, h.hexdigest()


def togli_revisione(base: Path, relativo: str) -> None:
    """Solo per un'emissione non andata a buon fine: nel database la revisione non c'è."""
    try:
        A.dentro(base, relativo).unlink(missing_ok=True)
    except (OSError, A.ErroreArchivio):
        pass


def pdf_revisione(base: Path, relativo: str, sha256: str) -> Path:
    """Il PDF di una revisione, se è ancora quello di allora."""
    p = A.dentro(base, relativo)
    try:
        if not p.is_file():
            raise A.ErroreArchivio("Il PDF di questa revisione non è più nell'archivio", 404)
        if A.impronta(p) != sha256:
            raise A.ErroreArchivio("Il PDF di questa revisione è stato cambiato fuori da AURA (impronta diversa): non si usa", 409)
    except OSError as e:
        raise A.spiega(e, base) from e
    return p


def togli_stampa(base: Path, stampa_id: str) -> None:
    shutil.rmtree(cartella_stampa(base, stampa_id), ignore_errors=True)
