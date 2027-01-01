import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'bozza_planimetria.dart';
import 'bozza_proposte.dart';
import 'computi_controlli.dart';
import 'comune.dart';
import 'computo_confronto.dart';
import 'computo_ifc.dart';
import 'computo_piante.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';
import 'prezzari_ricerca.dart';

const baseBozze = '$baseContabilita/bozze';

/// Finestra per un computo nuovo: titolo, oggetto e l'unico prezzario che userà. Restituisce la bozza creata.
class FinestraNuovaBozza extends StatefulWidget {
  const FinestraNuovaBozza({super.key, required this.api, required this.ambito});

  final ApiClient api;
  final Map<String, String> ambito;

  @override
  State<FinestraNuovaBozza> createState() => _FinestraNuovaBozzaState();
}

class _FinestraNuovaBozzaState extends State<FinestraNuovaBozza> {
  final _titolo = TextEditingController(text: 'Computo'), _oggetto = TextEditingController();
  late final _stato = StatoPrezzari(widget.api);
  String? _prezzario;
  bool _lavoro = false;

  @override
  void initState() {
    super.initState();
    _stato.carica();
  }

  @override
  void dispose() {
    _titolo.dispose();
    _oggetto.dispose();
    _stato.dispose();
    super.dispose();
  }

  Future<void> _crea() async {
    setState(() => _lavoro = true);
    try {
      final contratto = widget.ambito['contratto_id'];
      final r = await widget.api.post(baseBozze, {
        'titolo': _titolo.text.trim(), 'oggetto': _oggetto.text.trim(), 'prezzario_id': _prezzario, //
        if (contratto != null) 'contratto_id': int.parse(contratto), 'ordine_id': widget.ambito['ordine_id'], //
      }) as Dati;
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (mounted) {
        setState(() => _lavoro = false);
        mostraErrore(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: Listenable.merge([_stato, _titolo]),
        builder: (context, _) => AlertDialog(
          title: const Text('Nuovo computo'),
          content: SizedBox(
            width: 460,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                TextField(key: const ValueKey('bozza-titolo'), controller: _titolo, decoration: const InputDecoration(labelText: 'Titolo')),
                const SizedBox(height: 12),
                TextField(controller: _oggetto, maxLines: 2, decoration: const InputDecoration(labelText: 'Oggetto dei lavori')),
                const SizedBox(height: 16),
                if (_stato.errore != null) Text('${_stato.errore}'),
                if (_stato.prezzari?.isEmpty ?? false)
                  const Text('Non ci sono prezzari: importane uno nella scheda Prezzari.')
                else
                  SceltaPrezzario(stato: _stato, valore: _prezzario, cambia: (v) => setState(() => _prezzario = v)),
                const SizedBox(height: 8),
                Text('Il computo usa un solo prezzario, che poi non si cambia.', style: Theme.of(context).textTheme.bodySmall),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
            FilledButton(onPressed: _lavoro || _prezzario == null || _titolo.text.trim().isEmpty ? null : _crea, child: const Text('Crea')),
          ],
        ),
      );
}

/// Un computo in preparazione: voci del prezzario con le misure. Quantità, importi e controlli li calcola l'API al salvataggio.
class FinestraBozza extends StatefulWidget {
  const FinestraBozza({super.key, required this.api, required this.bozza, this.scegli = scegliFile});

  final ApiClient api;
  final Dati bozza;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  State<FinestraBozza> createState() => _FinestraBozzaState();
}

class _FinestraBozzaState extends State<FinestraBozza> {
  late Dati _bozza = widget.bozza;
  late List<Dati> _voci = _copia(widget.bozza);
  bool _modificata = false, _salvata = false, _lavoro = false, _soloLettura = false;

  String get _id => '${_bozza['id']}';

  static List<Dati> _copia(Dati b) {
    final importi = elencoDi(b['importi']);
    return [
      for (final (i, v) in elencoDi(b['voci']).indexed) {...v, 'misure': [for (final m in elencoDi(v['misure'])) {...m}], '_conti': i < importi.length ? importi[i] : null},
    ];
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _soloLettura = soloConsultazione(context);
  }

  void _cambia(VoidCallback f) => setState(() {
        f();
        _modificata = true;
      });

  static Dati _perApi(Dati v) => {
        for (final k in const ['voce_id', 'categoria', 'sicurezza', 'quantita', 'da_verificare', 'motivo', 'misure']) k: ?v[k],
        if (v['voce_id'] == null) for (final k in const ['codice', 'descrizione', 'um', 'prezzo', 'incidenze', 'capitolo']) k: ?v[k],
      };

  Future<bool> _salva() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.put('$baseBozze/$_id', {
        'versione': _bozza['versione'], 'titolo': _bozza['titolo'], 'oggetto': _bozza['oggetto'], 'voci': [for (final v in _voci) _perApi(v)], //
      }) as Dati;
      if (!mounted) return false;
      setState(() {
        _bozza = r;
        _voci = _copia(r);
        _modificata = false;
        _salvata = true;
      });
      return true;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return false;
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _chiudi() async {
    if (_modificata && !await conferma(context, 'Modifiche non salvate', 'Chiudere senza salvare il computo?')) return;
    if (mounted) Navigator.pop(context, _salvata);
  }

  Future<void> _cerca() async {
    final stato = StatoPrezzari(widget.api);
    await stato.carica();
    stato.prezzari = [for (final p in stato.prezzari ?? const <Dati>[]) if (p['id'] == _bozza['prezzario_id']) p];
    if (!mounted) return stato.dispose();
    final v = await showDialog<Dati>(
      context: context,
      builder: (c) => FinestraLavori(titolo: 'Tocca la voce da aggiungere', corpo: RicercaVoci(stato: stato, scegli: (v) => Navigator.pop(c, v))),
    );
    stato.dispose();
    if (v == null || !mounted) return;
    if (v['prezzario_id'] != _bozza['prezzario_id']) return mostraMessaggio(context, 'Questo computo usa solo il prezzario ${_bozza['prezzario']}');
    final nuova = daPrezzario(v, categoria: _voci.lastOrNull?['categoria'] as String?);
    if (await _misure(nuova) && mounted) _cambia(() => _voci.add(nuova));
  }

  Future<void> _nuovoPrezzo() async {
    final v = <String, dynamic>{'voce_id': null, 'categoria': _voci.lastOrNull?['categoria'], 'misure': <Dati>[]};
    if (await _misure(v) && mounted) _cambia(() => _voci.add(v));
  }

  Future<bool> _misure(Dati v) async {
    final r = await showDialog<Dati>(context: context, builder: (_) => FinestraVoceBozza(voce: v, soloLettura: _soloLettura, vedi: vedeScheda(context, 'bim', 'Visualizzatore') ? (m) => _nelModello([m]) : null));
    if (r == null) return false;
    v
      ..addAll(r)
      ..['_conti'] = null;
    return true;
  }

  Future<void> _proponi(Future<Object?> Function() chiedi) async {
    setState(() => _lavoro = true);
    Dati? r;
    try {
      r = await chiedi() as Dati?;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (!mounted) return;
    setState(() => _lavoro = false);
    if (r != null) await _scegliProposte(r);
  }

  Future<void> _scegliProposte(Dati r) async {
    final scelte = await showDialog<List<Dati>>(context: context, builder: (_) => FinestraProposte(risposta: r));
    if (scelte != null && scelte.isNotEmpty && mounted) _cambia(() => _voci.addAll(scelte));
  }

  Future<void> _daElenco() => _proponi(() async {
        final f = await widget.scegli(['xlsx', 'xls', 'ods', 'csv']);
        return f == null ? null : widget.api.postMultipart('$baseBozze/$_id/abbina', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name);
      });

  Future<void> _daPianta() async {
    final f = await widget.scegli(['dxf']);
    if (f == null || !mounted) return;
    final r = await showDialog<Dati>(context: context, builder: (_) => FinestraPlanimetria(api: widget.api, percorso: '$baseBozze/$_id/planimetria', conserva: '$baseComputiPiante/bozze/$_id/misura', file: f));
    if (r != null && mounted) await _scegliProposte(r);
  }

  /// Finestre che aggiornano il computo sull'API (modello IFC, piante): prima si salva, poi si mostra quello che restituiscono.
  Future<void> _conOrigine(Widget Function() finestra) async {
    if (_modificata && !await _salva()) return;
    if (!mounted) return;
    final r = await showDialog<Dati>(context: context, builder: (_) => finestra());
    if (r == null || !mounted) return;
    setState(() {
      _bozza = r;
      _voci = _copia(r);
      _salvata = true;
    });
  }

  Future<void> _daModello() => _conOrigine(() => FinestraComputoIfc(api: widget.api, bozza: _bozza, soloLettura: _soloLettura));
  Future<void> _piante() => _conOrigine(() => FinestraPiante(api: widget.api, bozza: _bozza, soloLettura: _soloLettura, scegli: widget.scegli));

  /// Dalle misure agli elementi del modello da cui vengono (una versione alla volta: la prima).
  Future<void> _nelModello(Iterable<Dati> misure) async {
    if (_modificata) return mostraMessaggio(context, 'Salva il computo prima di passare al modello');
    final origini = [for (final m in misure) if (m['origine'] case final Map o when o['tipo'] == 'ifc') o];
    if (origini.isEmpty) return;
    final versione = origini.first['versione'];
    await vediNelModello(context, widget.api, '$versione', {
      for (final o in origini) if (o['versione'] == versione) ...[...?(o['elementi'] as Map?)?.keys.cast<String>(), if (o['elementi'] == null) '${o['guid']}'],
    });
  }

  static bool _haModello(Dati v) => elencoDi(v['misure']).any((m) => (m['origine'] as Map?)?['tipo'] == 'ifc');

  Future<void> _daIntervento() async {
    final t = await showDialog<String>(context: context, builder: (_) => const FinestraIntervento());
    if (t != null) await _proponi(() => widget.api.post('$baseBozze/$_id/scomponi', {'testo': t}));
  }

  Future<void> _archivia() async {
    if (_modificata && !await _salva()) return;
    try {
      await widget.api.post('$baseBozze/$_id/archivia');
      if (!mounted) return;
      setState(() => _salvata = true);
      mostraMessaggio(context, 'Archiviato fra i file: da lì si confronta con le altre versioni');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _esporta(String cosa) async {
    if (_modificata && !await _salva()) return;
    final (percorso, formato) = cosa == 'xpwe' ? ('xpwe', 'xpwe') : ('documenti/${cosa.split('.')[0]}', cosa.split('.')[1]);
    await salvaFile(widget.api, '$baseBozze/$_id/$percorso', 'computo.$formato', query: {'formato': formato});
  }

  @override
  Widget build(BuildContext context) {
    final avvisi = elencoDi(_bozza['avvisi']);
    return PopScope(
      canPop: !_modificata && !_salvata,
      onPopInvokedWithResult: (fatto, _) => fatto ? null : _chiudi(),
      child: FinestraLavori(
        titolo: '${_bozza['titolo']}',
        larghezza: 1200,
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text('${euro(_bozza['totale'])} €', key: const ValueKey('bozza-totale'), style: Theme.of(context).textTheme.headlineSmall),
            Text('${_bozza['prezzario']}'),
            if (_modificata) const Chip(label: Text('Da salvare: importi non aggiornati')),
            ScaricaTabella.mappe(titolo: '${_bozza['titolo']}', elenco: _voci, colonne: {
              'Categoria': 'categoria', 'Codice': 'codice', 'Descrizione': 'descrizione', 'U.M.': 'um', 'Quantità': (v) => num.tryParse('${(v['_conti'] as Map?)?['quantita']}'),
              'Prezzo €': (v) => num.tryParse('${v['prezzo']}'), 'Importo €': (v) => num.tryParse('${(v['_conti'] as Map?)?['importo']}'),
            }),
          ]),
          const SizedBox(height: 12),
          if (!_soloLettura)
            Wrap(spacing: 8, runSpacing: 8, children: [
              FilledButton.icon(key: const ValueKey('bozza-cerca'), onPressed: _lavoro ? null : _cerca, icon: const Icon(Icons.search), label: const Text('Cerca nel prezzario')),
              OutlinedButton.icon(onPressed: _lavoro ? null : _daIntervento, icon: const Icon(Icons.auto_awesome_outlined), label: const Text('Descrivi un intervento')),
              OutlinedButton.icon(onPressed: _lavoro ? null : _daElenco, icon: const Icon(Icons.table_view_outlined), label: const Text('Da un elenco Excel')),
              OutlinedButton.icon(onPressed: _lavoro ? null : _daPianta, icon: const Icon(Icons.architecture_outlined), label: const Text('Da una pianta DXF')),
              OutlinedButton.icon(key: const ValueKey('bozza-piante'), onPressed: _lavoro ? null : _piante, icon: const Icon(Icons.sync), label: const Text('Aggiorna le piante')),
              if (vedeModelli(context))
                OutlinedButton.icon(key: const ValueKey('bozza-ifc'), onPressed: _lavoro ? null : _daModello, icon: const Icon(Icons.view_in_ar_outlined), label: const Text('Dal modello IFC')),
              OutlinedButton.icon(onPressed: _lavoro ? null : _nuovoPrezzo, icon: const Icon(Icons.add), label: const Text('Nuovo prezzo')),
            ]),
          if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
          const SizedBox(height: 12),
          if (_voci.isEmpty) const Text('Nessuna voce: cercala nel prezzario, descrivi l\'intervento o carica un elenco.'),
          for (final (i, v) in _voci.indexed) _riga(i, v),
          if (avvisi.isNotEmpty && !_modificata) ...[
            const SizedBox(height: 16),
            Text('Controlli', style: Theme.of(context).textTheme.titleMedium),
            ElencoAvvisi(avvisi),
          ],
        ]),
        azioni: [
          MenuControlli(
            api: widget.api,
            computo: (oggetto: 'bozza', id: _id, titolo: '${_bozza['titolo']}', contratto: _bozza['contratto_id'] as int?),
            attivo: _voci.isNotEmpty && !_lavoro,
            prima: () async => !_modificata || await _salva(),
            cambiato: () => setState(() => _salvata = true),
          ),
          if (!_soloLettura) ...[
            MenuAnchor(
              builder: (_, c, _) => OutlinedButton.icon(
                  onPressed: _voci.isEmpty ? null : () => c.isOpen ? c.close() : c.open(), icon: const Icon(Icons.download_outlined), label: const Text('Esporta')),
              menuChildren: [
                for (final (k, t) in const [
                  ('xpwe', 'XPWE per PriMus'), ('misure.xlsx', 'Computo con le misure (Excel)'), ('misure.pdf', 'Computo con le misure (PDF)'), //
                  ('computo.pdf', 'Computo (PDF)'), ('elenco_prezzi.pdf', 'Elenco prezzi (PDF)'), ('manodopera.pdf', 'Manodopera e sicurezza (PDF)'), //
                ])
                  MenuItemButton(onPressed: () => _esporta(k), child: Text(t)),
              ],
            ),
            OutlinedButton(onPressed: _voci.isEmpty || _lavoro ? null : _archivia, child: const Text('Archivia fra i file')),
            FilledButton(key: const ValueKey('bozza-salva'), onPressed: _modificata && !_lavoro ? _salva : null, child: const Text('Salva e calcola')),
          ],
        ],
      ),
    );
  }

  Widget _riga(int i, Dati v) {
    final conti = v['_conti'] as Map?;
    final categoria = '${v['categoria'] ?? ''}';
    final nuova = categoria.isNotEmpty && (i == 0 || '${_voci[i - 1]['categoria'] ?? ''}' != categoria);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (nuova) Padding(padding: const EdgeInsets.only(top: 12, bottom: 4), child: Text(categoria, style: Theme.of(context).textTheme.titleSmall)),
      Card(
        margin: const EdgeInsets.symmetric(vertical: 3),
        child: ListTile(
          leading: Text('${i + 1}'),
          title: Text('${v['descrizione'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis),
          subtitle: Text([
            '${v['codice'] ?? ''}'.isEmpty ? 'senza codice' : '${v['codice']}',
            if (v['voce_id'] == null) 'nuovo prezzo',
            conti == null ? 'quantità da calcolare' : '${numero(conti['quantita'])} ${v['um'] ?? ''} × ${prezzo(v['prezzo'])} €',
            if (v['sicurezza'] == true) 'sicurezza',
            if (v['da_verificare'] == true) 'da verificare',
          ].join(' · ')),
          trailing: Row(mainAxisSize: MainAxisSize.min, children: [
            Text(conti == null ? '–' : '${euro(conti['importo'])} €'),
            if (!_soloLettura)
              PopupMenuButton<String>(
                tooltip: 'Altre azioni',
                onSelected: (a) => a == 'modello' ? _nelModello(elencoDi(v['misure'])) : _cambia(() {
                  final x = _voci.removeAt(i);
                  if (a == 'su') _voci.insert(i - 1, x);
                  if (a == 'giu') _voci.insert(i + 1, x);
                  if (a == 'copia') _voci.insertAll(i, [x, {...x, 'misure': [for (final m in elencoDi(x['misure'])) {...m}]}]);
                }),
                itemBuilder: (_) => [
                  if (_haModello(v) && vedeScheda(context, 'bim', 'Visualizzatore')) const PopupMenuItem(value: 'modello', child: Text('Vedi nel modello')),
                  if (i > 0) const PopupMenuItem(value: 'su', child: Text('Sposta su')),
                  if (i < _voci.length - 1) const PopupMenuItem(value: 'giu', child: Text('Sposta giù')),
                  const PopupMenuItem(value: 'copia', child: Text('Duplica')),
                  const PopupMenuItem(value: 'togli', child: Text('Togli')),
                ],
              ),
          ]),
          onTap: () async {
            if (await _misure(v) && mounted) _cambia(() {});
          },
        ),
      ),
    ]);
  }
}

/// Voce di bozza da una voce del prezzario.
Dati daPrezzario(Dati v, {String? categoria}) => {
      'voce_id': v['id'], 'categoria': categoria, 'misure': <Dati>[], //
      for (final k in const ['codice', 'descrizione', 'um', 'prezzo']) k: v[k],
    };

const _fattori = ['parti', 'lunghezza', 'larghezza', 'altezza'];
const _nomiFattori = ['Parti', 'Lunghezza', 'Larghezza', 'Altezza o peso'];

/// Misure di una voce; per un nuovo prezzo anche codice, testo, unità e prezzo.
class FinestraVoceBozza extends StatefulWidget {
  const FinestraVoceBozza({super.key, required this.voce, this.soloLettura = false, this.vedi});

  final Dati voce;
  final bool soloLettura;

  /// Apre nel visualizzatore BIM l'elemento di una riga; null se l'utente non lo vede.
  final ValueChanged<Dati>? vedi;

  @override
  State<FinestraVoceBozza> createState() => _FinestraVoceBozzaState();
}

class _FinestraVoceBozzaState extends State<FinestraVoceBozza> {
  late final Map<String, TextEditingController> _testi = {
    for (final k in const ['categoria', 'quantita', 'codice', 'descrizione', 'um', 'prezzo'])
      k: TextEditingController(text: k == 'quantita' || k == 'prezzo' ? perCasella(widget.voce[k]) : '${widget.voce[k] ?? ''}'),
  };
  // l'ultimo campo è l'origine della riga (modello IFC o pianta): si conserva com'è
  late final List<(Map<String, TextEditingController>, ValueNotifier<bool>, Dati?)> _misure = [for (final m in elencoDi(widget.voce['misure'])) _riga(m)];
  late bool _sicurezza = widget.voce['sicurezza'] == true, _verificare = widget.voce['da_verificare'] == true;

  bool get _nuovo => widget.voce['voce_id'] == null;

  static (Map<String, TextEditingController>, ValueNotifier<bool>, Dati?) _riga(Dati m) =>
      ({for (final k in ['descrizione', ..._fattori]) k: TextEditingController(text: '${m[k] ?? ''}')}, ValueNotifier(m['detrazione'] == true), m['origine'] as Dati?);

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    for (final (r, n, _) in _misure) {
      for (final c in r.values) {
        c.dispose();
      }
      n.dispose();
    }
    super.dispose();
  }

  Dati _risultato() => {
        'categoria': vuoto(_testi['categoria']!.text), 'sicurezza': _sicurezza, 'da_verificare': _verificare, //
        'quantita': _misure.isEmpty ? numeroApiONull(_testi['quantita']!.text) : null, //
        'misure': [
          for (final (r, n, o) in _misure) {for (final e in r.entries) if (e.value.text.trim().isNotEmpty) e.key: e.value.text.trim(), if (n.value) 'detrazione': true, 'origine': ?o},
        ],
        if (_nuovo) ...{for (final k in const ['codice', 'descrizione', 'um']) k: vuoto(_testi[k]!.text), 'prezzo': numeroApiONull(_testi['prezzo']!.text)},
      };

  Widget _casella(TextEditingController c, String nome, double larga, {Key? key, int righe = 1}) => SizedBox(
        width: larga,
        child: TextField(key: key, controller: c, readOnly: widget.soloLettura, maxLines: righe, decoration: InputDecoration(labelText: nome, isDense: true)),
      );

  @override
  Widget build(BuildContext context) => FinestraLavori(
        titolo: _nuovo ? 'Nuovo prezzo' : '${widget.voce['codice']}',
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          if (_nuovo)
            Wrap(spacing: 12, runSpacing: 12, children: [
              _casella(_testi['codice']!, 'Codice', 160),
              _casella(_testi['um']!, 'Unità di misura', 130),
              _casella(_testi['prezzo']!, 'Prezzo €', 130),
              _casella(_testi['descrizione']!, 'Descrizione', 820, righe: 3),
            ])
          else ...[
            Text('${widget.voce['descrizione']}', maxLines: 8, overflow: TextOverflow.ellipsis),
            const SizedBox(height: 6),
            Text('${prezzo(widget.voce['prezzo'])} €/${widget.voce['um'] ?? '–'}', style: Theme.of(context).textTheme.titleSmall),
          ],
          const SizedBox(height: 12),
          if (widget.voce['motivo'] != null) Text('${widget.voce['motivo']}', style: Theme.of(context).textTheme.bodySmall),
          Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
            _casella(_testi['categoria']!, 'Categoria del computo', 300),
            if (_misure.isEmpty) _casella(_testi['quantita']!, 'Quantità senza misure', 200, key: const ValueKey('voce-quantita')),
            FilterChip(label: const Text('Costo della sicurezza'), selected: _sicurezza, onSelected: widget.soloLettura ? null : (v) => setState(() => _sicurezza = v)),
            FilterChip(label: const Text('Da verificare'), selected: _verificare, onSelected: widget.soloLettura ? null : (v) => setState(() => _verificare = v)),
          ]),
          const SizedBox(height: 16),
          Text('Misure', style: Theme.of(context).textTheme.titleMedium),
          Text('Ogni riga è il prodotto dei fattori scritti. Valgono anche le formule: 2*(4,00+3,00).', style: Theme.of(context).textTheme.bodySmall),
          for (final (i, (r, detrazione, origine)) in _misure.indexed)
            Padding(
              padding: const EdgeInsets.only(top: 10),
              child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                _casella(r['descrizione']!, 'Descrizione', 240),
                for (final (j, k) in _fattori.indexed) _casella(r[k]!, _nomiFattori[j], 110, key: ValueKey('misura-$i-$k')),
                ValueListenableBuilder(
                  valueListenable: detrazione,
                  builder: (_, v, _) =>
                      FilterChip(label: const Text('In detrazione'), selected: v, onSelected: widget.soloLettura ? null : (x) => detrazione.value = x),
                ),
                if (origine != null)
                  origine['tipo'] == 'ifc' && widget.vedi != null
                      ? IconButton(
                          key: ValueKey('misura-$i-modello'),
                          icon: const Icon(Icons.view_in_ar_outlined),
                          tooltip: 'Dal modello IFC: apri l\'elemento nel visualizzatore',
                          onPressed: () {
                            Navigator.pop(context);
                            widget.vedi!({'origine': origine});
                          },
                        )
                      : Tooltip(message: origine['tipo'] == 'ifc' ? 'Dal modello IFC' : 'Dalla pianta DXF', child: Icon(origine['tipo'] == 'ifc' ? Icons.view_in_ar_outlined : Icons.architecture_outlined, size: 20)),
                if (!widget.soloLettura) IconButton(icon: const Icon(Icons.delete_outline), tooltip: 'Togli la riga', onPressed: () => setState(() => _misure.removeAt(i))),
              ]),
            ),
          if (!widget.soloLettura)
            Align(
              alignment: Alignment.centerLeft,
              child: TextButton.icon(
                  key: const ValueKey('nuova-misura'),
                  onPressed: () => setState(() => _misure.add(_riga(const {}))),
                  icon: const Icon(Icons.add),
                  label: const Text('Aggiungi una riga')),
            ),
        ]),
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: Text(widget.soloLettura ? 'Chiudi' : 'Annulla')),
          if (!widget.soloLettura) FilledButton(key: const ValueKey('voce-ok'), onPressed: () => Navigator.pop(context, _risultato()), child: const Text('Conferma')),
        ],
      );
}
