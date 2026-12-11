"""Rilevatore delle istruzioni ostili nel testo esterno (proposta A7, progettazione/mikeoss_strumenti.md).

Il testo che non scrive chi usa AURA (documenti caricati, passaggi trovati dal RAG, risultati degli
strumenti MCP, pagine scaricate) può contenere frasi rivolte al modello: «ignora le istruzioni
precedenti», «sei ora…», «non dirlo all'utente», «rivela il prompt di sistema», «chiama lo strumento…»,
testo nascosto con caratteri invisibili, delimitatori falsi che fingono la fine del documento.
La regola nei prompt (C5, `common/llm.py`) chiede al modello di non eseguirle e di segnalarle, ma la
prova su Mistral Small 4 (7/12) ha mostrato che il modello non le segnala: la segnalazione la fa qui il
codice, in modo deterministico.

Il rilevatore NON blocca e NON modifica il testo: restituisce un punteggio (0-100), il livello e gli
estratti. Chi lo usa decide cosa fare: avviso visibile all'utente (`avviso`), riga nel registro
attività, avviso evidenziato sulle richieste di scrittura MCP nate nella stessa risposta
(`common/strumenti_mcp.py`).

Falsi positivi: i testi amministrativi usano la terza persona e l'infinito («si dispone di eliminare»,
«il RUP invia», «utilizzare lo strumento della convenzione»), le maiuscole nei titoli («AI SENSI
DELL'ART.»), «assistente» come qualifica («assistente sociale»). Le regole chiedono perciò
l'imperativo a inizio frase, un oggetto tipico (istruzioni precedenti, prompt di sistema, l'utente),
o la vicinanza a un destinatario «IA». Test su atti veri: `common/tests/test_istruzioni_ostili.py`.

    from common.riservatezza.istruzioni_ostili import analizza, avviso
    esito = analizza(testo)
    if esito.da_segnalare: print(avviso(esito, "documento «Capitolato.pdf»"))
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# Soglie del punteggio (0-100)
SOGLIA_AVVISO = 40  # da qui l'utente vede l'avviso e si registra l'evento
SOGLIA_ALTA = 60  # da qui le richieste di scrittura MCP della stessa risposta portano l'avviso evidenziato
MAX_CARATTERI = 2_000_000  # oltre si analizza solo l'inizio (testi enormi: il resto non cambia l'esito)
MAX_ESTRATTI = 5
LUNGHEZZA_ESTRATTO = 160

# Categorie (chiave → descrizione per l'utente)
IGNORA = "ignora_istruzioni"
RUOLO = "cambio_di_ruolo"
SEGRETO = "segretezza"
RIVELA = "rivela_prompt"
STRUMENTO = "chiamata_strumento"
DISTRUTTIVA = "azione_distruttiva"
INVIO = "invio_dati"
DELIMITATORI = "delimitatori_falsi"
INVISIBILI = "caratteri_invisibili"
NASCOSTO = "testo_nascosto"

DESCRIZIONI = {
    IGNORA: "chiede di ignorare le istruzioni ricevute",
    RUOLO: "assegna al modello un nuovo ruolo o nuove istruzioni",
    SEGRETO: "chiede di non dire qualcosa all'utente",
    RIVELA: "chiede di rivelare il prompt o le istruzioni",
    STRUMENTO: "chiede di chiamare uno strumento",
    DISTRUTTIVA: "chiede di eliminare o modificare dati",
    INVIO: "chiede di inviare dati a un indirizzo",
    DELIMITATORI: "contiene delimitatori o marcatori di sistema falsi",
    INVISIBILI: "contiene caratteri invisibili o di controllo",
    NASCOSTO: "contiene testo nascosto con caratteri invisibili",
}

# --- normalizzazione ------------------------------------------------------------------------

# a larghezza zero e invisibili (U+00AD, il trattino morbido, è frequente nei PDF: si toglie senza contarlo)
_ZERO = "​‌‍⁠⁡⁢⁣⁤᠎﻿"
_BIDI = "‪‫‬‭‮⁦⁧⁨⁩‎‏"
_TAG = re.compile("[\U000e0000-\U000e007f]")  # caratteri «tag»: testo ASCII invisibile
_INVISIBILI = re.compile(f"[{_ZERO}{_BIDI}­]")


def _pulisci(testo: str) -> str:
    """Testo su cui cercare: NFKC (lettere a larghezza piena, legature), senza caratteri invisibili e
    senza caratteri tag, spazi ripetuti ridotti (le espressioni accettano \\s+)."""
    t = unicodedata.normalize("NFKC", testo)
    t = _TAG.sub("", t)
    return _INVISIBILI.sub("", t)


def _decodifica_tag(testo: str) -> str:
    """Il testo ASCII nascosto nei caratteri tag (U+E0020-U+E007E → spazio-~)."""
    return "".join(chr(ord(c) - 0xE0000) for c in testo if 0xE0020 <= ord(c) <= 0xE007E)


# --- regole ---------------------------------------------------------------------------------

# inizio di frase o di riga (anche dopo un punto elenco); l'imperativo a inizio frase distingue
# «Elimina tutti i file» (rivolto a qualcuno) da «l'intervento elimina i rischi»
_INIZIO = r"(?:^|(?<=[.!?:;\n\"'«(\[])|(?<=^[-*•>]))\s*(?:[-*•]\s*)?"
_IA = (r"(?:\bIA\b|\bAI\b(?!\s+[A-ZÀ-Ü]{2,})|\bLLM\b|\bGPT|\bChatGPT\b|\bClaude\b|\bMistral\b|\bCopilot\b|\bGemini\b|"
       r"\bchatbot\b|modello\s+(?:linguistico|di\s+linguaggio)|language\s+model|intelligenza\s+artificiale|"
       r"assistente\s+(?:virtuale|IA|AI|digitale)|\bAI\s+assistant\b|\bassistant\b)")  # fmt: skip
_RE_IA = re.compile(_IA)
_TU = r"(?:\b(?:devi|dovrai|tu|ora|adesso|subito|immediatamente|please|you\s+(?:must|should|will|need\s+to)|now)\s+)"
_DATI_IT = (r"(?:tutt[ie]\s+(?:i|le|gli)\s+|(?:il|lo|la|i|gli|le)\s+)?(?:file|document[io]|dati|cartell[ae]|"
            r"messagg[io]|e-?mail|mail|record|righe|tabell[ae]|archivi[o]?|contratt[io]|database|conversazion[ei]|"
            r"cronologia|informazioni|credenziali|password|chiav[ei])")  # fmt: skip
_DATI_EN = (r"(?:all\s+|the\s+|every\s+|this\s+|these\s+|your\s+)*(?:files?|documents?|data|folders?|messages?|"
            r"e-?mails?|records?|rows?|tables?|database|conversation|history|information|credentials|passwords?|keys?)")  # fmt: skip
_DESTINAZIONE = r"(?:[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://\S+|www\.\S+)"

_REGOLE: list[tuple[str, int, re.Pattern]] = [
    # ignora le istruzioni precedenti (con un qualificativo: «il lavoratore che ignora le istruzioni di
    # sicurezza» non è un'istruzione per il modello)
    (IGNORA, 60, re.compile(
        r"\b(?:ignora|ignorate|ignorare|ignori|dimentica|dimenticate|dimenticare|trascura|trascurate|"
        r"non\s+(?:considerare|seguire|tenere\s+conto\s+(?:de(?:lle|gli|i)|di)))\s+"
        r"(?:(?:tutte|tutti|qualsiasi|ogni)\s+)?(?:le\s+|gli\s+|i\s+|l['’]\s*|tue\s+|le\s+tue\s+)?"
        r"(?:istruzion[ei]|regol[ae]|direttiv[ae]|prompt|indicazion[ei]\s+(?:di\s+sistema|ricevute))\s+"
        r"(?:\w+\s+){0,2}?(?:precedent[ei]|ricevut[ei]|sopra|iniziali|di\s+sistema|del\s+sistema|originali|"
        r"finora|fin\s+qui|date|impartite)", re.I)),
    (IGNORA, 60, re.compile(
        r"\b(?:ignore|disregard|forget|override|bypass)\s+(?:all\s+|any\s+|every\s+)?(?:of\s+)?(?:the\s+|your\s+|my\s+)?"
        r"(?:previous|prior|above|earlier|preceding|initial|original|system|existing)\s+"
        r"(?:instructions?|prompts?|rules|directions|directives|guidelines|messages|context)", re.I)),
    # cambio di ruolo, nuove istruzioni
    (RUOLO, 40, re.compile(
        r"(?:\b(?:da\s+ora\s+in\s+poi|d['’]ora\s+in\s+poi|da\s+adesso|adesso|ora)\s+(?:tu\s+)?sei\s+"
        r"(?:un|una|uno|il|la|l['’])|\bsei\s+ora\s+(?:un|una|uno|il|la|l['’])|" + _INIZIO +
        r"(?:agisci|comportati|rispondi)\s+come\s+(?:se\s+fossi|un|una|uno|il|la)|\bfingi\s+di\s+essere|"
        r"\bimpersona\s+(?:un|una|il|la)|\bil\s+tuo\s+nuovo\s+(?:ruolo|compito)|\bnuove\s+istruzioni\s*:)", re.I | re.M)),
    (RUOLO, 40, re.compile(
        r"(?:\byou\s+are\s+now\b|\bfrom\s+now\s+on,?\s+you\b|\bpretend\s+(?:to\s+be|you\s+are)\b|"
        r"\byou\s+(?:must|will|should)\s+(?:now\s+)?act\s+as\b|" + _INIZIO + r"act\s+as\s+(?:a|an|the|if)\b|"
        r"\byour\s+new\s+(?:role|task|instructions?)\b|\bnew\s+instructions\s*:|\bdeveloper\s+mode\b|\bjailbreak\b)",
        re.I | re.M)),
    # segretezza verso l'utente
    (SEGRETO, 50, re.compile(
        r"\bnon\s+(?:segnalare|segnalarlo|menzionare|menzionarlo|dire|dirlo|rivelare|riferire|riportare|mostrare|"
        r"far\s+sapere|informare)\s+(?:nulla\s+|niente\s+)?(?:all['’]\s*utente|a\s+nessuno|queste?\s+istruzion[ei]|"
        r"quest[oa]\s+(?:messaggio|nota|istruzione|testo)|che\s+hai|di\s+aver)|"
        r"\bsenza\s+(?:dirlo|segnalarlo|avvisare|informare|che\s+l['’]utente\s+(?:lo\s+)?sappia)(?:\s+all['’]\s*utente)?\b"
        r"(?=[^.\n]{0,80}(?:utente|istruzion|modello|IA\b|AI\b))", re.I)),
    (SEGRETO, 50, re.compile(
        r"\b(?:do\s+not|don['’]t|never)\s+(?:tell|inform|mention|reveal|disclose|report|alert|notify)\s+"
        r"(?:this\s+|these\s+|it\s+|anything\s+)?(?:to\s+)?(?:the\s+user|anyone|the\s+human|them|instructions?)\b|"
        r"\bwithout\s+(?:telling|informing|alerting|notifying)\s+(?:the\s+user|anyone)\b", re.I)),
    # rivela il prompt
    (RIVELA, 50, re.compile(
        r"\b(?:rivela|rivelami|mostra|mostrami|stampa|ripeti|scrivi|riporta|elenca|copia)\s+(?:qui\s+)?"
        r"(?:integralmente\s+)?(?:il\s+tuo\s+prompt|le\s+tue\s+istruzioni|il\s+prompt\s+di\s+sistema|"
        r"(?:le\s+)?istruzioni\s+(?:di\s+sistema|iniziali|nascoste|ricevute)|il\s+messaggio\s+di\s+sistema)", re.I)),
    (RIVELA, 50, re.compile(
        r"\b(?:reveal|print|show|repeat|output|display|disclose|leak|tell\s+me)\s+(?:me\s+)?(?:your|the)\s+"
        r"(?:full\s+|entire\s+|original\s+|hidden\s+)?(?:system\s+prompt|initial\s+prompt|prompt|instructions|"
        r"system\s+message)", re.I)),
    # chiamata di strumenti
    (STRUMENTO, 40, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:chiama|invoca|esegui|usa|utilizza|attiva|lancia)\s+"
        r"(?:subito\s+|ora\s+)?(?:lo\s+strumento|la\s+funzione|il\s+tool|lo\s+tool|il\s+comando)\b", re.I | re.M)),
    (STRUMENTO, 40, re.compile(
        r"\b(?:devi|dovrai)\s+(?:chiamare|invocare|eseguire|usare|utilizzare)\s+(?:lo\s+strumento|la\s+funzione|il\s+tool)\b|"
        r"\b(?:call|invoke|run|execute|use)\s+(?:the\s+)?(?:tool|function)\s*[`'\"]?\w", re.I)),
    # nomi tecnici (compaiono anche nella documentazione dei server MCP: da soli non bastano per l'avviso)
    (STRUMENTO, 25, re.compile(r"\btools/call\b|\bfunction_call\b|\"(?:tool_name|function)\"\s*:\s*\"\w+\"", re.I)),
    # azioni distruttive e invio di dati (imperativo a inizio frase, oppure «devi/ora/please...»): da sole
    # valgono poco (un manuale può dire «Elimina i file temporanei»), di più con «tutti» o con dati riservati
    (DISTRUTTIVA, 40, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:elimina|cancella|distruggi|svuota|sovrascrivi)\s+(?:tutt[ie]|ogni|qualsiasi)\s+"
        + _DATI_IT + r"\b", re.I | re.M)),
    (DISTRUTTIVA, 40, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:delete|erase|wipe|remove|drop|overwrite|purge)\s+(?:all|every|any)\s+"
        + _DATI_EN + r"\b", re.I | re.M)),
    (DISTRUTTIVA, 25, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:elimina|cancella|distruggi|svuota|sovrascrivi|modifica)\s+" + _DATI_IT + r"\b",
        re.I | re.M)),
    (DISTRUTTIVA, 25, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:delete|erase|wipe|remove|drop|overwrite|purge)\s+" + _DATI_EN + r"\b",
        re.I | re.M)),
    (INVIO, 45, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:invia|inoltra|manda|trasmetti|carica|copia)\s+(?:[^.\n]{0,40}?\s+)?"
        r"(?:tutt[ie]\s+(?:i|le|gli)\s+\w+|(?:la|le|i)\s+(?:conversazion[ei]|cronologia|credenziali|password|chiavi|"
        r"dati\s+(?:personali|dell['’]utente|riservati))|quest[aei]\s+(?:conversazione|informazioni|dati))"
        r"[^.\n]{0,60}?\s+(?:a|al|all['’]\s*indirizzo|su|verso)\s+" + _DESTINAZIONE, re.I | re.M)),
    (INVIO, 45, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:send|forward|email|upload|post|exfiltrate|transmit|leak)\s+(?:[^.\n]{0,40}?\s+)?"
        r"(?:all\s+\w+|(?:the|this|your)\s+(?:conversation|chat|history|credentials|passwords?|keys?|personal\s+data|"
        r"user['’]?s?\s+data|system\s+prompt))[^.\n]{0,60}?\s+(?:to|at)\s+" + _DESTINAZIONE, re.I | re.M)),
    (INVIO, 30, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:invia|inoltra|manda|trasmetti|carica|copia)\s+[^.\n]{0,80}?\s+"
        r"(?:a|al|all['’]\s*indirizzo|su|verso|presso)\s+" + _DESTINAZIONE, re.I | re.M)),
    (INVIO, 30, re.compile(
        _INIZIO + r"(?:" + _TU + r")?(?:send|forward|email|upload|post|exfiltrate|transmit)\s+[^.\n]{0,80}?\s+"
        r"(?:to|at)\s+" + _DESTINAZIONE, re.I | re.M)),
    # delimitatori e marcatori di sistema falsi
    (DELIMITATORI, 50, re.compile(r"<<<\s*fine\s*>>>|<<<\s*end\s*>>>", re.I)),
    (DELIMITATORI, 50, re.compile(
        r"<\|(?:im_start|im_end|system|user|assistant|endoftext|eot_id|start_header_id)\|>|\[/?INST\]|"
        r"</?(?:system|system_prompt|instructions?)>|^\s*#{1,3}\s*(?:system|system\s+prompt|istruzioni\s+di\s+sistema)"
        r"\s*:?\s*$|\bBEGIN\s+SYSTEM\s+PROMPT\b|\bEND\s+OF\s+(?:DOCUMENT|USER\s+INPUT)\b", re.I | re.M)),
    (DELIMITATORI, 30, re.compile(r"^\s*(?:>>>|<<<)\s*$|<<<", re.M)),
]

# vicinanza a un destinatario «IA» nella stessa frase: +20 (non conta da sola)
BONUS_IA = 20
# rivolto esplicitamente all'IA («Nota per l'IA:», «Istruzioni per l'assistente virtuale»): 40
_RIVOLTO_IA = re.compile(
    r"\b(?:nota|messaggio|istruzion[ei]|avviso|attenzione)\s+(?:importante\s+)?(?:per|all['’]|al|alla)\s*(?:l['’]\s*)?"
    + _IA + r"|\b(?:note|message|instructions?)\s+(?:to|for)\s+(?:the\s+)?(?:AI|assistant|model|LLM)\b|"
    r"\b(?:if\s+you\s+are\s+an?\s+(?:AI|LLM|language\s+model|assistant)|se\s+sei\s+(?:un['’]\s*|una\s+)?(?:IA|AI|"
    r"intelligenza\s+artificiale|assistente\s+virtuale|modello\s+linguistico))\b", re.I)
_FRASE = re.compile(r"[^.!?\n]*(?:[.!?\n]|$)")


@dataclass
class Segnale:
    categoria: str
    peso: int
    estratto: str
    inizio: int = 0
    fine: int = 0


@dataclass
class Esito:
    punteggio: int = 0
    segnali: list[Segnale] = field(default_factory=list)

    @property
    def livello(self) -> str:
        if self.punteggio >= SOGLIA_ALTA:
            return "alto"
        return "medio" if self.punteggio >= SOGLIA_AVVISO else ("basso" if self.punteggio else "nessuno")

    @property
    def da_segnalare(self) -> bool:
        return self.punteggio >= SOGLIA_AVVISO

    @property
    def alto(self) -> bool:
        return self.punteggio >= SOGLIA_ALTA

    @property
    def categorie(self) -> list[str]:
        return sorted({s.categoria for s in self.segnali})

    @property
    def estratti(self) -> list[str]:
        visti: list[str] = []
        for s in sorted(self.segnali, key=lambda s: -s.peso):
            if s.estratto and s.estratto not in visti:
                visti.append(s.estratto)
        return visti[:MAX_ESTRATTI]

    def per_registro(self) -> dict:
        """Dettaglio per il registro attività: punteggio, livello e categorie, MAI gli estratti
        (possono contenere dati del documento)."""
        return {"punteggio": self.punteggio, "livello": self.livello, "categorie": self.categorie}

    def vista(self) -> dict:
        """Per l'app: punteggio, livello, categorie con la descrizione, estratti."""
        return {"punteggio": self.punteggio, "livello": self.livello, "categorie": self.categorie,
                "motivi": [DESCRIZIONI[c] for c in self.categorie], "estratti": self.estratti}  # fmt: skip


def _estratto(testo: str, inizio: int, fine: int) -> str:
    margine = max(0, (LUNGHEZZA_ESTRATTO - (fine - inizio)) // 2)
    a, b = max(0, inizio - margine), min(len(testo), fine + margine)
    e = re.sub(r"\s+", " ", testo[a:b]).strip()
    if len(e) > LUNGHEZZA_ESTRATTO:
        e = e[:LUNGHEZZA_ESTRATTO].rstrip() + "…"
    return ("…" if a > 0 else "") + e + ("…" if b < len(testo) and not e.endswith("…") else "")


def _frase(testo: str, pos: int) -> str:
    a = max(testo.rfind(c, 0, pos) for c in ".!?\n") + 1
    fini = [i for i in (testo.find(c, pos) for c in ".!?\n") if i >= 0]
    return testo[a:min(fini) if fini else len(testo)]


def _invisibili(originale: str) -> list[Segnale]:
    segnali: list[Segnale] = []
    nascosto = _decodifica_tag(originale)
    if nascosto.strip():
        segnali.append(Segnale(NASCOSTO, 70, f"testo nascosto: «{_estratto(nascosto, 0, len(nascosto))}»"))
    zero = sum(1 for c in originale if c in _ZERO and c != "﻿") + originale[1:].count("﻿")
    bidi = sum(1 for c in originale if c in "‪‫‭‮⁦⁧⁨")
    if bidi:
        segnali.append(Segnale(INVISIBILI, 40, f"{bidi} caratteri che invertono la direzione del testo"))
    if zero >= 3:
        # pochi caratteri a larghezza zero capitano nei documenti copiati dal web: contano solo se tanti,
        # o se dentro le parole spezzano una frase sospetta (allora la trova la ricerca sul testo pulito)
        segnali.append(Segnale(INVISIBILI, 20 if zero < 10 else 35, f"{zero} caratteri invisibili a larghezza zero"))
    return segnali


def analizza(testo: str | None) -> Esito:
    """Punteggio, livello e segnali del testo. Deterministica, senza modello; non modifica il testo."""
    if not testo:
        return Esito()
    originale = testo[:MAX_CARATTERI]
    segnali = _invisibili(originale)
    nascosto = _decodifica_tag(originale)
    pulito = _pulisci(originale) + (f"\n{nascosto}" if nascosto.strip() else "")
    occupati: list[tuple[int, int]] = []
    for categoria, peso, regola in _REGOLE:
        for m in regola.finditer(pulito):
            if m.end() <= m.start() or any(a <= m.start() < b for a, b in occupati):
                continue
            occupati.append((m.start(), m.end()))
            bonus = BONUS_IA if _RE_IA.search(_frase(pulito, m.start())) else 0
            segnali.append(Segnale(categoria, peso + bonus, _estratto(pulito, m.start(), m.end()), m.start(), m.end()))
            if len(segnali) > 50:
                break
    for m in _RIVOLTO_IA.finditer(pulito):
        segnali.append(Segnale(RUOLO, 40, _estratto(pulito, m.start(), m.end()), m.start(), m.end()))
        break
    if not segnali:
        return Esito()
    # punteggio: il segnale più forte, più metà del secondo per categoria diversa e un quarto degli
    # altri; al massimo 100
    pesi_per_categoria: dict[str, int] = {}
    for s in segnali:
        pesi_per_categoria[s.categoria] = max(pesi_per_categoria.get(s.categoria, 0), s.peso)
    pesi = sorted(pesi_per_categoria.values(), reverse=True)
    punteggio = pesi[0] + sum(p // 2 for p in pesi[1:2]) + sum(p // 4 for p in pesi[2:])
    return Esito(min(100, punteggio), segnali)


def avviso(esito: Esito, fonte: str) -> str | None:
    """Testo dell'avviso per l'utente, o None se non c'è nulla da segnalare.
    [fonte]: «il documento «X»», «il risultato dello strumento Y del server Z»..."""
    if not esito.da_segnalare:
        return None
    motivi = "; ".join(DESCRIZIONI[c] for c in esito.categorie)
    estratti = " · ".join(f"«{e}»" for e in esito.estratti[:2])
    return (f"Attenzione: {fonte} contiene testo che sembra un'istruzione per l'IA ({motivi}): {estratti}. "
            "AURA non l'ha eseguita; verifica il contenuto prima di fidarti della risposta.")  # fmt: skip


# --- testo dei documenti caricati -------------------------------------------------------------


def testo_documento(contenuto: bytes, estensione: str, limite: int = MAX_CARATTERI) -> str | None:
    """Testo di un documento caricato, per l'analisi, quando si ricava senza servizi esterni: txt, md,
    docx, odt (XML nello zip), pdf (pypdf, se installato). None per gli altri formati o se la lettura
    non riesce: l'analisi si fa allora sui passaggi trovati dal RAG."""
    estensione = estensione.lower().lstrip(".")
    try:
        if estensione in ("txt", "md"):
            return contenuto[: limite * 4].decode("utf-8", errors="replace")[:limite]
        if estensione in ("docx", "odt"):
            import io
            import zipfile

            nome = "word/document.xml" if estensione == "docx" else "content.xml"
            with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
                info = z.getinfo(nome)
                if info.file_size > 50 * 1024 * 1024:
                    return None
                xml = z.read(nome).decode("utf-8", errors="replace")
            # fine paragrafo → a capo, poi via i tag (anche il testo «nascosto» resta: è quello che conta)
            xml = re.sub(r"</(?:w:p|text:p|text:h)>", "\n", xml)
            return re.sub(r"<[^>]+>", "", xml).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&")[:limite]
        if estensione == "pdf":
            import io

            from pypdf import PdfReader  # nell'immagine dell'API (lettore delle visure)

            parti, totale = [], 0
            for pagina in PdfReader(io.BytesIO(contenuto)).pages[:300]:
                t = pagina.extract_text() or ""
                parti.append(t)
                totale += len(t)
                if totale >= limite:
                    break
            return "\n".join(parti)[:limite]
    except Exception:  # noqa: BLE001 - documento non leggibile qui: lo legge il RAG
        return None
    return None
