"""Verbali e ordini di servizio di un contratto (Procedimento → Esecuzione): tipi, testi di partenza, controlli. Modulo puro.

Un verbale si **registra** (dati e file di quello fatto dal direttore dei lavori) o si **compila** in AURA da un testo di partenza con i dati
del contratto. AURA non firma: il documento si firma fuori e si ricarica.

Riferimenti (letti il 31/12/2026, vedi progettazione/aura_esecuzione.md): D.Lgs. 36/2023, art. 121 e allegato II.14, artt. 1, 3 e 8; per i
contratti del codice precedente D.Lgs. 50/2016, art. 107, e D.M. 49/2018, art. 5. I controlli avvisano, non bloccano."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from common.contratti.precompilazione import testo_del_tipo
from common.esecuzione import termini as T
from common.odt import SEGNAPOSTO, segnaposto_non_compilati

ORDINE, CONSTATAZIONE, ALTRO = "ordine_servizio", "constatazione", "altro"
C36, C50 = "36/2023", "50/2016"
MASSIMO_TESTO = 60_000


@dataclass(frozen=True)
class Tipo:
    nome: str
    fase: str  # common/fasi_contratti.py: cartella in cui va il file
    titolo: str  # titolo del documento, con i segnaposto {{dei_lavori}}
    modalita: Mapping[str, str] = field(default_factory=dict)
    norma: str | None = None  # D.Lgs. 36/2023
    norma_50: str | None = None


TIPI: dict[str, Tipo] = {
    T.CONSEGNA: Tipo("Consegna", "47", "Verbale di consegna {{dei_lavori}}",
                     {T.TOTALE: "Totale", T.PARZIALE: "Parziale", T.URGENZA: "In via d'urgenza"},
                     "D.Lgs. 36/2023, art. 121, comma 9, e allegato II.14, art. 3", "D.Lgs. 50/2016, art. 107, comma 5, e D.M. 49/2018, art. 5"),
    T.SOSPENSIONE: Tipo("Sospensione", "53", "Verbale di sospensione {{dei_lavori}}", {T.TOTALE: "Totale", T.PARZIALE: "Parziale"},
                        "D.Lgs. 36/2023, art. 121, e allegato II.14, art. 8", "D.Lgs. 50/2016, art. 107"),
    T.RIPRESA: Tipo("Ripresa", "53", "Verbale di ripresa {{dei_lavori}}", {}, "D.Lgs. 36/2023, art. 121, comma 4, e allegato II.14, art. 8, comma 3",
                    "D.Lgs. 50/2016, art. 107"),
    T.PROROGA: Tipo("Proroga concessa", "52", "Concessione di proroga del termine", {}, "D.Lgs. 36/2023, art. 121, comma 8", "D.Lgs. 50/2016, art. 107, comma 5"),
    ORDINE: Tipo("Ordine di servizio", "48", "Ordine di servizio", {}, "D.Lgs. 36/2023, allegato II.14, art. 1, comma 2, lettera e)"),
    T.ULTIMAZIONE: Tipo("Ultimazione", "54", "Certificato di ultimazione {{dei_lavori}}", {},
                        "D.Lgs. 36/2023, art. 121, comma 9, e allegato II.14, art. 1, comma 2, lettera t)", "D.Lgs. 50/2016, art. 107, comma 5"),
    CONSTATAZIONE: Tipo("Constatazione", "48", "Verbale di constatazione"),
    ALTRO: Tipo("Altro verbale", "48", "Verbale"),
}  # fmt: skip


def norma(tipo: str, codice: str | None) -> str | None:
    """Il riferimento del tipo per il codice del contratto; None se il codice non è noto o il riferimento non è verificato."""
    t = TIPI[tipo]
    return t.norma if codice == C36 else t.norma_50 if codice == C50 else None


def chiave_testo(tipo: str, modalita: str | None) -> str:
    return f"{tipo}.{modalita}" if modalita else tipo


def chiave_numero(contratto_id: int, tipo: str, numero: int) -> str:
    return f"{contratto_id}:{tipo}:{numero}"


def modalita_valida(tipo: str, modalita: str | None) -> bool:
    ammesse = TIPI[tipo].modalita
    return modalita in ammesse if ammesse else not modalita


# --------------------------------------------------------------------------- testi di partenza

_PREMESSA = "L'anno {{anno}}, il giorno {{giorno}}, presso {{luogo}}, il {{direttore}} {{direttore_nome}}, alla presenza di {{rappresentante}} per l'operatore economico {{operatore_economico}},"
_CHIUSURA = "Il presente verbale è letto, confermato e sottoscritto dalle parti."

TESTI: dict[str, str] = {
    "consegna.totale": f"""{_PREMESSA}

PREMESSO CHE

- il contratto è stato stipulato il {{{{data_contratto}}}} per l'importo di euro {{{{importo_contratto}}}};
- il RUP ha disposto la consegna;

procede alla consegna {{{{dei_lavori}}}}. Eseguiti i riscontri sul posto, si dà atto che:

- le condizioni dei luoghi e le operazioni eseguite (tracciamenti, misure, capisaldi) sono: {{{{condizioni_luoghi}}}};
- le aree, i locali e i mezzi messi a disposizione dell'esecutore sono: {{{{aree_consegnate}}}};
- l'area oggetto della consegna è libera da persone e cose e lo stato attuale consente l'avvio e la prosecuzione {{{{dei_lavori}}}}.

Il termine contrattuale di {{{{durata_giorni}}}} giorni naturali e consecutivi decorre dalla data del presente verbale: {{{{i_lavori}}}} si concludono entro il {{{{termine}}}}.

L'esecutore dichiara: {{{{dichiarazioni_esecutore}}}}.

{_CHIUSURA}""",
    "consegna.parziale": f"""{_PREMESSA}

PREMESSO CHE

- il contratto è stato stipulato il {{{{data_contratto}}}} per l'importo di euro {{{{importo_contratto}}}};
- non è possibile consegnare subito tutte le aree e i locali per il seguente motivo: {{{{motivo}}}};

procede alla consegna parziale {{{{dei_lavori}}}}, limitata a: {{{{aree_consegnate}}}}.

Restano da consegnare: {{{{aree_da_consegnare}}}}.

Si dà atto che l'area consegnata è libera da persone e cose. L'esecutore presenta un programma di esecuzione che dà la precedenza alle lavorazioni realizzabili nelle aree disponibili.

Il termine contrattuale di {{{{durata_giorni}}}} giorni naturali e consecutivi decorre dalla data dell'ultimo verbale di consegna parziale.

L'esecutore dichiara: {{{{dichiarazioni_esecutore}}}}.

{_CHIUSURA}""",
    "consegna.urgenza": f"""{_PREMESSA}

PREMESSO CHE

- il contratto non è ancora stato stipulato e il RUP ha autorizzato l'esecuzione in via d'urgenza con {{{{riferimento}}}};
- le ragioni dell'urgenza sono: {{{{motivo}}}};

procede alla consegna in via d'urgenza. Le lavorazioni da eseguire immediatamente, comprese le opere provvisionali, sono: {{{{lavorazioni_urgenti}}}}.

Si dà atto che l'area consegnata è libera da persone e cose.

L'esecutore dichiara: {{{{dichiarazioni_esecutore}}}}.

{_CHIUSURA}""",
    "sospensione.totale": f"""{_PREMESSA}

VISTO il verbale di consegna del {{{{consegna}}}};

ordina la sospensione {{{{dei_lavori}}}} dal {{{{giorno}}}} per il seguente motivo: {{{{motivo}}}}.

Si dà atto che:

- lo stato di avanzamento {{{{dei_lavori}}}} è: {{{{stato_avanzamento}}}};
- le opere la cui esecuzione resta interrotta e le cautele adottate perché alla ripresa possano continuare senza eccessivi oneri sono: {{{{cautele}}}};
- la forza lavoro e i mezzi d'opera presenti in cantiere sono: {{{{presenti_cantiere}}}}.

Cessata la causa della sospensione, il RUP dispone la ripresa e indica il nuovo termine contrattuale.

L'esecutore dichiara: {{{{dichiarazioni_esecutore}}}}.

{_CHIUSURA}""",
    "sospensione.parziale": f"""{_PREMESSA}

VISTO il verbale di consegna del {{{{consegna}}}};

ordina la sospensione parziale {{{{dei_lavori}}}} dal {{{{giorno}}}} per il seguente motivo: {{{{motivo}}}}.

La sospensione riguarda soltanto: {{{{parti_sospese}}}}. L'esecutore prosegue le parti eseguibili.

Si dà atto che:

- lo stato di avanzamento {{{{dei_lavori}}}} è: {{{{stato_avanzamento}}}};
- le cautele adottate per la ripresa sono: {{{{cautele}}}};
- la forza lavoro e i mezzi d'opera presenti in cantiere sono: {{{{presenti_cantiere}}}}.

L'esecutore dichiara: {{{{dichiarazioni_esecutore}}}}.

{_CHIUSURA}""",
    "ripresa": f"""{_PREMESSA}

PREMESSO CHE

- l'esecuzione è sospesa dal {{{{sospensione_data}}}};
- le cause della sospensione sono cessate e il RUP ha disposto la ripresa con {{{{riferimento}}}};

dispone la ripresa {{{{dei_lavori}}}} dal {{{{giorno}}}}.

La sospensione è durata {{{{giorni_sospensione}}}} giorni. Il nuovo termine contrattuale è il {{{{termine}}}}.

L'esecutore dichiara: {{{{dichiarazioni_esecutore}}}}.

{_CHIUSURA}""",
    "proroga": """Il RUP {{rup}},

VISTA la richiesta di proroga presentata da {{operatore_economico}} con {{riferimento}};

SENTITO il {{direttore}} {{direttore_nome}};

CONSIDERATO CHE il ritardo dipende da cause non imputabili all'esecutore: {{motivo}};

CONCEDE

una proroga di {{giorni}} giorni naturali e consecutivi. Il nuovo termine contrattuale è il {{termine}}.""",
    ORDINE: """Il {{direttore}} {{direttore_nome}}

ORDINA

a {{operatore_economico}} quanto segue: {{disposizioni}}.

Motivazione: {{motivo}}.

Termine per l'esecuzione: {{termine_ordine}}.

Il presente ordine di servizio è comunicato al RUP {{rup}}.""",
    T.ULTIMAZIONE: f"""{_PREMESSA}

VISTO il verbale di consegna del {{{{consegna}}}};

VISTA la comunicazione di ultimazione dell'esecutore: {{{{riferimento}}}};

eseguiti i necessari accertamenti in contraddittorio

CERTIFICA

che l'ultimazione {{{{dei_lavori}}}} è avvenuta il {{{{giorno}}}}. Il termine contrattuale aggiornato è il {{{{termine}}}}.

Lavorazioni di piccola entità ancora da completare e termine assegnato: {{{{piccole_lavorazioni}}}}.

{_CHIUSURA}""",
    CONSTATAZIONE: f"""{_PREMESSA}

ha constatato quanto segue: {{{{fatti}}}}.

Le parti dichiarano: {{{{dichiarazioni_esecutore}}}}.

{_CHIUSURA}""",
    ALTRO: f"""{_PREMESSA}

dà atto di quanto segue: {{{{fatti}}}}.

{_CHIUSURA}""",
}  # fmt: skip

ETICHETTE = {
    "luogo": "luogo", "direttore_nome": "nome del direttore dei lavori o dell'esecuzione", "rappresentante": "chi rappresenta l'operatore",
    "operatore_economico": "operatore economico", "data_contratto": "data del contratto", "importo_contratto": "importo del contratto",
    "condizioni_luoghi": "condizioni dei luoghi", "aree_consegnate": "aree consegnate", "aree_da_consegnare": "aree da consegnare",
    "durata_giorni": "durata in giorni", "termine": "termine contrattuale", "dichiarazioni_esecutore": "dichiarazioni dell'esecutore",
    "motivo": "motivo", "riferimento": "atto o lettera di riferimento", "lavorazioni_urgenti": "lavorazioni urgenti", "consegna": "data della consegna",
    "stato_avanzamento": "stato di avanzamento", "cautele": "opere interrotte e cautele", "presenti_cantiere": "persone e mezzi in cantiere",
    "parti_sospese": "parti sospese", "sospensione_data": "data della sospensione", "giorni_sospensione": "giorni di sospensione", "rup": "nome del RUP",
    "giorni": "giorni di proroga", "disposizioni": "che cosa si ordina", "termine_ordine": "termine per l'esecuzione", "fatti": "fatti constatati",
    "piccole_lavorazioni": "lavorazioni da completare",
}  # fmt: skip


def parole(lavori: bool) -> dict[str, str]:
    """Lavori o servizi e forniture: il direttore e le prestazioni cambiano nome."""
    return ({"direttore": "direttore dei lavori", "dei_lavori": "dei lavori", "i_lavori": "i lavori"} if lavori else
            {"direttore": "direttore dell'esecuzione", "dei_lavori": "delle prestazioni", "i_lavori": "le prestazioni"})  # fmt: skip


def riempi(testo: str, valori: Mapping[str, Any]) -> str:
    """Sostituisce i segnaposto; quello senza valore resta come [[campo]], da completare."""

    def uno(m) -> str:
        v = valori.get(m.group(1))
        scritto = str(v) if isinstance(v, int) and not isinstance(v, bool) else testo_del_tipo("testo", v)
        return scritto or f"[[{m.group(1)}]]"

    return SEGNAPOSTO.sub(uno, testo)


def componi(tipo: str, modalita: str | None, valori: Mapping[str, Any], lavori: bool, testo_ente: str | None = None) -> dict[str, Any]:
    """Titolo e testo con i dati noti. `mancanti`: quello che resta da scrivere, in parole."""
    noti = {**valori, **parole(lavori)}
    testo = riempi(testo_ente or TESTI[chiave_testo(tipo, modalita)], noti)
    return {"titolo": riempi(TIPI[tipo].titolo, noti), "testo": testo, "mancanti": [ETICHETTE.get(m, m) for m in da_completare(testo)]}


def da_completare(testo: str | None) -> list[str]:
    return list(dict.fromkeys(segnaposto_non_compilati(testo or "")))


def documento(titolo: str, numero: int, data: date, oggetto: str, testo: str, contratto: Mapping[str, Any], firmatari: Iterable[Mapping[str, Any]],
              riferimento_norma: str | None = None) -> tuple[dict[str, str], list[str]]:  # fmt: skip
    """(parti della carta intestata, capoversi da completare che si evidenziano)."""
    righe = [f"Contratto: {contratto['codice']} – {contratto['titolo']}"]
    righe += [f"{nome}: {v}" for nome, v in (("CIG", contratto.get("cig")), ("CUP", contratto.get("cup")), ("Operatore economico", contratto.get("operatore")),
                                             ("Ordine di lavoro", contratto.get("ordine"))) if v]  # fmt: skip
    righe += [f"Numero {numero} del {data:%d/%m/%Y}", f"Oggetto: {oggetto}"]
    if riferimento_norma:
        righe.append(f"Riferimento: {riferimento_norma}")
    firme = [f"{f.get('ruolo') or 'Firma'}: {f.get('nome') or ''}".rstrip(": ") + "  ______________________________" for f in firmatari]
    parti = {"intestazione": titolo, "preambolo": "\n".join(righe), "dispositivo": testo, "chiusura": "\n\n".join(firme) or "Firme  ______________________________"}
    return parti, [r for r in testo.split("\n") if "[[" in r]


# --------------------------------------------------------------------------- controlli

ERRORE, ATTENZIONE, INFO = "errore", "attenzione", "info"
LIMITE_SOSPENSIONE_MESI = 6  # D.Lgs. 36/2023, art. 121, comma 5: un quarto della durata o comunque sei mesi complessivi
QUOTA_SOSPENSIONE = 4
NORMA_SOSPENSIONE = "D.Lgs. 36/2023, art. 121, commi 5 e 7"


def limite_sospensione(durata: int | None) -> tuple[int, str]:
    """Giorni complessivi oltre i quali la sospensione ha conseguenze, e perché. Sei mesi si contano come 182 giorni."""
    mesi = 182
    quarto = durata // QUOTA_SOSPENSIONE if durata else None
    if quarto is not None and quarto < mesi:
        return quarto, "un quarto della durata"
    return mesi, "sei mesi complessivi"


def controlli(verbali: Iterable[Any], t: T.Termini, oggi: date) -> list[dict[str, Any]]:
    """Avvisi sui verbali (bozze comprese, annullati no). Nessuno impedisce di salvare o registrare."""
    vivi = sorted((v for v in verbali if v.stato != "annullato"), key=lambda v: (v.data, v.numero))
    esiti: list[dict[str, Any]] = []

    def di(livello: str, testo: str, v: Any = None, norma_: str | None = None) -> None:
        esiti.append({"livello": livello, "testo": testo, "verbale_id": v.id if v is not None else None, "norma": norma_})

    def nome(v: Any) -> str:
        return f"{TIPI[v.tipo].nome} n. {v.numero}"

    totali = [v for v in vivi if v.tipo == T.CONSEGNA and v.modalita == T.TOTALE]
    for v in totali[1:]:
        di(ERRORE, f"{nome(v)}: c'è già una consegna totale il {totali[0].data:%d/%m/%Y}. Il termine decorre da quella", v)
    for v in vivi:
        if v.tipo == T.CONSEGNA and v.modalita != T.TOTALE and totali and v.data > totali[0].data:
            di(ATTENZIONE, f"{nome(v)}: è dopo la consegna totale del {totali[0].data:%d/%m/%Y}", v)
        if v.data > oggi:
            di(ATTENZIONE, f"{nome(v)}: la data è nel futuro", v)
        if t.consegna and v.data < t.consegna and v.tipo not in (T.CONSEGNA, CONSTATAZIONE, ALTRO, ORDINE):
            di(ERRORE, f"{nome(v)}: è prima della consegna del {t.consegna:%d/%m/%Y}", v)
        if t.ultimazione and v.data > t.ultimazione and v.tipo in (T.SOSPENSIONE, T.RIPRESA, T.PROROGA, T.CONSEGNA):
            di(ATTENZIONE, f"{nome(v)}: è dopo l'ultimazione del {t.ultimazione:%d/%m/%Y}", v)
        if v.tipo == T.PROROGA and not v.giorni:
            di(ATTENZIONE, f"{nome(v)}: mancano i giorni concessi", v)
        if v.stato == "registrato" and not v.firmato_percorso:
            di(INFO, f"{nome(v)}: manca il file firmato", v)
        if v.stato == "bozza" and (n := len(da_completare(v.testo))):
            di(INFO, f"{nome(v)}: nel testo {'resta 1 punto' if n == 1 else f'restano {n} punti'} da completare, fra doppie parentesi quadre", v)

    legate = T.coppie(vivi)
    chiuse = {r.id for _, r in legate if r is not None}
    for v in vivi:
        if v.tipo == T.RIPRESA and v.id not in chiuse:
            di(ERRORE, f"{nome(v)}: non c'è una sospensione aperta a quella data", v)
    aperte = [s for s, r in legate if r is None and s.stato == "registrato"]
    for s in aperte[1:]:
        di(ATTENZIONE, f"{nome(s)}: ce n'è un'altra ancora aperta. I giorni in comune si contano una volta", s)
    for s in aperte:
        if t.ultimazione:
            di(ERRORE, f"{nome(s)}: i lavori risultano ultimati, ma manca la ripresa", s)
    limite, perche = limite_sospensione(t.durata_giorni)
    sospesi = T.giorni_sospesi(t.sospensioni, t.consegna, None if t.ultimazione else oggi)
    if sospesi > limite:
        di(ATTENZIONE, f"Sospensioni per {sospesi} giorni, oltre {perche} ({limite}): l'esecutore può chiedere la risoluzione. Se è superato un quarto del tempo "
                       "contrattuale, il RUP avvisa l'ANAC", aperte[-1] if aperte else None, NORMA_SOSPENSIONE)  # fmt: skip
    if aperte and t.durata_giorni is None and not t.ultimazione:
        di(INFO, "Senza la durata in giorni AURA controlla la sospensione solo sul limite di sei mesi", aperte[-1], NORMA_SOSPENSIONE)
    if t.scadenza and t.ultimazione and t.ultimazione > t.scadenza:
        ritardo = (t.ultimazione - t.scadenza).days
        di(ATTENZIONE, f"Ultimazione il {t.ultimazione:%d/%m/%Y}, {ritardo} giorn{'o' if ritardo == 1 else 'i'} dopo la scadenza del {t.scadenza:%d/%m/%Y}. "
                       "La penale non si calcola qui", next((v for v in reversed(vivi) if v.tipo == T.ULTIMAZIONE), None))  # fmt: skip

    # il termine scritto nel verbale contro il conto di AURA, con i soli fatti registrati fino a quel verbale
    if t.consegna and t.durata_giorni and t.fonti.get("sospensione") != T.SCHEDA and t.fonti.get("proroga") != T.SCHEDA:
        registrati = [v for v in vivi if v.stato == "registrato"]
        for i, v in enumerate(registrati):
            if v.nuovo_termine is None:
                continue
            fino = T.calcola(registrati[: i + 1], t.durata_giorni)
            if fino.consegna is None:
                fino.scadenza = t.consegna + timedelta(days=t.durata_giorni + fino.giorni_sospensione + fino.giorni_proroga)
            if fino.scadenza and fino.scadenza != v.nuovo_termine:
                di(ATTENZIONE, f"{nome(v)}: il termine scritto è {v.nuovo_termine:%d/%m/%Y}, il conto di AURA dà {fino.scadenza:%d/%m/%Y}", v)
    ordine = {ERRORE: 0, ATTENZIONE: 1, INFO: 2}
    return sorted(esiti, key=lambda e: ordine[e["livello"]])


# --------------------------------------------------------------------------- date per la scheda CRE e collaudo

CAMPI_SCHEDA = {"data_consegna": ("Consegna", "consegna", "consegna"), "data_ultimazione": ("Ultimazione", "ultimazione", "ultimazione"),
                "giorni_sospensione": ("Giorni di sospensione", "giorni_sospensione", "sospensione"),
                "giorni_proroga": ("Giorni di proroga", "giorni_proroga", "proroga")}  # fmt: skip


def da_riportare(t: T.Termini, dati: Any) -> list[dict[str, Any]]:
    """I valori dei verbali che la scheda «CRE e collaudo» non ha o ha diversi. Si propongono: li scrive l'utente."""
    righe = []
    for campo, (nome, attributo, fonte) in CAMPI_SCHEDA.items():
        if t.fonti.get(fonte) != T.VERBALE:
            continue
        proposto, attuale = getattr(t, attributo), getattr(dati, campo, None) if dati is not None else None
        if proposto != attuale and not (proposto == 0 and attuale is None):
            righe.append({"campo": campo, "nome": nome, "attuale": attuale, "proposto": proposto})
    return righe
