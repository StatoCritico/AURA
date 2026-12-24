import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/firmati.dart';
import 'package:atti_pa/ui/contabilita/liquidazione.dart';
import 'package:atti_pa/ui/contabilita/liquidazione_comuni.dart';
import 'package:atti_pa/ui/contabilita/liquidazione_scheda.dart';
import 'package:atti_pa/util/cartella_locale.dart';
import 'package:atti_pa/util/cartella_locale_vm.dart' as finta;
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object o, [int stato = 200]) =>
    http.Response.bytes(utf8.encode(jsonEncode(o)), stato, headers: {'content-type': 'application/json'});

Riga _fattura(int n, String stato, {bool confermata = false, String livello = 'attenzione', int segno = 1}) => {
      'id': 'f$n', 'codice': 'F-ABC$n', 'numero': '$n/PA', 'data': '2026-03-10', 'segno': segno, 'fornitore': 'Impresa Esempio dal nome piuttosto lungo S.r.l.',
      'cig': ['B1A2B3C3B8'], 'cup': [], 'causale': null, 'imponibile': '1000.10', 'iva': '220.02', 'totale': '1220.12', 'netto_a_pagare': '1000.10',
      'scadenza': '2026-05-09', 'giorni': -3, 'stato': stato, 'stato_nome': stato, 'motivo': null, 'rimandata': false,
      'contratti': [{'contratto_id': 1, 'codice': '25L07', 'titolo': 'Caldaia', 'imponibile': '1000.10', 'proposta': !confermata, 'mio': true}],
      'confermata': confermata, 'senza_cig_motivo': null, 'livello': livello, 'da_confermare': false, 'origine': 'xml', 'nome_file': 'a.xml',
      'avvisi': [{'codice': 'x', 'livello': livello, 'messaggio': 'Il fornitore non è l\'operatore del contratto 25L07'}],
      'firma': null, 'trasmissione': null, 'storia': [], 'contratti_possibili': [], 'righe': [], 'sal': [], 'ha_pdf_fornitore': true, 'ha_originale': true,
    }; // dart format off

Riga _situazione({String ruolo = 'rup', bool admin = false, List<Riga> lotti = const []}) => {
      'ruolo': ruolo, 'admin': admin, 'liquida': ruolo == 'tutti', 'messaggio': null, 'rup': ruolo == 'tutti' ? [{'email': 'a@b.it', 'nome': 'Paolo Bianco'}] : [],
      'fonte': {'tipo': 'cartella', 'descrizione': 'cartella /archivio/FATTURE', 'avviso': 'Il collegamento al gestionale non è attivo'},
      'canali': [], 'lotti': lotti,
      'stati': {'da_esaminare': 'Da esaminare', 'firmata': 'Firmata'}, 'avvertenza_firma': 'AURA non verifica la catena di fiducia.',
      'contenuti': {'pdf': 'PDF leggibile della fattura', 'attestazione': 'Attestazione e fattura', 'originale': 'File originale'},
      'impostazioni': {'contenuto': 'pdf', 'attestazione': {'titolo': 'Attestazione', 'premessa': 'Dichiara che:', 'voci': ['la prestazione è regolare;', 'nulla osta.']},
        'max_mb': 15, 'oltre': 'dividi', 'salva_nel_contratto': false},
      'cause_rifiuto': ['Operazione non resa'], 'max_mb': 20,
    };

Riga _lotto(int daPreparare, {int firmati = 0}) => {
      'id': 'l1', 'nome': '2026-12-23_01', 'contenuto': 'pdf', 'contenuto_nome': 'PDF leggibile della fattura', 'stato': 'aperto',
      'totale': 2, 'da_preparare': daPreparare, 'firmati': firmati, 'con_errore': 0,
      'documenti': [for (final n in [1, 2]) {'id': 'd$n', 'fattura_id': 'f$n', 'nome': 'F-ABC${n}_Impresa.pdf', 'dimensione': 4, 'errore': null, 'pronto': daPreparare == 0,
        'firmato': n <= firmati ? 'F-ABC$n.pdf.p7m' : null, 'verifica': n <= firmati ? {'firme': [{'firmatario': 'PAOLO BIANCO', 'data': '2026-12-23T10:00:00', 'integra': true}]} : null}],
    };

void main() {
  tearDown(() => finta.cartellaDiProva = null);

  test('somme in centesimi, note di credito in meno', () {
    expect([centesimi('0.1'), centesimi('-12.345'), centesimi(null), centesimi('10')], [10, -1234, 0, 1000]);
    expect(totaleCent([_fattura(1, 'x'), _fattura(2, 'x', segno: -1), _fattura(3, 'x')]), 122012);
    expect(euroCent(-5), '-0,05');
    expect(scadenza({'scadenza': '2026-12-24', 'giorni': 1}), 'scade il 24/12/2026, domani');
  });

  Future<List<http.Request>> monta(WidgetTester t, double largo, Object? Function(http.Request r, Riga corpo) risposta) async {
    t.view.physicalSize = Size(largo, 800);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    final chieste = <http.Request>[];
    final api = ApiClient('', client: MockClient((r) async {
      chieste.add(r);
      final json = (r.headers['content-type'] ?? '').startsWith('application/json') && r.body.isNotEmpty;
      final o = risposta(r, json ? jsonDecode(r.body) as Riga : {});
      return o is http.Response ? o : _json(o ?? {});
    }));
    await t.pumpWidget(Provider<ApiClient>.value(value: api, child: const MaterialApp(home: Scaffold(body: LiquidazionePagina()))));
    await t.pumpAndSettle();
    return chieste;
  }

  for (final largo in [360.0, 1280.0]) {
    testWidgets('RUP: esamina, prepara e trasmette a ${largo.toInt()} px', (t) async {
      final corpi = <String, Riga>{};
      var lotto = false, preparati = 2;
      await monta(t, largo, (r, corpo) {
        final p = r.url.path.replaceFirst(baseLiquidazione, '');
        if (r.method != 'GET') corpi[p] = corpo;
        final parti = [{'oggetto': 'Fatture da liquidare: 2 fatture', 'testo': 'Testo', 'fatture': ['f1', 'f2'], 'righe': [], 'colonne': [], 'allegati': [{'nome': 'a.p7m', 'dimensione': 2097152}]}];
        return switch (p) {
          '/situazione' => _situazione(lotti: lotto ? [_lotto(preparati)] : []),
          '/fatture' => r.url.queryParameters['stato'] == 'firmata'
              ? {'fatture': [_fattura(1, 'firmata'), _fattura(2, 'firmata', confermata: true)], 'trovate': 2, 'totale': '2440.24'}
              : {'fatture': [_fattura(1, 'da_esaminare'), _fattura(2, 'da_esaminare', livello: 'errore')], 'trovate': 2, 'totale': '2440.24'},
          '/preleva' => {'fonte': 'cartella', 'descrizione': 'cartella /archivio/FATTURE', 'nuove': 2, 'gia_presi': 1, 'rimasti': 0, 'avvisi': [],
            'file': [{'file': 'rotto.xml', 'esito': 'scartata', 'messaggio': 'Il file non è un XML leggibile'}]},
          '/lotti' => () {
              lotto = true;
              return _json({'lotto': _lotto(2), 'escluse': []}, 201);
            }(),
          '/lotti/l1/prepara' => _lotto(--preparati),
          '/trasmissioni/anteprima' => {'parti': parti, 'bloccate': [], 'avvisi': [], 'destinatari': [{'nome': 'Ada Neri', 'email': 'amm@esempio.it'}], 'altri': [], 'rispondi_a': 'p@b.it',
            'canali': [{'codice': 'email', 'nome': 'E-mail', 'disponibile': true}, {'codice': 'pagina', 'nome': 'Solo nella pagina', 'disponibile': true, 'motivo': null}]},
          '/trasmissioni' => {'gia_inviata': false, 'trasmissione': {'id': 't', 'stato': 'inviata', 'canale': 'email', 'destinatari': ['amm@esempio.it'], 'messaggi': [{'parte': 1, 'stato': 'inviata', 'oggetto': 'Fatture', 'fatture': ['f1', 'f2']}]}},
          _ => {'fatte': [], 'escluse': []},
        };
      });
      await t.tap(find.byKey(const ValueKey('preleva')));
      await t.pumpAndSettle();
      expect(find.text('Prese 2 fatture nuove'), findsOneWidget);
      expect(find.textContaining('non è un XML leggibile'), findsOneWidget);
      await t.dragUntilVisible(find.byKey(const ValueKey('scegli-tutte')), find.byType(CustomScrollView), const Offset(0, -100));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('scegli-tutte')));
      await t.pumpAndSettle();
      expect(find.textContaining('2 fatture: 2.440,24 €'), findsOneWidget);
      await t.tap(find.byKey(const ValueKey('alla-firma')));
      await t.pumpAndSettle();
      await t.tap(find.text('Attestazione e fattura'));
      await t.pumpAndSettle();
      FilledButton crea() => t.widget(find.byKey(const ValueKey('crea-lotto')));
      expect(crea().onPressed, isNull); // né frasi spuntate né errori accettati
      await t.ensureVisible(find.text('nulla osta.'));
      await t.tap(find.text('nulla osta.'));
      await t.ensureVisible(find.byKey(const ValueKey('conferma-avvisi')));
      await t.tap(find.byKey(const ValueKey('conferma-avvisi')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('crea-lotto')));
      await t.pumpAndSettle();
      expect(corpi['/lotti'], {'fatture': ['f1', 'f2'], 'contenuto': 'attestazione', 'conferme': ['nulla osta.'], 'conferma_avvisi': true});
      expect(preparati, 0); // il passo 2 ha preparato i documenti da solo
      expect(find.byKey(const ValueKey('zip-l1')), findsOneWidget);

      await t.ensureVisible(find.byKey(const ValueKey('passo-2')));
      await t.tap(find.byKey(const ValueKey('passo-2')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('scegli-tutte')));
      await t.pumpAndSettle();
      expect(find.byKey(const ValueKey('conferma-contratti')), findsOneWidget);
      await t.tap(find.byKey(const ValueKey('trasmetti')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('canale-pagina')));
      await t.pumpAndSettle();
      expect(find.text('Destinatari'), findsNothing);
      await t.tap(find.byKey(const ValueKey('canale-email')));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('invia')));
      await t.pumpAndSettle();
      expect(corpi['/trasmissioni']!['canale'], 'email');
      expect(corpi['/trasmissioni']!['destinatari'], ['amm@esempio.it']);
      expect('${corpi['/trasmissioni']!['chiave']}'.length, 32);
      expect(find.textContaining('Inviata a amm@esempio.it'), findsOneWidget);
      expect(t.takeException(), isNull);
    });

    testWidgets('scheda della fattura e contratti a ${largo.toInt()} px', (t) async {
      t.view.physicalSize = Size(largo, 800);
      t.view.devicePixelRatio = 1;
      addTearDown(t.view.reset);
      Riga? salvato;
      final api = ApiClient('', client: MockClient((r) async {
        if (r.method == 'PUT') salvato = jsonDecode(r.body) as Riga;
        if (r.url.path.endsWith('/contratti/1')) return _json({'ordini': [{'id': 'o1', 'numero': 2, 'oggetto': 'Centrale'}]});
        if (r.url.path.endsWith('/contabilita/contratti')) return _json({'contratti': [{'id': 9, 'codice': '26L01', 'titolo': 'Altro contratto'}]});
        return _json(_fattura(1, 'firmata'));
      }));
      await t.pumpWidget(MaterialApp(home: SchedaLiquidazione(api: api, id: 'f1')));
      await t.pumpAndSettle();
      await t.dragUntilVisible(find.byKey(const ValueKey('cambia-contratti')), find.byType(ListView).first, const Offset(0, -120));
      await t.tap(find.byKey(const ValueKey('cambia-contratti')));
      await t.pumpAndSettle();
      await t.enterText(find.widgetWithText(TextField, 'Imponibile'), '600,10');
      await t.pumpAndSettle();
      expect(find.text('Restano 400,00 € non assegnati'), findsOneWidget);
      await t.tap(find.text('Altro contratto'));
      await t.pumpAndSettle();
      await t.ensureVisible(find.widgetWithText(TextField, 'Contratto').last);
      await t.enterText(find.widgetWithText(TextField, 'Contratto').last, '26L');
      await t.pumpAndSettle();
      await t.tap(find.text('26L01 – Altro contratto'));
      await t.pumpAndSettle();
      await t.tap(find.byKey(const ValueKey('salva-contratti')));
      await t.pumpAndSettle();
      expect(salvato!['quote'], [
        {'contratto_id': 1, 'ordine_id': null, 'imponibile': '600.10'},
        {'contratto_id': 9, 'ordine_id': null, 'imponibile': '400.00'},
      ]);
      expect(t.takeException(), isNull);
    });
  }

  testWidgets('cartella del computer: salva, firma, rilegge solo i firmati', (t) async {
    final cartella = finta.cartellaDiProva = CartellaLocale('Da firmare');
    final corpi = <String>[];
    await monta(t, 1280, (r, _) {
      final p = r.url.path.replaceFirst(baseLiquidazione, '');
      if (p == '/situazione') return _situazione(lotti: [_lotto(0)]);
      if (p.startsWith('/documenti/')) return http.Response.bytes([1, 2, 3, 4], 200);
      if (p == '/firmati') {
        corpi.add(latin1.decode(r.bodyBytes));
        return {'accettati': 1, 'esiti': [{'file': 'F-ABC1_Impresa.pdf.p7m', 'esito': 'firmato', 'messaggio': 'Firma integra', 'numero': '1/PA', 'fornitore': 'Impresa', 'firme': [{'firmatario': 'PAOLO BIANCO', 'integra': true}]},
          {'file': 'strano.pdf', 'esito': 'non_riconosciuto', 'messaggio': 'Non corrisponde a nessuno dei documenti'}]};
      }
      return {'fatture': [], 'trovate': 0, 'totale': '0'};
    });
    await t.tap(find.byKey(const ValueKey('passo-1')));
    await t.pumpAndSettle();
    await t.tap(find.text('Salva in una cartella del computer'));
    await t.pumpAndSettle();
    expect(cartella.file.keys, ['F-ABC1_Impresa.pdf', 'F-ABC2_Impresa.pdf']);
    cartella.file['F-ABC1_Impresa.pdf.p7m'] = Uint8List.fromList(List.filled(9, 7));
    cartella.file['appunti.txt'] = Uint8List(3);
    cartella.file['strano.pdf'] = Uint8List(12);
    await t.tap(find.text('Rileggi la cartella'));
    await t.pumpAndSettle();
    expect(corpi.single, contains('F-ABC1_Impresa.pdf.p7m'));
    expect(corpi.single, isNot(contains('F-ABC2_Impresa.pdf"')));
    expect(corpi.single, isNot(contains('appunti')));
    await t.drag(find.byType(ListView).first, const Offset(0, -600));
    await t.pumpAndSettle();
    expect(find.text('Acquisiti 1 file su 2'), findsOneWidget);
    expect(find.textContaining('Firmato da PAOLO BIANCO'), findsOneWidget);
  });

  testWidgets('il firmato di una fattura, con il motivo se ha firmato un altro', (t) async {
    t.view.physicalSize = const Size(1280, 1600);
    t.view.devicePixelRatio = 1;
    addTearDown(t.view.reset);
    final corpi = <String>[];
    final scheda = {..._fattura(1, 'da_esaminare'), 'storia': [], 'contratti_possibili': [], 'righe': [], 'sal': [], 'puo_firmare': true, 'firma': null, 'ha_originale': false, 'ha_pdf_fornitore': false};
    final api = ApiClient('http://x', client: MockClient((r) async {
      if (r.method != 'POST') return r.url.path.endsWith('/leggibile') ? http.Response('', 404) : _json(scheda);
      corpi.add(latin1.decode(r.bodyBytes));
      return corpi.length == 1 ? _json({'detail': {'messaggio': 'Firmato da LUCA VERDI', 'codice': 'altra_persona'}}, 409) : _json({...scheda, 'stato': 'firmata'});
    }));
    await t.pumpWidget(MaterialApp(home: SchedaLiquidazione(api: api, id: 'f1', scegli: () async => FileScelto('a.p7m', Uint8List.fromList([1, 2])))));
    await t.pumpAndSettle();
    await t.ensureVisible(find.byKey(const ValueKey('carica-firmato')));
    await t.tap(find.byKey(const ValueKey('carica-firmato')));
    await t.pumpAndSettle();
    expect(find.text('Firmato da LUCA VERDI'), findsOneWidget);
    await t.enterText(find.byKey(const ValueKey('testo')), 'Sostituisce il RUP in ferie');
    await t.pumpAndSettle();
    await t.tap(find.text('Carica lo stesso'));
    await t.pumpAndSettle();
    expect(corpi.last, contains('Sostituisce il RUP in ferie'));
  });

  testWidgets('copie firmate di un certificato', (t) async {
    final fatte = <String>[];
    final api = ApiClient('http://x', client: MockClient((r) async {
      fatte.add('${r.method} ${r.url.path}');
      return _json({'avvertenza': 'Nota', 'firmati': [if (r.method == 'POST') {'id': 'k', 'nome': 'cert.pdf.p7m', 'caricato_da': 'rup', 'caricato_il': '2026-12-24T10:00:00', 'firme': [{'firmatario': 'PAOLO BIANCO', 'integra': true}]}]});
    }));
    await t.pumpWidget(MaterialApp(home: FinestraFirmati(api: api, tipo: 'certificato', id: 'c1', scegli: () async => FileScelto('cert.pdf.p7m', Uint8List.fromList([1])))));
    await t.pumpAndSettle();
    expect(find.text('Nessuna copia firmata.'), findsOneWidget);
    await t.tap(find.byKey(const ValueKey('carica-firmato')));
    await t.pumpAndSettle();
    expect(find.textContaining('Firmato da PAOLO BIANCO'), findsOneWidget);
    expect(fatte.last, 'POST /api/v1/contabilita/firmati/certificato/c1');
  });

  testWidgets('Amministrativi: tutti i firmati in una cartella del computer', (t) async {
    final cartella = finta.cartellaDiProva = CartellaLocale('Dicembre');
    await monta(t, 1280, (r, _) {
      final p = r.url.path.replaceFirst(baseLiquidazione, '');
      if (p == '/situazione') return _situazione(ruolo: 'tutti');
      if (p.endsWith('/firmato')) return http.Response.bytes([1, 2], 200);
      return {'fatture': [{..._fattura(1, 'trasmessa', confermata: true), 'firma': {'firmato': 'F-ABC1.pdf.p7m'}}, _fattura(2, 'trasmessa')], 'trovate': 2, 'totale': '1', 'pagina': 1};
    });
    await t.tap(find.byKey(const ValueKey('scarica-tutte')));
    await t.pumpAndSettle();
    expect(cartella.file.keys, ['F-ABC1.pdf.p7m']);
    expect(t.takeException(), isNull);
  });

  testWidgets('Amministrativi: da liquidare', (t) async {
    Riga? inviato;
    await monta(t, 360, (r, corpo) {
      final p = r.url.path.replaceFirst(baseLiquidazione, '');
      if (p == '/situazione') return _situazione(ruolo: 'tutti');
      if (p == '/fatture/liquida') {
        inviato = corpo;
        return {'fatte': ['f1'], 'escluse': [{'id': 'f2', 'numero': '2/PA', 'fornitore': 'Impresa', 'motivo': 'È già liquidata'}]};
      }
      return {'fatture': [_fattura(1, 'trasmessa', confermata: true)], 'trovate': 1, 'totale': '1220.12'};
    });
    expect(find.textContaining('trasmesse dai RUP'), findsOneWidget);
    await t.tap(find.byKey(const ValueKey('scegli-tutte')));
    await t.pumpAndSettle();
    await t.tap(find.byKey(const ValueKey('liquida')));
    await t.pumpAndSettle();
    expect(find.byKey(const ValueKey('scarica-tutte')), findsOneWidget);
    await t.tap(find.byKey(const ValueKey('salva-liquidate')));
    await t.pumpAndSettle();
    expect(inviato!['voci'], [{'fattura_id': 'f1', 'importo': '1000.10'}]);
    expect(find.text('È già liquidata'), findsOneWidget);
    expect(t.takeException(), isNull);
  });
}
