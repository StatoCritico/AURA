import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'comuni_bim.dart';
import 'gruppi_elementi.dart';
import 'modulo_verifiche.dart' show tipiClash;
import 'sedi.dart';
import 'stato_bim.dart';
import 'verifica.dart';

/// BIM → Verifica progetto → Gruppi e matrici (progettazione/aura_bim_2.md): gruppi di elementi salvati e matrici con le
/// coppie da controllare; ogni casella mostra l'ultimo controllo e ne apre gli esiti.
class MatriciBim extends StatefulWidget {
  const MatriciBim({super.key});

  @override
  State<MatriciBim> createState() => _MatriciBimState();
}

class _MatriciBimState extends State<MatriciBim> {
  String? _sede;
  List<Riga>? _matrici;
  List<Riga> _gruppi = const [];
  Object? _errore;
  bool _suiGruppi = false;
  String? _scelta;
  String? _esiti; // verifica aperta
  bool _invio = false;
  Timer? _timer;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede == _sede) return;
    _sede = sede;
    _matrici = null;
    _scelta = _esiti = null;
    _leggi();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  static bool _inCorso(Riga m) => elencoDi(m['coppie']).any((c) => const {'in_coda', 'in_corso'}.contains(oggettoDi(c['controllo'])['stato']));

  Future<void> _leggi() async {
    _timer?.cancel();
    final sede = _sede;
    if (sede == null) return;
    try {
      final api = apiDi(context);
      final r = await Future.wait([
        api.get('$percorsoBim/matrici', query: {'sede_id': sede}),
        api.get('$percorsoBim/gruppi', query: {'sede_id': sede}),
      ]);
      if (!mounted || sede != _sede) return;
      setState(() {
        _matrici = elencoDi(r[0], 'matrici');
        _gruppi = elencoDi(r[1], 'gruppi');
        _errore = null;
        if (!_matrici!.any((m) => '${m['id']}' == _scelta)) _scelta = _matrici!.isEmpty ? null : '${_matrici!.first['id']}';
      });
      if (_matrici!.any(_inCorso)) _timer = Timer(const Duration(seconds: 4), _leggi);
    } catch (e) {
      if (mounted && sede == _sede) setState(() => _errore = e);
    }
  }

  Future<void> _controlla(Riga m, {bool cambiate = false, List<String>? coppie}) async {
    setState(() => _invio = true);
    try {
      final r = oggettoDi(await apiDi(context).post('$percorsoBim/matrici/${m['id']}/controlla', {'cambiate': cambiate, 'coppie': ?coppie}));
      if (!mounted) return;
      final fatte = vociDi(r['verifiche']).length;
      final saltate = elencoDi(r['saltate']);
      if (saltate.isEmpty) {
        mostraMessaggio(context, fatte == 1 ? 'Un controllo avviato' : '$fatte controlli avviati');
      } else {
        await _spiegaSaltate(fatte, saltate);
      }
      await _leggi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  Future<void> _spiegaSaltate(int fatte, List<Riga> saltate) {
    final per = <String, List<String>>{};
    for (final s in saltate) {
      per.putIfAbsent(testoDi(s['motivo']), () => []).add(testoDi(s['nome']));
    }
    return apriModulo(context,
        titolo: fatte == 0 ? 'Nessun controllo avviato' : '${fatte == 1 ? 'Un controllo avviato' : '$fatte controlli avviati'}, ${saltate.length} no',
        larghezza: 460,
        contenuto: (context, _) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              for (final p in per.entries) ...[
                Text(p.key[0].toUpperCase() + p.key.substring(1), style: Theme.of(context).textTheme.titleSmall),
                Text([...p.value.take(10), if (p.value.length > 10) 'e altre ${p.value.length - 10}'].join('\n')),
                const SizedBox(height: 8),
              ],
            ]));
  }

  Future<void> _elimina(Riga m) async {
    if (!await conferma(context, 'Eliminare la matrice «${m['titolo']}»?', 'I gruppi e le segnalazioni già create restano.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('$percorsoBim/matrici/${m['id']}');
      await _leggi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Apre i modelli del controllo e i suoi esiti.
  Future<void> _apri(Object? verifica, Object? versioni) async {
    final stato = context.read<StatoBim>();
    try {
      final daAprire = await ApiBim(apiDi(context)).conVersioni(stato.sedeId!, vociDi(versioni));
      if (!mounted) return;
      if (daAprire.isNotEmpty) stato.apri(daAprire);
      setState(() => _esiti = '$verifica');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// I controlli fatti per una coppia, dal più recente: quello scelto si apre.
  Future<void> _storico(Riga m, Riga coppia) async {
    final scelta = await showDialog<Riga>(
      context: context,
      builder: (_) => PermessoScheda(
        soloConsultazione: soloConsultazione(context),
        child: _StoricoCoppia(percorso: '$percorsoBim/matrici/${m['id']}/coppie/${coppia['id']}/controlli', titolo: nomeCoppia(coppia),
            criteri: criteriInParole(m, coppia)), // fmt: skip
      ),
    );
    if (scelta != null && mounted) await _apri(scelta['id'], scelta['versioni']);
  }

  @override
  Widget build(BuildContext context) {
    if (_sede == null) return const ServeLaSede(perche: 'Gruppi e matrici si fanno sui modelli di una sede.');
    if (_esiti case final id?) {
      return VerificaBim(
        key: ValueKey('matrice-esiti-$id'),
        verifica: id,
        indietro: () {
          setState(() => _esiti = null);
          _leggi(); // gli stati degli esiti possono essere cambiati
        },
      );
    }
    final matrici = _matrici;
    if (matrici == null) {
      return Center(
        child: _errore == null
            ? const CircularProgressIndicator(semanticsLabel: 'Caricamento in corso')
            : Column(mainAxisSize: MainAxisSize.min, children: [
                Padding(padding: const EdgeInsets.all(12), child: Text('$_errore', textAlign: TextAlign.center)),
                TextButton.icon(onPressed: _leggi, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
              ]),
      );
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
        child: Align(
          alignment: Alignment.centerLeft,
          child: SegmentedButton<bool>(
            key: const ValueKey('matrici-vista'),
            showSelectedIcon: false,
            segments: [
              ButtonSegment(value: false, label: Text('Matrici (${matrici.length})')),
              ButtonSegment(value: true, label: Text('Gruppi (${_gruppi.length})')),
            ],
            selected: {_suiGruppi},
            onSelectionChanged: (s) => setState(() => _suiGruppi = s.first),
          ),
        ),
      ),
      Expanded(child: _suiGruppi ? ElencoGruppi(gruppi: _gruppi, cambiati: _leggi) : _matrice(matrici)),
    ]);
  }

  Widget _matrice(List<Riga> matrici) {
    final m = matrici.where((x) => '${x['id']}' == _scelta).firstOrNull;
    final nuova = AzioneModifica(
      child: OutlinedButton.icon(
        key: const ValueKey('matrice-nuova'),
        onPressed: () async {
          if (_gruppi.isEmpty) {
            mostraMessaggio(context, 'Prima serve almeno un gruppo di elementi.');
            return setState(() => _suiGruppi = true);
          }
          if (await apriModuloMatrice(context, _gruppi)) _leggi();
        },
        icon: const Icon(Icons.add),
        label: const Text('Nuova matrice'),
      ),
    );
    if (m == null) {
      return RiquadroAvviso(
        icona: Icons.grid_on_outlined,
        titolo: 'Nessuna matrice',
        righe: const ['Una matrice elenca le coppie di gruppi da controllare (tubi contro pareti, condotti contro travi…) e le '
            'controlla tutte insieme, a ogni versione nuova.'],
        azioni: [nuova],
      );
    }
    final tema = Theme.of(context);
    final coppie = elencoDi(m['coppie']);
    final modificabile = m['modificabile'] == true;
    return ListView(padding: const EdgeInsets.all(12), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SceltaBim(
          etichetta: 'Matrice',
          larghezza: 280,
          valore: _scelta,
          voci: {for (final x in matrici) '${x['id']}': testoDi(x['titolo'])},
          onCambia: (v) => setState(() => _scelta = v ?? _scelta),
        ),
        nuova,
      ]),
      const SizedBox(height: 8),
      Text(
        [criteriInParole(m), m['condivisa'] == true ? 'condivisa' : 'personale', if (m['mia'] != true) 'di ${testoDi(m['creato_da'])}'].join(' · '),
        style: tema.textTheme.bodySmall,
      ),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: FilledButton.icon(
            key: const ValueKey('matrice-controlla'),
            onPressed: _invio ? null : () => _controlla(m),
            icon: const Icon(Icons.play_arrow),
            label: const Text('Controlla tutto'),
          ),
        ),
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('matrice-cambiate'),
            onPressed: _invio ? null : () => _controlla(m, cambiate: true),
            icon: const Icon(Icons.difference_outlined),
            label: const Text('Solo ciò che è cambiato'),
          ),
        ),
        if (modificabile) ...[
          AzioneModifica(
            child: IconButton(
              key: const ValueKey('matrice-modifica'),
              tooltip: 'Modifica la matrice',
              icon: const Icon(Icons.edit_outlined),
              onPressed: () async {
                if (await apriModuloMatrice(context, _gruppi, m)) _leggi();
              },
            ),
          ),
          AzioneModifica(child: IconButton(tooltip: 'Elimina la matrice', icon: const IconaElimina(), onPressed: () => _elimina(m))),
        ],
        IconButton(tooltip: 'Aggiorna', icon: const Icon(Icons.refresh), onPressed: _leggi),
        ScaricaTabella.mappe(titolo: 'Matrice ${testoDi(m['titolo'])}', compatto: true, elenco: coppie, colonne: {
          'Gruppo A': 'titolo_a',
          'Gruppo B': 'titolo_b',
          'Controllo': (c) => criteriInParole(m, oggettoDi(c)),
          'Interferenze': (c) => _ultimo(oggettoDi(c))['trovati'],
          'Nuove': (c) => _ultimo(oggettoDi(c))['nuovi'],
          'Da guardare': (c) => _ultimo(oggettoDi(c))['da_guardare'],
          'Non ci sono più': (c) => _ultimo(oggettoDi(c))['spariti'],
          'Data': (c) => _ultimo(oggettoDi(c))['data'],
          'Stato': (c) => testoDi(oggettoDi(c['controllo'])['stato']).replaceAll('_', ' '),
        }),
      ]),
      const SizedBox(height: 12),
      LayoutBuilder(builder: (context, spazio) {
        final titoli = {for (final c in coppie) ...{'${c['a']}': testoDi(c['titolo_a']), '${c['b']}': testoDi(c['titolo_b'])}};
        // la griglia solo se ci sta: sul telefono, o con tanti gruppi, un elenco di coppie
        if (titoli.length > 1 && spazio.maxWidth >= 160 + titoli.length * 150) return _griglia(tema, m, coppie, titoli);
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final c in coppie)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(8),
                child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                  Text(nomeCoppia(c), style: tema.textTheme.titleSmall),
                  _casella(tema, m, c),
                ]),
              ),
            ),
        ]);
      }),
      const SizedBox(height: 8),
      Text('In ogni casella: le interferenze nuove dall\'ultimo controllo e quelle in tutto. Toccala per vedere gli esiti.',
          style: tema.textTheme.bodySmall),
    ]);
  }

  static Riga _ultimo(Riga c) => oggettoDi(oggettoDi(c['controllo'])['ultimo']);

  Widget _griglia(ThemeData tema, Riga m, List<Riga> coppie, Map<String, String> titoli) {
    final ids = titoli.keys.toList();
    List<Riga> di(int r, int k) => [
          for (final c in coppie)
            if (r <= k && {'${c['a']}', '${c['b']}'}.containsAll({ids[r], ids[k]}) && (r == k) == (c['a'] == c['b'])) c,
        ];
    Widget testa(String t) => Padding(
        padding: const EdgeInsets.all(8), child: Text(t.isEmpty ? 'gruppo eliminato' : t, style: tema.textTheme.labelLarge, textAlign: TextAlign.center));
    return Table(
      key: const ValueKey('matrice-griglia'),
      border: TableBorder.all(color: tema.colorScheme.outlineVariant),
      defaultVerticalAlignment: TableCellVerticalAlignment.middle,
      columnWidths: const {0: FixedColumnWidth(160)},
      children: [
        TableRow(decoration: BoxDecoration(color: tema.colorScheme.surfaceContainerHigh), children: [
          const SizedBox.shrink(),
          for (final id in ids) testa(titoli[id]!),
        ]),
        for (final (r, id) in ids.indexed)
          TableRow(children: [
            testa(titoli[id]!),
            for (final k in ids.indexed.map((x) => x.$1))
              if (r > k)
                ColoredBox(color: tema.colorScheme.surfaceContainerLow, child: const SizedBox(height: 40))
              else
                Column(children: [for (final c in di(r, k)) _casella(tema, m, c)]),
          ]),
      ],
    );
  }

  Widget _casella(ThemeData tema, Riga m, Riga c) {
    final controllo = oggettoDi(c['controllo']);
    final u = oggettoDi(controllo['ultimo']);
    final inCorso = const {'in_coda', 'in_corso'}.contains(controllo['stato']);
    final nuove = u['nuovi'] as num? ?? 0, trovate = u['trovati'] as num? ?? 0;
    final propri = [for (final k in ['tipo', 'tolleranza_mm', 'distanza_mm']) if (c[k] != null) k];
    final colore = u.isEmpty
        ? tema.colorScheme.onSurfaceVariant
        : nuove > 0
            ? tema.colorScheme.error
            : trovate > 0
                ? Colors.orange.shade900
                : Colors.green.shade800;
    // due controlli della stessa coppia: ognuno dice che cosa cerca
    final gemelle = elencoDi(m['coppie']).where((x) => stessaCoppia(x, '${c['a']}', '${c['b']}')).length > 1;
    return InkWell(
      key: ValueKey('coppia-${c['id']}'),
      onTap: u.isEmpty ? null : () => _apri(u['verifica_id'], u['versioni']),
      child: Padding(
        padding: const EdgeInsets.all(8),
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          if (u.isNotEmpty)
            Text(
              trovate == 0 ? 'nessuna' : '$nuove nuove / $trovate',
              style: tema.textTheme.titleSmall?.copyWith(color: colore),
              textAlign: TextAlign.center,
            )
          else if (!inCorso && controllo['stato'] != 'errore')
            Text('non eseguito', style: tema.textTheme.bodySmall),
          if (u['parziale'] == true) Text('solo fra gli elementi cambiati', style: tema.textTheme.bodySmall, textAlign: TextAlign.center),
          if (u['troncato'] == true) Text('elenco troncato', style: tema.textTheme.bodySmall),
          if ((u['da_guardare'] as num? ?? 0) > 0) Text('${u['da_guardare']} da guardare', style: tema.textTheme.bodySmall),
          if (u['data'] != null) Text(dataOra(u['data']), style: tema.textTheme.bodySmall),
          if (propri.isNotEmpty || gemelle) Text(criteriInParole(m, c), style: tema.textTheme.bodySmall, textAlign: TextAlign.center),
          if (inCorso)
            Padding(
              padding: const EdgeInsets.only(top: 4),
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                const SizedBox(width: 12, height: 12, child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'In corso')),
                const SizedBox(width: 6),
                Flexible(child: Text(controllo['stato'] == 'in_coda' ? 'in coda' : 'in corso', style: tema.textTheme.bodySmall)),
              ]),
            ),
          if (controllo['stato'] == 'errore')
            Text('Non riuscito: ${testoDi(controllo['errore'])}',
                style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.error), textAlign: TextAlign.center),
          if (controllo['controlli'] case final num n when n > 0)
            TextButton.icon(
              key: ValueKey('storico-${c['id']}'),
              style: TextButton.styleFrom(visualDensity: VisualDensity.compact),
              onPressed: () => _storico(m, c),
              icon: const Icon(Icons.history, size: 16),
              label: const Text('Storico'),
            ),
        ]),
      ),
    );
  }
}

/// I controlli fatti per una coppia: data, quante in tutto, nuove e non più presenti. Si chiude con la verifica da aprire.
class _StoricoCoppia extends StatefulWidget {
  const _StoricoCoppia({required this.percorso, required this.titolo, required this.criteri});

  final String percorso;
  final String titolo;
  final String criteri;

  @override
  State<_StoricoCoppia> createState() => _StoricoCoppiaState();
}

class _StoricoCoppiaState extends State<_StoricoCoppia> {
  late Future<List<Riga>> _controlli = _leggi();

  Future<List<Riga>> _leggi() async => elencoDi(await apiDi(context).get(widget.percorso), 'controlli');

  static Object? _data(Riga v) => v['finita_il'] ?? v['creato_il'];
  static Riga _r(Object? v) => oggettoDi(oggettoDi(v)['riepilogo']);

  static String _numeri(Riga v) => switch (v['stato']) {
        'in_coda' => 'in coda',
        'in_corso' => 'in corso',
        'errore' => 'non riuscito: ${testoDi(v['errore'])}',
        _ => [
            '${_r(v)['trovati'] ?? 0} in tutto',
            '${_r(v)['nuovi'] ?? _r(v)['trovati'] ?? 0} nuove',
            if (_r(v)['spariti'] != null) '${_r(v)['spariti']} non ci sono più',
            if (_r(v)['parziale'] == true) 'solo fra gli elementi cambiati',
          ].join(' · '),
      };

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Storico dei controlli'),
        insetPadding: const EdgeInsets.all(16),
        content: SizedBox(
          width: 520,
          height: 420,
          child: Caricamento<List<Riga>>(
            future: _controlli,
            riprova: () => setState(() {
              _controlli = _leggi();
            }),
            builder: (context, righe) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Text(widget.titolo, style: Theme.of(context).textTheme.titleSmall),
              Text(widget.criteri, style: Theme.of(context).textTheme.bodySmall),
              Align(
                alignment: Alignment.centerLeft,
                child: ScaricaTabella.mappe(titolo: 'Storico ${widget.titolo}', compatto: true, elenco: righe, colonne: {
                  'Data': (v) => _data(oggettoDi(v)),
                  'Interferenze': (v) => _r(v)['trovati'],
                  'Nuove': (v) => _r(v)['nuovi'] ?? _r(v)['trovati'],
                  'Non ci sono più': (v) => _r(v)['spariti'],
                  'Solo fra gli elementi cambiati': (v) => _r(v)['parziale'] == true ? 'sì' : 'no',
                  'Stato': (v) => testoDi(v['stato']).replaceAll('_', ' '),
                  'Avviato da': 'creato_da',
                }),
              ),
              Expanded(
                child: ListView(children: [
                  for (final v in righe)
                    ListTile(
                      key: ValueKey('controllo-${v['id']}'),
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text(dataOra(_data(v))),
                      subtitle: Text([_numeri(v), if (v['origine'] == 'automazione') 'avviato da solo'].join(' · ')),
                      trailing: v['stato'] == 'pronto' ? const Icon(Icons.chevron_right) : null,
                      onTap: v['stato'] == 'pronto' ? () => Navigator.pop(context, v) : null,
                    ),
                ]),
              ),
            ]),
          ),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi'))],
      );
}

/// Vero se [c] è una coppia fra i gruppi [a] e [b], in qualunque ordine.
bool stessaCoppia(Riga c, String a, String b) => {'${c['a']}', '${c['b']}'}.containsAll({a, b}) && (c['a'] == c['b']) == (a == b);

String nomeCoppia(Riga c) {
  String nome(String k) => testoDi(c[k]).isEmpty ? 'gruppo eliminato' : testoDi(c[k]);
  return c['a'] == c['b'] ? '${nome('titolo_a')} con sé stesso' : '${nome('titolo_a')} / ${nome('titolo_b')}';
}

/// «Elementi che si compenetrano, oltre 10 mm»: i criteri della matrice, o quelli propri della coppia [c].
String criteriInParole(Riga m, [Riga c = const {}]) {
  Object? v(String k) => c[k] ?? m[k];
  String mm(Object? n) => n is num ? n.toStringAsFixed(1).replaceAll('.', ',').replaceFirst(RegExp(r',0$'), '') : '';
  return '${tipiClash[v('tipo')] ?? v('tipo')}, ${v('tipo') == 'distanza' ? 'a meno di ${mm(v('distanza_mm'))} mm' : 'tolleranza ${mm(v('tolleranza_mm'))} mm'}';
}

/// Una matrice nuova o da modificare: i gruppi, le coppie fra loro e i criteri, comuni o di una coppia sola.
Future<bool> apriModuloMatrice(BuildContext context, List<Riga> gruppi, [Riga dati = const {}]) async {
  final api = apiDi(context);
  final stato = context.read<StatoBim>();
  String testo(Object? n) => n is num ? '$n'.replaceFirst(RegExp(r'\.0$'), '').replaceAll('.', ',') : '';
  double? numero(TextEditingController c) => double.tryParse(c.text.trim().replaceAll(',', '.'));
  final titolo = TextEditingController(text: testoDi(dati['titolo']));
  final tolleranza = TextEditingController(text: dati.isEmpty ? '10' : testo(dati['tolleranza_mm']));
  final distanza = TextEditingController(text: dati.isEmpty ? '50' : testo(dati['distanza_mm']));
  var tipo = '${dati['tipo'] ?? 'rigido'}';
  var condivisa = dati['condivisa'] == true;
  final coppie = elencoDi(dati['coppie']);
  // i gruppi personali di altri, che nell'elenco non ci sono, si vedono dalle coppie
  final nomi = {
    for (final c in coppie) ...{'${c['a']}': testoDi(c['titolo_a']), '${c['b']}': testoDi(c['titolo_b'])},
    for (final g in gruppi) '${g['id']}': testoDi(g['titolo']),
  };
  final scelti = {for (final c in coppie) ...{'${c['a']}', '${c['b']}'}};
  return apriModulo(
    context,
    titolo: dati.isEmpty ? 'Nuova matrice' : 'Modifica la matrice',
    larghezza: 680,
    contenuto: (context, aggiorna) {
      final tema = Theme.of(context);
      final ordine = [for (final id in nomi.keys) if (scelti.contains(id)) id];
      final comuni = {'tipo': tipo, 'tolleranza_mm': numero(tolleranza), 'distanza_mm': numero(distanza)};
      Widget riga(String a, String b) {
        final sue = [for (final c in coppie) if (stessaCoppia(c, a, b)) c];
        final liberi = [for (final t in tipiClash.keys) if (!sue.any((c) => (c['tipo'] ?? tipo) == t)) t];
        bool propri(Riga c) => c['tipo'] != null || c['tolleranza_mm'] != null || c['distanza_mm'] != null;
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          CheckboxListTile(
            key: ValueKey('coppia-$a-$b'),
            dense: true,
            contentPadding: EdgeInsets.zero,
            controlAffinity: ListTileControlAffinity.leading,
            title: Text(a == b ? '${nomi[a]} con sé stesso' : '${nomi[a]} / ${nomi[b]}'),
            value: sue.isNotEmpty,
            onChanged: (v) => aggiorna(() => v == true ? coppie.add({'a': a, 'b': b}) : coppie.removeWhere((x) => stessaCoppia(x, a, b))),
          ),
          for (final (i, c) in sue.indexed)
            Padding(
              padding: const EdgeInsets.only(left: 32),
              child: Row(children: [
                Expanded(
                  child: Text('${criteriInParole(comuni, c)}${propri(c) ? '' : ' (come la matrice)'}', style: tema.textTheme.bodySmall),
                ),
                IconButton(
                  key: ValueKey('criteri-$a-$b-$i'),
                  tooltip: 'Criteri di questo controllo',
                  icon: Icon(Icons.tune, size: 20, color: propri(c) ? tema.colorScheme.primary : null),
                  onPressed: () async {
                    if (await _criteriPropri(context, c, tipo)) aggiorna(() {});
                  },
                ),
                if (sue.length > 1)
                  IconButton(
                    key: ValueKey('togli-$a-$b-$i'),
                    tooltip: 'Togli questo controllo',
                    icon: const Icon(Icons.close, size: 20),
                    onPressed: () => aggiorna(() => coppie.removeWhere((x) => identical(x, c))),
                  ),
              ]),
            ),
          if (sue.isNotEmpty && liberi.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(left: 24),
              child: Align(
                alignment: Alignment.centerLeft,
                child: TextButton.icon(
                  key: ValueKey('altro-$a-$b'),
                  onPressed: () async {
                    final nuova = <String, dynamic>{'a': a, 'b': b, 'tipo': liberi.first};
                    if (await _criteriPropri(context, nuova, tipo)) aggiorna(() => coppie.insert(coppie.indexOf(sue.last) + 1, nuova));
                  },
                  icon: const Icon(Icons.add, size: 16),
                  label: const Text('Un altro controllo'),
                ),
              ),
            ),
        ]);
      }

      return LiberaAllaFine([titolo, tolleranza, distanza],
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(
              key: const ValueKey('matrice-titolo'),
              controller: titolo,
              decoration: const InputDecoration(labelText: 'Nome della matrice', isDense: true),
            ),
            const SizedBox(height: 12),
            CriteriClash(tipo: tipo, tolleranza: tolleranza, distanza: distanza, onTipo: (t) => aggiorna(() => tipo = t)),
            const SizedBox(height: 12),
            Text('Gruppi', style: tema.textTheme.titleSmall),
            const SizedBox(height: 4),
            Wrap(spacing: 6, runSpacing: 4, children: [
              for (final g in nomi.entries)
                FilterChip(
                  key: ValueKey('matrice-gruppo-${g.key}'),
                  label: Text(g.value.isEmpty ? 'gruppo eliminato' : g.value),
                  selected: scelti.contains(g.key),
                  onSelected: (v) => aggiorna(() {
                    if (v) {
                      // un gruppo nuovo si prova con tutti gli altri; con sé stesso si sceglie a parte
                      for (final altro in scelti) {
                        coppie.add({'a': altro, 'b': g.key});
                      }
                      scelti.add(g.key);
                    } else {
                      scelti.remove(g.key);
                      coppie.removeWhere((c) => '${c['a']}' == g.key || '${c['b']}' == g.key);
                    }
                  }),
                ),
            ]),
            if (ordine.isNotEmpty) ...[
              const SizedBox(height: 12),
              Text(coppie.length == 1 ? 'Un controllo' : '${coppie.length} controlli', style: tema.textTheme.titleSmall),
              for (final (i, a) in ordine.indexed)
                for (final b in ordine.skip(i)) riga(a, b),
            ],
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: const Text('Condivisa con gli altri utenti'),
              value: condivisa,
              onChanged: (v) => aggiorna(() => condivisa = v),
            ),
          ]));
    },
    salva: () async {
      if (titolo.text.trim().isEmpty) throw 'Scrivi il nome della matrice.';
      if (coppie.isEmpty) throw 'Scegli almeno una coppia di gruppi da controllare.';
      final t = numero(tolleranza), d = numero(distanza);
      if (t == null || t < 0) throw 'La tolleranza è un numero di millimetri.';
      if (tipo == 'distanza' && (d == null || d <= 0)) throw 'La distanza è un numero di millimetri maggiore di zero.';
      final viste = <String>{};
      for (final c in coppie) {
        final gruppi = ['${c['a']}', '${c['b']}']..sort();
        final suo = '${c['tipo'] ?? tipo}';
        if (!viste.add('${gruppi.join('|')}|$suo')) {
          final nome = c['a'] == c['b'] ? '${nomi['${c['a']}']} con sé stesso' : '${nomi['${c['a']}']} / ${nomi['${c['b']}']}';
          throw '$nome: ci sono due controlli «${tipiClash[suo]}». Cambiane uno o toglilo.';
        }
        if (suo == 'distanza' && ((c['distanza_mm'] as num?) ?? d ?? 0) <= 0) throw 'Per cercare gli elementi troppo vicini serve una distanza maggiore di zero.';
      }
      final corpo = {
        'titolo': titolo.text.trim(), 'condivisa': condivisa, 'sede_id': dati['sede_id'] ?? stato.sede?['id'], 'tipo': tipo, 'tolleranza_mm': t,
        'distanza_mm': d ?? 0,
        'coppie': [
          for (final c in coppie) {for (final k in const ['id', 'a', 'b', 'tipo', 'tolleranza_mm', 'distanza_mm']) if (c[k] != null) k: c[k]},
        ],
      }; // fmt: skip
      if (dati.isEmpty) {
        await api.post('$percorsoBim/matrici', corpo);
      } else {
        await api.patch('$percorsoBim/matrici/${dati['id']}', corpo);
      }
    },
  );
}

/// Tipo, tolleranza e distanza di una coppia: vuoti valgono quelli della matrice.
Future<bool> _criteriPropri(BuildContext context, Riga c, String tipoMatrice) {
  String testo(Object? n) => n is num ? '$n'.replaceFirst(RegExp(r'\.0$'), '').replaceAll('.', ',') : '';
  final tolleranza = TextEditingController(text: testo(c['tolleranza_mm']));
  final distanza = TextEditingController(text: testo(c['distanza_mm']));
  var tipo = c['tipo'] as String?;
  return apriModulo(
    context,
    titolo: 'Criteri di questo controllo',
    etichettaSalva: 'Fatto',
    larghezza: 460,
    contenuto: (context, aggiorna) => LiberaAllaFine([tolleranza, distanza],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          SceltaBim(etichetta: 'Che cosa cercare', tutti: 'Come la matrice', valore: tipo, voci: tipiClash, onCambia: (v) => aggiorna(() => tipo = v)),
          const SizedBox(height: 12),
          TextField(
            controller: tolleranza,
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: const InputDecoration(labelText: 'Tolleranza (mm)', helperText: 'Vuota: quella della matrice', isDense: true),
          ),
          if ((tipo ?? tipoMatrice) == 'distanza') ...[
            const SizedBox(height: 12),
            TextField(
              controller: distanza,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: const InputDecoration(labelText: 'Distanza (mm)', helperText: 'Vuota: quella della matrice', isDense: true),
            ),
          ],
        ])),
    salva: () async {
      double? leggi(TextEditingController t, String nome) {
        if (t.text.trim().isEmpty) return null;
        final n = double.tryParse(t.text.trim().replaceAll(',', '.'));
        if (n == null || n < 0) throw '$nome: serve un numero di millimetri.';
        return n;
      }

      final t = leggi(tolleranza, 'Tolleranza'), d = leggi(distanza, 'Distanza');
      c['tipo'] = tipo;
      c['tolleranza_mm'] = t;
      c['distanza_mm'] = d;
    },
  );
}

/// I criteri comuni della matrice.
class CriteriClash extends StatelessWidget {
  const CriteriClash({super.key, required this.tipo, required this.tolleranza, required this.distanza, required this.onTipo});

  final String tipo;
  final TextEditingController tolleranza;
  final TextEditingController distanza;
  final ValueChanged<String> onTipo;

  @override
  Widget build(BuildContext context) => Wrap(spacing: 8, runSpacing: 12, children: [
        SceltaBim(etichetta: 'Che cosa cercare', larghezza: 290, valore: tipo, voci: tipiClash, onCambia: (v) => onTipo(v ?? tipo)),
        for (final (nome, c) in [('Tolleranza (mm)', tolleranza), if (tipo == 'distanza') ('Distanza minima (mm)', distanza)])
          SizedBox(
            width: 160,
            child: TextField(
              key: ValueKey('matrice-$nome'),
              controller: c,
              keyboardType: const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(labelText: nome, isDense: true),
            ),
          ),
      ]);
}
