"""Portale open data di ANAC finto per i test: file ZIP piccoli con le intestazioni vere, dati inventati (ente con codice
fiscale 01234567890). Uso: http = client(FILE); i nomi assenti danno 404, come sul portale."""

from __future__ import annotations

import csv
import io
import zipfile

import httpx

CF = "01234567890"
H_CIG = ["cig", "cig_accordo_quadro", "numero_gara", "oggetto_gara", "oggetto_lotto", "importo_lotto",
         "oggetto_principale_contratto", "stato", "data_pubblicazione", "tipo_scelta_contraente", "cf_amministrazione_appaltante",
         "denominazione_centro_costo", "anno_pubblicazione", "cod_cpv", "descrizione_cpv", "flag_prevalente", "IMPORTO_SICUREZZA",
         "CUI_PROGRAMMA", "ESITO", "FLAG_PNRR_PNC"]  # fmt: skip
H_SMART = ["cig", "numero_gara", "oggetto_gara", "oggetto_lotto", "importo_lotto", "oggetto_principale_contratto", "stato",
           "data_comunicazione", "tipo_scelta_contraente", "cf_amministrazione_appaltante", "denominazione_centro_costo",
           "anno_comunicazione"]  # fmt: skip


def cig(codice, oggetto, importo, data, cpv="45453000", prev="1", cf=CF, **extra):
    r = {"cig": codice, "numero_gara": "3b5f65e1-7c67-4d0a-ab2d-b36978ab3160", "oggetto_gara": oggetto, "oggetto_lotto": oggetto,
         "importo_lotto": importo, "oggetto_principale_contratto": "LAVORI", "stato": "ATTIVO", "data_pubblicazione": data,
         "tipo_scelta_contraente": "AFFIDAMENTO DIRETTO", "cf_amministrazione_appaltante": cf,
         "denominazione_centro_costo": "UFFICIO TECNICO", "anno_pubblicazione": data[:4], "cod_cpv": cpv, "flag_prevalente": prev,
         "ESITO": "AGGIUDICATA", "FLAG_PNRR_PNC": "0"} | extra  # fmt: skip
    return [r.get(h, "") for h in H_CIG]


def zip_csv(intestazioni, righe) -> bytes:
    testo = io.StringIO()
    s = csv.writer(testo, delimiter=";", quoting=csv.QUOTE_ALL, lineterminator="\n")
    s.writerows([intestazioni, *righe])
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("dati.csv", testo.getvalue().encode())
    return uscita.getvalue()


# B123456789 = contratto 1 del campione (common/dati_ente/prova.py): 38.500 €, CUP J91B25000010005
GENNAIO, NOVEMBRE = "Fri, 16 Jan 2026 16:00:00 GMT", "Tue, 03 Nov 2026 08:00:00 GMT"
FILE = {
    "cig_csv_2025_02": (GENNAIO, zip_csv(H_CIG, [
        cig("B123456789", "Sostituzione caldaia\ndistretto", "40000.0", "2025-02-01", "45331000", "0"),
        cig("B123456789", "Sostituzione caldaia distretto", "40000.0", "2025-02-01", "45331110", "1", IMPORTO_SICUREZZA="1200.5"),
        cig("BFFFFFFFFF", "Di un altro ente", "1.0", "2025-02-01", cf="09999999999")])),
    "20261101-cig_csv": (NOVEMBRE, zip_csv(H_CIG, [
        cig("B000000002", "Fornitura di porte tagliafuoco", "90000.0", "2026-10-05", "44221220")])),
    "smartcig_csv_2023_05": (GENNAIO, zip_csv(H_SMART, [
        ["Z000000001", "Z000000001", "Verifica estintori", "Verifica estintori", "2500.0", "SERVIZI", "ATTIVO", "2023-05-10",
         "AFFIDAMENTO DIRETTO", CF, "UFFICIO TECNICO", "2023"]])),
    "aggiudicazioni_csv": (GENNAIO, zip_csv(["cig", "importo_aggiudicazione", "id_aggiudicazione", "data_aggiudicazione_definitiva"], [
        ["B123456789", "39000.0", "77", "2025-02-20"], ["BFFFFFFFFF", "1.0", "78", ""]])),
    "aggiudicatari_csv": (GENNAIO, zip_csv(["cig", "ruolo", "codice_fiscale", "denominazione", "tipo_soggetto", "id_aggiudicazione"], [
        ["B123456789", "", "09876543210", "IMPIANTI NUOVI SPA", "IMPRESA", "77"]])),
    "avvio-contratto_csv": (GENNAIO, zip_csv(["cig", "data_stipula_contratto", "data_inizio_effettiva", "data_termine_contrattuale",
                                             "id_aggiudicazione"], [["B123456789", "2025-03-01", "", "", "77"]])),
    "20261101-avvio-contratto_csv": (NOVEMBRE, zip_csv(
        ["cig", "data_stipula_contratto", "data_inizio_effettiva", "data_termine_contrattuale", "id_aggiudicazione"],
        [["B123456789", "2025-03-01", "2025-03-10", "0202-12-31", "77"]])),
    "cup_csv": (NOVEMBRE, zip_csv(["cig", "cup"], [["B123456789", "J91B25000010005"], ["B0000AD5AA", "J91B25000010005"]])),
}  # fmt: skip


def client(file=None, chieste: list | None = None) -> httpx.AsyncClient:
    file = FILE if file is None else file

    def rispondi(r: httpx.Request) -> httpx.Response:
        nome = r.url.path.rsplit("/", 1)[-1].removesuffix(".zip")
        if nome not in file:
            return httpx.Response(404, headers={"Content-Type": "text/html"}, content=b"404")
        data, dati = file[nome]
        if dati is None:  # il portale rifiuta con HTTP 200
            return httpx.Response(200, headers={"Content-Type": "text/html"}, content=b"<html>Request Rejected</html>")
        h = {"Content-Type": "application/zip", "Last-Modified": data}
        if "Range" in r.headers:
            return httpx.Response(206, headers=h | {"Content-Range": f"bytes 0-0/{len(dati)}"}, content=dati[:1])
        if chieste is not None:
            chieste.append(nome)
        return httpx.Response(200, headers=h, content=dati)

    return httpx.AsyncClient(transport=httpx.MockTransport(rispondi))
