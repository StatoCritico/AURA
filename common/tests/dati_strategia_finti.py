"""Dati inventati per le prove del documento di strategia antincendio."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from common.prevenzione_incendi import documento as D
from common.prevenzione_incendi import strategia as S

OGGI = date(2026, 12, 20)


def legge() -> list:
    voci = [(S.AMB_PICCOLO, "Tutti", 1, "2015-10-24", None), (S.AMB_PICCOLO, "Tutti", 2, "2019-10-24", None),
            (S.AMB_PICCOLO, "Tutti", 3, "2022-10-24", None), (S.AMB_GRANDE, "Tutti", 1, "2016-04-24", None),
            (S.AMB_GRANDE, "Tutti", 2, "2020-04-24", None), (S.AMB_GRANDE, "Tutti", 3, "2023-04-24", None),
            (S.OSPEDALE, "Tutti", 1, "2016-04-24", None), (S.OSPEDALE, "Tutti", 2, "2023-04-24", None),
            (S.OSPEDALE, "Tutti", 3, "2027-04-24", "2026-04-24"), (S.OSPEDALE, "Tutti", 4, "2029-04-24", "2028-04-24"),
            (S.OSPEDALE, S.ANTE_2015, 4, "2029-04-24", "2028-04-24")]  # fmt: skip
    return [S.ScadenzaLegge(id=i, tipologia=t, percorso=p, step=n, requisito=f"Requisiti dello step {n}", scadenza=date.fromisoformat(s),
                            scadenza_precedente=date.fromisoformat(v) if v else None, da_verificare=p != "Tutti")
            for i, (t, p, n, s, v) in enumerate(voci, 1)]  # fmt: skip


def struttura(id_: int, sede: int, nome: str, tipologia: str, stato: str, testo: str | None = None, **altro):
    return S.Struttura(id=id_, sede_id=sede, denominazione=nome, tipologia=tipologia, stato=stato, descrizione=testo, nel_documento=True,
                       **{"percorso": "Per lotti", "padiglione_id": None, **altro})  # fmt: skip


def dati(**cambi) -> D.Dati:
    """Edizione 2026 completa e senza errori; [cambi]: tabelle da sostituire, oppure edizione, testi, sedi."""
    sedi = {
        1: D.SedeDoc(1, "Ospedale Nord", "Viale dei Tigli, 10", "Borgo Alto", "AT", "Nord", 1, 310),
        2: D.SedeDoc(2, "Ospedale del Mare", "Via Lunga, 3", "Porto Finto", "AT", "Nord", 1, 60),
        3: D.SedeDoc(3, "Ambulatori Centro", "Piazza Grande, 7", "Borgo Alto", "AT", "Nord", 1),
        4: D.SedeDoc(4, "Casa della salute Sud", "V.le Verdi, 12/14", "Valle Bassa", "LO", "Sud", 2),
    }
    righe = {
        "pi_scadenze_legge": legge(),
        "pi_strutture": [
            struttura(1, 1, "Ospedale Nord", S.OSPEDALE, "Allineata", "Per lo step 3 (**{{scadenza_3}}**) servono circa {{importo_step3}}, per completare altri {{importo_step4}}.",
                      superficie_mq=Decimal(42000), step_raggiunto=2, percentuale=Decimal(35), sgsa=True),
            struttura(2, 2, "Ospedale del Mare", S.OSPEDALE, "Adeguata", "Struttura adeguata. Rinnovo periodico della SCIA: {{prossima_scadenza}}.",
                      superficie_mq=Decimal("5740.5"), data_scia_finale=date(2023, 1, 25), prossima_scadenza=date(2028, 1, 25), sgsa=False),
            struttura(3, 3, "Ambulatori Centro", S.AMB_PICCOLO, "Non allineata", "Allineata alla scadenza 24-10-2019, non allineata alla scadenza 24-10-2022.\nServono € 60.000,00 per i depositi.",
                      superficie_mq=Decimal(800), step_raggiunto=2, percorso="Adeguamento unico"),
            struttura(4, 4, "Casa della salute Sud, viale Verdi 12", S.AMB_GRANDE, "Lavori in corso", "Lavori in corso.", superficie_mq=Decimal(1500),
                      step_raggiunto=1, percorso="Adeguamento unico", sgsa=True),
        ],
        "pi_interventi": [
            S.InterventoPI(id=1, struttura_id=1, descrizione="Blocco A", step=3, importo=Decimal(2500000), compreso_altrove=False, stato="Programmato"),
            S.InterventoPI(id=2, struttura_id=1, descrizione="Resto", step=None, importo=Decimal(4000000), compreso_altrove=False, stato="Da programmare"),
            S.InterventoPI(id=3, struttura_id=3, descrizione="Depositi", step=None, importo=Decimal(60000), compreso_altrove=False, stato="Da programmare"),
            S.InterventoPI(id=4, struttura_id=3, descrizione="Fatto", step=None, importo=Decimal(999), compreso_altrove=False, stato="Completato"),
            S.InterventoPI(id=5, struttura_id=4, descrizione="Altrove", step=None, importo=Decimal(999), compreso_altrove=True, stato="Programmato"),
        ],
        "pi_stime": [S.Stima(id=1, anno=2025, voce="Step 3 ospedali", tipologia="Ospedali", step=3, importo=Decimal(2600000), destinatario="Comitato")],
        "pi_sgsa": [
            S.SquadraSede(id=1, sede_id=1, struttura_id=1, denominazione="Ospedale Nord", ospedale=True, addetti_squadra=3, tecnici_giorno=2, tecnici_notte=1,
                          sanitari_giorno=1, sanitari_notte=2, addetti_compartimento=8, locale_cge="Portineria"),
            S.SquadraSede(id=2, sede_id=4, struttura_id=4, denominazione="Casa della salute Sud", ospedale=False, addetti_squadra=1, tecnici_giorno=0,
                          tecnici_notte=None, sanitari_giorno=1, sanitari_notte=None, addetti_compartimento=0, locale_cge="Accettazione"),
        ],
        "pi_addetti": [S.Addetti(id=1, data=date(2026, 7, 1), totale=1250, atto="determina n. 12 del 1/7/2026")],
        "pi_formazione": [
            S.Formazione(id=1, anno=2026, tipo="Corso abilitante", corso="Addetti a rischio elevato", codice="C1", ore=16, edizioni_svolte=2, costo_sostenuto=Decimal(8000)),
            S.Formazione(id=2, anno=2026, tipo="Esercitazione", corso="Prove di evacuazione", edizioni_svolte=40),
            S.Formazione(id=3, anno=2027, tipo="Corso abilitante", corso="Addetti a rischio elevato", ore=16, edizioni_previste=3, costo_previsto=Decimal(24000)),
        ],
        "pi_spese_sgsa": [S.SpesaSGSA(id=1, anno=2027, voce="Squadre: tecnici esterni", previsto=Decimal("206390.8")),
                          S.SpesaSGSA(id=2, anno=2026, voce="Vigilanza", descrizione="compresa nel servizio di guardiania")],
        "pi_riferimenti": [S.Riferimento(id=1, tipo="Norma", codice="D.M. 19/3/2015", titolo="Regola tecnica delle strutture sanitarie", ordine=1),
                           S.Riferimento(id=2, tipo="Procedura aziendale", codice="PX 01", titolo="Gestione della sicurezza antincendio", ordine=2)],
        "pi_gruppo": [S.Componente(id=1, nome="Ing. Maria Rossi", unita="Ufficio tecnico", ruolo="RTA", dal=date(2020, 1, 1)),
                      S.Componente(id=2, nome="Dott. Luca Bianchi", unita="Prevenzione e protezione", ruolo="RSGSA"),
                      S.Componente(id=3, nome="Ing. Anna Verdi", unita="Ufficio tecnico", ruolo="Componente", al=date(2026, 3, 1))],
    }  # fmt: skip
    edizione = cambi.pop("edizione", None) or S.Edizione(id=9, anno=2026, codice="DS 01", revisione="00", data_revisione=date(2026, 12, 1), stato="Bozza")
    testi = cambi.pop("testi", None)
    if testi is None:
        testi = [S.TestoEdizione(id=i, edizione_id=9, **{**v, "testo": senza_note(v["testo"])}) for i, v in enumerate(D.capitoli_predefiniti(), 1)]
    return D.Dati(edizione, testi, cambi.pop("sedi", None) or sedi, {**righe, **cambi}, OGGI)


def senza_note(testo: str | None) -> str | None:
    """I testi predefiniti senza le parti «[da completare: …]»."""
    return "\n".join(r for r in (testo or "").split("\n") if "da completare" not in r) or None


def testo(contenuto: str, titolo: str = "Prova", id_: int = 1):
    return S.TestoEdizione(id=id_, edizione_id=9, codice="A1", titolo=titolo, livello=1, testo=contenuto, ordine=id_)
