"""Lettori dei formati con cui le Regioni pubblicano i prezzari, e unione dei file dello stesso prezzario (23/12/2026).

Strutture riscontrate sulle edizioni 2023-2027: XML «EASY» (Piemonte, Sardegna, Toscana, Campania, Bolzano), XML di Lombardia, Veneto e
Basilicata, CSV della tariffa del Lazio. Gli XML grandi si leggono in sequenza, un articolo per volta. In tutti gli XML con le analisi si
leggono solo gli articoli, mai le risorse che li compongono, e il prezzo è quello con spese generali e utile.
"""

from __future__ import annotations

import html
import io
import re
import zipfile
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from decimal import Decimal
from typing import Any

from lxml import etree

from common.contabilita import prezzari_lettura as L
from common.contabilita.prezzari_lettura import Prezzario, PrezzarioNonValido, Voce, _nome, _testo

_SICURO = {"resolve_entities": False, "no_network": True, "load_dtd": False, "huge_tree": False, "remove_comments": True, "remove_pis": True}

# --------------------------------------------------------------------------- XML: pulizia e lettura in sequenza

_RIMANDI_VIETATI = re.compile(rb"&#(?:0*(?:[0-8]|1[124-9]|2\d|3[01])|[xX]0*(?:[0-8bcefBCEF]|1[0-9a-fA-F]));")
_CONTROLLI = bytes(c for c in range(32) if c not in (9, 10, 13))


def pulisci(contenuto: bytes) -> tuple[bytes, list[str]]:
    """(XML leggibile, avvisi): toglie i caratteri che l'XML vieta, corregge la codifica dichiarata male e gli accenti guasti."""
    avvisi = []
    if contenuto[:2] in (b"\xff\xfe", b"\xfe\xff"):
        try:
            t = contenuto.decode("utf-16")
        except UnicodeDecodeError as e:
            raise PrezzarioNonValido("Il file XML ha una codifica dei caratteri non valida") from e
        t = re.sub(r"^\s*<\?xml[^>]*\?>", "", t)
        if "├" in t:  # «densit├á»: UTF-8 letto come cp850 da chi ha scritto il file
            try:
                t = t.encode("cp850").decode("utf-8")
                avvisi.append("Nel file le lettere accentate sono guaste: AURA le ha ricostruite")
            except UnicodeError:
                avvisi.append("Nel file le lettere accentate sono guaste e non si ricostruiscono: controlla le descrizioni")
        return t.encode(), avvisi
    # «&#22;» sta per le virgolette (codice 22 esadecimale scritto come decimale)
    contenuto, n = _RIMANDI_VIETATI.subn(lambda m: b"&#34;" if m[0] == b"&#22;" else b" ", contenuto)
    pulito = contenuto.translate(None, _CONTROLLI)
    n += len(contenuto) - len(pulito)
    if n:
        avvisi.append(f"Il file contiene {n} caratteri vietati nell'XML: sostituiti con le virgolette o tolti")
    return pulito, avvisi


def _errore_xml(e: Exception) -> PrezzarioNonValido:
    return PrezzarioNonValido(f"Il file XML non è valido (riga {getattr(e, 'lineno', None) or '?'})")


def _eventi(contenuto: bytes, **k: Any) -> Iterator[tuple[str, Any]]:
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)", contenuto[:100_000], re.I):
        raise PrezzarioNonValido("Il file XML contiene una DTD: non viene letto")
    primo = True
    try:
        for evento, e in etree.iterparse(io.BytesIO(contenuto), **_SICURO, **k):
            if primo and e.getroottree().docinfo.doctype:
                raise PrezzarioNonValido("Il file XML contiene una DTD: non viene letto")
            primo = False
            yield evento, e
    except (etree.XMLSyntaxError, ValueError) as e:
        if isinstance(e, PrezzarioNonValido):
            raise
        raise _errore_xml(e) from e


def _elementi(contenuto: bytes, *nomi: str) -> Iterator[Any]:
    """Gli elementi con quei nomi, uno per volta; quelli già passati si tolgono dalla memoria."""
    for _, e in _eventi(contenuto, events=("end",), tag=[f"{{*}}{n}" for n in nomi]):
        yield e
        e.clear()
        for x in (e, *e.iterancestors()):
            while x.getprevious() is not None:
                del x.getparent()[0]


def riconosci(contenuto: bytes) -> str | None:
    """Il formato XML regionale, dalla radice e dai primi elementi."""
    radice, nomi = "", set()
    for n, (_, e) in enumerate(_eventi(contenuto, events=("start",))):
        radice = radice or _nome(e)
        nomi.add(_nome(e))
        if n > 400:
            break
    if radice == "Prezzario" and {"Contenuto", "Articolo", "livello1"} <= nomi:
        return "easy"
    if "dettaglio_voce" in nomi:
        return "lombardia"
    if radice == "prezzario" and {"settore", "capitolo", "paragrafo", "prezzo"} <= nomi:
        return "veneto"
    if radice == "Prezzario" and {"Capitolo", "Categoria", "Voce", "Sottovoce"} <= nomi:
        return "basilicata"
    return None


def leggi_xml(contenuto: bytes, formato: str) -> Prezzario:
    p = {"easy": easy, "lombardia": lombardia, "veneto": veneto, "basilicata": basilicata}[formato](contenuto)
    p.scala = "percento"
    if len(p.voci) > L.MASSIMO_VOCI:
        raise PrezzarioNonValido(f"Il file ha più di {L.MASSIMO_VOCI} voci")
    return p


class _Numeri:
    """Numeri di una colonna: si raccolgono come testi e si leggono alla fine, quando si sa come la colonna scrive i decimali."""

    def __init__(self, p: Prezzario):
        self.p, self.dati = p, {}

    def metti(self, campo: str, v: Voce, t: str | None) -> None:
        if t and t.strip():
            self.dati.setdefault(campo, []).append((v, t.strip()))

    def leggi(self, campo: str, nome: str = "") -> dict[int, Decimal]:
        """{id della voce: numero}. Un numero che non si legge è un problema della voce (se ha un nome)."""
        dati, out = self.dati.get(campo, []), {}
        lettore, ambiguo = L._lettore_numeri(t for _, t in dati)
        if ambiguo and len(dati) > 3 and campo == "prezzo":
            self.p.dubbio("Prezzi con il punto e tre cifre («1.234»): letti come decimali (1,234)")
        for v, t in dati:
            try:
                n = lettore(t)
            except ValueError:
                if nome:
                    self.p.problemi.append({"tipo": "numero", "codice": v.codice, "origine": v.origine, "messaggio": f"{nome}: «{t[:40]}» non è un numero"})
                continue
            if n is not None:
                out[id(v)] = n
        return out


# --------------------------------------------------------------------------- EASY

_LIVELLO = re.compile(r"livello(\d+)$")


def easy(contenuto: bytes) -> Prezzario:
    """Articolo = voce: livelli (gli ultimi due sono la descrizione, i primi i capitoli), um, prezzo; Analisi = risorse che non si
    leggono, tranne le incidenze sul prezzo."""
    p = Prezzario("XML EASY")
    n = _Numeri(p)
    aumenti: set[int] = set()  # voci in percentuale
    for i, e in enumerate(_elementi(contenuto, "Articolo", "intestazione")):
        if _nome(e) == "intestazione":
            d = next((x for x in e if _nome(x) == "dettaglio"), None)
            area = (d.get("area") or "") if d is not None else ""
            p.titolo = " ".join(x for x in ("Prezzario", e.get("autore"), d.get("anno") if d is not None else "", f"({area})" if area else "") if x)
            continue
        codice = _testo(e.get("codice"))
        if not codice:
            p.righe_saltate += 1
            continue
        figli: dict[str, Any] = {}
        for f in e:
            figli.setdefault(_nome(f), f)
        livelli = [figli[k] for k in sorted((k for k in figli if _LIVELLO.match(k)), key=lambda k: int(k[7:]))]
        testi = [_testo(x.text) or _testo(x.get("descrizionebreve")) for x in livelli]
        brevi = [re.sub(r"\s+", " ", _testo(x.get("descrizionebreve")) or L.titolo_breve(t))[:150] for x, t in zip(livelli, testi, strict=True)]
        alti = max(len(livelli) - 2, 0)
        note = [t for k in range(alti + 1, len(livelli) + 1) if (t := _testo(figli[f"annotazionelivello{k}"].text if f"annotazionelivello{k}" in figli else ""))]
        base = L.unisci(*(t for t in testi[:alti] if L.scheda(t)), *testi[alti:])
        ultimo = testi[-1] if testi and not L.vuoto(testi[-1]) else ""
        um = _testo(figli["um"].text) if "um" in figli else ""
        v = Voce(codice, "\n".join([base, *(f"Nota: {t}" for t in note)]), None, ultimo[:500] if ultimo and ultimo != base else None,
                 L.CORPO.get(um, um) or None, capitolo=L.SEPARATORE.join(dict.fromkeys(x for x in brevi[:alti] if x)) or None, ordine=i,
                 origine=f"articolo {i}")  # fmt: skip
        p.voci.append(v)

        def testo(nome: str, figli=figli) -> str | None:
            return figli[nome].text if nome in figli else None

        prezzo = testo("prezzo")
        if not (prezzo or "").strip() and (testo("percentuale") or "").strip():
            prezzo, v.um = testo("percentuale"), v.um or "%"
            aumenti.add(id(v))
        n.metti("prezzo", v, prezzo)
        for campo in ("prezzosenzasgutil", "spesegenerali", "utilidiimpresa"):
            n.metti(campo, v, testo(campo))
        analisi = {_nome(x): x for x in figli["Analisi"] if _nome(x) != "vocedettaglio"} if "Analisi" in figli else {}
        if "prezzo" in analisi:
            n.metti("analisi", v, analisi["prezzo"].get("valore"))
            n.metti("prezzosenzasgutil", v, analisi["totaleparziale"].get("valore") if "totaleparziale" in analisi else None)
        for nome, campo in (("incidenzamanodopera", "manodopera"), ("incidenzasicurezza", "sicurezza")):
            x = analisi.get(nome, figli.get(nome))
            if x is not None:
                n.metti(campo, v, x.get("percentuale") or x.text)
                n.metti(f"{campo}_euro", v, x.get("valore"))
    if not p.voci:
        raise PrezzarioNonValido("Il file XML non contiene articoli")
    prezzi, costi, analisi = n.leggi("prezzo", "Prezzo"), n.leggi("prezzosenzasgutil"), n.leggi("analisi")
    spese, utili = n.leggi("spesegenerali"), n.leggi("utilidiimpresa")
    manodopera, euro, sicurezza = n.leggi("manodopera", "Manodopera %"), n.leggi("manodopera_euro"), n.leggi("sicurezza", "Sicurezza %")
    diversi, quote = [], []
    for v in p.voci:
        k = id(v)
        prezzo, costo = prezzi.get(k), costi.get(k)
        if prezzo == 0 and not costo and not analisi.get(k):  # zero scritto al posto di un prezzo che manca
            prezzo = None
        if k in aumenti and prezzo:  # «aumento del 50%» è scritto 63,80 con spese e utile, che sono già nel prezzo da aumentare
            prezzo -= spese.get(k, 0) + utili.get(k, 0)
        v.prezzo, v.sicurezza = L._prezzo(prezzo), None if k not in sicurezza else L.percento(sicurezza[k])
        if prezzo is None:
            continue
        atteso = analisi.get(k) or (costo + spese.get(k, 0) + utili.get(k, 0) if costo and k in spese else None)
        if atteso and v.um != "%" and abs(atteso - prezzo) > max(Decimal("0.02"), prezzo / 500):
            diversi.append(v)
            p.problemi.append({"tipo": "verifica", "codice": v.codice, "origine": v.origine,
                               "messaggio": f"il prezzo ({prezzo.normalize():f}) non coincide con costo, spese e utile dello stesso file "
                                            f"({atteso.normalize():f}): importato il prezzo"})  # fmt: skip
        if k in manodopera:
            v.manodopera = L.percento(manodopera[k])
            quote.append((v, L.MANODOPERA, manodopera[k], euro.get(k), costo, prezzo))
    L.porta_al_prezzo(p, quote)
    if len(diversi) > max(3, len(p.voci) * 0.02):
        p.dubbio(f"{len(diversi)} prezzi non coincidono con la somma di costo, spese generali e utile scritta nel file")
    return p


# --------------------------------------------------------------------------- Lombardia


def _capitolo_lombardia(livelli: list[str]) -> str | None:
    """Undici livelli per le opere (gli ultimi ripetono la descrizione), cinque per le risorse: restano quelli utili a scegliere."""
    scelti = [livelli[i] for i in (0, 1, 2, 3, 7, 8)] if len(livelli) > 8 else livelli[:4]
    return L.SEPARATORE.join(dict.fromkeys(x for x in scelti if x)) or None


def um_lombardia(um: str) -> str | None:
    """«1 cad» → «cad», «100 kg» resta; «null nd» = unità non indicata."""
    um = re.sub(r"^1 (?=\D)", "", um.strip())
    return None if um.startswith("null") else um or None


def lombardia(contenuto: bytes) -> Prezzario:
    p = Prezzario("XML Lombardia", titolo="Prezzario Regione Lombardia")
    n = _Numeri(p)
    quote_ru: dict[int, Decimal] = {}
    for i, e in enumerate(_elementi(contenuto, "dettaglio_voce", "riferimenti_voce")):
        if _nome(e) == "riferimenti_voce":
            p.titolo = f"Prezzario Regione Lombardia {_testo(e.findtext('anno'))}".strip()
            continue
        codice = _testo(e.get("codice_voce"))
        if not codice:
            p.righe_saltate += 1
            continue
        livelli = [_testo(e.findtext(f"descr_liv_{k}")) for k in range(1, 12) if e.find(f"descr_liv_{k}") is not None]
        v = Voce(codice, _testo(e.findtext("declaratoria_voce")), um=um_lombardia(_testo(e.get("unita_misura_voce"))),
                 capitolo=_capitolo_lombardia(livelli), ordine=i, origine=f"voce {len(p.voci) + 1} del file")  # fmt: skip
        p.voci.append(v)
        for campo in ("prezzo_voce", "importo_senza_sgui_voce", "rapporto_RU_voce"):
            n.metti("prezzo" if campo == "prezzo_voce" else campo, v, e.get(campo))
        umane = [x.get("importo_risorsa") for x in e.iterfind("risorse/risorsaDTOList") if (x.get("tipologia_risorsa") or "").upper() == "RISORSA UMANA"]
        try:
            quote_ru[id(v)] = sum((Decimal(x) for x in umane if x), Decimal(0))
        except ArithmeticError:
            pass
    prezzi, costi, ru = n.leggi("prezzo", "Prezzo"), n.leggi("importo_senza_sgui_voce"), n.leggi("rapporto_RU_voce", "Manodopera %")
    quote = []
    for v in p.voci:
        k = id(v)
        v.prezzo = L._prezzo(prezzi.get(k))
        if k in ru and v.prezzo:
            v.manodopera = L.percento(ru[k])
            quote.append((v, L.MANODOPERA, ru[k], quote_ru.get(k), costi.get(k), prezzi[k]))
    L.porta_al_prezzo(p, quote)
    return p


# --------------------------------------------------------------------------- Veneto


def _senza_sintesi(breve: str, sintesi: str) -> str:
    """Il testo del prezzo ripete il titolo del paragrafo e a volte sé stesso: resta la parte propria."""
    if L.testo_confronto(breve).startswith(s := L.testo_confronto(sintesi)) and s:
        resto, visti = len(s), 0
        for i, c in enumerate(breve):
            visti += len(L.testo_confronto(c))
            if visti >= resto:
                breve = breve[i + 1 :].strip(" -:.")
                break
    m = re.fullmatch(r"(.{4,}?)\s+\1", breve, re.S)
    return m[1] if m else breve


def veneto(contenuto: bytes) -> Prezzario:
    r = L._radice_xml(contenuto)
    p = Prezzario("XML Veneto", titolo=f"{_testo(r.get('desc')) or 'Prezzario'} Regione Veneto")
    n = _Numeri(p)

    def t(x: Any) -> str:
        return _testo(html.unescape(x or ""))

    for e in r.iter("{*}prezzo"):
        codice, paragrafo = _testo(e.get("cod")), next((a for a in e.iterancestors() if _nome(a) == "paragrafo"), None)
        if not codice or paragrafo is None:
            p.righe_saltate += 1
            continue
        sintesi, estesa = t(paragrafo.findtext("{*}sint")), t(paragrafo.findtext("{*}estesa"))
        propria = _senza_sintesi(t("".join(e.itertext())), sintesi)
        intera = L.unisci(estesa or sintesi, propria)
        ridotta = " ".join(x for x in (sintesi, propria) if x)
        capitoli = [t(a.get("desc")) for a in e.iterancestors() if _nome(a) in ("capitolo", "settore")][::-1]
        v = Voce(codice, intera, um=_testo(e.get("umi")) or None, descrizione_ridotta=ridotta[:500] if ridotta != intera else None,
                 capitolo=L.SEPARATORE.join(dict.fromkeys(c for c in capitoli if c)) or None, ordine=len(p.voci), origine=f"prezzo {len(p.voci) + 1} del file")  # fmt: skip
        p.voci.append(v)
        n.metti("prezzo", v, e.get("val"))
        n.metti("manodopera", v, e.get("man"))
    prezzi, manodopera = n.leggi("prezzo", "Prezzo"), n.leggi("manodopera", "Manodopera %")
    for v in p.voci:
        v.prezzo = L._prezzo(prezzi.get(id(v)))
        v.manodopera = L.percento(manodopera[id(v)]) if id(v) in manodopera and v.prezzo else None
    return p


# --------------------------------------------------------------------------- Basilicata


def basilicata(contenuto: bytes) -> Prezzario:
    """Il codice è diviso fra i livelli: Capitolo.Categoria.Voce.Sottovoce."""
    r = L._radice_xml(contenuto)
    p = Prezzario("XML Basilicata", titolo=f"Prezzario Regione Basilicata {_testo(r.findtext('{*}anno'))}".strip())
    n = _Numeri(p)
    for e in r.iter("{*}Sottovoce"):
        catena = [e, *(a for a in e.iterancestors() if _nome(a) in ("Voce", "Categoria", "Capitolo"))][::-1]
        codici = [_testo(x.findtext("{*}codice")) for x in catena]
        if len(catena) != 4 or not all(codici):
            p.righe_saltate += 1
            continue
        capitolo, categoria, voce, propria = (_testo(x.findtext("{*}descrizione")) for x in catena)
        intera = L.unisci(voce, propria)
        v = Voce(".".join(codici), intera, um=_testo(e.findtext("{*}unitaMisura/{*}codice")) or None,
                 descrizione_ridotta=propria[:500] if propria and propria != intera and not L.vuoto(propria) else None,
                 capitolo=L.SEPARATORE.join(dict.fromkeys(x for x in (capitolo, categoria) if x)) or None, ordine=len(p.voci),
                 origine=f"sottovoce {len(p.voci) + 1} del file")  # fmt: skip
        p.voci.append(v)
        n.metti("prezzo", v, e.findtext("{*}prezzo"))
        n.metti("manodopera", v, e.findtext("{*}manodopera"))
    prezzi, manodopera = n.leggi("prezzo", "Prezzo"), n.leggi("manodopera", "Manodopera %")
    for v in p.voci:
        v.prezzo = L._prezzo(prezzi.get(id(v)))
        v.manodopera = L.percento(manodopera[id(v)]) if id(v) in manodopera else None
    return p


# --------------------------------------------------------------------------- tariffa per parti, senza titoli (Lazio)

_EURO = re.compile(r"-?\s*€\s*-?\s*\d[\d.\s]*(?:,\d+)?")
_CODICE_PARTE = re.compile(r"(?:([A-Z])[. ]?)?(\d+(?:\.+\w{1,6})+\.?|\d{4,}[a-z]*)")


def _spazi(v: Any) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _su(codice: str) -> str:
    """Il codice che contiene questo: «A 1.01.3.c.4» → «A 1.01.3.c», «E01001a» → «E01001», «F 2.02.8a» → «F 2.02.8»."""
    return re.sub(r"(?:\.\w+|(?<=\d)[a-zA-Z]+|(?<=[a-z])\d+|[ .]?\d+)$", "", codice)


def tariffa_per_parti(righe: list[list[str]]) -> Prezzario | None:
    """Tariffa del Lazio: un CSV per parte, senza titoli; codice con la lettera della parte in un'altra colonna, descrizione, u.m.,
    «€ 1 826,34». None se il file non è fatto così."""
    colonne = Counter(i for r in righe for i, c in enumerate(r) if _EURO.fullmatch(c.strip()))
    if not colonne or (k := colonne.most_common(1)[0][0]) < 3 or colonne[k] < 0.8 * colonne.total():
        return None
    letti = []
    for i, r in enumerate(righe, 1):
        r = [_spazi(c) for c in r] + [""] * 4
        davanti = re.sub(r"\s", "", "".join(r[: k - 2]))
        m = None if re.search(r"[A-Za-z]{4}", davanti) else _CODICE_PARTE.fullmatch(davanti)  # «E01. IMPIANTI» è un titolo
        letti.append((i, r, m))
    prezzate = [m for _, r, m in letti if _EURO.fullmatch(r[k])]
    if sum(m is not None for m in prezzate) < 0.8 * len(prezzate):
        return None
    lettere = Counter(m[1] for m in prezzate if m and m[1])
    parte = lettere.most_common(1)[0][0] if lettere else ""
    p = Prezzario("CSV per parti")
    vuote = sum(not "".join(r).strip() for _, r, _ in letti)
    continuo = vuote < len(letti) / 50  # quasi nessuna riga vuota: le premesse valgono per i codici che seguono
    codici = []
    for _, r, m in letti:
        c = "" if m is None else re.sub(r"\.{2,}", ".", m[2]).strip(".")
        codici.append("" if not c else f"{m[1] or parte}{'' if c.isalnum() else ' '}{c}")
    contenitori = {_su(c) for c in codici if c}
    testi: dict[str, str] = {}  # codice → testo intero di chi contiene altre voci
    capitoli: dict[str, str] = {}
    titolo = sezione = capo = premessa = ""
    fresca = False  # la premessa non è ancora stata seguita da un codice
    sospeso: tuple[str, str, str] | None = None
    ultima: Voce | None = None
    albero = None  # tabella degli alberi: {colonna: titolo}
    pianta, misure = ("", ""), []

    def su(codice: str) -> tuple[str, list[str]]:
        padre, percorso = "", []
        while (codice := _su(codice)) and any(c.isdigit() for c in codice):
            if codice in capitoli:
                percorso.append(capitoli[codice])
            elif not padre:
                padre = testi.get(codice, "")
        return padre, [x for x in (titolo, *([capo, sezione] if continuo else percorso[::-1])) if x]

    def voce(codice: str, descrizione: str, um: str, prezzo: str, riga: int) -> Voce | None:
        padre, percorso = su(codice)
        percentuale = prezzo.endswith("%") and um != "%"
        try:
            valore = L._prezzo(L._lettore_numeri(("0,0",))[0](prezzo)) if prezzo else None
        except ValueError:
            p.problemi.append({"tipo": "numero", "codice": codice, "origine": f"riga {riga}", "messaggio": f"Prezzo: «{prezzo[:40]}» non è un numero"})
            valore = None
        intera = L.unisci(padre or premessa, descrizione)
        if percentuale:
            intera += f"\n(percentuale, per {um})" if um else "\n(percentuale)"
        v = Voce(codice, intera, um=("%" if percentuale else um) or None, prezzo=valore, ordine=riga, origine=f"riga {riga}",
                 descrizione_ridotta=descrizione[:500] if descrizione and descrizione != intera else None,
                 capitolo=L.SEPARATORE.join(dict.fromkeys(x[:150] for x in percorso)) or None)  # fmt: skip
        p.voci.append(v)
        return v

    for (riga, r, _), codice in zip(letti, codici, strict=True):
        descrizione, um, prezzo = r[k - 2], r[k - 1], r[k]
        if not "".join(x for x in r if x != "0"):  # riga vuota
            ultima, pianta = None, ("", "")
            continue
        if any(x.lower().startswith("prezzo in ") for x in r):  # titoli della tabella delle specie arboree
            albero = {i: x.replace("€", "").strip() for i, x in enumerate(r) if x and i > k - 2}
            continue
        if albero and (not codice or codice.count(".") == 2) and not _EURO.fullmatch(prezzo) and any(re.fullmatch(r"\d[\d .]*,\d\d", r[i]) for i in albero):
            if codice:
                pianta = (codice, descrizione)
            if pianta[0]:
                misure.append((riga, *pianta, {t: r[i] for i, t in albero.items() if r[i]}))
            else:
                p.problemi.append({"tipo": "senza_codice", "codice": "", "origine": f"riga {riga}", "messaggio": f"prezzo senza codice: «{' '.join(x for x in r if x)[:60]}»"})
            continue
        numero = bool(re.fullmatch(r"-?\s*€?\s*-?\s*\d[\d. ]*(?:,\d+)?\s*%?", prezzo)) and prezzo != "0"
        if codice:
            sospeso, albero = None, None if numero else albero
            if numero:
                ultima = voce(codice, descrizione, um, prezzo, riga)
                premessa, fresca = premessa if descrizione[:1].islower() or fresca else "", False
                testi[codice] = ultima.descrizione
                continue
            padre, _ = su(codice)
            segue = continuo and (descrizione[:1].islower() or (fresca and premessa.endswith(":")))
            fresca = False
            if not segue:
                premessa = ""
            if codice.count(".") == 1 and not continuo and (descrizione.isupper() or (len(descrizione) <= 80 and not descrizione.endswith(":"))):
                capitoli[codice] = descrizione
            else:
                testi[codice] = L.unisci(padre or premessa, descrizione)
            if codice not in contenitori:
                sospeso = (codice, descrizione, um)
            ultima = None
        elif numero:
            if um == "=" or descrizione.lower().startswith("totale"):  # esempi di calcolo nelle avvertenze
                p.righe_saltate += 1
            elif sospeso:
                ultima = voce(sospeso[0], L.unisci(sospeso[1], descrizione), um or sospeso[2], prezzo, riga)
                sospeso = None
            else:
                p.problemi.append({"tipo": "senza_codice", "codice": "", "origine": f"riga {riga}", "messaggio": f"voce senza codice: «{descrizione[:60]}», {prezzo}"})
        else:
            testo = descrizione or "".join(r[: k - 2])
            p.righe_saltate += 1
            if parte and (m := re.fullmatch(rf"{parte}?[. ]*(\d+)", "".join(r[: k - 2]))) and descrizione.isupper():
                capitoli.setdefault(f"{parte} {m[1]}", testo)
                ultima = None
            elif not (titolo or capitoli or p.voci) and (re.fullmatch(rf"{parte}\.?", "".join(r[: k - 2])) and descrizione or re.match(rf"PARTE {parte} - ", testo)):
                titolo = re.sub(r"^PARTE [A-Z] - ", "", testo)
            elif continuo and (m := re.match(rf"{parte}(\d\d)\. (.+)", testo)):
                capo, sezione, premessa = m[2], "", ""
            elif continuo and testo.isupper():
                sezione, premessa = testo, ""
            elif continuo:
                premessa, fresca = testo, True
            elif sospeso:
                sospeso = (sospeso[0], f"{sospeso[1]}\n{testo}", sospeso[2])
            elif ultima:
                ultima.descrizione += f"\n{testo}"
    _alberi(p, misure, titolo)
    if parte and titolo:
        p.titolo = f"Parte {parte} - {titolo}"
    if any(v.um == "%" for v in p.voci):
        p.avvisi.append("Alcune voci sono percentuali di aumento o diminuzione: hanno unità di misura «%»")
    p.voci.sort(key=lambda v: v.ordine)
    return p


def _alberi(p: Prezzario, misure: list[tuple], titolo: str) -> None:
    """Specie arboree: lo stesso codice ha una riga e un prezzo per ogni misura del fusto. Il codice prende la misura fra parentesi."""
    quante = Counter(codice for _, codice, _, _ in misure)
    usati: Counter = Counter()
    for riga, codice, nome, dati in misure:
        prezzi = {t: x for t, x in dati.items() if t.lower().startswith("prezzo")}
        dimensioni = {t: x for t, x in dati.items() if t not in prezzi}
        completo = f"{codice} ({' '.join(list(dimensioni.values())[-1:]) or usati[codice] + 1})" if quante[codice] > 1 else codice
        usati[codice] += 1
        usati[completo] += 1
        if usati[completo] > 1 and completo != codice:
            completo = f"{codice} ({' '.join(dimensioni.values())})"
        if not prezzi:
            continue
        for n, (t, x) in enumerate(prezzi.items()):
            try:
                valore = L._prezzo(L._lettore_numeri(("0,0",))[0](x))
            except ValueError:
                valore = None
            modo = t.lower().removeprefix("prezzo ").strip()
            testo = ", ".join([nome, *(f"{a.lower()} {b}" for a, b in dimensioni.items()), f"fornitura {modo}"])
            p.voci.append(Voce(completo if len(prezzi) == 1 else f"{completo} {modo}", testo, prezzo=valore, ordine=riga,
                               capitolo=L.SEPARATORE.join(x for x in (titolo, "Specie arboree") if x), origine=f"riga {riga}" + (f" ({n + 1})" if n else "")))  # fmt: skip
    if any(n > 1 for n in quante.values()):
        p.avvisi.append(f"{sum(n > 1 for n in quante.values())} codici hanno un prezzo per ogni misura (specie arboree): AURA aggiunge la misura al codice, fra parentesi")


# --------------------------------------------------------------------------- più file dello stesso prezzario

_FAMIGLIE = {"XPWE": "XPWE", "CSV": "CSV", "Excel": "Excel", "XML six": "XML SIX"}  # il resto è XML
_PREFERENZA = ("XML", "XML SIX", "XPWE", "Excel", "CSV")


def dallo_zip(contenuto: bytes) -> list[tuple[Callable[[], bytes], str]]:
    """I file leggibili dentro l'archivio, aperti uno per volta."""
    try:
        with zipfile.ZipFile(io.BytesIO(contenuto)) as z:
            dentro = [i for i in z.infolist() if not i.is_dir() and i.filename.rsplit(".", 1)[-1].lower() in L.ESTENSIONI
                      and not i.filename.lower().endswith(".zip") and not i.filename.startswith("__MACOSX")]  # fmt: skip
    except (zipfile.BadZipFile, OSError) as e:
        raise PrezzarioNonValido("Archivio compresso danneggiato o protetto") from e
    if not dentro:
        raise PrezzarioNonValido("L'archivio compresso non contiene un prezzario leggibile (XPWE, Excel, CSV o XML)")
    if len(dentro) > 100 or sum(i.file_size for i in dentro) > L.MASSIMO_DECOMPRESSO:
        raise PrezzarioNonValido("L'archivio decompresso è troppo grande")

    def apri(i: zipfile.ZipInfo) -> bytes:
        try:
            with zipfile.ZipFile(io.BytesIO(contenuto)) as z, z.open(i) as f:
                dati = f.read(L.MASSIMO_DECOMPRESSO // 2 + 1)  # la dimensione dichiarata può essere falsa
        except (zipfile.BadZipFile, NotImplementedError, OSError, EOFError, RuntimeError) as e:
            raise PrezzarioNonValido("Archivio compresso danneggiato o protetto") from e
        if len(dati) > L.MASSIMO_DECOMPRESSO // 2:
            raise PrezzarioNonValido("Il file decompresso è troppo grande")
        return dati

    return [((lambda i=i: apri(i)), i.filename.rsplit("/", 1)[-1]) for i in sorted(dentro, key=lambda i: i.filename)]


def _famiglia(p: Prezzario) -> str:
    return next((f for k, f in _FAMIGLIE.items() if p.formato.startswith(k)), "XML")


def _edizioni(p: Prezzario) -> set[str]:
    conta = Counter(m[0].casefold() for v in p.voci if (m := L._EDIZIONE.match(v.codice)))
    return {k for k, n in conta.items() if n > len(p.voci) / 10}


def _confronta(a: Iterable[Voce], b: Iterable[Voce]) -> tuple[int, int, int]:
    """(codici comuni, con prezzo diverso, solo in b)."""
    x = {L.chiave(v.codice): v.prezzo for v in a}
    comuni = diversi = soli = 0
    for v in b:
        k = L.chiave(v.codice)
        if k not in x:
            soli += 1
            continue
        comuni += 1
        diversi += None not in (x[k], v.prezzo) and abs(x[k] - v.prezzo) > max(Decimal("0.011"), abs(v.prezzo) / 10_000)
    return comuni, diversi, soli


def insieme(fonti: list[tuple[Callable[[], bytes], str]], mappa: dict[str, str] | None, fogli: list[str] | None, scala: str, doppi: str) -> Prezzario:
    """Un prezzario da più file: le parti si uniscono, le analisi si ignorano, dello stesso elenco in più formati resta il migliore."""
    letti: list[tuple[str, Prezzario]] = []
    analisi, errori = [], []
    piu = len(fonti) > 1
    for apri, nome in fonti:
        miei = [f.removeprefix(f"{nome} / ") for f in fogli if f.startswith(f"{nome} / ")] if fogli and piu else fogli
        if fogli and piu and not miei and nome.rsplit(".", 1)[-1].lower() in ("xlsx", "xlsm", "xls", "csv", "txt"):
            continue
        try:
            p = L.leggi(apri(), nome, mappa, miei, scala, doppi)
        except L.SoloAnalisi:
            analisi.append(nome)
            continue
        except PrezzarioNonValido as e:
            if not piu:
                raise
            errori.append(f"«{nome}» non è stato letto: {e}")
            continue
        letti.append((nome, p))
    if not letti:
        if analisi and not errori:
            raise L.SoloAnalisi("Ci sono solo le analisi dei prezzi, non l'elenco delle voci")
        raise PrezzarioNonValido(errori[0] if errori else "Nessun file da leggere")
    if not piu:
        return letti[0][1]
    famiglie: dict[str, list[tuple[str, Prezzario]]] = {}
    for nome, p in letti:
        famiglie.setdefault(_famiglia(p), []).append((nome, p))
    uniti = {f: _fondi(x, doppi) for f, x in famiglie.items()}

    def merito(f: str) -> tuple:
        p = uniti[f]
        prezzi = sum(v.prezzo is not None for v in p.voci)
        massimo = max((sum(v.prezzo is not None for v in q.voci) for q in uniti.values()), default=0)
        return (not p.incerto, prezzi >= massimo * 0.98, sum(v.manodopera is not None for v in p.voci) > 0, -_PREFERENZA.index(f))

    scelta = max(uniti, key=merito)
    out = uniti.pop(scelta)
    for f, altro in uniti.items():
        comuni, diversi, soli = _confronta(out.voci, altro.voci)
        nomi = ", ".join(f"«{n}»" for n, _ in famiglie[f])
        out.avvisi.insert(0, f"Lo stesso prezzario è in più formati: letto {scelta}, non {f} ({nomi}). Su {comuni} codici comuni, {diversi} prezzi diversi")
        if not altro.voci:
            continue
        if soli > len(altro.voci) * 0.02:
            out.dubbio(f"In {nomi} ci sono {soli} codici che mancano in {scelta}: forse sono parti diverse, da importare tutte")
        if diversi > max(3, comuni * 0.01):
            out.dubbio(f"I due formati hanno {diversi} prezzi diversi: controlla di quale edizione sono")
    for e in errori:
        out.dubbio(e)
    if analisi:
        out.avvisi.append(f"Analisi dei prezzi ignorate: {', '.join(f'«{n}»' for n in analisi)}")
    return out


def _fondi(parti: list[tuple[str, Prezzario]], doppi: str) -> Prezzario:
    if len(parti) == 1:
        nome, p = parti[0]
        p.fogli = [{**f, "nome": f"{nome} / {f['nome']}"} for f in p.fogli]
        return p
    edizioni = set().union(*(_edizioni(p) for _, p in parti))
    out = Prezzario(parti[0][1].formato, scala=next((p.scala for _, p in parti if p.scala), None))
    titoli = [p.titolo for _, p in parti if p.titolo]
    if titoli and len(set(titoli)) == 1:
        out.titolo = titoli[0]
    viste: dict[str, Voce] = {}
    avvisi: dict[str, list[str]] = {}
    colonne: dict[str, L.Colonna] = {}
    uguali = diversi = 0
    for nome, p in parti:
        base = re.sub(r"[_\s]+", " ", nome.rsplit(".", 1)[0]).strip()
        for c in p.colonne:
            colonne.setdefault(c.titolo, c)
        out.fogli += [{**f, "nome": f"{nome} / {f['nome']}"} for f in p.fogli]
        for a in p.avvisi:
            avvisi.setdefault(a, []).append(base)
        out.problemi += [{**x, "origine": f"{base}, {x['origine']}"} for x in p.problemi]
        out.righe_saltate += p.righe_saltate
        out.incerto = out.incerto or p.incerto
        for v in p.voci:
            v.origine, v.capitolo = f"{base}, {v.origine}", v.capitolo or base[:500]
            k = L.chiave(v.codice)
            if (a := viste.get(k)) is not None:
                if a.prezzo == v.prezzo and a.um == v.um:
                    uguali += 1
                    continue
                diversi += a.prezzo != v.prezzo
                quale = "la prima" if doppi == "prima" else "l'ultima"
                out.problemi.append({"tipo": "doppio", "codice": v.codice, "origine": v.origine,
                                     "messaggio": f"codice già presente in un altro file ({a.origine}) con dati diversi (prezzo "
                                                  f"{a.prezzo or 'assente'} e {v.prezzo or 'assente'}): resta {quale}"})  # fmt: skip
                if doppi == "prima":
                    continue
            viste[k] = v
    out.avvisi += [a if len(b) == len(parti) else f"{', '.join(b)}: {a}" for a, b in avvisi.items()]
    comuni = uguali + diversi
    if len(edizioni) > 1:
        out.dubbio(f"I file sembrano di edizioni o Regioni diverse ({', '.join(sorted(e.strip('_-/.: ').upper() for e in edizioni))}): importane una per volta")
    if comuni > min((len(p.voci) for _, p in parti if p.voci), default=0) / 2 and diversi > comuni / 10:
        out.dubbio(f"I file hanno {comuni} codici in comune, {diversi} con prezzi diversi: "
                   "sembrano due versioni dello stesso elenco (due province o due edizioni), non le sue parti")
    elif diversi > max(3, len(viste) * 0.01):
        out.dubbio(f"{diversi} codici sono in più file con prezzi diversi")
    if uguali:
        out.avvisi.append(f"{uguali} voci sono ripetute in più file con lo stesso prezzo: importate una volta")
    out.voci, out.colonne = list(viste.values()), list(colonne.values())
    for n, v in enumerate(out.voci):
        v.ordine = n
    out.avvisi.insert(0, f"Uniti {len(parti)} file: " + ", ".join(f"«{n}» ({len(p.voci)} voci)" for n, p in parti))
    return out
