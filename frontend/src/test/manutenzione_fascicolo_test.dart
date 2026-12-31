import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/manutenzione/comune_manutenzione.dart';
import 'package:atti_pa/ui/manutenzione/documenti_cartella.dart';
import 'package:atti_pa/ui/manutenzione/documenti_riga.dart';
import 'package:atti_pa/ui/manutenzione/fascicolo_page.dart';
import 'package:atti_pa/ui/manutenzione/nuovi_impianti_page.dart';
import 'package:atti_pa/ui/manutenzione/pratiche_inail.dart';
import 'package:atti_pa/ui/patrimonio/edifici_mappa_page.dart';
import 'package:atti_pa/ui/patrimonio/navigazione.dart';
import 'package:atti_pa/ui/patrimonio/scheda_singola.dart';
import 'package:atti_pa/ui/patrimonio/vista_mappa.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Manutenzione (23/12/2026): documenti delle righe dei registri, stato per sede, fascicolo e nuovi impianti.
void main() {
  setUp(PermessoScheda.azzera);

  late List<(String, Object?)> chiamate;

  Map<String, Object?> documento({bool presente = true}) => {
        'id': 7, 'tipo': 'verbale di verifica', 'nome': 'verbale.pdf', 'percorso': 'M/verbale.pdf', 'byte': 2048, 'data': '2025-02-28',
        'scadenza': '2025-12-31', 'scaduto': true, 'collegato': false, 'presente': presente, 'motivo': presente ? null : 'File non trovato sul disco',
      };
  Map<String, Object?> documenti({String? avviso, bool presente = true}) => {
        'documenti': [documento(presente: presente)], 'tipi': ['verbale di verifica', 'altro'], 'estensioni': ['pdf'], 'max_mb': 5,
        'avviso': avviso, 'cartella': avviso == null ? 'M' : null,
      };
  final colonne = {
    'mt_autorizzazioni': {'colonne': [{'campo': 'id', 'etichetta': 'ID', 'tipo': 'intero', 'sola_lettura': true}, {'campo': 'tipo', 'etichetta': 'Tipo', 'tipo': 'testo'}]},
  };
  final scheda = {'riga': {'id': 3, 'tipo': 'AUA'}, 'etichetta': 'AUA n. 7', 'etichette': <String, Object>{}, 'collegati': <String, Object>{}};
  final sedi = {'voci': [{'id': 9, 'etichetta': '9XYZ – Ospedale'}]};

  Future<void> apri(WidgetTester tester, Widget pagina, Map<String, Object?> risposte, {Size misura = const Size(1400, 1000), bool consultazione = false}) async {
    tester.view.physicalSize = misura;
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    chiamate = [];
    final client = MockClient((r) async {
      final via = r.url.path.replaceFirst('/api/v1', '');
      Object? corpo;
      try {
        corpo = r.body.isEmpty ? null : jsonDecode(r.body);
      } catch (_) {}
      chiamate.add(('${r.method} $via${r.url.hasQuery ? '?${Uri.decodeQueryComponent(r.url.query)}' : ''}', corpo));
      final voce = risposte.keys.where((k) => k == '${r.method} $via' || k == via).firstOrNull;
      if (r.method == 'DELETE') return http.Response('', 204);
      return http.Response.bytes(utf8.encode(jsonEncode(voce == null ? <String, Object>{} : risposte[voce])), 200,
          headers: {'content-type': 'application/json'});
    });
    await tester.pumpWidget(MultiProvider(
      providers: [
        Provider<ApiClient>.value(value: ApiClient('', client: client)),
        ChangeNotifierProvider(create: (_) => NavigatorePatrimonio()),
      ],
      child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: consultazione, child: pagina))),
    ));
    await tester.pumpAndSettle();
  }

  testWidgets('i documenti compaiono da soli nella scheda singola delle tabelle mt_', (tester) async {
    await apri(tester, SchedaSingola(tabella: 'mt_autorizzazioni', id: 3, onScegli: (_) {}), {
      '/patrimonio/tabelle': colonne, '/patrimonio/mt_autorizzazioni/voci': {'voci': <Object>[]}, '/patrimonio/mt_autorizzazioni/3': scheda,
      '/manutenzione/documenti': documenti(),
    });
    expect(chiamate.map((c) => c.$1), contains('GET /manutenzione/documenti?tabella=mt_autorizzazioni&riga_id=3'));
    expect(find.text('Documenti (1)'), findsOneWidget);
    expect(find.textContaining('SCADUTO il 31/12/2025', findRichText: true), findsOneWidget);
    // togliere: si dice che il file resta
    await tester.tap(find.byIcon(Icons.link_off));
    await tester.pumpAndSettle();
    expect(find.textContaining('Il file resta: '), findsOneWidget);
    await tester.tap(find.widgetWithText(FilledButton, 'Togli'));
    await tester.pumpAndSettle();
    expect(chiamate.map((c) => c.$1), contains('DELETE /manutenzione/documenti/7'));
    // con la spunta si cancella anche il file, e il pulsante lo dice
    await tester.tap(find.byIcon(Icons.link_off));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('cancella-file')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Togli e cancella il file'));
    await tester.pumpAndSettle();
    expect(chiamate.map((c) => c.$1), contains('DELETE /manutenzione/documenti/7?file=1'));
  });

  testWidgets('pratica INAIL: più impianti, si collegano e si scollegano', (tester) async {
    Map<String, Object?> voce(int id, String nome, bool collegata) => {
          'tabella': 'mt_criter_impianti', 'id': id, 'etichetta': nome, 'stato': 'in esercizio', 'dettaglio': '2 generatori: A, B',
          'collegata': collegata, 'chiusa': false,
        };
    Map<String, Object?> legami(bool nuova) => {
          'lato': 'impianti', 'registro': 'Impianti termici', 'voci': [voce(4, 'Centrale nord', !nuova), voce(5, 'Centrale sud', nuova)],
        };
    await apri(tester, const PraticheInail(tabella: 'mt_inail_pratiche', rigaId: 3), {
      'GET /manutenzione/inail/legami': legami(false), 'PUT /manutenzione/inail/legami': legami(true),
    });
    expect(find.text('Impianti della pratica (1)'), findsOneWidget);
    expect(find.text('Centrale sud'), findsNothing); // non collegata: solo nella finestra
    await tester.tap(find.byKey(const ValueKey('inail-scegli')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('scelta-4')));
    await tester.tap(find.byKey(const ValueKey('scelta-5')));
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Salva'));
    await tester.pumpAndSettle();
    expect(chiamate.last.$1, 'PUT /manutenzione/inail/legami');
    expect(chiamate.last.$2, {'tabella': 'mt_inail_pratiche', 'riga_id': 3, 'collega': [5], 'scollega': [4]});
    expect(find.text('Centrale sud'), findsOneWidget);
    // chi consulta vede ma non sceglie
    await apri(tester, const PraticheInail(tabella: 'mt_ped', rigaId: 8), {'/manutenzione/inail/legami': {'lato': 'pratiche', 'registro': 'x', 'voci': <Object>[]}},
        consultazione: true);
    expect(find.text('Nessuna pratica collegata.'), findsOneWidget);
    expect(find.byKey(const ValueKey('inail-scegli')).hitTestable(), findsNothing);
  });

  testWidgets('documenti: avviso senza la cartella, file mancante, sola consultazione, collegamento', (tester) async {
    await apri(tester, const DocumentiRiga(tabella: 'mt_x', rigaId: 1), {
      '/manutenzione/documenti': documenti(avviso: 'Compila la cartella in Patrimonio → Ambiti', presente: false),
    });
    expect(find.text('Compila la cartella in Patrimonio → Ambiti'), findsOneWidget);
    expect(find.textContaining('File non trovato sul disco', findRichText: true), findsOneWidget);
    expect(tester.widget<OutlinedButton>(find.ancestor(of: find.text('Carica documenti…'), matching: find.bySubtype<OutlinedButton>())).onPressed, isNull);

    await apri(tester, const DocumentiRiga(tabella: 'mt_x', rigaId: 2), {'/manutenzione/documenti': documenti()}, consultazione: true);
    expect(find.byTooltip(suggerimentoSoloConsultazione), findsWidgets);

    await apri(tester, const DocumentiRiga(tabella: 'mt_x', rigaId: 3), {
      'GET /manutenzione/documenti': documenti(),
      '/manutenzione/documenti/sfoglia': {'cartella': '', 'cartelle': <Object>[], 'altri': 0,
        'file': [{'nome': 'vecchio.pdf', 'percorso': 'Sede/vecchio.pdf', 'byte': 10, 'data': '2020-01-01'}]},
      '/manutenzione/documenti/collega': documenti(),
    });
    await tester.tap(find.text('Collega un file già in archivio…'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('vecchio.pdf'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('documento-tipo')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('altro').last);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Collega'));
    await tester.pumpAndSettle();
    expect(chiamate.last.$2, {'tabella': 'mt_x', 'riga_id': '3', 'tipo': 'altro', 'data': '', 'scadenza': '', 'percorso': 'Sede/vecchio.pdf'});
  });

  testWidgets('sedi: icona e filtro dello stato, colore alla mappa, dettaglio con collegamento alla riga', (tester) async {
    final controllo = ControlloVistaMappa();
    Map<String, Object?> sede(int id, String codice) =>
        {'id': id, 'codice': codice, 'denominazione': 'Sede $codice', 'lat': 44.1, 'lon': 12.2, 'tipo': 'edificio', 'categoria': 'distretto', 'comune': 'X', 'ambito': 'A'};
    await apri(tester, EdificiMappaPage(titolo: 'Manutenzione', controllo: controllo), {
      '/patrimonio/mappa/config': {'fonti': <Object>[], 'riquadro': [[43.7, 11.4], [44.8, 12.85]], 'zoom_dettaglio': 16, 'edifici3d': ''},
      '/patrimonio/mappa/sedi': {'sedi': [sede(1, 'A001'), sede(2, 'B002')], 'diagnosi': <String, Object>{}},
      '/manutenzione/stato': {
        'sedi': {'1': {'stato': 'rosso', 'testo': '1 scaduta', 'scadute': 1, 'in_scadenza': 0, 'ok': 0, 'senza_data': 0}},
        'vuoto': {'stato': 'grigio', 'testo': 'nessun dato nei registri'}, 'preavviso': 180, 'tutte': true,
      },
      '/manutenzione/stato/1': {
        'stato': 'rosso', 'testo': '1 scaduta', 'materie': [{'materia': 'aua', 'etichetta': 'AUA ed emissioni', 'stato': 'rosso', 'testo': '1 scaduta',
          'righe': [{'tabella': 'mt_autorizzazioni', 'registro': 'Autorizzazioni', 'scheda': 'manutenzione.autorizzazioni', 'id': 3,
            'etichetta': 'AUA n. 7', 'esito': 'scaduta', 'scadenza': '2026-01-01', 'giorni': -12}]}],
      },
      '/patrimonio/tabelle': colonne, '/patrimonio/mt_autorizzazioni/voci': {'voci': <Object>[]}, '/patrimonio/mt_autorizzazioni/3': scheda,
      '/manutenzione/documenti': documenti(),
    });
    expect(find.byIcon(Icons.error), findsOneWidget); // non solo il colore: icona diversa e testo
    expect(find.byIcon(Icons.help_outline), findsOneWidget); // la sede senza dati è grigia, mai verde
    expect(find.bySemanticsLabel(RegExp('Con scadenze passate: 1 scaduta')), findsWidgets);
    controllo.suMessaggio!({'tipo': 'pronto'});
    final mandate = (controllo.inviati.lastWhere((m) => m['tipo'] == 'sedi')['sedi'] as List).cast<Map<String, dynamic>>();
    expect([for (final s in mandate) (s['stato'], s['stato_testo'])], [('rosso', 'scadenze: 1 scaduta'), ('grigio', 'scadenze: nessun dato nei registri')]);
    await tester.tap(find.byKey(const ValueKey('edifici-stato')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Con scadenze passate').last);
    await tester.pumpAndSettle();
    expect(find.byKey(const ValueKey('edificio-1')), findsOneWidget);
    expect(find.byKey(const ValueKey('edificio-2')), findsNothing);
    await tester.tap(find.byKey(const ValueKey('stato-1')));
    await tester.pumpAndSettle();
    expect(find.textContaining('scaduta da 12 giorni (01/01/2026)'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('scadenza-mt_autorizzazioni-3')));
    await tester.pumpAndSettle();
    expect(find.text('Documenti (1)'), findsOneWidget); // la scheda della riga, con i suoi documenti
  });

  testWidgets('fascicolo: l\'ente propone le materie, ciò che manca si vede, ZIP', (tester) async {
    final voce = {
      'tabella': 'mt_x', 'registro': 'Impianti', 'scheda': 'manutenzione.inail', 'id': 1, 'etichetta': 'Caldaia 1', 'di': null, 'padiglione': null,
      'stato': 'in esercizio', 'chiusa': false, 'scadenza': '2026-01-01', 'esito': 'scaduta', 'data': null, 'figlia': false, 'senza_documento': true,
      'ultima': {'data': '2021-01-01', 'etichetta': 'Verifica'}, 'documenti': <Object>[],
    };
    final conti = {'stato': 'rosso', 'testo': '1 scaduta', 'righe': 1, 'documenti': 0, 'senza_documento': 1, 'mancanti': 0, 'byte': 0};
    await apri(tester, const FascicoloPage(), {
      '/manutenzione/fascicolo/opzioni': {
        'materie': [{'chiave': 'inail', 'etichetta': 'INAIL'}, {'chiave': 'fgas', 'etichetta': 'F-gas'}],
        'enti': [{'chiave': 'inail', 'etichetta': 'Istituto', 'materie': ['inail']}],
      },
      '/patrimonio/sedi/voci': sedi,
      '/patrimonio/padiglioni': {'righe': <Object>[], 'totale': 0, 'etichette': <String, Object>{}},
      '/manutenzione/scadenze': {'scadenze': <Object>[], 'entro': 365, 'preavviso': 180, 'nascosti': <Object>[]},
      '/manutenzione/fascicolo': {...conti, 'sede': {'id': 9, 'codice': '9XYZ', 'denominazione': 'Ospedale'}, 'nascosti': ['Pozzi'],
        'max_byte': 1000, 'troppo_grande': false, 'materie': [{...conti, 'materia': 'inail', 'etichetta': 'INAIL', 'voci': [voce]}]},
    }, misura: const Size(420, 1400)); // anche su telefono
    await tester.tap(find.byType(DropdownMenu<int>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('9XYZ – Ospedale').last);
    await tester.pumpAndSettle();
    expect(chiamate.map((c) => c.$1), containsAll(['GET /manutenzione/fascicolo?sede_id=9', 'GET /manutenzione/scadenze?entro=0&sede_id=9']));
    await tester.tap(find.byType(DropdownMenu<String?>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Istituto').last);
    await tester.pumpAndSettle();
    expect(chiamate.map((c) => c.$1), contains('GET /manutenzione/fascicolo?sede_id=9&materie=inail'));
    expect(find.textContaining('Senza documento', findRichText: true), findsOneWidget);
    expect(find.textContaining('Ultima verifica: 01/01/2021', findRichText: true), findsOneWidget);
    expect(find.textContaining('Pozzi'), findsOneWidget);
    expect(find.byKey(const ValueKey('fascicolo-zip')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('nuovo intervento dal contratto: proposta, non dovuto con il motivo, salvataggio', (tester) async {
    final proposta = {'regola': 'pozzo_relazione', 'materia': 'scarichi', 'etichetta_materia': 'Scarichi', 'che_cosa': 'Relazione di fine lavori',
      'quando': 'entro 30 giorni', 'norma': 'R.R. 41/2001', 'termine': '2026-03-02', 'registro': null, 'valutare': null};
    await apri(tester, const NuoviImpiantiElenco(contratto: {'id': 5, 'codice': '26C01', 'titolo': 'Lavori'}), {
      'GET /manutenzione/nuovi-impianti': {'impianti': <Object>[], 'totale': 0, 'aperti': 0, 'scaduti': 0},
      '/manutenzione/nuovi-impianti/opzioni': {
        'tipi': [{'chiave': 'pozzo', 'etichetta': 'Pozzo', 'campi': ['profondita_m']}], 'operazioni': ['installato', 'sostituito', 'dismesso'],
        'campi': {'profondita_m': {'etichetta': 'Profondità (m)', 'aiuto': 'Pozzi'}}, 'contenuti': ['acqua'],
      },
      '/patrimonio/sedi/voci': sedi, '/patrimonio/padiglioni/voci': {'voci': <Object>[]},
      '/manutenzione/nuovi-impianti/proposta': {'adempimenti': [proposta]}, 'POST /manutenzione/nuovi-impianti': <String, Object>{},
    });
    expect(chiamate.first.$1, 'GET /manutenzione/nuovi-impianti?contratto_id=5');
    await tester.tap(find.byKey(const ValueKey('nuovo-intervento')));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(DropdownMenu<int>));
    await tester.pumpAndSettle();
    await tester.tap(find.text('9XYZ – Ospedale').last);
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const ValueKey('campo-tipo')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Pozzo').last);
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const ValueKey('campo-profondita_m')), '12,5'); // compare solo ciò che serve alle regole del tipo
    await tester.tap(find.text('Prepara gli adempimenti'));
    await tester.pumpAndSettle();
    expect(chiamate.last.$2, {'sede_id': 9, 'contratto_id': 5, 'tipo': 'pozzo', 'operazione': 'installato', 'profondita_m': '12,5'});
    expect(find.textContaining('entro il 02/03/2026'), findsOneWidget);
    await tester.tap(find.text('Non dovuto'));
    await tester.pumpAndSettle();
    FilledButton salva() => tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Salva'));
    expect(salva().onPressed, isNull); // serve il motivo
    await tester.enterText(find.byKey(const ValueKey('motivo-pozzo_relazione')), 'già inviata dal progettista');
    await tester.pump();
    await tester.tap(find.widgetWithText(FilledButton, 'Salva'));
    await tester.pumpAndSettle();
    final salvato = chiamate.firstWhere((c) => c.$1 == 'POST /manutenzione/nuovi-impianti').$2 as Map;
    expect(salvato['adempimenti'], [{'regola': 'pozzo_relazione', 'stato': 'non dovuto', 'motivo': 'già inviata dal progettista'}]);
  });

  testWidgets('adempimenti: oltre il termine, fatto con la data, riga del registro precompilata', (tester) async {
    final a = {'id': 4, 'che_cosa': 'Denuncia', 'stato': 'da fare', 'scaduto': true, 'termine': '2026-01-01', 'etichetta_materia': 'INAIL',
      'quando': 'entro 30 giorni', 'norma': 'D.P.R. 462/2001', 'registro': 'mt_inail_impianti', 'titolo_registro': 'Impianti INAIL',
      'riga_id': null, 'motivo': null, 'fatto_il': null, 'note': null};
    await apri(tester, const NuoviImpiantiElenco(), {
      'GET /manutenzione/nuovi-impianti': {'impianti': [{'id': 1, 'etichetta': 'Impianto di terra (installato)', 'sede': '9XYZ – Ospedale', 'contratto': null,
        'data_esercizio': null, 'aperti': 1, 'scaduti': 1, 'adempimenti': [a]}], 'totale': 1, 'aperti': 1, 'scaduti': 1},
      '/manutenzione/nuovi-impianti/adempimenti/4/riga': {'tabella': 'mt_inail_impianti', 'registro': 'Impianti INAIL',
        'valori': {'sede_id': 9, 'descrizione': 'Terra'}, 'riferimenti': {'sede_id': '9XYZ – Ospedale'}, 'mancano': ['matricola'], 'esistenti': <Object>[],
        'colonne': [{'campo': 'sede_id', 'etichetta': 'Sede', 'tipo': 'rif', 'obbligatoria': true}, {'campo': 'descrizione', 'etichetta': 'Descrizione', 'tipo': 'testo'},
          {'campo': 'matricola', 'etichetta': 'Matricola', 'tipo': 'testo', 'obbligatoria': true}]},
    });
    expect(find.textContaining('di cui 1 oltre il termine'), findsOneWidget);
    expect(find.textContaining('OLTRE IL TERMINE del 01/01/2026', findRichText: true), findsOneWidget);
    await tester.tap(find.text('Registra in «Impianti INAIL»'));
    await tester.pumpAndSettle();
    expect(find.text('Sede: 9XYZ – Ospedale'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('riga-matricola')), 'ABC');
    await tester.tap(find.text('Crea la riga'));
    await tester.pumpAndSettle();
    expect(chiamate.firstWhere((c) => c.$1.startsWith('POST') && c.$1.endsWith('/riga')).$2, {'campi': {'descrizione': 'Terra', 'matricola': 'ABC'}});
    await tester.tap(find.text('Fatto'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Conferma'));
    await tester.pumpAndSettle();
    final put = chiamate.firstWhere((c) => c.$1 == 'PUT /patrimonio/mt_adempimenti/4').$2 as Map;
    expect(put['stato'], 'fatto');
    expect(put['fatto_il'], matches(r'^\d{4}-\d\d-\d\d$'));
  });

  test('date e dimensioni', () {
    expect([for (final t in ['31/01/2026', '31/02/2026', '1/2/2026', 'boh', '']) CampoData.iso(t)], ['2026-01-31', null, '2026-02-01', null, null]);
    expect([dimensione(5), dimensione(2048), dimensione(1572864)], ['5 byte', '2 kB', '1,5 MB']);
  });

  testWidgets('documenti della cartella: sedi, ambiti senza percorso, contenuto, sola consultazione', (tester) async {
    await apri(tester, const DocumentiCartella(materia: 'quadri'), {
      '/manutenzione/archivio/quadri/sfoglia': {
        'cartella': '1ABC', 'altri': 0,
        'cartelle': [{'nome': 'Schemi', 'percorso': '1ABC/Schemi'}],
        'file': [{'nome': 'Piano terra.dwg', 'percorso': '1ABC/Piano terra.dwg', 'byte': 2048, 'data': '2025-01-02'}],
      },
      '/manutenzione/archivio/quadri': {
        'cartella': 'Quadri', 'avvisi': ['Ambito «2 – Sud»: manca la cartella Quadri'],
        'righe': [
          {'ambito_id': 1, 'ambito': '1 – Nord', 'sede_id': 5, 'codice': '1ABC', 'denominazione': 'Ospedale', 'cartelle': ['1ABC'], 'file': []},
          {'ambito_id': 1, 'ambito': '1 – Nord', 'sede_id': 6, 'codice': '1DEF', 'denominazione': 'Distretto', 'cartelle': ['d_1DEF', 'Varie/1DEF'],
            'file': [{'nome': '1DEF.pdf', 'percorso': 'Varie/2024/1DEF.pdf', 'byte': 10, 'data': '2025-01-02'}]},
        ],
        'altre': [{'ambito_id': 1, 'ambito': '1 – Nord', 'cartella': 'Vecchi'}],
      },
    }, consultazione: true);
    expect(find.textContaining('manca la cartella Quadri'), findsOneWidget);
    expect(find.textContaining('2 cartelle · 1 file sparso'), findsOneWidget);
    await tester.tap(find.text('1DEF – Distretto'));
    await tester.pumpAndSettle();
    expect(find.text('Varie › 1DEF'), findsOneWidget);
    expect(find.textContaining('Varie › 2024'), findsOneWidget);
    await tester.tap(find.byKey(const ValueKey('cartella-su')));
    await tester.pumpAndSettle();
    await tester.tap(find.text('1ABC – Ospedale'));
    await tester.pumpAndSettle();
    expect(chiamate.map((c) => c.$1), contains('GET /manutenzione/archivio/quadri/sfoglia?ambito_id=1&cartella=1ABC'));
    expect(find.text('Schemi'), findsOneWidget);
    expect(find.text('Piano terra.dwg'), findsOneWidget);
    expect(find.byTooltip(suggerimentoSoloConsultazione), findsNWidgets(2)); // «Mostra» vede l'elenco, non scarica né apre i file
    await tester.tap(find.byKey(const ValueKey('cartella-su')));
    await tester.pumpAndSettle();
    expect(find.text('Vecchi'), findsOneWidget);
  });
}
