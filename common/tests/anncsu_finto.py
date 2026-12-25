"""Indirizzario ANNCSU finto per le prove (common/archivi/anncsu.py): poche righe nel formato reale del
file regionale (INDIR_EMIL_<data>.csv dentro lo ZIP: separatore «;», virgola decimale, coordinate
ETRF2000 in gradi decimali), copiate dal file del 02/11/2026 (dati ANNCSU, Agenzia delle Entrate e
ISTAT, CC BY 4.0) più qualche riga inventata per i casi limite (civico senza coordinate, punto fuori
dall'Italia, punto lontano dal comune, comune di un'altra provincia)."""

from __future__ import annotations

import io
import zipfile

INTESTAZIONE = ("CODICE_COMUNE;CODICE_ISTAT;PROGRESSIVO_NAZIONALE;CODICE_COMUNALE;ODONIMO;LOCALITA';DIZIONE_LINGUA1;"
                "DIZIONE_LINGUA2;PROGRESSIVO_ACCESSO;CODICE_COMUNALE_ACCESSO;CIVICO;ESPONENTE;SPECIFICITA;METRICO;"
                "PROGRESSIVO_SNC;COORD_X_COMUNE;COORD_Y_COMUNE;QUOTA;METODO")  # fmt: skip
RIGHE = [
    # Ravenna (039014)
    "H199;039014;895272;1657;VIALE VINCENZO RANDI;;;;31171126;16570005;5;;;;;12,190553;44,4100635;;4",
    "H199;039014;895272;1657;VIALE VINCENZO RANDI;;;;31171076;16570008;8;;;;;12,1924205;44,4101712;;4",
    "H199;039014;895272;1657;VIALE VINCENZO RANDI;;;;31171139;16570010B;10;B;;;;12,1923232;44,4100071;;4",
    "H199;039014;895272;1657;VIALE VINCENZO RANDI;;;;35920924;;10;C;;;;;;;",  # senza coordinate
    "H199;039014;895272;1657;VIALE VINCENZO RANDI;;;;31171092;16570010;10;;;;;12,1923691;44,410042;;4",
    "H199;039014;894945;969;VIA PORT'AUREA;;;;34689233;9690055;55;;;;;12,1928893;44,4143669;;4",
    "H199;039014;894945;969;VIA PORT'AUREA;;;;31186890;9690057;57;;;;;12,1926372;44,4143641;;4",
    "H199;039014;894945;969;VIA PORT'AUREA;;;;31186900;9690059;59;;;;;12,1925841;44,4143195;;4",
    "H199;039014;893990;967;PIAZZA DEL POPOLO;;;;31195814;9670001;1;;;;;12,199147;44,417423;;4",
    "H199;039014;893990;967;PIAZZA DEL POPOLO;;;;31195800;9670002;2;;;;;12,1991134;44,4174823;;4",
    "H199;039014;893990;967;PIAZZA DEL POPOLO;;;;31195790;9670003;3;;;;;12,1990794;44,4174764;;4",
    "H199;039014;999999;9999;VIA DI PROVA FUORI;;;;1;;1;;;;;2,35;48,85;;5",  # Parigi: fuori dall'Italia, scartato
    # Brisighella (039004)
    "B188;039004;666972;26;VIA FRATELLI CARDINALI CICOGNANI;;;;16274712;2370;72;;;;;11,76587;44,22101;;4",
    "B188;039004;666972;26;VIA FRATELLI CARDINALI CICOGNANI;;;;16274713;2367;74;A;;;;11,76509;44,22065;;4",
    "B188;039004;666972;26;VIA FRATELLI CARDINALI CICOGNANI;;;;16274716;2369;74;;;;;11,76518;44,22069;;4",
    "B188;039004;666972;26;VIA FRATELLI CARDINALI CICOGNANI;;;;16274721;4749;78;;;;;11,76465;44,22088;;4",
    # Cesena (040007)
    "C573;040007;640910;8119;VIA CERCHIA DI SANT'EGIDIO;;;;31049119;4753;2621;;;;;12,26311;44,1557;;4",
    # Rimini (099014): un civico finto molto lontano dagli altri (in Romagna ma a Ravenna)
    "H294;099014;591017;405;VIA ASILI ALESSANDRO BALDINI;;;;1367469;;21;;;;;12,56583;44,058563;;4",
    "H294;099014;591017;405;VIA ASILI ALESSANDRO BALDINI;;;;1367465;;23;A;;;;12,56564;44,058719;;4",
    "H294;099014;591017;405;VIA ASILI ALESSANDRO BALDINI;;;;1367448;;23;;;;;12,565711;44,058648;;4",
    "H294;099014;591099;499;VIA DEL PUNTO LONTANO;;;;1;;1;;;;;12,20;44,41;;5",
    # Bologna (037006): provincia non richiesta
    "A944;037006;1;1;VIA DELL'INDIPENDENZA;;;;1;;1;;;;;11,3439;44,4958;;4",
]


def csv_finto() -> bytes:
    return ("\n".join([INTESTAZIONE, *RIGHE]) + "\n").encode("utf-8")


def zip_finto(nome: str = "INDIR_EMIL_20261102.csv") -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(nome, csv_finto())
    return b.getvalue()


# sedi come le prepara l'API (popola.sedi_da_posizionare) per il campione di common/dati_ente/prova.py
SEDI = [
    {"id": 8, "codice": "1RAU", "denominazione": "Casa Circondariale", "indirizzo": "Via Port'Aurea, 57",
     "comune": "Ravenna", "provincia": "RA", "istat": "039014"},
    {"id": 9, "codice": "1RAV", "denominazione": "Ospedale Ravenna", "indirizzo": "Viale Vincenzo Randi, 5",
     "comune": "Ravenna", "provincia": "RA", "istat": "039014"},
    {"id": 50, "codice": "2FBR", "denominazione": "Casa Salute Brisighella",
     "indirizzo": "Via F.lli Cardinali Cicognani, 76", "comune": "Brisighella", "provincia": "RA", "istat": "039004"},
    {"id": 100, "codice": "4CCE", "denominazione": "Centro Diurno - SERT Cesena", "indirizzo": "Via Cerchia di S. Egidio, 2621",
     "comune": "Cesena", "provincia": "FC", "istat": "040007"},
]  # fmt: skip
