"""Modifiche del contratto in corso di esecuzione: tipi, verifiche, importi dal raffronto, confronto con la Contabilità. Modulo puro.

Le verifiche sono avvisi: decide il RUP. Tre esiti: rispettata, superata, non verificabile (manca un dato o serve un giudizio). Una regola
che non riguarda quella modifica non compare.

Fonti lette il 31/12/2026: D.Lgs. 36/2023, art. 120 (testo dopo il D.Lgs. 209/2024) e allegato II.14, art. 5; D.Lgs. 50/2016, art. 106
(per i contratti che restano sotto quel codice). Soglie europee: common/procedimento/regole.SOGLIE.

Gli importi sono netti (dopo il ribasso), IVA esclusa. Il valore di una modifica è «in più» meno «in meno»."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from common.contabilita import confronti as F
from common.contabilita.numeri import ZERO, cent, euro
from common.contabilita.xpwe import DocumentoXpwe
from common.procedimento import regole as R

ISTRUTTORIA, APPROVATA, RESPINTA, SOTTOSCRITTA = "istruttoria", "approvata", "respinta", "sottoscritta"
STATI = {ISTRUTTORIA: "In istruttoria", APPROVATA: "Approvata", RESPINTA: "Respinta", SOTTOSCRITTA: "Sottoscritta"}
DECISE = (APPROVATA, SOTTOSCRITTA)

RISPETTATA, SUPERATA, NON_VERIFICABILE = "rispettata", "superata", "non_verificabile"
ESITI = {RISPETTATA: "Rispettata", SUPERATA: "Superata", NON_VERIFICABILE: "Non verificabile"}

OPZIONE, SUPPLEMENTARE, IMPREVISTA, CONTRAENTE = "opzione", "supplementare", "imprevista", "contraente"
SOTTO_SOGLIA, NON_SOSTANZIALE, QUINTO, RINEGOZIAZIONE = "sotto_soglia", "non_sostanziale", "quinto", "rinegoziazione"


@dataclass(frozen=True)
class Tipo:
    nome: str
    rif36: str
    rif50: str | None  # None: il D.Lgs. 50/2016 non la prevede
    fase: str  # fase v06 dove stanno i documenti
    aiuto: str


TIPI: dict[str, Tipo] = {
    OPZIONE: Tipo("Prevista nei documenti di gara", "art. 120, comma 1, lett. a)", "art. 106, comma 1, lett. a)", "42",
                  "Clausole chiare, precise e univoche nei documenti di gara, anche come opzioni."),
    SUPPLEMENTARE: Tipo("Lavori, servizi o forniture supplementari", "art. 120, comma 1, lett. b)", "art. 106, comma 1, lett. b)", "41",
                        "Prestazioni necessarie non comprese nell'appalto, quando cambiare contraente è impraticabile o troppo oneroso."),
    IMPREVISTA: Tipo("Variante in corso d'opera per cause impreviste", "art. 120, comma 1, lett. c)", "art. 106, comma 1, lett. c)", "43",
                     "Norme nuove, eventi straordinari, ritrovamenti o difficoltà del sottosuolo non prevedibili."),
    CONTRAENTE: Tipo("Cambio del contraente", "art. 120, comma 1, lett. d)", "art. 106, comma 1, lett. d)", "41",
                     "Successione, fusione o altra sostituzione dell'impresa nei casi ammessi."),
    SOTTO_SOGLIA: Tipo("Di valore limitato", "art. 120, comma 3", "art. 106, comma 2", "41",
                       "Sotto la soglia europea e sotto il 15% del contratto (10% per servizi e forniture)."),
    NON_SOSTANZIALE: Tipo("Non sostanziale", "art. 120, commi 5, 6 e 7", "art. 106, commi 1, lett. e), e 4", "41",
                          "Non altera struttura del contratto ed equilibrio economico."),
    QUINTO: Tipo("Aumento o diminuzione entro il quinto", "art. 120, comma 9", "art. 106, comma 12", "41",
                 "L'impresa esegue alle condizioni originarie fino a un quinto dell'importo."),
    RINEGOZIAZIONE: Tipo("Rinegoziazione", "art. 120, comma 8", None, "41", "Per riportare in equilibrio il contratto (principio dell'art. 9)."),
}  # fmt: skip

LIMITE_SINGOLA = Decimal(50)  # per cento del contratto iniziale, per ciascuna modifica b) e c)
LIMITE_LAVORI, LIMITE_ALTRI = Decimal(15), Decimal(10)  # per cento, insieme delle modifiche di valore limitato
LIMITE_ANAC = Decimal(10)  # per cento dell'importo originario: varianti da trasmettere con i documenti, sopra soglia
GIORNI_ANAC = 30
_SENZA_IMPORTI = "Mancano gli importi in più e in meno della modifica."


@dataclass(frozen=True)
class Modifica:
    """Ciò che serve ai conti di una riga del registro."""

    id: str
    numero: int
    tipo: str
    stato: str
    in_piu: Decimal | None = None
    in_meno: Decimal | None = None
    data_approvazione: date | None = None
    data_sottoscrizione: date | None = None
    data_pubblicazione: date | None = None
    data_anac: date | None = None
    data_anac_documenti: date | None = None
    prevista_in_gara: bool | None = None
    errore_progetto: bool = False
    con_atto: bool = False
    nuovi_prezzi: int = 0

    @property
    def netto(self) -> Decimal | None:
        """None finché nessun importo è scritto: non è una modifica a costo zero."""
        return None if self.in_piu is None and self.in_meno is None else (self.in_piu or ZERO) - (self.in_meno or ZERO)

    @property
    def decisa(self) -> bool:
        return self.stato in DECISE


@dataclass(frozen=True)
class Contratto:
    codice: str | None  # regole.C36, C50 o None
    natura: str | None
    iniziale: Decimal | None  # importo affidato, senza varianti
    sopra_soglia: bool | None  # None: importo o natura non noti
    soglia: Decimal | None


@dataclass(frozen=True)
class Quadri:
    """Il quadro collegato alla modifica e la versione che lo precede (totali con IVA; `contrattuale` = parte affidata, senza IVA)."""

    totale: Decimal | None = None
    contrattuale: Decimal | None = None
    totale_prima: Decimal | None = None
    contrattuale_prima: Decimal | None = None


@dataclass
class Verifica:
    codice: str
    titolo: str
    esito: str
    spiegazione: str
    riferimento: str
    entro: date | None = None

    def come_dict(self) -> dict[str, Any]:
        return {"codice": self.codice, "titolo": self.titolo, "esito": self.esito, "esito_nome": ESITI[self.esito], "spiegazione": self.spiegazione,
                "riferimento": self.riferimento, "entro": self.entro.isoformat() if self.entro else None}  # fmt: skip


def percento(parte: Decimal | None, tutto: Decimal | None) -> Decimal | None:
    return None if parte is None or not tutto else (parte * 100 / tutto).quantize(Decimal("0.01"), ROUND_HALF_UP)


def tipi_ammessi(codice: str | None) -> dict[str, Tipo]:
    return {k: t for k, t in TIPI.items() if codice != R.C50 or t.rif50}


def riferimento(tipo: str, codice: str | None) -> str:
    t = TIPI[tipo]
    if codice == R.C50:
        return f"D.Lgs. 50/2016, {t.rif50}" if t.rif50 else ""
    if codice == R.C36:
        return f"D.Lgs. 36/2023, {t.rif36}"
    return f"D.Lgs. 36/2023, {t.rif36}" + (f" (già D.Lgs. 50/2016, {t.rif50})" if t.rif50 else "")


def precedenti(x: Modifica, tutte: Iterable[Modifica]) -> list[Modifica]:
    """Le altre modifiche già decise prima di [x]; se [x] è ancora in istruttoria, tutte quelle decise."""
    def posto(m: Modifica) -> tuple:
        return (m.data_approvazione or m.data_sottoscrizione or date.max, m.numero)

    return [m for m in tutte if m.id != x.id and m.decisa and (not x.decisa or posto(m) < posto(x))]


def _somma(elenco: Iterable[Modifica]) -> Decimal:
    return sum((m.netto or ZERO for m in elenco), ZERO)


def _senza_importi(elenco: Iterable[Modifica]) -> str:
    numeri = [str(m.numero) for m in elenco if m.netto is None]
    return f"Mancano gli importi delle modifiche n. {', '.join(numeri)}." if numeri else ""


def _r(codice: str | None, r36: str, r50: str) -> str:
    return f"D.Lgs. 50/2016, {r50}" if codice == R.C50 else f"D.Lgs. 36/2023, {r36}"


def verifiche(x: Modifica, c: Contratto, tutte: Iterable[Modifica], quadri: Quadri | None = None, oggi: date | None = None) -> list[Verifica]:
    """Le regole che riguardano la modifica [x]; [tutte]: il registro del contratto."""
    oggi = oggi or date.today()
    if c.codice is None:
        return [Verifica("codice", "Codice dei contratti", NON_VERIFICABILE,
                         "Il codice applicabile al contratto non è indicato o è precedente al 2016: AURA non ha regole. Scrivilo nella scheda del contratto.", "")]
    prima = precedenti(x, tutte)
    out: list[Verifica] = []
    out += _limiti(x, c, prima)
    out += _quinto(x, c, prima)
    out += _in_gara(x, c)
    out.append(_quadro(x, c, quadri))
    out += _procedura(x, c, oggi)
    return out


def _limiti(x: Modifica, c: Contratto, prima: list[Modifica]) -> list[Verifica]:
    netto, out = x.netto, []
    manca = _che_manca(netto, c.iniziale)
    if x.tipo in (SUPPLEMENTARE, IMPREVISTA):
        rif = _r(c.codice, "art. 120, comma 2", "art. 106, comma 7")
        titolo = "Aumento fino al 50% del contratto iniziale"
        if manca:
            out.append(Verifica("limite_50", titolo, NON_VERIFICABILE, manca, rif))
        else:
            p = percento(netto, c.iniziale)
            limite = c.iniziale * LIMITE_SINGOLA / 100
            testo = (f"L'aumento è {_e(netto)}, il {_p(p)} del contratto iniziale ({_e(c.iniziale)}); il limite è {_e(limite)}." if netto > 0
                     else "La modifica non aumenta il prezzo.")  # fmt: skip
            out.append(Verifica("limite_50", titolo, SUPERATA if netto > limite else RISPETTATA, testo + " Il limite vale per ciascuna modifica.", rif))
            altre = [m for m in prima if m.tipo in (SUPPLEMENTARE, IMPREVISTA)]
            insieme = _somma(altre) + netto
            if altre and insieme > limite:
                out.append(Verifica("limite_50_insieme", "Modifiche successive", NON_VERIFICABILE,
                                    f"Con le {len(altre)} precedenti dello stesso genere si arriva a {_e(insieme)}, il {_p(percento(insieme, c.iniziale))} del contratto iniziale. "
                                    "Il limite è per ciascuna, ma più modifiche non devono servire ad aggirare il codice: spiegalo nella relazione.", rif))  # fmt: skip
    if x.tipo == SOTTO_SOGLIA:
        rif = _r(c.codice, "art. 120, comma 3", "art. 106, comma 2")
        stesse = [m for m in prima if m.tipo == SOTTO_SOGLIA]
        n = len(stesse)
        if senza := _senza_importi(stesse):  # una precedente senza importi non vale zero
            manca = manca or senza
        insieme = None if netto is None or senza else abs(_somma(stesse) + netto)
        quante = f"Con {'la precedente' if n == 1 else f'le {n} precedenti'} dello stesso tipo il valore" if n else "Il valore"
        if insieme is None or c.soglia is None:
            out.append(Verifica("soglia", "Sotto la soglia europea", NON_VERIFICABILE, _SENZA_IMPORTI if netto is None else senza or "Manca la natura della prestazione nel contratto.", rif))
        else:
            out.append(Verifica("soglia", "Sotto la soglia europea", RISPETTATA if insieme < c.soglia else SUPERATA,
                                f"{quante} è {_e(insieme)}; la soglia alla data di avvio della procedura è {_e(c.soglia)}.", rif))
        limite = None if c.natura is None else LIMITE_LAVORI if c.natura == R.LAVORI else LIMITE_ALTRI
        titolo = f"Sotto il {_p(limite)} del contratto iniziale" if limite else "Sotto il 15% (lavori) o il 10% (servizi e forniture)"
        if manca or limite is None:
            out.append(Verifica("limite_valore", titolo, NON_VERIFICABILE, manca or "Manca la natura della prestazione nel contratto.", rif))
        else:
            massimo = c.iniziale * limite / 100
            out.append(Verifica("limite_valore", titolo, RISPETTATA if insieme < massimo else SUPERATA,
                                f"{quante} è {_e(insieme)}, il {_p(percento(insieme, c.iniziale))} del contratto iniziale ({_e(c.iniziale)}); deve restare sotto {_e(massimo)}.", rif))  # fmt: skip
    return out


def _quinto(x: Modifica, c: Contratto, prima: list[Modifica]) -> list[Verifica]:
    """Per ogni modifica che cambia l'importo, tranne le opzioni già comprese nel contratto."""
    if x.tipo in (OPZIONE, CONTRAENTE) or (x.netto == 0 and x.tipo != QUINTO):
        return []
    out = []
    rif = _r(c.codice, "art. 120, comma 9, e allegato II.14, art. 5, comma 6", "art. 106, comma 12")
    manca = _che_manca(x.netto, c.iniziale)
    contano = [m for m in prima if m.tipo not in (OPZIONE, CONTRAENTE)]
    if x.tipo == QUINTO:
        titolo = "Questa modifica entro il quinto"
        if manca or (senza := _senza_importi(m for m in prima if m.tipo != CONTRAENTE)):
            out.append(Verifica("quinto", titolo, NON_VERIFICABILE, manca or senza, rif))
        else:
            base = c.iniziale + _somma(prima)
            out.append(Verifica("quinto", titolo, RISPETTATA if abs(x.netto) <= base / 5 else SUPERATA,
                                f"Valore {_e(abs(x.netto))}; il quinto è {_e(cent(base / 5))}, calcolato sul contratto con le modifiche già intervenute ({_e(base)}).", rif))  # fmt: skip
    titolo = "Quinto dell'importo, tutte le modifiche insieme"
    if manca or _senza_importi(contano):
        out.append(Verifica("quinto_cumulato", titolo, NON_VERIFICABILE, manca or _senza_importi(contano), rif))
        return out
    insieme = _somma(contano) + x.netto
    oltre = abs(insieme) > c.iniziale / 5
    out.append(Verifica(
        "quinto_cumulato", titolo, SUPERATA if oltre else RISPETTATA,
        f"In tutto {_e(insieme)}, il {_p(percento(insieme, c.iniziale))} del contratto iniziale; il quinto è {_e(cent(c.iniziale / 5))}. "
        + ("Oltre il quinto l'impresa non è obbligata: serve il suo accordo in un atto aggiuntivo." if oltre else "Entro il quinto l'impresa non può chiedere la risoluzione, nei casi in cui il quinto è opponibile."), rif))  # fmt: skip
    return out


def _in_gara(x: Modifica, c: Contratto) -> list[Verifica]:
    if x.tipo == OPZIONE:
        rif, cosa = riferimento(OPZIONE, c.codice), "La clausola o l'opzione è scritta nei documenti di gara in modo chiaro, preciso e univoco"
    elif x.tipo == QUINTO and c.codice == R.C36:
        rif, cosa = riferimento(QUINTO, c.codice), "Il quinto è stabilito nei documenti di gara iniziali"
    else:
        return []
    esito = {True: RISPETTATA, False: SUPERATA}.get(x.prevista_in_gara, NON_VERIFICABILE)
    testo = {True: f"{cosa}: indicato dall'ufficio.", False: "L'ufficio ha indicato che i documenti di gara non la prevedono: serve un altro tipo di modifica."}.get(
        x.prevista_in_gara, f"{cosa}? AURA non lo sa: controlla e indicalo nella modifica.")  # fmt: skip
    return [Verifica("in_gara", "Prevista nei documenti di gara", esito, testo, rif)]


def _quadro(x: Modifica, c: Contratto, q: Quadri | None) -> Verifica:
    rif = _r(c.codice, "art. 120, comma 7" if x.tipo == NON_SOSTANZIALE else "allegato II.14, art. 5, commi 3 e 8", "art. 106")
    titolo = "Copertura nel quadro economico"
    if q is None or q.totale is None or q.totale_prima is None:
        return Verifica("quadro", titolo, NON_VERIFICABILE, "Collega la versione «variante» del quadro economico: AURA confronta il totale con la versione precedente."
                        if q is None else "Il quadro collegato non ha importi completi o non c'è una versione precedente.", rif)  # fmt: skip
    piu = q.totale - q.totale_prima
    return Verifica("quadro", titolo, SUPERATA if piu > 0 else RISPETTATA,
                    f"Il quadro passa da {_e(q.totale_prima)} a {_e(q.totale)}: servono altri {_e(piu)}." if piu > 0
                    else f"Il totale del quadro resta entro {_e(q.totale_prima)}: la modifica si paga con le somme già previste.", rif)  # fmt: skip


def _procedura(x: Modifica, c: Contratto, oggi: date) -> list[Verifica]:
    out = []
    rif = _r(c.codice, "art. 120, comma 13", "art. 106, comma 1")
    if x.decisa and x.data_approvazione and x.con_atto:
        out.append(Verifica("autorizzazione", "Autorizzazione", RISPETTATA, f"Approvata il {_g(x.data_approvazione)}, con l'atto collegato.", rif))
    elif x.stato != RESPINTA:
        mancano = ", ".join(t for t, c_e in (("lo stato «approvata»", x.decisa), ("la data", x.data_approvazione), ("l'atto collegato", x.con_atto)) if not c_e)
        out.append(Verifica("autorizzazione", "Autorizzazione", NON_VERIFICABILE, f"Da completare: {mancano}. La modifica va autorizzata prima di eseguirla.", rif))
    if x.nuovi_prezzi:
        out.append(Verifica("nuovi_prezzi", "Nuovi prezzi", NON_VERIFICABILE,
                            f"{x.nuovi_prezzi} nuov{'o prezzo' if x.nuovi_prezzi == 1 else 'i prezzi'}: vanno concordati fra direttore dei lavori e impresa e approvati prima di contabilizzarli. AURA non vede il verbale.",
                            "D.M. 49/2018, art. 8" if c.codice == R.C50 else "D.Lgs. 36/2023, allegato II.14, art. 5, commi 7 e 8"))  # fmt: skip
    if x.errore_progetto:
        out.append(Verifica("errore_progetto", "Errore od omissione del progetto", NON_VERIFICABILE,
                            "Verifica l'errore in contraddittorio con il progettista e l'impresa, e valuta la responsabilità del progettista." if c.codice == R.C36
                            else "Un errore del progetto si corregge senza gara solo entro i limiti delle modifiche di valore limitato; valuta la responsabilità del progettista.",
                            _r(c.codice, "art. 120, comma 15-bis", "art. 106, commi 2, 9 e 10")))  # fmt: skip
    if not x.decisa:
        return out
    if x.tipo in (SUPPLEMENTARE, IMPREVISTA):
        rif = _r(c.codice, "art. 120, comma 14", "art. 106, comma 5")
        dove = {False: "a livello nazionale", True: "sulla Gazzetta ufficiale dell'Unione europea"}.get(c.sopra_soglia, "a livello europeo o nazionale, secondo la soglia")
        out.append(Verifica("pubblicazione", "Avviso della modifica", RISPETTATA if x.data_pubblicazione else NON_VERIFICABILE,
                            f"Pubblicato il {_g(x.data_pubblicazione)}." if x.data_pubblicazione else f"Da pubblicare {dove}: scrivi la data quando è fatto.", rif))  # fmt: skip
    out += _anac(x, c, oggi)
    return out


def _anac(x: Modifica, c: Contratto, oggi: date) -> list[Verifica]:
    out = []
    if c.codice == R.C36:
        out.append(Verifica("anac", "Comunicazione ad ANAC", RISPETTATA if x.data_anac else NON_VERIFICABILE,
                            f"Comunicata il {_g(x.data_anac)}." if x.data_anac
                            else "Da comunicare con la piattaforma di approvvigionamento digitale: scrivi la data quando è fatto. Il testo vigente non indica un termine in giorni.",
                            "D.Lgs. 36/2023, art. 120, comma 15, e allegato II.14, art. 5, comma 11"))  # fmt: skip
    elif x.tipo in (SUPPLEMENTARE, SOTTO_SOGLIA):
        out.append(_entro("anac", "Comunicazione ad ANAC", x.data_sottoscrizione or x.data_approvazione, x.data_anac, oggi, "D.Lgs. 50/2016, art. 106, comma 8",
                          " In ritardo è prevista una sanzione da 50 a 200 euro al giorno."))
    elif x.tipo == IMPREVISTA:
        out.append(_entro("anac", "Comunicazione all'Osservatorio", x.data_approvazione, x.data_anac, oggi, "D.Lgs. 50/2016, art. 106, comma 14", ""))
    if x.tipo == IMPREVISTA and c.sopra_soglia is not False:
        rif = _r(c.codice, "allegato II.14, art. 5, comma 12", "art. 106, comma 14")
        titolo = "Documenti della variante ad ANAC"
        p = percento(abs(x.netto), c.iniziale) if x.netto is not None else None
        if c.sopra_soglia is None or p is None:
            out.append(Verifica("anac_documenti", titolo, NON_VERIFICABILE,
                                "Dovuti se il contratto è pari o sopra la soglia europea e la variante supera il 10%: mancano importi o natura per dirlo.", rif))
        elif abs(x.netto) > c.iniziale * LIMITE_ANAC / 100:
            out.append(_entro("anac_documenti", titolo, x.data_approvazione, x.data_anac_documenti, oggi, rif,
                              f" Contratto sopra soglia e variante del {_p(p)}: progetto esecutivo, atto di validazione e relazione del RUP."))
    return out


def _entro(codice: str, titolo: str, da: date | None, fatta: date | None, oggi: date, rif: str, altro: str) -> Verifica:
    if da is None:
        return Verifica(codice, titolo, NON_VERIFICABILE, f"Entro {GIORNI_ANAC} giorni dall'approvazione, che non ha una data." + altro, rif)
    entro = da + timedelta(days=GIORNI_ANAC)
    if fatta:
        return Verifica(codice, titolo, RISPETTATA if fatta <= entro else SUPERATA, f"Fatta il {_g(fatta)}, il termine era il {_g(entro)}." + altro, rif, entro)
    if oggi > entro:
        return Verifica(codice, titolo, SUPERATA, f"Il termine era il {_g(entro)} e la data dell'invio non è scritta." + altro, rif, entro)
    return Verifica(codice, titolo, NON_VERIFICABILE, f"Da fare entro il {_g(entro)}." + altro, rif, entro)


def _che_manca(netto: Decimal | None, iniziale: Decimal | None) -> str | None:
    if netto is None:
        return _SENZA_IMPORTI
    return "Manca l'importo del contratto." if iniziale is None or iniziale <= 0 else None


def _e(v: Decimal | None) -> str:
    return f"{euro(v)} €"


def _p(v: Decimal | None) -> str:
    return "" if v is None else f"{euro(v)}%".replace(",00%", "%")


def _g(v: date) -> str:
    return f"{v:%d/%m/%Y}"


def peggiore(elenco: Iterable[Verifica]) -> str:
    esiti = {v.esito for v in elenco}
    return next((e for e in (SUPERATA, NON_VERIFICABILE) if e in esiti), RISPETTATA)


# --------------------------------------------------------------------------- importi dal raffronto dei computi


@dataclass
class Raffronto:
    righe: list[F.Riga]
    lordo_piu: Decimal = ZERO
    lordo_meno: Decimal = ZERO
    sicurezza_piu: Decimal = ZERO  # già compresa nei lordi, non si ribassa
    sicurezza_meno: Decimal = ZERO
    in_piu: Decimal | None = None  # netti; None senza il ribasso
    in_meno: Decimal | None = None
    nuove: list[F.Riga] = field(default_factory=list)
    senza_importo: list[str] = field(default_factory=list)


def raffronta(prima: DocumentoXpwe, dopo: DocumentoXpwe, ribasso: Decimal | None) -> Raffronto:
    """Il raffronto di Computi e SAL e, dal [ribasso], gli importi netti in più e in meno. Le voci di sicurezza non si ribassano."""
    r = Raffronto(F.raffronta(prima, dopo))
    lati = [([v for v in x.voci if not x.di_sicurezza(v)], [v for v in x.voci if x.di_sicurezza(v)]) for x in (prima, dopo)]
    lavori = F.totali(F.raffronta(prima, dopo, lati[0][0], lati[1][0]))
    sicurezza = F.totali(F.raffronta(prima, dopo, lati[0][1], lati[1][1]))
    r.lordo_piu, r.lordo_meno = lavori["in_piu"] + sicurezza["in_piu"], lavori["in_meno"] + sicurezza["in_meno"]
    r.sicurezza_piu, r.sicurezza_meno = sicurezza["in_piu"], sicurezza["in_meno"]
    if ribasso is not None:
        r.in_piu = lavori["in_piu"] - cent(lavori["in_piu"] * ribasso / 100) + sicurezza["in_piu"]
        r.in_meno = lavori["in_meno"] - cent(lavori["in_meno"] * ribasso / 100) + sicurezza["in_meno"]
    r.nuove = [x for x in r.righe if x.stato == F.NUOVA]
    for nome, x in (("prima", prima), ("dopo", dopo)):
        if n := sum(x.importo(v) is None for v in x.voci):
            r.senza_importo.append(f"Nel computo «{nome}» {n} voci non hanno quantità o prezzo: non sono nei totali.")
    return r


# --------------------------------------------------------------------------- registro e Contabilità


def riepilogo(tutte: Iterable[Modifica], iniziale: Decimal | None) -> dict[str, Any]:
    vive = [m for m in tutte if m.stato != RESPINTA]
    decise, firmate = [m for m in vive if m.decisa], [m for m in vive if m.stato == SOTTOSCRITTA]
    totale = _somma(decise)
    return {"iniziale": iniziale, "approvate": totale, "sottoscritte": _somma(firmate), "in_istruttoria": _somma(m for m in vive if not m.decisa),
            "aggiornato": None if iniziale is None else iniziale + totale, "percentuale": percento(totale, iniziale),
            "senza_importo": [m.numero for m in decise if m.netto is None]}  # fmt: skip


def confronto(registro: Mapping[str, Any], contabilita: Decimal | None, fonte: str | None, tolleranza: Decimal) -> dict[str, Any]:
    """Le modifiche del registro contro quelle che la Contabilità conosce (quadro di variante o voce a mano). Non si sommano mai."""
    approvate, firmate = registro["approvate"], registro["sottoscritte"]
    if registro["senza_importo"]:
        return {"esito": NON_VERIFICABILE, "testo": f"Mancano gli importi delle modifiche n. {', '.join(map(str, registro['senza_importo']))}."}
    if contabilita is None:
        return {"esito": NON_VERIFICABILE, "testo": "Il contratto non ha un importo in AURA."}
    for quale, nome in ((firmate, "sottoscritte"), (approvate, "approvate")):
        if abs(quale - contabilita) <= tolleranza:
            return {"esito": "uguali", "testo": "Nessuna modifica approvata, e in Contabilità non ce ne sono." if not approvate and not contabilita
                    else f"Le modifiche {nome} ({_e(quale)}) coincidono con la Contabilità ({fonte})."}  # fmt: skip
    if not contabilita:
        return {"esito": "diversi", "testo": f"Le modifiche approvate valgono {_e(approvate)}, ma in Contabilità non c'è ancora una variante: "
                                             "prepara la versione «variante» del quadro economico."}  # fmt: skip
    return {"esito": "diversi", "testo": f"Nel registro {_e(approvate)} approvate, in Contabilità {_e(contabilita)} ({fonte}): controlla quale importo è giusto."}


def gia_nel_registro(voce: Mapping[str, Any], tutte: Iterable[Modifica]) -> int | None:
    """Il numero della modifica che la voce scritta a mano nel Riepilogo ripete: stesso importo, e stesso numero o stessa data."""
    numero = str(voce.get("numero") or "").strip().lower().lstrip("n.° 0")
    for m in tutte:
        if m.stato == RESPINTA or m.netto is None or m.netto != voce["importo"]:
            continue
        if (numero and numero == str(m.numero)) or (voce.get("data") and voce["data"] in (m.data_approvazione, m.data_sottoscrizione)):
            return m.numero
    return None
