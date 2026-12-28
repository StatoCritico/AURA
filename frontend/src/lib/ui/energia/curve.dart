import 'package:flutter/material.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'curve_archivio.dart';
import 'curve_grafico.dart';
import 'portali.dart';
import 'scheda_sede.dart' show percorsoEnergia;

/// Energia → Curve di carico (23/12/2026, progettazione/aura_energia_curve.md).
/// - Consulta: punto (POD o impianto), grandezza e periodo; grafico, mesi presenti e mancanti, scarico e importazione;
/// - Accedi: la pagina del portale (e-distribuzione, Portale Consumi) in cui l'utente entra da solo;
/// - Scarica: scarico automatico dei mesi mancanti da e-distribuzione;
/// - Archivio: l'indice di tutti i mesi, con la griglia comune.
class CurvePagina extends StatefulWidget {
  const CurvePagina({super.key, this.scegli, this.scegliArchivio});

  /// Per le prove: file al posto della finestra di scelta.
  final Future<List<FileScelto>> Function()? scegli;
  final Future<FileScelto?> Function()? scegliArchivio;

  @override
  State<CurvePagina> createState() => _CurvePaginaState();
}

class _CurvePaginaState extends State<CurvePagina> with SingleTickerProviderStateMixin {
  late final TabController _sotto; // creato in initState: le schede si costruiscono solo con i dati, il dispose arriva comunque
  late final ApiClient _api = context.read<ApiClient>();
  late final SessionePortali _sessione = SessionePortali(_api, puoUsare: !soloConsultazione(context));
  late final AppLifecycleListener _ciclo;
  Map<String, dynamic>? _dati;
  Object? _errore;
  int _versione = 0;

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: 4, vsync: this, animationDuration: Duration.zero);
    _ciclo = AppLifecycleListener(onStateChange: (s) => _sessione.impostaVisibile(s == AppLifecycleState.resumed));
    _carica();
    _sessione.avvia();
  }

  @override
  void dispose() {
    _ciclo.dispose();
    _sessione.dispose();
    _sotto.dispose();
    super.dispose();
  }

  Future<void> _carica() async {
    try {
      final d = await _api.get('$percorsoEnergia/curve/punti') as Map<String, dynamic>;
      if (mounted) {
        setState(() {
          _dati = d;
          _errore = null;
          _versione++;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  List<Map<String, dynamic>> get _punti => (_dati!['punti'] as List).cast<Map<String, dynamic>>();
  List<Map<String, dynamic>> get _grandezze => (_dati!['grandezze'] as List).cast<Map<String, dynamic>>();

  Future<bool> _archivia(BuildContext context, Map<String, dynamic> file) async {
    final fatto = await showDialog<bool>(
      context: context,
      builder: (_) => PointerInterceptor(
        child: FinestraCurve(api: _api, punti: _punti, grandezze: _grandezze, raccolto: '${file['nome']}'),
      ),
    );
    if (fatto == true) await _carica();
    return fatto == true;
  }

  Future<void> _importa(String? codice, String? grandezza) async {
    final file = await (widget.scegli?.call() ?? scegliFiles(const ['csv']));
    if (file.isEmpty || !mounted) return;
    final fatto = await showDialog<bool>(
      context: context,
      builder: (_) => PointerInterceptor(
        child: FinestraCurve(
            api: _api, punti: _punti, grandezze: _grandezze, file: file, codice: codice, grandezza: grandezza),
      ),
    );
    if (fatto == true) await _carica();
  }

  Future<void> _importaArchivio() async {
    final file = await (widget.scegliArchivio?.call() ?? scegliFile(const ['zip', 'xlsx', 'csv']));
    if (file == null || !mounted) return;
    final fatto = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => PointerInterceptor(child: FinestraArchivioCurve(api: _api, file: file, grandezze: _grandezze)),
    );
    if (fatto == true) await _carica();
  }

  @override
  Widget build(BuildContext context) {
    if (_dati == null) {
      return Center(
        child: _errore == null
            ? const CircularProgressIndicator()
            : Column(mainAxisSize: MainAxisSize.min, children: [
                Text('Curve non disponibili: $_errore'),
                TextButton(onPressed: _carica, child: const Text('Riprova')),
              ]),
      );
    }
    return ChangeNotifierProvider<SessionePortali>.value(
      value: _sessione,
      child: Column(children: [
        BarraSchede(controller: _sotto, schede: const [
          Scheda.testo('Consulta', suggerimento: 'Grafico, mesi presenti e mancanti, scarico e importazione dei file'),
          Scheda.testo('Accedi', suggerimento: 'Entra nel portale di e-distribuzione o nel Portale Consumi'),
          Scheda.testo('Scarica', suggerimento: 'Scarica da e-distribuzione i mesi che mancano'),
          Scheda.testo('Archivio', suggerimento: 'Elenco di tutti i mesi in archivio'),
        ]),
        ListenableBuilder(
          listenable: _sessione,
          builder: (context, _) => BarraPortali(sessione: _sessione, suIntervento: () => _sotto.animateTo(1)),
        ),
        Expanded(
          child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
            ConsultaCurve(
                api: _api, punti: _punti, grandezze: _grandezze, ultimoMese: '${_dati!['ultimo_mese_chiuso']}',
                versione: _versione, importa: _importa, importaArchivio: _importaArchivio),
            AccessoPortali(archivia: _archivia),
            ScaricaPortali(punti: _punti, grandezze: _grandezze, ultimoMese: '${_dati!['ultimo_mese_chiuso']}', suFine: _carica),
            PaginaTabella(
              key: ValueKey('archivio-$_versione'),
              tabella: 'energia_curve',
              filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')],
            ),
          ]),
        ),
      ]),
    );
  }
}

const _periodi = {'giorno': 'Giorno', 'settimana': 'Settimana', 'mese': 'Mese', 'anno': 'Anno'};

/// Primo e ultimo giorno del [periodo] che contiene [g] (la settimana parte dal lunedì).
(DateTime, DateTime) intervallo(String periodo, DateTime g) => switch (periodo) {
      'giorno' => (DateTime(g.year, g.month, g.day), DateTime(g.year, g.month, g.day)),
      'settimana' => (
          DateTime(g.year, g.month, g.day - g.weekday + 1),
          DateTime(g.year, g.month, g.day - g.weekday + 7),
        ),
      'mese' => (DateTime(g.year, g.month), DateTime(g.year, g.month + 1, 0)),
      _ => (DateTime(g.year), DateTime(g.year, 12, 31)),
    };

class ConsultaCurve extends StatefulWidget {
  const ConsultaCurve({
    super.key,
    required this.api,
    required this.punti,
    required this.grandezze,
    required this.ultimoMese,
    required this.versione,
    required this.importa,
    required this.importaArchivio,
  });

  final ApiClient api;
  final List<Map<String, dynamic>> punti;
  final List<Map<String, dynamic>> grandezze;
  final String ultimoMese;

  /// Cambia quando i dati in archivio possono essere cambiati: grafico e copertura si rileggono.
  final int versione;
  final Future<void> Function(String? codice, String? grandezza) importa;
  final Future<void> Function() importaArchivio;

  @override
  State<ConsultaCurve> createState() => _ConsultaCurveState();
}

class _ConsultaCurveState extends State<ConsultaCurve> with AutomaticKeepAliveClientMixin {
  int? _sede;
  String? _tensione;
  bool _tuttiMesi = false; // copertura di tutto l'archivio invece degli ultimi 18 mesi
  String? _codice;
  String _grandezza = 'attiva_prelevata';
  String _periodo = 'mese';
  late DateTime _giorno = DateTime.parse('${widget.ultimoMese}-01');
  Map<String, dynamic>? _serie;
  List<Map<String, dynamic>> _mesi = const [];
  Object? _errore;
  bool _lettura = false;
  int _richiesta = 0;

  @override
  bool get wantKeepAlive => true;

  @override
  void initState() {
    super.initState();
    final conCurve = widget.punti.where((p) => (p['grandezze'] as Map).isNotEmpty).firstOrNull;
    if (conCurve != null) _scegli(conCurve['codice'] as String);
  }

  @override
  void didUpdateWidget(ConsultaCurve v) {
    super.didUpdateWidget(v);
    if (v.versione != widget.versione && _codice != null) _leggi();
  }

  Map? get _archivio => (_punto?['grandezze'] as Map?)?[_grandezza] as Map?;

  Map<String, dynamic>? get _punto => widget.punti.where((p) => p['codice'] == _codice).firstOrNull;

  /// Punto nuovo: la grandezza che ha in archivio e il suo ultimo mese.
  void _scegli(String codice) {
    _codice = codice;
    final p = _punto;
    final g = (p?['grandezze'] as Map?) ?? const {};
    if (p?['tipo'] == 'impianto') {
      _grandezza = 'produzione';
    } else if (!g.containsKey(_grandezza)) {
      _grandezza = g.isEmpty ? 'attiva_prelevata' : g.keys.first as String;
    }
    if (g[_grandezza] case final Map x) _giorno = DateTime.parse('${x['ultimo']}-01');
    _leggi();
  }

  Map<String, String> get _filtri {
    final (dal, al) = intervallo(_periodo, _giorno);
    return {'codice': _codice!, 'grandezza': _grandezza, 'dal': isoData(dal), 'al': isoData(al)};
  }

  Future<void> _leggi() async {
    final n = ++_richiesta;
    setState(() => _lettura = true);
    try {
      final r = await Future.wait([
        widget.api.get('$percorsoEnergia/curve/serie', query: _filtri),
        widget.api.get('$percorsoEnergia/curve/copertura', query: {
          'codice': _codice!,
          'grandezza': _grandezza,
          if (_tuttiMesi)
            if (_archivio?['primo'] case final String primo) 'dal': primo,
        }),
      ]);
      if (!mounted || n != _richiesta) return;
      setState(() {
        _serie = r[0] as Map<String, dynamic>;
        _mesi = ((r[1] as Map)['mesi'] as List).cast<Map<String, dynamic>>();
        _errore = null;
        _lettura = false;
      });
    } catch (e) {
      if (mounted && n == _richiesta) {
        setState(() {
          _errore = e;
          _lettura = false;
        });
      }
    }
  }

  void _sposta(int verso) {
    final g = _giorno;
    _giorno = switch (_periodo) {
      'giorno' => DateTime(g.year, g.month, g.day + verso),
      'settimana' => DateTime(g.year, g.month, g.day + 7 * verso),
      'mese' => DateTime(g.year, g.month + verso),
      _ => DateTime(g.year + verso),
    };
    _leggi();
  }

  String get _titoloPeriodo {
    final (dal, al) = intervallo(_periodo, _giorno);
    return switch (_periodo) {
      'giorno' => DateFormat('EEEE d MMMM yyyy', 'it').format(dal),
      'settimana' => '${DateFormat('d MMM', 'it').format(dal)} – ${DateFormat('d MMM yyyy', 'it').format(al)}',
      'mese' => DateFormat('MMMM yyyy', 'it').format(dal),
      _ => '${dal.year}',
    };
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final tema = Theme.of(context);
    final sedi = <int, String>{for (final p in widget.punti) if (p['sede_id'] != null) p['sede_id'] as int: '${p['sede']}'};
    final tensioni = {for (final p in widget.punti) if (p['tensione'] != null) '${p['tensione']}'};
    final elenco = [
      for (final p in widget.punti)
        if ((_sede == null || p['sede_id'] == _sede) && (_tensione == null || p['tensione'] == _tensione)) p,
    ];
    final impianto = _punto?['tipo'] == 'impianto';
    final s = _serie;
    final unita = '${s?['unita'] ?? 'kWh'}';
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (sedi.isNotEmpty)
          DropdownMenu<int?>(
            width: 280,
            label: const Text('Sede'),
            enableFilter: true,
            initialSelection: _sede,
            dropdownMenuEntries: [
              const DropdownMenuEntry(value: null, label: 'Tutte le sedi'),
              for (final e in sedi.entries) DropdownMenuEntry(value: e.key, label: e.value),
            ],
            onSelected: (v) => setState(() => _sede = v),
          ),
        if (tensioni.length > 1)
          SegmentedButton<String?>(
            key: const ValueKey('tensione-curve'),
            segments: [
              const ButtonSegment(value: null, label: Text('Tutti')),
              for (final t in ['BT', 'MT', 'AT']) if (tensioni.contains(t)) ButtonSegment(value: t, label: Text(t)),
            ],
            selected: {_tensione},
            onSelectionChanged: (v) => setState(() => _tensione = v.first),
          ),
        DropdownMenu<String>(
          key: ValueKey('punto-$_sede-$_tensione-${widget.versione}'),
          width: 320,
          label: const Text('Punto (POD o impianto)'),
          enableFilter: true,
          initialSelection: _codice,
          dropdownMenuEntries: [
            for (final p in elenco)
              DropdownMenuEntry(
                value: p['codice'] as String,
                label: [p['codice'], if ('${p['descrizione'] ?? ''}'.isNotEmpty) p['descrizione']].join(' · '),
              ),
          ],
          onSelected: (v) {
            if (v != null) setState(() => _scegli(v));
          },
        ),
        DropdownMenu<String>(
          key: ValueKey('grandezza-$_codice-$_grandezza'),
          width: 260,
          label: const Text('Grandezza'),
          initialSelection: _grandezza,
          dropdownMenuEntries: [
            for (final g in widget.grandezze)
              if ((g['chiave'] == 'produzione') == impianto)
                DropdownMenuEntry(value: g['chiave'] as String, label: '${g['etichetta']}'),
          ],
          onSelected: (v) {
            if (v == null) return;
            _grandezza = v;
            if (_codice != null) _leggi();
          },
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('importa-curve'),
            onPressed: () => widget.importa(_codice, _grandezza),
            icon: const Icon(Icons.upload_file_outlined),
            label: const Text('Importa CSV'),
          ),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('importa-archivio'),
            onPressed: widget.importaArchivio,
            icon: const Icon(Icons.folder_zip_outlined),
            label: const Text('Importa più punti'),
          ),
        ),
        if (_codice != null)
          AzioneModifica(
            child: PopupMenuButton<String>(
              tooltip: 'Scarica il periodo mostrato',
              onSelected: (f) => salvaFile(widget.api, '$percorsoEnergia/curve/scarica', 'curva',
                  query: {..._filtri, 'formato': f}),
              itemBuilder: (_) => const [
                PopupMenuItem(value: 'xlsx', child: Text('Excel con riepilogo mensile')),
                PopupMenuItem(value: 'csv', child: Text('CSV, un intervallo per riga')),
                PopupMenuItem(value: 'giornaliero', child: Text('CSV, un giorno per riga (come e-distribuzione)')),
              ],
              child: const Padding(
                padding: EdgeInsets.symmetric(horizontal: 8, vertical: 10),
                child: Row(mainAxisSize: MainAxisSize.min, children: [
                  Icon(Icons.download_outlined), SizedBox(width: 6), Text('Scarica'), Icon(Icons.arrow_drop_down),
                ]),
              ),
            ),
          ),
      ]),
      const SizedBox(height: 16),
      if (_codice == null)
        const Text('Nessuna curva in archivio. Scegli un punto, importa i CSV del portale o entra in e-distribuzione dalla scheda '
            'Accedi.')
      else ...[
        Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SegmentedButton<String>(
            segments: [for (final p in _periodi.entries) ButtonSegment(value: p.key, label: Text(p.value))],
            selected: {_periodo},
            onSelectionChanged: (v) {
              _periodo = v.first;
              _leggi();
            },
          ),
          IconButton(onPressed: () => _sposta(-1), tooltip: 'Periodo precedente', icon: const Icon(Icons.chevron_left)),
          TextButton(
            onPressed: () async {
              final d = await scegliData(context, _giorno);
              if (d != null && mounted) {
                _giorno = d;
                _leggi();
              }
            },
            child: Text(_titoloPeriodo),
          ),
          IconButton(onPressed: () => _sposta(1), tooltip: 'Periodo successivo', icon: const Icon(Icons.chevron_right)),
          if (_lettura) const SizedBox(width: 18, height: 18, child: CircularProgressIndicator(strokeWidth: 2)),
        ]),
        if (_errore != null) Text('$_errore', style: TextStyle(color: tema.colorScheme.error)),
        if (s != null) ...[
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Text(
              'Totale ${numeroIt(s['totale'] as num)} $unita'
              '${s['presenti'] == s['attesi'] ? '' : ' · mancano ${numeroIt((s['attesi'] as num) - (s['presenti'] as num))} intervalli su ${numeroIt(s['attesi'] as num)}'}'
              ' · valori per ${const {'quarto': 'quarto d\'ora', 'ora': 'ora', 'giorno': 'giorno'}[s['passo']]}'
              '${(s['orarie'] as List? ?? const []).isEmpty ? '' : ' (misure orarie)'}',
              style: tema.textTheme.titleSmall,
            ),
          ),
          SizedBox(
            height: 320,
            child: s['presenti'] == 0
                ? const Center(child: Text('Nessuna misura in archivio in questo periodo'))
                : GraficoCurva(
                    punti: [for (final p in s['punti'] as List) PuntoCurva.da(p as List)], passo: '${s['passo']}', unita: unita),
          ),
        ],
        const SizedBox(height: 16),
        Wrap(spacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text(_tuttiMesi ? 'Tutti i mesi in archivio' : 'Ultimi 18 mesi chiusi', style: tema.textTheme.titleSmall),
          if (_archivio != null)
            TextButton(
              key: const ValueKey('tutti-mesi'),
              onPressed: () {
                _tuttiMesi = !_tuttiMesi;
                _leggi();
              },
              child: Text(_tuttiMesi ? 'Solo gli ultimi 18' : 'Tutti, dal ${_archivio!['primo']}'),
            ),
        ]),
        _copertura(tema, unita),
      ],
    ]);
  }

  Widget _copertura(ThemeData tema, String unita) {
    const stati = {
      'completo': (Icons.check_circle_outline, 'Completo'),
      'incompleto': (Icons.warning_amber, 'Incompleto'),
      'mancante': (Icons.remove_circle_outline, 'Mancante'),
    };
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      ScaricaTabella.mappe(titolo: 'Curve in archivio $_codice', elenco: [..._mesi.reversed], colonne: {
        'Mese': 'mese', 'Stato': 'stato', 'Intervalli': 'presenti', 'Intervalli attesi': 'attesi', 'Totale $unita': 'totale', 'F1': 'f1', 'F2': 'f2',
        'F3': 'f3', 'Punta': 'potenza', 'Fonte': 'fonte',
      }),
      SingleChildScrollView(
      scrollDirection: Axis.horizontal,
      child: TabellaLettura(DataTable(
        key: const ValueKey('copertura-curve'),
        headingRowHeight: 36,
        dataRowMinHeight: 28,
        dataRowMaxHeight: 32,
        showCheckboxColumn: false,
        columns: [
          for (final (c, n) in [('Mese', false), ('Stato', false), ('Intervalli', true), ('Totale $unita', true), ('F1', true),
              ('F2', true), ('F3', true), ('Punta ${unita == 'kWh' ? 'kW' : 'kvar'}', true), ('Fonte', false)])
            DataColumn(label: Text(c), numeric: n),
        ],
        rows: [
          for (final m in _mesi.reversed)
            DataRow(
              onSelectChanged: (_) {
                _periodo = 'mese';
                _giorno = DateTime.parse('${m['mese']}-01');
                _leggi();
              },
              cells: [
                DataCell(Text('${m['mese']}')),
                DataCell(Row(mainAxisSize: MainAxisSize.min, children: [
                  Icon(stati[m['stato']]!.$1, size: 16,
                      color: m['stato'] == 'completo' ? tema.colorScheme.primary : tema.colorScheme.error),
                  const SizedBox(width: 6),
                  Text(stati[m['stato']]!.$2),
                ])),
                DataCell(Text(m['attesi'] == null ? '–' : '${numeroIt(m['presenti'] as num)} / ${numeroIt(m['attesi'] as num)}')),
                for (final k in ['totale', 'f1', 'f2', 'f3']) DataCell(Text(numeroIt(m[k] as num?))),
                DataCell(Text(m['potenza'] == null ? '–' : numeroIt(m['potenza'] as num))),
                DataCell(Text(const {'ento': 'Ento', 'elyx': 'Elyx', 'e_distribuzione': 'e-distribuzione',
                        'acquirente_unico': 'Portale Consumi', 'file': 'file'}[
                        m['fonte']] ?? '–')),
              ],
            ),
        ],
      )),
      ),
    ]);
  }
}

/// Importazione dei CSV scelti dal computer ([file]: anteprima, poi conferma) o di un file scaricato dall'utente nella
/// pagina del portale ([raccolto]). Il CSV di e-distribuzione non contiene il POD: lo sceglie l'utente.
class FinestraCurve extends StatefulWidget {
  const FinestraCurve({super.key, required this.api, required this.punti, required this.grandezze, this.file = const [],
      this.codice, this.grandezza, this.raccolto});

  final ApiClient api;
  final List<Map<String, dynamic>> punti, grandezze;
  final List<FileScelto> file;
  final String? codice, grandezza, raccolto;

  @override
  State<FinestraCurve> createState() => _FinestraCurveState();
}

class _FinestraCurveState extends State<FinestraCurve> {
  late final _codice = TextEditingController(text: widget.codice ?? '');
  late String _grandezza = widget.grandezza ?? 'attiva_prelevata';
  Map<String, dynamic>? _esito;
  String? _errore;
  bool _lavoro = false;

  @override
  void dispose() {
    _codice.dispose();
    super.dispose();
  }

  Future<void> _invia({bool conferma = false}) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final Map<String, dynamic> r;
      if (widget.raccolto != null) {
        r = await widget.api.post('$percorsoEnergia/portali/raccolti',
            {'file': widget.raccolto, 'codice': _codice.text.trim(), 'grandezza': _grandezza}) as Map<String, dynamic>;
        r['applicata'] = true;
      } else {
        r = await widget.api.postMultipartFiles('$percorsoEnergia/curve/importa',
            campi: {'codice': _codice.text.trim(), 'grandezza': _grandezza, 'conferma': conferma ? '1' : '0'},
            campoFile: 'files',
            files: [for (final f in widget.file) (f.name, f.bytes)]) as Map<String, dynamic>;
      }
      if (mounted) setState(() => _esito = r);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  void _cambiato() => setState(() => _esito = null); // l'anteprima vale solo per il punto e la grandezza controllati

  @override
  Widget build(BuildContext context) {
    final e = _esito;
    final applicata = e?['applicata'] == true;
    final file = ((e?['file'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final mesi = ((e?['mesi'] as List?) ?? const []).cast<Map<String, dynamic>>();
    return AlertDialog(
      title: Text(applicata ? 'Curve archiviate' : widget.raccolto != null ? 'Archivia il file scaricato' : 'Importa ${widget.file.length} file CSV'),
      content: SizedBox(
        width: 640,
        child: SingleChildScrollView(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
            if (_lavoro) const LinearProgressIndicator(),
            const Text('Nel file non è scritto il POD: controlla che punto e grandezza siano quelli giusti. Valgono i CSV di '
                'e-distribuzione e gli elenchi «data e ora di inizio;valore», ogni 15 minuti oppure ogni ora.'),
            const SizedBox(height: 12),
            Row(children: [
              Expanded(
                child: TextField(
                  key: const ValueKey('codice-curva'),
                  controller: _codice,
                  enabled: !applicata,
                  decoration: InputDecoration(
                    labelText: 'POD o codice dell\'impianto',
                    helperText: widget.punti.where((p) => p['codice'] == _codice.text.trim()).map((p) =>
                        [p['descrizione'], p['sede']].where((x) => '${x ?? ''}'.isNotEmpty).join(' · ')).firstOrNull,
                  ),
                  onChanged: (_) => _cambiato(),
                ),
              ),
              const SizedBox(width: 12),
              DropdownButton<String>(
                value: _grandezza,
                items: [for (final g in widget.grandezze) DropdownMenuItem(value: g['chiave'] as String, child: Text('${g['etichetta']}'))],
                onChanged: applicata
                    ? null
                    : (v) {
                        _grandezza = v!;
                        _cambiato();
                      },
              ),
            ]),
            if (_errore != null)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
              ),
            const SizedBox(height: 12),
            for (final f in file)
              if (f['errore'] != null || (f['avvisi'] as List).isNotEmpty)
                Text('${f['file']}: ${f['errore'] ?? (f['avvisi'] as List).join('; ')}'),
            for (final m in mesi)
              Text('${m['mese']}: ${m['esito']}, ${numeroIt(m['presenti'] as num)} intervalli su ${numeroIt(m['attesi'] as num)}, '
                  'totale ${numeroIt(m['totale'] as num)}'
                  '${m['rettificati'] == 0 ? '' : ' – ${m['rettificati']} valori già in archivio sostituiti'}'
                  '${'${m['avviso'] ?? ''}'.isEmpty ? '' : ' (${m['avviso']})'}'),
          ]),
        ),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context, applicata), child: Text(applicata ? 'Chiudi' : 'Annulla')),
        if (!applicata && widget.raccolto == null && e == null)
          FilledButton(
            key: const ValueKey('anteprima-curve'),
            onPressed: _lavoro || _codice.text.trim().isEmpty ? null : _invia,
            child: const Text('Controlla'),
          ),
        if (!applicata && (widget.raccolto != null || e != null))
          FilledButton(
            key: const ValueKey('conferma-curve'),
            onPressed: _lavoro || _codice.text.trim().isEmpty || (e != null && mesi.isEmpty) ? null : () => _invia(conferma: true),
            child: const Text('Archivia'),
          ),
      ],
    );
  }
}
