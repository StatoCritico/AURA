"""L'interprete: esegue un programma un passo alla volta. Tutto lo stato sta in due dizionari JSON, quindi fermarsi, chiudere il browser e
riprendere il giorno dopo è la stessa cosa:

- `vista`: ciò che vede l'utente (stato, eventi, richiesta, errore, attesa);
- `interno`: la pila delle procedure (contatore, variabili, cicli), i sorgenti usati, le conferme date, l'operazione in corso.

Il mondo esterno è il Ponte: catalogo, chiamata di un'operazione, salvataggio, file, procedure. Una scrittura si salva «in corso» prima di
partire: se il processo cade, alla ripresa si chiede all'utente se ripeterla. Le conferme delle operazioni di classe `conferma` le decide
questo modulo, non la macro: valgono per la richiesta mostrata, identica, e una volta sola."""

from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
import uuid
from datetime import datetime
from typing import Any, Protocol

from common.macro import sicurezza as S
from common.macro.catalogo import Catalogo, Operazione
from common.macro.compila import Passo, Programma, programma
from common.macro.errori import ErroreEsecuzione, ErroreFatale, ErroreRisposta, ErroreSintassi, forse
from common.macro.espressioni import Valutatore, campo, e_vero, in_data, in_numero, in_testo, tipo_di, uguali
from common.macro.limiti import (
    MAX_CARATTERI_EVENTI,
    MAX_CONFERME,
    MAX_EVENTI,
    MAX_GIRI,
    MAX_ISTRUZIONI,
    MAX_MEMORIA,
    MAX_OPZIONI,
    MAX_PILA,
    MAX_RIGHE_TABELLA,
    MAX_TESTO_CON_FORMATO,
    MIN_ELENCO,
    SECONDI_AVANZA,
    misura,
    regex,
)

PRONTA, IN_CORSO, IN_ATTESA, DA_VERIFICARE, CONCLUSA, ERRORE, ANNULLATA = ("pronta", "in_corso", "in_attesa", "da_verificare", "conclusa", "errore",
                                                                           "annullata")  # fmt: skip
FINITE = (CONCLUSA, ANNULLATA)
NIENTE = object()  # nessuna risposta mandata


class Risultato:
    """Esito di un'operazione: [dati] è il JSON della risposta oppure un file {file, nome, dimensione, mime}."""

    def __init__(self, stato: int, dati: Any = None):
        self.stato, self.dati = stato, dati


class Ponte(Protocol):
    catalogo: Catalogo

    def esegui(self, op: Operazione, richiesta: dict[str, Any]) -> Risultato: ...
    def salva(self) -> None: ...
    def procedura(self, codice: str) -> str: ...  # sorgente; ErroreEsecuzione se non c'è o non si può usare
    def file(self, chiave: str) -> dict[str, Any] | None: ...  # {file, nome, dimensione, mime} se è di questa esecuzione
    def adesso(self) -> datetime: ...


def nuova(sorgente: str, valori: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """(vista, interno) di un'esecuzione pronta."""
    p = programma(sorgente).procedura
    vista = {"stato": PRONTA, "eventi": [], "richiesta": None, "errore": None, "attesa": None}
    interno = {"pila": [], "sorgenti": {}, "autorizzate": [], "sospesa": None, "in_corso": None, "attesa": None, "eseguite": 0, "n": 0,
               "caratteri": 0, "riprovabile": False, "conteggi": {}}
    q = _quadro(p, sorgente, interno, valori)
    q["ricevuti"] = dict(valori or {})  # anche senza `parametri`: proposte per le domande con lo stesso nome, mai variabili già pronte
    interno["pila"].append(q)
    return vista, interno


def _quadro(p, sorgente: str, interno: dict, valori: dict[str, Any] | None) -> dict[str, Any]:
    misura(valori or {})
    interno["sorgenti"][p.codice] = sorgente
    ricevuti = {k: v for k, v in (valori or {}).items() if k in p.parametri}
    return {"codice": p.codice, "pc": 0, "var": {k: ricevuti.get(k) for k in p.parametri}, "ricevuti": ricevuti, "cicli": {}, "prove": [],
            "pesi": {}}  # misura di ogni variabile e di ogni ciclo («#id»): i valori non cambiano mai sul posto, si misurano una volta


def messaggio_errore(stato: int, dati: Any) -> str:
    """Il messaggio dell'API (`detail`: un testo, l'elenco di pydantic o un oggetto) in una riga per l'utente."""
    d = dati.get("detail", dati) if isinstance(dati, dict) else dati
    if isinstance(d, dict):
        d = d.get("messaggio") or d.get("errori") or d
    if isinstance(d, list):
        righe = []
        for x in d[:10]:
            if isinstance(x, dict):
                dove = ".".join(str(y) for y in x["loc"]) if isinstance(x.get("loc"), list) else x.get("campo")
                testo = x.get("msg") or x.get("messaggio") or in_testo(x)
                righe.append(f"{dove}: {testo}" if dove else str(testo))
            else:
                righe.append(in_testo(x))
        d = "; ".join(righe)
    testo = in_testo(d)[:1000] if d else ""
    return testo or f"L'operazione non è riuscita (codice {stato})"


class Interprete:
    def __init__(self, vista: dict[str, Any], interno: dict[str, Any], ponte: Ponte, orologio=time.time, dormi=time.sleep):
        self.v, self.s, self.p = vista, interno, ponte
        self.orologio, self.dormi = orologio, dormi

    # ----------------------------------------------------------------------- ciclo principale

    def avanza(self, risposta: Any = NIENTE, richiesta_id: str | None = None, secondi: float = SECONDI_AVANZA) -> None:
        """Va avanti fino a una pausa, alla fine o a [secondi]. Con [risposta] prima risponde alla richiesta aperta."""
        stato = self.v["stato"]
        if stato in FINITE:
            if risposta is not NIENTE:
                raise ErroreRisposta("L'esecuzione è finita", 409)
            return
        if risposta is not NIENTE:
            self._rispondi(risposta, richiesta_id)
        elif stato in (IN_ATTESA, DA_VERIFICARE, ERRORE):
            return
        if self.v["stato"] in FINITE or self.v["stato"] == ERRORE:  # annullata, o l'operazione appena confermata non è riuscita
            return
        self.v.update(stato=IN_CORSO, richiesta=None, errore=None, attesa=None)
        limite = time.monotonic() + secondi
        while self.v["stato"] == IN_CORSO:
            if time.monotonic() > limite:
                return
            try:
                self._sicuro(self._passo, limite)
            except _Rimanda:
                return

    def _sicuro(self, f, *a) -> None:
        """Esegue un pezzo: gli errori vanno al `se errore` più vicino o fermano la macro (con le variabili di prima: si può riprovare)."""
        try:
            f(*a)
        except ErroreFatale as e:
            self._fallita(e, riprovabile=False)
        except ErroreEsecuzione as e:
            if not self._raccogli(e):
                self._fallita(e, riprovabile=True)
        except ErroreSintassi as e:
            self._fallita(ErroreFatale(f"La procedura non è scritta bene: {e}"), riprovabile=False)

    def _raccogli(self, e: ErroreEsecuzione) -> bool:
        if not any(q["prove"] for q in self.s["pila"]):
            return False
        while not self.quadro["prove"]:
            self.s["pila"].pop()
        q = self.quadro
        q["pc"] = q["prove"].pop()
        q["var"]["errore"] = {"messaggio": e.messaggio, "stato": e.stato}
        q["pesi"]["errore"] = len(e.messaggio) + 50
        self.s.update(attesa=None, autorizzate=[])
        return True

    def _fallita(self, e: ErroreEsecuzione, riprovabile: bool) -> None:
        dove = ""
        try:
            passi = self.programma().passi
            q = self.quadro
            if q["pc"] < len(passi):
                dove = f" (riga {passi[q['pc']].riga}" + (f" di {q['codice']})" if len(self.s["pila"]) > 1 else ")")
        except ErroreSintassi:  # pragma: no cover
            pass
        self.s.update(attesa=None, sospesa=None, riprovabile=riprovabile)
        self.v.update(stato=ERRORE, errore=e.messaggio + ("" if "(riga " in e.messaggio else dove), richiesta=None, attesa=None)

    @property
    def quadro(self) -> dict[str, Any]:
        return self.s["pila"][-1]

    def programma(self) -> Programma:
        return programma(self.s["sorgenti"][self.quadro["codice"]])

    def valutatore(self, aggiunte: dict[str, Any] | None = None) -> Valutatore:
        var = self.quadro["var"]
        return Valutatore({**var, **aggiunte} if aggiunte else var, self.p.adesso)

    def avanzamento(self) -> tuple[int, int]:
        """(istruzione, istruzioni) della procedura avviata dall'utente."""
        q = self.s["pila"][0]
        totale = len(programma(self.s["sorgenti"][q["codice"]]).passi)
        return min(q["pc"], totale), totale

    def _passo(self, limite: float) -> None:
        q = self.quadro
        passi = self.programma().passi
        self.s["eseguite"] += 1
        if self.s["eseguite"] > MAX_ISTRUZIONI:
            raise ErroreFatale(f"Troppe istruzioni (al massimo {MAX_ISTRUZIONI}): dividi il lavoro in più esecuzioni")
        if q["pc"] >= len(passi):
            self._ritorna(None)
            return
        p = passi[q["pc"]]
        getattr(self, "_" + p.op)(p, limite) if p.op == "attendi" else getattr(self, "_" + p.op)(p)

    def _dopo(self) -> None:
        self.quadro["pc"] += 1

    def _pesa(self, chiave: str, valore: Any, peso: int | None = None) -> None:
        """Annota quanto occupa una variabile o un ciclo; ErroreFatale se tutte insieme sono troppe."""
        pesi = self.quadro["pesi"]
        altre = sum(sum(q["pesi"].values()) for q in self.s["pila"]) - pesi.get(chiave, 0)
        resto = max(0, MAX_MEMORIA - altre)
        if peso is None or peso > resto:
            peso = misura(valore, resto)
        pesi[chiave] = peso

    def _metti(self, nome: str | None, valore: Any, peso: int | None = None) -> None:
        if nome is not None:
            self._pesa(nome, valore, peso)
            self.quadro["var"][nome] = valore

    # ----------------------------------------------------------------------- eventi

    def evento(self, tipo: str, **dati: Any) -> None:
        self.s["n"] += 1
        e = {"n": self.s["n"], "tipo": tipo, **dati}
        self.s["caratteri"] += misura(dati)
        if tipo not in ("risposta", "fine") and (self.s["n"] > MAX_EVENTI or self.s["caratteri"] > MAX_CARATTERI_EVENTI):
            raise ErroreFatale("Troppi messaggi e tabelle in una sola esecuzione")
        self.v["eventi"].append(e)

    # ----------------------------------------------------------------------- struttura

    def _salta(self, p: Passo) -> None:
        self.quadro["pc"] = p.a["a"]

    def _salta_se_non(self, p: Passo) -> None:
        if e_vero(self.valutatore().valuta(p.a["condizione"])):
            self._dopo()
        else:
            self._salta(p)

    def _per_inizia(self, p: Passo) -> None:
        lista = self._lista(self.valutatore().valuta(p.a["lista"]), "per ogni")
        if len(lista) > MAX_GIRI:
            raise ErroreFatale(f"Il ciclo ha {len(lista)} voci: al massimo {MAX_GIRI}. Restringi l'elenco con un filtro")
        q = self.quadro
        self._pesa("#" + p.a["id"], lista)
        q["cicli"][p.a["id"]] = {"lista": lista, "i": 0}
        self._dopo()

    def _per_passo(self, p: Passo) -> None:
        q = self.quadro
        c = q["cicli"][p.a["id"]]
        if c["i"] >= len(c["lista"]):
            del q["cicli"][p.a["id"]]
            q["pesi"].pop("#" + p.a["id"], None)
            self.s["autorizzate"] = []  # una conferma non sopravvive al suo ciclo
            self._salta(p)
            return
        self._metti(p.a["nome"], c["lista"][c["i"]])
        c["i"] += 1
        self._dopo()

    def _mentre_inizia(self, p: Passo) -> None:
        self.quadro["cicli"][p.a["id"]] = {"giri": 0}
        self._dopo()

    def _mentre_giro(self, p: Passo) -> None:
        c = self.quadro["cicli"][p.a["id"]]
        c["giri"] += 1
        if c["giri"] > MAX_GIRI:
            raise ErroreFatale(f"Il ciclo «mentre» non finisce: più di {MAX_GIRI} giri")
        self._dopo()

    def _prova_inizia(self, p: Passo) -> None:
        self.quadro["prove"].append(p.a["a"])
        self._dopo()

    def _prova_fine(self, p: Passo) -> None:
        self.quadro["prove"].pop()
        self._dopo()

    def _chiama(self, p: Passo) -> None:
        if len(self.s["pila"]) >= MAX_PILA:
            raise ErroreFatale(f"Troppe procedure che si chiamano una con l'altra (al massimo {MAX_PILA})")
        valori = self.valutatore().valuta(p.a["con"]) if p.a["con"] else {}
        codice = p.a["procedura"]
        sorgente = self.s["sorgenti"].get(codice) or self.p.procedura(codice)
        nuovo = _quadro(programma(sorgente).procedura, sorgente, self.s, valori)
        self.s["pila"].append(nuovo)

    def _ritorna(self, valore: Any) -> None:
        if len(self.s["pila"]) == 1:
            self._finita(CONCLUSA, "")
            return
        chiamata = self.s["pila"].pop()
        try:
            self._metti(self.programma().passi[self.quadro["pc"]].a["come"], valore)
        except ErroreEsecuzione:
            self.s["pila"].append(chiamata)
            raise
        self._dopo()

    def _restituisci(self, p: Passo) -> None:
        self._ritorna(self.valutatore().valuta(p.a["valore"]))

    def _finita(self, stato: str, testo: str) -> None:
        self.evento("fine", testo=testo or ("Procedura annullata." if stato == ANNULLATA else "Procedura conclusa."))
        self.s.update(autorizzate=[], sospesa=None, attesa=None)
        self.v.update(stato=stato, richiesta=None, errore=None, attesa=None)

    def annulla(self) -> None:
        if self.v["stato"] not in FINITE:
            self._finita(ANNULLATA, "")

    def _termina(self, p: Passo) -> None:
        self._finita(CONCLUSA, self.valutatore().testo(p.a["testo"]) if p.a["testo"] else "")

    def _fallisci(self, p: Passo) -> None:
        raise ErroreFatale(self.valutatore().testo(p.a["testo"]) or "La procedura si è fermata")

    # ----------------------------------------------------------------------- istruzioni semplici

    def _apri(self, p: Passo) -> None:
        self.evento("apri", pagina=p.a["pagina"])
        self._dopo()

    def _mostra(self, p: Passo) -> None:
        self.evento("messaggio", testo=self.valutatore().testo(p.a["testo"])[:20_000])
        self._dopo()

    def _avviso(self, p: Passo) -> None:
        self.evento("avviso", testo=self.valutatore().testo(p.a["testo"])[:20_000])
        self._dopo()

    def _imposta(self, p: Passo) -> None:
        e, q, peso = p.a["valore"], self.quadro, None
        valore = self.valutatore().valuta(e)
        if isinstance(valore, list) and e[:2] == ("bin", "+") and e[2][0] == "nome" and e[2][1] in q["pesi"]:
            peso = q["pesi"][e[2][1]] + misura(valore[len(q["var"][e[2][1]]):])  # elenco + [voce]: si misura solo l'aggiunta
        self._metti(p.a["nome"], valore, peso)
        self._dopo()

    def _lista(self, v: Any, dove: str) -> list:
        if v is None:
            return []
        if isinstance(v, list):
            return v
        dentro = [k for k, x in v.items() if isinstance(x, list)] if isinstance(v, dict) else []
        aiuto = f": forse volevi il suo campo «{dentro[0]}»" if dentro else ""
        raise ErroreEsecuzione(f"«{dove}» vuole un elenco, non {tipo_di(v)}{aiuto}")

    def _tabella(self, p: Passo) -> None:
        va = self.valutatore()
        lista = self._lista(va.valuta(p.a["lista"]), "tabella")
        colonne = [{"titolo": t, "campo": c[1] if c[0] == "lit" else f"c{n}"} for n, (t, c) in enumerate(p.a["colonne"])]
        righe = []
        for voce in lista[:MAX_RIGHE_TABELLA]:
            con_voce = self.valutatore({"voce": voce})
            righe.append({k["campo"]: _cella(campo(voce, c[1])) if c[0] == "lit" else con_voce.testo(c)
                          for k, (_, c) in zip(colonne, p.a["colonne"], strict=True)})  # fmt: skip
        self.evento("tabella", titolo=va.testo(p.a["titolo"]) if p.a["titolo"] else "", colonne=colonne, righe=righe)
        if len(lista) > MAX_RIGHE_TABELLA:
            self.evento("avviso", testo=f"La tabella mostra le prime {MAX_RIGHE_TABELLA} righe su {len(lista)}.")
        self._dopo()

    def _scarica(self, p: Passo) -> None:
        va = self.valutatore()
        v = va.valuta(p.a["file"])
        nome = va.testo(p.a["nome"]).strip() if p.a["nome"] else ""
        for f in v if isinstance(v, list) else [v]:
            vero = self.p.file(f.get("file")) if isinstance(f, dict) and isinstance(f.get("file"), str) else None
            if vero is None:
                raise ErroreEsecuzione(f"«scarica» vuole un file ottenuto con «esegui» o «carica», non {tipo_di(f)}")
            self.evento("file", file=vero["file"], nome=_nome_file(nome, vero["nome"]), dimensione=vero["dimensione"])
        self._dopo()

    # ----------------------------------------------------------------------- pause

    def _chiede(self, tipo: str, sospesa: dict[str, Any], **campi: Any) -> None:
        self.s["sospesa"] = sospesa
        self.v.update(stato=IN_ATTESA, richiesta={"id": uuid.uuid4().hex[:12], "tipo": tipo, **campi})

    def _aiuto(self, p: Passo) -> str | None:
        return self.valutatore().testo(p.a["aiuto"]) if p.a.get("aiuto") else None

    def fallita(self, messaggio: str) -> None:
        """Ferma la macro per un errore che non viene dalle sue istruzioni."""
        self._fallita(ErroreEsecuzione(messaggio), riprovabile=True)

    def _predefinito(self, p: Passo) -> Any:
        """Il valore passato da chi ha avviato la procedura, o quello di `predefinito`."""
        ricevuti = self.quadro["ricevuti"]
        if ricevuti.get(p.a["nome"]) is not None:
            return ricevuti[p.a["nome"]]
        return self.valutatore().valuta(p.a["predefinito"]) if p.a.get("predefinito") else None

    def _chiedi(self, p: Passo) -> None:
        va = self.valutatore()
        tipo = p.a["tipo"]
        limiti = {k: va.valuta(p.a[k]) for k in ("minimo", "massimo") if p.a.get(k) is not None}
        predefinito = self._predefinito(p)
        if predefinito is not None:
            try:  # nel tipo giusto; un valore che non va si lascia perdere
                predefinito = _valore(tipo, predefinito, {}, None)
            except ErroreRisposta:
                predefinito = None
        campi: dict[str, Any] = {"nome": p.a["nome"], "etichetta": va.testo(p.a["etichetta"]), "aiuto": self._aiuto(p),
                                 "obbligatorio": bool(p.a.get("obbligatorio")), "predefinito": predefinito, **limiti}  # fmt: skip
        if p.a.get("formato"):
            campi["formato"] = p.a["formato"]
        self._chiede(tipo, {"tipo": "chiedi"}, **campi)

    def _scegli(self, p: Passo) -> None:
        va = self.valutatore()
        lista = self._lista(va.valuta(p.a["da"]), "scegli")
        titolo = va.testo(p.a["titolo"])
        if len(lista) > MAX_OPZIONI:
            raise ErroreEsecuzione(f"«{titolo}»: {len(lista)} voci fra cui scegliere, al massimo {MAX_OPZIONI}. Restringi l'elenco con un filtro")
        multiplo = bool(p.a.get("multiplo"))
        valori = [campo(x, p.a["valore"]) if p.a.get("valore") else x for x in lista]
        if not lista:
            if p.a.get("obbligatorio"):
                raise ErroreEsecuzione(f"«{titolo}»: non c'è niente fra cui scegliere")
            self.evento("messaggio", testo=f"{titolo}: non c'è niente fra cui scegliere.")
            self._metti(p.a["nome"], [] if multiplo else None)
            self._dopo()
            return
        opzioni = []
        for n, x in enumerate(lista):
            nome = self.valutatore({"voce": x}).testo(p.a["etichetta"]) if p.a.get("etichetta") else _nome_voce(x)
            opzioni.append({"valore": n, "etichetta": nome[:300]})
        predefinito = self._predefinito(p)
        if predefinito is not None:
            cercati = predefinito if isinstance(predefinito, list) and multiplo else [predefinito]
            trovati = [n for n, v in enumerate(valori) if any(uguali(v, c) for c in cercati)]
            if not trovati and self.quadro["ricevuti"].get(p.a["nome"]) is not None:
                trovati = _per_nome(cercati, [o["etichetta"] for o in opzioni])
            predefinito = trovati if multiplo else trovati[0] if trovati else None
        misura(valori)
        self._chiede("scelta", {"tipo": "scegli", "valori": valori}, nome=p.a["nome"], etichetta=titolo, aiuto=self._aiuto(p),
                     obbligatorio=bool(p.a.get("obbligatorio")), predefinito=predefinito, opzioni=opzioni, multiplo=multiplo)  # fmt: skip

    def _carica(self, p: Passo) -> None:
        self._chiede("file", {"tipo": "carica"}, nome=p.a["nome"], etichetta=self.valutatore().testo(p.a["etichetta"]), aiuto=self._aiuto(p),
                     obbligatorio=bool(p.a.get("obbligatorio")), predefinito=None, tipi=p.a["tipi"], multiplo=bool(p.a.get("multiplo")))  # fmt: skip

    def _conferma(self, p: Passo) -> None:
        self._chiede("conferma", {"tipo": "conferma"}, nome=p.a["come"], etichetta="Conferma", testo=self.valutatore().testo(p.a["testo"]),
                     pericolo=False, dettagli=[], obbligatorio=True)  # fmt: skip

    def _istruzione(self, p: Passo) -> None:
        self._chiede("istruzione", {"tipo": "istruzione"}, nome=None, etichetta="Da fare a mano", testo=self.valutatore().testo(p.a["testo"]),
                     obbligatorio=True)  # fmt: skip

    # ----------------------------------------------------------------------- risposte

    def _rispondi(self, risposta: Any, richiesta_id: str | None) -> None:
        stato = self.v["stato"]
        if stato == DA_VERIFICARE:
            self._verificata(risposta, richiesta_id)
            return
        if stato == ERRORE:
            if risposta != "riprova":
                raise ErroreRisposta("L'esecuzione si è fermata per un errore: si può solo riprovare", 409)
            if not self.s["riprovabile"]:
                raise ErroreRisposta("Questo errore non si risolve riprovando: ricomincia da capo", 409)
            self.v["stato"] = IN_CORSO
            return
        richiesta = self.v["richiesta"]
        if stato != IN_ATTESA or not richiesta:
            raise ErroreRisposta("Non c'è nessuna domanda aperta", 409)
        if richiesta_id != richiesta["id"]:
            raise ErroreRisposta("Questa risposta riguarda una domanda già chiusa: aggiorna la pagina", 409)
        sospesa = self.s["sospesa"]
        p = self.programma().passi[self.quadro["pc"]]
        tipo = sospesa["tipo"]
        if tipo in ("conferma", "operazione", "istruzione") and not isinstance(risposta, bool):
            raise ErroreRisposta("La risposta deve essere vero o falso")
        testo = "Fatto" if tipo == "istruzione" else "Sì" if risposta is True else "No"
        if tipo == "operazione":
            self._confermata(p, sospesa, richiesta, risposta)
            return
        if tipo == "istruzione":
            if not risposta:
                raise ErroreRisposta("Per fermarsi si usa «Annulla»")
            valore: Any = NIENTE
        elif tipo == "conferma":
            valore = risposta if p.a["come"] else NIENTE
            if not risposta and not p.a["come"]:
                self.evento("risposta", etichetta=richiesta["testo"][:300], testo="Annulla")
                self._finita(ANNULLATA, "")
                return
        elif tipo == "chiedi":
            valore = self._risposta_dato(p, richiesta, risposta)
            testo = _leggibile(p.a["tipo"], valore)
        elif tipo == "scegli":
            valore, testo = self._risposta_scelta(richiesta, sospesa["valori"], risposta)
        else:
            valore, testo = self._risposta_file(richiesta, risposta)
        if valore is not NIENTE:
            try:
                self._metti(p.a.get("nome") or p.a.get("come"), valore)
            except ErroreEsecuzione as e:
                raise ErroreRisposta(e.messaggio) from None
        self.evento("risposta", etichetta=(richiesta.get("testo") or richiesta["etichetta"])[:300], testo=testo[:1000])
        self.s["sospesa"] = None
        self._dopo()

    def _risposta_dato(self, p: Passo, richiesta: dict, risposta: Any) -> Any:
        if risposta is None or (isinstance(risposta, str) and not risposta.strip()):
            if richiesta["obbligatorio"]:
                raise ErroreRisposta(f"«{richiesta['etichetta']}» è obbligatorio")
            return None
        return _valore(p.a["tipo"], risposta, richiesta, richiesta.get("formato"))

    @staticmethod
    def _risposta_scelta(richiesta: dict, valori: list, risposta: Any) -> tuple[Any, str]:
        multiplo = richiesta["multiplo"]
        scelti = [] if risposta is None else risposta if isinstance(risposta, list) else [risposta]
        if any(isinstance(n, bool) or not isinstance(n, int) or not 0 <= n < len(valori) for n in scelti) or (not multiplo and len(scelti) > 1):
            raise ErroreRisposta("Scelta non valida")
        scelti = list(dict.fromkeys(scelti))
        if not scelti and richiesta["obbligatorio"]:
            raise ErroreRisposta(f"«{richiesta['etichetta']}»: scegli almeno una voce")
        nomi = ", ".join(richiesta["opzioni"][n]["etichetta"] for n in scelti) or "Nessuna scelta"
        return ([valori[n] for n in scelti] if multiplo else valori[scelti[0]] if scelti else None), nomi

    def _risposta_file(self, richiesta: dict, risposta: Any) -> tuple[Any, str]:
        chiavi = [] if risposta is None else risposta if isinstance(risposta, list) else [risposta]
        if len(chiavi) > 1 and not richiesta["multiplo"]:
            raise ErroreRisposta("Si può caricare un solo file")
        if not chiavi and richiesta["obbligatorio"]:
            raise ErroreRisposta(f"«{richiesta['etichetta']}»: manca il file")
        file = [self.p.file(k) if isinstance(k, str) else None for k in chiavi]
        for f in file:
            if f is None:
                raise ErroreRisposta("File non trovato: caricalo di nuovo")
            controlla_tipo(f["nome"], richiesta["tipi"])
        return (file if richiesta["multiplo"] else file[0] if file else None), ", ".join(f["nome"] for f in file) or "Nessun file"

    # ----------------------------------------------------------------------- operazioni

    def _richiesta(self, p: Passo, va: Valutatore) -> dict[str, Any]:
        """La chiamata con i valori veri: {operazione, percorso, parametri, corpo, modulo, file}."""
        r: dict[str, Any] = {"operazione": p.a["operazione"]}
        for nome in ("percorso", "parametri", "corpo", "modulo", "file"):
            r[nome] = va.valuta(p.a[nome]) if nome in p.a else None
        r["file"] = {k: x for k, v in (r["file"] or {}).items() if (x := self._file_da_mandare(k, v))}
        return r

    def _file_da_mandare(self, nome: str, v: Any) -> list[str]:
        chiavi = []
        for f in v if isinstance(v, list) else [] if v is None else [v]:
            chiave = f.get("file") if isinstance(f, dict) else None
            if not isinstance(chiave, str) or self.p.file(chiave) is None:
                raise ErroreEsecuzione(f"file {{{nome}: …}}: serve un file di «carica» o di «esegui», non {tipo_di(f)}")
            chiavi.append(chiave)
        return chiavi

    def _operazione(self, r: dict[str, Any]) -> tuple[Operazione, str]:
        """L'operazione del catalogo e la classe della richiesta; ErroreFatale se una macro non la può fare."""
        nome = r["operazione"]
        op = self.p.catalogo.get(nome)
        if op is None:
            raise ErroreFatale(f"L'operazione «{nome}» non esiste o non si può usare in una macro.{forse(nome, self.p.catalogo.operazioni)}")
        if op.classe not in (S.LIBERA, S.CONFERMA) or S.a_mano_se(nome, r["percorso"]):
            raise ErroreFatale(f"«{op.leggibile()}» si fa solo a mano: la macro può portare alla pagina con «apri» e fermarsi con «istruzione»")
        for gruppo in ("percorso", "parametri", "corpo", "modulo"):
            if (campo_ := S.dichiarazioni_in(r[gruppo], nome)) is not None:
                raise ErroreFatale(f"«{campo_}» è una dichiarazione della persona: si spunta nella pagina, non con una macro")
            if (segreto := S.credenziali_in(r[gruppo])) is not None:
                raise ErroreFatale(f"Il campo «{segreto}» non può passare da una macro: password, chiavi e codici si scrivono solo nella pagina")
        if op.classe == S.LIBERA and S.solo_prova(nome, r["modulo"]):
            return op, S.LIBERA
        return op, S.classe_della_richiesta(op.classe, r["parametri"], r["corpo"], r["modulo"], nome=nome)

    def _esegui(self, p: Passo) -> None:
        r = self._richiesta(p, self.valutatore())
        op, classe = self._operazione(r)
        if classe == S.CONFERMA:
            impronta = _impronta(r)
            if impronta not in self.s["autorizzate"]:
                self._chiedi_conferma(p, op, r)
                return
            self.s["autorizzate"].remove(impronta)
        self._fai(op, r)

    def _chiedi_conferma(self, p: Passo, op: Operazione, r: dict[str, Any]) -> None:
        altre = self._seguenti(p)
        if altre:
            tutte = [r, *altre]
            testo = f"{_nome(op, r, True)}: {len(tutte)} operazioni."
            dettagli = [_in_breve(x) for x in tutte]
        else:
            testo = f"{_nome(op, r, True)}."
            dettagli = _dettagli(r)
        misura(r)
        self._chiede("conferma", {"tipo": "operazione", "richiesta": r, "altre": [_impronta(x) for x in altre]}, nome=None, etichetta="Conferma",
                     testo=testo + (" L'eliminazione può essere definitiva." if op.metodo == "DELETE" else ""), pericolo=True, dettagli=dettagli,
                     obbligatorio=True)  # fmt: skip

    def _seguenti(self, p: Passo) -> list[dict[str, Any]]:
        """Le stesse operazioni per le voci che restano del ciclo, se si conoscono già: si confermano insieme."""
        if not (insieme := p.a.get("insieme")):
            return []
        c = self.quadro["cicli"][insieme["ciclo"]]
        uscita = []
        for voce in c["lista"][c["i"]:]:
            if len(uscita) + 1 >= MAX_CONFERME:
                break
            va = self.valutatore({insieme["nome"]: voce})
            try:
                if all(e_vero(va.valuta(cond)) == atteso for cond, atteso in insieme["condizioni"]):
                    r = self._richiesta(p, va)
                    op, classe = self._operazione(r)
                    if classe == S.CONFERMA and _controllo_percorso(op, r) is None:
                        uscita.append(r)
            except ErroreEsecuzione:
                continue  # si vedrà al suo giro
        return uscita

    def _confermata(self, p: Passo, sospesa: dict, richiesta: dict, risposta: bool) -> None:
        self.evento("risposta", etichetta=richiesta["testo"][:300], testo="Confermato" if risposta else "Annulla")
        if not risposta:
            self._finita(ANNULLATA, "")
            return
        self.s["sospesa"] = None
        self.s["autorizzate"] = list(sospesa["altre"])
        self.v.update(stato=IN_CORSO, richiesta=None)
        # si esegue la richiesta mostrata, non una ricalcolata
        self._sicuro(lambda: self._fai(self._operazione(sospesa["richiesta"])[0], sospesa["richiesta"]))

    def _fai(self, op: Operazione, r: dict[str, Any]) -> None:
        if (problema := _controllo_percorso(op, r)) is not None:
            raise ErroreEsecuzione(problema)
        scrive = op.metodo != "GET"
        if scrive:
            self.s["in_corso"] = r
            self.p.salva()
        esito = self.p.esegui(op, r)
        self.s["in_corso"] = None
        riuscita = esito.stato < 400
        errore = "" if riuscita else messaggio_errore(esito.stato, esito.dati)
        self._annota(op, r, errore)
        try:
            if not riuscita:
                raise ErroreEsecuzione(errore, esito.stato)
            come = self.programma().passi[self.quadro["pc"]].a["come"]
            self._metti(come, S.senza_credenziali(esito.dati))
            if not scrive:
                self._elenco_a_meta(op, r, come, esito.dati)
        except ErroreEsecuzione as e:
            if riuscita and scrive:  # il dato è già scritto: riprovare lo scriverebbe due volte
                raise ErroreFatale(f"{op.leggibile()}: fatto, ma la risposta è troppo grande. {e.messaggio}") from None
            raise
        self._dopo()
        if scrive:
            self.p.salva()

    def _elenco_a_meta(self, op: Operazione, r: dict[str, Any], come: str | None, dati: Any) -> None:
        """Una lettura a pagine che non ci sta tutta: se la macro non guarda il totale lo dice il motore, o un «non manca niente» sarebbe falso."""
        if not isinstance(dati, dict) or come is None:
            return
        totale = dati.get("totale")
        lette = max((len(v) for v in dati.values() if isinstance(v, list)), default=0)
        if isinstance(totale, bool) or not isinstance(totale, int) or not MIN_ELENCO <= lette < totale:
            return
        if re.search(rf"\b{re.escape(come)}\.(totale|pagina|pagine)\b", self.s["sorgenti"][self.quadro["codice"]]):
            return
        testo = f"{_nome(op, r)}: sono {totale}, ne leggo solo {lette}. Quello che segue non le guarda tutte."
        if not any(e["tipo"] == "avviso" and e.get("testo") == testo for e in self.v["eventi"]):
            self.evento("avviso", testo=testo)

    def _annota(self, op: Operazione, r: dict[str, Any], errore: str) -> None:
        """L'operazione fra gli eventi. In un ciclo lungo, dopo le prime 20 uguali solo una ogni 100."""
        chiave = op.nome + (" errore" if errore else "")
        volte = self.s["conteggi"][chiave] = self.s["conteggi"].get(chiave, 0) + 1
        if volte <= 20 or volte % 100 == 0:
            testo = _nome(op, r) + (f" ({volte} volte)" if volte > 20 else "") + (f": {errore}" if errore else "")
            self.evento("operazione", testo=testo, esito="errore" if errore else "ok", metodo=op.metodo, operazione=op.nome)

    def _attendi(self, p: Passo, limite: float) -> None:
        va = self.valutatore()
        a = self.s["attesa"]
        if a is None:
            ogni = min(60, max(2, in_numero(va.valuta(p.a["ogni"])))) if p.a.get("ogni") else 5
            massimo = min(14_400, max(5, in_numero(va.valuta(p.a["massimo"])))) if p.a.get("massimo") else 600
            a = self.s["attesa"] = {"scade": self.orologio() + massimo, "ogni": ogni, "prossima": 0}
        manca = a["prossima"] - self.orologio()
        if manca > 0:
            if manca > 1 or time.monotonic() + manca > limite:  # non si tiene occupato il server: il browser richiama fra poco
                self.v["attesa"] = max(1, round(manca))
                raise _Rimanda
            self.dormi(manca)
        r = self._richiesta(p, va)
        op, classe = self._operazione(r)
        if op.metodo != "GET" or classe != S.LIBERA:
            raise ErroreFatale("«attendi» ripete solo una lettura: questa operazione scrive")
        if (problema := _controllo_percorso(op, r)) is not None:
            raise ErroreEsecuzione(problema)
        esito = self.p.esegui(op, r)
        if esito.stato >= 400:
            raise ErroreEsecuzione(messaggio_errore(esito.stato, esito.dati), esito.stato)
        self._metti(p.a["come"], S.senza_credenziali(esito.dati))
        if e_vero(self.valutatore().valuta(p.a["finche"])):
            self.s["attesa"] = None
            self._annota(op, r, "")
            self._dopo()
        elif self.orologio() >= a["scade"]:
            raise ErroreEsecuzione(f"{op.leggibile()}: il tempo di attesa è finito e il lavoro non è ancora concluso")
        else:
            a["prossima"] = self.orologio() + a["ogni"]

    # ----------------------------------------------------------------------- interruzioni

    def interrotta(self) -> None:
        """Il processo è caduto mentre una scrittura era in corso: non si sa se è stata fatta."""
        r = self.s["in_corso"]
        if r is None:
            return
        op = self.p.catalogo.get(r["operazione"])
        nome = _nome(op, r) if op else r["operazione"]
        self.v.update(stato=DA_VERIFICARE, attesa=None, richiesta={
            "id": uuid.uuid4().hex[:12], "tipo": "verifica", "nome": None, "etichetta": "Da verificare", "obbligatorio": True,
            "testo": f"L'esecuzione si è interrotta durante «{nome}»: controlla nella pagina se è stata fatta, poi scegli Ripeti o Salta.",
            "dettagli": _dettagli(r)})  # fmt: skip

    def _verificata(self, risposta: Any, richiesta_id: str | None) -> None:
        if richiesta_id != self.v["richiesta"]["id"]:  # senza id un'altra finestra ripeterebbe una scrittura diversa da quella mostrata
            raise ErroreRisposta("Questa risposta riguarda una domanda già chiusa: aggiorna la pagina", 409)
        if risposta not in ("ripeti", "salta"):
            raise ErroreRisposta("Scegli «ripeti» o «salta»")
        r = self.s["in_corso"]
        self.evento("risposta", etichetta=self.v["richiesta"]["testo"][:300], testo="Ripeti" if risposta == "ripeti" else "Salta")
        self.v.update(stato=IN_CORSO, richiesta=None)
        if risposta == "salta":
            self.s["in_corso"] = None
            self._metti(self.programma().passi[self.quadro["pc"]].a["come"], None)
            self._dopo()
        else:
            self._sicuro(lambda: self._fai(self._operazione(r)[0], r))


class _Rimanda(Exception):
    """`attendi` deve ancora aspettare: si torna al browser."""


def _nome(op: Operazione, r: dict[str, Any], scrive: bool | None = None) -> str:
    """[scrive] None: si guarda la richiesta (un'operazione libera con `conferma` scrive, senza è un'anteprima)."""
    if scrive is None:
        scrive = S.classe_della_richiesta(op.classe, r["parametri"], r["corpo"], r["modulo"], nome=op.nome) == S.CONFERMA
    return op.leggibile((r["percorso"] or {}).get("tabella") if isinstance(r["percorso"], dict | None) else None, scrive)


def _impronta(r: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(r, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def _controllo_percorso(op: Operazione, r: dict[str, Any]) -> str | None:
    """Perché i segnaposto del percorso non vanno bene; None se vanno."""
    dati = r["percorso"] or {}
    if not isinstance(dati, dict):
        return "«percorso» vuole un oggetto: percorso {id: …}"
    percorso = op.percorso_per(set(dati))
    if percorso is None:
        serve = ", ".join(op.segnaposto()) or "nessuno"
        return f"«{op.nome}»: in «percorso» servono i campi: {serve}"
    for nome, (tipo, valori) in op.segnaposto(percorso).items():
        t = in_testo(dati[nome])
        if dati[nome] in (None, "") or isinstance(dati[nome], list | dict | bool):
            return f"«{op.nome}»: nel percorso manca il valore di «{nome}»"
        if valori is not None and t not in valori:
            return f"«{op.nome}»: «{t[:60]}» non è fra i valori di «{nome}»"
        if tipo == "int" and not re.fullmatch(r"\d{1,18}", t, re.ASCII):
            return f"«{op.nome}»: «{nome}» deve essere un numero intero, non «{t[:60]}»"
        if tipo != "path" and "/" in t:
            return f"«{op.nome}»: «{nome}» non può contenere «/»"
        if len(t) > 500 or any(x in (".", "..") for x in re.split(r"[/\\]", t)) or re.search(r"[\x00-\x1f\x7f]", t):
            return f"«{op.nome}»: valore di «{nome}» non ammesso nel percorso"
    return None


def _dettagli(r: dict[str, Any]) -> list[str]:
    """I dati della richiesta, una riga per campo, per chi deve confermare."""
    righe = []
    for gruppo in ("percorso", "parametri", "corpo", "modulo"):
        dati = r[gruppo]
        if isinstance(dati, dict):
            righe += [f"{k}: {_breve(_senza_personali(v))}" for k, v in _senza_personali(dati).items() if v not in (None, "")]
        elif dati is not None:
            righe.append(_breve(dati))
    righe += [f"{k}: {len(v)} file" for k, v in r["file"].items()]
    return righe[:60] + ([f"… e altri {len(righe) - 60} campi"] if len(righe) > 60 else [])


_PERSONALI = re.compile(r"(codice_fiscale|data_nascita|luogo_nascita|nascita|residenza|cf)")


def _senza_personali(d: Any) -> Any:
    """I dati per la conferma senza codici fiscali e dati di nascita."""
    if isinstance(d, dict):
        return {k: "(non mostrato)" if v not in (None, "") and _PERSONALI.fullmatch(str(k).lower()) else _senza_personali(v) for k, v in d.items()}
    return [_senza_personali(x) for x in d] if isinstance(d, list) else d


def _in_breve(r: dict[str, Any]) -> str:
    return "; ".join(_dettagli(r))[:300]


def _breve(v: Any) -> str:
    if isinstance(v, list) and len(v) > 5 and all(isinstance(x, str | int | float) for x in v):
        return f"{len(v)} valori ({', '.join(in_testo(x)[:40] for x in v[:5])}…)"
    t = in_testo(v)
    return t if len(t) <= 300 else t[:300] + "…"


def _cella(v: Any) -> Any:
    return in_testo(v)[:2000] if isinstance(v, list | dict) else v[:10_000] if isinstance(v, str) else v


def _nome_voce(x: Any) -> str:
    if isinstance(x, dict):
        for k in ("etichetta", "denominazione", "nome", "titolo", "descrizione", "codice", "id"):
            if x.get(k) not in (None, ""):
                return in_testo(x[k])
    return in_testo(x)


def _piatto(t: Any) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", in_testo(t)) if not unicodedata.combining(c)).casefold().strip()


def _per_nome(cercati: list, etichette: list[str]) -> list[int]:
    """Per i valori proposti da chi non conosce gli id (l'assistente): la voce con quell'etichetta, o l'unica che la contiene."""
    piatte = [_piatto(e) for e in etichette]
    uscita = []
    for c in map(_piatto, cercati):
        uguali_ = [n for n, e in enumerate(piatte) if e == c]
        trovate = uguali_ or [n for n, e in enumerate(piatte) if c and c in e]
        if len(trovate) == 1:
            uscita.append(trovate[0])
    return uscita


def _nome_file(scelto: str, vero: str) -> str:
    """Il nome scelto dalla macro, senza cartelle, con l'estensione vera del file."""
    if not scelto:
        return vero
    base = re.sub(r"[\x00-\x1f\\/:*?\"<>|]+", "_", scelto).strip(" .")[:150] or "file"
    estensione = vero.rsplit(".", 1)[-1].lower() if "." in vero else ""
    return base if not estensione or base.lower().endswith("." + estensione) else f"{base}.{estensione}"


def controlla_tipo(nome: str, tipi: list[str]) -> None:
    estensione = nome.rsplit(".", 1)[-1].lower() if "." in nome else ""
    if estensione not in tipi:
        raise ErroreRisposta(f"«{nome}»: servono file di tipo {', '.join(tipi)}")


def _leggibile(tipo: str, v: Any) -> str:
    if v is None:
        return "(vuoto)"
    return in_data(v).strftime("%d/%m/%Y") if tipo == "data" else in_testo(v)


def _valore(tipo: str, v: Any, limiti: dict[str, Any], formato: str | None) -> Any:
    """La risposta nel tipo chiesto; ErroreRisposta se non va bene."""
    minimo, massimo = limiti.get("minimo"), limiti.get("massimo")
    try:
        if tipo == "si_no":
            if not isinstance(v, bool):
                raise ErroreRisposta("La risposta deve essere sì o no")
            return v
        if tipo == "numero":
            n = in_numero(v)
            if minimo is not None and n < in_numero(minimo):
                raise ErroreRisposta(f"Il valore minimo è {in_testo(minimo)}")
            if massimo is not None and n > in_numero(massimo):
                raise ErroreRisposta(f"Il valore massimo è {in_testo(massimo)}")
            return n
        if tipo == "data":
            d = in_data(v)
            if minimo is not None and d < in_data(minimo):
                raise ErroreRisposta(f"La data deve essere dal {in_data(minimo):%d/%m/%Y} in poi")
            if massimo is not None and d > in_data(massimo):
                raise ErroreRisposta(f"La data deve essere entro il {in_data(massimo):%d/%m/%Y}")
            return d.isoformat()
        if not isinstance(v, str | int | float) or isinstance(v, bool):
            raise ErroreRisposta("La risposta deve essere un testo")
        t = in_testo(v).strip()
        if len(t) > (100_000 if tipo == "testo_lungo" else 5_000):
            raise ErroreRisposta("Il testo è troppo lungo")
        if minimo is not None and len(t) < in_numero(minimo):
            raise ErroreRisposta(f"Servono almeno {in_testo(minimo)} caratteri")
        if massimo is not None and len(t) > in_numero(massimo):
            raise ErroreRisposta(f"Al massimo {in_testo(massimo)} caratteri")
    except ErroreEsecuzione as e:
        raise ErroreRisposta(e.messaggio) from None
    if formato:
        espressione, _ = regex(formato)
        if len(t) > MAX_TESTO_CON_FORMATO or espressione is None or not espressione.search(t):
            raise ErroreRisposta(f"«{t[:60]}» non ha il formato giusto")
    return t
