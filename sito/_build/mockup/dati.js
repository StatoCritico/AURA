// Dati FITTIZI del mockup di AURA: ente, persone, imprese, codici fiscali, sedi e contratti sono
// inventati. I comuni sono comuni reali qualsiasi (codici ISTAT e Belfiore pubblici).
window.D = (() => {
  const ente = { nome: 'Azienda USL di Esempio', breve: 'AUSL di Esempio', dominio: 'aura.ausl-esempio.it' };
  const utente = {
    nome: 'Giulia Bianchi', username: 'g.bianchi', iniziale: 'G',
    ruoli: ['Amministratore', 'Redattore', 'Controllore', 'Gestore dei modelli'],
    ufficio: 'Ufficio tecnico – Patrimonio e manutenzioni', struttura: 'UT02 - Ufficio tecnico',
  };

  const ambiti = [
    { id: 1, numero: 1, nome: 'Nord', descrizione: 'Alta valle e comuni del nord', cdc: 'A100' },
    { id: 2, numero: 2, nome: 'Centro', descrizione: 'Capoluogo e cintura', cdc: 'A200' },
    { id: 3, numero: 3, nome: 'Est', descrizione: 'Valle orientale', cdc: 'A300' },
    { id: 4, numero: 4, nome: 'Sud', descrizione: 'Media valle e colline del sud', cdc: 'A400' },
    { id: 5, numero: 5, nome: 'Ovest', descrizione: 'Lago e colline occidentali', cdc: 'A500' },
    { id: 6, numero: 6, nome: 'Conca', descrizione: 'Conca e altopiano', cdc: 'A600' },
  ];
  const comuni = [
    ['054013', 'Città di Castello', 'PG', 1, 'C745'], ['054024', 'Gubbio', 'PG', 1, 'E256'],
    ['054039', 'Perugia', 'PG', 2, 'G478'], ['054001', 'Assisi', 'PG', 2, 'A475'],
    ['054018', 'Foligno', 'PG', 3, 'D653'], ['054051', 'Spoleto', 'PG', 3, 'I921'],
    ['054052', 'Todi', 'PG', 4, 'L188'], ['055023', 'Orvieto', 'TR', 4, 'G148'],
    ['054026', 'Magione', 'PG', 5, 'E805'], ['054017', 'Corciano', 'PG', 5, 'D016'],
    ['055032', 'Terni', 'TR', 6, 'L117'], ['055022', 'Narni', 'TR', 6, 'F844'],
  ].map(([istat, nome, prov, ambito, belfiore], i) => ({ id: i + 1, istat, nome, prov, ambito, belfiore }));
  const comune = n => comuni.find(c => c.nome === n);

  // sedi: codice NXXX (prima cifra = ambito)
  const sedi = [
    ['2OSP', 'Ospedale Centrale', 'edificio', 'Perugia', 'ospedale', 'indisponibile', 'Via dei Tigli 12', 38450, 4120, 21500],
    ['2CDC', 'Casa della Comunità Centro', 'edificio', 'Perugia', 'distretto', 'proprieta', 'Via del Mercato 4', 3820, 610, 450],
    ['2POL', 'Poliambulatorio San Marco', 'edificio', 'Perugia', 'distretto', 'locazione', 'Piazza San Marco 7', 1650, 0, 0],
    ['2ASS', 'Distretto di Assisi', 'edificio', 'Assisi', 'distretto', 'proprieta', 'Via Valle Verde 21', 2240, 380, 1200],
    ['1OCC', 'Ospedale di Città di Castello', 'edificio', 'Città di Castello', 'ospedale', 'indisponibile', 'Viale delle Querce 1', 24800, 3600, 15800],
    ['1GUB', 'Casa della Comunità di Gubbio', 'edificio', 'Gubbio', 'distretto', 'proprieta', 'Via dei Consoli 88', 2950, 420, 900],
    ['3FOL', 'Ospedale di Foligno', 'edificio', 'Foligno', 'ospedale', 'indisponibile', 'Via Fiume Topino 5', 29600, 5200, 18300],
    ['3SPO', 'Presidio di Spoleto', 'edificio', 'Spoleto', 'ospedale', 'indisponibile', 'Via del Ponte 3', 17200, 2100, 9600],
    ['3MAG', 'Magazzino economale', 'edificio', 'Foligno', 'supporto', 'proprieta', 'Via dell\'Industria 40', 4100, 2600, 0],
    ['4TOD', 'Casa della Comunità di Todi', 'edificio', 'Todi', 'distretto', 'proprieta', 'Via della Consolazione 2', 2480, 300, 650],
    ['4ORV', 'Ospedale di Orvieto', 'edificio', 'Orvieto', 'ospedale', 'indisponibile', 'Località Ciconia 9', 19800, 3100, 22500],
    ['5MAG', 'Ambulatorio di Magione', 'edificio', 'Magione', 'territorio', 'comodato', 'Via del Lago 15', 640, 0, 120],
    ['5COR', 'Consultorio di Corciano', 'edificio', 'Corciano', 'territorio', 'locazione', 'Via Monte Malbe 6', 420, 0, 0],
    ['6TER', 'Ospedale di Terni Est', 'edificio', 'Terni', 'ospedale', 'indisponibile', 'Viale della Stazione 30', 31200, 4800, 16400],
    ['6NAR', 'Casa della Comunità di Narni', 'edificio', 'Narni', 'distretto', 'proprieta', 'Via Flaminia 120', 2300, 260, 780],
    ['6EXS', 'Ex sanatorio collinare', 'edificio', 'Narni', 'territorio', 'proprieta', 'Strada di Colle Alto', 5600, 0, 8400],
    ['2T01', 'Terreno agricolo Pian del Rio', 'terreno', 'Perugia', 'terreno', 'proprieta', 'Località Pian del Rio', 0, 0, 0],
    ['4T02', 'Terreno di Ciconia', 'terreno', 'Orvieto', 'terreno', 'proprieta', 'Località Ciconia', 0, 0, 0],
    ['3T03', 'Fondo Valle Umbra', 'terreno', 'Foligno', 'terreno', 'proprieta', 'Via della Bonifica', 0, 0, 0],
    ['1EXO', 'Ex ospedale vecchio', 'edificio', 'Città di Castello', 'territorio', 'proprieta', 'Via Vecchia 3', 8800, 0, 1400],
  ].map(([codice, denominazione, tipo, nomeComune, categoria, possesso, indirizzo, sint, spav, sverde], i) => ({
    id: 101 + i, codice, denominazione, tipo, comune: nomeComune, categoria, possesso, indirizzo,
    ambito: Number(codice[0]), sint, spav, sverde, dismessa: codice === '1EXO' || codice === '6EXS',
    reddito: codice === '2T01' || codice === '3T03' || codice === '6EXS',
    manut: ['2OSP', '3FOL', '4ORV'].includes(codice), infocad: i % 3 !== 2, planimetrie: i % 4 !== 3,
    lat: (43.1 + (i % 5) * 0.07).toFixed(6), lon: (12.39 + (i % 7) * 0.05).toFixed(6), cdc: 'C' + (2100 + i * 7),
  }));
  const sede = c => sedi.find(s => s.codice === c);

  const padiglioni = [
    ['2OSPA01', '2OSP', 'Monoblocco', 'Degenze e blocco operatorio'], ['2OSPA02', '2OSP', 'Padiglione B', 'Pronto soccorso e diagnostica'],
    ['2OSPA03', '2OSP', 'Padiglione C', 'Ambulatori e day hospital'], ['2OSPA04', '2OSP', 'Centrale tecnologica', 'Centrale termica e gruppi elettrogeni'],
    ['2OSPA05', '2OSP', 'Padiglione Servizi', 'Mensa, spogliatoi, archivio'], ['3FOLA01', '3FOL', 'Corpo centrale', 'Degenze'],
    ['3FOLA02', '3FOL', 'Corpo nord', 'Poliambulatorio'], ['3FOLA03', '3FOL', 'Centrale termica', 'Impianti'],
    ['6TERA01', '6TER', 'Blocco A', 'Degenze mediche'], ['6TERA02', '6TER', 'Blocco B', 'Area chirurgica'],
  ];

  // catasto: sede, comune catastale, foglio, particella, sub, categoria, superficie, principale
  const catasto = [
    ['2OSP', 'Perugia', '251', '118', '1', 'B/2', 38200, true], ['2OSP', 'Perugia', '251', '118', '2', 'D/1', 120, false],
    ['2OSP', 'Perugia', '251', '119', '', 'Ente urbano', 6400, false], ['2OSP', 'Perugia', '251', '342', '3', 'C/6', 410, false],
    ['2CDC', 'Perugia', '232', '77', '5', 'B/4', 3820, true], ['2POL', 'Perugia', '240', '1021', '12', 'A/10', 1650, true],
    ['2ASS', 'Assisi', '58', '412', '1', 'B/4', 2240, true], ['1OCC', 'Città di Castello', '128', '55', '1', 'B/2', 24800, true],
    ['1GUB', 'Gubbio', '201', '930', '2', 'B/4', 2950, true], ['3FOL', 'Foligno', '210', '64', '1', 'B/2', 29600, true],
    ['3FOL', 'Foligno', '210', '65', '', 'Seminativo', 5400, false], ['3SPO', 'Spoleto', '139', '301', '1', 'B/2', 17200, true],
    ['4TOD', 'Todi', '97', '288', '4', 'B/4', 2480, true], ['4ORV', 'Orvieto', '172', '511', '1', 'B/2', 19800, true],
    ['6TER', 'Terni', '115', '902', '1', 'B/2', 31200, true], ['2T01', 'Perugia', '305', '45', '', 'Seminativo irriguo', 18250, true],
  ];

  const operatori = [
    ['Costruzioni Aurora S.r.l.', 'impresa', '01234560541', '01234560541', 'costruzioniaurora@pec.example', 'Via dei Mestieri 14', 'Perugia', '', ''],
    ['Impianti Delta S.p.A.', 'impresa', '02345670552', '02345670552', 'impiantidelta@pec.example', 'Zona industriale 3', 'Terni', '', ''],
    ['Termotecnica Esempio S.r.l.', 'impresa', '03456780547', '03456780547', 'termotecnica@pec.example', 'Via Volta 22', 'Foligno', '', ''],
    ['Verde Servizi Soc. Coop.', 'impresa', '04567890546', '04567890546', 'verdeservizi@pec.example', 'Strada dei Pioppi 5', 'Corciano', '', ''],
    ['Elettroservice Centro S.r.l.', 'impresa', '05678900543', '05678900543', 'elettroservice@pec.example', 'Via Galvani 8', 'Assisi', '', ''],
    ['Facility Gamma S.p.A.', 'impresa', '06789010558', '06789010558', 'facilitygamma@pec.example', 'Viale Europa 101', 'Narni', '', ''],
    ['Consorzio Stabile Orizzonte', 'impresa', '07890120549', '07890120549', 'orizzonte@pec.example', 'Via del Lavoro 2', 'Perugia', '', ''],
    ['Ing. Luca Neri', 'professionista', '08901230540', 'NRELCU78C12G478K', 'luca.neri@pec.example', 'Via Pascoli 9', 'Perugia', 'Ordine degli Ingegneri di Perugia', 'A2731'],
    ['Studio Associato Rossi & Verdi', 'professionista', '09012340547', '09012340547', 'studiorv@pec.example', 'Corso Cavour 40', 'Foligno', 'Ordine degli Architetti di Perugia', '1188'],
    ['Geol. Chiara Fabbri', 'professionista', '09123450556', 'FBBCHR84D55L117W', 'chiara.fabbri@pec.example', 'Via Carducci 3', 'Terni', 'Ordine dei Geologi', '412'],
    ['Unione dei Comuni del Lago', 'ente', '', '91012340547', 'unionelago@pec.example', 'Piazza del Municipio 1', 'Magione', '', ''],
  ].map(([denominazione, tipo, piva, cf, pec, indirizzo, localita, ordine, iscr], i) =>
    ({ id: 501 + i, denominazione, tipo, piva, cf, pec, indirizzo, localita, ordine, iscr }));

  const rup = [
    ['Marco Ferretti', 'Ing.', 'm.ferretti@ausl-esempio.it', true, 9, 'Marco', 'Ferretti', 'FRRMRC72B14G478T', 'Perugia', 'UO Lavori e progettazione'],
    ['Laura Conti', 'Arch.', 'l.conti@ausl-esempio.it', true, 7, 'Laura', 'Conti', 'CNTLRA80E52D653S', 'Foligno', 'UO Patrimonio'],
    ['Paolo Riva', 'Geom.', 'p.riva@ausl-esempio.it', true, 5, 'Paolo', 'Riva', 'RVIPLA75L20L117C', 'Terni', 'UO Manutenzioni'],
    ['Sara Galli', 'Ing.', 's.galli@ausl-esempio.it', true, 6, 'Sara', 'Galli', 'GLLSRA83H41E256P', 'Gubbio', 'UO Impianti ed energia'],
    ['Andrea Moretti', 'Dott.', 'a.moretti@ausl-esempio.it', true, 3, 'Andrea', 'Moretti', 'MRTNDR79A01G148J', 'Orvieto', 'UO Gare e contratti'],
    ['Elena Sartori', 'Ing.', 'e.sartori@ausl-esempio.it', false, 0, 'Elena', 'Sartori', 'SRTLNE70T62C745Z', 'Città di Castello', 'UO Lavori e progettazione'],
  ].map(([nome, titolo, email, attivo, contratti, n, c, cf, luogo, uo], i) =>
    ({ id: 31 + i, nome, titolo, email, attivo, contratti, n, c, cf, luogo, uo }));
  const nomeRup = e => { const r = rup.find(x => x.email === e); return r ? `${r.titolo} ${r.nome}` : ''; };

  const assistenti = [
    ['Davide Lori', 'd.lori@ausl-esempio.it', 'Collaboratore tecnico', 'Ing. Marco Ferretti', '26L03, AQ03CA04', true],
    ['Francesca Pini', 'f.pini@ausl-esempio.it', 'Assistente amministrativo', 'Arch. Laura Conti', '26S12, GS05', true],
    ['Matteo Serra', 'm.serra@ausl-esempio.it', 'Collaboratore tecnico', 'Ing. Sara Galli', '26E02, 27G01', true],
    ['Irene Dal Monte', 'i.dalmonte@ausl-esempio.it', 'Istruttore amministrativo', 'Geom. Paolo Riva', '26F07', true],
    ['Simone Vitali', 's.vitali@ausl-esempio.it', 'Collaboratore tecnico', 'Ing. Marco Ferretti', 'AQ03', false],
  ];

  const tipi = [
    ['AD', 'Affidamento diretto'], ['PN', 'Procedura negoziata'], ['PA', 'Procedura aperta'],
    ['AQ', 'Accordo quadro'], ['CA', 'Contratto applicativo'], ['BG', 'Bando di gara'], ['GS', 'Global service'], ['CV', 'Convenzione'],
  ];
  const classificazioni = [
    ['MO', 'Manutenzione ordinaria'], ['MS', 'Manutenzione straordinaria'], ['NC', 'Nuova costruzione'], ['EN', 'Efficienza energetica'],
    ['AN', 'Adeguamento antincendio'], ['SI', 'Adeguamento sismico'], ['IM', 'Impianti'], ['SV', 'Servizi'],
  ];
  const categorie = [['F', 'Forniture'], ['L', 'Lavori'], ['I', 'Servizi professionali'], ['S', 'Servizi'],
    ['E', 'Servizi professionali energy'], ['U', 'Utenze'], ['P', 'Patrimonio'], ['O', 'Occasionali'], ['R', 'PNRR'], ['A', 'Emergenze e calamità']];
  const codiciAppalti = [['CC01', 'D.Lgs. 50/2016', '2016-04-19', '2023-06-30'], ['CC02', 'D.Lgs. 36/2023', '2023-07-01', ''],
    ['CC03', 'D.Lgs. 36/2023 con il correttivo (D.Lgs. 209/2024)', '2024-12-31', '']];
  const tipiRuolo = [['DL', 'Direttore dei lavori'], ['DEC', 'Direttore dell\'esecuzione'], ['CSE', 'Coordinatore della sicurezza in esecuzione'],
    ['CSP', 'Coordinatore della sicurezza in progettazione'], ['COL', 'Collaudatore'], ['PRO', 'Progettista'], ['VER', 'Verificatore del progetto'],
    ['ARUP', 'Assistente al RUP']];

  // contratti: codice, anno, categoria, sigla, titolo, oggetto breve, tipo, fase, classificazione, operatore, rup, cig, cup,
  // importo, det n, det data, inizio, fine, famiglia
  const contratti = [
    ['26L03', 2026, 'L', 'UT', 'Rifacimento delle coperture del Padiglione B dell\'Ospedale Centrale', 'CopertPadB', 'AD', 'esecuzione', 'MS', 'Costruzioni Aurora S.r.l.', 'm.ferretti@ausl-esempio.it', 'B4F2A19C07', 'E91B26000120005', 138500, '412', '2026-03-18', '2026-05-04', '2026-11-30', 'diretto'],
    ['26S12', 2026, 'S', 'UT', 'Servizio di manutenzione del verde delle sedi dell\'ambito Centro', 'VerdeCentro', 'AD', 'esecuzione', 'SV', 'Verde Servizi Soc. Coop.', 'l.conti@ausl-esempio.it', 'B4F7C22A11', '', 74800, '455', '2026-04-02', '2026-04-15', '2027-04-14', 'diretto'],
    ['26F07', 2026, 'F', 'UT', 'Fornitura di gruppi di continuità per le sale operatorie', 'UPS SaleOp', 'AD', 'affidamento', 'IM', 'Elettroservice Centro S.r.l.', 'p.riva@ausl-esempio.it', 'B4FA0D3E92', '', 46200, '501', '2026-05-12', '', '', 'diretto'],
    ['26I04', 2026, 'I', 'UT', 'Incarico di progettazione esecutiva dell\'adeguamento antincendio della Casa della Comunità di Todi', 'PEAntincTodi', 'AD', 'esecuzione', 'AN', 'Ing. Luca Neri', 'm.ferretti@ausl-esempio.it', 'B4F9E01276', 'E31H26000340002', 39600, '388', '2026-03-05', '2026-03-20', '2026-09-30', 'diretto'],
    ['26E02', 2026, 'E', 'UT', 'Diagnosi energetica e APE dei presidi ospedalieri', 'DiagnosiEnerg', 'AD', 'istruttoria', 'EN', 'Studio Associato Rossi & Verdi', 's.galli@ausl-esempio.it', '', '', 28900, '', '', '', '', 'diretto'],
    ['26L09', 2026, 'L', 'UT', 'Adeguamento sismico del Distretto di Assisi', 'SismicaAssisi', 'PN', 'gara', 'SI', '', 'm.ferretti@ausl-esempio.it', 'B5012C8D44', 'E21B26000510006', 612000, '590', '2026-07-21', '', '', 'diretto'],
    ['25L14', 2025, 'L', 'UT', 'Ristrutturazione dei locali del Poliambulatorio San Marco', 'RistrSanMarco', 'AD', 'collaudo', 'MS', 'Costruzioni Aurora S.r.l.', 'l.conti@ausl-esempio.it', 'A9C3E77B10', 'E91B25000880003', 96400, '1022', '2025-10-08', '2025-11-03', '2026-06-30', 'diretto'],
    ['AQ03', 2025, 'L', 'UT', 'Accordo quadro per la manutenzione edile delle sedi aziendali 2025-2028', 'AQManutEdile', 'AQ', 'esecuzione', 'MO', 'Consorzio Stabile Orizzonte', 'm.ferretti@ausl-esempio.it', 'A9B1D02F55', '', 2400000, '845', '2025-07-15', '2025-09-01', '2028-08-31', 'accordo_quadro'],
    ['AQ04', 2026, 'L', 'UT', 'Accordo quadro per la manutenzione degli impianti elettrici e speciali', 'AQElettrici', 'AQ', 'esecuzione', 'IM', 'Impianti Delta S.p.A.', 's.galli@ausl-esempio.it', 'B4E2208A31', '', 1800000, '120', '2026-01-28', '2026-03-01', '2029-02-28', 'accordo_quadro'],
    ['AQ03CA04', 2026, 'L', 'UT', 'Contratto applicativo n. 4: interventi edili nelle sedi dell\'ambito Centro', 'CA04Centro', 'CA', 'esecuzione', 'MO', 'Consorzio Stabile Orizzonte', 'm.ferretti@ausl-esempio.it', 'B4F55A0E19', 'E91B26000280007', 385000, '377', '2026-02-26', '2026-03-16', '2026-12-31', 'contratto_applicativo'],
    ['AQ03CA05', 2026, 'L', 'UT', 'Contratto applicativo n. 5: interventi edili nelle sedi dell\'ambito Est', 'CA05Est', 'CA', 'esecuzione', 'MO', 'Consorzio Stabile Orizzonte', 'l.conti@ausl-esempio.it', 'B4F55A0F2A', '', 290000, '378', '2026-02-26', '2026-03-16', '2026-12-31', 'contratto_applicativo'],
    ['AQ04CA01', 2026, 'L', 'UT', 'Contratto applicativo n. 1: impianti elettrici del presidio di Spoleto', 'CA01Spoleto', 'CA', 'affidamento', 'IM', 'Impianti Delta S.p.A.', 's.galli@ausl-esempio.it', 'B5101E7C03', '', 210000, '602', '2026-07-30', '', '', 'contratto_applicativo'],
    ['27G01', 2027, 'L', 'UT', 'Gara per la nuova Casa della Comunità di Corciano', 'GaraCdCCorciano', 'BG', 'pianificazione', 'NC', '', 'a.moretti@ausl-esempio.it', '', 'E61B26000990001', 3450000, '', '', '', '', 'gara'],
    ['26G02', 2026, 'S', 'UT', 'Gara per il servizio di pulizia delle sedi territoriali', 'GaraPulizie', 'BG', 'gara', 'SV', '', 'a.moretti@ausl-esempio.it', 'B4FF0912AB', '', 1250000, '533', '2026-06-10', '', '', 'gara'],
    ['GS05', 2024, 'S', 'UT', 'Global service per la gestione e la manutenzione degli impianti termici e di climatizzazione', 'GSTermici', 'GS', 'esecuzione', 'EN', 'Termotecnica Esempio S.r.l.', 's.galli@ausl-esempio.it', 'A3D7720B88', '', 5900000, '1290', '2024-11-20', '2025-01-01', '2030-12-31', 'global'],
    ['GS06', 2025, 'S', 'UT', 'Global service per la manutenzione degli immobili dell\'ambito Conca', 'GSConca', 'GS', 'esecuzione', 'MO', 'Facility Gamma S.p.A.', 'p.riva@ausl-esempio.it', 'A8E0119C42', '', 2750000, '701', '2025-06-12', '2025-07-01', '2030-06-30', 'global'],
  ].map(([codice, anno, categoria, sigla, titolo, breve, tipo, fase, classif, operatore, rupEmail, cig, cup, importo, detn, detd, inizio, fine, famiglia], i) =>
    ({ id: 9001 + i, codice, anno, categoria, sigla, titolo, breve, tipo, fase, classif, operatore, rupEmail, cig, cup, importo, detn, detd, inizio, fine, famiglia,
       cartella: `CONTRATTI\\${codice.startsWith('AQ') || codice.startsWith('GS') ? codice.slice(0, 4) : String(anno).slice(2)}\\${categoria}\\${codice}_${sigla}_${breve}`,
       ccnn: anno >= 2025 ? 'CC03' : 'CC02', padre: codice.length === 8 ? codice.slice(0, 4) : '' }));
  const contratto = c => contratti.find(x => x.codice === c);

  // ordini di lavoro di AQ03CA04 (e di 26L03)
  const ordini = [
    ['AQ03CA04 OdL 01', 'emesso', 'Rifacimento dei servizi igienici del piano terra', '2CDC – Casa della Comunità Centro', 'Bagni PT', '', '2026-03-20', '2026-04-06', '2026-05-29', 42800, 'U.2.02.01.09'],
    ['AQ03CA04 OdL 02', 'in corso', 'Impermeabilizzazione della copertura piana del Padiglione Servizi', '2OSP – Ospedale Centrale', 'Copertura Pad. Servizi', 'E91B26000280007', '2026-04-14', '2026-05-04', '2026-07-31', 96500, 'U.2.02.01.09'],
    ['AQ03CA04 OdL 03', 'in corso', 'Tinteggiature e controsoffitti del day hospital', '2OSP – Ospedale Centrale', 'Day hospital', '', '2026-05-11', '2026-06-03', '2026-08-28', 58300, 'U.1.03.02.09'],
    ['AQ03CA04 OdL 04', 'emesso', 'Rampa di accesso e parapetti dell\'ingresso principale', '2POL – Poliambulatorio San Marco', 'Accessibilità ingresso', '', '2026-09-02', '', '', 31700, 'U.2.02.01.09'],
    ['AQ03CA04 OdL 05', 'annullato', 'Sostituzione dei serramenti dell\'archivio', '2OSP – Ospedale Centrale', 'Serramenti archivio', '', '2026-09-15', '', '', 0, ''],
  ];
  const ruoli = [
    ['Direttore dei lavori', 'DL AQ03CA04', 'Ing. Marco Ferretti', 'esecuzione', '2026-03-16', '', 0],
    ['Coordinatore della sicurezza in esecuzione', 'CSE AQ03CA04', 'Geom. Paolo Riva', 'esecuzione', '2026-03-16', '', 0],
    ['Assistente al RUP', 'Supporto amministrativo', 'Davide Lori', 'esecuzione', '2026-03-16', '', 0],
    ['Collaudatore', 'CRE', 'Ing. Luca Neri', 'pianificazione', '', '', 4800],
  ];
  const storico = [
    ['18/12/2026 10:42', 'stato', 'affidamento', 'esecuzione', 'g.bianchi'],
    ['02/12/2026 16:05', 'importo', '372.000,00', '385.000,00', 'm.ferretti'],
    ['21/11/2026 09:13', 'data_fine', '30/11/2026', '31/12/2026', 'm.ferretti'],
    ['14/03/2026 11:30', 'cig', '', 'B4F55A0E19', 'f.pini'],
    ['26/02/2026 15:47', 'titolo', 'Contratto applicativo n. 4', 'Contratto applicativo n. 4: interventi edili nelle sedi dell\'ambito Centro', 'f.pini'],
  ];

  const fasi = [['00', 'Corrisp', 'Corrispondenza con operatori economici, uffici ed enti non legata a una fase precisa'], ['01', 'Istruttoria', 'Modulo RUP, dichiarazioni RUP/DEC (conflitto d\'interessi), preventivo'],
    ['02', 'Normativa', 'Normativa, circolari, esempi di atti riferiti al contratto'], ['03', 'Allegati', 'CSA, disciplinare, elaborati progettuali e documenti posti a base dell\'affidamento'],
    ['05', 'Indizione', 'Determina/decisione a contrarre, atto di indizione della procedura'], ['06', 'Pubblicazioni', 'Avvisi e pubblicazioni'], ['08', 'Invito', 'Lettere di invito'], ['09', 'CIG CUP', 'Richiesta CIG e CUP'],
    ['10', 'Quesiti', 'Quesiti e risposte'], ['12', 'Busta Amm', 'Documentazione amministrativa'], ['13', 'Busta Tec', 'Offerta tecnica'], ['14', 'Busta Eco', 'Offerta economica'],
    ['16', 'Commissione', 'Nomina della commissione'], ['17', 'Seggio Gara', 'Seggio di gara'], ['18', 'Verbali', 'Verbali di gara'], ['20', 'Controlli', 'Verifica dei requisiti'],
    ['21', 'Soccorso', 'Soccorso istruttorio'], ['23', 'Aggiudicazione', 'Determina di aggiudicazione'], ['25', 'Deroghe', 'Deroghe'], ['26', 'Accesso Atti', 'Accesso agli atti'], ['29', 'Contratto', 'Contratto e lettera commerciale'],
    ['31', 'DOCFAP', 'Documento di fattibilità delle alternative progettuali'], ['32', 'DIP', 'Documento di indirizzo alla progettazione'], ['33', 'PFTE', 'Progetto di fattibilità tecnico-economica'],
    ['34', 'Esecutivo', 'Progetto esecutivo'], ['35', 'Verifica', 'Verifica del progetto'], ['36', 'Validazione', 'Validazione del progetto'], ['37', 'Pareri', 'Pareri e autorizzazioni'],
    ['40', 'Professionisti', 'Incarichi ai professionisti'], ['41', 'Modifiche', 'Modifiche del contratto'], ['42', 'Opzioni', 'Opzioni'], ['43', 'Varianti', 'Varianti'],
    ['44', 'Ordini', 'Ordini di lavoro e ordini di servizio'], ['45', 'Fatture', 'Fatture e liquidazioni'], ['47', 'Consegna', 'Verbale di consegna'], ['48', 'Esecuzione', 'Esecuzione'],
    ['49', 'Contab', 'Contabilità dei lavori'], ['50', 'Subaffidamenti', 'Subaffidamenti'], ['51', 'Subappalti', 'Autorizzazioni al subappalto'], ['52', 'Proroghe', 'Proroghe'],
    ['53', 'Sospensioni', 'Sospensioni e riprese'], ['54', 'Ultimazione', 'Certificato di ultimazione'], ['56', 'Allacci', 'Allacci alle reti'], ['57', 'Scia VVF', 'SCIA antincendio'],
    ['58', 'Doc Tecnica', 'Documentazione tecnica'], ['59', 'Prove Verifiche', 'Prove e verifiche'], ['91', 'CRE', 'Certificato di regolare esecuzione'], ['93', 'Reg Esec', 'Regolare esecuzione'],
    ['95', 'Collaudo', 'Collaudo'], ['97', 'Consegna Finale', 'Consegna finale'], ['98', 'Revoca', 'Revoca'], ['99', 'Archivio', 'Archivio']];

  const atti = [
    ['Affidamento diretto dei lavori di rifacimento delle coperture del Padiglione B', '26L03 – Rifacimento delle coperture del Padiglione B', '23 Aggiudicazione', 'Determina di affidamento diretto (art. 50 D.Lgs. 36/2023)', '18 dati su 18 · checklist superata', '19/12/2026', true],
    ['Approvazione dell\'ordine di lavoro n. 3 del contratto applicativo AQ03CA04', 'AQ03CA04 – Contratto applicativo n. 4', '44 Ordini', 'Ordine di lavoro su accordo quadro', '11 dati su 14', '18/12/2026', true],
    ['Liquidazione della fattura n. 27/2026 per il servizio di manutenzione del verde', '26S12 – Servizio di manutenzione del verde', '45 Fatture', 'Determina di liquidazione', '9 dati su 9', '16/12/2026', true],
    ['Nomina del collaudatore dei lavori di ristrutturazione del Poliambulatorio', '25L14 – Ristrutturazione dei locali del Poliambulatorio', '40 Professionisti', 'Nomina di un professionista', '6 dati su 12', '11/12/2026', true],
    ['Proroga tecnica del servizio di pulizia delle sedi territoriali', 'atto libero', '', 'Determina generica', '4 dati su 7', '02/12/2026', false],
  ];

  const norme = [
    ['D.Lgs. 36/2023', 'Codice dei contratti pubblici', 'vigente', 'Normattiva'],
    ['D.Lgs. 81/2008', 'Testo unico sulla salute e sicurezza sul lavoro', 'vigente', 'Normattiva'],
    ['D.P.R. 380/2001', 'Testo unico dell\'edilizia', 'vigente', 'Normattiva'],
    ['D.M. 3 agosto 2015', 'Codice di prevenzione incendi', 'vigente', 'Normattiva'],
    ['D.Lgs. 33/2013', 'Riordino della disciplina sulla pubblicità, trasparenza e diffusione di informazioni', 'vigente', 'Normattiva'],
    ['L. 241/1990', 'Nuove norme sul procedimento amministrativo', 'vigente', 'Normattiva'],
    ['D.M. 18 settembre 2002', 'Regola tecnica di prevenzione incendi per le strutture sanitarie', 'vigente', 'Normattiva'],
    ['D.M. 19 marzo 2015', 'Aggiornamento della regola tecnica per le strutture sanitarie', 'vigente', 'Normattiva'],
  ];

  const argomenti = [['ambiente', 'Ambiente'], ['edilizia', 'Edilizia'], ['lavori_pubblici', 'Lavori pubblici'], ['antincendio', 'Prevenzione incendi'],
    ['energia', 'Energia'], ['sicurezza', 'Sicurezza sul lavoro'], ['impianti', 'Impianti'], ['sanita', 'Sanità']];

  const gruppi = [['Admin', 3, 'tutti i ruoli'], ['Amministrativi', 14, '4 ruoli'], ['RUP', 9, '3 ruoli'], ['Tecnici', 21, '1 ruoli'],
    ['Energia', 4, '1 ruoli'], ['Provveditore', 5, '3 ruoli'], ['Visitatori', 12, '0 ruoli']];

  const utenti = [
    ['Giulia Bianchi', 'g.bianchi', 'Admin', 'UT02 - Ufficio tecnico', 'Active Directory', '19/12/2026 08:41', 'attivo'],
    ['Marco Ferretti', 'm.ferretti', 'RUP', 'UT02 - Ufficio tecnico', 'Active Directory', '19/12/2026 08:12', '—'],
    ['Laura Conti', 'l.conti', 'RUP', 'PA01 - Patrimonio', 'Active Directory', '18/12/2026 17:55', '—'],
    ['Francesca Pini', 'f.pini', 'Amministrativi', 'AM03 - Gare e contratti', 'Active Directory', '19/12/2026 09:02', '—'],
    ['Davide Lori', 'd.lori', 'Tecnici', 'UT02 - Ufficio tecnico', 'Active Directory', '17/12/2026 14:20', '—'],
    ['Sara Galli', 's.galli', 'Energia', 'EN01 - Energia', 'Keycloak', '19/12/2026 07:58', '—'],
    ['Andrea Moretti', 'a.moretti', 'Provveditore', 'AM03 - Gare e contratti', 'Active Directory', '15/12/2026 11:31', '—'],
    ['Roberto Gatti', 'r.gatti', 'Admin', 'SI01 - Sistemi informativi', 'Utente dell\'app', '19/12/2026 07:30', 'attivo'],
    ['Chiara Vento', 'c.vento', 'Visitatori', '—', 'Active Directory', '12/12/2026 10:04', '—'],
  ];

  const registroIa = [
    ['19/12/2026 09:14', 'g.bianchi', 'Assistente (chat)', 'Risposta con fonti', 'conversazione', 'qwen3-32b', 'interno', 'basso', false, 1840, 2210, 6120, 'Riuscita', 'non necessario', '—'],
    ['19/12/2026 09:02', 'f.pini', 'Verifica con checklist', 'Controllo dei requisiti', 'bozza 8f2c…', 'qwen3-32b', 'interno', 'medio', false, 12800, 3920, 21400, 'Riuscita', 'non necessario', '—'],
    ['19/12/2026 08:57', 'm.ferretti', 'Assistente specialistico', 'Prevenzione incendi', 'conversazione', 'modello esterno', 'esterno', 'basso', true, 2310, 2890, 8800, 'Riuscita', 'consentita (pseudonimi: 2)', '—'],
    ['19/12/2026 08:31', 'automatico', 'Argomenti: giro notturno', 'Classificazione delle novità', 'argomento energia', 'qwen3-32b', 'interno', 'basso', false, 9200, 640, 15100, 'Riuscita', 'non necessario', '—'],
    ['18/12/2026 18:20', 'l.conti', 'Assistente (riassunto)', 'Riassunto di 2 documenti', 'conversazione', 'qwen3-32b', 'interno', 'alto', false, 22100, 1460, 30400, 'Riuscita', 'non necessario', 'istruzioni ostili ignorate'],
    ['18/12/2026 17:02', 's.galli', 'Assistente (chat)', 'Risposta', 'conversazione', 'modello esterno', 'esterno', 'alto', true, 0, 0, 120, 'Bloccata', 'bloccata: dati sanitari', '—'],
  ];

  const servizi = [
    ['Servizi di base', [['Database', 'ok'], ['Coda dei lavori (RabbitMQ)', 'ok'], ['Posta in uscita', 'ok']]],
    ['Modelli linguistici', [['Modello linguistico (gateway)', 'ok'], ['Modello di embedding', 'ok'], ['Modello esterno (facoltativo)', 'avviso']]],
    ['Documenti', [['Conversione dei documenti (converter)', 'ok'], ['RAG dell\'ente', 'ok']]],
    ['Normativa', [['Normattiva: aggiornamento notturno', 'ok'], ['Normattiva: API OpenData', 'ok']]],
    ['Patrimonio e archivi', [['Servizio visure catastali', 'ok'], ['Contorni catastali (WFS)', 'ok'], ['Cartella CONTRATTI', 'ok'], ['Spazio dell\'archivio', 'avviso']]],
    ['Server MCP', [['Server MCP: Normattiva (normattiva-mcp)', 'ok'], ['Server MCP: Dati catastali e territoriali (Zornade)', 'ok'],
      ['Server MCP: Assistente specialistico', 'ok'], ['Server MCP: Posti letto e degenze (SISEPS)', 'ok'], ['Server MCP: Contratti pubblici (ANAC)', 'nc']]],
  ];

  return { ente, utente, ambiti, comuni, comune, sedi, sede, padiglioni, catasto, operatori, rup, nomeRup, assistenti, tipi, classificazioni,
    categorie, codiciAppalti, tipiRuolo, contratti, contratto, ordini, ruoli, storico, fasi, atti, norme, argomenti, gruppi, utenti, registroIa, servizi };
})();
