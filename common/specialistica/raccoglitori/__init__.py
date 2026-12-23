"""Raccoglitori notturni delle novità per l'assistente specialistico (best effort).

Ogni raccoglitore legge un sito ufficiale e restituisce le novità ([Novita]) che contengono una
delle parole chiave indicate negli elenchi (`fonti_aggiornamento` di ogni argomento). Le novità
entrano in spec_fonti come documenti con origine `notturno`, stato `da_verificare` e
`confermata` = FALSE: l'assistente non le usa finché l'amministratore non le conferma.

- `corte_conti`: sentenze dal sito della Corte dei conti (ricerca dei Documenti);
- `mit_pareri`: pareri del Servizio supporto giuridico del MIT (serviziocontrattipubblici);
- `gse_regole_tecniche`: documenti nuovi nelle pagine del GSE (regole applicative e tecniche);
- `cassazione_ambiente`: sentenze penali della Terza sezione della Cassazione (SentenzeWeb);
- regionali dell'Emilia-Romagna (11/12/2026): `burert` (atti della Regione nel Bollettino ufficiale per
  parole chiave), `demetra` (leggi e regolamenti regionali nuovi e vigenza di quelli degli elenchi),
  `fesr_er_bandi` (bandi del PR FESR per gli enti pubblici, con scadenza: entrano già confermati
  perché presi dalla pagina ufficiale e scadono), `arpae_normativa` (pagine di normativa e
  «Legislazione news» di Arpae);
- `vvf_prevenzione` (18/12/2026): decreti, RTV, testi coordinati, circolari e chiarimenti nuovi nelle
  pagine della prevenzione incendi del sito dei Vigili del fuoco (vigilfuoco.it);
- `portali` (18/12/2026): estremi degli atti citati nelle pagine elenco dei portali tematici
  (ministeri, VVF, ENEA, Regione, Gazzetta Ufficiale...), risolti su Normattiva (URN) o EUR-Lex
  (CELEX) o collegati alla pagina del portale; le novità vanno solo negli elenchi che dichiarano la
  pagina ed entrano già confermate (raccoglitori/portali.py);
- `eurlex_novita` (22/12/2026): atti nuovi dell'Unione che attuano, modificano o abrogano quelli indicati
  con il CELEX nelle parole chiave, da CELLAR.

Se un sito cambia o non risponde il raccoglitore solleva un'eccezione: il giro la registra e
prosegue con gli altri. Lo stato tra un giro e l'altro (ultimo parere visto, documenti già visti)
sta in spec_impostazioni.raccoglitori. Le richieste passano da common/rete.py (solo indirizzi
pubblici, reindirizzamenti verificati, dimensione massima); il client non usa proxy.
"""

from __future__ import annotations

import hashlib
import logging
import re
import ssl
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from common import rete
from common.ricerca import normalizza

log = logging.getLogger(__name__)

TIMEOUT = 30
CA_INTERMEDI = Path(__file__).resolve().parents[1] / "ca_intermedi.pem"
MAX_BYTE = 5 * 1024 * 1024
UTENTE_AGENTE = "AURA-assistente-specialistico/1.0 (+ufficio tecnico)"  # come il monitor: ci si presenta


class RaccoglitoreSaltato(Exception):
    """Il raccoglitore non ha di che lavorare (es. nessun punto di partenza): non è un errore del sito."""


@dataclass
class Novita:
    raccoglitore: str
    tipo: str  # tipo del documento (sentenza_corte_conti, parere_mit, ...) o della norma (legge_regionale...)
    estremi: str
    url: str
    titolo: str | None = None
    data: str | None = None  # aaaa-mm-gg
    etichette: list[str] = field(default_factory=list)
    categoria: str = "documento"  # documento | norma
    regione: str | None = None  # codice: la novità va nell'elenco di quella regione
    fonte: str | None = None  # fonte della voce (burert, demetra, fesr_er, arpae...)
    confermata: bool = False  # True solo per i bandi presi dalla pagina ufficiale (fesr_er_bandi)
    # bandi
    scadenza: str | None = None
    apertura: str | None = None
    destinatari: list[str] = field(default_factory=list)
    stato_bando: str | None = None
    programma: str | None = None
    dotazione: str | None = None
    # portali (18/12/2026): estremi risolti e pagina da cui viene la novità
    urn: str | None = None
    celex: str | None = None
    pagina: str | None = None  # la novità va solo negli elenchi che sorvegliano questa pagina
    codice: str | None = None  # chiave della fonte fissata dal raccoglitore (es. dagli estremi)

    @property
    def chiave(self) -> str:
        if self.codice:
            return self.codice
        return f"nott-{self.raccoglitore.replace('_', '-')}-{hashlib.sha256(self.url.encode()).hexdigest()[:12]}"


@dataclass
class Contesto:
    http: httpx.AsyncClient
    parole_chiave: list[str]
    stato: dict[str, Any]  # stato del raccoglitore (si salva a fine giro)
    url_noti: set[str] = field(default_factory=set)  # indirizzi già nelle fonti dell'ente
    impostazioni: Any = None  # common.config.Settings
    max_novita: int = 30
    # regionali: indirizzi delle fonti regionali dell'ente (demetra ne controlla la vigenza) e
    # vigenza trovata {url: {"stato": "abrogato", "sostituito_da": "..."}} che il giro applica
    url_regionali: set[str] = field(default_factory=set)
    vigenza: dict[str, dict] = field(default_factory=dict)
    # pagine da sorvegliare indicate negli elenchi (`fonti_aggiornamento[].pagine`)
    pagine: list[str] = field(default_factory=list)
    # quelle di cui la prima lettura fa solo da riferimento (`solo_novita: true`)
    pagine_solo_novita: set[str] = field(default_factory=set)
    robots: Any = None  # common.specialistica.robots.Robots, uno per giro
    avanza: Any = None  # avanza(pagine già lette, che cosa si legge): avanzamento del giro

    def corrisponde(self, *testi: str | None) -> list[str]:
        """Parole chiave presenti nei testi (senza accenti, minuscole); tutte se non ce ne sono."""
        if not self.parole_chiave:
            return []
        t = normalizza(" ".join(x for x in testi if x))
        return [p for p in self.parole_chiave if normalizza(p) in t]

    @staticmethod
    def corrisponde_a(parole: list[str], n: Novita) -> bool:
        """La novità riguarda un argomento: contiene una delle sue parole chiave (etichette o testo)."""
        testo = normalizza(" ".join([n.estremi, n.titolo or "", " ".join(n.etichette)]))
        return any(normalizza(p) in testo for p in parole)


def contesto_tls() -> ssl.SSLContext:
    """Verifica dei certificati come sempre, più i certificati intermedi che alcuni siti regionali
    dimenticano di inviare (ca_intermedi.pem): servono solo a completare la catena, che deve comunque
    chiudersi su una radice già attendibile. Senza il file si va avanti: falliscono solo quei siti."""
    ctx = httpx.create_ssl_context()
    ctx.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN
    try:
        ctx.load_verify_locations(cafile=str(CA_INTERMEDI))
    except OSError as e:  # file mancante o illeggibile: non deve fermare tutto il giro
        log.warning("Certificati intermedi non caricati (%s): %s", CA_INTERMEDI.name, e)
    return ctx


async def scarica(ctx: Contesto, url: str, **opzioni) -> rete.Scaricato:
    return await rete.scarica(ctx.http, url, timeout=TIMEOUT, max_byte=MAX_BYTE,
                              intestazioni={"User-Agent": UTENTE_AGENTE, **opzioni.pop("intestazioni", {})})  # fmt: skip


_DATA = re.compile(r"\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b")
_MESI = {m: i for i, m in enumerate(("gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
                                    "settembre", "ottobre", "novembre", "dicembre"), 1)}  # fmt: skip
_DATA_LUNGA = re.compile(r"\b(\d{1,2})\s+(" + "|".join(_MESI) + r")\s+(\d{4})\b", re.IGNORECASE)


def prima_data(testo: str) -> str | None:
    """Prima data del testo (gg/mm/aaaa o «3 aprile 2025») in formato aaaa-mm-gg."""
    candidati = []
    if m := _DATA.search(testo):
        candidati.append((m.start(), f"{m[3]}-{int(m[2]):02d}-{int(m[1]):02d}"))
    if m := _DATA_LUNGA.search(testo):
        candidati.append((m.start(), f"{m[3]}-{_MESI[m[2].lower()]:02d}-{int(m[1]):02d}"))
    return min(candidati)[1] if candidati else None


def registro():
    """Nome -> funzione `async raccogli(ctx) -> list[Novita]`."""
    from common.specialistica.raccoglitori import (
        arpae_normativa,
        burert,
        cassazione_ambiente,
        corte_conti,
        demetra,
        eurlex_novita,
        fesr_er_bandi,
        gse_regole_tecniche,
        mit_pareri,
        portali,
        vvf_prevenzione,
    )

    return {
        "corte_conti": corte_conti.raccogli,
        "mit_pareri": mit_pareri.raccogli,
        "gse_regole_tecniche": gse_regole_tecniche.raccogli,
        "cassazione_ambiente": cassazione_ambiente.raccogli,
        "burert": burert.raccogli,
        "demetra": demetra.raccogli,
        "fesr_er_bandi": fesr_er_bandi.raccogli,
        "arpae_normativa": arpae_normativa.raccogli,
        "vvf_prevenzione": vvf_prevenzione.raccogli,
        "portali": portali.raccogli,
        "eurlex_novita": eurlex_novita.raccogli,
    }


async def scarica_json(ctx: Contesto, url: str) -> Any:
    """GET di un'API JSON (con la protezione SSRF); solleva ValueError se non risponde bene."""
    import json

    r = await scarica(ctx, url, intestazioni={"Accept": "application/json"})
    if r.stato >= 400:
        raise ValueError(f"HTTP {r.stato} ({url})")
    try:
        return json.loads(r.testo())
    except ValueError as e:
        raise ValueError(f"risposta non in JSON ({url})") from e
