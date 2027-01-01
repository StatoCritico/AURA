import 'dart:async';

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comune/tabella_lettura.dart' show TabellaLettura;
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'comuni_bim.dart';
import 'modulo_correzione.dart';
import 'sedi.dart';
import 'stato_bim.dart';

/// BIM → Modelli → Correzioni (api/src/routers/bim_correzioni.py): i dati di un modello IFC corretti in Excel. Ogni riga è un giro:
/// Excel da compilare, anteprima di che cosa cambia, versione nuova del modello.
class CorrezioniBim extends StatefulWidget {
  const CorrezioniBim({super.key});

  @override
  State<CorrezioniBim> createState() => _CorrezioniBimState();
}

bool _lavora(Riga c) => const {'in_coda', 'in_corso'}.contains(c['stato']);

/// A che punto è, in parole, con colore e icona.
(String, Color, IconData) statoCorrezione(BuildContext context, Riga c) {
  final tema = Theme.of(context).colorScheme;
  if (c['stato'] == 'errore') return (c['fase'] == 'lettura' ? 'Lettura non riuscita' : 'Versione non creata', tema.error, Icons.error_outline);
  return switch (c['fase']) {
    'lettura' => ('AURA legge i dati', tema.primary, Icons.sync),
    'da_compilare' => ('Excel da compilare', tema.primary, Icons.edit_note),
    'anteprima' => ('Da confermare', tema.primary, Icons.fact_check_outlined),
    'scrittura' => ('Versione in preparazione', tema.primary, Icons.sync),
    'fatta' => ('Creata la versione ${c['numero_nuovo'] ?? ''}', Colors.green.shade800, Icons.check),
    final altro => (testoDi(altro), tema.onSurfaceVariant, Icons.help_outline),
  };
}

/// Una colonna di `richiesta.colonne` com'è scritta nell'Excel.
String nomeColonna(Object? c) {
  final m = oggettoDi(c);
  final a = testoDi(m['attributo']);
  return a.isEmpty ? '${m['pset']}.${m['nome']}' : (attributiIfc[a] ?? a);
}

class _CorrezioniBimState extends State<CorrezioniBim> {
  String? _sede;
  List<Riga>? _righe;
  Object? _errore;
  Timer? _timer;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede) {
      _sede = sede;
      _righe = null;
      _carica();
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _carica() async {
    _timer?.cancel();
    final sede = _sede;
    if (sede == null) return;
    try {
      final r = elencoDi(await apiDi(context).get('$percorsoBim/correzioni', query: {'sede_id': sede}));
      if (!mounted || sede != _sede) return;
      setState(() {
        _righe = r;
        _errore = null;
      });
      if (r.any(_lavora)) _timer = Timer(const Duration(seconds: 5), _carica);
    } catch (e) {
      if (mounted && sede == _sede) setState(() => _errore = e);
    }
  }

  Future<void> _nuova() async {
    final stato = context.read<StatoBim>();
    try {
      final modelli = await ApiBim(apiDi(context)).modelli(stato.sedeId!);
      if (!mounted) return;
      final pronti = [for (final m in modelli) if (versioniDi(m).where((v) => v['stato'] != 'errore').firstOrNull case final v? when v['stato'] == 'pronto') aperto(m, v)];
      if (pronti.isEmpty) return mostraMessaggio(context, 'Nessun modello pronto per questa sede: caricane uno dalla scheda Modelli.');
      await correggiModello(context, pronti);
      if (mounted) _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Riga c) async {
    if (!await conferma(context, 'Eliminare «${c['titolo']}»?',
        c['fase'] == 'fatta' ? 'La versione ${c['numero_nuovo'] ?? ''} del modello resta.' : 'L\'Excel già scaricato non si potrà più ricaricare. Il modello non cambia.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('$percorsoBim/correzioni/${c['id']}');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    if (stato.sede == null) return const ServeLaSede(perche: 'I dati si correggono sui modelli di una sede.');
    final righe = _righe;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('correzione-nuova'),
              onPressed: _nuova,
              icon: const Icon(Icons.edit_note),
              label: const Text('Correggi i dati di un modello'),
            ),
          ),
          IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
          ScaricaTabella.mappe(titolo: 'Correzioni BIM', compatto: true, elenco: righe ?? const [], colonne: {
            'Correzione': 'titolo',
            'Modello': 'modello',
            'Versione': 'numero',
            'Elementi': 'elementi',
            'Colonne': (c) => [for (final x in vociDi(oggettoDi(c['richiesta'])['colonne'])) nomeColonna(x)].join(', '),
            'Stato': (c) => statoCorrezione(context, Map<String, dynamic>.from(c)).$1,
            'Valori cambiati': (c) => oggettoDi(c['esito'])['valori'],
            'Versione nuova': 'numero_nuovo',
            'Creata da': 'creato_da',
            'Creata il': (c) => dataOra(c['creato_il']),
          }),
        ]),
      ),
      Expanded(
        child: _errore != null
            ? RiquadroAvviso(
                icona: Icons.error_outline,
                errore: true,
                titolo: 'Elenco delle correzioni non disponibile',
                righe: ['$_errore'],
                azioni: [TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova'))],
              )
            : righe == null
                ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
                : righe.isEmpty
                    ? const RiquadroAvviso(
                        icona: Icons.edit_note,
                        titolo: 'Nessuna correzione su questa sede',
                        righe: [
                          'Nomi, codici e proprietà degli elementi di un modello si correggono in Excel: AURA prepara il foglio, tu lo compili e lo ricarichi, '
                              'guardi che cosa cambia e confermi.',
                          'Nasce una versione nuova del modello. Quella di partenza non si tocca.',
                        ],
                      )
                    : ListView(padding: const EdgeInsets.fromLTRB(12, 4, 12, 12), children: [for (final c in righe) _scheda(c)]),
      ),
    ]);
  }

  Widget _scheda(Riga c) {
    final (testo, colore, icona) = statoCorrezione(context, c);
    final tema = Theme.of(context);
    return Card(
      key: ValueKey('correzione-${c['id']}'),
      margin: const EdgeInsets.only(bottom: 10),
      child: ListTile(
        title: Text(testoDi(c['titolo'])),
        subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          const SizedBox(height: 4),
          Wrap(spacing: 6, runSpacing: 4, children: [
            EtichettaStato(testo, colore: colore, icona: icona),
            if (c['superata'] == true) EtichettaStato('Il modello ha già una versione più nuova', colore: tema.colorScheme.error),
          ]),
          const SizedBox(height: 4),
          Text('${testoDi(c['modello'])}, versione ${c['numero']} · ${conta(c['elementi'], 'elemento', 'elementi')} · ${testoDi(c['creato_da'])}, ${dataOra(c['creato_il'])}'),
          if (c['stato'] != 'pronto' && testoDi(c['errore']).isNotEmpty)
            Text(testoDi(c['errore']), style: c['stato'] == 'errore' ? TextStyle(color: tema.colorScheme.error) : null),
        ]),
        trailing: AzioneModifica(
          child: IconButton(tooltip: 'Elimina la correzione', icon: const IconaElimina(size: 20), onPressed: () => _elimina(c)),
        ),
        onTap: () async {
          await apriCorrezione(context, '${c['id']}');
          if (mounted) _carica();
        },
      ),
    );
  }
}

/// Chiede che cosa correggere di uno dei [modelli] e apre il giro appena creato. [ricerca]: gli elementi trovati in Esplora.
Future<void> correggiModello(BuildContext context, List<ModelloAperto> modelli, {Riga? ricerca}) async {
  final nuova = await chiediCorrezione(context, modelli, ricerca: ricerca);
  if (nuova != null && context.mounted) await apriCorrezione(context, '${nuova['id']}');
}

/// Gli elementi con il codice mancante o errato di una versione: chiede solo quali problemi.
Future<void> correggiCodici(BuildContext context, String versione) async {
  final nuova = await chiediCorrezioneCodici(context, versione);
  if (nuova != null && context.mounted) await apriCorrezione(context, '${nuova['id']}');
}

/// La finestra di un giro di correzione: si può chiudere e riaprire da Modelli → Correzioni.
Future<void> apriCorrezione(BuildContext context, String id) {
  final stato = context.read<StatoBim>();
  // la correzione è di Modelli, anche quando si arriva dai codici o da Esplora
  final sola = !vedeScheda(context, 'bim', 'Modelli') || solaLetturaScheda(context, 'bim', 'Modelli');
  return showDialog<void>(
    context: context,
    builder: (_) => PointerInterceptor(
      child: ChangeNotifierProvider<StatoBim>.value(
        value: stato,
        child: PermessoScheda(voce: 'bim.modelli', soloConsultazione: sola, child: FinestraCorrezione(id: id)),
      ),
    ),
  );
}

class FinestraCorrezione extends StatefulWidget {
  const FinestraCorrezione({super.key, required this.id, this.scegli = scegliFile});

  final String id;

  /// Per le prove: il file ricaricato.
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  /// Ogni quanto si rilegge mentre AURA lavora.
  static const ogni = Duration(seconds: 3);
  static const perPagina = 100;

  @override
  State<FinestraCorrezione> createState() => _FinestraCorrezioneState();
}

class _FinestraCorrezioneState extends State<FinestraCorrezione> {
  Riga? _c;
  Object? _errore;
  String? _avviso;
  Timer? _timer;
  bool _inCorso = false;
  bool _svuota = false;
  final _nota = TextEditingController();

  String _esito = 'cambia';
  int _pagina = 1;
  Riga? _righe;

  String get _indirizzo => '$percorsoBim/correzioni/${widget.id}';

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _timer?.cancel();
    _nota.dispose();
    super.dispose();
  }

  Future<void> _carica() async {
    _timer?.cancel();
    try {
      final c = oggettoDi(await apiDi(context).get(_indirizzo));
      if (mounted) _prendi(c);
    } catch (e) {
      if (!mounted) return;
      if (_c == null) {
        setState(() => _errore = e);
      } else {
        _timer = Timer(FinestraCorrezione.ogni * 2, _carica);
      }
    }
  }

  void _prendi(Riga c) {
    final prima = _c?['revisione'];
    setState(() {
      _c = c;
      _errore = null;
    });
    if (_lavora(c)) _timer = Timer(FinestraCorrezione.ogni, _carica);
    if (c['riepilogo'] != null && (prima != c['revisione'] || _righe == null)) {
      final r = oggettoDi(c['riepilogo']);
      // si comincia da ciò che c'è
      _esito = r['cambiano'] == 0 ? (r['errori'] == 0 && r['svuotate'] != 0 ? 'svuota' : r['errori'] != 0 ? 'errore' : 'cambia') : 'cambia';
      _pagina = 1;
      _leggiRighe();
    }
  }

  Future<void> _leggiRighe() async {
    final (esito, pagina) = (_esito, _pagina);
    try {
      final r = oggettoDi(await apiDi(context).get('$_indirizzo/righe', query: {'esito': esito, 'pagina': '$pagina', 'per_pagina': '${FinestraCorrezione.perPagina}'}));
      if (mounted && esito == _esito && pagina == _pagina) setState(() => _righe = r);
    } catch (e) {
      if (mounted) setState(() => _avviso = '$e');
    }
  }

  Future<void> _fai(Future<Object?> Function(ApiClient api) azione) async {
    setState(() {
      _inCorso = true;
      _avviso = null;
    });
    try {
      final c = oggettoDi(await azione(apiDi(context)));
      if (mounted) _prendi(c);
    } catch (e) {
      if (mounted) {
        setState(() => _avviso = '$e');
        if (e is ApiException && e.status == 409) _carica(); // qualcun altro è andato avanti: si mostra com'è adesso
      }
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  Future<void> _ricarica() async {
    final f = await widget.scegli(const ['xlsx', 'ods']);
    if (f == null || !mounted) return;
    await _fai((api) => api.postMultipart('$_indirizzo/excel', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name));
  }

  Future<void> _conferma() => _fai((api) => api.post('$_indirizzo/conferma', {'revisione': _c!['revisione'], 'svuota': _svuota, 'nota': _nota.text.trim()}));

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final telefono = MediaQuery.sizeOf(context).width < 600;
    final c = _c;
    final corpo = Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
        child: Row(children: [
          Expanded(child: Text(c == null ? 'Correzione dei dati' : testoDi(c['titolo']), style: tema.textTheme.titleLarge, maxLines: 2, overflow: TextOverflow.ellipsis)),
          IconButton(tooltip: 'Chiudi', icon: const Icon(Icons.close), onPressed: () => Navigator.pop(context)),
        ]),
      ),
      const Divider(height: 1),
      Flexible(
        fit: telefono ? FlexFit.tight : FlexFit.loose,
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: c == null
              ? Center(
                  child: _errore == null
                      ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
                      : Column(children: [Text('$_errore'), TextButton(onPressed: _carica, child: const Text('Riprova'))]),
                )
              : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: _contenuto(tema, c)),
        ),
      ),
      const Divider(height: 1),
      Padding(
        padding: const EdgeInsets.all(12),
        child: Align(alignment: Alignment.centerRight, child: TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))),
      ),
    ]);
    if (telefono) return Dialog.fullscreen(child: SafeArea(child: corpo));
    return Dialog(child: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 980), child: corpo));
  }

  Widget _riquadro(String testo, {bool errore = false, IconData? icona}) {
    final colori = Theme.of(context).colorScheme;
    return Container(
      margin: const EdgeInsets.only(bottom: 12),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(color: errore ? colori.errorContainer : colori.surfaceContainerHigh, borderRadius: BorderRadius.circular(8)),
      child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(icona ?? (errore ? Icons.error_outline : Icons.info_outline), size: 20, color: errore ? colori.onErrorContainer : null),
        const SizedBox(width: 8),
        Expanded(child: Semantics(liveRegion: true, child: Text(testo, style: errore ? TextStyle(color: colori.onErrorContainer) : null))),
      ]),
    );
  }

  Widget _attesa(String testo) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 24),
        child: Column(children: [
          const CircularProgressIndicator(semanticsLabel: 'Lavoro in corso'),
          const SizedBox(height: 16),
          Text(testo, textAlign: TextAlign.center),
          if (testoDi(_c!['errore']).isNotEmpty) Padding(padding: const EdgeInsets.only(top: 8), child: Text(testoDi(_c!['errore']), textAlign: TextAlign.center)),
          const SizedBox(height: 8),
          const Text('Puoi chiudere: la ritrovi in Modelli → Correzioni.', textAlign: TextAlign.center),
        ]),
      );

  List<Widget> _contenuto(ThemeData tema, Riga c) {
    final fase = c['fase'], errore = c['stato'] == 'errore';
    final lettura = oggettoDi(oggettoDi(c['esito'])['lettura']);
    return [
      Text('${testoDi(c['modello'])}, versione ${c['numero']} · ${conta(c['elementi'], 'elemento', 'elementi')}', style: tema.textTheme.titleSmall),
      const SizedBox(height: 12),
      if (_avviso != null) _riquadro(_avviso!, errore: true),
      if (c['superata'] == true && fase != 'fatta')
        _riquadro('Il modello ha già una versione più nuova: questa correzione non si può più applicare. Cominciane un\'altra da quella.', errore: true),
      if (errore) ...[
        _riquadro(testoDi(c['errore']), errore: true),
        if (c['superata'] != true)
          Align(
            alignment: Alignment.centerLeft,
            child: AzioneModifica(
              child: OutlinedButton.icon(
                key: const ValueKey('correzione-riprova'),
                onPressed: _inCorso ? null : () => _fai((api) => api.post('$_indirizzo/riprova')),
                icon: const Icon(Icons.refresh),
                label: const Text('Riprova'),
              ),
            ),
          ),
        const SizedBox(height: 12),
      ],
      if (fase == 'lettura' && !errore) _attesa('AURA legge dal modello i valori di adesso. Con un modello grande servono alcuni minuti.'),
      if (fase == 'scrittura' && !errore) _attesa('AURA scrive il modello corretto, lo converte e controlla che sia cambiato solo ciò che hai chiesto.'),
      if (fase == 'fatta') ..._fatta(c),
      if (fase != 'lettura' && fase != 'fatta' && (fase != 'scrittura' || errore)) ...[
        for (final (chiave, testo) in const [
          ('ripetuti', 'elementi hanno un GUID ripetuto nel modello: non si possono correggere.'),
          ('mancanti', 'elementi non si sono trovati nel file IFC: non si possono correggere.'),
        ])
          if (lettura[chiave] case final num n when n > 0) _riquadro('$n $testo'),
        _passo(tema, 1, 'Scarica l\'Excel e compilalo', [
          const Text('Correggi le celle bianche e lascia com\'è la colonna GUID. Le celle grigie non si modificano. Per una proprietà nuova aggiungi una colonna '
              'con l\'intestazione «Gruppo.Proprietà».'),
          const SizedBox(height: 8),
          AzioneModifica(
            child: OutlinedButton.icon(
              key: const ValueKey('correzione-scarica'),
              onPressed: () => salvaFile(apiDi(context), '$_indirizzo/excel', 'correzioni_v${c['numero']}.xlsx'),
              icon: const Icon(Icons.download_outlined),
              label: const Text('Scarica l\'Excel'),
            ),
          ),
        ]),
        _passo(tema, 2, 'Ricaricalo e guarda che cosa cambia', [
          const Text('Il modello non cambia ancora.'),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            AzioneModifica(
              child: FilledButton.tonalIcon(
                key: const ValueKey('correzione-ricarica'),
                onPressed: _inCorso ? null : _ricarica,
                icon: const Icon(Icons.upload_file),
                label: Text(_inCorso ? 'Attendi…' : c['riepilogo'] == null ? 'Ricarica l\'Excel compilato' : 'Ricarica un altro file'),
              ),
            ),
            if (testoDi(c['nome_file']).isNotEmpty) Text(testoDi(c['nome_file'])),
          ]),
          if (c['riepilogo'] != null) ..._anteprima(tema, oggettoDi(c['riepilogo'])),
        ]),
        if (c['riepilogo'] != null) _passo(tema, 3, 'Crea la versione nuova', _ultimo(tema, oggettoDi(c['riepilogo']))),
      ],
    ];
  }

  Widget _passo(ThemeData tema, int n, String titolo, List<Widget> figli) => Padding(
        padding: const EdgeInsets.only(bottom: 20),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('$n. $titolo', style: tema.textTheme.titleMedium),
          const SizedBox(height: 6),
          for (final f in figli) f is Text || f is AzioneModifica ? Align(alignment: Alignment.centerLeft, child: f) : f,
        ]),
      );

  List<Widget> _anteprima(ThemeData tema, Riga r) {
    final righe = elencoDi(_righe, 'righe');
    final totale = (_righe?['totale'] as num?)?.toInt() ?? 0;
    final pagine = (totale / FinestraCorrezione.perPagina).ceil();
    final sconosciuti = (r['sconosciuti'] as num?) ?? 0;
    return [
      const SizedBox(height: 12),
      if (sconosciuti > 0)
        _riquadro('${sconosciuti == 1 ? 'Una riga ha' : '$sconosciuti righe hanno'} un GUID che non è fra gli elementi scelti, e non si usa: ${vociDi(r['esempi_sconosciuti']).take(5).join(', ')}', errore: true),
      for (final a in vociDi(r['avvisi'])) _riquadro('$a'),
      for (final n in elencoDi(r['nuove'])) _riquadro('Proprietà nuova «${n['campo']}», di tipo ${n['tipo']}.'),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        for (final (chiave, testo, quanti) in [
          ('cambia', 'Cambiano', r['cambiano']),
          ('svuota', 'Celle svuotate', r['svuotate']),
          ('errore', 'Non si applicano', r['errori']),
        ])
          ChoiceChip(
            key: ValueKey('correzione-esito-$chiave'),
            label: Text('$testo: ${quanti ?? 0}'),
            selected: _esito == chiave,
            onSelected: (_) {
              setState(() {
                _esito = chiave;
                _pagina = 1;
                _righe = null;
              });
              _leggiRighe();
            },
          ),
        ScaricaTabella.server(
          titolo: 'Anteprima delle correzioni',
          percorso: '$_indirizzo/righe/esporta',
          query: () => {'esito': _esito},
          compatto: true,
          attivo: totale > 0,
        ),
      ]),
      const SizedBox(height: 8),
      if (_righe == null)
        const LinearProgressIndicator(semanticsLabel: 'Caricamento in corso')
      else if (righe.isEmpty)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 8),
          child: Text(switch (_esito) {
            'cambia' => 'Nessun valore è diverso da quello del modello.',
            'svuota' => 'Nessuna cella svuotata.',
            _ => 'Nessun problema.',
          }),
        )
      else
        SizedBox(
          height: 320,
          child: TabellaLettura(DataTable(
            columnSpacing: 20,
            columns: [for (final t in ['Elemento', 'Piano', 'Dato', 'Prima', if (_esito != 'svuota') 'Dopo', 'Nota']) DataColumn(label: Text(t))],
            rows: [
              for (final x in righe)
                DataRow(cells: [
                  DataCell(Text([testoDi(x['classe']), testoDi(x['elemento'])].where((t) => t.isNotEmpty).join(' · '))),
                  DataCell(Text(testoDi(x['piano']))),
                  DataCell(Text(testoDi(x['campo']))),
                  DataCell(Text(_valore(x['prima']))),
                  if (_esito != 'svuota') DataCell(Text(_valore(x['dopo']), style: const TextStyle(fontWeight: FontWeight.w600))),
                  DataCell(Text(testoDi(x['motivo']), style: _esito == 'errore' ? TextStyle(color: tema.colorScheme.error) : null)),
                ]),
            ],
          )),
        ),
      if (pagine > 1)
        Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
          TextButton(onPressed: _pagina <= 1 ? null : () => _vai(_pagina - 1), child: const Text('Precedente')),
          Text('Pagina $_pagina di $pagine'),
          TextButton(onPressed: _pagina >= pagine ? null : () => _vai(_pagina + 1), child: const Text('Successiva')),
        ]),
    ];
  }

  void _vai(int pagina) {
    setState(() => _pagina = pagina);
    _leggiRighe();
  }

  static String _valore(Object? v) => switch (v) {
        null => '(vuoto)',
        true => 'sì',
        false => 'no',
        final num n => '$n'.replaceAll('.', ','),
        _ => '$v',
      };

  List<Widget> _ultimo(ThemeData tema, Riga r) {
    final cambiano = (r['cambiano'] as num?)?.toInt() ?? 0, svuotate = (r['svuotate'] as num?)?.toInt() ?? 0, errori = (r['errori'] as num?)?.toInt() ?? 0;
    final totale = cambiano + (_svuota ? svuotate : 0);
    return [
      const Text('AURA scrive un file IFC nuovo e lo aggiunge come versione del modello. Quella di partenza resta com\'è. '
          'Se il controllo finale trova differenze che non hai chiesto, la versione non si crea.'),
      if (errori > 0)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(errori == 1 ? 'Una cella non si applica: resta il valore di adesso.' : '$errori celle non si applicano: restano i valori di adesso.',
              style: TextStyle(color: tema.colorScheme.error)),
        ),
      if (svuotate > 0)
        SwitchListTile(
          key: const ValueKey('correzione-svuota'),
          contentPadding: EdgeInsets.zero,
          title: Text(svuotate == 1 ? 'Cancella il valore della cella svuotata' : 'Cancella i valori delle $svuotate celle svuotate'),
          subtitle: Text(_svuota ? 'Nel modello nuovo questi dati saranno vuoti.' : 'Ora restano com\'erano nel modello.'),
          value: _svuota,
          onChanged: soloConsultazione(context) ? null : (v) => setState(() => _svuota = v),
        ),
      const SizedBox(height: 8),
      TextField(
        key: const ValueKey('correzione-nota'),
        controller: _nota,
        maxLength: 5000,
        minLines: 1,
        maxLines: 3,
        decoration: const InputDecoration(labelText: 'Nota della versione (facoltativa)', helperText: 'Che cosa cambia AURA lo scrive da sé.', isDense: true, counterText: ''),
      ),
      const SizedBox(height: 12),
      AzioneModifica(
        child: FilledButton.icon(
          key: const ValueKey('correzione-conferma'),
          onPressed: _inCorso || totale == 0 || _c!['superata'] == true ? null : _conferma,
          icon: const Icon(Icons.check),
          label: Text(totale == 0 ? 'Niente da scrivere' : 'Crea la versione con ${totale == 1 ? '1 valore' : '$totale valori'}'),
        ),
      ),
    ];
  }

  List<Widget> _fatta(Riga c) {
    final esito = oggettoDi(c['esito']);
    return [
      _riquadro(
        'Creata la versione ${c['numero_nuovo'] ?? ''}: ${esito['valori'] == 1 ? '1 valore corretto' : '${esito['valori']} valori corretti'}. '
        'Il confronto con la versione ${c['numero']} non ha trovato altre differenze.',
        icona: Icons.check_circle_outline,
      ),
      for (final a in vociDi(esito['avvisi'])) _riquadro('$a'),
      const Text('La trovi in Modelli e in Cronologia. Da approvare come le altre versioni.'),
      const SizedBox(height: 12),
      Align(
        alignment: Alignment.centerLeft,
        child: OutlinedButton.icon(
          key: const ValueKey('correzione-apri'),
          onPressed: () {
            final stato = context.read<StatoBim>();
            Navigator.pop(context);
            stato.apri([
              ModelloAperto(
                versione: '${c['versione_nuova_id']}',
                modello: '${c['modello_id']}',
                titolo: testoDi(c['modello']),
                numero: (c['numero_nuovo'] as num?)?.toInt(),
              ),
            ]);
            stato.vaiA?.call('Visualizzatore');
          },
          icon: const Icon(Icons.threed_rotation, size: 18),
          label: const Text('Apri nel visualizzatore'),
        ),
      ),
    ];
  }
}
