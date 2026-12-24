"""Certificato di pagamento degli acconti (23/12/2026): `calcola` è una funzione pura, da valori a passaggi.

Tutto si calcola sul progressivo dall'inizio dei lavori e poi per differenza:

    netto progressivo (lavori ribassati + sicurezza + altri importi)
    − ritenuta 0,50% − eventuale ritenuta di garanzia − recupero dell'anticipazione − detrazioni (tutti progressivi)
    − certificati precedenti
    = credito dell'impresa, IVA esclusa

IVA (decisione dell'ufficio): ritenute, recupero, detrazioni e certificati precedenti gravano sulla quota al 22%; se non
basta, il resto va sulla quota successiva con un avviso. Con più certificati e più aliquote questo criterio può fatturare a
un'aliquota più di quanto maturato: `calcola` se ne accorge e lo dice; `criterio_iva="per_aliquota"` toglie i certificati
precedenti ciascuno dalla sua aliquota.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from common.contabilita.lettere import in_lettere
from common.contabilita.norme import (
    FINE_SOSPENSIONE, GIORNI_PAGAMENTO, GIORNI_PAGAMENTO_MASSIMI, SOGLIA_SEMPLIFICATA, SOGLIA_VERIFICA, norma, termini,
)  # fmt: skip
from common.contabilita.numeri import ZERO, cent, d, euro, somma, testo

RITENUTA = Decimal("0.50")
PRINCIPALE = Decimal("22")
QUOTA_PRINCIPALE, PER_ALIQUOTA = "quota_principale", "per_aliquota"
SCISSIONE, ORDINARIO, INVERSIONE = "scissione", "ordinario", "inversione"
REGIMI = {SCISSIONE: "Scissione dei pagamenti", ORDINARIO: "IVA pagata all'impresa", INVERSIONE: "Inversione contabile"}
PROPORZIONALE, PERCENTUALE, IMPORTO, SOSPESO = "proporzionale", "percentuale", "importo", "sospeso"
RECUPERI = {PROPORZIONALE: "In proporzione ai lavori eseguiti", PERCENTUALE: "Percentuale fissa sui lavori eseguiti",
            IMPORTO: "Importo indicato", SOSPESO: "Recupero sospeso"}  # fmt: skip

VERIFICHE = (
    ("sal_firmato", "SAL adottato e firmato dal direttore dei lavori"),
    ("registro", "Registro di contabilità firmato dall'impresa"),
    ("riserve", "Riserve dell'impresa verificate"),
    ("durc", "DURC regolare dell'impresa e dei subappaltatori"),
    ("inadempimenti", "Verifica degli inadempimenti presso l'agente della riscossione"),
    ("conto", "Conto dedicato comunicato dall'impresa"),
    ("cig_cup", "CIG e CUP controllati"),
)
VERIFICHE_SALDO = (
    ("collaudo", "Certificato di collaudo o di regolare esecuzione approvato"),
    ("garanzia_saldo", "Garanzia sulla rata di saldo"),
    ("congruita", "DURC di congruità della manodopera, per i lavori edili"),
)
ACCONTO, SALDO = "acconto", "saldo"


def _imp(v: Any, nome: str, negativo: bool = False) -> Decimal:
    n = d(v)
    if n is None:
        return ZERO
    if n < 0 and not negativo:
        raise ValueError(f"{nome}: serve un importo positivo")
    return cent(n)


def _perc(v: Any, nome: str) -> Decimal:
    n = d(v)
    if n is None:
        return ZERO
    if not ZERO <= n <= 100:
        raise ValueError(f"{nome}: serve una percentuale da 0 a 100")
    return n


def _p(v: Decimal) -> str:
    n = -v.normalize().as_tuple().exponent
    return f"{euro(v, 0 if n <= 0 else max(n, 2))}%"


def _recupero(a: dict, netto: Decimal, contratto: Decimal, avvisi: list[str], giorno: date | None) -> tuple[Decimal, str]:
    """(recupero progressivo, spiegazione)."""
    erogata, gia = _imp(a.get("importo"), "Anticipazione"), _imp(a.get("gia_recuperato"), "Anticipazione già recuperata")
    if not erogata:
        return ZERO, ""
    modo = a.get("modo") or PROPORZIONALE
    if modo == PROPORZIONALE:
        if not contratto:
            raise ValueError("Per il recupero proporzionale dell'anticipazione serve l'importo del contratto")
        r = cent(erogata * netto / contratto)
        come = f"{euro(erogata)} × {euro(netto)} ÷ {euro(contratto)}"
    elif modo == PERCENTUALE:
        p = _perc(a.get("percentuale"), "Percentuale di recupero")
        r, come = cent(netto * p / 100), f"{_p(p)} di {euro(netto)}"
    elif modo == IMPORTO:
        r, come = _imp(a.get("importo_progressivo"), "Recupero progressivo"), "importo progressivo indicato"
    elif modo == SOSPESO:
        r, come = gia, "recupero sospeso: resta quanto già recuperato"
        if giorno and giorno > FINE_SOSPENSIONE:
            avvisi.append("La sospensione del recupero (art. 1-bis D.L. 107/2026) vale fino al 31/12/2026: verifica se è stata prorogata")
    else:
        raise ValueError("Modo di recupero dell'anticipazione non previsto")
    if r > erogata:
        r, come = erogata, f"{come}, fermato all'anticipazione erogata"
    if r < gia:
        avvisi.append(f"Il recupero calcolato ({euro(r)}) è minore di quello già fatto ({euro(gia)}): resta quello già fatto")
        r, come = min(gia, erogata), "recupero già fatto nei certificati precedenti"
    return r, come


def _togli(quote: dict[Decimal, Decimal], importo: Decimal) -> tuple[Decimal, list[Decimal]]:
    """Toglie `importo` dalle quote, prima dal 22% e poi dalla più alta; restituisce ciò che non ci sta e le aliquote usate."""
    usate = []
    for al in sorted(quote, key=lambda a: (a != PRINCIPALE, -a)):
        tolto = min(max(quote[al], ZERO), importo)
        if tolto > 0:
            quote[al] -= tolto
            importo -= tolto
            usate.append(al)
    return importo, usate


def calcola(dati: dict[str, Any]) -> dict[str, Any]:
    """Passaggi e risultati del certificato. Importi in ingresso: testo, numeri o Decimal; in uscita Decimal (vedi `per_json`).

    dati: `ripartizione` [{voce, importo, aliquota_iva}] progressiva del SAL; `importo_contratto`; `ritenuta_percentuale`
    (0,50 se assente); `garanzia_percentuale`; `anticipazione` {importo, modo, percentuale, importo_progressivo,
    gia_recuperato}; `precedenti` [{numero, data, importo, imponibili: {aliquota: importo}}]; `detrazioni_precedenti` e
    `detrazioni` [{descrizione, importo, riduce_imponibile}]; `subappaltatori` [{nome, importo}]; `regime_iva`;
    `criterio_iva`; `data`; `tipo` acconto o saldo (il saldo svincola le ritenute e chiude il recupero);
    `data_riferimento` (adozione del SAL o collaudo) e `giorni_pagamento` per i termini; `riscontro` del totale con la
    stampa di PriMus; `piu_finanziamenti`. ValueError con un messaggio per l'utente."""
    giorno = date.fromisoformat(str(dati["data"])[:10]) if dati.get("data") else None
    avvisi: list[str] = []
    passaggi: list[dict[str, Any]] = []

    def passo(codice: str, etichetta: str, importo: Decimal, come: str = "", segno: str = "") -> None:
        passaggi.append({"codice": codice, "etichetta": etichetta, "come": come, "importo": importo, "segno": segno})

    saldo = dati.get("tipo") == SALDO
    regime = dati.get("regime_iva") or SCISSIONE
    if regime not in REGIMI:
        raise ValueError("Regime IVA non previsto")
    righe = [r for r in dati.get("ripartizione") or [] if _imp(r.get("importo"), "Importo del SAL", negativo=True)]
    if not righe:
        raise ValueError("Il SAL non ha importi")
    quote: dict[Decimal, Decimal] = {}
    for r in righe:
        al = d(r.get("aliquota_iva"))
        if al is None:
            if regime != INVERSIONE:
                raise ValueError(f"Manca l'aliquota IVA di «{r.get('voce') or 'una quota del SAL'}»")
            al = ZERO
        if not ZERO <= al <= 100:
            raise ValueError("Aliquota IVA non valida")
        importo = _imp(r["importo"], "", negativo=True)
        quote[al] = quote.get(al, ZERO) + importo
        passo("quota", r.get("voce") or "Lavori", importo, f"a tutto il SAL{f', IVA {_p(al)}' if regime != INVERSIONE else ''}", "+")
    maturato = dict(quote)
    netto = somma(quote.values())
    passo("netto", "Netto progressivo", netto, "somma delle quote del SAL", "=")
    contratto = _imp(dati.get("importo_contratto"), "Importo del contratto")
    if contratto and netto > contratto:
        avvisi.append(f"Il SAL ({euro(netto)}) supera l'importo del contratto ({euro(contratto)}) di {euro(netto - contratto)} euro")

    p = RITENUTA if d(dati.get("ritenuta_percentuale")) is None else _perc(dati["ritenuta_percentuale"], "Ritenuta")
    ritenuta = ZERO if saldo else cent(netto * p / 100)
    passo("ritenuta", f"Ritenuta {_p(p)} a garanzia dei contributi", ritenuta, f"{'svincolata con il saldo' if saldo else f'{_p(p)} di {euro(netto)}'} "
          f"({norma('ritenuta', giorno)})", "-")  # fmt: skip
    if p != RITENUTA and not saldo:
        avvisi.append(f"La ritenuta è {_p(p)}: per legge è {_p(RITENUTA)}, e si svincola solo nella liquidazione finale")
    pg = _perc(dati.get("garanzia_percentuale"), "Ritenuta di garanzia")
    garanzia = ZERO if saldo else cent(netto * pg / 100)
    if saldo and pg:
        passo("garanzia", f"Ritenuta di garanzia {_p(pg)} prevista dal contratto", ZERO, "svincolata con il saldo", "-")
    elif garanzia:
        passo("garanzia", f"Ritenuta di garanzia {_p(pg)} prevista dal contratto", garanzia, f"{_p(pg)} di {euro(netto)}", "-")
    a = dati.get("anticipazione") or {}
    if saldo and _imp(a.get("importo"), "Anticipazione"):
        recupero, come = _imp(a["importo"], ""), "con il saldo l'anticipazione è recuperata per intero"
    else:
        recupero, come = _recupero(a, netto, contratto, avvisi, giorno)
    if come:
        passo("recupero", "Recupero progressivo dell'anticipazione", recupero, come, "-")
    detrazioni_prima = _imp(dati.get("detrazioni_precedenti"), "Detrazioni precedenti")
    detrazioni, fuori_iva = ZERO, []
    if detrazioni_prima:
        passo("detrazioni_precedenti", "Detrazioni già fatte nei certificati precedenti", detrazioni_prima, "", "-")
    for x in dati.get("detrazioni") or []:
        importo, nome = _imp(x.get("importo"), "Detrazione"), (x.get("descrizione") or "Detrazione").strip()
        if not importo:
            continue
        if x.get("riduce_imponibile"):
            detrazioni += importo
            passo("detrazione", nome, importo, "riduce l'imponibile", "-")
        else:
            fuori_iva.append((nome, importo))
    precedenti = ZERO
    imponibili_prima: dict[Decimal, Decimal] = {}
    ripartiti = True
    for x in dati.get("precedenti") or []:
        importo = _imp(x.get("importo"), "Certificato precedente", negativo=True)
        precedenti += importo
        parti = {d(k): _imp(v, "", negativo=True) for k, v in (x.get("imponibili") or {}).items()}
        if somma(parti.values()) != importo:
            parti, ripartiti = {}, False
        for k, v in parti.items():
            imponibili_prima[k] = imponibili_prima.get(k, ZERO) + v
        quando = str(x.get("data") or "")
        quando = f" del {quando[8:10]}/{quando[5:7]}/{quando[:4]}" if len(quando) >= 10 else ""
        passo("precedente", f"Certificato n. {x.get('numero') or '–'}{quando}", importo, "già certificato, IVA esclusa", "-")

    da_togliere = ritenuta + garanzia + recupero + detrazioni_prima + detrazioni
    credito = netto - da_togliere - precedenti
    passo("credito", "Credito dell'impresa, IVA esclusa", credito, "netto progressivo meno le trattenute e i certificati precedenti", "=")
    per_aliquota = dati.get("criterio_iva") == PER_ALIQUOTA
    if per_aliquota:
        for al, v in imponibili_prima.items():
            quote[al] = quote.get(al, ZERO) - v
        da_togliere += precedenti - somma(imponibili_prima.values())  # certificati di cui non si conosce l'aliquota
        for al, v in quote.items():
            if v < 0:
                da_togliere, quote[al] = da_togliere - v, ZERO
                avvisi.append(f"Al {_p(al)} è già stato certificato più di quanto maturato: la differenza si toglie dalle altre aliquote")
    else:
        da_togliere += precedenti
    resto, usate = _togli(quote, da_togliere)
    if resto > 0:
        avvisi.append(f"Le trattenute e i certificati precedenti superano il SAL di {euro(resto)} euro: non c'è un credito da certificare")
    elif len(usate) > 1:
        avvisi.append(f"La quota al {_p(usate[0])} non basta per trattenute e certificati precedenti: il resto è stato tolto da quella al "
                      f"{' e al '.join(_p(x) for x in usate[1:])}")  # fmt: skip
    if not per_aliquota and len(maturato) > 1 and ripartiti and imponibili_prima and resto <= 0:
        for al in sorted(maturato):
            fatto = imponibili_prima.get(al, ZERO) + quote[al]
            if fatto > maturato[al]:
                avvisi.append(f"Con questo certificato gli imponibili al {_p(al)} arrivano a {euro(fatto)} euro, ma a quell'aliquota sono maturati "
                              f"{euro(maturato[al])}: togliendo ogni certificato precedente dalla sua aliquota non succede")  # fmt: skip

    iva_righe = []
    for al in sorted(quote, reverse=True):
        if quote[al]:
            iva_righe.append({"aliquota": al, "imponibile": quote[al], "iva": ZERO if regime == INVERSIONE else cent(quote[al] * al / 100)})
    iva = somma(r["iva"] for r in iva_righe)
    for r in iva_righe if regime != INVERSIONE else []:
        passo("iva", f"IVA {_p(r['aliquota'])}", r["iva"], f"{_p(r['aliquota'])} di {euro(r['imponibile'])}", "+")
    totale = credito + iva
    passo("totale", "Totale del certificato", totale, "credito più IVA" if regime != INVERSIONE else "senza IVA: inversione contabile", "=")

    subappaltatori = [{"nome": (x.get("nome") or "").strip(), "importo": v} for x in dati.get("subappaltatori") or []
                      if (v := _imp(x.get("importo"), "Pagamento al subappaltatore"))]  # fmt: skip
    if any(not x["nome"] for x in subappaltatori):
        raise ValueError("Indica il nome di ogni subappaltatore da pagare direttamente")
    impresa = credito
    for x in subappaltatori:
        impresa -= x["importo"]
        passo("subappaltatore", f"Da pagare direttamente a {x['nome']}", x["importo"], f"IVA esclusa ({norma('subappalto', giorno)})", "-")
    for nome, importo in fuori_iva:
        impresa -= importo
        passo("detrazione_pagamento", nome, importo, "si toglie dal pagamento, non dall'imponibile", "-")
    if subappaltatori or fuori_iva:
        passo("impresa", "Da pagare all'impresa, IVA esclusa", impresa, "", "=")
    if impresa < 0 <= credito:
        avvisi.append("Pagamenti diretti e detrazioni superano il credito dell'impresa")
    _altri_avvisi(dati, contratto, netto, avvisi)
    giorni = d(dati.get("giorni_pagamento")) or Decimal(GIORNI_PAGAMENTO)
    if not 1 <= giorni <= GIORNI_PAGAMENTO_MASSIMI:
        raise ValueError(f"I giorni per il pagamento vanno da 1 a {GIORNI_PAGAMENTO_MASSIMI}")
    entro = termini(date.fromisoformat(str(dati["data_riferimento"])[:10]) if dati.get("data_riferimento") else None, int(giorni))
    if entro and giorno and giorno > entro["certificato"]:
        avvisi.append(f"Il certificato andava emesso entro il {entro['certificato']:%d/%m/%Y} ({norma('saldo' if saldo else 'certificato', giorno)})")
    dicitura = {SCISSIONE: f"IVA versata direttamente all'Erario: scissione dei pagamenti, {norma('scissione', giorno)}.",
                INVERSIONE: f"Operazione in inversione contabile, {norma('inversione', giorno)}: l'IVA è assolta dal committente.",
                ORDINARIO: "IVA pagata all'impresa insieme al credito."}[regime]  # fmt: skip
    return {
        "passaggi": passaggi, "netto_progressivo": netto, "ritenuta": ritenuta, "garanzia": garanzia, "recupero": recupero,
        "detrazioni": detrazioni_prima + detrazioni, "precedenti": precedenti, "credito": credito, "iva_righe": iva_righe, "iva": iva,
        "totale": totale, "impresa": impresa, "subappaltatori": subappaltatori, "imponibili": {testo(r["aliquota"]): r["imponibile"] for r in iva_righe},
        "importo_in_lettere": in_lettere(credito), "dicitura_iva": dicitura, "regime_iva": regime, "avvisi": avvisi, "tipo": SALDO if saldo else ACCONTO, "termini": entro,
        "emettibile": credito > 0 and resto <= 0 and impresa >= 0,
    }  # fmt: skip


def _altri_avvisi(dati: dict[str, Any], contratto: Decimal, netto: Decimal, avvisi: list[str]) -> None:
    riscontro = dati.get("riscontro")
    if riscontro is not None:
        if riscontro.get("atteso") is None:
            avvisi.append("Il totale del SAL non è stato confrontato con la stampa di PriMus")
        elif not riscontro.get("uguale"):
            avvisi.append(f"Il totale lordo del SAL calcolato da AURA ({euro(d(riscontro.get('calcolato')))}) non coincide con la stampa di PriMus "
                          f"({euro(d(riscontro['atteso']))})")  # fmt: skip
    if contratto and contratto < SOGLIA_SEMPLIFICATA:
        avvisi.append(f"Lavori sotto {euro(SOGLIA_SEMPLIFICATA, 0)} euro: è ammessa la contabilità semplificata, con il visto del direttore dei lavori sulle "
                      "fatture (art. 12, comma 11-bis, allegato II.14)")  # fmt: skip
    if dati.get("piu_finanziamenti"):
        avvisi.append("Più finanziamenti: servono documenti contabili e certificati distinti per ogni fonte (art. 12, comma 7, allegato II.14)")


def verifiche(dati: dict[str, Any], calcolo: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """L'elenco di verifica con le spunte dell'utente; la verifica fiscale serve solo sopra la soglia."""
    giorno = date.fromisoformat(str(dati["data"])[:10]) if dati.get("data") else None
    fatte = dati.get("verifiche") or {}
    out = []
    for chiave, etichetta in (*VERIFICHE, *(VERIFICHE_SALDO if dati.get("tipo") == SALDO else ())):
        if chiave == "inadempimenti":
            etichetta += f" ({norma('verifica', giorno)}, pagamenti oltre {euro(SOGLIA_VERIFICA, 0)} euro)"
            serve = calcolo is None or d(calcolo["impresa"]) > SOGLIA_VERIFICA
        else:
            serve = True
        x = fatte.get(chiave) or {}
        out.append({"chiave": chiave, "etichetta": etichetta, "serve": serve, "fatta": bool(x.get("fatta")), "data": x.get("data"), "nota": x.get("nota")})
    return out


def per_json(v: Any) -> Any:
    """Decimal → testo con il punto, anche dentro liste e dizionari; date → aaaa-mm-gg."""
    if isinstance(v, Decimal):
        return testo(v)
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, dict):
        return {testo(k) if isinstance(k, Decimal) else k: per_json(x) for k, x in v.items()}
    return [per_json(x) for x in v] if isinstance(v, list | tuple) else v


def componi_dati(scelte: dict[str, Any], ripartizione: list[dict], importo_contratto: Decimal | None, emessi: list[dict[str, Any]]) -> dict[str, Any]:
    """I dati per `calcola`: le scelte dell'utente, la ripartizione del SAL e i certificati già emessi in AURA (dal più
    vecchio: numero, data, importo, imponibili, recupero_anticipazione e detrazioni progressive), a cui si aggiungono quelli
    scritti a mano (`precedenti_a_mano`, emessi prima di usare AURA)."""
    ultimo = emessi[-1] if emessi else {}
    a = dict(scelte.get("anticipazione") or {})
    if ultimo:
        a["gia_recuperato"] = max(d(ultimo.get("recupero_anticipazione")) or ZERO, d(a.get("gia_recuperato")) or ZERO)
    return {
        **scelte, "ripartizione": ripartizione, "anticipazione": a, "importo_contratto": scelte.get("importo_contratto") or importo_contratto,
        "precedenti": [*(scelte.get("precedenti_a_mano") or []),
                       *({"numero": c["numero"], "data": per_json(c["data"]), "importo": c["importo"], "imponibili": c.get("imponibili")} for c in emessi)],
        "detrazioni_precedenti": ultimo.get("detrazioni") if ultimo else scelte.get("detrazioni_precedenti"),
    }  # fmt: skip
