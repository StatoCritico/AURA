import 'dart:convert';
import 'dart:typed_data';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/contabilita/comune.dart';
import 'package:atti_pa/ui/contabilita/fatture.dart';
import 'package:atti_pa/ui/contabilita/fatture_scheda.dart';
import 'package:atti_pa/ui/contabilita/riepilogo.dart';
import 'package:atti_pa/ui/procedimento/quadro.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/util/scelta_file.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

http.Response _json(Object o, [int stato = 200]) => http.Response.bytes(utf8.encode(jsonEncode(o)), stato, headers: {'content-type': 'application/json'});

const _contratto = {'id': 7, 'codice': '26L01', 'titolo': 'Manutenzione straordinaria delle coperture di un edificio di prova'};

Map<String, dynamic> _breve({bool daConfermare = false}) => {
      'id': 'f1', 'numero': '12/PA', 'data': '2026-03-10', 'tipo_documento': 'TD01', 'tipo': 'Fattura', 'segno': 1,
      'fornitore': 'Impresa Esempio S.r.l. con un nome molto lungo', 'fornitore_piva': '01234567897', 'cig': ['B1A2B3C3B8'], 'cup': [],
      'imponibile': '10000.00', 'iva': '2200.00', 'totale': '12200.00', 'netto_a_pagare': '10000.00', 'stato': 'ricevuta', 'data_scadenza': '2026-05-09',
      'scaduta': true, 'origine': daConfermare ? 'pdf' : 'xml', 'da_confermare': daConfermare, 'livello': 'attenzione', 'avvisi': 1, 'ha_pdf': daConfermare,
      'contratti': [{'id': 7, 'codice': '26L01', 'titolo': 'x', 'proposta': true}], //
    };

Map<String, dynamic> _scheda({bool daConfermare = false}) => {
      ..._breve(daConfermare: daConfermare),
      'causale': 'Lavori', 'cassa': null, 'ritenuta': null, 'bollo': null, 'split_payment': daConfermare ? null : true, 'note': null, 'data_ricezione': null,
      'identificativo_sdi': '555', 'riferimento_esterno': null, 'nome_file': 'f.xml', 'ha_originale': true, 'stato_nome': 'Ricevuta',
      'cause_rifiuto': {'cig_cup': 'CIG o CUP mancante o errato'},
      'dati': {
        'pagamenti_previsti': [{'importo': '10000.00', 'scadenza': '2026-05-09', 'iban': 'IT60 … 3456'}],
        'allegati': [{'nome': 'relazione.pdf'}],
        if (daConfermare) 'lettura': {'metodo': 'testo', 'fonti': {'totale': 'Totale documento 12.200,00'}, 'dal_modello': [], 'mancano': ['fornitore']},
      },
      'righe': [{'numero': 1, 'descrizione': 'Lavori di manutenzione', 'quantita': '1.00000', 'um': 'cad', 'prezzo': '10000.00000', 'totale': '10000.00000', 'aliquota': '22.00', 'natura': null}],
      'quote': [{'id': 'q1', 'contratto_id': 7, 'contratto': '26L01 – Manutenzione', 'ordine_id': null, 'ordine': null, 'certificato_id': null, 'certificato': null,
        'voce_quadro': null, 'imponibile': '10000.00', 'iva': '2200.00', 'proposta': true}],
      'contratti_possibili': [], 'pagamenti': [{'id': 'p1', 'data': '2026-04-01', 'importo': '4000.00', 'riferimento': '77', 'origine': 'nfs'}],
      'pagato': '4000.00', 'resta': '6000.00',
      'controlli': [
        {'codice': 'totale', 'livello': 'ok', 'messaggio': 'Imponibile più IVA dà il totale'},
        {'codice': 'cup', 'livello': 'attenzione', 'messaggio': 'Il contratto ha un CUP ma la fattura non lo riporta', 'differenza': '12.50'},
      ], //
    };

Map<String, dynamic> _quadro({bool conQuadro = true}) {
  const residui = {'da_contabilizzare': '20000.00', 'da_fatturare': '1000.00', 'da_liquidare': '0.00', 'da_pagare': '29000.00', 'contrattuale': '21200.00'};
  final avanzamento = {
    'affidato': '100000.00', 'varianti': '20000.00', 'aggiornato': '120000.00', 'contabilizzato': '100000.00', 'certificato': '99500.00', 'fatturato': '98800.00',
    'liquidato': null, 'pagato': '130000.00', 'revisione_prezzi': '1500.00', 'da_confermare': null, 'residui': residui, 'residuo_da_fatturare_su': 'certificato',
    'percentuali': {'contabilizzato': '83.33', 'certificato': '82.92', 'fatturato': '82.33', 'pagato': '108.33'},
    'fonti': {'contabilizzato': 'SAL n. 2', 'fatturato': '3 fatture'}, 'note': ['Una nota'], //
  };
  final voci = [
    {'codice': 'A1', 'sezione': 'A', 'descrizione': 'Lavori a corpo e a misura, al netto del ribasso', 'importo': '95000.00', 'aliquota_iva': '22.00', 'iva': '20900.00', 'contrattuale': true, 'fonte': 'Contratto', 'ordine': 0},
    {'codice': 'B5', 'sezione': 'B', 'descrizione': 'Imprevisti', 'importo': null, 'aliquota_iva': null, 'iva': null, 'contrattuale': false, 'fonte': 'All. I.7', 'ordine': 1},
  ];
  return {
    'contratto': _contratto, 'tipo_predefinito': 'lavori', 'tipi': {'lavori': 'Lavori', 'servizi_forniture': 'Servizi e forniture'},
    'fasi': {'iniziale': 'Iniziale', 'affidamento': 'Dopo l\'affidamento', 'variante': 'Variante', 'assestato': 'Assestato'}, 'fonti': {'lavori': 'Voci dell\'Allegato I.7'},
    'quadri': [
      if (conQuadro)
        {'id': 'q1', 'versione': 1, 'nome': 'Dopo l\'affidamento', 'tipo': 'lavori', 'fase': 'affidamento', 'fase_nome': 'Dopo l\'affidamento', 'data': '2026-01-10', 'atto': 'Atto 1',
          'importo_atto': '115900.00', 'vigente': true, 'note': null, 'updated_at': 'x', 'voci': voci,
          'totali': {'sezioni': {'A': {'imponibile': '95000.00', 'iva': '20900.00'}}, 'imponibile': '95000.00', 'iva': '20900.00', 'totale': '115900.00', 'contrattuale': '95000.00',
            'senza_importo': 1, 'senza_aliquota': 0}},
    ],
    'avanzamento': avanzamento,
    'riepilogo': {
      'tipo': 'lavori', 'quadro': conQuadro ? 'Dopo l\'affidamento' : null, 'fase': 'affidamento', 'economie': '15000.00', 'semaforo': 'errore', 'iva': {'quadro': '20900.00', 'fatture': '8756.00'},
      'origini': {'scelta': 'scelta dall\'ufficio', 'testo': 'dalla causale', 'contratto': 'fattura del contratto', 'incarico': 'incarico collegato'},
      'gruppi': [
        {'codice': 'lavori', 'nome': 'Lavori', 'importo': '95000.00', 'impegnato': '120000.00', 'fatturato': '98800.00', 'residuo': '-3800.00', 'percentuale': '104.00', 'esito': 'errore'},
        {'codice': 'somme', 'nome': 'Somme a disposizione', 'importo': '20000.00', 'impegnato': '9000.00', 'fatturato': '4000.00', 'residuo': '16000.00', 'percentuale': '20.00', 'esito': 'ok'},
      ],
      'voci': [
        {'codice': 'A', 'nome': 'Voci affidate: A1, A2, A3', 'gruppo': 'lavori', 'voci': ['A1'], 'importo': '95000.00', 'impegnato': '120000.00', 'fatturato': '98800.00', 'residuo': '-3800.00', 'percentuale': '104.00', 'esito': 'errore'},
        {'codice': 'B8', 'nome': 'Spese tecniche', 'gruppo': 'somme', 'voci': ['B8'], 'importo': '20000.00', 'impegnato': '9000.00', 'fatturato': '4000.00', 'residuo': '16000.00', 'percentuale': '20.00', 'esito': 'ok'},
      ],
      'verifiche': [{'codice': 'lavori', 'titolo': 'Lavori entro il quadro', 'esito': 'errore', 'spiegazione': 'Fatturato 98.800,00, limite 95.000,00. Serve una variante', 'differenza': '3800.00'}],
      'fatture': [
        {'id': 'q1', 'fattura_id': 'f1', 'numero': 'F1', 'data': '2026-03-05', 'fornitore': 'Impresa', 'stato': 'pagata', 'stato_nome': 'Pagata', 'da_confermare': false, 'proposta': false, 'contratto': '26L01', 'contratto_id': 7,
          'propria': true, 'voce': 'A1', 'descrizione': 'Lavori', 'gruppo': 'lavori', 'origine': 'contratto', 'importo': '98800.00', 'iva': '21736.00', 'conta': true},
        {'id': 'q2', 'fattura_id': 'f2', 'numero': 'P1', 'data': '2026-04-05', 'fornitore': 'Studio', 'stato': 'verificata', 'stato_nome': 'Verificata', 'da_confermare': false, 'proposta': false, 'contratto': '26I02', 'contratto_id': 9,
          'propria': false, 'voce': 'B8', 'descrizione': 'Spese tecniche', 'gruppo': 'somme', 'origine': 'incarico', 'importo': '4000.00', 'iva': null, 'conta': true},
      ],
    },
    'voci_possibili': [{'codice': 'A1', 'descrizione': 'Lavori', 'sezione': 'A'}, {'codice': 'B5', 'descrizione': 'Imprevisti', 'sezione': 'B'}, {'codice': 'B8', 'descrizione': 'Spese tecniche', 'sezione': 'B'}],
    'collegati': [
      {'id': 9, 'codice': '26I02', 'titolo': 'Direzione dei lavori', 'operatore': 'Studio', 'ruoli': ['DL'], 'importo': '9000.00', 'voce': 'B8', 'percentuale': '100', 'serviti': 1, 'applicativo': false, 'da_ruolo': true, 'confermato': false, 'escluso': false, 'conta': true, 'fatture': 1},
      {'id': 10, 'codice': '26I03', 'titolo': 'Sicurezza di più cantieri', 'operatore': null, 'ruoli': ['CSE'], 'importo': null, 'voce': 'B8', 'percentuale': '100', 'serviti': 3, 'applicativo': false, 'da_ruolo': true, 'confermato': false, 'escluso': false, 'conta': false, 'fatture': 0},
    ],
    'quadratura': [
      {'codice': 'sal', 'titolo': 'SAL entro contratto e varianti', 'esito': 'ok', 'differenza': null, 'spiegazione': 'Contabilizzato 100.000,00'},
      {'codice': 'pagato', 'titolo': 'Pagato entro il liquidato', 'esito': 'errore', 'differenza': '100.00', 'spiegazione': 'Pagato 130.000,00'},
    ],
    'semaforo': 'errore', 'tolleranza': '1.00', 'confronto': null, 'confronto_con': null,
    'ordini': [{'id': 'o1', 'numero': 1, 'oggetto': 'Coperture del corpo A con un oggetto lungo', 'avanzamento': {...avanzamento, 'affidato': '5000.00', 'varianti': '0'}}],
    'certificati': [], 'applicativi': [], 'accordo': null,
  };
}

typedef _Richieste = List<(String, String, Object?)>;

Future<_Richieste> _apri(WidgetTester t, Widget pagina, double larghezza,
    {Map<String, dynamic>? scelto, Map<String, Object> risposte = const {}, bool consultazione = false}) async {
  t.view.physicalSize = Size(larghezza, 6000); // alta: gli elenchi costruiscono solo ciò che si vede
  t.view.devicePixelRatio = 1;
  addTearDown(t.view.reset);
  final richieste = <(String, String, Object?)>[];
  final api = ApiClient('', client: MockClient((r) async {
    final p = r.url.path.replaceFirst('/api/v1/contabilita', '');
    Object? corpo;
    try {
      corpo = r.body.isEmpty ? null : jsonDecode(r.body);
    } on FormatException {
      corpo = r.body;
    }
    richieste.add((r.method, r.url.hasQuery ? '$p?${Uri.decodeFull(r.url.query)}' : p, corpo));
    final chiave = '${r.method} $p';
    if (risposte.containsKey(chiave)) return _json(risposte[chiave]!);
    if (p == '/fatture') {
      return _json({'fatture': [_breve()], 'totale': 120, 'pagina': 1, 'per_pagina': 50, 'somme': {'imponibile': '10000.00', 'iva': '2200.00'}, 'per_stato': {}, 'da_confermare': 2});
    }
    if (p == '/fatture/scadenzario') {
      return _json({'fasce': [{'codice': 'scadute', 'nome': 'Scadute', 'fatture': 1, 'importo': '10000.00'}],
        'fatture': [{..._breve(), 'fascia': 'scadute', 'giorni': -5, 'resta': '10000.00', 'scadenza_fonte': '30 giorni dalla data della fattura'}], 'totale': 1});
    }
    if (r.url.path.endsWith('/economico')) return _json({'riepilogo': {}, 'voci': [], 'incarichi': [], 'tipi': [], 'modificabile': true});
    if (p.endsWith('/scelte')) {
      return _json({'contratto': 'x', 'ordini': [], 'certificati': [{'id': 'c1', 'nome': 'Certificato n. 1 – 9.950,00 €'}], 'voci': [{'codice': 'A1', 'nome': 'A1 – Lavori'}]});
    }
    if (p == '/quadri/panoramica') {
      return _json({
        'contratti': [{..._contratto, 'operatore': 'Impresa Esempio', 'accordo_quadro': false, 'aggiornato': '120000.00', 'contabilizzato': '100000.00', 'fatturato': null, 'pagato': '69800.00',
          'percentuali': {'contabilizzato': '83.33', 'pagato': '58.17'}, 'semaforo': 'attenzione', 'problemi': ['Fatture con il certificato'], 'ha_quadro': false}],
        'totale': 1, 'pagina': 1, 'per_pagina': 50, 'somme': {'aggiornato': '120000.00'}, 'semafori': {'attenzione': 1}, 'anni': [2026], 'rup': ['rup@example.it'], 'fasi': ['esecuzione'],
      });
    }
    if (p == '/contratti') return _json({'contratti': [_contratto]});
    if (p == '/contratti/7/quadro') return _json(_quadro());
    if (p.startsWith('/fatture/f1')) return _json(_scheda());
    return _json({});
  }));
  final contratto = ContrattoScelto()..scegli(scelto);
  await t.pumpWidget(MultiProvider(
    providers: [Provider<ApiClient>.value(value: api), ChangeNotifierProvider<ContrattoScelto>.value(value: contratto)],
    child: MaterialApp(home: Scaffold(body: PermessoScheda(soloConsultazione: consultazione, child: pagina))),
  ));
  await t.pumpAndSettle();
  return richieste;
}

Future<void> _tocca(WidgetTester t, Finder f) async {
  await t.ensureVisible(f);
  await t.pumpAndSettle();
  await t.tap(f);
  await t.pumpAndSettle();
}

void main() {
  for (final larghezza in [360.0, 1280.0]) {
    group('a ${larghezza.toInt()} px', () {
      testWidgets('elenco, filtri, caricamento e scadenze', (t) async {
        final richieste = await _apri(t, FatturePagina(scegli: () async => [FileScelto('a.xml', Uint8List(3)), FileScelto('b.pdf', Uint8List(3))]), larghezza, risposte: {
          'POST /fatture/carica': {
            'esiti': [
              {'file': 'a.xml', 'esito': 'nuova', 'messaggio': 'Registrata', 'fattura_id': 'f1', 'numero': '12/PA', 'fornitore': 'Impresa', 'da_confermare': false, 'contratti': [{'id': 7, 'codice': '26L01'}]},
              {'file': 'b.pdf', 'esito': 'scartata', 'messaggio': 'Il PDF è protetto da password', 'fattura_id': null, 'numero': null, 'fornitore': null, 'da_confermare': false, 'contratti': []},
            ],
            'conteggi': {'nuova': 1, 'scartata': 1}, //
          },
        });
        expect(find.textContaining('120 fatture · imponibile 10.000,00 €'), findsOneWidget);
        expect(find.text('Abbinamento proposto'), findsOneWidget);
        await _tocca(t, find.text('Senza contratto').first);
        expect(richieste.last.$2, contains('senza_contratto=1'));
        await _tocca(t, find.byTooltip('Pagina successiva'));
        expect(richieste.last.$2, contains('pagina=2'));
        await _tocca(t, find.byKey(const ValueKey('carica-fatture')));
        expect(find.text('2 nuove · 2 scartate'), findsOneWidget); // i PDF vanno in una richiesta a parte: gli esiti si sommano
        expect(find.textContaining('protetto da password'), findsNWidgets(2));
        await _tocca(t, find.text('Chiudi'));
        await _tocca(t, find.text('Scadenze'));
        expect(find.textContaining('scaduta da 5 giorni (30 giorni dalla data'), findsOneWidget);
        expect(t.takeException(), isNull);
      });

      testWidgets('scheda: controlli, quote, stato e pagamento', (t) async {
        final richieste = await _apri(t, const FatturePagina(), larghezza);
        await _tocca(t, find.textContaining('Fattura n. 12/PA').first);
        expect(find.byType(SchedaFattura), findsOneWidget);
        expect(find.textContaining('IT60 … 3456'), findsOneWidget);
        expect(find.text('Imponibile più IVA dà il totale'), findsNothing);
        await _tocca(t, find.text('Mostra anche 1 a posto'));
        expect(find.text('Imponibile più IVA dà il totale'), findsOneWidget);
        await _tocca(t, find.byKey(const ValueKey('modifica-quote')));
        await t.enterText(find.byKey(const ValueKey('quota-0')), '9.000,50');
        await t.pumpAndSettle();
        expect(find.text('Restano 999,50 € da ripartire'), findsOneWidget);
        await _tocca(t, find.byKey(const ValueKey('salva-modulo')));
        final quote = richieste.lastWhere((r) => r.$1 == 'PUT');
        expect(quote.$2, '/fatture/f1/quote');
        expect((quote.$3 as Map)['quote'][0]['imponibile'], '9000.50');
        await _tocca(t, find.byKey(const ValueKey('cambia-stato')));
        await _tocca(t, find.text('Rifiutata'));
        expect(find.textContaining('chiedi una nota di credito'), findsOneWidget);
        await _tocca(t, find.text('CIG o CUP mancante o errato'));
        await _tocca(t, find.byKey(const ValueKey('salva-modulo')));
        expect(richieste.last.$3, {'stato': 'rifiutata', 'causa': 'cig_cup', 'motivo': ''});
        await _tocca(t, find.byKey(const ValueKey('aggiungi-pagamento')));
        expect(find.widgetWithText(TextField, '6.000,00'), findsOneWidget);
        await _tocca(t, find.byKey(const ValueKey('salva-modulo')));
        expect((richieste.last.$3 as Map)['importo'], '6000.00');
        expect(t.takeException(), isNull);
      });

      testWidgets('PDF da confermare accanto al documento', (t) async {
        final richieste = await _apri(t, const FatturePagina(), larghezza, risposte: {'GET /fatture/f1': _scheda(daConfermare: true)});
        await _tocca(t, find.textContaining('Fattura n. 12/PA').first);
        expect(find.text('Controlla i dati letti dal PDF'), findsOneWidget);
        expect(find.textContaining('Nel PDF: «Totale documento 12.200,00»'), findsOneWidget);
        expect(find.textContaining('Anteprima:'), larghezza > 1000 ? findsOneWidget : findsNothing);
        await _tocca(t, find.text('Sì'));
        await _tocca(t, find.byKey(const ValueKey('salva-dati')));
        final r = richieste.lastWhere((r) => r.$1 == 'PUT');
        expect([(r.$3 as Map)['split_payment'], (r.$3 as Map)['totale'], (r.$3 as Map)['cig']], [true, '12200.00', ['B1A2B3C3B8']]);
        expect(find.text('Controlla i dati letti dal PDF'), findsNothing); // la risposta è confermata
        expect(t.takeException(), isNull);
      });

      testWidgets('quadro: vista d\'insieme e contratto', (t) async {
        final richieste = await _apri(t, const RiepilogoPagina(), larghezza);
        expect(find.textContaining('Da guardare: Fatture con il certificato'), findsOneWidget);
        await _tocca(t, find.textContaining('26L01 – Manutenzione').last);
        expect(richieste.any((r) => r.$2 == '/contratti/7/quadro'), isTrue);
        // limiti separati
        expect(find.text('Limiti: non torna'), findsOneWidget);
        expect(find.text('98.800,00 €, 104,0%'), findsOneWidget);
        expect(find.text('4.000,00 €, 20,0%'), findsOneWidget);
        expect(find.textContaining('Serve una variante'), findsOneWidget);
        // fatture classificate: si cambia la voce solo a quelle del contratto
        expect(find.byKey(const ValueKey('voce-q2')), findsNothing);
        await _tocca(t, find.byKey(const ValueKey('voce-q1')));
        await _tocca(t, find.text('B5 Imprevisti'));
        expect(richieste.lastWhere((r) => r.$1 == 'PUT'), predicate<(String, String, Object?)>((r) => r.$2 == '/quote/q1/voce' && '${r.$3}' == '{voce: B5}'));
        await _tocca(t, find.widgetWithText(FilterChip, 'Somme a disposizione: 1'));
        expect(find.textContaining('n. F1 del'), findsNothing);
        // un incarico che serve più contratti: si indica la parte
        expect(find.textContaining('serve 3 contratti'), findsOneWidget);
        await _tocca(t, find.byKey(const ValueKey('collegato-10')));
        await t.enterText(find.widgetWithText(TextField, 'Parte che riguarda questo contratto'), '40');
        await _tocca(t, find.byKey(const ValueKey('salva-modulo')));
        expect(richieste.lastWhere((r) => r.$1 == 'PUT').$3, {'voce': 'B8', 'percentuale': '40', 'escluso': false});
        // avanzamento e quadratura
        expect(find.text('Quadratura: non torna'), findsOneWidget);
        expect(find.text('130.000,00 €, 108,3%'), findsOneWidget);
        expect(find.text('non presente in AURA'), findsOneWidget);
        expect(find.text('SAL entro contratto e varianti'), findsNothing);
        await _tocca(t, find.byKey(const ValueKey('tutte-le-verifiche')));
        expect(find.text('SAL entro contratto e varianti'), findsOneWidget);
        await _tocca(t, find.byKey(const ValueKey('tutti-i-contratti')));
        expect(find.textContaining('Da guardare:'), findsOneWidget);
        expect(t.takeException(), isNull);
      });

      testWidgets('quadro economico del contratto: si modifica nella tabella', (t) async {
        final richieste = await _apri(t, const QuadroEconomicoPagina(), larghezza, scelto: _contratto);
        await _tocca(t, find.byKey(const ValueKey('modifica-quadro')));
        await _tocca(t, find.byKey(const ValueKey('togli-vuote')));
        await t.enterText(find.byKey(const ValueKey('importo-voce-0')), '96.000');
        await _tocca(t, find.byKey(const ValueKey('aggiungi-voce')));
        await t.enterText(find.widgetWithText(TextField, 'Voce').last, 'Prove');
        expect(find.textContaining('96.000,00 € + IVA 21.120,00 € = 117.120,00 €'), findsOneWidget);
        await _tocca(t, find.byKey(const ValueKey('salva-quadro')));
        final r = richieste.lastWhere((r) => r.$1 == 'PUT').$3 as Map;
        expect([for (final v in r['voci'] as List) (v['codice'], v['importo'], v['aliquota_iva'], v['fonte'])],
            [('A1', '96000', '22', 'Scritto dall\'ufficio'), ('B1', '', '', null)]);
        expect(t.takeException(), isNull);
      });

      testWidgets('quadro prima dell\'appalto: senza contratto, dal foglio, e poi si collega', (t) async {
        final libero = {...(_quadro()['quadri'] as List).first as Map<String, dynamic>, 'id': 'q5', 'oggetto': 'Nuova copertura', 'cup': null, 'contratto_id': null, 'fase': 'iniziale'};
        final voci = [{'codice': 'A1', 'sezione': 'A', 'descrizione': 'Lavori', 'importo': '10.00', 'aliquota_iva': null, 'contrattuale': true, 'fonte': null, 'ordine': 0}];
        final richieste = await _apri(t, QuadroEconomicoPagina(scegli: () async => FileScelto('m.xlsx', Uint8List(3))), larghezza, risposte: {
          'GET /quadri/liberi': {..._quadro(), 'quadri': [libero]},
          'POST /quadri/leggi-foglio': {'voci': voci, 'avvisi': [], 'totali': {'totale': '10.00'}},
          'POST /quadri': libero, 'POST /quadri/q5/collega': {...libero, 'contratto_id': 7}, //
        });
        expect(find.text('Nuova copertura'), findsOneWidget);
        await _tocca(t, find.byKey(const ValueKey('quadro-da-foglio')));
        await t.enterText(find.byKey(const ValueKey('oggetto-quadro')), 'Nuova copertura');
        await _tocca(t, find.byKey(const ValueKey('salva-modulo')));
        final creato = richieste.lastWhere((r) => r.$2 == '/quadri').$3 as Map;
        expect((creato['oggetto'], creato['tipo'], (creato['voci'] as List).length), ('Nuova copertura', 'lavori', 1));
        await _tocca(t, find.byKey(const ValueKey('collega-quadro')));
        await t.enterText(find.widgetWithText(TextField, 'Contratto').last, '26');
        await t.pump(const Duration(milliseconds: 400));
        await t.pumpAndSettle();
        await _tocca(t, find.textContaining('26L01 – ').last);
        await _tocca(t, find.byKey(const ValueKey('salva-modulo')));
        expect(richieste.lastWhere((r) => r.$1 == 'POST').$3, {'contratto_id': 7});
        expect(richieste.last.$2, '/contratti/7/quadro');
        expect(t.takeException(), isNull);
      });

      testWidgets('contratto senza quadro: lo prepara', (t) async {
        final richieste = await _apri(t, const QuadroEconomicoPagina(), larghezza, scelto: _contratto, risposte: {
          'GET /contratti/7/quadro': _quadro(conQuadro: false), 'POST /contratti/7/quadri': {'id': 'q9'}, //
        });
        await _tocca(t, find.byKey(const ValueKey('nuovo-quadro')));
        await _tocca(t, find.byKey(const ValueKey('salva-modulo')));
        expect(richieste.lastWhere((r) => r.$1 == 'POST').$3, {'fase': 'iniziale', 'tipo': 'lavori', 'data': null, 'atto': ''});
        expect(t.takeException(), isNull);
      });
    });
  }

  testWidgets('sola consultazione: niente caricamento', (t) async {
    final richieste = await _apri(t, FatturePagina(scegli: () async => [FileScelto('a.xml', Uint8List(1))]), 1280, consultazione: true);
    await t.tap(find.byKey(const ValueKey('carica-fatture')), warnIfMissed: false);
    await t.pumpAndSettle();
    expect(richieste.any((r) => r.$1 == 'POST'), isFalse);
  });
}
