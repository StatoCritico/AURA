"""Linguaggio macro: lessico, analisi, espressioni, interprete, sicurezza, controllo (common/macro). Senza API e senza database.
    python -m unittest common.tests.test_macro
"""

from __future__ import annotations

import json
import re
import time
import unittest
from datetime import datetime
from pathlib import Path

from common.macro import interprete as I
from common.macro import procedure as P
from common.macro import sicurezza as S
from common.macro.catalogo import Campo, Catalogo, Operazione, dal_file
from common.macro.controlla import controlla_testo
from common.macro.errori import ErroreEsecuzione, ErroreFatale, ErroreRisposta, ErroreSintassi
from common.macro.espressioni import Lettore, Valutatore
from common.macro.lessico import simboli
from common.macro.limiti import MAX_GIRI, misura, regex
from common.macro.sintassi import analizza, separa

TESTA = 'procedura prova.uno\ntitolo "Prova"\npagine strumenti.macro\n'


def valuta(testo: str, **var):
    return Valutatore(var, lambda: datetime(2026, 12, 26, 10, 30)).valuta(Lettore(simboli(testo)).espressione())


def operazione(nome, metodo="GET", percorso=None, **altro):
    return Operazione(nome, metodo, percorso or f"/api/v1/{nome.replace('.', '/')}", classe=altro.pop("classe", S.classe(nome, metodo)), **altro)


class Ponte:
    """Un'API finta: [risposte] nome → dati, oppure funzione(richiesta) → dati o Risultato."""

    def __init__(self, risposte=None, operazioni=(), procedure=None):
        self.risposte = risposte or {}
        self.catalogo = Catalogo([operazione("dati.elenco"), operazione("dati.crea", "POST"), operazione("dati.elimina", "DELETE", "/api/v1/dati/<int:id_>"),
                                  operazione("bozze.crea", "POST"), operazione("patrimonio.importa", "POST"), operazione("ente.crea_utente", "POST"), *operazioni])  # fmt: skip
        self.chiamate, self.salvataggi, self.procedure = [], [], procedure or {}
        self.i = None

    def esegui(self, op, r):
        self.chiamate.append((op.nome, r))
        x = self.risposte.get(op.nome, {"ok": True})
        x = x(r) if callable(x) else x
        return x if isinstance(x, I.Risultato) else I.Risultato(200, x)

    def salva(self):
        self.salvataggi.append(json.loads(json.dumps([self.i.v, self.i.s])))

    def procedura(self, codice):
        if codice not in self.procedure:
            raise ErroreEsecuzione("non esiste")
        return self.procedure[codice]

    def file(self, chiave):
        return {"file": chiave, "nome": "dati.xlsx", "dimensione": 3, "mime": "x"} if chiave.startswith("f") else None

    def adesso(self):
        return datetime(2026, 12, 26, 10, 30)


class Macro:
    """Un'esecuzione, con lo stato che passa da JSON a ogni passaggio come nel database."""

    def __init__(self, corpo: str, ponte: Ponte | None = None, valori=None, testa=TESTA):
        self.p = ponte or Ponte()
        self.v, self.s = I.nuova(testa + corpo, valori)
        self.ora = 1000.0

    def avanza(self, *risposta, **altro):
        self.v, self.s = json.loads(json.dumps([self.v, self.s]))
        i = self.p.i = I.Interprete(self.v, self.s, self.p, orologio=lambda: self.ora, dormi=lambda s: None)
        id_ = altro.pop("id", (self.v["richiesta"] or {}).get("id"))
        i.avanza(*(risposta or (I.NIENTE,)), id_, **altro)
        return self

    @property
    def testi(self):
        return [e["testo"] for e in self.v["eventi"] if e["tipo"] in ("messaggio", "avviso")]

    @property
    def var(self):
        return self.s["pila"][0]["var"]


class Sintassi(unittest.TestCase):
    def _errore(self, testo, riga, *parole):
        with self.assertRaises(ErroreSintassi) as c:
            analizza(testo)
        self.assertEqual(c.exception.riga, riga, c.exception.messaggio)
        for p in parole:
            self.assertIn(p, c.exception.messaggio)

    def test_esempio_del_contratto(self):
        p = analizza("""procedura patrimonio.sedi.apri_cantiere
titolo "Registra una sede in costruzione"
descrizione "Crea la sede."
pagine patrimonio.sedi, "energia.arera#Indagini"
permesso usa
durata 3
parametri codice, nome

apri "patrimonio.sedi"
esegui patrimonio.voci percorso {tabella: "ambiti"} come ambiti   # commento
SCEGLI ambito "Ambito" da ambiti valore "id" etichetta "{{voce.etichetta}}" obbligatorio
chiedi codice testo "Codice" obbligatorio formato "^[1-9][A-Z0-9]{3}$" aiuto "Quattro
""".replace("Quattro\n", "Quattro\"\n") + """conferma "Creo la sede {{codice}}?"
esegui patrimonio.crea percorso {tabella: "sedi"} corpo {
  codice: codice,  # dentro le parentesi si va a capo
  ambito_id: ambito
} come sede
""")[0]
        self.assertEqual((p.codice, p.pagine, p.permesso, p.durata, p.parametri),
                         ("patrimonio.sedi.apri_cantiere", ["patrimonio.sedi", "energia.arera#Indagini"], "usa", 3, ["codice", "nome"]))
        self.assertEqual([i.tipo for i in p.corpo], ["apri", "esegui", "scegli", "chiedi", "conferma", "esegui"])

    def test_errori_chiari(self):
        self._errore("", 1, "vuota")
        self._errore('procedura a\npagine home\nmostra "x"\n', 1, "titolo")
        self._errore(TESTA + "mosta \"x\"\n", 4, "mostra")
        self._errore(TESTA + "se vero\nmostra \"x\"\n", 4, "fine")
        self._errore(TESTA + "fine\n", 4, "senza un blocco")
        self._errore(TESTA + "mostra \"x\n", 4, "virgolette")
        self._errore(TESTA + "imposta x = (1 + 2\n", 4, "mai chiusa")
        self._errore(TESTA + "imposta x = lungezza([])\n", 4, "lunghezza")
        self._errore(TESTA + "x = 3\n", 4, "imposta x = …")
        self._errore(TESTA + "imposta x.y = 3\n", 4, "con(x")
        self._errore(TESTA + "mostra “x”\n", 4, "virgolette doppie semplici")
        self._errore(TESTA + "chiedi x testo \"A\" formato \"(a+)+\"\n", 4, "ripetizione")
        self._errore(TESTA + "chiedi x parola \"A\"\n", 4, "testo_lungo")
        self._errore(TESTA + "esegui a.b corpo {a: 1, a: 2}\n", 4, "due volte")
        self._errore(TESTA + "prova\nmostra \"x\"\nfine\n", 4, "se errore")
        self._errore(TESTA + "imposta a = 1 < 2 < 3\n", 4, "Due confronti")
        self._errore(TESTA + "mostra \"{{a b}}\"\n", 4, "non capisco")
        self._errore(TESTA + "imposta x = 1 == 1\n", 4, "serve un valore")
        with self.assertRaises(ErroreSintassi) as c:
            analizza(TESTA + "\n\nmostra \"ciao {{1 +}}\"\n")
        self.assertEqual((c.exception.riga, c.exception.colonna), (6, 19))

    def test_niente_credenziali(self):
        for riga in ('chiedi password testo "Dato"', 'chiedi x testo "Password del portale"', 'chiedi x testo "Codice di accesso"', 'chiedi pin numero "N"'):
            self._errore(TESTA + riga + "\n", 4, "non passano mai")
        analizza(TESTA + 'chiedi opinione testo "Opinione sulla spina"\n')

    def test_nidificazioni_e_testi_enormi(self):
        self._errore(TESTA + "imposta x = " + "(" * 200 + "1" + ")" * 200 + "\n", 4, "Troppe parentesi")
        self._errore(TESTA + "imposta x = " + "-" * 5000 + "1\n", 4, "Troppe parentesi")
        self._errore(TESTA + "imposta x = " + "non " * 5000 + "vero\n", 4, "Troppe parentesi")
        self._errore(TESTA + "imposta x = " + "1+" * 5000 + "1\n", 4, "troppo lunga")
        with self.assertRaises(ErroreSintassi):
            analizza(TESTA + "se vero\n" * 100 + "fine\n" * 100)
        with self.assertRaises(ErroreSintassi):
            analizza(TESTA + "# x\n" * 100_000)
        annidato = "1"
        for _ in range(60):
            annidato = '"{{' + annidato + '}}"'
        with self.assertRaises(ErroreSintassi):
            analizza(TESTA + f"mostra {annidato}\n")

    def test_separa(self):
        due = separa("# intestazione\n" + TESTA + 'mostra "a"\n\n# la seconda\nprocedura prova.due\ntitolo "D"\npagine home\nmostra "b"\n')
        self.assertEqual([p.codice for p, _ in due], ["prova.uno", "prova.due"])
        self.assertTrue(due[1][1].startswith("# la seconda\nprocedura prova.due"))
        self.assertNotIn("la seconda", due[0][1])
        self.assertEqual([analizza(s)[0].codice for _, s in due], ["prova.uno", "prova.due"])


class Espressioni(unittest.TestCase):
    def test_operatori(self):
        for testo, atteso in {
            "1 + 2 * 3": 7, "(1 + 2) * 3": 9, "10 / 4": 2.5, "10 / 5": 2, "0.1 + 0.2": 0.3, "-3 + 1": -2, '"a" + 1': "a1", '1.0 + "x"': "1x",
            "[1] + [2]": [1, 2], "vero e falso": False, "vero o x": True, "non vuoto([1])": True, "3 = \"3\"": True, "vero = 1": False,
            "nullo < 3": False, '"2026-01-02" > "2026-01-01"': True, '2 in [1, "2"]': True, '"a" non in ["b"]': True, '"si" in "casina"': True,
            "{a: {b: [5, 6]}}.a.b[1]": 6, "{a: 1}.z.y": None, "[1, 2][9]": None, "[1, 2][-1]": 2, '{"f.x": 1}["f.x"]': 1, "{f.x: 1}": {"f.x": 1},
        }.items():  # fmt: skip
            with self.subTest(testo):
                self.assertEqual(valuta(testo), atteso)

    def test_funzioni(self):
        l = [{"n": "b", "v": 2}, {"n": "a", "v": 10}, {"n": "c"}]
        for testo, atteso in {
            'estrai(ordina(l, "n"), "n")': ["a", "b", "c"], 'ordina(l, "v", vero)[0].n': "a", 'ordina(l, "v")[2].n': "c", 'somma(l, "v")': 12,
            'massimo(l, "v")': 10, "minimo(3, 1)": 1, "massimo([])": None, 'trova(l, "n", "b").v': 2, 'lunghezza(filtra(l, "v", nullo))': 1,
            "unici([1, 1, 2])": [1, 2], 'dividi("a; b", ";")': ["a", "b"], 'unisci([1, 2], "-")': "1-2", 'contiene("Ospedale", "OSPE")': True,
            'spazi("  a   b ")': "a b", "oggi()": "2026-12-26", "adesso()": "2026-12-26T10:30:00", 'aggiungi_mesi("2026-01-31", 1)': "2026-02-28",
            'aggiungi_giorni("2026-12-26", 10)': "2027-01-05", 'giorni_fra("2026-12-26", "2026-12-31")': 5, 'data_it("2026-12-26T10:30:00")': "26/12/2026 10:30",
            "euro(1234567.891)": "1.234.567,89 €", 'numero("1.234,50 €")': 1234.5, 'numero("1.234")': 1234, 'numero("12.5")': 12.5, "arrotonda(2.675, 2)": 2.68,
            "arrotonda(2.5)": 3, "con({a: 1}, {b: 2})": {"a": 1, "b": 2}, 'se_vuoto("", 5)': 5, "chiavi({x: 1})": ["x"], "anno(oggi())": 2026,
            '"{{[1, 2.0, vero]}}"': "1, 2, sì", '"{{ {a: "}}"}.a }}"': "}}",
        }.items():  # fmt: skip
            with self.subTest(testo):
                self.assertEqual(valuta(testo, l=l), atteso)

    def test_errori(self):
        for testo in ("x", "1 / 0", "1 < \"a\"", "[1].a", "nullo + 1", "numero(\"abc\")", "anno(\"boh\")", "filtra({righe: []}, \"a\", 1)", "euro(\"x\")",
                      "aggiungi_giorni(oggi(), 99999999999)", "999999999999999 * 10"):  # fmt: skip
            with self.subTest(testo), self.assertRaises(ErroreEsecuzione):
                valuta(testo)

    def test_niente_python(self):
        for testo in ('"".__class__', "l.__class__", "l.append", "().__class__"):
            with self.subTest(testo), self.assertRaises((ErroreEsecuzione, ErroreSintassi)):
                valuta(testo, l=[1])
        self.assertIsNone(valuta('w.__class__', w={"a": 1}))
        for testo in ('eval("1")', 'open("/etc/passwd")', "__import__(\"os\")", "getattr(1, 2)"):
            with self.subTest(testo), self.assertRaises(ErroreSintassi):
                valuta(testo)

    def test_regex(self):
        for buona in ("^[1-9][A-Z0-9]{3}$", r"^\d+(\.\d+)?$", "^[^@ ]+@[^@ ]+$", "a|b", "^(RA|FC)[0-9]{2}$"):
            self.assertIsNone(regex(buona)[1], buona)
        for cattiva in ("(a+)+$", "(a*)*", "(a|b*)*", "(a{1,50}){1,50}", r"(a)\1", "a*a*a*a*", "(?=a)", "(", "x" * 300, "((a+)b?){2}"):
            self.assertIsNotNone(regex(cattiva)[1], cattiva)

    def test_misura_non_esplode(self):
        a = ["x"]
        for _ in range(29):
            a = [a, a]
        inizio = time.monotonic()
        with self.assertRaises(ErroreFatale):
            misura(a)
        self.assertLess(time.monotonic() - inizio, 5)


class Interprete(unittest.TestCase):
    def test_pause_e_ripresa(self):
        m = Macro("""chiedi n numero "Quanti" obbligatorio minimo 1 massimo 3
chiedi d data "Quando" predefinito oggi()
scegli s "Sede" da [{id: 7, nome: "A"}, {id: 8, nome: "B"}] valore "id" etichetta "Sede {{voce.nome}}" obbligatorio predefinito 8
scegli t "Tante" da ["x", "y", "z"] multiplo
chiedi ok si_no "Va bene?"
mostra "{{n}} {{data_it(d)}} {{s}} {{t}} {{ok}}"
""").avanza()
        r = m.v["richiesta"]
        self.assertEqual((m.v["stato"], r["tipo"], r["nome"], r["minimo"], r["obbligatorio"]), (I.IN_ATTESA, "numero", "n", 1, True))
        for sbagliata in (None, 5, "abc", True, [1]):
            with self.assertRaises(ErroreRisposta):
                m.avanza(sbagliata)
        with self.assertRaises(ErroreRisposta) as c:
            m.avanza(2, id="vecchia")
        self.assertEqual(c.exception.stato, 409)
        m.avanza()  # senza risposta resta ferma
        self.assertEqual(m.v["richiesta"], r)
        m.avanza("2")
        self.assertEqual(m.v["richiesta"]["predefinito"], "2026-12-26")
        m.avanza("31/12/2026")
        self.assertEqual((m.v["richiesta"]["opzioni"], m.v["richiesta"]["predefinito"]),
                         ([{"valore": 0, "etichetta": "Sede A"}, {"valore": 1, "etichetta": "Sede B"}], 1))
        for sbagliata in (2, -1, "0", True, [0, 1], None):
            with self.assertRaises(ErroreRisposta):
                m.avanza(sbagliata)
        m.avanza(1).avanza([2, 0]).avanza(True)
        self.assertEqual((m.v["stato"], m.testi), (I.CONCLUSA, ["2 31/12/2026 8 z, x sì"]))
        with self.assertRaises(ErroreRisposta):
            m.avanza(1)

    def test_formato_e_file(self):
        m = Macro('chiedi c testo "Codice" formato "^[A-Z]{3}$"\ncarica f "Foglio" tipi "xlsx, csv" obbligatorio\nscarica f "copia"\n').avanza()
        for sbagliata in ("abc", "ABCD", "A" * 500):
            with self.assertRaises(ErroreRisposta):
                m.avanza(sbagliata)
        m.avanza("ABC")
        self.assertEqual(m.v["richiesta"]["tipi"], ["xlsx", "csv"])
        for sbagliata in ([], ["f1", "f2"], ["altra"], [3]):
            with self.assertRaises(ErroreRisposta):
                m.avanza(sbagliata)
        m.avanza(["f1"])
        self.assertEqual([(e["file"], e["nome"]) for e in m.v["eventi"] if e["tipo"] == "file"], [("f1", "copia.xlsx")])

    def test_cicli_condizioni_errori(self):
        p = Ponte({"dati.elenco": lambda r: I.Risultato(404, {"detail": "Non c'è"}) if r["parametri"]["n"] == 2 else {"v": r["parametri"]["n"] * 10}})
        m = Macro("""imposta tot = 0
per ogni n in [1, 2, 3]
  prova
    esegui dati.elenco parametri {n: n} come x
    imposta tot = tot + x.v
  se errore
    avviso "{{n}}: {{errore.messaggio}} {{errore.stato}}"
  fine
fine
imposta i = 0
mentre vero e i < 4
  imposta i = i + 1
  se i = 2
    mostra "due"
  altrimenti se i = 3
    mostra "tre"
  altrimenti
    mostra "altro"
  fine
fine
mostra "tot {{tot}}"
""", p).avanza()
        self.assertEqual(m.testi, ["2: Non c'è 404", "altro", "due", "tre", "altro", "tot 40"])
        self.assertEqual([e["esito"] for e in m.v["eventi"] if e["tipo"] == "operazione"], ["ok", "errore", "ok"])

    def test_errore_e_riprova(self):
        esiti = [I.Risultato(422, {"detail": [{"loc": ["nome"], "msg": "manca"}]}), {"id": 5}]
        p = Ponte({"bozze.crea": lambda r: esiti.pop(0)})
        m = Macro('imposta a = 1\nesegui bozze.crea corpo {n: a} come b\nmostra "{{b.id}}"\n', p).avanza()
        self.assertEqual((m.v["stato"], m.v["errore"]), (I.ERRORE, "nome: manca (riga 5)"))
        self.assertEqual(m.avanza().v["stato"], I.ERRORE)
        with self.assertRaises(ErroreRisposta):
            m.avanza("altro")
        m.avanza("riprova")
        self.assertEqual((m.v["stato"], m.testi, len(p.chiamate)), (I.CONCLUSA, ["5"], 2))
        m = Macro('fallisci "Basta {{1 + 1}}"\n').avanza()
        self.assertEqual(m.v["errore"], "Basta 2 (riga 4)")
        with self.assertRaises(ErroreRisposta) as c:
            m.avanza("riprova")
        self.assertEqual(c.exception.stato, 409)

    def test_chiama(self):
        figlia = 'procedura prova.figlia\ntitolo "F"\nparametri a, b\nse vuoto(b)\n  chiedi b numero "B" predefinito 4\nfine\nrestituisci a * b\n'
        rotta = 'procedura prova.rotta\ntitolo "R"\nimposta x = 1 / 0\n'
        p = Ponte(procedure={"prova.figlia": figlia, "prova.rotta": rotta})
        m = Macro("""chiama prova.figlia con {a: 3} come r
chiama prova.figlia con {a: r, b: 2} come q
prova
  chiama prova.rotta
se errore
  avviso errore.messaggio
fine
mostra "{{r}} {{q}}"
""", p).avanza()
        self.assertEqual((m.v["richiesta"]["nome"], m.v["richiesta"]["predefinito"]), ("b", 4))
        p.procedure.clear()  # il testo usato è nello stato: aggiornare AURA a metà non cambia un'esecuzione aperta
        p.procedure["prova.rotta"] = rotta
        m.avanza(5)
        self.assertEqual(m.testi, ["Divisione per zero (riga 3)", "15 30"])
        m = Macro("chiama prova.uno\n", Ponte(procedure={"prova.uno": TESTA + "chiama prova.uno\n"})).avanza()
        self.assertIn("Troppe procedure", m.v["errore"])

    def test_valori_proposti(self):
        corpo = 'chiedi nome testo "Nome"\nscegli s "Sede" da [{id: 1, n: "1ABC – Ospedale Città"}, {id: 2, n: "2XYZ – Ospedale"}] valore "id" etichetta "{{voce.n}}"\n'
        for proposto, atteso in ((2, 1), ("1abc", 0), ("ospedale citta", 0), ("Ospedale", None), ("boh", None)):
            m = Macro(corpo, valori={"nome": "Mario", "s": proposto, "altro": 3}).avanza()
            self.assertEqual((m.v["richiesta"]["predefinito"], m.var), ("Mario", {}))  # proposti, mai già pronti
            self.assertEqual(m.avanza("Luigi").v["richiesta"]["predefinito"], atteso, proposto)
        m = Macro('chiedi n numero "N"\n', valori={"n": "abc"}).avanza()
        self.assertIsNone(m.v["richiesta"]["predefinito"])

    def test_conferma_e_annulla(self):
        m = Macro('conferma "Vai?"\nmostra "x"\n').avanza()
        self.assertFalse(m.v["richiesta"]["pericolo"])
        self.assertEqual((m.avanza(False).v["stato"], m.testi), (I.ANNULLATA, []))
        m = Macro('conferma "Nota?" come si\nmostra "{{si}}"\nistruzione "Fai"\ntermina "Fine"\n').avanza().avanza(False)
        self.assertEqual((m.testi, m.v["richiesta"]["tipo"]), (["no"], "istruzione"))
        self.assertEqual(m.avanza(True).v["eventi"][-1]["testo"], "Fine")

    def test_scegli_da_vuoto(self):
        self.assertEqual(Macro('scegli a "A" da []\nmostra "{{a}}!"\n').avanza().testi, ["A: non c'è niente fra cui scegliere.", "!"])
        self.assertIn("niente fra cui scegliere", Macro('scegli a "A" da [] obbligatorio\n').avanza().v["errore"])
        self.assertIn("«voci»", Macro('imposta r = {voci: [1]}\nscegli a "A" da r\n').avanza().v["errore"])

    def test_attendi(self):
        stati = ["in_coda", "in_corso", "pronto"]
        p = Ponte({"dati.elenco": lambda r: {"stato": stati.pop(0)}})
        m = Macro('attendi dati.elenco come l finche l.stato = "pronto" ogni 10 massimo 60\nmostra "ok"\n', p).avanza()
        self.assertEqual((m.v["stato"], m.v["attesa"], len(p.chiamate)), (I.IN_CORSO, 10, 1))
        m.avanza()  # troppo presto: non chiama
        self.assertEqual(len(p.chiamate), 1)
        m.ora += 10
        m.avanza()
        m.ora += 10
        self.assertEqual((m.avanza().v["stato"], m.testi, m.v["attesa"]), (I.CONCLUSA, ["ok"], None))
        m = Macro("attendi dati.elenco come l finche falso ogni 10 massimo 20\n").avanza()
        for _ in range(3):
            m.ora += 10
            m.avanza()
        self.assertIn("tempo di attesa", m.v["errore"])
        self.assertIn("solo una lettura", Macro("attendi bozze.crea come l finche vero\n").avanza().v["errore"])

    def test_tempo(self):
        m = Macro("imposta i = 0\nmentre i < 3000\n  imposta i = i + 1\nfine\n").avanza(secondi=0)
        self.assertEqual(m.v["stato"], I.IN_CORSO)
        self.assertEqual(m.avanza().v["stato"], I.CONCLUSA)


class Sicurezza(unittest.TestCase):
    def test_classi(self):
        for nome, metodo, attesa in (("patrimonio.crea", "POST", S.LIBERA), ("patrimonio.elimina", "DELETE", S.CONFERMA), ("nuova.rotta", "POST", S.CONFERMA),
                                     ("nuova.lettura", "GET", S.LIBERA), ("ente.crea_utente", "POST", S.A_MANO), ("gruppi.aggiorna_gruppo", "PUT", S.A_MANO),
                                     ("auth.login", "POST", S.VIETATA), ("macro.avanza", "POST", S.VIETATA), ("chat_ai.messaggio", "POST", S.VIETATA)):  # fmt: skip
            self.assertEqual(S.classe(nome, metodo), attesa, nome)
        for dati, attesa in (({"conferma": 1}, S.CONFERMA), ({"conferma": "0"}, S.LIBERA), ({"elimina": [1]}, S.CONFERMA), ({"elimina": []}, S.LIBERA),
                             ({"modalita": "applica"}, S.CONFERMA), ({"valido_al": "2026-01-01"}, S.CONFERMA), ({"nome": "x"}, S.LIBERA),
                             ({"conferma": ["1"]}, S.CONFERMA), ({"forza": "si"}, S.CONFERMA)):  # fmt: skip
            self.assertEqual(S.classe_della_richiesta(S.LIBERA, None, dati), attesa, dati)

    def test_campi_delicati(self):
        """Operazioni ordinarie che con un certo campo inviano, spostano poteri o buttano: chiedono conferma e dicono che cosa succede."""
        for nome, dati, attesa in (
            ("performance.crea_proposta", {"tipo": "ELIMINA"}, S.CONFERMA), ("performance.crea_proposta", {"tipo": "CREA"}, S.LIBERA),
            ("contratti.modifica_contratto", {"rup_email": "a@example.it"}, S.CONFERMA), ("contratti.modifica_contratto", {"note": "x"}, S.LIBERA),
            ("contratti.modifica_rup", {"attivo": False}, S.CONFERMA), ("contratti.modifica_rup", {"titolo": "Ing."}, S.LIBERA),
            ("energia_portali.raccolti_archivia", {"scarta": True}, S.CONFERMA),
        ):  # fmt: skip
            self.assertEqual(S.classe_della_richiesta(S.classe(nome, "POST"), None, dati, nome=nome), attesa, (nome, dati))
        for nome in ("archivi.carica_mef", "archivi.scarica_mef", "norme_manuali.correggi_testo"):
            self.assertEqual(S.classe(nome, "POST"), S.CONFERMA)
        # le frasi dell'attestazione le spunta il RUP
        self.assertEqual(S.dichiarazioni_in({"fatture": ["1"], "conferme": ["Confermo"]}, "contabilita_liquidazione.crea_lotto"), "conferme")
        self.assertIsNone(S.dichiarazioni_in({"conferme": []}, "contabilita_liquidazione.crea_lotto"))
        op = dal_file().get("energia.importa")
        self.assertIn("senza salvare", op.leggibile())
        self.assertIn("Salva", op.leggibile(scrive=True))

    def test_solo_prova(self):
        self.assertTrue(S.solo_prova("bim_ontologia.importa", {"prova": 1, "modo": "sostituisci"}))
        for nome, modulo in (("patrimonio.importa", {"prova": 1}), ("bim_ontologia.importa", {"prova": "0"}), ("bim_ontologia.importa", {"prova": "sì"}),
                             ("bim_ontologia.importa", None)):  # fmt: skip
            self.assertFalse(S.solo_prova(nome, modulo))

    def test_conferma_forzata(self):
        """La macro non può evitarla: né con `prova`, né con una conferma sua, né con variabili che somigliano allo stato."""
        p = Ponte()
        m = Macro("""imposta autorizzate = ["x"]
imposta conferma = vero
conferma "Tutto bene?"
prova
  esegui dati.elimina percorso {id_: 7} come fatto
se errore
  mostra "errore"
fine
mostra "dopo"
""", p).avanza().avanza(True)
        r = m.v["richiesta"]
        self.assertEqual((r["tipo"], r["pericolo"], p.chiamate), ("conferma", True, []))
        self.assertIn("eliminazione", r["testo"])
        self.assertEqual(r["dettagli"], ["id_: 7"])
        for sbagliata in ("sì", 1, None, "true"):
            with self.assertRaises(ErroreRisposta):
                m.avanza(sbagliata)
        self.assertEqual((m.avanza(False).v["stato"], p.chiamate, m.testi), (I.ANNULLATA, [], []))

    def test_conferma_vale_per_cio_che_si_e_visto(self):
        """Si esegue la richiesta mostrata, anche se ricalcolandola verrebbe diversa; e una volta sola."""
        p = Ponte()
        m = Macro("imposta i = 0\nmentre i < 2\n  imposta i = i + 1\n  esegui dati.elimina percorso {id_: 5}\nfine\n", p).avanza()
        self.assertEqual(len(m.v["richiesta"]["dettagli"]), 1)
        m.avanza(True)
        self.assertEqual((len(p.chiamate), m.v["stato"], m.v["richiesta"]["pericolo"]), (1, I.IN_ATTESA, True))  # stessa richiesta: si richiede

    def test_conferma_di_un_ciclo(self):
        p = Ponte()
        corpo = """imposta righe = [{id: 1, via: vero}, {id: 2, via: falso}, {id: 3, via: vero}]
per ogni r in righe
  se r.via
    esegui dati.elimina percorso {id_: r.id}
  fine
fine
esegui dati.elimina percorso {id_: 1}
"""
        m = Macro(corpo, p).avanza()
        self.assertEqual(m.v["richiesta"]["dettagli"], ["id_: 1", "id_: 3"])
        m.avanza(True)
        self.assertEqual([r["percorso"]["id_"] for _, r in p.chiamate], [1, 3])
        self.assertEqual(m.v["richiesta"]["dettagli"], ["id_: 1"])  # fuori dal ciclo si chiede di nuovo
        # con dati calcolati nel giro non si sa prima: una conferma alla volta
        p = Ponte()
        m = Macro("per ogni n in [1, 2]\n  imposta x = n + 10\n  esegui dati.elimina percorso {id_: x}\nfine\n", p).avanza()
        self.assertEqual(m.v["richiesta"]["dettagli"], ["id_: 11"])
        self.assertEqual(m.avanza(True).v["richiesta"]["dettagli"], ["id_: 12"])

    def test_conferma_per_importazioni(self):
        p = Ponte()
        m = Macro('esegui patrimonio.importa modulo {conferma: 0}\nesegui patrimonio.importa modulo {conferma: "1"}\n', p).avanza()
        self.assertEqual((len(p.chiamate), m.v["richiesta"]["pericolo"]), (1, True))

    def test_operazioni_vietate(self):
        p = Ponte()
        for op, parola in (("auth.login", "non esiste"), ("ente.crea_utente", "a mano"), ("macro.crea_esecuzione", "non esiste")):
            m = Macro(f'prova\n  esegui {op} corpo {{a: 1}}\nse errore\n  mostra "preso"\nfine\n', p).avanza()
            self.assertEqual((m.v["stato"], m.testi), (I.ERRORE, []))
            self.assertIn(parola, m.v["errore"])
        for dati in ('{password: "x"}', '{a: [{"client_secret": "x"}]}', '{"apiKey": "x"}'):
            self.assertIn("non può passare", Macro(f"esegui bozze.crea corpo {dati}\n", p).avanza().v["errore"])
        self.assertEqual(p.chiamate, [])

    def test_credenziali_nelle_risposte(self):
        p = Ponte({"dati.elenco": {"nome": "a", "token": "segreto1", "x": [{"password": "segreto2", "token_usati": 5}]}})
        m = Macro('esegui dati.elenco come r\nmostra "{{r}}"\nchiedi a testo "A"\n', p).avanza()
        self.assertNotIn("segreto", json.dumps([m.v, m.s]))
        self.assertIn("token_usati", m.testi[0])

    def test_percorso(self):
        p = Ponte(operazioni=[operazione("dati.file", percorso="/api/v1/dati/<nome>/file"), operazione("dati.albero", percorso="/api/v1/dati/<path:dove>"),
                              operazione("dati.tabella", percorso="/api/v1/x/<any(a,b):tabella>")])  # fmt: skip
        for riga in ('dati.file percorso {nome: ".."}', 'dati.file percorso {nome: "a/b"}', 'dati.file percorso {nome: "a\\nb"}', "dati.file",
                     'dati.albero percorso {dove: "a/../b"}', 'dati.albero percorso {dove: "..\\\\x"}', 'dati.tabella percorso {tabella: "c"}',
                     'dati.file percorso {nome: ""}', 'dati.file percorso {nome: [1]}', 'dati.elimina percorso {id_: "1/../2"}',
                     'dati.file percorso {nome: "x", altro: 1}'):  # fmt: skip
            m = Macro(f"esegui {riga}\n", p).avanza()
            if m.v["stato"] == I.IN_ATTESA:
                m.avanza(True)
            self.assertEqual(m.v["stato"], I.ERRORE, riga)
        self.assertEqual(p.chiamate, [])

    def test_memoria_e_giri(self):
        inizio = time.monotonic()
        for corpo, parola in (
            ('imposta t = "x"\nmentre vero\n  imposta t = t + t\nfine\n', "lungo"),
            ('imposta t = ["x"]\nmentre vero\n  imposta t = [t, t]\nfine\n', "Tropp"),
            ('imposta t = [1]\nmentre vero\n  imposta t = t + t\nfine\n', "troppo"),
            ("mentre vero\n  imposta x = 1\nfine\n", str(MAX_GIRI)),
            ("imposta n = 9\nmentre vero\n  imposta n = n * n\nfine\n", "grande"),
            ('mentre vero\n  imposta x = 1\n  mostra "' + "a" * 1000 + '"\nfine\n', "Troppi messaggi"),
            ('imposta t = "x"\nper ogni i in dividi("1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19")\n  imposta t = t + t\nfine\n'
             + "".join(f"imposta v{n} = t + {n}\n" for n in range(20)), "Troppi dati"),
        ):  # fmt: skip
            with self.subTest(corpo[:60]):
                m = Macro(corpo).avanza()
                self.assertEqual(m.v["stato"], I.ERRORE)
                self.assertIn(parola, m.v["errore"])
                with self.assertRaises(ErroreRisposta) if parola != "grande" else self.subTest():
                    m.avanza("riprova")
        self.assertLess(time.monotonic() - inizio, 30)

    def test_elenco_a_meta(self):
        """Se le righe sono più di quelle lette e la macro non guarda il totale, lo dice il motore, una volta sola."""
        p = Ponte({"dati.elenco": {"righe": [{"id": n} for n in range(1000)], "totale": 1200}})
        m = Macro('per ogni n in [1, 2]\n  esegui dati.elenco come r\nfine\nmostra "fine"\n', p).avanza()
        self.assertEqual(len([t for t in m.testi if "sono 1200, ne leggo solo 1000" in t]), 1)
        m = Macro('esegui dati.elenco come r\nmostra "{{lunghezza(r.righe)}} di {{r.totale}}"\n', p).avanza()
        self.assertEqual(m.testi, ["1000 di 1200"])
        p = Ponte({"dati.elenco": {"righe": [{"id": 1}], "totale": 1200}})  # ne voleva una
        self.assertEqual(Macro('esegui dati.elenco come r\nmostra "x"\n', p).avanza().testi, ["x"])

    def test_elenchi_lunghi_veloci(self):
        """Il costo di un'istruzione non dipende da quanto è già in memoria."""
        grande = [{"id": n, "nome": "x" * 60, "a": n, "b": None, "c": "y" * 40} for n in range(5000)]
        m = Macro("esegui dati.elenco come tutto\nimposta scelti = []\nper ogni r in tutto\n  imposta k = r.id * 2\n  se k > 100\n"
                  "    imposta scelti = scelti + [{id: k}]\n  fine\nfine\nmostra testo(lunghezza(scelti))\n", Ponte({"dati.elenco": grande}))  # fmt: skip
        inizio = time.monotonic()
        self.assertEqual(m.avanza(secondi=60).testi, ["4949"])
        self.assertLess(time.monotonic() - inizio, 8)
        self.assertEqual(sorted(m.s["pila"][0]["pesi"]), ["k", "r", "scelti", "tutto"])

    def test_dichiarazioni(self):
        m = Macro("esegui bozze.crea corpo {importo: 1, dichiara_congruita: vero}\n").avanza()
        self.assertIn("dichiarazione della persona", m.v["errore"])
        self.assertEqual(Macro("esegui bozze.crea corpo {dichiara_congruita: falso}\n").avanza().v["stato"], I.CONCLUSA)

    def test_scrittura_interrotta(self):
        """Prima di una scrittura lo stato è salvato «in corso»: se il processo cade non si ripete da sola."""
        p = Ponte({"bozze.crea": {"id": 9}})
        m = Macro('esegui bozze.crea corpo {n: 1} come b\nmostra "id {{b.id}}"\nesegui dati.elenco\n', p).avanza()
        self.assertEqual(len(p.salvataggi), 2)  # prima e dopo la scrittura; le letture non salvano
        vista, interno = p.salvataggi[0]
        self.assertEqual(interno["in_corso"]["operazione"], "bozze.crea")
        for scelta, chiamate, testo in (("ripeti", 1, "id 9"), ("salta", 0, "id ")):
            p.chiamate.clear()
            m.v, m.s = json.loads(json.dumps([vista, interno]))
            I.Interprete(m.v, m.s, p).interrotta()
            self.assertEqual((m.v["stato"], m.v["richiesta"]["dettagli"]), (I.DA_VERIFICARE, ["n: 1"]))
            m.avanza()
            self.assertEqual((m.v["stato"], p.chiamate), (I.DA_VERIFICARE, []))
            with self.assertRaises(ErroreRisposta):
                m.avanza(True)
            for vecchia in (None, "altra"):  # un'altra finestra che non ha visto questa domanda
                with self.assertRaises(ErroreRisposta):
                    m.avanza(scelta, id=vecchia)
            m.avanza(scelta)
            self.assertEqual((m.v["stato"], m.testi, len([c for c in p.chiamate if c[0] == "bozze.crea"])), (I.CONCLUSA, [testo], chiamate))

    def test_risposta_enorme_dopo_una_scrittura(self):
        m = Macro("esegui bozze.crea come b\n", Ponte({"bozze.crea": {"t": ["x" * 1000] * 5000}})).avanza()
        self.assertIn("fatto, ma", m.v["errore"])
        with self.assertRaises(ErroreRisposta):  # riprovare la rifarebbe
            m.avanza("riprova")


class Controllo(unittest.TestCase):
    CATALOGO = Catalogo([operazione("dati.elenco", parametri=[Campo("q"), Campo("stato", False, "scelta", ["a", "b"])]),
                         operazione("dati.crea", "POST", corpo=[Campo("nome", True), Campo("note")]),
                         operazione("dati.elimina", "DELETE", "/api/v1/dati/<int:id_>"), operazione("ente.crea_utente", "POST"),
                         operazione("dati.carica", "POST", file=[Campo("file", True)])])  # fmt: skip

    def _problemi(self, corpo, testa=TESTA):
        _, x = controlla_testo(testa + corpo, self.CATALOGO, {}, {"strumenti.macro", "patrimonio.sedi"})
        return [p.messaggio for p in x if not p.avviso]

    def test_giusta(self):
        self.assertEqual(self._problemi("""chiedi q testo "Q"
esegui dati.elenco parametri {q: q, stato: "a"} come r
per ogni x in r.righe
  imposta ultimo = x
fine
se vero
  imposta z = 1
altrimenti
  imposta z = 2
fine
scegli s "S" da r.righe etichetta "{{voce.nome}} {{z}}"
tabella r.righe colonne {"A": "a", "B": "{{voce.b}}"}
attendi dati.elenco come l finche l.ok
prova
  esegui dati.elimina percorso {id_: ultimo.id}
se errore
  mostra errore.messaggio
fine
"""), [])  # fmt: skip

    def test_sbagliate(self):
        for riga, parola in (('mostra "{{x}}"', "«x» non ha ancora"), ("esegui dati.elenc", "dati.elenco"), ("esegui ente.crea_utente", "a mano"),
                             ("esegui auth.login", "accesso"), ("esegui dati.crea", "manca «corpo"), ("esegui dati.crea corpo {note: 1}", "manca «nome»"),
                             ("esegui dati.crea corpo {nome: 1, nota: 2}", "«note»"), ("esegui dati.elimina", "manca «id_»"),
                             ("esegui dati.elimina percorso {id: 1}", "«id_»"), ('esegui dati.elenco parametri {stato: "c"}', "non è un valore"),
                             ('esegui dati.elenco corpo {a: 1}', "non riceve"), ('apri "patrimonio.sed"', "patrimonio.sedi"),
                             ("chiama prova.altra", "non esiste"), ("attendi dati.crea corpo {nome: 1} come x finche vero", "solo una lettura"),
                             ("esegui dati.carica", "«file"), ('mostra "{{voce.a}}"', "voce")):  # fmt: skip
            with self.subTest(riga):
                x = self._problemi(riga + "\n")
                self.assertTrue(any(parola in p for p in x), x)
        self.assertTrue(any("La pagina" in p for p in self._problemi('mostra "x"\n', TESTA.replace("strumenti.macro", "strumenti.macr"))))
        # solo per alcuni gruppi
        self.assertEqual(analizza(TESTA + "gruppi amministrativi, rup\n" + 'mostra "x"\n')[0].gruppi, ["AMMINISTRATIVI", "RUP"])
        with self.assertRaises(ErroreSintassi):
            analizza(TESTA + 'gruppi "amministrativi"\nmostra "x"\n')


class Predefinite(unittest.TestCase):
    def test_file_del_programma(self):
        """Ogni file .aura del repository si legge e supera il controllo; i codici non si ripetono."""
        catalogo, pagine = dal_file(), set(P.pagine())
        note = {c: x.procedura for c, x in P.predefinite().items()}
        codici = []
        for f in sorted(P.PREDEFINITE.glob("*.aura")):
            procedure, problemi = controlla_testo(f.read_text(encoding="utf-8"), catalogo, note, pagine)
            self.assertEqual([f"{f.name}:{x.riga} {x.messaggio}" for x in problemi if not x.avviso], [])
            codici += [p.codice for p in procedure]
        self.assertEqual(len(codici), len(set(codici)))
        self.assertTrue(codici)

    def test_per_pagina(self):
        d = {"1": ["a.b#c#d"], "2": ["a.b#d"], "3": ["a.b#c"], "4": ["a.b"], "5": ["a"]}
        for togli, atteso in (("", "1"), ("1", "2"), ("12", "3"), ("123", "4"), ("1234", "5")):
            nomi = [k for k in d if k not in togli]
            self.assertEqual(P.per_pagina(nomi, "a.b#c#d", d.__getitem__), [atteso])
        self.assertEqual(P.per_pagina(list(d), "z.b", d.__getitem__), [])

    def test_guida(self):
        """Gli esempi completi della guida sono macro valide (quelli da eseguire li prova api/tests/test_macro_api.py)."""
        testo = (Path(P.__file__).parent / "guida.md").read_text(encoding="utf-8")
        esempi = re.findall(r"```aura\n(.*?)```", testo, re.S)
        self.assertGreater(len(esempi), 6)
        for e in esempi:
            _, problemi = controlla_testo(e, dal_file(), {}, set(P.pagine()))
            self.assertEqual([str(x) for x in problemi], [], e[:80])


if __name__ == "__main__":
    unittest.main()
