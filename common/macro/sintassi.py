"""Dai simboli all'albero delle istruzioni. Una riga, un'istruzione; i blocchi si chiudono con `fine`."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from common.macro.errori import ErroreSintassi, forse
from common.macro.espressioni import RISERVATE, Lettore
from common.macro.lessico import A_CAPO, FINE, NOME, NUMERO, TESTO, Simbolo, simboli
from common.macro.limiti import MAX_PROFONDITA, regex
from common.macro.sicurezza import e_credenziale

TIPI_CHIEDI = ("testo", "testo_lungo", "numero", "data", "si_no")
CODICE = re.compile(r"[a-z_][a-z0-9_]*(\.[a-z0-9_]+)*")
ISTRUZIONI = ("apri", "mostra", "avviso", "tabella", "chiedi", "scegli", "carica", "conferma", "istruzione", "esegui", "attendi", "scarica",
              "imposta", "se", "per", "mentre", "prova", "chiama", "restituisci", "termina", "fallisci")  # fmt: skip
INTESTAZIONE = ("titolo", "descrizione", "pagine", "permesso", "durata", "parametri", "gruppi")


@dataclass
class Istruzione:
    tipo: str
    riga: int
    colonna: int
    a: dict[str, Any] = field(default_factory=dict)  # argomenti: testi, espressioni, blocchi


@dataclass
class Procedura:
    codice: str
    riga: int
    titolo: str = ""
    descrizione: str = ""
    pagine: list[str] = field(default_factory=list)  # vuoto: procedura interna, si usa solo con `chiama`
    permesso: str = "usa"
    durata: int | None = None
    parametri: list[str] = field(default_factory=list)
    gruppi: list[str] = field(default_factory=list)  # codici dei gruppi che la vedono (e Admin); vuoto: tutti quelli che hanno i permessi
    corpo: list[Istruzione] = field(default_factory=list)
    righe: dict[str, int] = field(default_factory=dict)  # riga di ogni voce dell'intestazione

    def tutte(self):
        """Tutte le istruzioni, blocchi compresi."""
        yield from _tutte(self.corpo)


def blocchi(i: Istruzione) -> list[list[Istruzione]]:
    if i.tipo == "se":
        return [b for _, b in i.a["rami"]] + [i.a["altrimenti"]]
    if i.tipo in ("per", "mentre"):
        return [i.a["blocco"]]
    if i.tipo == "prova":
        return [i.a["blocco"], i.a["errore"]]
    return []


def _tutte(elenco: list[Istruzione]):
    for i in elenco:
        yield i
        for b in blocchi(i):
            yield from _tutte(b)


class Analizzatore(Lettore):
    blocco = 0

    # ----------------------------------------------------------------------- aiuti

    def fine_riga(self) -> None:
        if self.ora.tipo not in (A_CAPO, FINE):
            raise self.errore(f"Qui l'istruzione dovrebbe finire: non capisco {self.ora.descrivi()}")
        self.salta()

    def salta(self) -> None:
        while self.ora.tipo == A_CAPO:
            self.avanti()

    def nome_nuovo(self, a_che: str) -> str:
        s = self.ora
        if s.tipo != NOME:
            raise self.errore(f"Qui serve il nome {a_che}, non {s.descrivi()}")
        if s.valore.lower() in RISERVATE:
            raise self.errore(f"«{s.valore}» è una parola del linguaggio: scegli un altro nome")
        if len(s.valore) > 60:
            raise self.errore("Nome troppo lungo (al massimo 60 caratteri)")
        return self.avanti().valore

    def testo_fisso(self, di_che: str) -> str:
        s = self.ora
        if s.tipo != TESTO:
            raise self.errore(f"{di_che}: serve un testo tra virgolette, non {s.descrivi()}")
        self.avanti()
        if any(not isinstance(p, str) for p in s.valore):
            raise self.errore(f"{di_che}: qui non si possono usare le {{{{espressioni}}}}", s)
        return "".join(s.valore)

    def testo(self, di_che: str) -> tuple:
        """Un testo fra virgolette (con le {{espressioni}}) o un'altra espressione."""
        if self.ora.tipo in (A_CAPO, FINE):
            raise self.errore(f"{di_che}: manca il testo")
        return self.espressione()

    def punteggiato(self, che: str) -> tuple[str, Simbolo]:
        s = self.ora
        if s.tipo != NOME:
            raise self.errore(f"Qui serve {che}, non {s.descrivi()}")
        nome = self.avanti().valore
        while self.simbolo("."):
            self.avanti()
            if self.ora.tipo not in (NOME, NUMERO):
                raise self.errore(f"Dopo il punto manca un pezzo di {che}")
            nome += "." + str(self.avanti().valore)
        return nome, s

    # ----------------------------------------------------------------------- procedure

    def procedure(self) -> list[Procedura]:
        self.salta()
        if self.ora.tipo == FINE:
            raise self.errore("La macro è vuota: comincia con «procedura codice»")
        uscita = []
        while self.ora.tipo != FINE:
            if not self.ora.e("procedura"):
                raise self.errore(f"Una macro comincia con «procedura codice», non con {self.ora.descrivi()}")
            uscita.append(self.procedura())
        codici = [p.codice for p in uscita]
        for p in uscita:
            if codici.count(p.codice) > 1:
                raise ErroreSintassi(f"La procedura «{p.codice}» è scritta due volte in questo testo", [x for x in uscita if x.codice == p.codice][-1].riga)
        return uscita

    def procedura(self) -> Procedura:
        inizio = self.avanti()
        codice, s = self.punteggiato("il codice della procedura")
        if not CODICE.fullmatch(codice) or len(codice) > 120:
            raise self.errore(f"Codice «{codice}» non valido: lettere minuscole senza accenti, cifre, _ e punti (al massimo 120 caratteri)", s)
        self.fine_riga()
        p = Procedura(codice, inizio.riga)
        while self.ora.tipo == NOME and self.ora.valore.lower() in INTESTAZIONE:
            s = self.avanti()
            voce = s.valore.lower()
            if voce in p.righe:
                raise self.errore(f"«{voce}» è scritto due volte", s)
            p.righe[voce] = s.riga
            self._intestazione(p, voce)
            self.fine_riga()
        if "titolo" not in p.righe:
            raise ErroreSintassi(f"Nell'intestazione di «{codice}» manca «titolo»", p.riga)
        p.corpo = self.istruzioni(("procedura",), None)
        if not p.corpo:
            raise ErroreSintassi(f"La procedura «{codice}» non ha istruzioni", p.riga)
        return p

    def _intestazione(self, p: Procedura, voce: str) -> None:
        if voce == "titolo":
            p.titolo = self.testo_fisso("Titolo").strip()
            if not p.titolo or len(p.titolo) > 200:
                raise self.errore("Il titolo va da 1 a 200 caratteri", self.t[self.i - 1])
        elif voce == "descrizione":
            p.descrizione = self.testo_fisso("Descrizione").strip()
            if len(p.descrizione) > 2000:
                raise self.errore("Descrizione troppo lunga (al massimo 2000 caratteri)", self.t[self.i - 1])
        elif voce == "pagine":
            while True:
                pagina = self.testo_fisso("Pagina").strip() if self.ora.tipo == TESTO else self.punteggiato("la chiave della pagina")[0]
                if not pagina or len(pagina) > 200:
                    raise self.errore("Chiave della pagina non valida", self.t[self.i - 1])
                p.pagine.append(pagina)
                if not self.simbolo(","):
                    break
                self.avanti()
        elif voce == "permesso":
            if not self.ora.e("usa", "mostra"):
                raise self.errore("Il permesso è «usa» o «mostra»")
            p.permesso = self.avanti().valore.lower()
        elif voce == "durata":
            s = self.ora
            if s.tipo != NUMERO or not 0 < s.valore <= 1440:
                raise self.errore("La durata è un numero di minuti")
            self.avanti()
            p.durata = max(1, round(s.valore))
            if self.ora.e("minuti", "minuto"):
                self.avanti()
        elif voce == "gruppi":
            while True:
                if self.ora.tipo != NOME:
                    raise self.errore(f"Qui serve il nome di un gruppo (per esempio amministrativi), non {self.ora.descrivi()}")
                p.gruppi.append(self.avanti().valore.upper())
                if not self.simbolo(","):
                    break
                self.avanti()
        else:
            while True:
                p.parametri.append(self.nome_nuovo("del parametro"))
                if not self.simbolo(","):
                    break
                self.avanti()

    # ----------------------------------------------------------------------- istruzioni

    def istruzioni(self, ferma: tuple[str, ...], apre: Simbolo | None) -> list[Istruzione]:
        """Le istruzioni fino a una delle parole [ferma] (non letta). [apre]: l'istruzione che ha aperto il blocco."""
        self.blocco += 1
        if self.blocco > MAX_PROFONDITA:
            raise self.errore(f"Troppi blocchi uno dentro l'altro (al massimo {MAX_PROFONDITA})")
        uscita = []
        while True:
            self.salta()
            s = self.ora
            if s.tipo == FINE:
                if apre is None:
                    break
                raise self.errore(f"Manca «fine»: chiude «{apre.valore}» della riga {apre.riga}", apre)
            if s.e(*ferma) or ("se errore" in ferma and self._se_errore()):
                break
            if s.e("procedura") and apre is not None:
                raise self.errore(f"Manca «fine»: chiude «{apre.valore}» della riga {apre.riga}", apre)
            uscita.append(self.istruzione())
        self.blocco -= 1
        return uscita

    def _se_errore(self) -> bool:
        return self.ora.e("se") and self.t[self.i + 1].e("errore") and self.t[self.i + 2].tipo == A_CAPO

    def istruzione(self) -> Istruzione:
        s = self.ora
        if s.tipo != NOME:
            raise self.errore(f"Una riga comincia con un'istruzione, non con {s.descrivi()}")
        parola = s.valore.lower()
        if parola not in ISTRUZIONI:
            if parola in ("fine", "altrimenti"):
                raise self.errore(f"«{parola}» senza un blocco aperto")
            if parola in INTESTAZIONE:
                raise self.errore(f"«{parola}» va nell'intestazione, prima delle istruzioni")
            if self.t[self.i + 1].tipo != A_CAPO and self.t[self.i + 1].valore == "=":
                raise self.errore(f"Per dare un valore a una variabile: imposta {s.valore} = …")
            raise self.errore(f"Istruzione sconosciuta: «{s.valore}».{forse(parola, ISTRUZIONI)}")
        self.avanti()
        i = Istruzione(parola, s.riga, s.colonna)
        getattr(self, "_" + parola)(i, s)
        if parola not in ("se", "per", "mentre", "prova"):
            self.fine_riga()
        return i

    def _apri(self, i, s):
        i.a["pagina"] = self.testo_fisso("apri") if self.ora.tipo == TESTO else self.punteggiato("la chiave della pagina")[0]

    def _mostra(self, i, s):
        i.a["testo"] = self.testo(i.tipo)

    _avviso = _istruzione = _fallisci = _mostra

    def _termina(self, i, s):
        i.a["testo"] = None if self.ora.tipo in (A_CAPO, FINE) else self.testo("termina")

    def _tabella(self, i, s):
        i.a["lista"] = self.espressione()
        i.a["titolo"] = None
        if self.ora.e("titolo"):
            self.avanti()
            i.a["titolo"] = self.testo("titolo")
        if not self.ora.e("colonne"):
            raise self.errore("In «tabella» servono le colonne: colonne {\"Titolo\": \"campo\", …}")
        self.avanti()
        if not self.simbolo("{"):
            raise self.errore("Le colonne si scrivono {\"Titolo\": \"campo\", …}")
        colonne = []
        _, voci = self._oggetto_colonne()
        for titolo, campo in voci:
            if titolo[0] != "lit" or campo[0] not in ("lit", "mod") or (campo[0] == "lit" and not isinstance(campo[1], str)):
                raise self.errore("Ogni colonna è \"Titolo\": \"campo\" (o \"{{voce.campo}}\")", s)
            colonne.append((titolo[1], campo))
        if not colonne or len(colonne) > 60:
            raise self.errore("Le colonne vanno da 1 a 60", s)
        i.a["colonne"] = colonne

    def _oggetto_colonne(self):
        return self.oggetto()

    def _opzioni(self, i, ammesse: dict[str, str]) -> None:
        """Le opzioni in fondo a chiedi, scegli e carica, in qualunque ordine. Valore: "" (nessuno), "e" espressione, "t" testo fisso."""
        while self.ora.tipo == NOME:
            s = self.avanti()
            nome = s.valore.lower()
            if nome not in ammesse:
                raise self.errore(f"Opzione sconosciuta: «{s.valore}».{forse(nome, ammesse)} Si possono usare: {', '.join(ammesse)}", s)
            if nome in i.a:
                raise self.errore(f"«{nome}» è scritto due volte", s)
            come = ammesse[nome]
            if come == "":
                i.a[nome] = True
            elif come == "e":
                i.a[nome] = self.espressione()
            elif come == "grezzo":
                t = self.ora
                if t.tipo != TESTO:
                    raise self.errore("Il formato è un'espressione regolare fra virgolette, per esempio \"^[A-Z]{3}$\"")
                self.avanti()
                _, motivo = regex(t.grezzo)
                if motivo:
                    raise self.errore(f"Il formato {motivo}", t)
                i.a[nome] = t.grezzo
            else:
                i.a[nome] = self.testo_fisso(nome)

    def _senza_credenziali(self, i, s, *testi) -> None:
        if any(e_credenziale(t) for t in testi if isinstance(t, str)):
            raise self.errore("Password, PIN, codici di accesso e chiavi non passano mai da una macro: usa «apri» e «istruzione», "
                              "l'utente li scrive nella pagina", s)  # fmt: skip

    def _chiedi(self, i, s):
        i.a["nome"] = self.nome_nuovo("della variabile")
        t = self.ora
        if not t.e(*TIPI_CHIEDI):
            raise self.errore(f"Dopo il nome serve il tipo ({', '.join(TIPI_CHIEDI)}), non {t.descrivi()}")
        i.a["tipo"] = self.avanti().valore.lower()
        i.a["etichetta"] = self.testo("L'etichetta della domanda")
        ammesse = {"obbligatorio": "", "predefinito": "e", "aiuto": "e"}
        if i.a["tipo"] != "si_no":
            ammesse |= {"minimo": "e", "massimo": "e"}
        if i.a["tipo"] in ("testo", "testo_lungo"):
            ammesse["formato"] = "grezzo"
        self._opzioni(i, ammesse)
        self._senza_credenziali(i, s, i.a["nome"], _letterale(i.a["etichetta"]))

    def _scegli(self, i, s):
        i.a["nome"] = self.nome_nuovo("della variabile")
        i.a["titolo"] = self.testo("L'etichetta della scelta")
        if not self.ora.e("da"):
            raise self.errore(f"In «scegli» dopo l'etichetta serve «da elenco», non {self.ora.descrivi()}")
        self.avanti()
        i.a["da"] = self.espressione()
        self._opzioni(i, {"valore": "t", "etichetta": "e", "multiplo": "", "obbligatorio": "", "predefinito": "e", "aiuto": "e"})

    def _carica(self, i, s):
        i.a["nome"] = self.nome_nuovo("della variabile")
        i.a["etichetta"] = self.testo("L'etichetta del file")
        self._opzioni(i, {"tipi": "t", "multiplo": "", "obbligatorio": "", "aiuto": "e"})
        tipi = [x.strip().lower().lstrip(".") for x in i.a.get("tipi", "").split(",")]
        if not i.a.get("tipi") or any(not re.fullmatch(r"[a-z0-9]{1,10}", x) for x in tipi):
            raise self.errore("In «carica» servono i tipi di file: tipi \"xlsx, csv\"", s)
        i.a["tipi"] = tipi

    def _come(self, i) -> None:
        i.a["come"] = None
        if self.ora.e("come"):
            self.avanti()
            i.a["come"] = self.nome_nuovo("della variabile")

    def _conferma(self, i, s):
        i.a["testo"] = self.testo("conferma")
        self._come(i)

    def _esegui(self, i, s):
        i.a["operazione"], i.a["simbolo"] = self.punteggiato("il nome dell'operazione")
        i.a["come"] = None
        while self.ora.tipo == NOME:
            t = self.ora
            nome = t.valore.lower()
            if nome == "come":
                if i.a["come"]:
                    raise self.errore("«come» è scritto due volte")
                self._come(i)
            elif nome in ("percorso", "parametri", "corpo", "modulo", "file"):
                if nome in i.a:
                    raise self.errore(f"«{nome}» è scritto due volte")
                self.avanti()
                if nome != "corpo" and not self.simbolo("{"):
                    raise self.errore(f"Dopo «{nome}» serve un oggetto: {nome} {{campo: valore}}")
                i.a[nome] = self.espressione()
            elif i.tipo == "attendi" and nome in ("finche", "finché", "ogni", "massimo"):
                nome = nome.replace("é", "e")
                if nome in i.a:
                    raise self.errore(f"«{nome}» è scritto due volte")
                self.avanti()
                i.a[nome] = self.espressione()
            else:
                ammesse = ["percorso", "parametri", "corpo", "modulo", "file", "come"] + (["finche", "ogni", "massimo"] if i.tipo == "attendi" else [])
                raise self.errore(f"Non capisco «{t.valore}».{forse(nome, ammesse)} Si possono usare: {', '.join(ammesse)}")
        if "corpo" in i.a and ("modulo" in i.a or "file" in i.a):
            raise self.errore("«corpo» non va insieme a «modulo» o «file»: con un file i campi si mandano con «modulo»", s)

    def _attendi(self, i, s):
        self._esegui(i, s)
        if not i.a["come"] or "finche" not in i.a:
            raise self.errore("«attendi» si scrive: attendi operazione … come nome finche condizione", s)

    def _scarica(self, i, s):
        i.a["file"] = self.espressione()
        i.a["nome"] = None if self.ora.tipo in (A_CAPO, FINE) else self.testo("scarica")

    def _imposta(self, i, s):
        i.a["nome"] = self.nome_nuovo("della variabile")
        if self.simbolo(".", "["):
            raise self.errore(f"Un campo non si cambia da solo: imposta {i.a['nome']} = con({i.a['nome']}, {{campo: valore}})")
        self.pretendi("=")
        i.a["valore"] = self.espressione()

    def _condizione(self, dopo: str) -> tuple:
        if self.ora.tipo in (A_CAPO, FINE):
            raise self.errore(f"Dopo «{dopo}» manca la condizione")
        e = self.espressione()
        self.fine_riga()
        return e

    def _se(self, i, s):
        rami = [(self._condizione("se"), self.istruzioni(("altrimenti", "fine"), s))]
        altrimenti: list[Istruzione] = []
        while self.ora.e("altrimenti"):
            t = self.avanti()
            if self.ora.e("se"):
                self.avanti()
                rami.append((self._condizione("altrimenti se"), self.istruzioni(("altrimenti", "fine"), s)))
                continue
            self.fine_riga()
            altrimenti = self.istruzioni(("altrimenti", "fine"), s)
            if self.ora.e("altrimenti"):
                raise self.errore("Dopo «altrimenti» può venire solo «fine»", self.ora)
            del t
            break
        self._chiudi()
        i.a.update(rami=rami, altrimenti=altrimenti)

    def _chiudi(self) -> None:
        self.avanti()  # fine
        self.fine_riga()

    def _per(self, i, s):
        if not self.ora.e("ogni"):
            raise self.errore("Il ciclo si scrive: per ogni nome in elenco")
        self.avanti()
        i.a["nome"] = self.nome_nuovo("della variabile")
        if not self.ora.e("in"):
            raise self.errore(f"Qui serve «in»: per ogni {i.a['nome']} in elenco")
        self.avanti()
        i.a["lista"] = self._condizione("in")
        i.a["blocco"] = self.istruzioni(("fine",), s)
        self._chiudi()

    def _mentre(self, i, s):
        i.a["condizione"] = self._condizione("mentre")
        i.a["blocco"] = self.istruzioni(("fine",), s)
        self._chiudi()

    def _prova(self, i, s):
        self.fine_riga()
        i.a["blocco"] = self.istruzioni(("se errore", "fine"), s)
        if not self._se_errore():
            raise self.errore("In «prova» manca «se errore»", s)
        self.avanti()
        self.avanti()
        self.fine_riga()
        i.a["errore"] = self.istruzioni(("fine",), s)
        self._chiudi()

    def _chiama(self, i, s):
        i.a["procedura"] = self.punteggiato("il codice della procedura")[0]
        i.a["con"] = None
        if self.ora.e("con"):
            self.avanti()
            if not self.simbolo("{"):
                raise self.errore("Dopo «con» serve un oggetto: con {nome: valore}")
            i.a["con"] = self.espressione()
        self._come(i)

    def _restituisci(self, i, s):
        i.a["valore"] = self.espressione()


def _letterale(e: Any) -> str | None:
    return e[1] if isinstance(e, tuple) and e[0] == "lit" and isinstance(e[1], str) else None


def analizza(sorgente: str) -> list[Procedura]:
    """Le procedure del testo; ErroreSintassi al primo errore."""
    return Analizzatore(simboli(sorgente)).procedure()


def separa(sorgente: str) -> list[tuple[Procedura, str]]:
    """Ogni procedura del file con il suo pezzo di testo (compresi i commenti che la precedono)."""
    procedure = analizza(sorgente)
    righe = sorgente.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    uscita = []
    inizi = []
    for p in procedure:
        r = p.riga - 1
        while r > 0 and righe[r - 1].lstrip().startswith("#"):
            r -= 1
        inizi.append(r)
    inizi[0] = min(inizi[0], procedure[0].riga - 1)
    for n, p in enumerate(procedure):
        uscita.append((p, "\n".join(righe[inizi[n]:inizi[n + 1] if n + 1 < len(procedure) else None]).strip("\n") + "\n"))
    return uscita
