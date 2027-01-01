import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/comune/tabella_scheda.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/cronoprogramma.dart';
import 'package:atti_pa/ui/procedimento/esecuzione/cronoprogramma_gantt.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

Map<String, dynamic> _a(String id, String nome, String inizio, String? fine, int? durata, {int livello = 0, bool gruppo = false, bool critica = false, bool cardine = false, String dopo = '', String? importo, String fatto = '0.00'}) => {
      'id': id, 'codice': id, 'nome': nome, 'livello': livello, 'gruppo': gruppo, 'padre_id': null, 'inizio': inizio, 'fine': fine, 'durata': durata, 'importo': importo, 'avanzamento': fatto,
      'predecessori': dopo, 'cardine': cardine, 'fissa': false, 'vincolo': null, 'margine': critica ? 0 : 4, 'critica': critica, //
    };

final _attivita = [
  _a('1', 'Opere murarie', '2027-03-01', '2027-04-09', 40, gruppo: true, critica: true, importo: '1000.00'),
  _a('2', 'Demolizioni', '2027-03-01', '2027-03-10', 10, livello: 1, critica: true, importo: '200.00', fatto: '50.00'),
  _a('3', 'Tramezzi', '2027-03-11', '2027-04-09', 30, livello: 1, critica: true, dopo: '2', importo: '800.00'),
  _a('4', 'Impianti', '2027-03-15', null, null),
  _a('5', 'Ultimazione', '2027-04-09', '2027-04-09', 0, cardine: true, critica: true, dopo: '3'),
];

const _termini = {'consegna': '2027-03-01', 'durata_giorni': 60, 'giorni_sospensione': 10, 'giorni_proroga': 0, 'sospeso_dal': null, 'scadenza': '2027-04-29', 'ultimazione': null, 'avvisi': []};

Map<String, dynamic> _breve({String stato = 'preparazione'}) => {
      'id': 'v1', 'contratto_id': 7, 'numero': 1, 'nome': 'Di gara', 'tipo': 'contrattuale', 'tipo_nome': 'Contrattuale', 'stato': stato, 'stato_nome': stato == 'vigente' ? 'Vigente' : 'In preparazione',
      'inizio': '2027-03-01', 'data': null, 'atto': null, 'giorni_termini': 0, 'documento': null, 'versione': 3, 'note': null, //
    };

final _economia = {
  'curva': [{'data': '2027-02-28', 'importo': '0'}, {'data': '2027-03-31', 'importo': '760.00'}, {'data': '2027-04-09', 'importo': '1000.00'}],
  'sal': [{'data': '2027-03-31', 'numero': 1, 'importo': '500.00'}],
  'scostamento': {'data': '2027-03-31', 'previsto': '760.00', 'eseguito': '500.00', 'euro': '-260.00', 'giorni': -10, 'messaggio': 'In ritardo di 10 giorni sul cronoprogramma'},
  'mesi': [{'mese': '2027-04', 'lavori': '240.00', 'pagamento': '760.00', 'iva': '76.00', 'totale': '836.00', 'certificato': '0'}],
  'anni': [{'anno': 2027, 'lavori': '1000.00', 'pagamento': '1000.00', 'iva': '100.00', 'totale': '1100.00', 'certificato': '0'}],
  'parametri': {'giorni': 30, 'iva': '10', 'anticipazione': '0'}, 'avvisi': [], 'riferimento': 'art. 125', 'termini': _termini, //
};

void main() {
  late List<(String, String, Object?)> chieste;
  late bool vuoto, senzaAttivita, conflitto;

  Map<String, dynamic> intera(int versione, {List messaggi = const []}) => {
        ..._breve(), 'versione': versione, 'attivita': senzaAttivita ? [] : _attivita, 'dal': '2027-03-01', 'al': '2027-04-09', 'durata': 40, 'importo': '1000.00', 'avanzamento': '10.00',
        'importo_contratto': '1000.00', 'avvisi': senzaAttivita ? [] : ['Un\'attività non ha la durata: la fine dei lavori è incompleta'], 'termini': _termini, 'messaggi': messaggi, 'modificabile': true, //
      };

  ApiClient api() => ApiClient('', client: MockClient((r) async {
        final p = r.url.path.replaceFirst(baseCronoprogramma, '');
        final json = r.headers['content-type']?.startsWith('application/json') == true && r.body.isNotEmpty;
        chieste.add((r.method, '$p${r.url.hasQuery ? '?${r.url.query}' : ''}', json ? jsonDecode(r.body) : null));
        Object? o;
        var stato = 200;
        if (r.method == 'PUT' && conflitto) {
          conflitto = false;
          stato = 409;
          o = {'detail': 'Modificato da un collega'};
        } else if (r.method == 'GET' && p == '/7') {
          o = {'contratto': {'id': 7, 'codice': '27L01', 'titolo': 'Prova'}, 'versioni': vuoto ? [] : [_breve()], 'vigente': null, 'termini': _termini, 'tipi': [], 'modificabile': true};
        } else if (p.endsWith('/economia')) {
          o = _economia;
        } else if (p.endsWith('/spostamento') && r.method == 'GET') {
          o = {'proposti': 10, 'giorni': 10, 'giorni_sospensione': 10, 'giorni_proroga': 0, 'gia_compresi': 0, 'scadenza': '2027-04-29', 'finite': 0, 'fine_prima': '2027-04-09', 'fine': '2027-04-19',
            'avvisi': [], 'righe': [{'id': '3', 'codice': '3', 'nome': 'Tramezzi', 'inizio_prima': '2027-03-11', 'fine_prima': '2027-04-09', 'inizio': '2027-03-21', 'fine': '2027-04-19', 'come': 'parte dopo'}]};
        } else if (p.endsWith('/computi')) {
          o = {'computi': [{'origine': 'file', 'id': 'f1', 'titolo': 'Computo', 'tipo': 'computo', 'totale': '100.00', 'data': null}], 'ribasso': '12.5'};
        } else if (p.endsWith('/computo')) {
          o = {'gruppi': [{'nome': 'Edili', 'voci': 3, 'lordo': '100.00', 'sicurezza': '0', 'importo': '87.50'}], 'lordo': '100.00', 'importo': '87.50', 'ribasso': '12.5', 'avvisi': [], 'salvato': false,
            if ((jsonDecode(r.body) as Map)['conferma'] == true) 'cronoprogramma': intera(4, messaggi: ['Aggiunte 1 attività'])};
        } else if (p.endsWith('/importa')) {
          o = {'salvato': false, 'nome': 'Piano', 'inizio': '2027-03-01', 'avvisi': ['Legami fine-fine tolti'], 'errori': [], 'attivita': _attivita, 'importo': '1000.00', 'dal': '2027-03-01', 'al': '2027-04-09',
            if (r.body.contains('conferma')) 'cronoprogramma': intera(1)};
        } else if (r.method == 'DELETE') {
          o = null;
        } else {
          o = {...intera(4), if (r.method == 'POST') 'nuova': '4'};
          vuoto = false;
        }
        return http.Response.bytes(utf8.encode(jsonEncode(o)), stato, headers: {'content-type': 'application/json'});
      }));

  setUp(() {
    chieste = [];
    vuoto = senzaAttivita = conflitto = false;
  });

  Future<void> apri(WidgetTester t, double larghezza, {bool mostra = false, double altezza = 900}) async {
    t.view.physicalSize = Size(larghezza, altezza);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    addTearDown(PermessoScheda.azzera);
    await t.pumpWidget(Provider<ApiClient>.value(
      value: api(),
      child: MaterialApp(
        home: Scaffold(
          body: PermessoScheda(
            soloConsultazione: mostra,
            child: CronoprogrammaEsecuzione(contrattoId: '7', oggi: DateTime(2027, 3, 20), scegli: (_) async => FileScelto('piano.xml', Uint8List.fromList([1]))),
          ),
        ),
      ),
    ));
    await t.pumpAndSettle();
  }

  Finder disattivato(String testo) => find.ancestor(of: find.text(testo), matching: find.byWidgetPredicate((w) => w is Opacity && w.opacity < 1));

  for (final larghezza in [360.0, 1400.0]) {
    testWidgets('senza versioni dice che cosa fare, a ${larghezza.toInt()} px', (t) async {
      vuoto = true;
      await apri(t, larghezza);
      expect(find.text('Questo contratto non ha ancora un cronoprogramma'), findsOneWidget);
      await t.tap(find.text('Nuovo cronoprogramma'));
      await t.pumpAndSettle();
      expect(find.text('01/03/2027'), findsOneWidget); // la consegna dei lavori
      await t.tap(find.text('Salva'));
      await t.pumpAndSettle();
      final (m, p, c) = chieste.firstWhere((x) => x.$1 == 'POST');
      expect((m, p), ('POST', '/7/versioni'));
      expect(c, containsPair('inizio', '2027-03-01'));
      expect(c, containsPair('vigente', true));
      expect(find.byType(TabellaScheda), findsOneWidget);
    });

    testWidgets('tabella e diagramma a ${larghezza.toInt()} px', (t) async {
      await apri(t, larghezza);
      expect(find.textContaining('Un\'attività non ha la durata'), findsOneWidget);
      expect(find.textContaining('termine contrattuale 29/04/2027'), findsOneWidget);
      expect(find.byType(TabellaScheda), findsOneWidget);
      if (larghezza < 1000) await t.dragUntilVisible(find.byType(DiagrammaGantt), find.byType(ListView).first, const Offset(0, -200), maxIteration: 20);
      expect(find.byType(DiagrammaGantt), findsOneWidget);
      if (larghezza > 1000) {
        // la tabella sta a sinistra del diagramma
        expect(t.getTopLeft(find.byType(TabellaScheda)).dx, lessThan(t.getTopLeft(find.byType(DiagrammaGantt)).dx));
        await t.tapAt(t.getTopLeft(find.byKey(const ValueKey('gantt-barre'))) + const Offset(60, 28 * 1.5));
        await t.pump();
        expect(find.textContaining('2 Demolizioni · dal 01/03/2027 al 10/03/2027, 10 giorni · 50% fatto · critica'), findsOneWidget);
        for (final z in ['Giorno', 'Mese', 'Settimana']) {
          await t.tap(find.text(z));
          await t.pumpAndSettle();
        }
        await t.tap(find.text('Vai a oggi'));
        await t.pumpAndSettle();
      }
      expect(t.takeException(), isNull);
    });

    testWidgets('importi e pagamenti a ${larghezza.toInt()} px', (t) async {
      await apri(t, larghezza, altezza: 1600);
      await t.tap(find.text('Importi e pagamenti'));
      await t.pumpAndSettle();
      expect(find.text('In ritardo di 10 giorni sul cronoprogramma'), findsOneWidget);
      expect(find.byType(ScaricaTabella), findsNWidgets(2));
      expect(find.text('1.100,00'), findsOneWidget);
      await t.tap(find.text('Per mese'));
      await t.pumpAndSettle();
      expect(find.text('04/2027'), findsOneWidget);
      await t.tap(find.text('Ricalcola'));
      await t.pumpAndSettle();
      expect(chieste.last.$2, '/versioni/v1/economia?giorni=30&iva=10&anticipazione=0');
      expect(t.takeException(), isNull);
    });

    testWidgets('importa, computo e spostamento a ${larghezza.toInt()} px', (t) async {
      await apri(t, larghezza);
      Future<void> menu(String quale) async {
        await t.tap(find.text('Nuova versione'));
        await t.pumpAndSettle();
        await t.tap(find.text(quale));
        await t.pumpAndSettle();
      }

      await menu('Da Excel o MS Project');
      await t.tap(find.text('Scegli il file'));
      await t.pumpAndSettle();
      expect(find.text('Legami fine-fine tolti'), findsOneWidget);
      expect(find.textContaining('5 attività · dal 01/03/2027'), findsOneWidget);
      await t.tap(find.text('Crea la versione'));
      await t.pumpAndSettle();
      expect(chieste.where((x) => x.$2 == '/7/importa').length, 2);
      expect(find.text('Importa un cronoprogramma'), findsNothing);

      await menu('Sposta dopo sospensione o proroga');
      expect(find.textContaining('Fine dei lavori: dal 09/04/2027 al 19/04/2027'), findsOneWidget);
      await t.tap(find.text('Crea la versione aggiornata'));
      await t.pumpAndSettle();
      expect(chieste.firstWhere((x) => x.$1 == 'POST' && x.$2.endsWith('/spostamento')).$3, containsPair('giorni', 10));

      await t.tap(find.text('Attività dal computo'));
      await t.pumpAndSettle();
      expect(find.text('87,50'), findsOneWidget);
      await t.tap(find.text('Aggiungi le attività'));
      await t.pumpAndSettle();
      expect(chieste.where((x) => x.$2.endsWith('/computo')).last.$3, allOf(containsPair('conferma', true), containsPair('ribasso', '12.5')));
      expect(t.takeException(), isNull);
    });
  }

  testWidgets('una cella salva con la versione letta e il conflitto ricarica', (t) async {
    await apri(t, 1600);
    final cella = find.text('Impianti');
    await t.tap(cella);
    await t.pump(const Duration(milliseconds: 50));
    await t.tap(cella);
    await t.pumpAndSettle();
    await t.enterText(find.byType(EditableText).last, 'Impianti elettrici');
    await t.testTextInput.receiveAction(TextInputAction.done);
    await t.pumpAndSettle();
    final (_, p, c) = chieste.firstWhere((x) => x.$1 == 'PUT');
    expect(p, '/attivita/4');
    expect(c, {'versione': 4, 'nome': 'Impianti elettrici'});
    // le azioni valgono per la riga scelta
    await t.tap(find.text('Impianti')); // Invio è sceso di una riga, come in Excel
    await t.pumpAndSettle();
    await t.tap(find.byTooltip('Porta fuori dal gruppo'));
    await t.pumpAndSettle();
    expect(chieste.last.$2, '/attivita/4/sposta');
    await t.tap(find.byTooltip('Elimina l\'attività'));
    await t.pumpAndSettle();
    await t.tap(find.text('Conferma'));
    await t.pumpAndSettle();
    expect(chieste.any((x) => x.$1 == 'DELETE' && x.$2 == '/attivita/4?versione=4'), isTrue);
  });

  testWidgets('se un collega ha salvato, lo dice e ricarica', (t) async {
    await apri(t, 1600);
    conflitto = true;
    final salva = t.widget<TabellaScheda>(find.byType(TabellaScheda)).onSalvaCampo!;
    chieste.clear();
    await expectLater(salva({'id': '4'}, 'durata', 5), throwsA(isA<ApiException>()));
    await t.pumpAndSettle();
    expect([for (final x in chieste) (x.$1, x.$2)], [('PUT', '/attivita/4'), ('GET', '/7'), ('GET', '/versioni/v1')]);
  });

  testWidgets('con «Mostra» si legge e basta', (t) async {
    await apri(t, 1400, mostra: true);
    expect(disattivato('Attività dal computo'), findsOneWidget);
    expect(disattivato('Esporta'), findsOneWidget);
    expect(disattivato('Nuova versione'), findsOneWidget);
    expect(t.widget<TabellaScheda>(find.byType(TabellaScheda)).onSalvaCampo, isNull);
  });

  testWidgets('versione senza attività', (t) async {
    senzaAttivita = true;
    await apri(t, 360);
    expect(find.textContaining('Questa versione non ha attività'), findsOneWidget);
    await t.tap(find.text('Aggiungi un\'attività'));
    await t.pumpAndSettle();
    expect(chieste.last.$2, '/versioni/v1/attivita');
  });

  test('scala del diagramma: ora legale, margini, zoom', () {
    final s = ScalaGantt.di([{'inizio': '2027-03-20', 'fine': '2027-04-05'}], zoom: ZoomGantt.giorno, scadenza: DateTime.utc(2027, 4, 10))!;
    expect((s.dal, s.al, s.giorni), (DateTime.utc(2027, 3, 18), DateTime.utc(2027, 4, 12), 26));
    expect(s.x(DateTime.utc(2027, 3, 29)) - s.x(DateTime.utc(2027, 3, 28)), ZoomGantt.giorno.passo);
    expect(ScalaGantt.di([], zoom: ZoomGantt.mese), isNull);
    expect([30, 200, 900].map(ZoomGantt.perDurata), [ZoomGantt.giorno, ZoomGantt.settimana, ZoomGantt.mese]);
  });
}
