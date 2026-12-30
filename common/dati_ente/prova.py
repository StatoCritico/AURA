"""Tabelle dei dati su SQLite per i test, con un piccolo campione realistico.

Le tabelle si creano dai modelli (common/dati_ente/modelli.py) senza i vincoli CHECK; alcuni
trigger del database reale sono riprodotti in forma semplice, perché AURA deve comportarsi come
in produzione (non scrive i codici, legge quello che il database assegna):
  - codice AAXNN e progressivo dei contratti (trg_contratti_codice_ins), GSNN dei global service e AAGNN
    delle gare (0109), utenze senza codice
    rifiutate, codice/anno/categoria/progressivo/sigla fissi (trg_contratti_codice_upd);
  - e-mail del RUP che deve essere nella tabella rup;
  - storico dei contratti per alcune colonne (trg_contratti_storico_upd);
  - coerenza del codice della sede con l'ambito e del padiglione con la sede.

`versione="v7"` crea lo schema senza le colonne della migrazione 08 (ruoli.contratto_servito_id,
ruoli.collega_nome) e senza le colonne facoltative aggiunte da script successivi, come in
produzione prima della v8.

Dal 10/12/2026 (migrazione 0120, colonne "v11") ci sono anche le tabelle `cig` e `cup` e le colonne
nuove di `contratti` (escluse con `versione="v7"`, come le altre facoltative).

Il campione viene da 02_dati_iniziali.sql, 04_dati_patrimonio.sql, elenchi di sedi e padiglioni del 24/10/2026
e dai contratti importati il 25/10/2026 (RUP Paolo Bianco), ridotto a poche righe.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import MetaData, Table, UniqueConstraint, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from common.dati_ente import scrittura
from common.dati_ente.modelli import (
    Ambito,
    BaseDati,
    Catasto,
    Cig,
    Classificazione,
    Comune,
    Contratto,
    ContrattoCup,
    Cup,
    Intervento,
    Operatore,
    Padiglione,
    Ruolo,
    Rup,
    Sede,
    TipoContratto,
    facoltativa,
)

_TRIGGER_SQLITE = [
    # utenze: il codice lo scrive chi registra il contratto
    """CREATE TRIGGER trg_contratti_utenze_ins BEFORE INSERT ON contratti
       WHEN NEW.categoria = 'U' AND NEW.codice IS NULL
       BEGIN SELECT RAISE(ABORT, 'Utenze: il codice (AAU seguito da MT, BT, GN, GC o AA) va scritto da chi registra il contratto'); END""",
    """CREATE TRIGGER trg_contratti_rup_ins BEFORE INSERT ON contratti
       WHEN NEW.rup_email IS NOT NULL AND NOT EXISTS (SELECT 1 FROM rup WHERE lower(rup.email) = lower(NEW.rup_email))
       BEGIN SELECT RAISE(ABORT, 'RUP non presente nella tabella RUP: sceglierlo dall elenco (rup_email)'); END""",
    # global service GSNN e gare AAGNN (migrazione 0109): numerazione propria, progressivo vuoto
    """CREATE TRIGGER trg_contratti_codice_gs AFTER INSERT ON contratti
       WHEN (SELECT sigla FROM tipi_contratto WHERE id = NEW.tipo_contratto_id) = 'GS'
       BEGIN
         UPDATE contratti SET progressivo = NULL, codice = COALESCE(NEW.codice, 'GS' || printf('%02d',
             (SELECT COALESCE(MAX(CAST(substr(codice, 3) AS INTEGER)), 0) + 1 FROM contratti
               WHERE codice GLOB 'GS[0-9][0-9]' AND id <> NEW.id)))
          WHERE id = NEW.id;
       END""",
    """CREATE TRIGGER trg_contratti_codice_gara AFTER INSERT ON contratti
       WHEN (SELECT sigla FROM tipi_contratto WHERE id = NEW.tipo_contratto_id) = 'BG'
            AND (NEW.codice IS NULL OR substr(NEW.codice, 3, 1) = 'G')
       BEGIN
         UPDATE contratti SET progressivo = NULL, codice = COALESCE(NEW.codice,
             printf('%02d', NEW.anno % 100) || 'G' || printf('%02d',
             (SELECT COALESCE(MAX(CAST(substr(codice, 4) AS INTEGER)), 0) + 1 FROM contratti
               WHERE codice GLOB printf('%02d', NEW.anno % 100) || 'G[0-9][0-9]*' AND id <> NEW.id)))
          WHERE id = NEW.id;
       END""",
    """CREATE TRIGGER trg_contratti_codice_ins AFTER INSERT ON contratti WHEN NEW.categoria <> 'U'
       AND COALESCE((SELECT sigla FROM tipi_contratto WHERE id = NEW.tipo_contratto_id), '') <> 'GS'
       AND NOT (COALESCE((SELECT sigla FROM tipi_contratto WHERE id = NEW.tipo_contratto_id), '') = 'BG'
                AND (NEW.codice IS NULL OR substr(NEW.codice, 3, 1) = 'G'))
       BEGIN
         UPDATE contratti SET progressivo = COALESCE(NEW.progressivo,
             CASE WHEN NEW.codice IS NOT NULL THEN CAST(substr(NEW.codice, 4) AS INTEGER) END,
             (SELECT COALESCE(MAX(progressivo), 0) + 1 FROM contratti
               WHERE anno = NEW.anno AND categoria = NEW.categoria AND id <> NEW.id))
          WHERE id = NEW.id;
         UPDATE contratti SET codice = COALESCE(codice, printf('%02d', NEW.anno % 100) || NEW.categoria
             || printf(CASE WHEN progressivo > 99 THEN '%03d' ELSE '%02d' END, progressivo))
          WHERE id = NEW.id;
       END""",
    """CREATE TRIGGER trg_contratti_codice_upd BEFORE UPDATE ON contratti
       WHEN OLD.codice IS NOT NULL AND (NEW.codice IS NOT OLD.codice OR NEW.anno IS NOT OLD.anno
            OR NEW.categoria IS NOT OLD.categoria OR NEW.progressivo IS NOT OLD.progressivo
            OR NEW.sigla_operatore IS NOT OLD.sigla_operatore)
       BEGIN SELECT RAISE(ABORT, 'Codice, anno, categoria, progressivo e sigla del contratto sono fissi dalla creazione'); END""",
    """CREATE TRIGGER trg_contratti_rup_upd BEFORE UPDATE OF rup_email ON contratti
       WHEN NEW.rup_email IS NOT NULL AND NEW.rup_email IS NOT OLD.rup_email
            AND NOT EXISTS (SELECT 1 FROM rup WHERE lower(rup.email) = lower(NEW.rup_email))
       BEGIN SELECT RAISE(ABORT, 'RUP non presente nella tabella RUP: sceglierlo dall elenco (rup_email)'); END""",
    """CREATE TRIGGER trg_sedi_coerenza_ins BEFORE INSERT ON sedi
       WHEN CAST(substr(NEW.codice, 1, length(NEW.codice) - 3) AS INTEGER) <> (SELECT numero FROM ambiti WHERE id = NEW.ambito_id)
       BEGIN SELECT RAISE(ABORT, 'Codice sede incoerente con l ambito: deve cominciare con il numero dell ambito, seguito da 3 caratteri'); END""",
    """CREATE TRIGGER trg_padiglioni_coerenza_ins BEFORE INSERT ON padiglioni
       WHEN substr(NEW.codice, 1, length(NEW.codice) - 3) <> (SELECT codice FROM sedi WHERE id = NEW.sede_id)
       BEGIN SELECT RAISE(ABORT, 'Codice padiglione incoerente con la sede: deve essere il codice della sede seguito da 3 caratteri'); END""",
] + [
    f"""CREATE TRIGGER trg_contratti_storico_{campo} AFTER UPDATE OF {campo} ON contratti
        WHEN NEW.{campo} IS NOT OLD.{campo}
        BEGIN INSERT INTO contratti_storico (contratto_id, campo, valore_prima, valore_dopo, modificato_da_utente,
                                             origine, creato_da, uuid, valido_dal, creato_il)
              VALUES (NEW.id, '{campo}', OLD.{campo}, NEW.{campo}, COALESCE(NEW.modificato_da, 'sqlite'), 'trigger',
                      COALESCE(NEW.modificato_da, 'sqlite'), lower(hex(randomblob(16))), date('now'), datetime('now'));
        END"""
    for campo in ("titolo", "stato", "operatore_id", "importo", "rup_email", "percorso_cartella", "valido_al")
]


def _metadata(versione: str) -> MetaData:
    """Copia del metadata dei dati: con "v7" senza le colonne facoltative."""
    if versione == "v8":
        return BaseDati.metadata
    md = MetaData()
    for t in BaseDati.metadata.sorted_tables:
        colonne = [c._copy() for c in t.columns if not facoltativa(c)]
        vincoli = [UniqueConstraint(*[c.name for c in v.columns], name=v.name)
                   for v in list(t.constraints) if isinstance(v, UniqueConstraint)]
        Table(t.name, md, *colonne, *vincoli)
    return md


async def crea_tabelle(conn: AsyncConnection, versione: str = "v8") -> None:
    """Crea le tabelle dei dati (e i trigger semplificati) nella connessione SQLite."""
    md = _metadata(versione)
    await conn.run_sync(md.create_all)
    if conn.dialect.name == "sqlite":
        for sql in _TRIGGER_SQLITE:
            await conn.execute(text(sql))


async def carica_campione(sessione: AsyncSession, versione: str = "v8") -> dict[str, int]:
    """Campione realistico (id fissi): ambiti, comuni, sedi, padiglioni, catasto, tipi di
    contratto, classificazioni, operatori, RUP, contratti, ruoli, interventi."""
    giorno = date(2026, 10, 8)
    creato = datetime(2026, 10, 8, 8, 9, 16)

    def s(**campi):  # colonne di sistema come nelle righe importate
        return {"uuid": f"00000000-0000-4000-8000-{len(_righe):012d}", "valido_dal": giorno, "creato_il": creato,
                "origine": campi.pop("origine", "import"), **campi}

    _righe: list = []

    class _Riga:  # raccoglie (modello, valori) e li inserisce con le sole colonne presenti
        def __init__(self, modello):
            self.modello = modello

        def __call__(self, **campi):
            return (self.modello, campi)

    def add(riga):
        _righe.append(riga)
        _da_inserire.append(riga)

    _da_inserire: list = []

    async def flush():
        while _da_inserire:
            modello, campi = _da_inserire.pop(0)
            await scrittura.inserisci(sessione, modello, None, campi, origine=None)

    for numero, nome, cc in ((1, "Ravenna", "RA01720"), (2, "Faenza", "RA01720"), (3, "Lugo", "RA01720"),
                             (4, "Cesena", "918"), (5, "Forli", "FOA000004A"), (6, "Rimini", "RN01000")):  # fmt: skip
        add(_Riga(Ambito)(**s(id=numero, numero=numero, nome=nome, centro_costo=cc, origine="manuale")))
    for id_, istat, nome, prov, ambito in ((51, "039014", "Ravenna", "RA", 1), (8, "039004", "Brisighella", "RA", 2),
                                           (15, "040007", "Cesena", "FC", 4), (49, "040032", "Predappio", "FC", 5),
                                           (53, "099014", "Rimini", "RN", 6), (20, "039010", "Faenza", "RA", 2)):  # fmt: skip
        add(_Riga(Comune)(**s(id=id_, codice_istat=istat, denominazione=nome, provincia=prov, ambito_id=ambito)))
    await flush()
    add(_Riga(Sede)(**s(id=1, codice="1TTT", denominazione="Territorio Ravenna", tipo="raggruppamento", categoria="ambito",
                 ambito_id=1, dismessa=False, origine="manuale")))  # fmt: skip
    add(_Riga(Sede)(**s(id=8, codice="1RAU", denominazione="Casa Circondariale", tipo="edificio", categoria="territorio",
                 ambito_id=1, comune_id=51, localita="Ravenna", indirizzo="Via Port'Aurea, 57", destinazione="Carceri",
                 in_manutenzione=False, dismessa=False)))  # fmt: skip
    add(_Riga(Sede)(**s(id=9, codice="1RAV", denominazione='Ospedale "S. Maria delle Croci" Ravenna', tipo="edificio",
                 categoria="ospedale", ambito_id=1, comune_id=51, localita="Ravenna", indirizzo="Viale Vincenzo Randi, 5",
                 destinazione="Ospedale", possesso="proprieta", possesso_dettaglio="Proprietà", in_manutenzione=True,
                 dismessa=False, superficie_interna_mq=Decimal("120392.10"), superficie_pavimentata_mq=Decimal("89905.96"),
                 superficie_verde_mq=Decimal("77086.98"), centro_costo="RA01071",
                 latitudine=Decimal("44.406700"), longitudine=Decimal("12.186200"))))  # fmt: skip
    add(_Riga(Sede)(**s(id=50, codice="2FBR", denominazione="Casa Salute Brisighella", tipo="edificio", categoria="distretto",
                 ambito_id=2, comune_id=8, localita="Brisighella", indirizzo="Via F.lli Cardinali Cicognani, 76",
                 destinazione="Casa della Salute", possesso="proprieta", in_manutenzione=True, dismessa=False,
                 superficie_interna_mq=Decimal("5703.38"), centro_costo="RA01663")))  # fmt: skip
    add(_Riga(Sede)(**s(id=100, codice="4CCE", denominazione="Centro Diurno - SERT Cesena", tipo="edificio",
                 categoria="territorio", ambito_id=4, comune_id=15, localita="Cesena",
                 indirizzo="Via Cerchia di S. Egidio, 2621", destinazione="Centro diurno Ser.T.", possesso="locazione",
                 possesso_dettaglio="LOCAZIONE", in_manutenzione=True, dismessa=False, centro_costo="987")))  # fmt: skip
    add(_Riga(Sede)(**s(id=300, codice="6RAB", denominazione="Distretto Rimini - UO CSM", tipo="edificio", categoria="territorio",
                 ambito_id=6, comune_id=53, localita="Rimini", indirizzo="Via Asili Baldini, 23/a",
                 destinazione="Uffici-Ambulatori", possesso="locazione", possesso_dettaglio="Locazione passiva",
                 dismessa=True, note="Dismessa il 01/07/2019 - Verbale tecnico n. 7", valido_dal=date(2019, 7, 1))))  # fmt: skip
    add(_Riga(Sede)(**s(id=320, codice="5TPR", denominazione="Terreno Predappio", tipo="terreno", categoria="terreno",
                 ambito_id=5, comune_id=49, possesso="proprieta", dismessa=False, da_reddito=True)))  # fmt: skip
    await flush()
    add(_Riga(Padiglione)(**s(id=1, codice="1RAU57A", sede_id=8, nome="Edificio unico", localita="Ravenna", comune_id=51,
                       indirizzo="Via Port'Aurea, 57 Ravenna")))  # fmt: skip
    add(_Riga(Padiglione)(**s(id=2, codice="1RAV001", sede_id=9, nome="Blocco 001", localita="Ravenna", comune_id=51,
                       indirizzo="Viale Randi, 5 Ravenna")))  # fmt: skip
    add(_Riga(Padiglione)(**s(id=3, codice="1RAV002", sede_id=9, nome="Blocco 002", localita="Ravenna", comune_id=51)))
    add(_Riga(Catasto)(**s(id=1, sede_id=9, comune_catastale_id=51, foglio="120", particella="1450", subalterno="1",
                    categoria="B/2", principale=True)))  # fmt: skip
    add(_Riga(Catasto)(**s(id=2, sede_id=50, comune_catastale_id=8, foglio="30", particella="210", principale=True)))
    for id_, sigla, nome in ((1, "AQ", "Accordo quadro"), (2, "CA", "Contratto applicativo"),
                             (3, "AD", "Affidamento diretto"), (4, "BG", "Bando di gara")):  # fmt: skip
        add(_Riga(TipoContratto)(**s(id=id_, sigla=sigla, denominazione=nome, origine="manuale")))
    for id_, sigla, nome, ordine in ((1, "NUOV", "Nuova realizzazione", 10), (2, "MSTR", "Manutenzione straordinaria", 30),
                                     (5, "VVF", "Prevenzione incendi", 50)):  # fmt: skip
        add(_Riga(Classificazione)(**s(id=id_, sigla=sigla, denominazione=nome, ordine=ordine, origine="manuale")))
    add(_Riga(Operatore)(**s(id=1, denominazione="Edilcostruzioni Romagna S.r.l.", tipo="impresa", partita_iva="01234567890",
                      pec="edilcostruzioni@pec.it", localita="Forlì")))  # fmt: skip
    add(_Riga(Operatore)(**s(id=2, denominazione="Studio Tecnico Rossi", tipo="professionista", codice_fiscale="RSSMRA70A01H199Z",
                      ordine_professionale="Ingegneri di Ravenna", numero_iscrizione="1234")))  # fmt: skip
    rup = {"id": 1, "nome": "Paolo Bianco", "email": "paolo.bianco@ausl.example.it", "attivo": True}
    if versione == "v8":
        rup |= {"titolo": "Ing.", "nome_firma": "Ing. Paolo Bianco"}
    add(_Riga(Rup)(**rup))
    add(_Riga(Rup)(id=2, nome="Luca Verdi", email="luca.verdi@ausl.example.it", attivo=True))
    # CUP del database unico (migrazione 0120): uno per ogni contratti.cup valido
    add(_Riga(Cup)(**s(id=1, codice="J91B25000010005", origine="aura")))
    await flush()
    contratti = [
        dict(id=1, codice="25L07", anno=2025, categoria="L", progressivo=7, sigla_operatore="DV", oggetto_breve="CaldaiaRiccione",
             titolo="Sostituzione caldaia della sede di Riccione", tipo_contratto_id=3, stato="esecuzione", operatore_id=1,
             cig="B123456789", cup="J91B25000010005", importo=Decimal("38500.00"), determina_numero="1234",
             determina_data=date(2025, 3, 14), data_inizio=date(2025, 4, 1), rup_email="paolo.bianco@ausl.example.it",
             percorso_cartella="CONTRATTI\\25\\L\\25L07_DV_CaldaiaRiccione"),
        dict(id=2, codice="24S05", anno=2024, categoria="S", progressivo=5, sigla_operatore="AS", oggetto_breve="ManutVerde",
             titolo="Accordo quadro per la manutenzione del verde", tipo_contratto_id=1, stato="esecuzione",
             importo=Decimal("250000.00"), data_inizio=date(2024, 2, 1), rup_email="paolo.bianco@ausl.example.it",
             percorso_cartella="CONTRATTI\\24\\S\\24S05_AS_ManutVerde"),
        dict(id=3, codice="25S11", anno=2025, categoria="S", progressivo=11, sigla_operatore="AS", oggetto_breve="VerdeRavenna",
             titolo="Contratto applicativo verde Ravenna 2025", tipo_contratto_id=2, padre_id=2, stato="esecuzione",
             operatore_id=1, importo=Decimal("42000.00"), percorso_cartella="CONTRATTI\\25\\S\\25S11_AS_VerdeRavenna"),
        dict(id=4, codice="23I34", anno=2023, categoria="I", progressivo=34, sigla_operatore="BB", oggetto_breve="DLCaldaia",
             titolo="Direzione lavori e CSE caldaia Riccione", stato="verifica", operatore_id=2, importo=Decimal("8900.00"),
             rup_email="paolo.bianco@ausl.example.it", percorso_cartella="CONTRATTI\\23\\I\\23I34_BB_DLCaldaia"),
        dict(id=5, codice="26L19", anno=2026, categoria="L", progressivo=19, sigla_operatore="XX", oggetto_breve="Antincendio",
             titolo="Adeguamento antincendio Ospedale di Ravenna", tipo_contratto_id=3, stato="istruttoria",
             data_inizio=None, rup_email="luca.verdi@ausl.example.it"),
        dict(id=6, codice="24UBT", anno=2024, categoria="U", sigla_operatore="ST", oggetto_breve="BT_Edison",
             titolo="Energia elettrica bassa tensione 2025", stato="esecuzione",
             percorso_cartella="CONTRATTI\\24\\U\\24UBT_ST_BT_Edison"),
    ]
    for c in contratti:
        if versione == "v8" and c["id"] == 1:
            c["classificazione_id"] = 2
        add(_Riga(Contratto)(**s(**c)))
    await flush()
    # CIG del database unico (migrazione 0120): il CIG di contratti.cig come principale
    add(_Riga(Cig)(**s(id=1, contratto_id=1, cig="B123456789", tipo="principale", stato="attivo", sistema="pcp",
                       origine="aura")))  # fmt: skip
    add(_Riga(ContrattoCup)(**s(id=1, contratto_id=1, cup_id=1, principale=True, origine="aura")))
    await flush()
    add(_Riga(Intervento)(**s(id=1, bitrix_id=501, codice="I25-12", titolo="Caldaia Riccione: sostituzione", categoria="lavori",
                       stato="Esecuzione", contratto_id=1, sede_id=9, classificazione_id=2, importo=Decimal("38500.00"),
                       ordine_di_lavoro="OdL 1", sincronizzato_il=creato)))  # fmt: skip
    ruolo_dl = dict(id=1, bitrix_id=701, titolo="DL caldaia Riccione", tipo_ruolo="Direttore dei lavori", contratto_id=4,
                    stato="Attivo", sincronizzato_il=creato)  # fmt: skip
    ruolo_cse = dict(id=2, bitrix_id=702, titolo="CSE caldaia Riccione", tipo_ruolo="Coordinatore per la sicurezza in esecuzione",
                     contratto_id=4, stato="Attivo", sincronizzato_il=creato)  # fmt: skip
    if versione == "v8":
        ruolo_dl["contratto_servito_id"] = 1
        ruolo_cse["contratto_servito_id"] = 1
        add(_Riga(Ruolo)(**s(id=3, bitrix_id=703, titolo="DEC verde", tipo_ruolo="Direttore dell'esecuzione", contratto_servito_id=3,
                      collega_nome="Mario Verdi", stato="Attivo", sincronizzato_il=creato)))  # fmt: skip
    add(_Riga(Ruolo)(**s(**ruolo_dl)))
    add(_Riga(Ruolo)(**s(**ruolo_cse)))
    await flush()
    await sessione.commit()
    return {"sedi": 7, "contratti": len(contratti)}


async def prepara(conn_o_motore, sessione_factory=None, versione: str = "v8") -> None:
    """Scorciatoia per i test: crea le tabelle e carica il campione (motore asincrono)."""
    motore = conn_o_motore
    async with motore.begin() as c:
        await crea_tabelle(c, versione)
    async with AsyncSession(motore, expire_on_commit=False) as s:
        await carica_campione(s, versione)
