# SPDX-License-Identifier: AGPL-3.0-only
# Copyright (C) 2026 AURA
"""Portali FINTI per i test: la pagina delle curve di e-distribuzione come la descrive la skill load-curve (campo POD in
shadow DOM, quattro tendine, un mese alla volta, aggiornamento in ritardo, scarichi persi, CAPTCHA, sessione che scade) e
una pagina con un file da scaricare per il Portale Consumi. HTTPS su 127.0.0.1: Chromium ci arriva con
--host-resolver-rules, quindi il servizio usa gli indirizzi veri senza mai raggiungere i siti veri. Dati inventati."""

from __future__ import annotations

import json
import ssl
import subprocess
import threading
from calendar import monthrange
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

POD = "IT001E00000001"
POD_SENZA_DATI = "IT001E00000002"  # «le misure non sono al momento disponibili»
POD_NON_ORARIO = "IT001E00000003"
POD_RIGIDO = "IT001E00000004"  # accetta un mese alla volta
MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre", "ottobre", "novembre",
        "dicembre"]  # fmt: skip
STILE = "<style>body{font:16px sans-serif}input,button,select{font-size:16px;margin:4px}</style>"


def csv_mese(anno: int, mese: int, valore: str = "0,5", titolo: str = "") -> str:
    """CSV come quello del portale: `valore` ogni quarto d'ora; a ottobre il giorno doppio, a marzo le ore a zero."""
    intestazione = ";".join(f"{i // 4:02d}:{i % 4 * 15:02d}-{(i + 1) // 4 % 24:02d}:{(i + 1) % 4 * 15:02d}" for i in range(96))
    righe = [*([titolo] if titolo else []), f"Giorno;{intestazione}"]
    ultima_domenica = max(g for g in range(25, 32) if g <= monthrange(anno, mese)[1] and _domenica(anno, mese, g)) if mese in (3, 10) else 0
    for g in range(1, monthrange(anno, mese)[1] + 1):
        def riga(attivi):
            return f'"{g:02d}/{mese:02d}/{anno}";' + "".join(f'"{valore if i in attivi else "0"}";' for i in range(96))
        if g == ultima_domenica and mese == 10:
            righe += [riga(range(12)), riga(range(8, 96))]
        elif g == ultima_domenica:
            righe.append(riga([i for i in range(96) if not 8 <= i < 12]))
        else:
            righe.append(riga(range(96)))
    return "\n".join(righe) + "\n"


def _domenica(a, m, g):
    from datetime import date
    return date(a, m, g).weekday() == 6


# come la pagina potrebbe far scegliere la grandezza (non si sa com'è fatta quella vera): valore diverso per grandezza
VALORI = {"attiva_prelevata": "0,5", "attiva_immessa": "0,2", "reattiva_induttiva_prelevata": "0,1", "reattiva_capacitiva_prelevata": "0,05",
          "reattiva_prelevata": "0,3", "reattiva_immessa": "0,4"}  # fmt: skip
# comandi che non c'entrano: non si devono premere né riportare
DISTRATTORI = """<select id=stato><option>Attiva</option><option>Cessata</option></select>
<select id=intestatario><option>Mario Rossi</option></select><button class=trappola>Attiva il servizio</button>
<button class=trappola>Scarica energia immessa</button><a href="#" class=trappola>Energia</a>"""
COMANDI = {
    # una tendina sola, prima di quelle del periodo; vale solo dopo «Modifica periodo»
    "tendina": DISTRATTORI + """<select id=gr><option value=attiva_prelevata>Energia attiva prelevata</option>
<option value=attiva_immessa>ENERGIA ATTIVA IMMESSA</option><option value=reattiva_induttiva_prelevata>Energia reattiva induttiva prelevata</option>
<option value=reattiva_capacitiva_prelevata>Energia reattiva capacitiva prelevata</option></select>
<script>window.grandezza = () => document.getElementById('gr').value; window.subito = false;</script>""",
    # due comandi separati (linguette in un componente e pulsanti radio), visibili solo dopo il periodo; valgono subito
    "separati": DISTRATTORI + """<div id=com hidden><c-tab></c-tab><label><input type=radio name=v value=prelevata checked> Prelevata</label>
<label><input type=radio name=v value=immessa> Immessa</label></div><script>
let natura = 'attiva';
customElements.define('c-tab', class extends HTMLElement { connectedCallback() { const r = this.attachShadow({mode: 'open'});
  r.innerHTML = '<div role=tablist><span role=tab aria-selected=true>Energia attiva</span> <span role=tab aria-selected=false>Energia reattiva</span></div>';
  r.querySelectorAll('[role=tab]').forEach((t, i) => t.onclick = () => { natura = i ? 'reattiva' : 'attiva';
    r.querySelectorAll('[role=tab]').forEach((x) => x.setAttribute('aria-selected', x === t)); window.cambiata(); }); } });
document.querySelectorAll('[name=v]').forEach((x) => x.onchange = () => window.cambiata());
window.grandezza = () => natura + '_' + document.querySelector('[name=v]:checked').value; window.subito = true;
window.periodo = () => { document.getElementById('com').hidden = false; };</script>""",
    # elenco a comparsa come quelli dei portali Salesforce
    "elenco": """<button id=cb role=combobox aria-haspopup=listbox aria-label="Tipo di misura">Energia attiva prelevata</button>
<div id=lb role=listbox hidden><div role=option>Energia attiva prelevata</div><div role=option>Energia attiva immessa</div>
<div role=option>Energia reattiva immessa</div></div><script>{ const cb = document.getElementById('cb'), lb = document.getElementById('lb');
cb.onclick = () => { lb.hidden = !lb.hidden; }; lb.querySelectorAll('div').forEach((o) => o.onclick = () => { cb.textContent = o.textContent;
  lb.hidden = true; window.cambiata(); });
window.grandezza = () => cb.textContent.toLowerCase().replace('energia ', '').replace(' ', '_'); window.subito = true; }</script>""",
    # pulsanti che non dicono quale è scelto
    "muta": """<div><button>Prelevata</button></div><div><button>Immessa</button></div>""",
    # la pagina torna all'attiva prelevata a ogni «Modifica periodo»
    "torna": """<select id=gr><option value=attiva_prelevata>Attiva prelevata</option><option value=attiva_immessa>Attiva immessa</option></select>
<script>window.grandezza = () => document.getElementById('gr').value; window.subito = true;
window.periodo = () => { document.getElementById('gr').selectedIndex = 0; };</script>""",
}


class Stato:
    def __init__(self):
        self.azzera()

    def azzera(self):
        self.credenziali: list[dict] = []
        self.autenticato = False
        self.captcha = False
        self.captcha_dopo = 0  # dopo N scarichi compare il CAPTCHA (0 = mai)
        self.scade_dopo = 0  # dopo N scarichi la sessione scade (0 = mai)
        self.perdi_scarico = 0  # il prossimo clic numero N non produce file
        self.scarichi: list[str] = []
        self.variante = ""  # chiave di COMANDI
        self.titolo = ""  # riga prima dell'intestazione del CSV
        self.trappole = 0
        self.clic = 0
        self.visite: list[str] = []
        self.pod = ""
        self.captcha_risolti = 0
        self.ritardo_ms = 150  # la pagina si aggiorna dopo questo tempo


HOME = """<h1>benvenuto nella tua area riservata</h1><h2>Ricerca e selezione fornitura</h2>
<c-ricerca></c-ricerca><div id=scheda></div><script>
customElements.define('c-ricerca', class extends HTMLElement { connectedCallback() {
  const r = this.attachShadow({mode: 'open'});
  r.innerHTML = '<label>POD <input maxlength=15></label><button>Ricerca e gestisci forniture</button>';
  let v = ''; r.querySelector('input').addEventListener('change', e => v = e.target.value);
  r.querySelector('button').onclick = async () => {
    const d = await (await fetch('/PortaleClienti/s/fornitura?pod=' + encodeURIComponent(v))).json();
    setTimeout(() => { document.getElementById('scheda').innerHTML = d.orario
      ? '<p>' + v + '</p><a href="/PortaleClienti/s/curvedicarico">Vuoi visualizzare le curve di carico del tuo contatore?</a>'
      : '<p>' + v + ' Orario/Non orario: Non orario</p>'; }, 200); }; } });
</script>"""

CURVE = """<h1>Curve di carico</h1><p>POD %(pod)s</p>%(comandi)s
<select id=ma>%(mesi)s</select><select id=aa>%(anni)s</select><select id=mb>%(mesi)s</select><select id=ab>%(anni)s</select>
<button id=mod>Modifica periodo</button><div id=esito></div><p id=mese></p>
<button id=pre>Precedente</button><button id=suc>Successivo</button>
<button id=dl hidden>Scarica il dettaglio del quarto orario</button><script>
const pod = '%(pod)s', nomi = %(nomi)s, $ = i => document.getElementById(i);
let mesi = [], i = 0, mostrato = null, attuale = 'attiva_prelevata';
window.cambiata = () => { if (window.subito && mesi.length) { attuale = window.grandezza(); mostra(); } };
document.querySelectorAll('.trappola').forEach((t) => t.onclick = () => fetch('/PortaleClienti/s/trappola'));
const mostra = () => { $('suc').disabled = i >= mesi.length - 1; $('mese').textContent = 'aggiornamento…';
  setTimeout(() => { mostrato = mesi[i]; $('mese').textContent = mostrato; }, %(ritardo)s); };
$('mod').onclick = () => { if (window.periodo) window.periodo(); if (window.grandezza) attuale = window.grandezza(); const a = +$('aa').value * 12 + +$('ma').value - 1, b = +$('ab').value * 12 + +$('mb').value - 1;
  $('dl').hidden = true; $('esito').textContent = '';
  if (b - a + 1 > %(massimo)s) { $('esito').textContent = 'Si prega di ridurre il periodo di riferimento'; return; }
  if (pod === '%(senza)s') { $('esito').textContent = 'Siamo spiacenti le misure non sono al momento disponibili'; return; }
  mesi = []; for (let m = a; m <= b; m++) mesi.push(Math.floor(m / 12) + '-' + String(m %% 12 + 1).padStart(2, '0'));
  i = 0; $('dl').hidden = false; mostra(); };
$('suc').onclick = () => { i++; mostra(); };
$('dl').onclick = async () => { const r = await fetch('/PortaleClienti/s/dati?g=' + attuale + '&mese=' + mostrato + '&pod=' + pod);
  if (r.status === 204) return; if (r.status !== 200) { location.reload(); return; }
  const a = document.createElement('a'); a.href = URL.createObjectURL(await r.blob());
  a.download = 'ExportData_' + nomi[+mostrato.slice(5) - 1] + '.csv'; a.click(); };
</script>"""


class Gestore(BaseHTTPRequestHandler):
    stato: Stato

    def log_message(self, *a):
        pass

    def _invia(self, corpo, tipo="text/html; charset=utf-8", codice=200, extra=None):
        corpo = corpo.encode() if isinstance(corpo, str) else corpo
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(corpo)

    def _pagina(self, corpo):
        self._invia(f"<!DOCTYPE html><html><head><meta charset=utf-8><title>Portale finto</title>{STILE}</head><body>{corpo}</body></html>")

    def _vai(self, dove):
        self.send_response(302)
        self.send_header("Location", dove)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self._gestisci({k: v[0] for k, v in parse_qs(self.rfile.read(n).decode(), keep_blank_values=True).items()})

    def do_GET(self):
        self._gestisci({})

    def _gestisci(self, post):
        s, u = self.stato, urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        s.visite.append(f"{self.command} {u.path}")
        if self.headers.get("Host", "").startswith("www.consumienergia.it"):
            return self._consumi(u.path)
        base = "/PortaleClienti/s"
        if u.path == "/captcha":
            s.captcha, s.captcha_risolti = False, s.captcha_risolti + 1
            return self._vai(q.get("poi", f"{base}/"))
        if s.captcha and u.path != f"{base}/dati":
            return self._pagina(f"<h1>Additional security check is required</h1><a id=umano href='/captcha?poi={u.path}'>Sono una persona</a>")
        if u.path == f"{base}/login/":
            if self.command == "POST":
                s.credenziali.append(post)
                return self._pagina(f"<form method=post action='{base}/otp'><input id=otp name=otp><button>Conferma</button></form>")
            return self._pagina(f"<h1>Accedi</h1><form method=post action='{base}/login/'><input id=utente name=utente>"
                                "<input id=password name=password type=password><button id=entra>Entra</button></form>")
        if u.path == f"{base}/otp":
            s.credenziali.append(post)
            s.autenticato = True
            return self._vai(f"{base}/")
        if u.path == f"{base}/esci":
            s.autenticato = False
            return self._vai(f"{base}/login/")
        if not s.autenticato:
            return self._invia("", codice=401) if u.path == f"{base}/dati" else self._vai(f"{base}/login/")
        if u.path == f"{base}/":
            return self._pagina(HOME + f"<a href='{base}/esci'>Esci</a>")
        if u.path == f"{base}/fornitura":
            s.pod = q.get("pod", "")
            return self._invia(json.dumps({"orario": s.pod != POD_NON_ORARIO}), "application/json")
        if u.path == f"{base}/curvedicarico":
            return self._pagina(CURVE % {
                "pod": s.pod, "comandi": COMANDI.get(s.variante, ""), "mesi": "".join(f"<option value={i + 1}>{m}</option>" for i, m in enumerate(MESI)),
                "anni": "".join(f"<option value={a}>{a}</option>" for a in range(2024, 2028)), "nomi": json.dumps(MESI),
                "ritardo": s.ritardo_ms, "massimo": 1 if s.pod == POD_RIGIDO else 3, "senza": POD_SENZA_DATI})
        if u.path == f"{base}/trappola":
            s.trappole += 1
            return self._invia("", codice=204)
        if u.path == f"{base}/dati":
            s.clic += 1
            if s.clic == s.perdi_scarico:
                return self._invia("", codice=204)
            if s.captcha_dopo and len(s.scarichi) == s.captcha_dopo and not s.captcha_risolti:
                s.captcha = True
                return self._invia("", codice=403)
            if s.scade_dopo and len(s.scarichi) == s.scade_dopo:
                s.autenticato, s.scade_dopo = False, 0
                return self._invia("", codice=401)
            m = q["mese"]
            g = q["g"]
            s.scarichi.append(f"{q['pod']} {m}" + ("" if g == "attiva_prelevata" else f" {g}"))
            return self._invia(csv_mese(int(m[:4]), int(m[5:]), VALORI[g], s.titolo), "text/csv")
        return self._invia("?", codice=404)

    def _consumi(self, percorso):
        if percorso.endswith("/letture.csv"):
            return self._invia(csv_mese(2026, 5), "text/csv", extra={"Content-Disposition": 'attachment; filename="letture.csv"'})
        return self._pagina("<h1>Portale Consumi</h1><a id=scarica href='/portaleConsumi/letture.csv'>Scarica</a>")


class PortaleFinto:
    def __init__(self, cartella: Path):
        self.stato = Stato()
        certificato, chiave = cartella / "cert.pem", cartella / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=portale.finto",
                        "-keyout", str(chiave), "-out", str(certificato)], check=True, capture_output=True)  # fmt: skip
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), type("G", (Gestore,), {"stato": self.stato}))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(certificato, chiave)
        self.server.socket = ctx.wrap_socket(self.server.socket, server_side=True)
        self.porta = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def argomenti_browser(self) -> list[str]:
        qui = f"127.0.0.1:{self.porta}"
        return ["--proxy-server=direct://",
                f"--host-resolver-rules=MAP private.e-distribuzione.it {qui}, MAP www.consumienergia.it {qui}, MAP * ~NOTFOUND"]

    def ferma(self):
        self.server.shutdown()
        self.server.server_close()
