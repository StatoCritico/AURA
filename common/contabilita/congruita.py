"""Congruità dell'offerta (31/12/2026, progettazione/aura_computi_documenti.md): i numeri del progetto accanto a quelli dichiarati dall'operatore.

AURA confronta, fa il conto economico ed elenca che cosa chiedere. Non dice se un'offerta è anomala: lo valuta il RUP. Un dato che manca resta
vuoto e i conti che ne dipendono dicono che cosa manca.

Norme (lette il 31/12/2026, D.Lgs. 36/2023 con le modifiche del D.Lgs. 209/2024):
- art. 41, c. 14: manodopera e sicurezza sono scorporate dall'importo assoggettato al ribasso; l'operatore può dimostrare che il ribasso
  complessivo dipende da una più efficiente organizzazione aziendale. Il ribasso si calcola comunque sull'importo con la manodopera, tolta la
  sola sicurezza (ANAC, precontenzioso UPREC/PRE/784/2023; Consiglio di Stato, sez. V, 15 luglio 2026, n. 5732): è la scelta predefinita, l'altra resta possibile;
- art. 108, c. 9: nell'offerta economica costi della manodopera e oneri aziendali della sicurezza a pena di esclusione, tranne forniture senza
  posa e servizi di natura intellettuale;
- art. 110: richiesta scritta di spiegazioni con un termine non superiore a quindici giorni (c. 2); niente giustificazioni su trattamenti salariali
  minimi inderogabili e sicurezza (c. 4); il costo del personale non può stare sotto i minimi delle tabelle dell'art. 41, c. 13 (c. 5, lett. d)."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from common.contabilita.numeri import ZERO, cent, d, euro, somma

CON_MANODOPERA, SENZA_MANODOPERA = "con_manodopera", "senza_manodopera"
BASI = {CON_MANODOPERA: "Sull'importo con la manodopera, tolta la sicurezza", SENZA_MANODOPERA: "Sull'importo senza manodopera e senza sicurezza"}
NATURE = {"lavori": "Lavori", "servizi": "Servizi", "servizi_intellettuali": "Servizi di natura intellettuale", "fornitura": "Fornitura senza posa", "fornitura_posa": "Fornitura con posa"}
SENZA_OBBLIGO = ("servizi_intellettuali", "fornitura")  # art. 108, c. 9
GIORNI_MASSIMI = 15  # art. 110, c. 2
AVVERTENZA = ("AURA confronta i numeri e non giudica l'offerta: la valutazione di congruità, serietà, sostenibilità e realizzabilità è del RUP "
              "(art. 110 del D.Lgs. 36/2023).")  # fmt: skip

CAMPI_PROGETTO = {"importo": "Importo a base di gara con la manodopera, senza la sicurezza", "manodopera": "di cui manodopera", "sicurezza": "Costi della sicurezza (PSC o DUVRI)",
                  "spese_generali": "Spese generali del progetto, %", "utile": "Utile del progetto, %"}  # fmt: skip
CAMPI_OFFERTA = {"ribasso": "Ribasso offerto, %", "importo": "Importo offerto, senza la sicurezza del PSC", "manodopera": "Costi della manodopera dichiarati",
                 "oneri_sicurezza": "Oneri aziendali della sicurezza", "materiali": "Materiali", "noli": "Noli e attrezzature", "subappalti": "Subappalti", "altri_costi": "Altri costi diretti",
                 "spese_generali": "Spese generali dichiarate, €", "utile": "Utile dichiarato, €"}  # fmt: skip
COSTI = ("manodopera", "oneri_sicurezza", "materiali", "noli", "subappalti", "altri_costi")
CAMPI_VOCE = {"quantita": "Quantità", "prezzo_progetto": "Prezzo di progetto", "manodopera_progetto": "Manodopera di progetto, %", "prezzo_offerto": "Prezzo offerto", "manodopera": "Manodopera",
              "materiali": "Materiali", "noli": "Noli", "sicurezza": "Sicurezza aziendale", "spese_generali": "Spese generali", "utile": "Utile"}  # fmt: skip
PARTI_VOCE = ("manodopera", "materiali", "noli", "sicurezza", "spese_generali", "utile")
CAMPI_SQUADRA = {"ore": "Ore", "costo": "Costo orario dichiarato", "riferimento": "Costo orario di riferimento"}
CENTESIMO = Decimal("0.01")


def numeri(voci: Mapping[str, Any] | None, campi: Mapping[str, str]) -> dict[str, Decimal | None]:
    """I campi numerici in Decimal; ValueError con il nome del campo per l'utente."""
    fuori = {}
    for k, nome in campi.items():
        try:
            fuori[k] = d((voci or {}).get(k))
        except ValueError as e:
            raise ValueError(f"{nome}: {e}") from e
        if fuori[k] is not None and fuori[k] < 0:
            raise ValueError(f"{nome}: non può essere negativo")
    return fuori


def _perc(parte: Decimal | None, tutto: Decimal | None) -> Decimal | None:
    return cent(parte * 100 / tutto) if parte is not None and tutto else None


def _q(v: Decimal | None) -> str:
    return f"{euro(v)} €"


def importo_offerto(p: Mapping[str, Decimal | None], ribasso: Decimal | None, base: str) -> Decimal | None:
    """L'importo che risulta dal ribasso, senza la sicurezza del PSC."""
    if p["importo"] is None or ribasso is None:
        return None
    if base == SENZA_MANODOPERA:
        if p["manodopera"] is None:
            return None
        return cent((p["importo"] - p["manodopera"]) * (1 - ribasso / 100) + p["manodopera"])
    return cent(p["importo"] * (1 - ribasso / 100))


def calcola(dati: Mapping[str, Any]) -> dict[str, Any]:
    """Conto economico, scostamenti e spiegazioni da chiedere. ValueError se un numero non è valido.

    [dati]: {"natura", "progetto": {...}, "offerta": {..., "base_ribasso", "ccnl", "ccnl_progetto"}, "voci": [...], "squadra": [...]}."""
    natura = dati.get("natura") or "lavori"
    p, grezza = numeri(dati.get("progetto"), CAMPI_PROGETTO), dati.get("offerta") or {}
    o = numeri(grezza, CAMPI_OFFERTA)
    if o["ribasso"] is not None and o["ribasso"] > 100:
        raise ValueError("Ribasso offerto: non può superare 100%")
    if None not in (p["importo"], p["manodopera"]) and p["manodopera"] > p["importo"]:
        raise ValueError("La manodopera del progetto supera l'importo a base di gara: l'importo va scritto con la manodopera compresa")
    base = grezza.get("base_ribasso") or CON_MANODOPERA
    avvisi: list[dict[str, Any]] = []
    richieste: list[dict[str, Any]] = []

    def avviso(codice: str, messaggio: str, a: Decimal | None = None, b: Decimal | None = None) -> None:
        avvisi.append({"codice": codice, "messaggio": messaggio, "progetto": a, "offerta": b})

    def chiedi(codice: str, titolo: str, testo: str, perche: str, norma: str = "") -> None:
        richieste.append({"codice": codice, "titolo": titolo, "testo": testo, "perche": perche, "norma": norma})

    dal_ribasso = importo_offerto(p, o["ribasso"], base)
    ricavo = o["importo"] if o["importo"] is not None else dal_ribasso
    if None not in (o["importo"], dal_ribasso) and abs(o["importo"] - dal_ribasso) > CENTESIMO:
        altra = importo_offerto(p, o["ribasso"], SENZA_MANODOPERA if base == CON_MANODOPERA else CON_MANODOPERA)
        nota = f" Torna invece se il ribasso si applica così: {BASI[SENZA_MANODOPERA if base == CON_MANODOPERA else CON_MANODOPERA].lower()}." if altra is not None and abs(altra - o["importo"]) <= CENTESIMO else ""
        avviso("importo", f"L'importo dichiarato è {_q(o['importo'])}, dal ribasso del {euro(o['ribasso'], 3)}% risulta {_q(dal_ribasso)}: {_q(abs(o['importo'] - dal_ribasso))} di differenza.{nota}", dal_ribasso, o["importo"])
        chiedi("importo", "Importo offerto", f"chiarire l'importo offerto: il ribasso indicato porta a {_q(dal_ribasso)}, mentre l'importo dichiarato è {_q(o['importo'])}", "Ribasso e importo non coincidono")

    # manodopera e oneri aziendali
    obbligo = natura not in SENZA_OBBLIGO
    for k, nome in (("manodopera", "i costi della manodopera"), ("oneri_sicurezza", "gli oneri aziendali della sicurezza")):
        if o[k] is None and obbligo:
            avviso(f"manca_{k}", f"Qui mancano {nome}. L'art. 108, c. 9, li vuole nell'offerta economica a pena di esclusione: controlla l'offerta presentata prima di chiedere spiegazioni.")
        elif o[k] == 0 and obbligo:
            avviso(f"zero_{k}", f"L'operatore dichiara zero per {nome}")
    minore = None not in (p["manodopera"], o["manodopera"]) and o["manodopera"] < p["manodopera"]
    if minore:
        manca = p["manodopera"] - o["manodopera"]
        avviso("manodopera", f"La manodopera dichiarata ({_q(o['manodopera'])}) è inferiore a quella del progetto ({_q(p['manodopera'])}) di {_q(manca)}, il {euro(_perc(manca, p['manodopera']))}%.", p["manodopera"], o["manodopera"])
        chiedi("manodopera", "Costi della manodopera",
               f"dimostrare da che cosa dipende un costo della manodopera di {_q(o['manodopera'])}, inferiore di {_q(manca)} a quello stimato nel progetto ({_q(p['manodopera'])}): organizzazione del lavoro, "
               "numero di addetti, ore e qualifiche, eventuali agevolazioni contributive che non riducono la retribuzione", "Manodopera inferiore a quella del progetto", "art. 41, c. 14")  # fmt: skip
    elif None not in (p["manodopera"], o["manodopera"]) and o["manodopera"] > p["manodopera"]:
        avviso("manodopera_maggiore", f"La manodopera dichiarata supera quella del progetto di {_q(o['manodopera'] - p['manodopera'])}. Da sola non è un segno di difficoltà: conta se il conto economico la copre.", p["manodopera"], o["manodopera"])

    # conto economico dell'offerta
    dichiarati = {k: o[k] for k in COSTI}
    mancano = [CAMPI_OFFERTA[k] for k in COSTI if o[k] is None]
    costi = somma(dichiarati.values()) if any(v is not None for v in dichiarati.values()) else None
    residuo = ricavo - costi if None not in (ricavo, costi) else None
    utile = residuo - o["spese_generali"] if None not in (residuo, o["spese_generali"]) else None
    sg, u = p["spese_generali"], p["utile"]
    costo_progetto = cent(p["importo"] / ((1 + sg / 100) * (1 + u / 100))) if None not in (p["importo"], sg, u) else None
    residuo_progetto = p["importo"] - costo_progetto if costo_progetto is not None else None
    completo = residuo is not None and not mancano
    conto = {"ricavo": ricavo, "costi": costi, "residuo": residuo, "residuo_percentuale": _perc(residuo, ricavo), "residuo_sui_costi": _perc(residuo, costi), "spese_generali": o["spese_generali"],
             "utile": utile, "utile_percentuale": _perc(utile, ricavo), "utile_dichiarato": o["utile"], "completo": completo, "mancano": mancano, "sicurezza": p["sicurezza"],
             "totale_contratto": ricavo + (p["sicurezza"] or ZERO) if ricavo is not None else None, "progetto": {
                 "costi": costo_progetto, "residuo": residuo_progetto, "residuo_percentuale": _perc(residuo_progetto, p["importo"]), "residuo_sui_costi": _perc(residuo_progetto, costo_progetto)}}  # fmt: skip
    if residuo is not None and residuo < 0:
        avviso("costi_oltre", f"I costi dichiarati ({_q(costi)}) superano l'importo offerto ({_q(ricavo)}) di {_q(-residuo)}: non resta niente per spese generali e utile.", None, residuo)
        chiedi("costi_oltre", "Equilibrio dell'offerta", f"spiegare come si coprono i costi dichiarati, {_q(costi)}, con un importo offerto di {_q(ricavo)}", "I costi dichiarati superano il ricavo")
    elif completo and residuo_progetto is not None and conto["residuo_sui_costi"] is not None and conto["residuo_sui_costi"] < conto["progetto"]["residuo_sui_costi"]:
        avviso("residuo", f"Per spese generali e utile restano {_q(residuo)}, il {euro(conto['residuo_sui_costi'])}% dei costi; nel progetto valgono il {euro(conto['progetto']['residuo_sui_costi'])}%.", residuo_progetto, residuo)
        chiedi("residuo", "Spese generali e utile", f"indicare come si dividono fra spese generali e utile i {_q(residuo)} che restano dopo i costi dichiarati, e perché bastano", "Margine inferiore a quello del progetto", "art. 110, c. 3")
    if residuo is not None and residuo >= 0 and mancano:
        chiedi("costi", "Costi non dichiarati", "indicare, con i documenti che li provano (preventivi, contratti, listini), questi costi: " + ", ".join(x.lower() for x in mancano), "Il conto economico non è completo", "art. 110, c. 2 e 3")
    if utile is not None and utile < 0 <= residuo:
        avviso("utile", f"Tolte le spese generali dichiarate ({_q(o['spese_generali'])}) l'utile è negativo: {_q(utile)}.", None, utile)
        chiedi("utile", "Utile", "spiegare come si sostiene un'offerta in cui le spese generali dichiarate superano ciò che resta dopo i costi", "Utile negativo")
    if None not in (utile, o["utile"]) and abs(utile - o["utile"]) > CENTESIMO:
        avviso("utile_dichiarato", f"L'utile dichiarato è {_q(o['utile'])}, dal conto risulta {_q(utile)}.", o["utile"], utile)

    voci = _voci(dati.get("voci") or [], avviso, chiedi, ricavo, o)
    squadra = _squadra(dati.get("squadra") or [], avviso, chiedi, o["manodopera"])
    ccnl, richiesto = (grezza.get("ccnl") or "").strip(), (grezza.get("ccnl_progetto") or "").strip()
    if ccnl and richiesto and ccnl.casefold() != richiesto.casefold():
        avviso("ccnl", f"L'operatore applica il CCNL {ccnl}, i documenti di gara indicano {richiesto}: va verificata l'equivalenza delle tutele (art. 11, c. 4).")
        chiedi("ccnl", "Contratto collettivo", f"trasmettere la dichiarazione di equivalenza delle tutele del CCNL {ccnl} rispetto al CCNL {richiesto}", "CCNL diverso da quello indicato", "art. 11, c. 4")
    if o["manodopera"] is not None and not dati.get("squadra"):
        chiedi("minimi", "Ore, qualifiche e costo orario", "indicare ore, qualifiche e costo orario degli addetti e il contratto collettivo applicato, per il confronto con le tabelle ministeriali del costo del lavoro",
               "Senza ore e qualifiche i minimi salariali non si possono verificare", "art. 41, c. 13, e art. 110, c. 5, lett. d)")  # fmt: skip
    righe = [{"voce": "Importo, senza la sicurezza", "progetto": p["importo"], "offerta": ricavo}, {"voce": "Manodopera", "progetto": p["manodopera"], "offerta": o["manodopera"]},
             *({"voce": CAMPI_OFFERTA[k], "progetto": None, "offerta": o[k]} for k in COSTI[1:]), {"voce": "Totale dei costi", "progetto": costo_progetto, "offerta": costi},
             {"voce": "Resta per spese generali e utile", "progetto": residuo_progetto, "offerta": residuo}]  # fmt: skip
    for r in righe:
        r["differenza"] = r["offerta"] - r["progetto"] if None not in (r["offerta"], r["progetto"]) else None
        r["scostamento"] = _perc(r["differenza"], r["progetto"])
    return {"importo_dal_ribasso": dal_ribasso, "ribasso_effettivo": _perc(p["importo"] - ricavo, p["importo"]) if None not in (p["importo"], ricavo) and p["importo"] else None,
            "righe": righe, "conto": conto, "manodopera": {"minore": minore, "incidenza_progetto": _perc(p["manodopera"], p["importo"]), "incidenza_offerta": _perc(o["manodopera"], ricavo)},
            "voci": voci, "squadra": squadra, "avvisi": avvisi, "spiegazioni": richieste, "avvertenza": AVVERTENZA}  # fmt: skip


def _voci(voci: list[Mapping[str, Any]], avviso, chiedi, ricavo: Decimal | None, o: Mapping[str, Decimal | None]) -> dict[str, Any]:
    """Le giustificazioni voce per voce: importi per unità di misura."""
    righe, totale, mano, tutte, non_tornano, sotto = [], ZERO, ZERO, True, [], []
    for n, v in enumerate(voci, 1):
        nome = v.get("codice") or f"n. {n}"
        try:
            x = numeri(v, CAMPI_VOCE)
        except ValueError as e:
            raise ValueError(f"Voce {nome}, {e}") from e
        parti = [x[k] for k in PARTI_VOCE]
        somma_parti = somma(parti) if any(q is not None for q in parti) else None
        differenza = x["prezzo_offerto"] - somma_parti if None not in (x["prezzo_offerto"], somma_parti) else None
        importo = cent(x["quantita"] * x["prezzo_offerto"]) if None not in (x["quantita"], x["prezzo_offerto"]) else None
        mano_progetto = cent(x["prezzo_progetto"] * x["manodopera_progetto"] / 100) if None not in (x["prezzo_progetto"], x["manodopera_progetto"]) else None
        totale += importo or ZERO
        tutte = tutte and importo is not None
        mano += cent(x["quantita"] * x["manodopera"]) if None not in (x["quantita"], x["manodopera"]) else ZERO
        if differenza is not None and abs(differenza) > CENTESIMO:
            non_tornano.append(nome)
        if None not in (mano_progetto, x["manodopera"]) and x["manodopera"] < mano_progetto:
            sotto.append(nome)
        righe.append({"importo": importo, "somma_parti": somma_parti, "differenza": differenza, "manodopera_progetto": mano_progetto,
                      "ribasso": _perc(x["prezzo_progetto"] - x["prezzo_offerto"], x["prezzo_progetto"]) if None not in (x["prezzo_progetto"], x["prezzo_offerto"]) and x["prezzo_progetto"] else None})  # fmt: skip
    if non_tornano:
        avviso("voci", f"In {_quante(non_tornano)} il prezzo offerto non è la somma delle sue parti: {_elenco(non_tornano)}.")
        chiedi("voci", "Analisi dei prezzi", f"correggere o completare l'analisi di questi prezzi, che non sommano al prezzo offerto: {_elenco(non_tornano, 30)}", "Le parti non sommano al prezzo offerto")
    if sotto:
        avviso("voci_manodopera", f"In {_quante(sotto)} la manodopera dichiarata è inferiore a quella del progetto: {_elenco(sotto)}.")
        chiedi("voci_manodopera", "Manodopera nelle singole voci", f"spiegare tempi e addetti previsti per queste voci: {_elenco(sotto, 30)}", "Manodopera di voce inferiore al progetto", "art. 41, c. 14")
    completo = bool(voci) and tutte
    if completo and ricavo is not None and abs(totale - ricavo) > CENTESIMO * max(len(voci), 1):
        avviso("somma_voci", f"Le voci giustificate sommano {_q(totale)}, l'importo offerto è {_q(ricavo)}. Va bene se l'operatore ha giustificato solo le voci principali.", ricavo, totale)
    return {"righe": righe, "totale": totale if voci else None, "manodopera": mano if voci else None, "completo": completo, "copertura": _perc(totale, ricavo) if voci else None}


def _quante(voci: list) -> str:
    return "una voce" if len(voci) == 1 else f"{len(voci)} voci"


def _elenco(nomi: list[str], massimo: int = 8) -> str:
    return ", ".join(nomi[:massimo]) + (f" e altre {len(nomi) - massimo}" if len(nomi) > massimo else "")


def _squadra(righe: list[Mapping[str, Any]], avviso, chiedi, manodopera: Decimal | None) -> dict[str, Any]:
    """Ore e costo orario per qualifica. Il costo di riferimento lo scrive l'utente dalle tabelle ministeriali del CCNL: AURA non le ha."""
    fuori, totale, ore, tutte, sotto, senza = [], ZERO, ZERO, True, [], []
    for n, r in enumerate(righe, 1):
        nome = (r.get("qualifica") or "").strip() or f"riga {n}"
        try:
            x = numeri(r, CAMPI_SQUADRA)
        except ValueError as e:
            raise ValueError(f"{nome}, {e}") from e
        costo = cent(x["ore"] * x["costo"]) if None not in (x["ore"], x["costo"]) else None
        totale, ore, tutte = totale + (costo or ZERO), ore + (x["ore"] or ZERO), tutte and costo is not None
        if x["riferimento"] is None:
            senza.append(nome)
        elif x["costo"] is not None and x["costo"] < x["riferimento"]:
            sotto.append(f"{nome} ({_q(x['costo'])} contro {_q(x['riferimento'])})")
        fuori.append({"costo_totale": costo, "sotto_riferimento": None if None in (x["costo"], x["riferimento"]) else x["costo"] < x["riferimento"]})
    if sotto:
        avviso("minimi", f"Costo orario sotto il riferimento indicato: {_elenco(sotto)}. Il costo del personale non può stare sotto i minimi delle tabelle ministeriali (art. 110, c. 5, lett. d): da verificare con il CCNL.")
        chiedi("minimi", "Costo orario", f"dimostrare, voce per voce della retribuzione, il costo orario di queste qualifiche: {_elenco(sotto, 30)}. Non sono ammesse giustificazioni sui trattamenti salariali minimi inderogabili",
               "Costo orario sotto il riferimento", "art. 110, c. 4 e 5")  # fmt: skip
    if senza:
        avviso("minimi_non_verificati", f"Minimi salariali non verificati per: {_elenco(senza)}. Scrivi il costo di riferimento dalle tabelle ministeriali del CCNL applicato.")
    if righe and tutte and manodopera is not None and abs(totale - manodopera) > CENTESIMO * len(righe):
        avviso("squadra", f"Ore per costo orario danno {_q(totale)}, la manodopera dichiarata è {_q(manodopera)}: {_q(abs(totale - manodopera))} di differenza.", manodopera, totale)
        chiedi("squadra", "Quadratura della manodopera", f"chiarire la differenza fra la manodopera dichiarata ({_q(manodopera)}) e quella che risulta da ore e costi orari ({_q(totale)})", "I due conti della manodopera non coincidono")
    return {"righe": fuori, "totale": totale if righe else None, "ore": ore if righe else None}


# --------------------------------------------------------------------------- dal computo e dal contratto


def progetto_da(contratto: Mapping[str, Any] | None = None, incidenze: Mapping[str, Any] | None = None, totale: Decimal | None = None, sicurezza: Decimal | None = None) -> dict[str, Any]:
    """I dati del progetto che AURA conosce, ognuno con la sua fonte. Il computo vale più del contratto. [incidenze]: da prospetti.incidenze."""
    fuori: dict[str, Any] = {}
    fonti: dict[str, str] = {}
    note: list[str] = []

    def metti(k: str, v: Decimal | None, fonte: str) -> None:
        if v is not None:
            fuori[k], fonti[k] = v, fonte

    c = contratto or {}
    metti("importo", c.get("importo_base"), "Contratto: importo a base di affidamento")
    metti("manodopera", c.get("importo_manodopera"), "Contratto")
    metti("sicurezza", c.get("importo_sicurezza"), "Contratto")
    if totale is not None:
        metti("importo", totale - (sicurezza or ZERO), "Computo, senza le voci della sicurezza")
        if sicurezza:
            metti("sicurezza", sicurezza, "Computo: voci segnate come sicurezza")
        if incidenze and incidenze.get("manodopera") is not None:
            metti("manodopera", incidenze["manodopera"], "Computo: incidenza della manodopera nei prezzi")
            if incidenze.get("senza_manodopera"):
                note.append(f"{incidenze['senza_manodopera']} articoli del computo non hanno l'incidenza della manodopera: quella del progetto è incompleta")
    elif "importo" in fuori:
        note.append("Controlla se l'importo a base di affidamento del contratto comprende la sicurezza: qui va scritto senza")
    return {"valori": fuori, "fonti": fonti, "note": note}


# --------------------------------------------------------------------------- lettera


def lettera(dati: Mapping[str, Any], titolo: str, operatore: str | None, richieste: list[Mapping[str, str]], giorni: int = GIORNI_MASSIMI, testata: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    """I capoversi della richiesta di spiegazioni, in bozza: [(stile, testo)], con gli stili di disciplinare_word.lettera."""
    righe: list[tuple[str, str]] = [("nota", "BOZZA da completare, protocollare e firmare fuori da AURA"), ("destra", f"Spett.le {operatore or '[operatore economico]'}"), ("destra", "[indirizzo PEC]")]
    righe.append(("oggetto", f"Oggetto: {titolo}. Richiesta di spiegazioni sull'offerta (art. 110, c. 2, del D.Lgs. 36/2023)"))
    righe += [("dato", f"{k}: {v}") for k, v in testata or []]
    righe.append(("testo", "In relazione all'offerta presentata si chiede di fornire per iscritto le spiegazioni che seguono, con i documenti che le provano:"))
    righe += [("numero", f"{r['testo'][:1].lower() + r['testo'][1:]}{f' ({r['norma']} del D.Lgs. 36/2023)' if r.get('norma') else ''}{'.' if n == len(richieste) else ';'}") for n, r in enumerate(richieste, 1)]
    righe.append(("testo", f"Le spiegazioni vanno inviate entro {giorni} giorni dal ricevimento di questa richiesta."))
    righe.append(("testo", "Non sono ammesse giustificazioni sui trattamenti salariali minimi inderogabili stabiliti dalla legge o da fonti autorizzate dalla legge, né sugli oneri di sicurezza (art. 110, c. 4)."))
    righe.append(("testo", "Questa richiesta serve a completare la verifica e non anticipa alcuna valutazione sull'offerta."))
    righe += [("firma", "Il RUP"), ("firma", "[nome e firma]")]
    return righe
