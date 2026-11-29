# -*- coding: utf-8 -*-
"""Registra in NocoBase le novita' di AURA del 29/11/2026, sempre via API (regola D107: la struttura di NocoBase
si modifica solo con script). Dipartimento Tecnico AUSL Romagna.

  1. sedi.da_reddito (colonna creata da 10_migrazione_v10_immobili_reddito.sql) -> campo «Immobile da reddito»
     (casella di spunta) della tabella «sedi»;
  2. codici_appalti, tabella UNICA dei codici degli appalti (decisione dell'utente: AURA non ne tiene piu' una
     copia): campi nuovi «Riferimento normativo» e «URN Normattiva» (li crea NocoBase, la tabella e' sua: l'ha
     creata il servizio di documenti con estendi_documenti.py, D73);
  3. riempie riferimento_normativo e urn_normattiva delle cinque voci D163, D50, D50C, D36, D36C SOLO dove sono
     vuoti, e aggiunge alle note di D50C le modifiche del 2019-2021 che AURA teneva come voci separate
     (CC02-CC04). Non crea voci nuove, non cambia codici, date, denominazioni, riferimenti normativi e modelli
     collegati (il servizio di documenti continua a funzionare com'e').
Non cancella nulla. Si puo' rilanciare: quello che e' gia' a posto non viene toccato. --prova mostra e non scrive.

Uso (dal PC, rete aziendale o VPN; PowerShell nella cartella dello script):
  python registra_aura_v10.py --url https://ai-patrimonio.auslromagna.it --utente admin@nocobase.com --prova
  python registra_aura_v10.py --url https://ai-patrimonio.auslromagna.it --utente admin@nocobase.com
La password si chiede a schermo (o variabile NB_PASSWORD). Solo librerie standard di Python 3.
"""
import argparse, getpass, json, os, urllib.error, urllib.parse, urllib.request

VERSIONE = "1.0 (29/11/2026)"

CAMPI_CODICI = [
    ("riferimento_normativo", "Riferimento normativo"),
    ("urn_normattiva", "URN Normattiva"),
]
# codice -> (riferimento normativo, URN Normattiva)
RIFERIMENTI = {
    "D163": ("D.Lgs. 12 aprile 2006, n. 163 (GU n. 100 del 2/5/2006, S.O. n. 107)",
             "urn:nir:stato:decreto.legislativo:2006-04-12;163"),
    "D50": ("D.Lgs. 18 aprile 2016, n. 50 (GU n. 91 del 19/4/2016, S.O. n. 10)",
            "urn:nir:stato:decreto.legislativo:2016-04-18;50"),
    "D50C": ("D.Lgs. 18 aprile 2016, n. 50, come modificato dal D.Lgs. 19 aprile 2017, n. 56",
             "urn:nir:stato:decreto.legislativo:2017-04-19;56"),
    "D36": ("D.Lgs. 31 marzo 2023, n. 36 (GU n. 77 del 31/3/2023, S.O. n. 12)",
            "urn:nir:stato:decreto.legislativo:2023-03-31;36"),
    "D36C": ("D.Lgs. 31 marzo 2023, n. 36, come modificato dal D.Lgs. 31 dicembre 2024, n. 209",
             "urn:nir:stato:decreto.legislativo:2024-12-31;209"),
}
NOTA_D50C = ("Modifiche successive comprese in questa voce (AURA, 29/11/2026): D.L. 32/2019 «Sblocca cantieri» "
             "(conv. L. 55/2019), D.L. 76/2020 «Semplificazioni» (conv. L. 120/2020), D.L. 77/2021 "
             "«Semplificazioni-bis/PNRR» (conv. L. 108/2021).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True)
    ap.add_argument("--utente", required=True)
    ap.add_argument("--prova", action="store_true")
    a = ap.parse_args()
    base = a.url.rstrip("/") + "/api/"
    token = [None]
    print("registra_aura_v10.py versione %s%s" % (VERSIONE, " - PROVA: nessuna scrittura" if a.prova else ""))

    def chiama(metodo, percorso, corpo=None, **params):
        url = base + percorso + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
        h = {"Content-Type": "application/json", "X-Authenticator": "basic", "X-Locale": "it-IT"}
        if token[0]:
            h["Authorization"] = "Bearer " + token[0]
        req = urllib.request.Request(url, json.dumps(corpo).encode() if corpo is not None else None, h, method=metodo)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode() or "{}").get("data")
        except urllib.error.HTTPError as e:
            raise SystemExit("ERRORE %s %s: %s %s" % (metodo, percorso, e.code, e.read().decode()[:400]))
        except urllib.error.URLError as e:
            raise SystemExit("ERRORE: NocoBase non raggiungibile (%s). Sei in rete aziendale o in VPN?" % e.reason)

    def scrivi(metodo, percorso, corpo, descr, **params):
        if a.prova:
            print("   [PROVA] %s" % descr)
            return None
        r = chiama(metodo, percorso, corpo, **params)
        print("   [OK] %s" % descr)
        return r

    def campi(tabella):
        return {f["name"]: f for f in chiama("GET", "collections/%s/fields:list" % tabella, paginate="false")}

    pw = os.environ.get("NB_PASSWORD") or getpass.getpass("Password di NocoBase: ")
    token[0] = chiama("POST", "auth:signIn", {"account": a.utente, "password": pw})["token"]
    print("[OK] accesso a NocoBase")

    # 1. sedi.da_reddito
    print("1. Campo «Immobile da reddito» della tabella sedi")
    c = campi("sedi")
    if "da_reddito" in c:
        print("   [--] gia' registrato")
    else:
        scrivi("POST", "collections/sedi/fields:create",
               {"name": "da_reddito", "type": "boolean", "interface": "checkbox",
                "description": "Immobile o terreno da reddito per l'Azienda (v10, AURA 29/11/2026)",
                "uiSchema": {"title": "Immobile da reddito", "type": "boolean", "x-component": "Checkbox"}},
               "campo da_reddito (casella di spunta; la colonna c'e' gia' in MySQL: se manca, eseguire prima la v10)")

    # 2. campi dei codici degli appalti
    print("2. Campi nuovi della tabella codici_appalti")
    c = campi("codici_appalti")
    if not c:
        raise SystemExit("ERRORE: la tabella codici_appalti non c'e': va creata prima dal servizio di documenti.")
    for nome, titolo in CAMPI_CODICI:
        if nome in c:
            print("   [--] %s gia' presente" % nome)
        else:
            scrivi("POST", "collections/codici_appalti/fields:create",
                   {"name": nome, "type": "string", "interface": "input",
                    "uiSchema": {"title": titolo, "type": "string", "x-component": "Input"}},
                   "campo %s («%s»)" % (nome, titolo))

    # 3. valori delle cinque voci (solo dove vuoti)
    print("3. Riferimenti normativi delle voci esistenti")
    voci = chiama("GET", "codici_appalti:list", paginate="false") or []
    per_codice = {v.get("codice"): v for v in voci}
    for codice, (rif, urn) in RIFERIMENTI.items():
        v = per_codice.get(codice)
        if not v:
            print("   [!!] voce %s non trovata: non la creo (va decisa insieme al servizio di documenti)" % codice)
            continue
        nuovi = {}
        if not v.get("riferimento_normativo"):
            nuovi["riferimento_normativo"] = rif
        if not v.get("urn_normattiva"):
            nuovi["urn_normattiva"] = urn
        if codice == "D50C" and NOTA_D50C not in (v.get("note") or ""):
            nuovi["note"] = ((v.get("note") or "").rstrip() + "\n" + NOTA_D50C).strip()
        if not nuovi:
            print("   [--] %s gia' a posto" % codice)
            continue
        scrivi("POST", "codici_appalti:update", nuovi, "%s: %s" % (codice, ", ".join(sorted(nuovi))),
               filterByTk=v["id"])
    altre = sorted(k for k in per_codice if k not in RIFERIMENTI)
    if altre:
        print("   [--] altre voci presenti, lasciate com'erano: %s" % ", ".join(str(x) for x in altre))
    print("Fatto." if not a.prova else "Prova finita: nessuna modifica.")


if __name__ == "__main__":
    main()
