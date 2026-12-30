import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'documento_blocchi.dart';
import 'documento_testi.dart';

const percorsoStrategia = '/api/v1/prevenzione-incendi/strategia';

/// Tabella della strategia → scheda di Prev. incendi che la modifica (come TABELLE in common/prevenzione_incendi/strategia.py).
const _schedaDellaTabella = {
  'pi_strutture': 'Adeguamento',
  'pi_stime': 'Programma e risorse',
  'pi_finanziamenti': 'Programma e risorse',
  'pi_spese_sgsa': 'Programma e risorse',
  'pi_sgsa': 'SGSA',
  'pi_addetti': 'SGSA',
  'pi_formazione': 'SGSA',
  'pi_scadenze_legge': 'Riferimenti',
  'pi_riferimenti': 'Riferimenti',
  'pi_gruppo': 'Riferimenti',
};

/// Scheda «Documento di strategia»: Edizioni, Testi, Controlli, Anteprima e Word. L'edizione scelta vale per tutte.
class DocumentoStrategia extends StatefulWidget {
  const DocumentoStrategia({super.key});

  @override
  State<DocumentoStrategia> createState() => _DocumentoStrategiaState();
}

class _DocumentoStrategiaState extends State<DocumentoStrategia>
    with SingleTickerProviderStateMixin, AutomaticKeepAliveClientMixin {
  static const _schede = [
    Scheda.testo('Edizioni', suggerimento: 'Una per anno: nuova, firma, riapertura'),
    Scheda.testo('Testi', suggerimento: 'I capitoli dell\'edizione'),
    Scheda.testo('Controlli', suggerimento: 'Che cosa sistemare prima della firma'),
    Scheda.testo('Anteprima', suggerimento: 'Il documento con i dati di adesso e il file Word'),
  ];

  late final TabController _sotto;
  final _testi = GlobalKey<TestiEdizioneState>();
  List<Map<String, dynamic>>? _edizioni;
  Object? _errore;
  int? _scelta;
  int? _testoDaAprire;
  int _giro = 0; // cambia quando controlli e anteprima vanno riletti

  /// I testi con modifiche non salvate restano aperti anche cambiando scheda.
  @override
  bool get wantKeepAlive => true;

  ApiClient get _api => context.read<ApiClient>();
  Map<String, dynamic>? get _edizione => _edizioni?.where((e) => e['id'] == _scelta).firstOrNull;

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: _schede.length, vsync: this, animationDuration: Duration.zero);
    _carica();
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  /// Firma e riapre solo il responsabile tecnico antincendio in carica.
  bool _rta = false;

  Widget _soloRta(Widget pulsante) => _rta ? pulsante : const SizedBox.shrink();

  Future<void> _carica({int? scegli}) async {
    try {
      final r = await _api.get('$percorsoStrategia/edizioni') as Map<String, dynamic>;
      if (!mounted) return;
      setState(() {
        _edizioni = (r['edizioni'] as List).cast<Map<String, dynamic>>();
        _rta = r['puo_firmare'] == true;
        _errore = null;
        _scelta = scegli ?? _scelta;
        if (_edizione == null) _scelta = _edizioni!.firstOrNull?['id'] as int?;
        _giro++;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  /// Prima di lasciare un testo modificato: salva, non salvare o annulla.
  Future<bool> _lasciaTesti() async => await _testi.currentState?.lascia() ?? true;

  Future<void> _scegli(int? id) async {
    if (id == null || id == _scelta || !await _lasciaTesti() || !mounted) return;
    setState(() {
      _scelta = id;
      _testoDaAprire = null;
    });
  }

  Future<void> _nuova([Map<String, dynamic>? da]) async {
    final e = await showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => _FinestraNuova(api: _api, edizioni: _edizioni ?? const [], da: da),
    );
    if (e == null || !mounted) return;
    await _carica(scegli: e['id'] as int);
  }

  Future<void> _firma(Map<String, dynamic> e) async {
    if (!await _lasciaTesti() || !mounted) return;
    final fatto = await showDialog<bool>(context: context, builder: (_) => _FinestraFirma(api: _api, edizione: e));
    if (fatto == true) await _carica();
  }

  Future<void> _riapri(Map<String, dynamic> e) async {
    final si = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text('Riaprire l\'edizione ${e['anno']}?'),
        content: const Text('Torna in bozza: anteprima e Word seguiranno i dati di adesso e la copia salvata alla firma si perde.'),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Riapri')),
        ],
      ),
    );
    if (si != true) return;
    try {
      await _api.post('$percorsoStrategia/edizioni/${e['id']}/riapri');
      await _carica();
    } catch (errore) {
      if (mounted) mostraErrore(context, errore);
    }
  }

  /// La tabella da correggere in una finestra: la scheda della riga [id], o le righe filtrate.
  Future<void> _apriTabella(String tabella, {int? id, Map<String, String> filtri = const {}}) async {
    final navigatore = NavigatorePatrimonio();
    if (id != null) navigatore.vai(tabella, id: id);
    final scheda = _schedaDellaTabella[tabella] ?? 'Documento di strategia';
    await showDialog<void>(
      context: context,
      builder: (c) => Dialog(
        insetPadding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(children: [
            const SizedBox(width: 16),
            Expanded(child: Text(scheda, style: Theme.of(c).textTheme.titleMedium)),
            IconButton(tooltip: 'Chiudi', icon: const Icon(Icons.close), onPressed: () => Navigator.pop(c)),
          ]),
          Expanded(
            child: ScaffoldMessenger(
              child: Scaffold(
                body: ChangeNotifierProvider<NavigatorePatrimonio>.value(
                  value: navigatore,
                  child: PermessoScheda.di(context, 'prevenzione_incendi', scheda,
                      child: PaginaTabella(tabella: tabella, filtriFissi: filtri)),
                ),
              ),
            ),
          ),
        ]),
      ),
    );
    navigatore.dispose();
    if (mounted) await _carica();
  }

  Future<void> _correggi(Map<String, dynamic> c) async {
    if (c['tabella'] == 'pi_testi') {
      if (!await _lasciaTesti() || !mounted) return;
      setState(() => _testoDaAprire = c['id'] as int?);
      _testi.currentState?.apri(_testoDaAprire);
      _sotto.animateTo(1);
      return;
    }
    await _apriTabella('${c['tabella']}', id: c['id'] as int?);
  }

  Future<void> _capitoli() async {
    if (!await _lasciaTesti() || !mounted) return;
    await _apriTabella('pi_testi', filtri: {'edizione_id': '$_scelta'});
    await _testi.currentState?.carica();
  }

  Widget _barra(List<Widget> centro, {bool scegliEdizione = true}) => BarraSecondaria(
        schede: _schede,
        controller: _sotto,
        centro: [
          if (scegliEdizione && (_edizioni?.isNotEmpty ?? false))
            DropdownButton<int>(
              key: const Key('edizione'),
              value: _scelta,
              items: [
                for (final e in _edizioni!) DropdownMenuItem(value: e['id'] as int, child: Text(nomeEdizione(e))),
              ],
              onChanged: _scegli,
            ),
          ...centro,
        ],
      );

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final e = _edizione;
    Widget corpo(Widget Function(Map<String, dynamic> e) pagina) {
      if (_errore != null) {
        return Center(
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            Text('Edizioni non disponibili: $_errore', textAlign: TextAlign.center),
            TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
          ]),
        );
      }
      if (_edizioni == null) return const Center(child: CircularProgressIndicator());
      if (e == null) return const Center(child: Text('Nessuna edizione: creane una in Edizioni.'));
      return pagina(e);
    }

    Widget pagina(List<Widget> centro, Widget contenuto, {bool scegliEdizione = true}) =>
        Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _barra(centro, scegliEdizione: scegliEdizione),
          const Divider(height: 1),
          Expanded(child: contenuto),
        ]);

    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      pagina(
        [
          AzioneModifica(
            child: FilledButton.tonalIcon(
              onPressed: _edizioni == null ? null : () => _nuova(),
              icon: const Icon(Icons.add),
              label: const Text('Nuova edizione'),
            ),
          ),
        ],
        corpo((_) => _elenco()),
        scegliEdizione: false,
      ),
      TenutaAperta(
        child: pagina(
          [
            if (e != null && !_firmata(e))
              AzioneModifica(
                child: OutlinedButton.icon(
                  onPressed: _capitoli,
                  icon: const Icon(Icons.list),
                  label: const Text('Aggiungi o togli capitoli'),
                ),
              ),
          ],
          corpo((e) => TestiEdizione(
                key: _testi,
                edizioneId: e['id'] as int,
                firmata: _firmata(e),
                aperto: _testoDaAprire,
                suSalvato: () => setState(() => _giro++),
              )),
        ),
      ),
      pagina(const [], corpo((e) => _Controlli(
            key: ValueKey('controlli-$_scelta-$_giro'),
            api: _api,
            edizione: e,
            suCorreggi: _correggi,
          ))),
      pagina(
        [
          if (e != null)
            AzioneModifica(
              child: FilledButton.tonalIcon(
                onPressed: () => salvaFile(_api, '$percorsoStrategia/edizioni/${e['id']}/word', 'documento_strategia_${e['anno']}.docx'),
                icon: const Icon(Icons.description_outlined),
                label: const Text('Scarica Word'),
              ),
            ),
        ],
        corpo((e) => _Anteprima(key: ValueKey('anteprima-$_scelta-$_giro'), api: _api, edizione: e)),
      ),
    ]);
  }

  static bool _firmata(Map<String, dynamic> e) => e['stato'] == 'Firmata';

  Widget _elenco() => ListView(padding: const EdgeInsets.all(12), children: [
        Align(
          alignment: Alignment.centerRight,
          child: ScaricaTabella.mappe(titolo: 'Edizioni della strategia antincendio', elenco: _edizioni!, colonne: {
            'Edizione': (e) => nomeEdizione(e.cast<String, dynamic>()), 'Codice': 'codice', 'Stato': 'stato',
            'Data della revisione': 'data_revisione', 'Firmata il': 'data_firma',
          }),
        ),
        if (!_rta)
          const Padding(
            padding: EdgeInsets.fromLTRB(4, 0, 4, 8),
            child: Text('Firma e riapre le edizioni solo il responsabile tecnico antincendio (RTA). '
                'L\'amministratore indica il suo utente in Riferimenti → Gruppo di lavoro.'),
          ),
        for (final e in _edizioni!)
          Card(
            key: ValueKey('edizione-${e['id']}'),
            color: e['id'] == _scelta ? Theme.of(context).colorScheme.secondaryContainer : null,
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                InkWell(
                  onTap: () => _scegli(e['id'] as int),
                  child: Row(children: [
                    Icon(_firmata(e) ? Icons.verified_outlined : Icons.edit_note, size: 28),
                    const SizedBox(width: 12),
                    Expanded(
                      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                        Text(nomeEdizione(e), style: Theme.of(context).textTheme.titleMedium),
                        Text([
                          if (e['codice'] != null) '${e['codice']}',
                          if (e['data_revisione'] != null) 'revisione del ${formatData(e['data_revisione'])}',
                          if (e['data_firma'] != null) 'firmata il ${formatData(e['data_firma'])}',
                          if (_firmata(e) && e['congelata'] != true) 'senza copia dei dati: usa «Firma» per salvarla',
                        ].join(' · ')),
                      ]),
                    ),
                  ]),
                ),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 6, children: [
                  if (!_firmata(e) || e['congelata'] != true)
                    _soloRta(AzioneModifica(child: FilledButton(onPressed: () => _firma(e), child: const Text('Firma')))),
                  if (_firmata(e))
                    _soloRta(AzioneModifica(child: OutlinedButton(onPressed: () => _riapri(e), child: const Text('Riapri')))),
                  AzioneModifica(
                      child: OutlinedButton(onPressed: () => _nuova(e), child: const Text('Nuova da questa'))),
                  TextButton(
                    onPressed: () => _apriTabella('pi_edizioni', id: e['id'] as int),
                    child: const Text('Codice, revisione e responsabile'),
                  ),
                ]),
              ]),
            ),
          ),
      ]);
}

String nomeEdizione(Map<String, dynamic> e) =>
    '${e['anno']}${'${e['revisione'] ?? ''}'.isEmpty ? '' : ' rev. ${e['revisione']}'} – ${e['stato']}';

/// Tiene in vita il contenuto di una sottoscheda quando se ne apre un'altra.
class TenutaAperta extends StatefulWidget {
  const TenutaAperta({super.key, required this.child});

  final Widget child;

  @override
  State<TenutaAperta> createState() => _TenutaApertaState();
}

class _TenutaApertaState extends State<TenutaAperta> with AutomaticKeepAliveClientMixin {
  @override
  bool get wantKeepAlive => true;

  @override
  Widget build(BuildContext context) {
    super.build(context);
    return widget.child;
  }
}

class _FinestraNuova extends StatefulWidget {
  const _FinestraNuova({required this.api, required this.edizioni, this.da});

  final ApiClient api;
  final List<Map<String, dynamic>> edizioni;
  final Map<String, dynamic>? da;

  @override
  State<_FinestraNuova> createState() => _FinestraNuovaState();
}

class _FinestraNuovaState extends State<_FinestraNuova> {
  late final TextEditingController _anno;
  int? _da;
  bool _invio = false;

  @override
  void initState() {
    super.initState();
    final base = widget.da ?? widget.edizioni.firstOrNull;
    _da = base?['id'] as int?;
    _anno = TextEditingController(text: '${base == null ? DateTime.now().year : (base['anno'] as int) + 1}');
  }

  @override
  void dispose() {
    _anno.dispose();
    super.dispose();
  }

  Future<void> _crea() async {
    final anno = int.tryParse(_anno.text.trim());
    if (anno == null || anno < 2000 || anno > 2100) return mostraErrore(context, 'Scrivi un anno valido');
    setState(() => _invio = true);
    try {
      final e = await widget.api.post('$percorsoStrategia/edizioni', {'anno': anno, 'da': _da});
      if (mounted) Navigator.pop(context, e as Map<String, dynamic>);
    } catch (e) {
      if (!mounted) return;
      setState(() => _invio = false);
      mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Nuova edizione'),
        content: SizedBox(
          width: 420,
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(
              controller: _anno,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'Anno'),
            ),
            const SizedBox(height: 12),
            DropdownButtonFormField<int?>(
              initialValue: _da,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Testi di partenza'),
              items: [
                const DropdownMenuItem(value: null, child: Text('Capitoli predefiniti')),
                for (final e in widget.edizioni)
                  DropdownMenuItem(value: e['id'] as int, child: Text('Edizione ${nomeEdizione(e)}')),
              ],
              onChanged: (v) => _da = v,
            ),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _invio ? null : _crea, child: const Text('Crea')),
        ],
      );
}

/// Firma: la data e, se i controlli trovano errori, la conferma.
class _FinestraFirma extends StatefulWidget {
  const _FinestraFirma({required this.api, required this.edizione});

  final ApiClient api;
  final Map<String, dynamic> edizione;

  @override
  State<_FinestraFirma> createState() => _FinestraFirmaState();
}

class _FinestraFirmaState extends State<_FinestraFirma> {
  DateTime _data = DateTime.now();
  int? _errori;
  Object? _guasto;
  bool _conferma = false;
  bool _invio = false;

  @override
  void initState() {
    super.initState();
    widget.api.get('$percorsoStrategia/edizioni/${widget.edizione['id']}/controlli').then((r) {
      if (mounted) setState(() => _errori = (r as Map<String, dynamic>)['errori'] as int);
    }, onError: (Object e) {
      if (mounted) setState(() => _guasto = e);
    });
  }

  String get _iso => _data.toIso8601String().substring(0, 10);

  Future<void> _firma() async {
    setState(() => _invio = true);
    try {
      await widget.api.post('$percorsoStrategia/edizioni/${widget.edizione['id']}/firma',
          {'data': _iso, 'nonostante_errori': _conferma});
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _invio = false);
      mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final errori = _errori;
    return AlertDialog(
      title: Text('Firma dell\'edizione ${widget.edizione['anno']}'),
      content: SizedBox(
        width: 440,
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          const Text('AURA salva il documento com\'è adesso: le modifiche successive ai dati non lo cambiano. '
              'La firma digitale si mette sul file scaricato.'),
          const SizedBox(height: 12),
          OutlinedButton.icon(
            onPressed: () async {
              final d = await showDatePicker(
                  context: context, initialDate: _data, firstDate: DateTime(2000), lastDate: DateTime.now());
              if (d != null && mounted) setState(() => _data = d);
            },
            icon: const Icon(Icons.event_outlined),
            label: Text('Data della firma: ${formatData(_iso)}'),
          ),
          const SizedBox(height: 12),
          if (_guasto != null)
            Text('Controlli non disponibili: $_guasto', style: TextStyle(color: Theme.of(context).colorScheme.error))
          else if (errori == null)
            const LinearProgressIndicator()
          else if (errori > 0)
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              value: _conferma,
              onChanged: (v) => setState(() => _conferma = v ?? false),
              title: Text('Firma lo stesso: ${errori == 1 ? 'c\'è un errore' : 'ci sono $errori errori'} in Controlli'),
            )
          else
            const Text('I controlli non trovano errori.'),
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(
          onPressed: _invio || errori == null || (errori > 0 && !_conferma) ? null : _firma,
          child: const Text('Firma'),
        ),
      ],
    );
  }
}

/// Dati di una sottoscheda letti all'apertura, con l'errore e «Riprova».
class _Letti extends StatefulWidget {
  const _Letti({required this.leggi, required this.mostra});

  final Future<dynamic> Function() leggi;
  final Widget Function(Map<String, dynamic> dati) mostra;

  @override
  State<_Letti> createState() => _LettiState();
}

class _LettiState extends State<_Letti> {
  late Future<dynamic> _dati;

  @override
  void initState() {
    super.initState();
    _dati = widget.leggi();
  }

  @override
  Widget build(BuildContext context) => FutureBuilder<dynamic>(
        future: _dati,
        builder: (context, s) {
          if (s.connectionState != ConnectionState.done) return const Center(child: CircularProgressIndicator());
          if (s.hasError) {
            return Center(
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                Text('Dati non disponibili: ${s.error}', textAlign: TextAlign.center),
                TextButton.icon(
                  onPressed: () => setState(() {
                    _dati = widget.leggi();
                  }),
                  icon: const Icon(Icons.refresh),
                  label: const Text('Riprova'),
                ),
              ]),
            );
          }
          return widget.mostra(s.data! as Map<String, dynamic>);
        },
      );
}

class _Controlli extends StatelessWidget {
  const _Controlli({super.key, required this.api, required this.edizione, required this.suCorreggi});

  final ApiClient api;
  final Map<String, dynamic> edizione;
  final Future<void> Function(Map<String, dynamic> controllo) suCorreggi;

  @override
  Widget build(BuildContext context) {
    if (edizione['congelata'] == true) {
      return const Center(child: Text('Edizione firmata: non c\'è altro da controllare.', textAlign: TextAlign.center));
    }
    final tema = Theme.of(context);
    return _Letti(
      leggi: () => api.get('$percorsoStrategia/edizioni/${edizione['id']}/controlli'),
      mostra: (dati) {
        final controlli = (dati['controlli'] as List).cast<Map<String, dynamic>>();
        final errori = dati['errori'] as int;
        final avvisi = controlli.length - errori;
        if (controlli.isEmpty) return const Center(child: Text('Nessun problema trovato.'));
        return ListView.separated(
          padding: const EdgeInsets.all(12),
          itemCount: controlli.length + 1,
          separatorBuilder: (_, _) => const Divider(height: 1),
          itemBuilder: (context, i) {
            if (i == 0) {
              return Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Row(children: [
                  Expanded(
                    child: Text('${errori == 1 ? '1 errore' : '$errori errori'} da correggere, '
                        '${avvisi == 1 ? '1 avviso' : '$avvisi avvisi'} da guardare', style: tema.textTheme.titleSmall),
                  ),
                  ScaricaTabella.mappe(titolo: 'Controlli della strategia antincendio', elenco: controlli, colonne: const {
                    'Gravità': 'gravita', 'Messaggio': 'messaggio',
                  }),
                ]),
              );
            }
            final c = controlli[i - 1];
            final errore = c['gravita'] == 'errore';
            return Padding(
              padding: const EdgeInsets.symmetric(vertical: 6),
              child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Tooltip(
                  message: errore ? 'Errore' : 'Avviso',
                  child: Icon(errore ? Icons.error_outline : Icons.warning_amber_outlined,
                      size: 20, color: errore ? tema.colorScheme.error : Colors.orange.shade800),
                ),
                const SizedBox(width: 10),
                Expanded(
                  child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                    Text('${c['messaggio']}'),
                    TextButton(onPressed: () => suCorreggi(c), child: const Text('Vai a correggere')),
                  ]),
                ),
              ]),
            );
          },
        );
      },
    );
  }
}

class _Anteprima extends StatelessWidget {
  const _Anteprima({super.key, required this.api, required this.edizione});

  final ApiClient api;
  final Map<String, dynamic> edizione;

  @override
  Widget build(BuildContext context) => _Letti(
        leggi: () => api.get('$percorsoStrategia/edizioni/${edizione['id']}/anteprima'),
        // le sedi in costruzione escluse si dicono sopra il foglio, mai dentro
        mostra: (dati) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          AvvisoCostruzione(dati['in_costruzione'], margine: const EdgeInsets.fromLTRB(16, 8, 16, 4)),
          Expanded(
            child: BlocchiDocumento(
              intestazione: dati['intestazione'] as Map<String, dynamic>,
              blocchi: (dati['blocchi'] as List).cast<Map<String, dynamic>>(),
            ),
          ),
        ]),
      );
}
