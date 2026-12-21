# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AUSL della Romagna – AURA
"""Portale FINTO dell'Agenzia per i test: imita la struttura ipotizzata (SISTER) e quella vista
nella ricognizione del 19/12/2026 (Consultazione personale). Serve in HTTPS su 127.0.0.1;
Chromium vi arriva con --host-resolver-rules, così il servizio usa gli indirizzi VERI di
portale.py senza mai uscire verso i siti dell'Agenzia."""

from __future__ import annotations

import html
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

COOKIE = "ade_sessione"

PROVINCE_SISTER = [("RA", "RAVENNA Territorio"), ("FC", "FORLI' Territorio"), ("RN", "RIMINI Territorio")]
COMUNI_SISTER = {
    "RA": [("H199#RAVENNA#0#0", "RAVENNA"), ("C553#CERVIA#0#0", "CERVIA")],
    "FC": [("D704#FORLI'#0#0", "FORLI'"), ("C573#CESENA#0#0", "CESENA")],
    "RN": [("H294#RIMINI#0#0", "RIMINI")],
}
IMMOBILI_PERSONALI = {
    "RAVENNA": [
        ("100001#100001#F#12#345#H199##1# #RAVENNA", "F", "Via Roma 1"),
        ("538680#538680#T#20#55#H199### #RAVENNA", "T", "Terreno"),
    ],
    "RIMINI": [("600001#600001#F#3#99#H294##4# #RIMINI", "F", "Via Marina 4")],
}


def _pagina(titolo: str, corpo: str, script: str = "") -> bytes:
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'><title>" + html.escape(titolo) + "</title>"
        "<style>body{font-family:sans-serif;font-size:16px} input,button,select{font-size:16px;margin:4px}</style>"
        + ("<script>" + script + "</script>" if script else "")
        + "</head><body>" + corpo + "</body></html>"
    ).encode("utf-8")


def pdf(testo: str) -> bytes:
    return ("%PDF-1.4\n% " + testo + "\n%%EOF\n").encode("utf-8")


class Stato:
    def __init__(self):
        self.blocco = threading.Lock()
        self.richieste: dict[str, tuple[str, str]] = {}
        self.n = 0
        self.codici_ricevuti: list[str] = []
        self.logout = 0
        self.chiusure_sister = 0
        self.esci_sister = 0
        self.ultima_provincia = "RAVENNA"
        self.elaborazione_una_volta = True
        self.check_viste: dict[str, int] = {}
        self.visite: list[str] = []
        self.per_conto_di = ""
        # 21/12/2026: denominazioni dell'ente (omonimi) → immobili per provincia; vuoto = nessun elenco di omonimi
        self.omonimi: dict[str, dict] = {}
        self.omonimo = ""  # 21/12/2026: «Stai operando per conto di …» (incaricato di un ente), vuoto = no
        self.ritardo_omonimi_s = 0.0  # portale lento tra nota informativa, Omonimi e Province (19/12/2026)


class Gestore(BaseHTTPRequestHandler):
    stato: Stato

    def log_message(self, *a):  # silenzio
        pass

    # ---------------------------------------------------------------- utilità
    def _host(self) -> str:
        return (self.headers.get("Host") or "").split(":")[0]

    def _autenticato(self) -> bool:
        return f"{COOKIE}=ok" in (self.headers.get("Cookie") or "")

    def _invia(self, corpo: bytes, tipo="text/html; charset=utf-8", codice=200, extra=None):
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def _vai(self, dove: str, extra=None):
        self.send_response(302)
        self.send_header("Location", dove)
        self.send_header("Content-Length", "0")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _allegato(self, dati: bytes, nome: str, tipo="application/pdf"):
        self._invia(dati, tipo, extra={"Content-Disposition": f'attachment; filename="{nome}"'})

    def do_GET(self):
        self._gestisci("GET", {})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        corpo = self.rfile.read(n).decode("utf-8") if n else ""
        self._gestisci("POST", {k: v[0] for k, v in parse_qs(corpo, keep_blank_values=True).items()})

    def _gestisci(self, metodo: str, dati_post: dict):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
        q.update(dati_post)
        host = self._host()
        self.stato.visite.append(f"{metodo} {host}{u.path}")
        try:
            if host.startswith("iampe."):
                return self._iampe(u.path, q)
            if host.startswith("portale."):
                return self._portale(u.path, q)
            if host.startswith("sister"):
                return self._sister(u.path, q)
            if host.startswith("telematici."):
                return self._telematici(u.path, q)
        except BrokenPipeError:
            return
        self._invia(_pagina("Non trovato", "<h1>404</h1>"), codice=404)

    # ------------------------------------------------------------------ accesso
    def _iampe(self, percorso: str, q: dict):
        if percorso == "/sam/UI/Login":
            return self._invia(_pagina("Agenzia delle Entrate - Accesso", """
                <div role="tablist"><button role="tab" id="tab-1">SPID</button><button role="tab" id="tab-2">CIE</button></div>
                <h1>Accedi all'area riservata</h1>
                <form method="post" action="/sam/UI/Login/accedi">
                  <label>Codice fiscale <input id="codice" name="codice" type="text"></label>
                  <button id="accedi" type="submit">Entra con SPID</button>
                </form>"""))
        if percorso == "/sam/UI/Login/accedi":
            with self.stato.blocco:
                self.stato.codici_ricevuti.append(q.get("codice", ""))
            return self._vai(
                "https://portale.agenziaentrate.gov.it/PortaleWeb/home",
                {"Set-Cookie": f"{COOKIE}=ok; Domain=agenziaentrate.gov.it; Path=/; Secure"},
            )
        if percorso == "/sam/UI/Logout":
            with self.stato.blocco:
                self.stato.logout += 1
            return self._invia(
                _pagina("Uscita", "<p>Sei uscito.</p>"),
                extra={"Set-Cookie": f"{COOKIE}=; Domain=agenziaentrate.gov.it; Path=/; Max-Age=0; Secure"},
            )
        return self._invia(_pagina("?", "?"), codice=404)

    def _portale(self, percorso: str, q: dict):
        if not self._autenticato():
            return self._vai("https://iampe.agenziaentrate.gov.it/sam/UI/Login?realm=/agenziaentrate")
        if percorso == "/PortaleWeb/home":
            return self._invia(_pagina("Area riservata", """
                <h1>La tua area riservata</h1>""" + (f"""
                <div><h2>Ciao, ROSSI MARIO</h2><p>Stai operando per conto di {html.escape(self.stato.per_conto_di)}</p></div>"""
                if self.stato.per_conto_di else "") + """
                <p><a id="sister" href="https://sister3.agenziaentrate.gov.it/Servizi/scelta">SISTER</a></p>
                <p><a id="personale" href="https://telematici.agenziaentrate.gov.it/Servizi/Dispatcher?type=D&func=TCP&menu=AGT">Consultazione personale</a></p>"""))
        return self._invia(_pagina("?", "?"), codice=404)

    # -------------------------------------------------------------------- SISTER
    def _sister(self, percorso: str, q: dict):
        if percorso == "/Servizi/CloseSessionsSis":
            with self.stato.blocco:
                self.stato.chiusure_sister += 1
            return self._invia(_pagina("SISTER", "<p>Sessioni chiuse</p>"))
        if not self._autenticato():
            return self._invia(_pagina("SISTER", "<p>Sessione scaduta. Effettua nuovamente l'accesso.</p>"))
        if percorso == "/Servizi/scelta":
            return self._invia(_pagina("SISTER - Scelta convenzione", """
                <form action="/Servizi/" method="get"><select name="conv" id="conv">
                <option value="1">AUSL DELLA ROMAGNA</option><option value="2">ALTRA CONVENZIONE</option></select>
                <input type="submit" id="conferma" value="Conferma"></form>"""))
        if percorso in ("/Servizi/", "/Servizi"):
            return self._invia(_pagina("SISTER", """
                <a href="/Visure/SceltaServizio.do?tipo=/T/TM/VCVC_">Consultazioni e certificazioni</a>
                <a href="/Servizi/Esci" id="esci">Esci</a>"""))
        if percorso == "/Servizi/Esci":
            with self.stato.blocco:
                self.stato.esci_sister += 1
            return self._invia(_pagina("SISTER", "<p>Uscita da SISTER</p>"))
        if percorso == "/Visure/SceltaServizio.do":
            tipo = q.get("tipo", "")
            opzioni = "".join(f"<option value='{v}'>{html.escape(t)}</option>" for v, t in PROVINCE_SISTER)
            return self._invia(_pagina("SISTER - Visure", f"""
                <form action="/Visure/Provincia.do" method="get">
                <input type="hidden" name="tipo" value="{html.escape(tipo)}">
                <select name="listacom"><option value="">Scegli</option>{opzioni}</select>
                <input type="submit" value="Applica"></form>"""))
        if percorso == "/Visure/Provincia.do":
            return self._invia(_pagina("SISTER - Ricerca", f"""
                <a href="/Visure/Immobile.do?tipo={html.escape(q.get('tipo', ''))}&prov={html.escape(q.get('listacom', ''))}">Immobile</a>"""))
        if percorso == "/Visure/Immobile.do":
            comuni = "".join(f"<option value='{v}'>{html.escape(t)}</option>" for v, t in COMUNI_SISTER.get(q.get("prov", ""), []))
            return self._invia(_pagina("SISTER - Immobile", f"""
                <form action="/Visure/Ricerca.do" method="get">
                <input type="hidden" name="tipo" value="{html.escape(q.get('tipo', ''))}">
                <select name="tipoCatasto"><option value="T">Terreni</option><option value="F">Fabbricati</option></select>
                <select name="denomComune">{comuni}</select>
                <input name="foglio"><input name="particella1"><input name="subalterno1">
                <input type="submit" name="scelta" value="Ricerca"></form>"""))
        if percorso == "/Visure/Ricerca.do":
            if q.get("particella1") == "999":
                return self._invia(_pagina("SISTER", "<p>NESSUNA CORRISPONDENZA TROVATA</p>"))
            imm = f"{q.get('denomComune','').split('#')[0]}|{q.get('tipoCatasto')}|{q.get('foglio')}|{q.get('particella1')}|{q.get('subalterno1','')}"
            righe = "".join(
                f"<tr><td><input type='radio' name='imm' value='{html.escape(imm)}|{s}'></td><td>{q.get('foglio')}</td><td>{q.get('particella1')}</td><td>{s}</td></tr>"
                for s in ([q.get("subalterno1")] if q.get("subalterno1") else ["5", "6"])
            )
            tipo = q.get("tipo", "")
            if "VCVC" in tipo:
                bottoni = "<input type='submit' value='Visura per immobile' formaction='/Visure/Opzioni.do'>"
            elif "VPVP" in tipo:
                bottoni = "<input type='submit' value='Planimetrie' formaction='/Visure/Planimetrie.do'>"
            elif "VMVM" in tipo:
                bottoni = "<input type='submit' value='Visura di mappa' formaction='/Visure/Mappa.do'>"
            else:
                bottoni = "<p>Servizio non abilitato per la convenzione</p>"
            return self._invia(_pagina("SISTER - Elenco immobili", f"""
                <form method="get"><table class="listaIsp4"><tr><th></th><th>Foglio</th><th>Particella</th><th>Sub</th></tr>{righe}</table>
                {bottoni}</form>"""))
        if percorso == "/Visure/Opzioni.do":
            return self._invia(_pagina("SISTER - Visura per immobile", f"""
                <form action="/Visure/Inoltra.do" method="get"><input type="hidden" name="imm" value="{html.escape(q.get('imm',''))}">
                <label><input type="radio" name="tipoVisura" value="A">Attuale</label>
                <label><input type="radio" name="tipoVisura" value="S">Storica</label>
                <select name="formato"><option value="PDF">PDF</option><option value="XML">XML</option></select>
                <input type="submit" value="Inoltra"></form>"""))
        if percorso == "/Visure/Inoltra.do":
            imm, tv, fm = q.get("imm", ""), q.get("tipoVisura", ""), q.get("formato", "")
            if fm == "XML":
                dati = f"<?xml version='1.0'?><visura tipo='{tv}' immobile='{html.escape(imm)}'/>".encode()
                return self._allegato(dati, "visura.xml", "application/xml")
            return self._allegato(pdf(f"visura {tv} {imm}"), "visura.pdf")
        if percorso == "/Visure/Planimetrie.do":
            imm = html.escape(q.get("imm", ""))
            return self._invia(_pagina("SISTER - Planimetrie", f"""
                <input type="checkbox" name="dichiarazione">Dichiaro
                <p><a href="/Visure/Pl.do?n=1&imm={imm}">Planimetria 1</a></p>
                <p><a href="/Visure/Pl.do?n=2&imm={imm}">Planimetria 2</a></p>"""))
        if percorso == "/Visure/Pl.do":
            return self._allegato(pdf(f"planimetria {q.get('n')} {q.get('imm')}"), f"pl{q.get('n')}.pdf")
        if percorso == "/Visure/Mappa.do":
            return self._allegato(pdf(f"mappa {q.get('imm')}"), "mappa.pdf")
        return self._invia(_pagina("?", "?"), codice=404)

    # ------------------------------------------------------ Consultazione personale
    def _telematici(self, percorso: str, q: dict):
        if not self._autenticato():
            return self._vai("https://iampe.agenziaentrate.gov.it/sam/UI/Login?realm=/agenziaentrate")
        base = "/territorio/consultazioni/"
        if percorso == "/Servizi/Dispatcher":
            return self._vai(base + "Avviso.do")
        if percorso == base + "Avviso.do":
            return self._invia(_pagina("Nota informativa", f"""
                <p>Visura telematica esente al titolare di diritti reali. Documenti solo in PDF.</p>
                <form action="{base}Omonimi.do" method="post"><input type="submit" value="Conferma lettura"></form>"""))
        if percorso in (base + "Omonimi.do", base + "ElencoOmonimi.do") and self.stato.ritardo_omonimi_s:
            time.sleep(self.stato.ritardo_omonimi_s)
        if percorso == base + "Omonimi.do" and self.stato.omonimi:
            # come la pagina reale del 21/12/2026 (incaricato di un ente): un pulsante «Ricerca» per denominazione
            righe = "".join(f"""<tr><td>01234567890</td><td>{html.escape(n)}</td><td>CITTA (XX)</td>
                <td><button data-toggle="modal" data-target="#modal-spinner" name="submit" value="Ricerca" type="submit"
                onclick='add_omonimoSel("{900 + i}~0~{html.escape(n)}~CITTA (XX)~01234567890")'>Ricerca</button></td></tr>"""
                for i, n in enumerate(self.stato.omonimi))
            return self._invia(_pagina("Consultazioni personali ‐ Omonimi", f"""
                <form name="ElencoOmonimiForm" id="form_elenco_omonimi" method="post" action="{base}ElencoOmonimi.do">
                <input type="hidden" name="tipoCons" value="PNF"><input type="hidden" name="omonimoSel" id="omonimoSel">
                <table><thead><tr><th>Codice Fiscale</th><th>Denominazione</th><th>Sede</th><th>Azioni</th></tr></thead>
                <tbody>{righe}</tbody></table></form>""",
                "function add_omonimoSel(v) { document.getElementById('omonimoSel').value = v; }"))
        if percorso == base + "Omonimi.do":
            return self._invia(_pagina("Omonimi", f"""
                <form action="{base}ElencoOmonimi.do" method="post" name="ElencoOmonimiForm" id="form_elenco_omonimi">
                <input type="hidden" name="tipoCons" value="P">
                <button type="submit" name="submit" title="Ricerca province" value="Ricerca" onclick="return true;">
                <span class="icona"></span></button></form>"""))  # come la pagina reale del 20/12/2026: <button>, nessun elenco di omonimi
        if percorso == base + "ElencoOmonimi.do":
            if self.stato.omonimi:
                parti = (q.get("omonimoSel") or "").split("~")
                self.stato.omonimo = parti[2] if len(parti) > 2 else ""
            immobili = self.stato.omonimi.get(self.stato.omonimo, {}) if self.stato.omonimi else IMMOBILI_PERSONALI
            righe = "".join(f"""<tr><td>{p}</td><td>1</td><td>1</td>
                <td><form action="{base}ElencoImmobili.do" method="post"><input type="hidden" name="prov" value="{p}">
                <input type="submit" value="Ricerca" title="Immobili ricadenti nella provincia selezionata"></form></td>
                <td><form action="{base}RichiestaVisura.do" method="post"><input type="hidden" name="tipo" value="soggetto sintetica {p} {html.escape(self.stato.omonimo)}">
                <button type="submit" name="submit" value="Visura per Soggetto Sintetica">Sintetica</button></form></td></tr>"""
                for p in immobili)
            return self._invia(_pagina("Province", f"""
                <input type="button" value="Documenti richiesti">
                <table><caption>Elenco Province</caption><tr><th>Provincia</th><th>Fabbricati</th><th>Terreni</th><th>Immobili</th></tr>{righe}</table>"""))
        if percorso == base + "ElencoImmobili.do":
            prov = q.get("prov") or self.stato.ultima_provincia
            self.stato.ultima_provincia = prov
            # 21/12/2026: come la pagina reale, prima del «Seleziona» c'è «Ispezione ipotecaria» con un solo argomento
            righe = "".join(f"""<tr><td>{html.escape(ind)}</td><td>{v.split('#')[3]}</td><td>{v.split('#')[4]}</td><td>{v.split('#')[7]}</td>
                <td><button type="submit" name="submit" value="Ispezione Ipotecaria" onclick='setHiddenFields("{html.escape(v)}")'>Ricerca</button></td>
                <td><input type="button" value="Seleziona" onclick='setHiddenFields("{html.escape(v)}","{c}")'></td></tr>"""
                for v, c, ind in (self.stato.omonimi.get(self.stato.omonimo, {}) if self.stato.omonimi
                                  else IMMOBILI_PERSONALI).get(prov, []))
            script = """function setHiddenFields(v, c) {
                document.querySelectorAll('input[name=visImmSel]').forEach(e => e.value = v);
                document.getElementById('bv1').disabled = document.getElementById('bv2').disabled = (c !== 'F');
                document.getElementById('bm1').disabled = document.getElementById('bm2').disabled = (c !== 'T');
                document.getElementById('modal_vis').style.display = 'block';
            }
            function setiddenFormatoPl(t, f) {
                document.getElementById('formatoPl').value = t + f;
                document.getElementById('form_pl').submit();
            }"""
            return self._invia(_pagina("Consultazioni personali ‐ Immobili del soggetto", f"""
                <form id="elenco_immobili" name="ElencoImmobiliForm" action="{base}ElencoImmobili.do" method="post">
                <input type="hidden" name="visImmSel"><table><tr><th>Indirizzo</th><th>Foglio</th><th>Particella</th><th>Sub</th><th></th></tr>{righe}</table></form>
                <div id="modal_vis" style="display:none;border:1px solid #000;padding:8px">
                  <form action="{base}VisuraImmobile.do" method="post"><input type="hidden" name="visImmSel">
                    <input type="submit" value="Ricerca" title="Consente di richiedere la visura attuale o la visura storica dell'immobile"></form>
                  <form id="form_pl" action="{base}Planimetria.do" method="post"><input type="hidden" name="visImmSel"><input type="hidden" id="formatoPl" name="formatoPl"></form>
                  <button id="bv1" onclick="setiddenFormatoPl('P','A3')">Stampa A3</button>
                  <button id="bv2" onclick="setiddenFormatoPl('P','A4')">Stampa A4</button>
                  <button id="bm1" onclick="setiddenFormatoPl('M','A3')">Stampa A3</button>
                  <button id="bm2" onclick="setiddenFormatoPl('M','A4')">Stampa A4</button>
                </div>""", script))
        if percorso == base + "VisuraImmobile.do":
            v = html.escape(q.get("visImmSel", ""))
            return self._invia(_pagina("Visura per immobile", f"""
                <form name="VisuraImmobileForm" action="{base}RichiestaVisura.do" method="post">
                <input type="hidden" name="visImmSel" value="{v}">
                <input id="giorno_da" name="ggDal"><input id="mese_da" name="mmDal"><input id="anno_da" name="annoDal">
                <input type="submit" name="tipo" value="Attuale"><input type="submit" name="tipo" value="Storica Analitica">
                <input type="submit" name="tipo" value="Storica Sintetica"><input type="submit" name="tipo" value="Indietro"></form>"""))
        if percorso in (base + "RichiestaVisura.do", base + "Planimetria.do"):
            tipo = q.get("tipo") or ("planimetria " + q.get("formatoPl", ""))
            with self.stato.blocco:
                self.stato.n += 1
                ident = str(1000 + self.stato.n)
                self.stato.richieste[ident] = (tipo, q.get("visImmSel", ""))
            return self._vai(f"/territorio/CheckRichiesta?par=VP&idRichiesta={ident}&valRip=&uffSIT=1")
        if percorso == "/territorio/CheckRichiesta":
            ident = q.get("idRichiesta", "")
            with self.stato.blocco:
                viste = self.stato.check_viste.get(ident, 0)
                self.stato.check_viste[ident] = viste + 1
                tipo = self.stato.richieste.get(ident, ("", ""))[0]
            if tipo.startswith("planimetria") and viste == 0 and self.stato.elaborazione_una_volta:
                return self._invia(_pagina("Consultazione Richieste", "<p>Richiesta in elaborazione, attendere.</p>"))
            return self._invia(_pagina("Consultazione Richieste", f"""
                <p>Il documento richiesto è pronto. Resterà disponibile per una settimana nella sezione Documenti richiesti</p>
                <form id="form_richieste" name="IndietroStampaForm" action="{base}ConsultazioneRichieste.do" method="post">
                <input type="hidden" name="idRichiesta" value="{ident}"><input type="hidden" name="indietroFlag" value="">
                <button type="submit" name="metodo" value="Apri">Apri</button>
                <button type="submit" name="metodo" value="Salva">Salva</button>
                <button type="submit" name="submit" onclick="this.form.action='{base}IndietroStampa.do'">Indietro</button>
                </form>"""))
        if percorso == base + "ConsultazioneRichieste.do":
            tipo, v = self.stato.richieste.get(q.get("idRichiesta", ""), ("?", "?"))
            return self._allegato(pdf(f"{tipo} {v} metodo={q.get('metodo')}"), f"DOC_{q.get('idRichiesta')}.pdf")
        if percorso == base + "IndietroStampa.do":
            return self._vai(base + "ElencoImmobili.do")
        return self._invia(_pagina("?", "?"), codice=404)


class PortaleFinto:
    def __init__(self, cartella: Path):
        self.stato = Stato()
        certificato, chiave = cartella / "cert.pem", cartella / "key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2",
             "-subj", "/CN=agenziaentrate.gov.it", "-keyout", str(chiave), "-out", str(certificato)],
            check=True, capture_output=True,
        )
        gestore = type("G", (Gestore,), {"stato": self.stato})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), gestore)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certificato, chiave)
        self.server.socket = ctx.wrap_socket(self.server.socket, server_side=True)
        self.porta = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def argomenti_browser(self) -> list[str]:
        # tutto il traffico va al portale finto; qualunque altro nome non si risolve
        return [
            "--proxy-server=direct://",  # niente proxy: la risoluzione resta a Chromium
            f"--host-resolver-rules=MAP *.agenziaentrate.gov.it 127.0.0.1:{self.porta}, MAP * ~NOTFOUND",
        ]

    def ferma(self):
        self.server.shutdown()
        self.server.server_close()
