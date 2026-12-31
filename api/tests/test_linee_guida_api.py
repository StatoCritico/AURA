"""Atti → Linee guida via HTTP con i passi del worker: regole proposte da un documento, approvazione a mano, modifica che riporta in bozza,
controllo di un .docx, copia con le revisioni di Word, elenco, permessi.
    cd api/tests && python test_linee_guida_api.py
"""

from __future__ import annotations

import io
import unittest

from aiuti_documentali import Documentali
from docx import Document

from common.linee_guida import word
from common.versioni import testo_docx

API = "/api/v1/linee-guida"
PROCEDURA = "Procedura per i pagamenti\nI pagamenti si eseguono in 30 giorni dalla fattura.\nIl foro competente è quello di Esempio.\n".encode()
FRASE = "Il pagamento avviene in 60 giorni dalla fattura."


def _docx():
    d = Document()
    d.add_paragraph("Capitolato di prova")
    d.add_paragraph(FRASE)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def _modello(sistema, testo):
    if "Ricava le regole" in testo:
        return {"regole": [{"tema": "Pagamento", "posizione": "30 giorni dalla fattura", "frase": "I pagamenti si eseguono in 30 giorni dalla fattura."},
                           {"tema": "Foro", "posizione": "Foro di Esempio", "frase": "Il foro competente è quello di Esempio."}]}  # fmt: skip
    if "Tema: Pagamento" in testo:
        return {"esito": "non_conforme", "frase": FRASE, "motivo": "60 giorni invece di 30", "testo_proposto": FRASE.replace("60", "30")}
    return {"esito": "assente", "motivo": "Non se ne parla", "testo_proposto": "Il foro competente è quello di Esempio."}


class LineeGuida(Documentali):
    def _approvata(self, c):
        x = self.file(c, f"{API}/da-documento", ("procedura.txt", PROCEDURA), titolo="Capitolati")
        self.assertEqual(x["stato"], "in_lettura")
        self.llm.risposta = _modello
        self.worker()
        return self.ok(c.get(f"{API}/{x['id']}"))

    def test_flusso(self):
        c = self.client()
        x = self._approvata(c)
        self.assertEqual((x["stato"], [r["tema"] for r in x["regole"]], [r["trovata"] for r in x["regole"]]), ("bozza", ["Pagamento", "Foro"], [True, True]))
        base = f"{API}/{x['id']}"
        documento = {"file": (io.BytesIO(_docx()), "capitolato.docx")}
        r = c.post(f"{base}/revisioni", data=documento, content_type="multipart/form-data")
        self.assertEqual(r.status_code, 409)  # in bozza non si usa
        x = self.ok(c.post(f"{base}/approva"))
        self.assertEqual((x["stato"], x["versione"], len(x["versioni"])), ("approvata", 1, 1))
        # salvare senza cambiare le regole non toglie l'approvazione; cambiarle sì
        self.assertEqual(self.ok(c.put(base, json={"regole": x["regole"], "titolo": "Capitolati di prova"}))["stato"], "approvata")
        regole = [dict(r) for r in x["regole"]]
        regole[0]["inaccettabile"] = "Oltre 30 giorni"
        self.assertEqual(self.ok(c.put(base, json={"regole": regole}))["stato"], "bozza")
        x = self.ok(c.post(f"{base}/approva"))
        self.assertEqual([v["numero"] for v in x["versioni"]], [2, 1])

        r = self.file(c, f"{base}/revisioni", ("capitolato.docx", _docx()))
        self.worker()
        r = self.ok(c.get(f"{API}/revisioni/{r['id']}"))
        self.assertEqual((r["stato"], [e["esito"] for e in r["esiti"]], [e["nel_word"] for e in r["esiti"]]),
                         ("completata", ["non_conforme", "assente"], [word.REVISIONE, word.ELENCO]))  # fmt: skip
        self.assertIn("Oltre 30 giorni", "".join(self.llm.richieste))
        qui = f"{API}/revisioni/{r['id']}"
        pagamento, foro = (e["regola"]["id"] for e in r["esiti"])
        self.assertEqual(self.ok(c.get(f"{qui}/esiti/{pagamento}/estratto"))["frase"], FRASE)
        copia = c.get(f"{qui}/word")
        self.assertEqual(copia.status_code, 200)
        self.assertEqual(word.dopo(copia.data, accetta=False), testo_docx(_docx()))
        self.assertEqual(word.dopo(copia.data, accetta=True), testo_docx(_docx()).replace("60", "30"))
        self.ok(c.put(f"{qui}/esiti/{pagamento}", json={"scartata": True}))
        self.ok(c.put(f"{qui}/esiti/{foro}", json={"testo_proposto": "Foro di Esempio."}))
        copia = c.get(f"{qui}/word").data
        self.assertEqual(word.dopo(copia, accetta=True), testo_docx(_docx()))  # proposta scartata: il testo non cambia
        self.assertEqual(c.get(f"{qui}/esporta?formato=xlsx").status_code, 200)

        # la linea guida eliminata lascia le revisioni fatte
        self.assertEqual(c.delete(base).status_code, 204)
        self.assertEqual(self.ok(c.get(qui))["linea_guida"], "Capitolati di prova")
        self.assertEqual(c.delete(qui).status_code, 204)

    def test_modello_fermo_e_ripresa(self):
        c = self.client()
        self.llm.risposta = lambda s, t: RuntimeError("fermo")
        x = self.file(c, f"{API}/da-documento", ("procedura.txt", PROCEDURA), titolo="Capitolati")
        self.worker()
        self.assertEqual(self.ok(c.get(f"{API}/{x['id']}"))["stato"], "errore")
        self.ok(c.put(f"{API}/{x['id']}", json={"regole": [{"tema": "Pagamento", "posizione": "30 giorni"}]}))
        self.ok(c.post(f"{API}/{x['id']}/approva"))
        r = self.file(c, f"{API}/{x['id']}/revisioni", ("capitolato.docx", _docx()))
        self.worker()
        qui = f"{API}/revisioni/{r['id']}"
        r = self.ok(c.get(qui))
        self.assertEqual((r["stato"], r["esiti"][0]["stato"]), ("completata", "errore"))  # lo dice, non inventa un esito
        self.llm.risposta = _modello
        self.ok(c.post(f"{qui}/riprendi"), 202)
        self.worker()
        self.assertEqual(self.ok(c.get(qui))["conteggi"]["non_conforme"], 1)

    def test_permessi_e_riprendi_versione(self):
        c, lettore, luca = self.client(), self.client("lettore"), self.client("luca")
        x = self.ok(c.post(API, json={"titolo": "Polizze"}), 201)
        base = f"{API}/{x['id']}"
        self.assertEqual(c.post(f"{base}/approva").status_code, 422)  # senza regole
        self.ok(c.put(base, json={"regole": [{"tema": "Escussione", "posizione": "A semplice richiesta"}]}))
        self.assertEqual(lettore.post(f"{base}/approva").status_code, 403)
        self.assertEqual(len(self.ok(lettore.get(base))["regole"]), 1)
        self.ok(c.post(f"{base}/approva"))
        self.ok(c.put(base, json={"regole": [{"tema": "Altro", "posizione": "Altro"}]}))
        x = self.ok(c.post(f"{base}/versioni/1/riprendi"))
        self.assertEqual((x["stato"], x["regole"][0]["tema"]), ("bozza", "Escussione"))
        self.ok(c.post(f"{base}/approva"))
        r = self.file(c, f"{base}/revisioni", ("polizza.txt", b"Polizza di prova con testo sufficiente."))
        self.assertEqual(luca.get(f"{API}/revisioni/{r['id']}").status_code, 404)  # il controllo è di chi lo chiede
        self.ok(c.post(f"{API}/revisioni/{r['id']}/annulla"))
        self.worker()
        self.assertEqual(self.ok(c.get(f"{API}/revisioni/{r['id']}"))["stato"], "annullata")
        self.assertEqual(c.get(f"{API}/revisioni/{r['id']}/word").status_code, 422)


if __name__ == "__main__":
    unittest.main()
