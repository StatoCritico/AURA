// «Scarica» delle tabelle (regola dell'utente del 23/12/2026) e la regola che si difende da sola: una tabella o un
// elenco nuovo in lib/ senza ScaricaTabella fa fallire l'ultimo gruppo di test. Vedi CONTRIBUTING.md.
import 'dart:convert';
import 'dart:io';

import 'package:atti_pa/api/api_client.dart';
import 'package:atti_pa/ui/comune/tabella_scheda.dart';
import 'package:atti_pa/ui/permessi.dart';
import 'package:atti_pa/ui/scarica_tabella.dart';
import 'package:atti_pa/util/markdown_testo.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:provider/provider.dart';

/// Tabelle ed elenchi senza «Scarica», con il motivo. Si aggiunge una riga solo se non è una tabella di dati (modulo da
/// compilare, scelta di una voce, anteprima di un file importato, navigazione) o se è una pagina pubblica senza accesso.
const eccezioni = {
  'ui/atti/relazione_domande.dart': 'scelta di un contratto o di una sede e modulo delle domande',
  'ui/finestra_calendario.dart': 'modulo: aree, periodo e promemoria del file di calendario',
  'ui/procedimento/esecuzione/esecuzione.dart': 'le sottoschede: ScaricaTabella sta in ognuna',
  'ui/anteprima_importazione.dart': 'anteprima di un foglio da importare: le differenze da confermare',
  'ui/comune/filtro_excel.dart': 'l\'elenco dei valori di una colonna da spuntare, nel filtro automatico',
  'ui/comune/tabella_lettura.dart': 'il contenitore delle tabelle di lettura: ScaricaTabella sta nella pagina che lo usa',
  'ui/contabilita/computo_regola.dart': 'condizioni di una regola da compilare (le regole si scaricano da computo_ifc.dart)',
  'ui/contabilita/bozza_proposte.dart': 'proposte da spuntare (il computo si scarica nella sua finestra)',
  'ui/contabilita/certificati_finestra.dart': 'modulo: i dati e le verifiche di un certificato',
  'ui/contabilita/collegamento_mappatura.dart': 'modulo: abbinamento delle operazioni del gestionale contabile',
  'ui/contabilita/computo_pdf_voce.dart': 'modulo: una voce letta dal PDF da correggere (le voci si scaricano nella finestra del PDF)',
  'ui/contabilita/fatture_quote.dart': 'modulo: i contratti di una fattura',
  'ui/contabilita/fatture_scheda.dart': 'scheda di una fattura (il riepilogo si scarica in Excel, l\'elenco in Fatture)',
  'ui/contabilita/liquidazione_esamina.dart': 'esito dell\'ultimo prelievo (le fatture si scaricano nell\'elenco)',
  'ui/contabilita/liquidazione_scheda.dart': 'scheda di una fattura (l\'elenco si scarica in Liquidazione)',
  'ui/contabilita/liquidazione_trasmetti.dart': 'modulo: le e-mail che stanno per partire',
  'ui/contabilita/prezzari_importa.dart': 'anteprima di un prezzario da importare',
  'ui/admin/destinatari_email.dart': 'modulo: si spuntano i destinatari (gli utenti si scaricano in Utenti)',
  'ui/anticorruzione/importa_procedimenti.dart': 'anteprima di un file o di una pagina importata, da spuntare',
  'ui/bozze/bozza_editor_page.dart': 'modulo dell\'atto: domande, campi e riferimenti da compilare',
  'ui/bozze/scelta_riferimenti.dart': 'scelta dei riferimenti (l\'elenco si scarica in Libreria normativa)',
  'ui/comuni.dart': 'componenti comuni (schede e controlli di un modulo)',
  'ui/affitti/documenti.dart': 'scelta del modello del documento da creare (l\'elenco si scarica in Modelli e checklist)',
  // 31/12/2026: accesso agli atti e subappalti
  'ui/atti/accesso_oscuramento.dart': 'scelta dei file del fascicolo e conferma dei dati da oscurare, uno per uno',
  'ui/contratti/subappalti_documenti.dart': 'documenti da spuntare di un subappalto (l\'elenco si scarica in Subappalti → Documenti)',
  'ui/atti/tabelle_estrazione_finestre.dart': 'moduli: scelta dei documenti e domande (la tabella si scarica nella sua pagina)',
  'ui/procedure/richiesta_macro.dart': 'modulo: la scelta chiesta da una procedura guidata e i file da caricare',
  'ui/procedimento/certificato.dart': 'modulo: i dati del certificato',
  'ui/procedimento/esecuzione/varianti_modulo.dart': 'modulo: i dati di una modifica del contratto (l\'elenco si scarica in Varianti)',
  'ui/procedimento/procedimento_api.dart': 'il testo di un messaggio',
  'ui/procedimento/procedimento_page.dart': 'scelta del contratto (l\'elenco si scarica in Contratti)',
  'ui/procedimento/protocollo.dart': 'esito della ricerca di un solo protocollo',
  'ui/bozze/nuovo_atto.dart': 'scelta del modello (l\'elenco si scarica in Modelli e checklist)',
  'ui/configurazione/condizione.dart': 'modulo: le condizioni di un capoverso',
  'ui/configurazione/editor_checklist_page.dart': 'modulo: la checklist in modifica (l\'elenco si scarica in Modelli e checklist)',
  'ui/configurazione/editor_comune.dart': 'modulo: parti degli editor',
  'ui/configurazione/editor_modello_page.dart': 'modulo: il modello in modifica',
  'ui/configurazione/testo_dati.dart': 'scelta di un dato da inserire nel testo',
  'ui/contratti/ccnl_scelta.dart': 'scelta del CCNL di un affidamento',
  'ui/contratti/cpv_scelta.dart': 'scelta del codice CPV di un affidamento',
  'ui/contratti/tipi_ruolo_importa.dart': 'anteprima di un\'importazione, da spuntare',
  'ui/energia/collegamenti.dart': 'anteprima della sincronizzazione, da spuntare',
  'ui/energia/collegamenti_letture.dart': 'anteprima di una lettura e ordine delle fonti',
  'ui/energia/conferma_disegno.dart': 'scelta dell\'impianto da associare al disegno',
  'ui/energia/moduli_adesione.dart': 'modulo: si spuntano i contatori (l\'elenco si scarica in Contatori)',
  'ui/bim/archivio.dart': 'scelta di un file dell\'archivio',
  'ui/bim/classi_openbim.dart': 'dizionari pubblici (IFC, bSDD) da consultare un ramo alla volta',
  'ui/bim/codici_formati.dart': 'configurazione: formati dei codici, regole e nomi dei piani',
  'ui/bim/comuni_bim.dart': 'scelta di una voce',
  'ui/bim/configurazione.dart': 'impostazioni e versioni del servizio',
  'ui/bim/giornale_pagina.dart': 'modulo: una pagina del giornale (l\'elenco si scarica in Giornale dei lavori)',
  'ui/bim/modulo_correzione.dart': 'modulo: quali elementi e quali dati mettere nell\'Excel da correggere',
  'ui/bim/modulo_verifiche.dart': 'modulo: i dati di una verifica nuova',
  'ui/bim/persona.dart': 'scelta di una persona',
  'ui/bim/segnalazione_corredo.dart': 'scheda di una segnalazione: documenti e storico (l\'elenco si scarica in Segnalazioni)',
  'ui/bim/bacheca.dart': 'le stesse segnalazioni dell\'elenco, che si scaricano da lì',
  'ui/bim/visualizzatore.dart': 'scelta dei modelli da aprire (l\'elenco si scarica in Modelli)',
  'ui/comune/suggerimenti.dart': 'voci proposte mentre si scrive',
  'ui/home_shell.dart': 'menu',
  'ui/prevenzione_incendi/documento_blocchi.dart': 'anteprima del documento di strategia (si scarica in Word)',
  'ui/prevenzione_incendi/documento_testi.dart': 'scelta del capitolo da scrivere',
  'ui/performance/importa_obiettivi.dart': 'anteprima degli obiettivi letti dal documento, da correggere e importare',
  'ui/pubblico/mappatura_pubblica.dart': 'pagina pubblica senza accesso: nessun permesso «Usa»',
  'ui/pubblico/procedimenti_pubblici.dart': 'pagina pubblica senza accesso: nessun permesso «Usa»',
  'ui/trasparenza/forms/schema_form.dart': 'modulo: le schede di trasparenza si esportano in JSON, XML e CSV dal risultato',
  'ui/trasparenza/widgets/importa_procedimenti.dart': 'scelta dei procedimenti da importare',
  'ui/trasparenza/widgets/precompila_da_fonte.dart': 'anteprima dei dati letti da un documento',
  'ui/trasparenza/widgets/selettore_schema.dart': 'scelta dello schema',
  'ui/trasparenza_area_page.dart': 'menu',
};

/// Tabelle che sono moduli, dentro file che hanno anche tabelle vere: (file, quante, motivo).
const tabelleModulo = {
  'ui/contratti/rup.dart': (1, 'finestra «Unisci RUP»: si sceglie quale valore tenere'),
};

final _tabella = RegExp(r'\b(Paginated)?DataTable(\.builder)?\(|(?<![\w.])Table\(|\bTrinaGrid\(');
final _elenco = RegExp(r'ListView\.(builder|separated)\(|SliverList|ReorderableListView'
    r'|\bfor \((final|var) [^\n]*\)\s*(if \([^\n]*\)\s*\n\s*)?(\.\.\.\[\s*)?'
    r'(Card|ListTile|CheckboxListTile|ExpansionTile|RigaVoce|DataRow|_[A-Z]\w+|_(riga|voce|elemento|scheda|pagina|tema|proposta)\w*)\(');
final _scarica = RegExp(r'ScaricaTabella(\.\w+)?\(|scaricaUtenti\(|scaricaObiettivi\(|\bTabellaScheda\(|\bGrigliaPatrimonio\(');

void main() {
  tearDown(PermessoScheda.azzera);

  late List<http.Request> richieste;
  Widget app(Widget figlio) => Provider<ApiClient>.value(
        value: ApiClient('', client: MockClient((r) async {
          richieste.add(r);
          return http.Response('file', 200);
        })),
        child: MaterialApp(home: Scaffold(body: Center(child: figlio))),
      );
  setUp(() => richieste = []);

  Future<void> scegli(WidgetTester tester, String formato) async {
    await tester.tap(find.byTooltip('Scarica la tabella'));
    await tester.pumpAndSettle();
    await tester.tap(find.text(formato));
    await tester.pumpAndSettle();
  }

  testWidgets('manda voce, intestazioni e tutte le righe, nei tre formati', (tester) async {
    await tester.pumpWidget(app(PermessoScheda(
      soloConsultazione: false,
      voce: 'atti.fasi',
      child: ScaricaTabella(
        titolo: 'Prova',
        intestazioni: const ['A', 'B', 'C'],
        righe: () async => [
          [1, 'x', DateTime(2026, 12, 23)],
          [null, true, ['p', null, 'q']],
        ],
      ),
    )));
    expect(find.text('Scarica'), findsOneWidget);
    for (final (_, testo) in formatiTabella) {
      await scegli(tester, testo);
    }
    expect([for (final r in richieste) jsonDecode(r.body)['formato']], ['xlsx', 'ods', 'csv']);
    expect(richieste.first.url.path, '/api/v1/tabelle/scarica');
    final corpo = jsonDecode(richieste.first.body) as Map<String, dynamic>;
    expect([corpo['voce'], corpo['titolo'], corpo['intestazioni']], ['atti.fasi', 'Prova', ['A', 'B', 'C']]);
    expect(corpo['righe'], [
      [1, 'x', '2026-12-23T00:00:00.000'],
      [null, true, 'p, q'],
    ]);
  });

  testWidgets('con «Mostra» resta visibile ma disattivato', (tester) async {
    await tester.pumpWidget(app(PermessoScheda(
      soloConsultazione: true,
      child: ScaricaTabella(titolo: 'Prova', intestazioni: const ['A'], righe: () => const [[1]]),
    )));
    expect(find.byTooltip(suggerimentoSoloConsultazione), findsOneWidget);
    await tester.tap(find.text('Scarica'), warnIfMissed: false);
    await tester.pumpAndSettle();
    expect(find.text('CSV'), findsNothing);
    expect(richieste, isEmpty);
  });

  testWidgets('in una finestra vale la voce della scheda da cui si è aperta', (tester) async {
    await tester.pumpWidget(app(PermessoScheda(
      soloConsultazione: false,
      voce: 'contratti.operatori',
      child: Builder(
        builder: (context) => TextButton(
          onPressed: () => showDialog<void>(
            context: context,
            builder: (_) => AlertDialog(
              content: ScaricaTabella.mappe(titolo: 'T', elenco: const [{'a': 1}], colonne: {'A': 'a', 'B': (r) => r['a'] + 1}),
            ),
          ),
          child: const Text('apri'),
        ),
      ),
    )));
    await tester.tap(find.text('apri'));
    await tester.pumpAndSettle();
    await scegli(tester, 'CSV');
    final corpo = jsonDecode(richieste.single.body) as Map<String, dynamic>;
    expect([corpo['voce'], corpo['righe']], ['contratti.operatori', [[1, 2]]]);
  });

  testWidgets('esportazione del server: filtri e formato nella richiesta', (tester) async {
    await tester.pumpWidget(app(ScaricaTabella.server(titolo: 'T', percorso: '/api/v1/x', query: () => {'q': 'a'})));
    await scegli(tester, 'LibreOffice / OpenOffice (.ods)');
    expect(richieste.single.url.queryParameters, {'q': 'a', 'formato': 'ods'});
  });

  testWidgets('TabellaScheda: numeri, date e testi come a video', (tester) async {
    await tester.binding.setSurfaceSize(const Size(1400, 800));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(app(TabellaScheda(
      titolo: 'Prova',
      colonne: [
        const ColonnaTabella('importo', 'Importo', tipo: TipoColonna.importo),
        const ColonnaTabella('data', 'Data', tipo: TipoColonna.data),
        const ColonnaTabella('stato', 'Stato', tipo: TipoColonna.scelta, scelte: [('a', 'Aperto')]),
        ColonnaTabella('id', 'Nome', testo: (r) => 'n. ${r['id']}'),
      ],
      righe: const [{'id': 7, 'importo': '1234.50', 'data': '2026-01-02', 'stato': 'a'}],
    )));
    await scegli(tester, 'CSV');
    expect(jsonDecode(richieste.single.body)['righe'], [[1234.5, '2026-01-02', 'Aperto', 'n. 7']]);
  });

  test('tabelle di una risposta in markdown', () {
    expect(tabelleMarkdown('testo\n\n| A | B |\n|---|---|\n| 1 | **2** |\n\naltro | non tabella'), [
      [['A', 'B'], ['1', '2']],
    ]);
  });

  group('regola: ogni tabella si scarica', () {
    final sorgenti = {
      for (final f in Directory('lib').listSync(recursive: true).whereType<File>())
        if (f.path.endsWith('.dart')) f.path.replaceAll(r'\', '/').substring(4): f.readAsStringSync(),
    };

    test('nessuna tabella o elenco senza ScaricaTabella (o senza un motivo scritto)', () {
      final senza = [
        for (final MapEntry(key: file, value: testo) in sorgenti.entries)
          if (!eccezioni.containsKey(file))
            if (_tabella.allMatches(testo).length - (tabelleModulo[file]?.$1 ?? 0) > _scarica.allMatches(testo).length ||
                (_elenco.hasMatch(testo) && !_scarica.hasMatch(testo)))
              file,
      ];
      expect(senza, isEmpty,
          reason: 'Aggiungi ScaricaTabella (ui/scarica_tabella.dart) a ogni tabella di questi file; se non sono tabelle di dati, '
              'scrivi il motivo in «eccezioni» (test/scarica_tabella_test.dart)');
    });

    test('le eccezioni servono ancora', () {
      for (final file in eccezioni.keys) {
        final testo = sorgenti[file];
        expect(testo, isNotNull, reason: '$file non c\'è più');
        expect(_tabella.hasMatch(testo!) || _elenco.hasMatch(testo), isTrue, reason: '$file non ha più elenchi: togli l\'eccezione');
      }
    });
  });
}
