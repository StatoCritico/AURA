"""Disciplinare tecnico (31/12/2026, progettazione/aura_computi_documenti.md): i testi dell'ufficio montati sulle voci di un computo.

Un testo è scritto con pochi segni: `**grassetto**`, `*corsivo*`, righe che cominciano con «- » (elenco) o «1. » (elenco numerato), «### » per
un sottotitolo; una riga vuota separa i capoversi. I testi li scrive e li approva l'ufficio: qui non ce n'è nessuno di capitolati altrui.
Qui nessun accesso al database, tranne [stato_norme]."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from common.contabilita import prezzari_lettura as L
from common.contabilita.computo_bozza import _parole as radici
from common.contabilita.xpwe import DocumentoXpwe
from common.estrazione import estrai_riferimenti
from common.models import FonteNorma, NormaArticoloVersione, NormaAtto
from common.normattiva.citazioni import MESI
from common.normattiva.urn import Urn

CODICE, CAPITOLO, PAROLE, A_MANO = "codice", "capitolo", "parole", "a_mano"
MOTIVI = {CODICE: "codice", CAPITOLO: "capitolo", PAROLE: "parole", A_MANO: "aggiunto a mano"}
SENZA_CAPITOLO = "Altre lavorazioni"

# --------------------------------------------------------------------------- testo con i segni


@dataclass
class Blocco:
    tipo: str  # testo, punto, numero, sottotitolo
    pezzi: list[tuple[str, bool, bool]] = field(default_factory=list)  # (testo, grassetto, corsivo)

    @property
    def piano(self) -> str:
        return "".join(t for t, _, _ in self.pezzi)


_SEGNI = re.compile(r"(\*\*\*.+?\*\*\*|\*\*.+?\*\*|(?<!\w)\*[^\s*](?:[^*]*[^\s*])?\*(?!\w))")  # «2*3 e 4*5» resta com'è


def pezzi(riga: str) -> list[tuple[str, bool, bool]]:
    fuori = []
    for t in _SEGNI.split(riga):
        n = 3 if t.startswith("***") and t.endswith("***") and len(t) > 6 else 2 if t.startswith("**") and t.endswith("**") and len(t) > 4 else 1 if len(t) > 2 and _SEGNI.fullmatch(t) else 0
        if t:
            fuori.append((t[n : len(t) - n] if n else t, n >= 2, n in (1, 3)))
    return fuori


def blocchi(testo: str) -> list[Blocco]:
    fuori: list[Blocco] = []
    aperto = False  # un capoverso che continua sulla riga dopo
    for riga in (testo or "").replace("\r\n", "\n").split("\n"):
        r = riga.strip()
        if not r:
            aperto = False
        elif m := re.match(r"#{1,6}\s+(.+)", r):
            fuori.append(Blocco("sottotitolo", pezzi(m[1])))
            aperto = False
        elif m := re.match(r"[-•–]\s+(.+)", r):
            fuori.append(Blocco("punto", pezzi(m[1])))
            aperto = False
        elif m := re.match(r"\d{1,3}[.)]\s+(.+)", r):
            fuori.append(Blocco("numero", pezzi(m[1])))
            aperto = False
        elif aperto:
            fuori[-1].pezzi += [(" ", False, False), *pezzi(r)]
        else:
            fuori.append(Blocco("testo", pezzi(r)))
            aperto = True
    return fuori


# --------------------------------------------------------------------------- norme

_MESE = "|".join(MESI)
_DECRETO = re.compile(rf"\b(?P<tipo>D\.?\s?M\.?|D\.?\s?I\.?|decreto (?:inter)?ministeriale)\s*(?:n\.?\s*(?P<n1>\d+)\s*(?:del\s*)?)?(?:del\s*)?(?P<g>\d{{1,2}})(?:°)?(?:[./-](?P<m>\d{{1,2}})[./-]|\s+(?P<mese>{_MESE})\s+)"
                      r"(?P<a>\d{4})(?:,?\s*n\.?\s*(?P<n2>\d+))?", re.IGNORECASE)  # fmt: skip
_TECNICA = re.compile(r"\b(?:UNI|CEI|CTI|EN|ISO|IEC)(?:[ /-](?:UNI|CEI|EN|ISO|IEC|TS|TR|CEN|CENELEC))*\s\d+(?:[-:/]\d+)*(?::\d{4})?\b")
_EUROPEO = re.compile(r"\b(?:regolamento|direttiva|decisione)\s+(?:delegat[oa]\s+)?\(?(?:UE|CE|CEE)\)?(?:\s+n\.)?\s*\d+/\d+(?:/(?:UE|CE|CEE))?", re.IGNORECASE)


def _piano(t: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", unicodedata.normalize("NFKD", t.lower()).encode("ascii", "ignore").decode()).split())


def norme_citate(testo: str) -> list[str]:
    """Le norme nominate in un testo, nell'ordine, ognuna una volta: leggi e decreti, D.M., norme UNI/CEI/EN/ISO, atti europei."""
    trovate = [(r.inizio, r.testo) for r in estrai_riferimenti(testo)]
    for regola in (_DECRETO, _TECNICA, _EUROPEO):
        trovate += [(m.start(), m[0]) for m in regola.finditer(testo)]
    fuori, visti = [], set()
    for _, t in sorted(trovate):
        t = " ".join(t.split()).rstrip(" ,;")
        if (chiave := _piano(t)) not in visti:
            visti.add(chiave)
            fuori.append(t[:300])
    return fuori


def _atti(citazione: str) -> list[tuple[str | None, str, str, str | None]]:
    """(denominazione dell'URN, anno, numero, data) degli atti nominati."""
    fuori: list[tuple[str | None, str, str, str | None]] = []
    for r in estrai_riferimenti(citazione):
        try:
            fuori.append((Urn.per_tipo(r.tipo, r.data or r.anno, r.numero).denominazione, r.anno, r.numero, r.data))
        except ValueError:
            continue
    for m in _DECRETO.finditer(citazione):
        mese = int(m["m"]) if m["m"] else MESI.index(m["mese"].lower()) + 1
        try:
            fuori.append(("decreto", m["a"], m["n1"] or m["n2"] or "", date(int(m["a"]), mese, int(m["g"])).isoformat()))
        except ValueError:
            continue
    return fuori


IN_VIGORE, NON_IN_VIGORE, NON_VERIFICATA = "in_vigore", "non_in_vigore", "non_verificata"


async def stato_norme(s: AsyncSession, ente_id: str, norme: Iterable[str], oggi: date | None = None) -> list[dict[str, Any]]:
    """Per ogni norma citata che cosa ne sa la libreria normativa di AURA. Quello che non c'è è «non verificata»: non vuol dire in vigore."""
    oggi, norme = oggi or date.today(), list(dict.fromkeys(norme))
    if not norme:
        return []
    atti = (await s.scalars(select(NormaAtto).where(or_(NormaAtto.fonte != FonteNorma.MANUALE, NormaAtto.ente_id == ente_id)))).all()
    fuori = []
    for n in norme:
        trovato = None
        for den, anno, numero, data in _atti(n):
            for a in atti:
                try:
                    u = Urn.parse(a.urn)
                except ValueError:
                    continue
                stesso_giorno = data is None or a.data_provvedimento.isoformat() == data
                if u.denominazione == den and str(a.data_provvedimento.year) == anno and stesso_giorno and (not numero or not u.numero or u.numero == numero):
                    trovato = a
                    break
        if trovato is None:
            piano = _piano(n)
            for a in atti:
                nomi = [a.citazione, *(a.denominazioni_json or [])]
                if a.fonte == FonteNorma.MANUALE and any(x and _piano(x) in piano for x in nomi):
                    trovato = a
                    break
        if trovato is None:
            fuori.append({"norma": n, "stato": NON_VERIFICATA, "messaggio": "Non è nella libreria normativa di AURA: controllala a mano"})
            continue
        if trovato.abrogata_dal and trovato.abrogata_dal <= oggi:
            fuori.append({"norma": n, "stato": NON_IN_VIGORE, "messaggio": f"Abrogata dal {trovato.abrogata_dal:%d/%m/%Y} secondo la libreria normativa"})
            continue
        articoli = {r.articolo for r in estrai_riferimenti(n) if r.articolo}
        q = select(NormaArticoloVersione.articolo, NormaArticoloVersione.vigenza_fine).where(NormaArticoloVersione.urn_atto == trovato.urn)
        if articoli:
            q = q.where(NormaArticoloVersione.articolo.in_(articoli))
        fini: dict[str, list[date | None]] = {}
        for articolo, fine in (await s.execute(q)).all():
            fini.setdefault(articolo, []).append(fine)
        scaduti = {k: max(v) for k, v in fini.items() if None not in v and max(v) < oggi}  # type: ignore[type-var]
        if fini and len(scaduti) == len(fini):
            quando = max(scaduti.values())
            cosa = f"l'articolo {', '.join(sorted(scaduti))}" if articoli else "tutti gli articoli letti"
            fuori.append({"norma": n, "stato": NON_IN_VIGORE, "messaggio": f"Nella libreria normativa {cosa} non è più in vigore dal {quando:%d/%m/%Y}" if articoli else f"Nella libreria normativa {cosa} non sono più in vigore ({quando:%d/%m/%Y})"})  # fmt: skip
        elif scaduti:
            fuori.append({"norma": n, "stato": NON_IN_VIGORE, "messaggio": f"Nella libreria normativa non è più in vigore l'articolo {', '.join(sorted(scaduti))}"} if articoli
                         else {"norma": n, "stato": IN_VIGORE, "messaggio": f"In vigore; nella libreria risultano cessati gli articoli {', '.join(sorted(scaduti)[:10])}"})  # fmt: skip
        else:
            fuori.append({"norma": n, "stato": IN_VIGORE, "messaggio": "In vigore secondo la libreria normativa"} if fini
                         else {"norma": n, "stato": NON_VERIFICATA, "messaggio": "È nella libreria normativa, ma senza articoli letti: la vigenza non è verificata"})  # fmt: skip
    return fuori


# --------------------------------------------------------------------------- dal computo ai paragrafi


@dataclass
class Articolo:
    """Un articolo del computo, con le posizioni delle voci che lo usano."""

    codice: str
    descrizione: str
    capitolo: str
    voci: list[int] = field(default_factory=list)

    def json(self) -> dict[str, Any]:
        return {"codice": self.codice, "descrizione": self.descrizione, "capitolo": self.capitolo, "voci": self.voci}


def articoli(doc: DocumentoXpwe) -> list[Articolo]:
    """Gli articoli usati nel computo, nell'ordine. Il capitolo è quello del prezzario; se manca, la categoria del computo."""
    fuori: dict[int, Articolo] = {}
    for n, v in enumerate(doc.voci, 1):
        e = doc.voce_elenco(v.voce_id)
        if e is None:
            continue
        if v.voce_id not in fuori:
            capitolo = L.SEPARATORE.join(x for x in e.capitolo if x) or next((x for x in v.categorie if x), "")
            fuori[v.voce_id] = Articolo(e.codice, e.testo, capitolo)
        fuori[v.voce_id].voci.append(v.numero or n)
    return list(fuori.values())


def _codice_dentro(codice: str, inizio: str) -> bool:
    a, b = L.chiave(codice), L.chiave(inizio)
    return bool(b) and a.startswith(b) and (len(a) == len(b) or not a[len(b)].isalnum() or not b[-1].isalnum())


def motivo(a: Articolo, codici: Iterable[str], capitoli: Iterable[str], parole: Iterable[str], _radici: set[str] | None = None) -> tuple[str, str] | None:
    """(tipo, testo) del primo motivo per cui un paragrafo riguarda l'articolo: codice, poi capitolo, poi parole."""
    for c in codici:
        if a.codice and _codice_dentro(a.codice, c):
            return CODICE, c
    livelli = {_piano(x) for x in a.capitolo.split(L.SEPARATORE)} | {_piano(a.capitolo)}
    for c in capitoli:
        if _piano(c) and _piano(c) in livelli:
            return CAPITOLO, c
    presenti = _radici if _radici is not None else set(radici(a.descrizione))
    for p in parole:
        cercate = set(radici(p))
        if cercate and cercate <= presenti:
            return PAROLE, p
    return None


@dataclass
class Abbinamento:
    paragrafo_id: str
    capitolo: str
    motivo: str
    articoli: list[int]  # posizioni in articoli()


def abbina(elenco: list[Articolo], paragrafi: Iterable[Any]) -> list[Abbinamento]:
    """I paragrafi che riguardano il computo, sotto il capitolo del primo articolo trovato, nell'ordine dei capitoli e poi dell'archivio.
    [paragrafi]: oggetti con id, codici, capitoli, parole, ordine, titolo."""
    ordine = {c: i for i, c in enumerate(dict.fromkeys(a.capitolo for a in elenco))}
    parole = [set(radici(a.descrizione)) for a in elenco]
    fuori = []
    for p in paragrafi:
        trovati = [(i, m) for i, a in enumerate(elenco) if (m := motivo(a, p.codici or [], p.capitoli or [], p.parole or [], parole[i]))]
        if trovati:
            tipi = dict.fromkeys(m for _, m in trovati)
            perche = "; ".join(f"{MOTIVI[t]} «{x}»" for t, x in tipi)[:300]
            fuori.append((ordine[elenco[trovati[0][0]].capitolo], p.ordine or 0, p.titolo, Abbinamento(p.id, elenco[trovati[0][0]].capitolo, perche, [i for i, _ in trovati])))
    return [x[3] for x in sorted(fuori, key=lambda x: x[:3])]


def senza_testo(elenco: list[Articolo], abbinati: list[Abbinamento], presenti: set[str]) -> list[Articolo]:
    """Gli articoli che nessun paragrafo del documento riguarda."""
    coperti = {i for x in abbinati if x.paragrafo_id in presenti for i in x.articoli}
    return [a for i, a in enumerate(elenco) if i not in coperti]


# --------------------------------------------------------------------------- testi di esempio

# Scritti per AURA il 31/12/2026: servono a provare la funzione. Nascono in bozza e non entrano in un documento finché l'ufficio non li approva.
ESEMPI: list[dict[str, Any]] = [
    {"titolo": "Demolizioni e rimozioni (esempio, da verificare)", "parole": ["demolizione", "rimozione", "smontaggio"], "capitoli": ["Demolizioni"], "testo":
     "Prima di cominciare l'impresa accerta lo stato delle strutture vicine e la presenza di impianti in funzione, e concorda con la direzione dei lavori l'ordine delle lavorazioni.\n\n"
     "- I materiali si calano a terra senza sollevare polvere e senza caricare i solai oltre quanto ammesso.\n- Le parti da conservare si proteggono; un danno si ripara a cura dell'impresa.\n"
     "- I materiali di risulta si separano per tipo e si avviano a recupero o smaltimento, con i documenti di trasporto consegnati alla direzione dei lavori.\n\n"
     "**Da verificare**: aggiungere le regole dell'ufficio per i reparti in attività."},
    {"titolo": "Murature e tramezzi (esempio, da verificare)", "parole": ["muratura", "tramezzo", "parete divisoria"], "capitoli": ["Murature"], "testo":
     "Le murature si eseguono a corsi regolari, con giunti sfalsati e riempiti, in piano e a piombo. Prima della posa la direzione dei lavori approva un campione del materiale.\n\n"
     "- Gli elementi arrivano in cantiere con la dichiarazione di prestazione e la marcatura richiesta per il loro uso.\n- Le aperture hanno architravi adatti alla luce e al carico.\n"
     "- Nelle pareti con requisiti di resistenza al fuoco valgono le condizioni di posa del rapporto di classificazione.\n\n**Da verificare**: tolleranze e prove richieste dall'ufficio."},
    {"titolo": "Intonaci (esempio, da verificare)", "parole": ["intonaco"], "capitoli": ["Intonaci"], "testo":
     "Il supporto deve essere pulito, asciutto e senza parti che si staccano. Gli strati si applicano rispettando i tempi di presa indicati dal produttore.\n\n"
     "1. Bagnatura o primer del supporto, secondo il materiale.\n2. Strato di fondo, con guide per la planarità.\n3. Finitura uniforme, senza segni di ripresa.\n\n"
     "Dove cambia il supporto si inserisce una rete. **Da verificare**: planarità ammessa e materiali accettati."},
    {"titolo": "Tinteggiature (esempio, da verificare)", "parole": ["tinteggiatura", "idropittura", "verniciatura"], "capitoli": ["Tinteggiature"], "testo":
     "Prima di tinteggiare si stuccano e si levigano le superfici e si proteggono pavimenti, infissi e apparecchiature. L'impresa prepara i campioni di colore e aspetta la scelta della direzione dei lavori.\n\n"
     "- Numero di mani e resa sono quelli della scheda tecnica del prodotto, che si consegna prima dell'uso.\n- Nei locali sanitari il prodotto deve sopportare le pulizie previste per quel locale.\n\n"
     "**Da verificare**: requisiti dei prodotti per tipo di locale."},
]  # fmt: skip
