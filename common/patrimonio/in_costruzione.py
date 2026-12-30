"""Sedi e padiglioni in costruzione (migrazioni 0231 e 0232; progettazione/aura_sedi_costruzione.md).

Una sede in costruzione si usa in tutte le pagine di AURA come le altre, ma non entra nelle rendicontazioni e nei documenti
ufficiali verso l'esterno, e con lei tutto ciò che le è collegato (padiglioni, impianti, contatori, attività, catasto...). Un
padiglione in costruzione in una sede in uso fa lo stesso per sé e per ciò che è collegato a lui; la sede resta dentro.

Questo è l'unico punto che lo decide:
- [esclusioni] legge sedi e padiglioni in costruzione e dà un oggetto [Esclusioni]: `tiene(sede_id, padiglione_id)` o
  `filtra(righe)`; ricorda quelli che ha tolto davvero, così la pagina può dirlo (`come_dict()`); nel documento ufficiale non se
  ne parla;
- [condizione] è la stessa regola in SQL, per le colonne che contengono l'id della sede e del padiglione;
- [rendicontabile] è la stessa regola su una sede (e un padiglione) già letti con scrittura.seleziona.
Un dato che c'è solo per la sede intera (superficie, posti letto) non si scompone: resta com'è.

[RENDICONTAZIONI] è l'elenco delle uscite conosciute con la decisione presa: chi ne aggiunge una la scrive qui e nel documento
(common/tests/test_sedi_costruzione.py controlla che la usi). Se le colonne non ci sono ancora, niente è in costruzione.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import and_, or_, select, true

from common.dati_ente.db import ha_colonna
from common.dati_ente.modelli import Padiglione, Sede

CAMPO, FINE = "in_costruzione", "fine_lavori_prevista"
SUFFISSO = " (in costruzione)"  # dopo il nome della sede o del padiglione nelle scelte
NOTA = ("Sede in costruzione: si usa in tutte le pagine di AURA, ma non entra nelle rendicontazioni e nei documenti ufficiali "
        "(trasparenza, ARERA, Regione, documento di strategia antincendio...) finché resta segnata così.")  # fmt: skip
NOTA_PADIGLIONE = ("Padiglione in costruzione: si usa in tutte le pagine di AURA, ma lui e ciò che gli è collegato non entrano nelle "
                   "rendicontazioni e nei documenti ufficiali; la sede ci resta. I dati della sede intera (superficie) non cambiano.")  # fmt: skip


class RegolaViolata(ValueError):
    """Segno non ammesso (messaggio per l'utente)."""


def segnata(o: Any) -> bool:
    """La sede o il padiglione è in costruzione. Vale per oggetti letti con le loro colonne (scrittura.seleziona) e per i
    dizionari; una colonna non letta o assente nel database vale no."""
    if isinstance(o, dict):
        return bool(o.get(CAMPO))
    # __dict__ e non getattr: una colonna non letta di un oggetto dell'ORM solleverebbe un errore
    return bool(getattr(o, "__dict__", {}).get(CAMPO))


def rendicontabile(sede: Any, padiglione: Any = None) -> bool:
    return not segnata(sede) and not segnata(padiglione)


async def presente(sessione, modello: Any = Sede) -> bool:
    return await ha_colonna(sessione, modello, CAMPO)


async def condizione(sessione, colonna: Any, padiglione: Any = None):
    """Clausola SQL «la sede con questo id non è in costruzione» e, con la colonna [padiglione], nemmeno il padiglione; un id
    vuoto (riga senza sede o senza padiglione) resta."""
    clausole = [or_(c.is_(None), c.not_in(select(m.id).where(m.in_costruzione.is_(True))))
                for c, m in ((colonna, Sede), (padiglione, Padiglione)) if c is not None and await presente(sessione, m)]  # fmt: skip
    return and_(true(), *clausole)


def _padiglione_di(r: Any) -> int | None:
    return getattr(r, "padiglione_id", None)


def conteggio(sedi: int, padiglioni: int, di: str = "") -> str:
    """«2 sedi e 1 padiglione in costruzione» + [di] accordato («esclus»: escluse, esclusi...)."""
    parti = [f"{n} {uno if n == 1 else tanti}" for n, uno, tanti in ((sedi, "sede", "sedi"), (padiglioni, "padiglione", "padiglioni")) if n]
    fine = ("" if not di else "i" if sedi and padiglioni else ("a" if sedi == 1 else "e") if sedi else ("o" if padiglioni == 1 else "i"))
    return f"{' e '.join(parti)} in costruzione{f' {di}{fine}' if di else ''}" if parti else ""


@dataclass
class Esclusioni:
    """Sedi e padiglioni in costruzione al momento della rendicontazione e quelli tolti finora."""

    sedi: dict[int, dict[str, Any]] = field(default_factory=dict)
    tolte: set[int] = field(default_factory=set)
    padiglioni: dict[int, dict[str, Any]] = field(default_factory=dict)
    padiglioni_tolti: set[int] = field(default_factory=set)

    def fuori(self, sede_id: int | None, padiglione_id: int | None = None) -> bool:
        """Come [tiene] al contrario, ma senza contarli fra i tolti."""
        return sede_id in self.sedi or padiglione_id in self.padiglioni

    def tiene(self, sede_id: int | None, padiglione_id: int | None = None) -> bool:
        if sede_id in self.sedi:  # tutta la sede: i suoi padiglioni non si contano a parte
            self.tolte.add(sede_id)
            return False
        if padiglione_id in self.padiglioni:
            self.padiglioni_tolti.add(padiglione_id)
            return False
        return True

    def filtra(self, righe: Iterable[Any], sede_di: Callable[[Any], int | None] = lambda r: r.sede_id,
               padiglione_di: Callable[[Any], int | None] = _padiglione_di) -> list[Any]:  # fmt: skip
        return [r for r in righe if self.tiene(sede_di(r), padiglione_di(r))]

    def come_dict(self) -> dict[str, Any]:
        """Per la pagina: quante sedi e quanti padiglioni sono rimasti fuori, i codici e una frase già pronta (vuota se nessuno)."""
        sedi = sorted((self.sedi[i] for i in self.tolte), key=lambda s: s["codice"] or "")
        padiglioni = sorted((p for i in self.padiglioni_tolti if (p := self.padiglioni[i]).get("sede_id") not in self.tolte),
                            key=lambda p: p["codice"] or "")  # fmt: skip
        codici = [s["codice"] for s in (*sedi, *padiglioni)]
        testo = f"{conteggio(len(sedi), len(padiglioni), 'esclus')}: {', '.join(codici)}" if codici else ""
        return {"numero": len(codici), "codici": codici, "sedi": sedi, "padiglioni": padiglioni, "testo": testo}


async def _segnati(sessione, modello: Any, nome: Any, *altre: Any) -> list[tuple[int, dict[str, Any]]]:
    if not await presente(sessione, modello):
        return []
    fine = [modello.fine_lavori_prevista] if await ha_colonna(sessione, modello, FINE) else []
    righe = (await sessione.execute(select(modello.id, modello.codice, nome, *altre, *fine).where(modello.in_costruzione.is_(True)))).all()
    uscita = []
    for r in righe:
        f = r[-1] if fine else None
        uscita.append((r[0], {"id": r[0], "codice": r[1], "denominazione": r[2], **{c.key: v for c, v in zip(altre, r[3:], strict=False)},
                              FINE: f.isoformat() if isinstance(f, date) else None}))  # fmt: skip
    return uscita


async def esclusioni(sessione) -> Esclusioni:
    return Esclusioni(dict(await _segnati(sessione, Sede, Sede.denominazione)),
                      padiglioni=dict(await _segnati(sessione, Padiglione, Padiglione.nome, Padiglione.sede_id)))  # fmt: skip


def controlla(valori: dict[str, Any], attuale: Any = None) -> dict[str, Any]:
    """Regole prima del salvataggio di una sede o di un padiglione: vuoto vale no; una sede in costruzione non è dismessa."""
    if CAMPO in valori and valori[CAMPO] is None:
        valori = {**valori, CAMPO: False}
    if not {CAMPO, "dismessa"} & set(valori):
        return valori
    in_costruzione = valori[CAMPO] if CAMPO in valori else attuale is not None and segnata(attuale)
    dismessa = valori["dismessa"] if "dismessa" in valori else getattr(attuale, "dismessa", False)
    if in_costruzione and dismessa:
        raise RegolaViolata("Una sede non può essere insieme in costruzione e dismessa: togli prima uno dei due segni")
    return valori


# --------------------------------------------------------------------------- le uscite conosciute

ESCLUSA, INCLUSA, NON_PERTINENTE = "esclusa", "inclusa", "non pertinente"


@dataclass(frozen=True)
class Rendicontazione:
    """Un'uscita verso l'esterno: la funzione che la produce (modulo:funzione), la decisione e il motivo."""

    nome: str
    funzione: str
    decisione: str
    motivo: str


RENDICONTAZIONI = (
    Rendicontazione("Patrimonio – censimento MEF: confronto delle sedi", "common.archivi.mef:confronta_sedi", ESCLUSA,
                    "il censimento annuale riguarda gli immobili in uso; la sede abbinata non si completa e non si segnala"),
    Rendicontazione("Patrimonio – censimento MEF: confronto del catasto", "common.archivi.mef:confronta_catasto", ESCLUSA, "come sopra, per le unità"),
    Rendicontazione("Affitti – canoni per Amministrazione trasparente (art. 30)", "common.affitti.analisi:trasparenza", ESCLUSA,
                    "dati degli immobili pubblicati sul sito"),
    Rendicontazione("Energia – ARERA, dati annuali di produzione", "common.energia.arera:produzioni", ESCLUSA, "comunicazione annuale ad ARERA"),
    Rendicontazione("Energia – ARERA, potenza e soglia di esonero", "common.energia.arera:riepilogo", ESCLUSA, "stessa base dei dati comunicati"),
    Rendicontazione("Energia – CER, riepilogo di POD e potenze", "common.energia.cer:riepilogo", ESCLUSA, "riepilogo delle configurazioni per il GSE"),
    Rendicontazione("Energia – copertura APE e diagnosi", "common.energia.edifici:copertura", ESCLUSA,
                    "l'obbligo comincia con l'uso dell'edificio (stesso calcolo per la chat e per mcp-energia)"),
    Rendicontazione("Energia – risparmi degli interventi", "common.energia.interventi:riepilogo", ESCLUSA, "risparmi dichiarati per gli edifici in uso"),
    Rendicontazione("Energia – elenco delle agevolazioni (accise e IVA)", "api.src.routers.energia_forniture:agevolazioni", ESCLUSA,
                    "elenco per fornitori e Agenzia delle dogane"),
    Rendicontazione("Prev. incendi – documento di strategia (SGSA), segnaposto, tabelle e controlli", "common.prevenzione_incendi.documento:carica", ESCLUSA,
                    "strutture, squadre, piani, lotti, interventi, incarichi e attività della sede; un'edizione firmata resta com'era"),
    Rendicontazione("Prev. incendi – fabbisogno e confronto con le stime comunicate", "common.prevenzione_incendi.fabbisogno:leggi", ESCLUSA,
                    "stesse somme del documento"),
    Rendicontazione("Prev. incendi – riepilogo delle squadre", "api.src.routers.prevenzione_sgsa:squadre", ESCLUSA, "stessi totali del documento"),
    Rendicontazione("Prev. incendi – controllo dei piani di emergenza", "api.src.routers.prevenzione_sgsa:piani", ESCLUSA, "stesso elenco di sedi del documento"),
    Rendicontazione("Manutenzione – riepilogo delle emissioni (AUA)", "common.manutenzione.emissioni:riepilogo", ESCLUSA, "base delle domande e comunicazioni per l'AUA"),
    Rendicontazione("SISEPS – proposte automatiche di abbinamento", "common.siseps.abbinamento:proposte", ESCLUSA,
                    "SISEPS descrive strutture attive; l'abbinamento a mano resta possibile"),
    Rendicontazione("SISEPS – posti letto e degenze", "common.siseps.strumenti:posti_letto", INCLUSA, "dati che arrivano da fuori, AURA non li comunica"),
    Rendicontazione("Contratti – pubblicazione per CIG e obblighi di trasparenza", "common.trasparenza_sito.confronto", INCLUSA,
                    "l'obbligo nasce dal contratto (art. 28 D.Lgs. 36/2023), non dalla sede: anche i lavori di un cantiere si pubblicano"),
    Rendicontazione("Affitti – quadro, scadenze, morosità, ISTAT, rendimento, indagini", "common.affitti.analisi:quadro", INCLUSA, "pagine di lavoro interne"),
    Rendicontazione("Energia – moduli di adesione alle convenzioni", "api.src.routers.energia_forniture:compila", INCLUSA,
                    "è un ordine di fornitura, non una rendicontazione: anche un cantiere ha bisogno del contatore; i punti li sceglie l'utente"),
    Rendicontazione("Energia – convenzioni GSE, conto termico, CAR", "common.energia.gse:scheda_sede", INCLUSA, "registri di lavoro: nessun dato composto da AURA"),
    Rendicontazione("Energia – Rendicontazioni (Regione)", "common.energia.rendicontazioni:prepara", NON_PERTINENTE,
                    "registro di scadenze e invii senza contenuto; la pagina ricorda le sedi da lasciare fuori"),
    Rendicontazione("Patrimonio – Rendicontazioni", "frontend:RendicontazioniPatrimonio", NON_PERTINENTE,
                    "pagina ancora in arrivo; mostra le sedi da lasciare fuori"),
    Rendicontazione("Prev. incendi – finanziamenti, spese e formazione", "common.prevenzione_incendi.sgsa:impegni", INCLUSA,
                    "conti interni: togliere un intervento darebbe un residuo sbagliato"),
    Rendicontazione("Prev. incendi – scadenze ed e-mail del lunedì", "common.prevenzione_incendi.attivita:scadenze", INCLUSA,
                    "promemoria interni: gli adempimenti di un cantiere sono veri"),
    Rendicontazione("Manutenzione – scadenze, stato e fascicolo della sede", "common.manutenzione.fascicolo:raccogli", INCLUSA,
                    "adempimenti veri; il fascicolo si crea per una sede scelta dall'utente"),
    Rendicontazione("Manutenzione – registri F-gas, CRITER, scarichi, autorizzazioni", "common.manutenzione.registri", INCLUSA,
                    "righe scritte dall'utente impianto per impianto: AURA non compone dichiarazioni"),
    Rendicontazione("Manutenzione – registro degli eventi di legionella", "common.manutenzione.registro_eventi:foglio", INCLUSA,
                    "obbligo sanitario della singola sede, scelta dall'utente"),
    Rendicontazione("OpenGA e altre fonti esterne", "common.fonti_esterne.openga", NON_PERTINENTE, "dati in arrivo; le «sedi» sono i tribunali"),
    Rendicontazione("Relazioni (RPCT, PIAO, performance)", "api.src.routers.relazioni", NON_PERTINENTE, "non usano le sedi"),
)  # fmt: skip
