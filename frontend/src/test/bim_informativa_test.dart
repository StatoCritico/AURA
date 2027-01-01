import 'dart:convert';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/bim/informativa.dart';
import 'package:atti_pa/ui/bim/stato_bim.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// BIM → Gestione informativa (31/12/2026) con l'API finta (campi di api/src/routers/bim_informativa.py), sul computer e su un telefono largo 360 px.

http.Response _json(Object? corpo, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(corpo)), stato, headers: {'content-type': 'application/json'});

const _riferimenti = {
  'tipi': {'nuova': 'Nuova costruzione', 'manutenzione': 'Manutenzione ordinaria o straordinaria'},
  'fasi': {'pfte': 'Fattibilità tecnica ed economica', 'esecutivo': 'Progetto esecutivo', 'costruzione': 'Costruzione', 'as_built': 'Fine lavori'},
  'geometria': {
    'nessuno': {'nome': 'Non richiesto', 'significato': '…'}, 'ingombro': {'nome': 'Ingombro', 'significato': '…'}, //
    'definito': {'nome': 'Definito', 'significato': '…'}, 'costruito': {'nome': 'Come costruito', 'significato': '…'}, //
  },
  'differenze': {'da_vedere': 'Da esaminare', 'uguale': 'Corrisponde', 'diverso': 'Diverso', 'manca': 'Manca', 'non_serve': 'Non serve'},
  'stati_adempimento': {'da_fare': 'Da fare', 'in_corso': 'In corso', 'fatto': 'Fatto', 'non_dovuto': 'Non dovuto'},
};

Map<String, Object?> _adempimento(String codice, String nome, [String stato = 'da_fare']) => {
      'codice': codice, 'nome': nome, 'spiegazione': 'Spiegazione', 'riferimento': 'D.Lgs. 36/2023, all. I.9', 'con_persona': false, 'stato': stato, //
      'data': null, 'estremi': null, 'persona': null, 'nota': null, 'revisione': 0, 'documento': null, //
    };

class _Server {
  _Server({this.vuoto = false, this.modificabile = true, this.stato = 'bozza'});

  final bool vuoto, modificabile;
  final String stato;
  final richieste = <String>[];
  final corpi = <String, Object?>{};

  Map<String, Object?> get _capitolato => {
        'id': 'c1', 'numero': 1, 'titolo': 'Capitolato informativo', 'stato': stato, 'revisione': 3, 'approvato_da': 'Anna Prova', 'approvato_il': '2026-06-01T10:00:00', 'ids': null,
        'sezioni': [
          {'codice': 'ruoli', 'titolo': 'Ruoli e responsabilità', 'riferimento': 'All. I.9', 'risposta': true, 'testo': 'Gestore: [da completare: nome].\n- voce'},
          {'codice': 'formati', 'titolo': 'Formati', 'riferimento': null, 'risposta': true, 'testo': 'IFC'},
        ],
        'livelli': [
          {'codice': 'UTA', 'classe': 'Unità di trattamento aria', 'classe_ifc': 'IfcUnitaryEquipment', 'pfte': 'ingombro', 'esecutivo': 'definito', 'costruzione': 'definito',
            'as_built': 'costruito', 'informazioni': 'Portata (Ente)', 'informazioni_da': 'esecutivo', 'documentazione': ''},
        ],
        'da_completare': [{'sezione': 'ruoli', 'titolo': 'Ruoli e responsabilità', 'testo': 'da completare: nome'}],
      }; // fmt: skip

  Map<String, Object?> get _intervento => {
        'id': 'i1', 'oggetto': 'Nuovo poliambulatorio', 'contratto': {'id': 5, 'codice': '26L01', 'titolo': 'Lavori'}, 'contratto_id': 5, 'cup': null, 'revisione': 1,
        'tipo_intervento': 'nuova', 'importo_lavori': '3000000', 'data_avvio': '2026-05-01', 'bene_culturale': null, 'gia_digitale': false, 'docfap_2024': false, 'volontaria': false,
        'modificabile': modificabile, 'offerte': 2, 'capitolato': {'numero': 1, 'stato': stato}, 'piano': {'numero': 1, 'stato': 'in_verifica'},
        'obbligo': {'esito': 'non_verificabile', 'nome': 'Non verificabile', 'motivo': 'Manca: se l\'edificio è un bene culturale.', 'riferimento': 'D.Lgs. 36/2023, art. 43, comma 1',
          'mancano': ['bene_culturale'], 'facolta': null},
        'adempimenti': [_adempimento('coordinatore_flussi', 'Nomina del coordinatore dei flussi informativi')],
        'capitolati': vuoto ? <Object>[] : [_capitolato],
      }; // fmt: skip

  Future<http.Response> call(http.Request r) async {
    final chiave = '${r.method} ${r.url.path.replaceFirst('/api/v1/bim', '')}';
    richieste.add(chiave);
    if (r.body.isNotEmpty && r.body.startsWith('{')) corpi[chiave] = jsonDecode(r.body);
    switch (chiave) {
      case 'GET /informativa/riferimenti':
        return _json(_riferimenti);
      case 'GET /informativa':
        return _json(vuoto ? <Object>[] : [_intervento]);
      case 'GET /informativa/i1' || 'POST /informativa' || 'PATCH /informativa/i1':
        return _json(_intervento);
      case 'GET /informativa/adempimenti' || 'PUT /informativa/adempimenti/atto_organizzativo':
        return _json([_adempimento('atto_organizzativo', 'Atto di organizzazione', r.method == 'PUT' ? 'fatto' : 'da_fare')]);
      case 'GET /informativa/capitolati/c1' || 'PATCH /informativa/capitolati/c1' || 'POST /informativa/i1/capitolati':
        return _json(_capitolato);
      case 'GET /informativa/i1/offerte' || 'POST /informativa/offerte/a/note':
        return _json(vuoto
            ? {'capitolato': null, 'offerte': <Object>[], 'note': <Object>[], 'confronto': <Object>[]}
            : {
                'capitolato': {'id': 'c1', 'numero': 1, 'stato': stato},
                'offerte': [
                  {'id': 'a', 'concorrente': 'Impresa Alfa', 'risposte': {'formati': 'IFC4'}, 'affidatario': true, 'revisione': 1, 'documento': null},
                  {'id': 'b', 'concorrente': 'Impresa Beta', 'risposte': <String, Object>{}, 'affidatario': false, 'revisione': 1, 'documento': null},
                ],
                'note': [
                  {'id': 'n1', 'offerta_id': 'a', 'sezione': 'formati', 'commissario': 'Commissario 1', 'testo': 'Chiaro', 'mia': true},
                  {'id': 'n2', 'offerta_id': 'a', 'sezione': 'formati', 'commissario': 'Commissario 2', 'testo': 'Completo', 'mia': false},
                ],
                'confronto': [
                  {'sezione': 'formati', 'titolo': 'Formati', 'richiesta': 'IFC', 'chiesta': true, 'risposte': {'a': 'IFC4', 'b': null}},
                ],
              }); // fmt: skip
      case 'GET /informativa/i1/piani' || 'PATCH /informativa/piani/p1':
        return _json(vuoto
            ? {'piani': <Object>[], 'capitolato': null, 'affidatario': null, 'sezioni': <Object>[]}
            : {
                'piani': [
                  {'id': 'p1', 'numero': 1, 'data': '2026-05-02', 'nota': null, 'revisione': 4, 'stato': 'in_lavorazione', 'nome_stato': 'In lavorazione',
                    'documento': {'id': 'd1', 'nome': 'piano.pdf', 'dimensione': 2048}, 'conti': {'da_vedere': 1, 'diverse': 1},
                    'differenze': {'formati': {'capitolato': 'diverso', 'offerta': 'uguale', 'nota': 'IFC2X3'}}},
                ],
                'capitolato': {'id': 'c1', 'numero': 1, 'stato': stato}, 'affidatario': 'Impresa Alfa',
                'sezioni': [
                  {'codice': 'ruoli', 'titolo': 'Ruoli e responsabilità', 'capitolato': 'Chi fa che cosa', 'chiesta': true, 'offerta': null},
                  {'codice': 'formati', 'titolo': 'Formati', 'capitolato': 'IFC', 'chiesta': true, 'offerta': 'IFC4'},
                ],
              }); // fmt: skip
      case 'GET /informativa/i1/consegne':
        Map<String, Object?> c(String id, String titolo, String s, int? giorni, [Object? v]) => {
              'id': id, 'titolo': titolo, 'scadenza': '2026-06-01', 'stato': s, 'nome_stato': s, 'giorni': giorni, 'motivo': 'Scegli il modello da consegnare',
              'modello_id': null, 'modello': null, 'versione': v, 'versione_id': null, 'nota': null, 'revisione': 1}; // fmt: skip
        return _json(vuoto ? <Object>[] : [
          c('k1', 'Esecutivo', 'in_ritardo', 1, {'id': 'v2', 'numero': 2, 'data': '2026-06-02'}), c('k2', 'Fine lavori', 'mancante', 12), c('k3', 'Senza modello', 'non_verificabile', null)]); // fmt: skip
    }
    return _json(<String, Object?>{});
  }
}

const _computer = Size(1400, 2400);
const _telefono = Size(360, 2400);

Future<(_Server, StatoBim)> _apri(WidgetTester tester, Widget pagina, {Size misura = _computer, _Server? server, bool mostra = false, bool conSede = true}) async {
  tester.view.physicalSize = misura;
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
  addTearDown(PermessoScheda.azzera);
  final s = server ?? _Server();
  final stato = StatoBim();
  if (conSede) stato.scegliSede({'id': 7, 'codice': '1ABC', 'nome': 'Edificio di prova'});
  await tester.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: ApiClient('http://prova', client: MockClient(s.call))), ChangeNotifierProvider<StatoBim>.value(value: stato)],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: mostra, voce: 'bim.informativa', child: pagina))),
  ));
  await tester.pumpAndSettle();
  return (s, stato);
}

Future<void> _tocca(WidgetTester tester, Finder f) async {
  await tester.ensureVisible(f);
  await tester.pumpAndSettle();
  await tester.tap(f);
  await tester.pumpAndSettle();
}

/// Sul telefono le schede sono in un elenco a discesa.
Future<void> _scheda(WidgetTester tester, String nome) async {
  if (find.text(nome).evaluate().isEmpty) await _tocca(tester, find.text('Obbligo e adempimenti').first);
  await _tocca(tester, find.text(nome).last);
}

void main() {
  testWidgets('vuota: spiega da dove si comincia', (tester) async {
    await _apri(tester, const InformativaBim(), server: _Server(vuoto: true));
    expect(find.textContaining('Ancora nessun intervento'), findsOneWidget);
    expect(find.text('Atto di organizzazione'), findsOneWidget);
    await _scheda(tester, 'Capitolato');
    expect(find.text('Apri un intervento'), findsOneWidget);
    await _tocca(tester, find.byKey(const ValueKey('informativa-scegli')));
    expect(find.byKey(const ValueKey('informativa-nuova')), findsOneWidget);
  });

  testWidgets('nuovo intervento: i dati ignoti restano vuoti, il costo all\'italiana diventa un numero', (tester) async {
    final (s, _) = await _apri(tester, const InformativaBim(), server: _Server(vuoto: true));
    await _tocca(tester, find.byKey(const ValueKey('informativa-nuova')));
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    expect(find.textContaining('Scrivi l\'oggetto'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('intervento-oggetto')), 'Nuova ala');
    for (final (scritto, atteso) in [('boh', null), ('3.500.000,50', '3500000.50')]) {
      await tester.enterText(find.byKey(const ValueKey('intervento-importo')), scritto);
      await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
      if (atteso == null) {
        expect(find.textContaining('non è un numero'), findsOneWidget);
      } else {
        final corpo = s.corpi['POST /informativa'] as Map;
        expect([corpo['oggetto'], corpo['importo_lavori'], corpo['bene_culturale'], corpo['data_avvio']], ['Nuova ala', atteso, null, null]);
      }
    }
    // l'intervento creato resta aperto, con l'esito
    expect(find.byKey(const ValueKey('informativa-aperta')), findsOneWidget);
    expect(find.text('Non verificabile'), findsOneWidget);
    expect(find.textContaining('Aggiungi i dati che mancano'), findsOneWidget);
  });

  testWidgets('adempimento: stato e motivo', (tester) async {
    final (s, _) = await _apri(tester, const InformativaBim());
    expect(find.textContaining('(0 su 1)'), findsOneWidget);
    await _tocca(tester, find.descendant(of: find.byKey(const ValueKey('adempimento-atto_organizzativo')), matching: find.byTooltip('Modifica')));
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    expect((s.corpi['PUT /informativa/adempimenti/atto_organizzativo'] as Map)['revisione'], 0);
    expect(find.textContaining('(1 su 1)'), findsOneWidget);
  });

  testWidgets('capitolato: sezioni, che cosa manca, livelli, modifica', (tester) async {
    final (s, _) = await _apri(tester, const InformativaBim());
    await _tocca(tester, find.byKey(const ValueKey('informativa-i1')));
    await _scheda(tester, 'Capitolato');
    expect(find.text('Bozza: 1 parte da completare prima di approvare.'), findsOneWidget);
    expect(find.text('Da completare'), findsOneWidget);
    expect(find.text('Come costruito'), findsOneWidget);
    await _tocca(tester, find.text('1. Ruoli e responsabilità'));
    await _tocca(tester, find.descendant(of: find.byKey(const ValueKey('sezione-c1-ruoli')), matching: find.text('Modifica')));
    await tester.enterText(find.byKey(const ValueKey('sezione-testo')), 'Gestore: ufficio tecnico.');
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    final corpo = s.corpi['PATCH /informativa/capitolati/c1'] as Map;
    expect(corpo['revisione'], 3);
    expect([for (final x in corpo['sezioni'] as List) (x as Map)['testo']], ['Gestore: ufficio tecnico.', 'IFC']);
    // un livello: le altre righe restano com'erano
    await _tocca(tester, find.byTooltip('Modifica UTA'));
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    expect(((s.corpi['PATCH /informativa/capitolati/c1'] as Map)['livelli'] as List).single['informazioni'], 'Portata (Ente)');
  });

  testWidgets('capitolato approvato: niente modifiche, si può copiare', (tester) async {
    await _apri(tester, const InformativaBim(), server: _Server(stato: 'approvato'));
    await _tocca(tester, find.byKey(const ValueKey('informativa-i1')));
    await _scheda(tester, 'Capitolato');
    expect(find.textContaining('Approvato da Anna Prova'), findsOneWidget);
    expect(find.byKey(const ValueKey('capitolato-approva')), findsNothing);
    expect(find.byTooltip('Modifica UTA'), findsNothing);
    expect(find.byKey(const ValueKey('capitolato-copia')), findsOneWidget);
  });

  testWidgets('offerte: a confronto, «Non risponde», note solo proprie, nessun punteggio', (tester) async {
    final (s, _) = await _apri(tester, const InformativaBim());
    await _tocca(tester, find.byKey(const ValueKey('informativa-i1')));
    await _scheda(tester, 'Offerte');
    expect(find.text('IFC4'), findsOneWidget);
    expect(find.text('Non risponde'), findsOneWidget);
    expect(find.text('Commissario 2: Completo'), findsOneWidget);
    expect(find.byTooltip('Modifica la nota'), findsOneWidget); // solo quella dell'utente
    expect(find.textContaining('non dà punteggi'), findsOneWidget);
    await _tocca(tester, find.byKey(const ValueKey('nota-a-formati')));
    await tester.enterText(find.byKey(const ValueKey('nota-commissario')), 'Commissario 3');
    await tester.enterText(find.byKey(const ValueKey('nota-testo')), 'Da chiarire');
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    expect(s.corpi['POST /informativa/offerte/a/note'], {'commissario': 'Commissario 3', 'testo': 'Da chiarire', 'sezione': 'formati'});
  });

  testWidgets('piano e consegne: differenze, ritardi, non verificabile', (tester) async {
    final (s, _) = await _apri(tester, const InformativaBim());
    await _tocca(tester, find.byKey(const ValueKey('informativa-i1')));
    await _scheda(tester, 'Piano e consegne');
    expect(find.text('1 sezione da esaminare, 1 con differenze.'), findsOneWidget);
    expect(find.textContaining('Capitolato: Diverso · Offerta: Corrisponde · IFC2X3'), findsOneWidget);
    expect(find.text('Consegnata con 1 giorno di ritardo'), findsOneWidget);
    expect(find.text('Scaduta da 12 giorni'), findsOneWidget);
    expect(find.textContaining('Non verificabile'), findsOneWidget);
    await _tocca(tester, find.descendant(of: find.byKey(const ValueKey('differenza-ruoli')), matching: find.byTooltip('Segna le differenze')));
    expect(find.text('Nessuna risposta'), findsOneWidget);
    await tester.enterText(find.byKey(const ValueKey('differenza-nota')), 'Ruoli da precisare');
    await _tocca(tester, find.byKey(const ValueKey('modulo-salva')));
    final corpo = s.corpi['PATCH /informativa/piani/p1'] as Map;
    expect((corpo['differenze'] as Map).keys, ['formati', 'ruoli']); // quelle già segnate restano
  });

  testWidgets('con «Mostra» o su un contratto altrui si legge soltanto', (tester) async {
    for (final (server, mostra) in [(_Server(modificabile: false), false), (_Server(), true)]) {
      await tester.pumpWidget(const SizedBox());
      final (s, _) = await _apri(tester, const InformativaBim(), server: server, mostra: mostra);
      await _tocca(tester, find.byKey(const ValueKey('informativa-i1')));
      s.richieste.clear();
      await tester.tap(find.byKey(const ValueKey('informativa-modifica')), warnIfMissed: false);
      await tester.pumpAndSettle();
      expect(find.byKey(const ValueKey('modulo-salva')), findsNothing);
      expect(s.richieste.where((r) => !r.startsWith('GET')), isEmpty);
    }
  });

  testWidgets('telefono: tutte le sottoschede stanno in 360 px', (tester) async {
    await _apri(tester, const InformativaBim(), misura: _telefono);
    await _tocca(tester, find.byKey(const ValueKey('informativa-i1')));
    expect(tester.takeException(), isNull);
    var prima = 'Obbligo e adempimenti';
    for (final nome in ['Capitolato', 'Offerte', 'Piano e consegne']) {
      if (find.text(nome).hitTestable().evaluate().isEmpty) await _tocca(tester, find.text(prima).hitTestable().first);
      await _tocca(tester, find.text(nome).hitTestable().last);
      expect(tester.takeException(), isNull, reason: nome);
      prima = nome;
    }
    expect(find.byKey(const ValueKey('piano-carica')), findsOneWidget);
  });
}
