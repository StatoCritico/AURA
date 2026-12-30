"""Importazione da Excel della strategia antincendio e delle attività soggette (23/12/2026).

Un foglio per tabella ([FOGLI]); le intestazioni sono le etichette della griglia, tranne i riferimenti, che si scrivono
per nome: Sede e Padiglione con il codice, Struttura, Lotto e Finanziamento con il nome (anche di una riga nuova dello
stesso file), Contratto e Attività con il codice, Edizione con anno e revisione.

[importa] legge, controlla e scrive nella sessione senza salvare: chi chiama fa `commit` (conferma) o `rollback`
(anteprima), così l'anteprima passa dagli stessi controlli del salvataggio. Le righe che non vanno si scartano con il
motivo e non fermano le altre; una riga già presente (stessa chiave) si aggiorna, e una cella vuota non cancella niente.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from sqlalchemy import select

from common.energia.importa import Fogli, codice_testo, intestazioni, norma
from common.dati_ente import scrittura
from common.patrimonio import tabelle as T
from common.patrimonio.modelli import MODELLI, STRATEGIA
from common.prevenzione_incendi import attivita as PIA
from common.prevenzione_incendi import regole
from common.prevenzione_incendi import strategia as S
from common.prevenzione_incendi.attivita import RegolaViolata

ATTIVITA = "sedi_attivita_pi"
VALORI = "Valori ammessi"
LEGGIMI = "Istruzioni"
SEDE_AIUTO = "Solo se più strutture hanno lo stesso nome"
_k = regole.chiave_nome


@dataclass(frozen=True)
class Foglio:
    nome: str
    tabella: str
    chiave: Callable[[Callable[[str], Any]], tuple]  # dai valori della riga (get) alla chiave naturale
    servono: tuple[str, ...]  # colonne che il foglio deve avere per essere riconosciuto

    @property
    def scheda(self) -> str:
        """Permesso «usa» che serve: prevenzione_incendi.<scheda>."""
        return "prevenzione_incendi." + ("attivita" if self.tabella == ATTIVITA else STRATEGIA[self.tabella].scheda)


# nell'ordine in cui si scrivono: prima le righe a cui le altre si riferiscono
FOGLI = (
    Foglio("Strutture", "pi_strutture", lambda g: (g("sede_id"), g("padiglione_id"), _k(g("denominazione"))), ("sede_id", "denominazione")),
    Foglio("Lotti", "pi_lotti", lambda g: (g("struttura_id"), _k(g("nome"))), ("struttura_id", "nome")),
    Foglio("Finanziamenti", "pi_finanziamenti", lambda g: (_k(g("nome")), _k(g("codice"))), ("nome",)),
    Foglio("Interventi", "pi_interventi", lambda g: (g("struttura_id"), g("lotto_id"), g("step"), _k(g("descrizione"))),
           ("struttura_id", "descrizione")),
    Foglio("Incarichi", "pi_incarichi", lambda g: (g("struttura_id"), _k(g("oggetto"))), ("struttura_id", "oggetto")),
    Foglio("Stime", "pi_stime", lambda g: (g("anno"), _k(g("voce")), g("tipologia"), g("step")), ("anno", "voce")),
    Foglio("SGSA", "pi_sgsa", lambda g: (g("sede_id"), _k(g("denominazione"))), ("sede_id", "denominazione")),
    Foglio("Addetti", "pi_addetti", lambda g: (g("data"),), ("data", "totale")),
    Foglio("Formazione", "pi_formazione", lambda g: (g("anno"), g("tipo"), _k(g("corso"))), ("anno", "corso")),
    Foglio("Spese", "pi_spese_sgsa", lambda g: (g("anno"), _k(g("voce"))), ("anno", "voce")),
    # senza revisione due piani della stessa sede si distinguono dalla data
    Foglio("Piani emergenza", "pi_piani_emergenza",
           lambda g: (g("sede_id"), _k(g("revisione")), None if g("revisione") else g("data")), ("sede_id",)),
    Foglio("Eventi", "pi_eventi", lambda g: (g("sede_id"), g("data"), _k(g("descrizione"))), ("sede_id", "data")),
    Foglio("Riferimenti", "pi_riferimenti", lambda g: (g("tipo"), _k(g("codice"))), ("tipo", "codice")),
    Foglio("Gruppo", "pi_gruppo", lambda g: (_k(g("nome")),), ("nome",)),
    Foglio("Edizioni", "pi_edizioni", lambda g: (g("anno"), _k(g("revisione"))), ("anno",)),
    Foglio("Testi", "pi_testi", lambda g: (g("edizione_id"), _k(g("codice"))), ("edizione_id", "codice")),
    # più attività con lo stesso numero si distinguono per padiglione e descrizione (common/prevenzione_incendi/attivita.py)
    Foglio("Attività", ATTIVITA, lambda g: (g("sede_id"), g("numero"), *PIA.distinzione(g("padiglione_id"), g("descrizione"))),
           ("sede_id", "attivita_id")),
)  # fmt: skip
_PER_NOME = {norma(f.nome): f for f in FOGLI}


@dataclass(frozen=True)
class Colonna:
    campo: str
    titolo: str
    tipo: str
    obbligatoria: bool = False
    aiuto: str = ""
    opzioni: tuple[str, ...] = ()


_AIUTI_RIF = {
    "sede_id": "Codice della sede (1ABC, 12ABC)", "padiglione_id": "Codice del padiglione",
    "struttura_id": "Nome nel documento, come nel foglio Strutture", "lotto_id": "Nome del lotto, come nel foglio Lotti",
    "finanziamento_id": "Nome o codice, come nel foglio Finanziamenti", "contratto_id": "Codice del contratto",
    "edizione_id": "Anno e revisione, es. 2026 – 00", "attivita_id": "Codice dell'elenco DPR 151, es. 74.1.A",
}  # fmt: skip


def colonne(foglio: Foglio) -> list[Colonna]:
    """Colonne del foglio: quelle modificabili nella griglia, più «Sede» dove serve a distinguere due strutture omonime."""
    uscita = []
    for c in T.descrivi(foglio.tabella):
        if c["sola_lettura"] or c["sistema"] or c["tipo"] == "json":
            continue
        uscita.append(Colonna(c["campo"], c["etichetta"], c["tipo"], c["obbligatoria"],
                              _AIUTI_RIF.get(c["campo"], c.get("aiuto", "")), tuple(c.get("opzioni", ()))))  # fmt: skip
        if c["campo"] == "struttura_id" and "sede_id" not in MODELLI[foglio.tabella].__table__.columns:
            uscita.append(Colonna("sede_id", "Sede", "rif", False, SEDE_AIUTO))
    return uscita


def modello_xlsx() -> bytes:
    """Cartella vuota con un foglio per tabella, i titoli con la spiegazione, i menu a tendina e i valori ammessi."""
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    libro = Workbook()
    guida = libro.active
    guida.title = LEGGIMI
    for r in ("Compila solo i fogli che ti servono; gli altri lasciali vuoti.",
              "Le colonne con * sono obbligatorie per le righe nuove. Il commento di ogni titolo dice che cosa scrivere.",
              "Sede: il suo codice (1ABC, 12ABC). Struttura: lo stesso nome del foglio Strutture.",
              "Date gg/mm/aaaa, percentuali da 0 a 100, sì/no nelle caselle a due scelte.",
              "Prima di salvare AURA mostra un'anteprima. Reimportando il file le righe già presenti si aggiornano;",
              "una cella vuota lascia il valore che c'è in AURA."):  # fmt: skip
        guida.append([r])
    guida.column_dimensions["A"].width = 110
    valori = libro.create_sheet(VALORI)
    elenchi: dict[tuple[str, ...], str] = {}
    for f in FOGLI:
        ws = libro.create_sheet(f.nome)
        for i, c in enumerate(colonne(f), start=1):
            cella = ws.cell(1, i, c.titolo + (" *" if c.obbligatoria else ""))
            cella.font = Font(bold=True)
            if c.aiuto:
                cella.comment = Comment(c.aiuto, "AURA")
            lettera = get_column_letter(i)
            ws.column_dimensions[lettera].width = max(12, min(45, len(str(cella.value)) + 3))
            opzioni = c.opzioni or (("sì", "no") if c.tipo == "booleano" else ())
            if not opzioni:
                continue
            if opzioni not in elenchi:
                n = len(elenchi) + 1
                for j, v in enumerate((f"{f.nome}: {c.titolo}" if c.opzioni else "Sì o no", *opzioni), start=1):
                    valori.cell(j, n, v).font = Font(bold=j == 1)
                valori.column_dimensions[get_column_letter(n)].width = 32
                elenchi[opzioni] = f"'{VALORI}'!${get_column_letter(n)}$2:${get_column_letter(n)}${len(opzioni) + 1}"
            scelta = DataValidation(type="list", formula1=elenchi[opzioni], allow_blank=True)
            ws.add_data_validation(scelta)
            scelta.add(f"{lettera}2:{lettera}2000")
        ws.freeze_panes = "A2"
    libro.move_sheet(valori, offset=len(FOGLI))
    uscita = BytesIO()
    libro.save(uscita)
    return uscita.getvalue()


# --------------------------------------------------------------------------- lettura

@dataclass
class Riga:
    foglio: Foglio
    numero: int  # nel foglio di Excel
    celle: dict[str, Any]


@dataclass
class Letto:
    righe: list[Riga] = field(default_factory=list)
    fogli: list[Foglio] = field(default_factory=list)  # quelli con almeno una riga
    ignorati: list[str] = field(default_factory=list)
    colonne_ignorate: list[str] = field(default_factory=list)


def _titolo(v: Any) -> str:
    return norma(str(v or "").replace("*", " "))


def leggi(fogli: Fogli) -> Letto:
    """Righe compilate dei fogli riconosciuti, nell'ordine di [FOGLI]. ValueError se un foglio non ha i suoi titoli."""
    letto = Letto()
    trovati: dict[str, list[list[Any]]] = {}
    for nome, righe in fogli.items():
        f = _PER_NOME.get(norma(nome))
        if f is not None:
            trovati[f.nome] = righe
        elif norma(nome) not in (norma(VALORI), norma(LEGGIMI)):
            letto.ignorati.append(nome)
    for f in FOGLI:
        righe = trovati.get(f.nome)
        if not righe or not any(v not in (None, "") for r in righe for v in r):
            continue
        cols = colonne(f)
        per_titolo = {k: c for c in cols for k in (norma(c.titolo), norma(c.campo))}
        servono = {norma(c.titolo) for c in cols if c.campo in f.servono}
        pulite = [[_titolo(v) if v is not None else None for v in r] for r in righe[:20]]
        trovata = intestazioni(pulite, servono)
        if trovata is None:
            titoli = ", ".join(c.titolo for c in cols if c.campo in f.servono)
            raise ValueError(f"Foglio «{f.nome}»: mancano i titoli delle colonne ({titoli}). Usa il modello di AURA")
        i, nomi = trovata
        dove = {j: per_titolo[t].campo for t, j in nomi.items() if t in per_titolo}
        sistema = {norma(c["etichetta"]) for c in T.descrivi(f.tabella) if c["sola_lettura"] or c["sistema"]}
        letto.colonne_ignorate += [f"{f.nome}: {str(righe[i][j]).strip()}" for t, j in nomi.items()
                                   if t and t not in per_titolo and t not in sistema]  # fmt: skip
        prima = len(letto.righe)
        for n, r in enumerate(righe[i + 1:], start=i + 2):
            celle = {campo: r[j] for j, campo in dove.items() if j < len(r) and r[j] is not None and str(r[j]).strip() != ""}
            if celle:
                letto.righe.append(Riga(f, n, celle))
        if len(letto.righe) > prima:
            letto.fogli.append(f)
    return letto


# --------------------------------------------------------------------------- scrittura

class _Scartata(ValueError):
    """Riga che non si importa, con il motivo per l'utente."""


class _SenzaSede(_Scartata):
    pass


SEDE_DA_INDICARE = "sede da indicare"


@dataclass
class _Giro:
    sessione: Any
    utente: str | None
    sedi: Any  # common.energia.codici.Sedi
    padiglioni: dict[int, dict[str, int]] = field(default_factory=dict)
    strutture: list[tuple[int, int, str]] = field(default_factory=list)  # id, sede, nome confrontabile
    lotti: dict[tuple[int, str], list[int]] = field(default_factory=dict)
    finanziamenti: dict[str, set[int]] = field(default_factory=dict)
    edizioni: list[tuple[int, int, str]] = field(default_factory=list)
    contratti: dict[str, int] | None = None
    attivita: dict[str, tuple[int, int]] | None = None
    strutture_scartate: dict[str, list[tuple[int | None, str]]] = field(default_factory=dict)  # nome → (sede, motivo)
    lotti_scartati: dict[tuple[int, str], str] = field(default_factory=dict)
    admin: bool = False
    firmate: list[int] = field(default_factory=list)  # edizioni importate già firmate: la copia dei dati si fa alla fine

    # ---- riferimenti scritti per nome

    def sede(self, v: Any) -> int:
        codice = re.split(r"\s+[–-]\s+", codice_testo(v) or "")[0].strip().upper()
        id_ = self.sedi.per_codice.get(codice)
        if id_ is None:
            raise _SenzaSede(f"{SEDE_DA_INDICARE}: " + (f"il codice «{codice}» non c'è in AURA" if codice else "la colonna Sede è vuota"))
        return id_

    async def padiglione(self, v: Any, sede_id: int | None) -> int:
        testo = codice_testo(v) or ""
        testo = testo.zfill(3) if testo.isdigit() else testo
        if sede_id is not None and sede_id not in self.padiglioni:
            from common.energia.edifici import padiglioni_di

            self.padiglioni[sede_id] = {}
            for p in await padiglioni_di(self.sessione, sede_id):
                for k in (p.codice, p.codice[-3:], p.nome):
                    if k:
                        self.padiglioni[sede_id].setdefault(norma(k), p.id)
        id_ = self.padiglioni.get(sede_id, {}).get(norma(re.split(r"\s+–\s+", testo)[0]))
        if id_ is None:
            raise _Scartata(f"padiglione «{testo}» non trovato nella sede")
        return id_

    def struttura(self, v: Any, sede_id: int | None) -> int:
        nome = _k(v)
        trovate = [i for i, s, n in self.strutture if n == nome and sede_id in (None, s)]
        scartate = [m for s, m in self.strutture_scartate.get(nome, []) if sede_id is None or s in (None, sede_id)]
        if scartate and (sede_id is None or not trovate):
            raise _Scartata(f"{scartate[0]} (struttura «{v}»)")
        if len(trovate) > 1:
            raise _Scartata(f"più strutture si chiamano «{v}»: indica la sede")
        if not trovate:
            raise _Scartata(f"struttura «{v}» non trovata: aggiungila nel foglio Strutture")
        return trovate[0]

    def lotto(self, v: Any, struttura_id: int | None) -> int:
        k = (struttura_id, _k(v))
        ids = self.lotti.get(k, [])
        if len(ids) == 1:
            return ids[0]
        raise _Scartata(f"più lotti della struttura si chiamano «{v}»" if ids else
                        self.lotti_scartati.get(k) or f"lotto «{v}» non trovato nella struttura")  # fmt: skip

    def finanziamento(self, v: Any) -> int:
        ids = self.finanziamenti.get(_k(codice_testo(v)), set())
        if len(ids) != 1:
            raise _Scartata(f"finanziamento «{v}» " + ("ripetuto: indica il codice" if ids else "non trovato: aggiungilo nel foglio Finanziamenti"))
        return next(iter(ids))

    def edizione(self, v: Any) -> int:
        m = re.match(r"\s*(\d{4})(?:\s*(?:[–/-]|rev\.?|revisione)*\s*(.*))?$", codice_testo(v) or "", re.I)
        anno, rev = (int(m[1]), _k(m[2])) if m else (None, "")
        ids = [i for i, a, r in self.edizioni if a == anno and (not rev or r == rev)]
        if len(ids) != 1:
            raise _Scartata(f"edizione «{v}» " + ("con più revisioni: scrivi anche la revisione" if ids else "non trovata: aggiungila nel foglio Edizioni"))
        return ids[0]

    async def contratto(self, v: Any) -> int:
        if self.contratti is None:
            from common.dati_ente.modelli import Contratto

            self.contratti = {c.upper(): i for i, c in (await self.sessione.execute(
                select(Contratto.id, Contratto.codice).where(Contratto.valido_al.is_(None), Contratto.codice.is_not(None)))).all()}  # fmt: skip
        codice = re.split(r"\s+[–-]\s+", codice_testo(v) or "")[0].strip().upper()
        if codice not in self.contratti:
            raise _Scartata(f"contratto «{codice}» non trovato")
        return self.contratti[codice]

    async def attivita_soggetta(self, v: Any) -> tuple[int, int]:
        """(id, numero) dell'attività dal codice N.s.C."""
        if self.attivita is None:
            from common.prevenzione_incendi.modelli import AttivitaPI as A

            self.attivita = {c.upper(): (i, n) for i, c, n in (await self.sessione.execute(
                select(A.id, A.codice, A.numero).where(A.valido_al.is_(None)))).all()}  # fmt: skip
        m = re.match(r"\s*(\d{1,2})\s*[./]\s*(\d{1,2})\s*[./]\s*([ABC])\b", str(v), re.I)
        codice = f"{int(m[1])}.{int(m[2])}.{m[3].upper()}" if m else str(v).strip()
        if codice not in self.attivita:
            raise _Scartata(f"attività «{codice}» non trovata nell'elenco del DPR 151 (codice N.s.C, es. 74.1.A)")
        return self.attivita[codice]

    # ---- dopo il salvataggio o lo scarto di una riga

    def ricorda(self, tabella: str, id_: int, g: Callable[[str], Any]) -> None:
        if tabella == "pi_strutture":
            self.strutture.append((id_, g("sede_id"), _k(g("denominazione"))))
        elif tabella == "pi_lotti":
            self.lotti.setdefault((g("struttura_id"), _k(g("nome"))), []).append(id_)
        elif tabella == "pi_finanziamenti":
            for v in (g("nome"), g("codice")):
                if v:
                    self.finanziamenti.setdefault(_k(v), set()).add(id_)
        elif tabella == "pi_edizioni":
            self.edizioni.append((id_, g("anno"), _k(g("revisione"))))


async def _sedi(sessione):
    from common.energia.codici import Sedi
    from common.dati_ente.modelli import Sede

    righe = (await sessione.execute(select(Sede.id, Sede.codice, Sede.denominazione, Sede.localita, Sede.indirizzo)
                                    .where(Sede.valido_al.is_(None)))).all()  # fmt: skip
    return Sedi(list(righe), {})


async def _valori(giro: _Giro, r: Riga) -> tuple[dict[str, Any], list[str]]:
    """Valori della riga per il modello, con i riferimenti risolti."""
    celle, valori, avvisi = dict(r.celle), {}, []
    propria = "sede_id" in MODELLI[r.foglio.tabella].__table__.columns
    sede = celle.pop("sede_id", None)
    sede_id = giro.sede(sede) if propria or sede is not None else None
    if propria:
        valori["sede_id"] = sede_id
    if "struttura_id" in celle:
        valori["struttura_id"] = giro.struttura(celle.pop("struttura_id"), sede_id)
        if sede_id is None:  # per il padiglione del lotto
            sede_id = next(s for i, s, _ in giro.strutture if i == valori["struttura_id"])
    for campo, v in celle.items():
        if campo == "padiglione_id":
            valori[campo] = await giro.padiglione(v, sede_id)
        elif campo == "lotto_id":
            valori[campo] = giro.lotto(v, valori.get("struttura_id"))
        elif campo == "finanziamento_id":
            valori[campo] = giro.finanziamento(v)
        elif campo == "contratto_id":
            valori[campo] = await giro.contratto(v)
        elif campo == "edizione_id":
            valori[campo] = giro.edizione(v)
        elif campo == "attivita_id":
            valori[campo], valori["numero"] = await giro.attivita_soggetta(v)
        else:
            valori[campo] = T.converti(r.foglio.tabella, campo, v)
            if campo == "percentuale" and valori[campo] is not None and 0 < valori[campo] <= 1:
                avvisi.append("percentuale fino a 1: per il 70% scrivi 70, non 0,7")
    return valori, avvisi


def _presenti(f: Foglio, oggetti: list) -> dict[tuple, Any]:
    """Righe già in AURA per chiave naturale (la prima, se ripetuta; per le attività prima quelle non cessate)."""
    uscita: dict[tuple, Any] = {}
    if f.tabella == ATTIVITA:
        oggetti = sorted(oggetti, key=lambda o: o.stato == "cessata")
    for o in oggetti:
        uscita.setdefault(f.chiave(lambda c, o=o: getattr(o, c)), o)
    return uscita


def _nome(r: Riga) -> str:
    """Come chiamare la riga nell'anteprima."""
    for c in ("denominazione", "nome", "descrizione", "oggetto", "voce", "corso", "titolo", "attivita_id", "codice", "revisione", "anno", "data"):
        if (v := r.celle.get(c)) is not None:
            v = f"{v:%d/%m/%Y}" if hasattr(v, "strftime") else (codice_testo(v) or "")
            return v[:90]
    return ""


async def _scrivi(giro: _Giro, r: Riga, presenti: dict[tuple, Any], viste: dict[tuple, int]) -> dict[str, Any]:
    f, s = r.foglio, giro.sessione
    valori, avvisi = await _valori(giro, r)
    # le colonne della chiave lasciate vuote valgono «vuoto»: la riga giusta è quella che le ha vuote anche in AURA
    k = f.chiave(valori.get)
    if k in viste:
        motivo = f"ripetuta: è la stessa della riga {viste[k]}"
        if f.tabella == ATTIVITA:
            motivo += f" (altra attività n. {valori.get('numero')}: indica il padiglione o una descrizione diversa)"
        raise _Scartata(motivo)
    viste[k] = r.numero
    attuale = presenti.get(k)
    if f.tabella == ATTIVITA and attuale is None:
        simili = {o.id: o for c, o in presenti.items() if c[:2] == k[:2] and o.stato != "cessata"}
        if len(simili) == 1 and k[2:] == PIA.distinzione(None, None):  # senza padiglione né descrizione: è quella che c'è
            attuale = next(iter(simili.values()))
        elif simili:
            avvisi.append(f"nella sede c'è già un'attività n. {valori.get('numero')}: questa si aggiunge come altro impianto")
    if attuale is not None and f.tabella == ATTIVITA and attuale.stato == "cessata" and attuale.attivita_id != valori.get("attivita_id"):
        attuale = None  # la vecchia, di un'altra sottoclasse, resta cessata
    etichette = {c["campo"]: c["etichetta"] for c in T.descrivi(f.tabella)}
    if attuale is not None:
        diversi = {c: v for c, v in valori.items() if v is not None and T.serializza(getattr(attuale, c)) != T.serializza(v)}
        if not diversi:
            return {"esito": "invariate", "avvisi": avvisi}
        campi = [etichette[c] for c in diversi if c != "numero"]
        if regole.riservato(f.tabella, diversi, attuale) and not giro.admin:
            raise _Scartata(regole.RISERVATO)
        diversi = await _prepara(s, f.tabella, diversi, attuale)
        for c, v in diversi.items():
            setattr(attuale, c, v)
        scrittura.segna_modifica(attuale, giro.utente)
        await s.flush()
        return {"esito": "aggiornate", "campi": campi, "avvisi": avvisi}
    mancano = [c.titolo for c in colonne(f) if c.obbligatoria and valori.get(c.campo) in (None, "")]
    if mancano:
        raise _Scartata(f"manca: {', '.join(mancano)}")
    if regole.riservato(f.tabella, {c: v for c, v in valori.items() if v is not None}) and not giro.admin:
        raise _Scartata(regole.RISERVATO)
    firmata = f.tabella == "pi_edizioni" and valori.get("stato") == regole.FIRMATA
    if firmata:  # documento già firmato fuori da AURA
        if not giro.admin:
            raise _Scartata("un'edizione già firmata la importa solo l'amministratore")
        if not valori.get("data_firma") or not valori.get("documento"):
            raise _Scartata("edizione già firmata: servono «Firmata il» e «File firmato»")
        valori["stato"] = S.STATI_EDIZIONE[0]
    valori = await _prepara(s, f.tabella, {c: v for c, v in valori.items() if v is not None}, None)
    nuovo = await scrittura.inserisci(s, MODELLI[f.tabella], giro.utente, valori, origine="import")
    if firmata:
        giro.firmate.append(nuovo)
    giro.ricorda(f.tabella, nuovo, valori.get)
    return {"esito": "nuove", "avvisi": avvisi}


async def _prepara(s, tabella: str, valori: dict[str, Any], attuale) -> dict[str, Any]:
    if tabella == ATTIVITA:
        return await PIA.prepara_attivita_sede(s, valori, attuale)
    return await regole.prepara(s, tabella, valori, attuale)


ESITI = ("nuove", "aggiornate", "invariate", "scartate", "sede_da_indicare")


async def importa(sessione, letto: Letto, utente: str | None, admin: bool = False,
                  intestazione: dict[str, Any] | None = None) -> dict[str, Any]:
    """Controlla e scrive (senza commit) le righe lette. Esiti: nuove, aggiornate, invariate, scartate (con `motivo`),
    sede_da_indicare (sede vuota o inesistente). Una riga che dipende da una struttura non importata è fra le scartate
    con lo stesso motivo."""
    giro = _Giro(sessione, utente, await _sedi(sessione), admin=admin)
    esistenti: dict[str, list] = {}
    for f in FOGLI:
        if f in letto.fogli or f.tabella in ("pi_strutture", "pi_lotti", "pi_finanziamenti", "pi_edizioni"):
            m = MODELLI[f.tabella]
            esistenti[f.tabella] = list((await sessione.scalars(select(m).where(m.valido_al.is_(None)).order_by(m.id))).all())
            for o in esistenti[f.tabella]:
                giro.ricorda(f.tabella, o.id, lambda c, o=o: getattr(o, c, None))
    righe: list[dict[str, Any]] = []
    per_foglio = {f.nome: dict.fromkeys(ESITI, 0) for f in letto.fogli}
    da_indicare: list[dict[str, Any]] = []
    for f in letto.fogli:
        presenti, viste = _presenti(f, esistenti[f.tabella]), {}
        for r in (x for x in letto.righe if x.foglio is f):
            base = {"foglio": f.nome, "riga": r.numero, "nome": _nome(r)}
            try:
                esito = await _scrivi(giro, r, presenti, viste)
            except (_Scartata, T.ValoreNonValido, RegolaViolata) as e:
                motivo = str(e)
                esito = {"esito": "sede_da_indicare" if isinstance(e, _SenzaSede) else "scartate", "motivo": motivo, "avvisi": []}
                _segna_scartata(giro, r, motivo)
                if isinstance(e, _SenzaSede):
                    da_indicare.append({**base, "codice": codice_testo(r.celle.get("sede_id")),
                                        "proposte": [p["etichetta"] for p in giro.sedi.proposte(base["nome"])]})  # fmt: skip
            per_foglio[f.nome][esito["esito"]] += 1
            righe.append({**base, **esito})
    for id_ in giro.firmate:  # dopo tutti i fogli: la copia comprende testi e dati importati insieme
        from common.prevenzione_incendi import documento as D

        composto = D.componi(await D.carica(sessione, id_))
        composto.intestazione.update(intestazione or {})
        edizione = await sessione.get(S.Edizione, id_)
        edizione.istantanea, edizione.stato = composto.istantanea(), regole.FIRMATA
        await sessione.flush()
    return {
        "fogli": [{"foglio": n, **c} for n, c in per_foglio.items()],
        "conteggi": {e: sum(c[e] for c in per_foglio.values()) for e in ESITI},
        "righe": righe, "sedi_da_indicare": da_indicare,
        "sedi_non_trovate": sorted({x["codice"] for x in da_indicare if x["codice"]}),
        "fogli_ignorati": letto.ignorati, "colonne_ignorate": letto.colonne_ignorate,
    }  # fmt: skip


def _segna_scartata(giro: _Giro, r: Riga, motivo: str) -> None:
    """Ricorda la struttura o il lotto scartato: le righe che ne dipendono si scartano con lo stesso motivo."""
    if motivo.startswith("ripetuta:"):  # c'è già la prima
        return
    sede_id = giro.sedi.per_codice.get(str(r.celle.get("sede_id") or "").strip().upper())
    if r.foglio.tabella == "pi_strutture" and r.celle.get("denominazione"):
        nome = _k(r.celle["denominazione"])
        if motivo.startswith(SEDE_DA_INDICARE) or not any(n == nome and s == sede_id for _, s, n in giro.strutture):
            giro.strutture_scartate.setdefault(nome, []).append((sede_id, motivo))
    elif r.foglio.tabella == "pi_lotti" and r.celle.get("nome") and r.celle.get("struttura_id"):
        try:
            struttura_id = giro.struttura(r.celle["struttura_id"], sede_id)
        except _Scartata:
            return  # l'intervento si ferma già sulla struttura
        giro.lotti_scartati.setdefault((struttura_id, _k(r.celle["nome"])), f"{motivo} (lotto «{r.celle['nome']}»)")
