"""Nuovi impianti (funzione 20, 23/12/2026): a fine lavori, che cosa bisogna denunciare, comunicare o registrare per un
impianto installato, sostituito o dismesso.

- `mt_nuovi_impianti`: l'intervento (sede, tipo di impianto, caratteristiche, date, contratto che lo ha eseguito);
- `mt_adempimenti`: gli adempimenti aperti per l'intervento, con termine e norma; si chiudono con «fatto» o «non dovuto»
  (con il motivo). Quelli aperti con un termine contano nello stato della sede (stato.py).

Le regole sono la tabella REGOLE: deterministiche, nessuna IA. Una condizione su una caratteristica che manca non
scarta la regola: la propone «da valutare» e dice quale dato manca. Fonti in progettazione e nella nota di area; ciò che
non ha un termine certo resta senza termine (lo scrive l'utente)."""

from __future__ import annotations

import operator
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import Date, ForeignKey, Numeric, String, select
from sqlalchemy.orm import Mapped, mapped_column

from common.manutenzione.base import MATERIE, InSede, RegolaViolata, Tabella, data, unito
from common.manutenzione.documenti import valido
from common.nocobase.modelli import ID, BaseNocobase, _fk, _i, _id, _Sistema

TIPI: dict[str, str] = {
    "caldaia": "Caldaia o generatore di calore", "frigorifera": "Macchina frigorifera o pompa di calore",
    "gruppo_elettrogeno": "Gruppo elettrogeno", "ascensore": "Ascensore o montacarichi",
    "terra": "Impianto di terra o contro i fulmini", "atex": "Impianto elettrico in luogo con pericolo di esplosione",
    "cabina": "Cabina elettrica", "fotovoltaico": "Impianto fotovoltaico", "serbatoio": "Serbatoio o deposito",
    "pressione": "Attrezzatura a pressione", "sollevamento": "Apparecchio di sollevamento", "pozzo": "Pozzo", "scarico": "Scarico di acque reflue",
    "locale_medico": "Locale medico", "antincendio": "Impianto antincendio", "altro": "Altro impianto",
}  # fmt: skip
OPERAZIONI = ("installato", "sostituito", "dismesso")
CONTENUTI = ("gasolio o altro liquido combustibile", "GPL", "ossigeno o altro gas comburente", "acqua", "altro")
STATI = ("da fare", "fatto", "non dovuto")


class NuovoImpianto(_Sistema, InSede, BaseNocobase):
    __tablename__ = "mt_nuovi_impianti"

    id: Mapped[int] = _id()
    # il contratto che ha eseguito l'intervento: i contratti non sono una tabella della griglia, si sceglie nella pagina
    contratto_id: Mapped[int | None] = mapped_column(ID, ForeignKey("contratti.id"), info=_i(
        "Contratto (ID)", sola_lettura=True, aiuto="Il contratto che ha eseguito l'intervento: si indica da «Nuovo intervento»"))
    operazione: Mapped[str] = mapped_column(String(20), default="installato", info=_i("Intervento", tipo="scelta", opzioni=list(OPERAZIONI)))
    tipo: Mapped[str] = mapped_column(String(30), info=_i(
        "Tipo di impianto", tipo="scelta", opzioni=list(TIPI), aiuto="; ".join(f"{k} = {v}" for k, v in TIPI.items())))
    descrizione: Mapped[str | None] = mapped_column(String(255), info=_i("Descrizione", aiuto="Marca, modello, matricola"))
    ubicazione: Mapped[str | None] = mapped_column(String(150), info=_i("Ubicazione", aiuto="Piano, locale tecnico"))
    codice_impianto: Mapped[str | None] = mapped_column(String(30), info=_i(
        "Codice impianto", aiuto="Codice dell'impianto nel gestionale tecnico dell'ente"))
    fluido: Mapped[str | None] = mapped_column(String(20), info=_i(
        "Fluido della caldaia", tipo="scelta", opzioni=["acqua calda", "vapore", "altro"], aiuto="Vapore: attrezzatura a pressione (PED); acqua calda: denuncia INAIL"))
    data_fine_lavori: Mapped[date | None] = mapped_column(Date, info=_i("Fine dei lavori"))
    data_esercizio: Mapped[date | None] = mapped_column(Date, info=_i(
        "Messa in esercizio", aiuto="Per un impianto dismesso: la data di cessazione dell'esercizio"))
    data_conformita: Mapped[date | None] = mapped_column(Date, info=_i("Dichiarazione di conformità del"))
    potenza_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i(
        "Potenza (kW)", aiuto="Caldaie: potenza al focolare di tutto l'impianto; gruppi elettrogeni e fotovoltaico: elettrica; macchine frigorifere: utile"))
    potenza_termica_kw: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i(
        "Potenza termica del gruppo (kW)", aiuto="Gruppi elettrogeni: potenza termica nominale del motore (combustibile), per le emissioni"))
    capacita_mc: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i(
        "Capacità (m³)", aiuto="Serbatoi: capacità geometrica complessiva; cabine: volume del liquido isolante combustibile"))
    contenuto: Mapped[str | None] = mapped_column(String(50), info=_i("Contenuto", tipo="scelta", opzioni=list(CONTENUTI), aiuto="Serbatoi e depositi"))
    co2eq_t: Mapped[Decimal | None] = mapped_column(Numeric(10, 2), info=_i(
        "Gas fluorurato (t CO₂ equivalente)", aiuto="Dalla targa: carica × GWP / 1000; 0 se non contiene gas fluorurati"))
    profondita_m: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), info=_i("Profondità (m)", aiuto="Pozzi: profondità della perforazione"))


class Adempimento(_Sistema, InSede, BaseNocobase):
    __tablename__ = "mt_adempimenti"

    id: Mapped[int] = _id()
    impianto_id: Mapped[int] = _fk("mt_nuovi_impianti", "Impianto", nullable=False)
    regola: Mapped[str | None] = mapped_column(String(40), info=_i("Regola", sola_lettura=True, aiuto="Vuoto: adempimento aggiunto a mano"))
    materia: Mapped[str] = mapped_column(String(20), default="altro", info=_i("Materia", tipo="scelta", opzioni=list(MATERIE)))
    che_cosa: Mapped[str] = mapped_column(String(400), info=_i("Che cosa fare"))
    quando: Mapped[str | None] = mapped_column(String(150), info=_i("Quando", aiuto="Il termine come lo dice la norma"))
    termine: Mapped[date | None] = mapped_column(Date, info=_i(
        "Entro il", aiuto="Calcolato dalla regola con le date dell'impianto; se si corregge resta quello scritto"))
    termine_regola: Mapped[date | None] = mapped_column(Date, info=_i("Termine calcolato", sola_lettura=True))
    norma: Mapped[str | None] = mapped_column(String(255), info=_i("Norma"))
    registro: Mapped[str | None] = mapped_column(String(64), info=_i("Registro", sola_lettura=True, aiuto="Tabella in cui si registra l'impianto o la verifica"))
    riga_id: Mapped[int | None] = mapped_column(ID, info=_i("Riga del registro", sola_lettura=True, aiuto="ID della riga creata da questo adempimento"))
    stato: Mapped[str] = mapped_column(String(20), default="da fare", info=_i("Stato", tipo="scelta", opzioni=list(STATI)))
    fatto_il: Mapped[date | None] = mapped_column(Date, info=_i("Fatto il", aiuto="Se manca: oggi, quando si segna «fatto»"))
    motivo: Mapped[str | None] = mapped_column(String(400), info=_i("Motivo", aiuto="Obbligatorio per «non dovuto»"))


# --------------------------------------------------------------------------------------------------------------- regole

FINE, ESERCIZIO, CONFORMITA = "data_fine_lavori", "data_esercizio", "data_conformita"
NOMI_DATE = {FINE: "fine dei lavori", ESERCIZIO: "messa in esercizio", CONFORMITA: "dichiarazione di conformità"}
_NUOVO = ("installato", "sostituito")
_OP = {">": operator.gt, ">=": operator.ge, "=": operator.eq}
_ELETTRICI = ("gruppo_elettrogeno", "terra", "atex", "cabina", "fotovoltaico", "locale_medico")


@dataclass(frozen=True)
class Regola:
    """Un adempimento per certi tipi di impianto e interventi.

    da, giorni   termine = data `da` dell'impianto + giorni; da = None: nessun termine calcolabile (lo dice `quando`);
    se           condizioni (campo, operatore, valore), tutte; con il dato mancante la regola resta «da valutare»;
    valutare     motivo per cui serve una valutazione anche quando le condizioni sono vere (None: dovuto);
    registri     tabelle in cui registrare l'impianto, in ordine di preferenza (la prima che esiste);
    valori       campi della riga da creare oltre a quelli comuni (solo quelli che il registro ha)."""

    codice: str
    tipi: tuple[str, ...]
    operazioni: tuple[str, ...]
    materia: str
    che_cosa: str
    quando: str
    norma: str
    da: str | None = None
    giorni: int = 0
    se: tuple[tuple[str, str, Any], ...] = ()
    valutare: str | None = None
    registri: tuple[str, ...] = ()
    valori: dict[str, Any] = field(default_factory=dict)


_R = Regola
REGOLE: tuple[Regola, ...] = (
    # ------------------------------------------------------------------ tutti gli impianti del D.M. 37/2008
    _R("dico", ("caldaia", "frigorifera", "ascensore", "antincendio", *_ELETTRICI), _NUOVO, "altro",
       "Avere dall'impresa la dichiarazione di conformità con gli allegati obbligatori (progetto, schema, materiali)",
       "al termine dei lavori", "D.M. 37/2008, art. 7", FINE),
    _R("dico_sportello", ("caldaia", "frigorifera", "ascensore", "antincendio", *_ELETTRICI), _NUOVO, "altro",
       "Controllare che l'impresa abbia depositato la dichiarazione di conformità allo sportello unico per l'edilizia",
       "entro 30 giorni dalla fine dei lavori", "D.M. 37/2008, art. 11, comma 1", FINE, 30,
       valutare="vale per gli edifici che hanno già l'agibilità; per i nuovi la dichiarazione serve all'agibilità (art. 9)"),
    # ------------------------------------------------------------------ terra, fulmini, esplosione
    _R("terra_denuncia", ("terra", "cabina"), ("installato",), "impianti_terra",
       "Inviare la dichiarazione di conformità dell'impianto di terra (o contro i fulmini) all'INAIL (CIVA) e all'azienda sanitaria o all'agenzia per l'ambiente",
       "entro 30 giorni dalla messa in esercizio", "D.P.R. 462/2001, art. 2, comma 2", ESERCIZIO, 30,
       registri=("mt_terra",)),
    _R("terra_verifica", ("terra", "cabina"), ("installato",), "impianti_terra",
       "Incaricare l'organismo delle verifiche periodiche, comunicarne il nome all'INAIL e programmare la prossima verifica nel gestionale tecnico (5 anni; 2 per locali medici, maggior rischio in caso di incendio e cantieri)",
       "prima verifica entro 2 o 5 anni; comunicazione all'INAIL tempestiva", "D.P.R. 462/2001, artt. 4 e 7-bis",
       registri=("mt_terra",)),
    _R("terra_modifica", ("terra", "cabina"), ("sostituito",), "impianti_terra",
       "Se la modifica è sostanziale: comunicarla all'INAIL e all'azienda sanitaria o all'agenzia per l'ambiente e far eseguire la verifica straordinaria",
       "tempestivamente", "D.P.R. 462/2001, artt. 7 e 8", valutare="solo se la modifica è sostanziale",
       registri=("mt_terra",)),
    _R("terra_cessazione", ("terra", "atex", "cabina"), ("dismesso",), "inail",
       "Comunicare la cessazione dell'esercizio all'INAIL e all'azienda sanitaria o all'agenzia per l'ambiente, e chiudere la riga del registro",
       "tempestivamente", "D.P.R. 462/2001, art. 8"),
    _R("atex_denuncia", ("atex",), _NUOVO, "atex",
       "Inviare la dichiarazione di conformità dell'impianto all'azienda sanitaria o all'agenzia per l'ambiente, che esegue l'omologazione",
       "entro 30 giorni dalla messa in esercizio", "D.P.R. 462/2001, art. 5, comma 3", ESERCIZIO, 30,
       registri=("mt_atex",)),
    _R("atex_verifica", ("atex",), ("installato",), "atex",
       "Incaricare l'organismo delle verifiche e programmare nel gestionale tecnico la verifica periodica ogni 2 anni",
       "prima verifica periodica entro 2 anni", "D.P.R. 462/2001, art. 6",
       registri=("mt_atex",)),
    _R("locale_medico", ("locale_medico",), _NUOVO, "locali_medici",
       "Aggiornare la planimetria dei locali medici con il gruppo del locale e archiviarla; la verifica dell'impianto di terra passa a 2 anni",
       "alla messa in esercizio", "CEI 64-8, sez. 710; D.P.R. 462/2001, art. 4", ESERCIZIO,
       registri=("mt_locali_medici",), valori={"tipo": "planimetria"}),
    _R("locale_medico_fine", ("locale_medico",), ("dismesso",), "locali_medici",
       "Aggiornare la planimetria dei locali medici e rivedere la periodicità della verifica dell'impianto di terra della sede",
       "alla cessazione dell'uso medico", "D.P.R. 462/2001, art. 4", ESERCIZIO),
    # ------------------------------------------------------------------ caldaie
    _R("caldaia_inail", ("caldaia",), _NUOVO, "inail",
       "Denunciare all'INAIL (CIVA) l'impianto di riscaldamento ad acqua calda con il progetto, e avere il libretto matricolare",
       "prima dell'installazione o della modifica: se manca a fine lavori è in ritardo", "D.M. 1/12/1975, art. 18", FINE,
       se=(("fluido", "=", "acqua calda"), ("potenza_kw", ">", 35)), registri=("mt_inail_pratiche",), valori={"riguarda": "riscaldamento ad acqua calda", "tipo": "denuncia dell'impianto", "stato": "da presentare"}),
    _R("caldaia_ped", ("caldaia",), _NUOVO, "ped",
       "Caldaia a vapore: inviare all'INAIL (CIVA) la dichiarazione di messa in servizio e chiedere la verifica di messa in servizio, se dovuta",
       "all'atto della messa in servizio", "D.M. 329/2004, artt. 4 e 6", ESERCIZIO, se=(("fluido", "=", "vapore"),),
       registri=("mt_ped",), valori={"tipo": "generatore di vapore", "fluido": "vapore d'acqua"}),
    _R("caldaia_verifica", ("caldaia",), _NUOVO, "inail",
       "Programmare nel gestionale tecnico la verifica periodica ogni 5 anni dell'impianto di riscaldamento",
       "prima verifica entro 5 anni", "D.M. 1/12/1975, art. 22 (D.Lgs. 81/2008, all. VII, se serve un processo produttivo)",
       se=(("fluido", "=", "acqua calda"), ("potenza_kw", ">", 116))),
    _R("caldaia_criter", ("caldaia",), ("installato",), "criter",
       "Far registrare nel CRITER, dall'impresa installatrice, il libretto di impianto con la targatura",
       "entro 30 giorni dall'attivazione", "R.R. Emilia-Romagna 1/2017, artt. 5 e 6", ESERCIZIO, 30,
       se=(("potenza_kw", ">=", 5),), registri=("mt_criter_impianti",)),
    _R("caldaia_criter_sost", ("caldaia",), ("sostituito",), "criter",
       "Far aggiornare nel CRITER il libretto (la targa resta la stessa) e fare il controllo di efficienza dopo la sostituzione del generatore",
       "alla messa in esercizio del nuovo generatore", "R.R. Emilia-Romagna 1/2017, artt. 5, comma 3, 6, comma 4 e 15, comma 4", ESERCIZIO,
       se=(("potenza_kw", ">=", 5),), registri=("mt_criter_impianti",)),
    _R("caldaia_conduttore", ("caldaia",), _NUOVO, "criter",
       "Individuare il conduttore abilitato dell'impianto termico", "alla messa in esercizio",
       "R.R. Emilia-Romagna 1/2017, art. 10; D.Lgs. 152/2006, art. 287", ESERCIZIO, se=(("potenza_kw", ">", 232),)),
    _R("caldaia_vvf", ("caldaia",), _NUOVO, "altro",
       "Prevenzione incendi: SCIA per l'attività 74 (o per la sua modifica) e riga in Prev. incendi → Attività soggette",
       "prima dell'esercizio", "D.P.R. 151/2011, art. 4 e all. I, n. 74", ESERCIZIO, se=(("potenza_kw", ">", 116),)),
    _R("caldaia_emissioni", ("caldaia",), _NUOVO, "aua",
       "Verificare con l'autorità competente il titolo per le emissioni: da 1 MW è un medio impianto di combustione",
       "prima dell'installazione", "D.Lgs. 152/2006, art. 268, comma 1, lett. gg-bis), 273-bis e 284", FINE,
       se=(("potenza_kw", ">=", 1000),), valutare="impianto termico civile o al servizio di un processo: il titolo cambia",
       registri=("mt_emissioni_impianti",), valori={"tipo": "caldaia"}),
    _R("caldaia_inail_fine", ("caldaia",), ("dismesso",), "inail",
       "Comunicare all'INAIL la cessazione dell'esercizio e chiudere la riga del registro", "alla cessazione",
       "D.M. 11/4/2011, all. II, punto 5.3.3", ESERCIZIO, se=(("potenza_kw", ">", 116),),
       valutare="la norma citata vale per gli impianti al servizio di un processo; per gli altri conviene comunicarla lo stesso"),
    _R("caldaia_criter_fine", ("caldaia",), ("dismesso",), "criter",
       "Comunicare nel CRITER la disattivazione dell'impianto", "alla disattivazione",
       "R.R. Emilia-Romagna 1/2017, artt. 3, comma 5 e 5, comma 6", ESERCIZIO, se=(("potenza_kw", ">=", 5),)),
    # ------------------------------------------------------------------ macchine frigorifere e pompe di calore
    _R("frigo_criter", ("frigorifera",), ("installato",), "criter",
       "Far registrare nel CRITER, dall'impresa installatrice, il libretto di impianto con la targatura",
       "entro 30 giorni dall'attivazione", "R.R. Emilia-Romagna 1/2017, artt. 5 e 6", ESERCIZIO, 30,
       se=(("potenza_kw", ">=", 12),), registri=("mt_criter_impianti",)),
    _R("frigo_criter_sost", ("frigorifera",), ("sostituito",), "criter",
       "Far aggiornare nel CRITER il libretto (la targa resta la stessa)", "alla messa in esercizio della nuova macchina",
       "R.R. Emilia-Romagna 1/2017, artt. 5, comma 3 e 6, comma 4", ESERCIZIO, se=(("potenza_kw", ">=", 12),),
       registri=("mt_criter_impianti",)),
    _R("frigo_criter_fine", ("frigorifera",), ("dismesso",), "criter",
       "Comunicare nel CRITER la disattivazione dell'impianto", "alla disattivazione",
       "R.R. Emilia-Romagna 1/2017, artt. 3, comma 5 e 5, comma 6", ESERCIZIO, se=(("potenza_kw", ">=", 12),)),
    _R("fgas_banca", ("frigorifera",), ("installato", "sostituito"), "fgas",
       "Controllare che l'impresa certificata abbia comunicato l'installazione alla banca dati F-gas e farsi dare il rapporto di intervento",
       "entro 30 giorni dall'intervento", "D.P.R. 146/2018, art. 16", FINE, 30, se=(("co2eq_t", ">", 0),),
       registri=("mt_fgas_apparecchiature",)),
    _R("fgas_controlli", ("frigorifera",), ("installato", "sostituito"), "fgas",
       "Registrare l'apparecchio e programmare i controlli delle perdite (12, 6 o 3 mesi da 5, 50 e 500 t di CO₂ equivalente)",
       "alla messa in esercizio", "Reg. (UE) 2024/573, artt. 5 e 7", ESERCIZIO, se=(("co2eq_t", ">=", 5),),
       registri=("mt_fgas_apparecchiature",)),
    _R("fgas_recupero", ("frigorifera",), ("sostituito", "dismesso"), "fgas",
       "Avere dall'impresa la prova del recupero del gas della macchina tolta e la comunicazione dello smantellamento alla banca dati F-gas; chiudere la riga del registro",
       "entro 30 giorni dallo smantellamento", "Reg. (UE) 2024/573, art. 8; D.P.R. 146/2018, art. 16", FINE, 30,
       valutare="se la macchina tolta conteneva gas fluorurati"),
    # ------------------------------------------------------------------ attrezzature a pressione
    _R("pressione_servizio", ("pressione", "frigorifera"), _NUOVO, "ped",
       "Inviare all'INAIL (CIVA) la dichiarazione di messa in servizio dell'attrezzatura o dell'insieme a pressione, con la verifica di messa in servizio se dovuta",
       "all'atto della messa in servizio", "D.M. 329/2004, artt. 4 e 6", ESERCIZIO,
       valutare="dipende da pressione, volume e categoria PED (esclusioni degli artt. 2 e 5)",
       registri=("mt_ped",)),
    _R("pressione_fine", ("pressione",), ("dismesso",), "ped",
       "Comunicare all'INAIL la cessazione dell'esercizio e chiudere la riga del registro", "alla cessazione",
       "D.M. 11/4/2011, all. II, punto 5.3.3", ESERCIZIO, valutare="se l'attrezzatura era soggetta a verifica periodica"),
    # ------------------------------------------------------------------ apparecchi di sollevamento
    _R("sollevamento_servizio", ("sollevamento",), _NUOVO, "sollevamento",
       "Comunicare all'INAIL (CIVA) la messa in servizio dell'apparecchio, avere la matricola e censirlo", "alla messa in servizio",
       "D.Lgs. 81/2008, art. 71, comma 11 e all. VII; D.M. 11/4/2011, all. II", ESERCIZIO,
       valutare="apparecchi oltre 200 kg non azionati a mano e piattaforme aeree", registri=("mt_sollevamento",)),
    _R("sollevamento_fine", ("sollevamento",), ("dismesso",), "sollevamento",
       "Comunicare all'INAIL la cessazione dell'esercizio e chiudere la riga del registro", "alla cessazione",
       "D.M. 11/4/2011, all. II, punto 5.3.3", ESERCIZIO, valutare="se l'apparecchio era soggetto a verifica periodica"),
    # ------------------------------------------------------------------ gruppi elettrogeni
    _R("gruppo_vvf", ("gruppo_elettrogeno",), _NUOVO, "altro",
       "Prevenzione incendi: SCIA per l'attività 49 (o per la sua modifica) e riga in Prev. incendi → Attività soggette",
       "prima dell'esercizio", "D.P.R. 151/2011, art. 4 e all. I, n. 49", ESERCIZIO, se=(("potenza_kw", ">", 25),)),
    _R("gruppo_accise", ("gruppo_elettrogeno",), _NUOVO, "energia",
       "Verificare con l'Agenzia delle dogane se serve la denuncia di officina elettrica (voce Energia)", "prima dell'esercizio",
       "D.Lgs. 504/1995, artt. 52-54", ESERCIZIO, se=(("potenza_kw", ">", 200),),
       valutare="gruppi di soccorso sopra 200 kW; disciplina rivista dal D.Lgs. 43/2025 e dal D.M. 10/3/2026"),
    _R("gruppo_emissioni", ("gruppo_elettrogeno",), _NUOVO, "aua",
       "Verificare con l'autorità competente il titolo per le emissioni: a gasolio la deroga vale sotto 1 MW termico",
       "prima dell'installazione", "D.Lgs. 152/2006, artt. 268, 272 e 273-bis; all. IV alla parte V, parte I, lett. bb)", FINE,
       se=(("potenza_termica_kw", ">=", 1000),), valutare="si sommano gli impianti dello stesso stabilimento",
       registri=("mt_emissioni_impianti",), valori={"tipo": "gruppo elettrogeno"}),
    # ------------------------------------------------------------------ ascensori
    _R("ascensore_comune", ("ascensore",), ("installato",), "ascensori",
       "Comunicare al Comune la messa in esercizio (dati, dichiarazione di conformità, manutentore, soggetto delle verifiche) e avere il numero di matricola",
       "entro 60 giorni dalla dichiarazione di conformità; dopo serve anche una verifica straordinaria", "D.P.R. 162/1999, art. 12, commi 1-2-bis",
       CONFORMITA, 60, registri=("mt_ascensori",)),
    _R("ascensore_verifica", ("ascensore",), _NUOVO, "ascensori",
       "Incaricare manutentore e soggetto delle verifiche e programmare nel gestionale tecnico la verifica periodica ogni 2 anni",
       "alla messa in esercizio; prima verifica entro 2 anni", "D.P.R. 162/1999, artt. 13 e 15", ESERCIZIO, registri=("mt_ascensori",)),
    _R("ascensore_sost", ("ascensore",), ("sostituito",), "ascensori",
       "Ascensore nuovo nel vano esistente: comunicazione al Comune come per un impianto nuovo; ammodernamento: verifica straordinaria",
       "entro 60 giorni dalla dichiarazione di conformità se l'ascensore è nuovo", "D.P.R. 162/1999, artt. 12 e 14", CONFORMITA, 60,
       valutare="dipende da che cosa è stato sostituito", registri=("mt_ascensori",)),
    _R("ascensore_fine", ("ascensore",), ("dismesso",), "ascensori",
       "Comunicare la cessazione al Comune e al soggetto delle verifiche, e chiudere la riga del registro",
       "nessun termine verificato: chiedere al Comune", "D.P.R. 162/1999", valutare="procedura del Comune da verificare"),
    # ------------------------------------------------------------------ cabine e serbatoi
    _R("cabina_registro", ("cabina",), _NUOVO, "energia", "Registrare la cabina (Energia → Cabine e depositi) e programmare le verifiche nel gestionale tecnico",
       "alla messa in esercizio", "D.Lgs. 81/2008, art. 86", ESERCIZIO, valutare="periodicità dalle istruzioni e dalle norme CEI",
       registri=("mt_cabine",)),
    _R("cabina_vvf", ("cabina",), _NUOVO, "altro",
       "Prevenzione incendi: SCIA per l'attività 48 e riga in Prev. incendi → Attività soggette", "prima dell'esercizio",
       "D.P.R. 151/2011, art. 4 e all. I, n. 48", ESERCIZIO, se=(("capacita_mc", ">", 1),)),
    _R("serbatoio_vvf_liquidi", ("serbatoio",), _NUOVO, "altro",
       "Prevenzione incendi: SCIA per l'attività 12 e riga in Prev. incendi → Attività soggette", "prima dell'esercizio",
       "D.P.R. 151/2011, art. 4 e all. I, n. 12", ESERCIZIO, se=(("contenuto", "=", CONTENUTI[0]), ("capacita_mc", ">", 1))),
    _R("serbatoio_vvf_gpl", ("serbatoio",), _NUOVO, "altro",
       "Prevenzione incendi: SCIA per l'attività 4 e riga in Prev. incendi → Attività soggette", "prima dell'esercizio",
       "D.P.R. 151/2011, art. 4 e all. I, n. 4", ESERCIZIO, se=(("contenuto", "=", CONTENUTI[1]), ("capacita_mc", ">=", Decimal("0.3")))),
    _R("serbatoio_vvf_ossigeno", ("serbatoio",), _NUOVO, "altro",
       "Prevenzione incendi: SCIA per l'attività 5 e riga in Prev. incendi → Attività soggette", "prima dell'esercizio",
       "D.P.R. 151/2011, art. 4 e all. I, n. 5", ESERCIZIO, se=(("contenuto", "=", CONTENUTI[2]), ("capacita_mc", ">=", 3))),
    _R("serbatoio_accise", ("serbatoio",), _NUOVO, "energia",
       "Denunciare il deposito per uso privato all'Agenzia delle dogane e tenere il registro di carico e scarico (semplificato fino a 25 m³)",
       "prima dell'esercizio", "D.Lgs. 504/1995, art. 25, commi 2 e 4", ESERCIZIO,
       se=(("contenuto", "=", CONTENUTI[0]), ("capacita_mc", ">", 10)), registri=("mt_depositi",)),
    _R("serbatoio_pressione", ("serbatoio",), _NUOVO, "inail",
       "Inviare all'INAIL (CIVA) la dichiarazione di messa in servizio del serbatoio a pressione", "all'atto della messa in servizio",
       "D.M. 329/2004, artt. 4 e 6", ESERCIZIO, valutare="serbatoi in pressione (GPL, gas medicinali, autoclavi), salvo le esclusioni degli artt. 2 e 5; spesso la fa il fornitore del gas",
       registri=("mt_ped",)),
    _R("serbatoio_fine", ("serbatoio",), ("dismesso",), "energia",
       "Comunicare la cessazione a chi aveva ricevuto denunce o SCIA (Agenzia delle dogane, Vigili del fuoco) e conservare la prova della bonifica",
       "nessun termine verificato", "D.Lgs. 504/1995, art. 25; D.P.R. 151/2011", valutare="dipende dai titoli del serbatoio"),
    _R("elettrici_fine", ("gruppo_elettrogeno", "fotovoltaico", "cabina"), ("dismesso",), "energia",
       "Comunicare la dismissione a chi aveva ricevuto denunce o SCIA (Agenzia delle dogane, Vigili del fuoco, gestore della rete, GSE)",
       "nessun termine verificato", "D.Lgs. 504/1995, artt. 53 e 54; D.P.R. 151/2011", valutare="dipende dai titoli dell'impianto"),
    # ------------------------------------------------------------------ pozzi e scarichi
    _R("pozzo_concessione", ("pozzo",), _NUOVO, "scarichi",
       "Avere l'autorizzazione alla perforazione e la concessione di derivazione (o la variante per la sostituzione del pozzo)",
       "prima della perforazione: se manca a fine lavori è in ritardo", "R.R. Emilia-Romagna 41/2001, artt. 5, 16 e 31", FINE,
       registri=("mt_pozzi",)),
    _R("pozzo_relazione", ("pozzo",), _NUOVO, "scarichi",
       "Inviare all'autorità concedente la relazione di fine lavori (stratigrafia, pompa, falda captata; prova di pompaggio sopra 5 l/s)",
       "entro 30 giorni dalla fine dei lavori", "R.R. Emilia-Romagna 41/2001, art. 16, commi 4 e 5", FINE, 30),
    _R("pozzo_ispra", ("pozzo",), _NUOVO, "scarichi",
       "Inviare all'ISPRA la comunicazione di fine indagine con la relazione (quella di inizio va fatta prima dei lavori)",
       "entro 30 giorni dalla fine dei lavori", "L. 464/1984, art. 1", FINE, 30, se=(("profondita_m", ">", 30),)),
    _R("pozzo_fine", ("pozzo",), ("dismesso",), "scarichi",
       "Comunicare per iscritto la rinuncia alla concessione e chiudere il pozzo secondo le prescrizioni",
       "il canone si paga fino alla fine dell'annualità in corso", "R.R. Emilia-Romagna 41/2001, artt. 34 e 35"),
    _R("scarico_titolo", ("scarico",), _NUOVO, "scarichi",
       "Avere l'autorizzazione allo scarico (o la modifica di quella che c'è) e registrare punto di scarico e titolo",
       "prima dell'attivazione", "D.Lgs. 152/2006, art. 124", ESERCIZIO,
       valutare="gli scarichi domestici in fognatura sono ammessi nel rispetto del regolamento del gestore (art. 124, comma 4)",
       registri=("mt_scarichi",)),
    _R("scarico_fine", ("scarico",), ("dismesso",), "scarichi",
       "Comunicare la cessazione dello scarico a chi ha rilasciato il titolo e chiudere la riga del registro", "nessun termine verificato",
       "D.Lgs. 152/2006, art. 124"),
    # ------------------------------------------------------------------ fotovoltaico e antincendio
    _R("fv_accise", ("fotovoltaico",), _NUOVO, "energia",
       "Denunciare l'officina elettrica all'Agenzia delle dogane (voce Energia)", "prima dell'esercizio",
       "D.Lgs. 504/1995, artt. 52 e 53", ESERCIZIO, se=(("potenza_kw", ">", 20),),
       valutare="se una parte dell'energia è consumata sul posto"),
    _R("fv_vvf", ("fotovoltaico",), ("installato", "sostituito"), "altro",
       "Prevenzione incendi: se l'edificio ha attività soggette, l'impianto è una modifica da dichiarare con SCIA (progetto se aggrava il rischio)",
       "prima dell'esercizio", "D.P.R. 151/2011, art. 4, comma 6; nota VVF 14030 dell'1/9/2025", ESERCIZIO,
       valutare="solo se la sede ha attività soggette e l'impianto è sull'edificio o al suo servizio"),
    _R("antincendio_registro", ("antincendio",), _NUOVO, "altro",
       "Inserire l'impianto nel registro dei controlli antincendio con la sua manutenzione", "alla messa in esercizio",
       "D.M. 1/9/2021, art. 3 e all. I", ESERCIZIO),
    _R("antincendio_vvf", ("antincendio",), OPERAZIONI, "altro",
       "Prevenzione incendi: se cambia la sicurezza di un'attività soggetta, SCIA o valutazione del progetto", "prima dell'esercizio",
       "D.P.R. 151/2011, art. 4, comma 6", ESERCIZIO, valutare="solo se la sede ha attività soggette e la modifica è rilevante"),
)  # fmt: skip
PER_CODICE = {r.codice: r for r in REGOLE}


def _numero(v: Any) -> Any:
    return v if isinstance(v, str) or v is None else Decimal(str(v))


def esamina(r: Regola, dati: dict[str, Any]) -> tuple[bool, list[str]]:
    """(la regola riguarda l'impianto, caratteristiche mancanti che non permettono di dirlo con certezza)."""
    if dati.get("tipo") not in r.tipi or (dati.get("operazione") or "installato") not in r.operazioni:
        return False, []
    mancano = []
    for campo, op, soglia in r.se:
        v = _numero(dati.get(campo))
        if v in (None, ""):
            mancano.append(NuovoImpianto.__table__.columns[campo].info["etichetta"])
        elif not _OP[op](v, _numero(soglia)):
            return False, []
    return True, mancano


def termine(r: Regola, dati: dict[str, Any]) -> date | None:
    base = data(dati.get(r.da)) if r.da else None
    return base + timedelta(days=r.giorni) if base else None


def registro_di(r: Regola) -> str | None:
    """La prima tabella della regola che esiste davvero nei registri."""
    from common.manutenzione.registri import REGISTRI

    return next((n for n in r.registri if n in REGISTRI), None)


def proposta(dati: dict[str, Any]) -> list[dict[str, Any]]:
    """Adempimenti dell'intervento, nell'ordine di REGOLE; con `valutare` il motivo per cui vanno valutati."""
    uscita = []
    for r in REGOLE:
        si, mancano = esamina(r, dati)
        if not si:
            continue
        motivi = [f"manca: {', '.join(mancano)}"] if mancano else []
        if r.valutare:
            motivi.append(r.valutare)
        t = termine(r, dati)
        if r.da and t is None:
            motivi.append(f"termine da calcolare: manca la data di {NOMI_DATE[r.da]}")
        uscita.append({"regola": r.codice, "materia": r.materia, "etichetta_materia": MATERIE[r.materia], "che_cosa": r.che_cosa,
                       "quando": r.quando, "norma": r.norma, "termine": t, "registro": registro_di(r),
                       "valutare": "; ".join(motivi) or None})  # fmt: skip
    return uscita


# ------------------------------------------------------------------------------------------------ riga del registro

# caratteristica dell'impianto -> nomi della colonna nei registri (si usa ogni nome che il registro ha)
_CAMPI: dict[str, tuple[str, ...]] = {
    "sede_id": ("sede_id",), "padiglione_id": ("padiglione_id",), "descrizione": ("descrizione", "denominazione"),
    "ubicazione": ("ubicazione", "piano"), "codice_impianto": ("codice_impianto",), "contratto_id": ("contratto_id",),
    "potenza_kw": ("potenza_kw",), "co2eq_t": ("co2eq_t",), "profondita_m": ("profondita_m",),
    "data_esercizio": ("data_esercizio", "messa_in_esercizio", "messa_in_servizio", "in_esercizio_dal", "installata_il", "installato_il"),
    "data_conformita": ("data_conformita", "conformita_il"),
}  # fmt: skip


def riga_registro(impianto: NuovoImpianto, tabella: str, regola: str | None = None) -> dict[str, Any]:
    """Valori della riga nuova nel registro: solo i campi che esistono e che l'utente può scrivere."""
    from common.manutenzione.registri import REGISTRI

    colonne = REGISTRI[tabella].modello.__table__.columns
    valori: dict[str, Any] = {}

    def metti(campo: str, v: Any) -> None:
        c = colonne.get(campo)
        if c is None or v in (None, "") or c.info.get("sola_lettura") or c.info.get("sistema"):
            return
        opzioni = c.info.get("opzioni")
        if opzioni:
            v = next((o for o in opzioni if str(o).lower() == str(v).lower()), None) or \
                next((o for o in opzioni if str(v).lower() in str(o).lower()), None)  # fmt: skip
            if v is None:
                return
        lunghezza = getattr(c.type, "length", None)
        valori[campo] = v[:lunghezza] if isinstance(v, str) and lunghezza else v

    for origine, nomi in _CAMPI.items():
        for n in nomi:
            metti(n, getattr(impianto, origine))
    for c in ("descrizione", "denominazione"):
        if c not in valori:
            metti(c, TIPI[impianto.tipo])
    termica = impianto.potenza_termica_kw if impianto.tipo == "gruppo_elettrogeno" else impianto.potenza_kw
    metti("potenza_mw", termica / 1000 if termica is not None else None)
    for campo, v in (PER_CODICE[regola].valori if regola in PER_CODICE else {}).items():
        metti(campo, v)
    return valori


# ------------------------------------------------------------------------------------------------------ regole di griglia

async def prepara_impianto(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    u = unito(valori, attuale, "data_fine_lavori", "data_esercizio", "operazione", "potenza_kw", "potenza_termica_kw",
              "capacita_mc", "co2eq_t", "profondita_m")  # fmt: skip
    for c in ("potenza_kw", "potenza_termica_kw", "capacita_mc", "co2eq_t", "profondita_m"):
        if u[c] is not None and u[c] < 0:
            raise RegolaViolata(f"{NuovoImpianto.__table__.columns[c].info['etichetta']}: non può essere negativo")
    return valori


async def adempimenti(sessione, impianto_ids: list[int]) -> list[Adempimento]:
    if not impianto_ids:
        return []
    return list((await sessione.scalars(select(Adempimento).where(Adempimento.impianto_id.in_(impianto_ids), valido(Adempimento))
                                        .order_by(Adempimento.id))).all())  # fmt: skip


def stessa_riga(a: Adempimento, b: Adempimento) -> bool:
    """I due adempimenti dello stesso impianto riguardano la stessa riga di registro (es. denuncia e verifica della terra)."""
    ra, rb = PER_CODICE.get(a.regola), PER_CODICE.get(b.regola)
    return ra is not None and rb is not None and registro_di(ra) is not None and registro_di(ra) == registro_di(rb) and ra.valori == rb.valori


async def dopo_impianto(sessione, impianto: NuovoImpianto) -> None:
    """Sede e date corrette sull'impianto passano agli adempimenti ancora da fare; un termine scritto a mano resta."""
    dati = {c: getattr(impianto, c) for c in ("tipo", "operazione", FINE, ESERCIZIO, CONFORMITA)}
    for a in await adempimenti(sessione, [impianto.id]):
        a.sede_id, a.padiglione_id = impianto.sede_id, impianto.padiglione_id
        if a.stato == "da fare" and a.regola in PER_CODICE:
            nuovo = termine(PER_CODICE[a.regola], dati)
            if a.termine is None or a.termine == a.termine_regola:
                a.termine = nuovo
            a.termine_regola = nuovo


async def dopo_elimina_impianto(sessione, impianto: NuovoImpianto) -> None:
    for a in await adempimenti(sessione, [impianto.id]):
        a.valido_al, a.modificato_da = impianto.valido_al, impianto.modificato_da


async def prepara_adempimento(sessione, valori: dict[str, Any], attuale=None) -> dict[str, Any]:
    u = unito(valori, attuale, "impianto_id", "stato", "motivo", "fatto_il")
    impianto = await sessione.get(NuovoImpianto, u["impianto_id"]) if u["impianto_id"] else None
    if impianto is None or impianto.valido_al is not None:
        raise RegolaViolata("Impianto inesistente: gli adempimenti nascono da un nuovo impianto")
    valori["sede_id"], valori["padiglione_id"] = impianto.sede_id, impianto.padiglione_id
    if u["stato"] == "non dovuto" and not str(u["motivo"] or "").strip():
        raise RegolaViolata("Per «non dovuto» serve il motivo")
    if u["stato"] == "fatto":
        if data(u["fatto_il"]) and data(u["fatto_il"]) > date.today():
            raise RegolaViolata("«Fatto il» è una data futura")
        valori["fatto_il"] = data(u["fatto_il"]) or date.today()
    elif u["fatto_il"] is not None:
        valori["fatto_il"] = None
    return valori


def etichetta(o: NuovoImpianto) -> str:
    return " – ".join(x for x in (f"{TIPI.get(o.tipo, o.tipo)} ({o.operazione or 'installato'})", o.descrizione, o.ubicazione) if x)[:160]


TABELLE = [
    Tabella("mt_nuovi_impianti", NuovoImpianto, "manutenzione.nuovi_impianti", "altro", "Nuovi impianti", etichetta, decrescente=True,
            prepara=prepara_impianto, dopo=dopo_impianto, dopo_elimina=dopo_elimina_impianto),
    Tabella("mt_adempimenti", Adempimento, "manutenzione.nuovi_impianti", "altro", "Adempimenti dei nuovi impianti",
            lambda o: (o.che_cosa or "")[:160], ordine="termine", scadenza="termine", prepara=prepara_adempimento),
]  # fmt: skip
