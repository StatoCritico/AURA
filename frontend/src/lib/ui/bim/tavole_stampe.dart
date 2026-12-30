import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'sedi.dart';
import 'api_bim.dart';
import 'stato_bim.dart';
import 'tavole_comuni.dart';

/// Tavole → Stampe: scelta di molte tavole, anche di serie e sedi diverse, e registro delle stampe.
class StampeTavole extends StatefulWidget {
  const StampeTavole({super.key});

  @override
  State<StampeTavole> createState() => _StampeTavoleState();
}

class _StampeTavoleState extends State<StampeTavole> {
  bool _registro = false;
  int _giro = 0;

  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
          child: SegmentedButton<bool>(
            segments: const [
              ButtonSegment(value: false, icon: Icon(Icons.checklist), label: Text('Scegli e stampa')),
              ButtonSegment(value: true, icon: Icon(Icons.history), label: Text('Registro')),
            ],
            selected: {_registro},
            showSelectedIcon: false,
            onSelectionChanged: (s) => setState(() => _registro = s.first),
          ),
        ),
        Expanded(child: _registro ? RegistroStampe(key: ValueKey(_giro)) : ScegliTavole(suStampa: () => _giro++)),
      ]);
}

class ScegliTavole extends StatefulWidget {
  const ScegliTavole({super.key, required this.suStampa});

  final VoidCallback suStampa;

  @override
  State<ScegliTavole> createState() => _ScegliTavoleState();
}

class _ScegliTavoleState extends State<ScegliTavole> {
  /// Sedi scelte (id → nome); vuoto = tutte.
  final Map<String, String> _sedi = {};
  String? _serie, _disciplina, _formato, _revisione, _stato;
  String _q = '';
  String _ordine = 'serie';
  bool _conFiltri = false;
  Map<String, String> _nomiSerie = const {};
  Future<List<Riga>>? _tavole;
  Timer? _scrive;

  /// Le scelte restano anche cambiando i filtri: così si mettono insieme sedi diverse.
  final Map<String, Riga> _scelte = {};

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (_tavole == null) {
      final sede = context.read<StatoBim>().sede;
      if (sede != null) _sedi['${sede['id']}'] = nomeSede(sede);
      _carica();
    }
  }

  @override
  void dispose() {
    _scrive?.cancel();
    super.dispose();
  }

  Map<String, String> get _filtri => {
        'sede_id': _sedi.keys.join(','),
        'serie_id': _serie ?? '',
        'disciplina': _disciplina ?? '',
        'formato': _formato ?? '',
        'revisione': _revisione ?? '',
        'stato': _stato ?? '',
        'q': _q,
      };

  void _carica() => setState(() {
        _tavole = apiDi(context).get(percorsoTavole, query: _filtri).then((r) {
          final t = elencoDi(r);
          if (_serie == null && mounted) {
            _nomiSerie = {for (final x in t) '${x['serie_id']}': [testoDi(x['codice_serie']), testoDi(x['serie'])].where((y) => y.isNotEmpty).join(' – ')};
          }
          return t;
        });
      });

  List<Riga> _ordinate(Iterable<Riga> t) {
    final r = [...t];
    int confronta(Object? a, Object? b) => testoDi(a).toLowerCase().compareTo(testoDi(b).toLowerCase());
    if (_ordine == 'numero') r.sort((a, b) => confronta(a['numero'], b['numero']));
    if (_ordine == 'titolo') r.sort((a, b) => confronta(a['titolo'], b['titolo']));
    if (_ordine == 'serie') {
      r.sort((a, b) {
        for (final k in ['sede', 'codice_serie', 'serie', 'serie_id']) {
          final c = confronta(a[k], b[k]);
          if (c != 0) return c;
        }
        return ((a['ordine'] as num?) ?? 0).compareTo((b['ordine'] as num?) ?? 0);
      });
    }
    return r;
  }

  Future<void> _stampa() async {
    if (await stampaTavole(context, _ordinate(_scelte.values), suggerito: 'Tavole ${isoData(DateTime.now())}')) {
      widget.suStampa();
      if (mounted) _carica();
    }
  }

  @override
  Widget build(BuildContext context) {
    final stretto = MediaQuery.sizeOf(context).width < 600;
    void cambia(VoidCallback f) {
      f();
      _carica();
    }

    return Caricamento<List<Riga>>(
      future: _tavole!,
      riprova: _carica,
      builder: (context, lette) {
        final tavole = _ordinate(lette);
        final tutte = tavole.isNotEmpty && tavole.every((t) => _scelte.containsKey('${t['id']}'));
        return CustomScrollView(slivers: [
          SliverPadding(
            padding: const EdgeInsets.all(12),
            sliver: SliverToBoxAdapter(
              child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                for (final s in _sedi.entries)
                  InputChip(label: Text(s.value), deleteButtonTooltipMessage: 'Togli ${s.value}', onDeleted: () => cambia(() => _sedi.remove(s.key))),
                ActionChip(
                  key: const ValueKey('stampe-sede'),
                  avatar: const Icon(Icons.add, size: 16),
                  label: Text(_sedi.isEmpty ? 'Tutte le sedi: scegli' : 'Altra sede'),
                  onPressed: () async {
                    final s = await sceglieSede(context);
                    if (s != null && mounted) cambia(() => _sedi['${s['id']}'] = nomeSede(s));
                  },
                ),
                SizedBox(
                  width: 200,
                  child: TextFormField(
                    initialValue: _q,
                    decoration: const InputDecoration(labelText: 'Cerca', hintText: 'Numero, titolo o serie', isDense: true, prefixIcon: Icon(Icons.search, size: 18)),
                    onChanged: (v) {
                      _scrive?.cancel();
                      _scrive = Timer(const Duration(milliseconds: 500), () {
                        if (mounted) cambia(() => _q = v.trim());
                      });
                    },
                  ),
                ),
                // sul telefono i filtri stanno chiusi: conta l'elenco
                if (stretto && !_conFiltri)
                  ActionChip(
                    key: const ValueKey('stampe-filtri'),
                    avatar: const Icon(Icons.filter_list, size: 16),
                    label: const Text('Altri filtri'),
                    onPressed: () => setState(() => _conFiltri = true),
                  )
                else ...[
                  SceltaBim(etichetta: 'Serie', valore: _serie, tutti: 'Tutte', voci: _nomiSerie, larghezza: 200, onCambia: (v) => cambia(() => _serie = v)),
                  SceltaBim(
                      etichetta: 'Disciplina', valore: _disciplina, tutti: 'Tutte', voci: disciplineBim, larghezza: 170, onCambia: (v) => cambia(() => _disciplina = v)),
                  SceltaBim(etichetta: 'Formato', valore: _formato, tutti: 'Tutti', voci: formatiCarta, larghezza: 110, onCambia: (v) => cambia(() => _formato = v)),
                  SceltaBim(
                    etichetta: 'Revisione',
                    valore: _revisione,
                    tutti: 'Tutte',
                    voci: const {'con': 'Emesse', 'senza': 'Mai emesse', 'cambiate': 'Cambiate dopo l\'emissione', '00': 'Rev. 00', '01': 'Rev. 01', 'A': 'Rev. A', 'B': 'Rev. B'},
                    larghezza: 200,
                    onCambia: (v) => cambia(() => _revisione = v),
                  ),
                  SceltaBim(etichetta: 'Stato', valore: _stato, tutti: 'Tutti', voci: statiSerie, larghezza: 160, onCambia: (v) => cambia(() => _stato = v)),
                  SceltaBim(
                    etichetta: 'Ordine nel file',
                    valore: _ordine,
                    voci: const {'serie': 'Sede, serie, tavola', 'numero': 'Numero', 'titolo': 'Titolo'},
                    larghezza: 190,
                    onCambia: (v) => setState(() => _ordine = v ?? _ordine),
                  ),
                ],
                ScaricaTabella.server(titolo: 'Tavole', percorso: '$percorsoTavole/esporta', query: () => _filtri),
              ]),
            ),
          ),
          SliverPadding(
            padding: const EdgeInsets.symmetric(horizontal: 12),
            sliver: SliverToBoxAdapter(
              child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                azioneTavole(chiave: 'stampe-stampa', icona: Icons.print_outlined, testo: 'Stampa (${_scelte.length})', principale: true, su: _scelte.isEmpty ? null : _stampa),
                if (_scelte.isNotEmpty) TextButton(onPressed: () => setState(_scelte.clear), child: const Text('Togli tutte')),
                Text('${conta(tavole.length, 'tavola', 'tavole')} con questi filtri'),
              ]),
            ),
          ),
          SliverToBoxAdapter(
            child: CheckboxListTile(
              key: const ValueKey('stampe-tutte'),
              controlAffinity: ListTileControlAffinity.leading,
              dense: true,
              title: const Text('Tutte quelle in elenco'),
              value: tutte,
              onChanged: tavole.isEmpty
                  ? null
                  : (v) => setState(() {
                        for (final t in tavole) {
                          v == true ? _scelte['${t['id']}'] = t : _scelte.remove('${t['id']}');
                        }
                      }),
            ),
          ),
          SliverList.builder(
            itemCount: tavole.length,
            itemBuilder: (context, i) {
              final t = tavole[i];
              final id = '${t['id']}';
              final gruppo = '${testoDi(t['sede'])} · ${testoDi(t['serie'])}';
              final primo = _ordine == 'serie' && (i == 0 || tavole[i - 1]['serie_id'] != t['serie_id']);
              return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                if (primo) Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 0), child: Text(gruppo, style: Theme.of(context).textTheme.titleSmall)),
                CheckboxListTile(
                  key: ValueKey('scegli-$id'),
                  controlAffinity: ListTileControlAffinity.leading,
                  dense: true,
                  value: _scelte.containsKey(id),
                  title: Text('${t['numero']} – ${t['titolo']}'),
                  subtitle: Text([if (!primo && _ordine != 'serie') gruppo, sottotitoloTavola(t), testoDi(t['stato_nome'])].join(' · ')),
                  onChanged: (v) => setState(() => v == true ? _scelte[id] = t : _scelte.remove(id)),
                ),
              ]);
            },
          ),
          const SliverToBoxAdapter(child: SizedBox(height: 24)),
        ]);
      },
    );
  }
}

/// Le stampe e le emissioni fatte: chi, quando, com'è andata; i file finché ci sono.
class RegistroStampe extends StatefulWidget {
  const RegistroStampe({super.key});

  @override
  State<RegistroStampe> createState() => _RegistroStampeState();
}

class _RegistroStampeState extends State<RegistroStampe> {
  late Future<List<Riga>> _stampe = _leggi();

  Future<List<Riga>> _leggi([bool tutte = false]) async =>
      elencoDi(await apiDi(context).get('$percorsoTavole/stampe', query: {if (tutte) 'righe': 'tutte'}));

  void _carica() => setState(() {
        _stampe = _leggi();
      });

  static const _stati = {
    'aperta': 'non finita',
    'in_corso': 'unione in corso',
    'pronta': 'pronta',
    'errore': 'non riuscita',
    'emessa': 'emessa',
    'annullata': 'annullata',
  };
  static String _che(Map s) => s['scopo'] == 'emissione' ? 'Emissione' : 'Stampa';
  static String _com(Map s) => _stati[s['stato']] ?? testoDi(s['stato']);

  Future<void> _riprendi(Riga s) async {
    try {
      final intera = oggettoDi(await apiDi(context).get('$percorsoTavole/stampe/${s['id']}'));
      if (!mounted) return;
      await eseguiLavoroTavole(context, LavoroTavole.stampa(intera));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) _carica();
  }

  @override
  Widget build(BuildContext context) => Caricamento<List<Riga>>(
        future: _stampe,
        riprova: _carica,
        builder: (context, stampe) => ListView(padding: const EdgeInsets.all(12), children: [
          Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _carica),
            ScaricaTabella.mappe(
              titolo: 'Registro delle stampe',
              elenco: stampe,
              limite: 200,
              tutte: () => _leggi(true),
              colonne: {
                'Data': 'creato_il', 'Che cosa': _che, 'Nome': (s) => oggettoDi(s['opzioni'])['titolo'], 'Sorgente': 'sorgente', 'Tavole': 'totale',
                'Riuscite': 'riuscite', 'Esito': _com, 'Errore': 'errore', 'Utente': 'creato_da',
              },
            ),
          ]),
          if (stampe.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Ancora nessuna stampa.', textAlign: TextAlign.center)),
          for (final s in stampe)
            Card(
              child: Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 8, 8),
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text(s['scopo'] == 'emissione'
                      ? 'Emissione: ${testoDi(oggettoDi(oggettoDi(s['opzioni'])['revisione'])['descrizione'])}'
                      : testoDi(oggettoDi(s['opzioni'])['titolo']), style: Theme.of(context).textTheme.titleSmall),
                  Text([
                    dataOra(s['creato_il']),
                    testoDi(s['creato_da']),
                    '${conta(s['riuscite'], 'tavola', 'tavole')} su ${s['totale']}',
                    _com(s),
                    if (s['sorgente'] == 'emessa') 'dalle revisioni emesse',
                  ].join(' · ')),
                  if (testoDi(s['errore']).isNotEmpty) Text(testoDi(s['errore']), style: TextStyle(color: Theme.of(context).colorScheme.error)),
                  AzioneModifica(
                    child: Wrap(spacing: 4, children: [
                      if (s['file_disponibili'] == true)
                        for (final (i, f) in elencoDi(s['file']).indexed)
                          TextButton.icon(
                            onPressed: () => salvaFile(apiDi(context), '$percorsoTavole/stampe/${s['id']}/file/$i', testoDi(f['nome'])),
                            icon: const Icon(Icons.download_outlined, size: 18),
                            label: Text('${f['nome']} (${dimensioneFile(f['dimensione'])})'),
                          ),
                      if (const {'aperta', 'errore', 'in_corso'}.contains(s['stato']))
                        TextButton.icon(
                          key: ValueKey('riprendi-${s['id']}'),
                          onPressed: () => _riprendi(s),
                          icon: const Icon(Icons.play_arrow_outlined, size: 18),
                          label: const Text('Riprendi'),
                        ),
                    ]),
                  ),
                ]),
              ),
            ),
        ]),
      );
}
