import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'comuni_bim.dart';

const _radice = '$percorsoBim/ontologia/classi';
const _nomiSistema = {'ifc': 'IFC', 'bsdd': 'bSDD', 'altro': 'File'};

/// Configurazione → Classi openBIM: gli elenchi disponibili (IFC incluso in AURA, dizionari di bSDD, file), l'albero, la
/// ricerca e la scheda di una classe con i suoi Pset.
class ClassiOpenBim extends StatefulWidget {
  const ClassiOpenBim({super.key});

  @override
  State<ClassiOpenBim> createState() => _ClassiOpenBimState();
}

class _ClassiOpenBimState extends State<ClassiOpenBim> {
  List<Riga>? _sistemi;
  Object? _errore;
  Riga? _scelto;
  final _q = TextEditingController();
  String _cercato = '';
  int _giro = 0;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  static String _chiave(Riga s) => '${s['sistema']}|${s['versione']}';

  Future<void> _carica({String? scegli}) async {
    try {
      final s = elencoDi(await apiDi(context).get('$_radice/sistemi'), 'sistemi');
      if (!mounted) return;
      setState(() {
        _sistemi = s;
        _errore = null;
        final voluto = scegli ?? (_scelto == null ? null : _chiave(_scelto!));
        _scelto = s.where((x) => _chiave(x) == voluto).firstOrNull ??
            s.where((x) => x['versione'] == 'IFC4X3').firstOrNull ??
            s.firstOrNull;
        _giro++;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _esito(Object? r) {
    final e = oggettoDi(r);
    final avvisi = vociDi(e['avvisi']);
    mostraMessaggio(context, '${e['lette'] ?? 0} classi lette: ${e['aggiunte'] ?? 0} aggiunte, ${e['aggiornate'] ?? 0} aggiornate, '
        '${e['tolte'] ?? 0} tolte.${avvisi.isEmpty ? '' : ' Avvisi: ${avvisi.take(3).join('; ')}'}');
    _carica(scegli: '${e['sistema']}|${e['versione']}');
  }

  Future<void> _importaFile() async {
    final f = await scegliFile(const ['json', 'csv', 'tsv', 'txt']);
    if (f == null || !mounted) return;
    try {
      final r = await apiDi(context)
          .postMultipart('$_radice/importa', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name);
      if (mounted) _esito(r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _importaIfc(String versione) async {
    try {
      final r = await apiDi(context).post('$_radice/importa', {'versione_ifc': versione});
      if (mounted) _esito(r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// bSDD: per indirizzo (dizionario o classe) o cercando una classe per nome.
  Future<void> _importaBsdd() async {
    final uri = TextEditingController();
    final q = TextEditingController();
    final api = apiDi(context);
    var trovate = <Riga>[];
    String? stato;
    Object? esito;
    final ok = await apriModulo(
      context,
      titolo: 'Importa da bSDD',
      etichettaSalva: 'Importa',
      contenuto: (context, aggiorna) {
        Future<void> cerca() async {
          aggiorna(() => stato = 'Ricerca in corso…');
          try {
            final r = elencoDi(await api.get('$_radice/bsdd', query: {'q': q.text.trim()}), 'risultati');
            if (!context.mounted) return;
            aggiorna(() {
              trovate = r;
              stato = r.isEmpty ? 'Nessuna classe trovata.' : null;
            });
          } catch (e) {
            if (context.mounted) aggiorna(() => stato = '$e');
          }
        }

        return LiberaAllaFine([uri, q],
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              const Text('bSDD è il dizionario pubblico di buildingSMART: AURA gli manda solo l\'indirizzo o le parole cercate.'),
              const SizedBox(height: 12),
              TextField(
                key: const ValueKey('bsdd-uri'),
                controller: uri,
                decoration: const InputDecoration(
                  labelText: 'Indirizzo (URI) del dizionario o della classe',
                  hintText: 'https://identifier.buildingsmart.org/uri/…',
                  isDense: true,
                ),
              ),
              const SizedBox(height: 16),
              TextField(
                controller: q,
                onSubmitted: (_) => cerca(),
                decoration: InputDecoration(
                  labelText: 'Oppure cerca una classe per nome',
                  isDense: true,
                  suffixIcon: IconButton(tooltip: 'Cerca in bSDD', icon: const Icon(Icons.search), onPressed: cerca),
                ),
              ),
              if (stato != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(stato!)),
              for (final c in trovate)
                ListTile(
                  dense: true,
                  selected: uri.text == c['uri'],
                  title: Text('${c['nome'] ?? c['codice']}'),
                  subtitle: Text([testoDi(c['dizionario']), testoDi(c['codice'])].where((x) => x.isNotEmpty).join(' · ')),
                  onTap: () => aggiorna(() => uri.text = testoDi(c['uri'])),
                ),
            ]));
      },
      salva: () async {
        if (uri.text.trim().isEmpty) throw 'Scrivi l\'indirizzo o scegli una classe trovata.';
        esito = await api.post('$_radice/importa', {'uri': uri.text.trim()});
      },
    );
    if (ok && mounted) _esito(esito);
  }

  Future<void> _elimina(Riga s) async {
    if (!await conferma(context, 'Togliere ${_nomiSistema[s['sistema']]} ${s['versione']}?',
        'Le ${s['classi']} classi importate non si vedranno più; l\'ontologia dell\'ente resta com\'è.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('$_radice?sistema=${Uri.encodeQueryComponent('${s['sistema']}')}'
          '&versione=${Uri.encodeQueryComponent('${s['versione']}')}');
      _scelto = null;
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final sistemi = _sistemi;
    if (sistemi == null) {
      return _errore == null
          ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
          : RiquadroAvviso(icona: Icons.error_outline, errore: true, titolo: 'Classi non disponibili', righe: ['$_errore'],
              azioni: [TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova'))]);
    }
    final s = _scelto;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 12, 4),
        child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SceltaBim(
            etichetta: 'Elenco',
            larghezza: 260,
            valore: s == null ? null : _chiave(s),
            voci: {for (final x in sistemi) _chiave(x): '${x['sistema'] == 'ifc' ? '' : '${_nomiSistema[x['sistema']]} '}${x['versione']} (${x['classi']})'},
            onCambia: (v) => setState(() {
              _scelto = sistemi.where((x) => _chiave(x) == v).firstOrNull;
              _giro++;
            }),
          ),
          SizedBox(
            width: 260,
            child: TextField(
              key: const ValueKey('classi-cerca'),
              controller: _q,
              textInputAction: TextInputAction.search,
              onSubmitted: (v) => setState(() => _cercato = v.trim()),
              decoration: InputDecoration(
                labelText: 'Cerca per codice o nome',
                isDense: true,
                prefixIcon: const Icon(Icons.search),
                suffixIcon: _cercato.isEmpty
                    ? null
                    : IconButton(
                        tooltip: 'Torna all\'albero',
                        icon: const Icon(Icons.clear),
                        onPressed: () => setState(() {
                          _q.clear();
                          _cercato = '';
                        }),
                      ),
              ),
            ),
          ),
          AzioneModifica(
            child: PopupMenuButton<String>(
              key: const ValueKey('classi-importa'),
              tooltip: 'Importa classi',
              onSelected: (v) => switch (v) {
                'bsdd' => _importaBsdd(),
                'file' => _importaFile(),
                _ => _importaIfc(v),
              },
              itemBuilder: (_) => const [
                PopupMenuItem(value: 'IFC4', child: Text('IFC4 nel database')),
                PopupMenuItem(value: 'IFC4X3', child: Text('IFC4X3 nel database')),
                PopupMenuItem(value: 'bsdd', child: Text('Da bSDD…')),
                PopupMenuItem(value: 'file', child: Text('Da un file JSON o CSV…')),
              ],
              child: IgnorePointer(
                child: OutlinedButton.icon(onPressed: () {}, icon: const Icon(Icons.upload_file), label: const Text('Importa')),
              ),
            ),
          ),
          if (s != null && s['origine'] == 'importato')
            AzioneModifica(
              child: IconButton(tooltip: 'Togli questo elenco', icon: const IconaElimina(), onPressed: () => _elimina(s)),
            ),
        ]),
      ),
      Expanded(
        child: s == null
            ? const Center(child: Text('Nessun elenco di classi.'))
            : ListView(
                key: ValueKey('$_giro-$_cercato'),
                padding: const EdgeInsets.only(bottom: 16),
                children: [_Ramo(sistema: s, q: _cercato)],
              ),
      ),
    ]);
  }
}

/// Le classi figlie di [padre] (o quelle trovate con [q]); ogni classe con figlie si apre leggendole dal server.
class _Ramo extends StatefulWidget {
  const _Ramo({required this.sistema, this.padre, this.q = ''});

  final Riga sistema;
  final String? padre;
  final String q;

  @override
  State<_Ramo> createState() => _RamoState();
}

class _RamoState extends State<_Ramo> {
  final List<Riga> _classi = [];
  int _totale = 0;
  int _pagina = 0;
  bool _carico = false;
  Object? _errore;
  final Set<String> _aperte = {};

  @override
  void initState() {
    super.initState();
    _altre();
  }

  Future<void> _altre() async {
    setState(() {
      _carico = true;
      _errore = null;
    });
    try {
      final r = oggettoDi(await apiDi(context).get(_radice, query: {
        'sistema': '${widget.sistema['sistema']}',
        'versione': '${widget.sistema['versione']}',
        'q': widget.q,
        'padre': widget.padre ?? '',
        'pagina': '${_pagina + 1}',
      }));
      if (!mounted) return;
      setState(() {
        _pagina++;
        _classi.addAll(elencoDi(r['classi']));
        _totale = (r['totale'] as num?)?.toInt() ?? _classi.length;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _carico = false);
    }
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        for (final c in _classi) ..._voce(context, c),
        if (_carico) const Padding(padding: EdgeInsets.all(8), child: LinearProgressIndicator(semanticsLabel: 'Caricamento delle classi')),
        if (_errore != null) ListTile(title: Text('$_errore'), trailing: TextButton(onPressed: _altre, child: const Text('Riprova'))),
        if (!_carico && _errore == null && _classi.isEmpty)
          const Padding(padding: EdgeInsets.all(16), child: Text('Nessuna classe trovata.')),
        if (!_carico && _classi.isNotEmpty && _classi.length < _totale)
          TextButton(onPressed: _altre, child: Text('Mostra altre (${_totale - _classi.length})')),
      ]);

  List<Widget> _voce(BuildContext context, Riga c) {
    final codice = '${c['codice']}';
    final figlie = widget.q.isEmpty ? (c['figlie'] as num?)?.toInt() ?? 0 : 0;
    final aperta = _aperte.contains(codice);
    final nome = testoDi(c['nome_it']).isNotEmpty ? testoDi(c['nome_it']) : testoDi(c['nome']);
    return [
      ListTile(
        key: ValueKey('classe-$codice'),
        dense: true,
        contentPadding: const EdgeInsets.symmetric(horizontal: 12),
        leading: figlie == 0
            ? const SizedBox(width: 40)
            : IconButton(
                tooltip: aperta ? 'Chiudi $codice' : 'Apri $codice',
                icon: Icon(aperta ? Icons.expand_more : Icons.chevron_right),
                onPressed: () => setState(() => aperta ? _aperte.remove(codice) : _aperte.add(codice)),
              ),
        title: Text(nome == codice || nome.isEmpty ? codice : '$codice – $nome'),
        subtitle: widget.q.isNotEmpty && testoDi(c['padre']).isNotEmpty ? Text('sotto ${c['padre']}') : null,
        trailing: figlie == 0 ? null : Text('$figlie'),
        onTap: () => _scheda(context, codice),
      ),
      if (aperta)
        Padding(padding: const EdgeInsets.only(left: 16), child: _Ramo(sistema: widget.sistema, padre: codice)),
    ];
  }

  Future<void> _scheda(BuildContext context, String codice) => apriModulo(
        context,
        titolo: codice,
        larghezza: 680,
        contenuto: (context, _) => _SchedaClasse(sistema: widget.sistema, codice: codice),
      );
}

class _SchedaClasse extends StatefulWidget {
  const _SchedaClasse({required this.sistema, required this.codice});

  final Riga sistema;
  final String codice;

  @override
  State<_SchedaClasse> createState() => _SchedaClasseState();
}

class _SchedaClasseState extends State<_SchedaClasse> {
  late Future<Riga> _dati = _leggi();

  Future<Riga> _leggi() async => oggettoDi(await apiDi(context).get('$_radice/scheda', query: {
        'sistema': '${widget.sistema['sistema']}',
        'versione': '${widget.sistema['versione']}',
        'codice': widget.codice,
      }));

  @override
  Widget build(BuildContext context) => Caricamento<Riga>(
        future: _dati,
        riprova: () => setState(() {
          _dati = _leggi();
        }),
        builder: (context, c) {
          final tema = Theme.of(context);
          final dati = oggettoDi(c['dati']);
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text([testoDi(c['nome_it']), testoDi(c['nome'])].where((x) => x.isNotEmpty && x != widget.codice).toSet().join(' · ')),
            if (vociDi(c['antenate']).isNotEmpty)
              Text('Gerarchia: ${vociDi(c['antenate']).reversed.join(' › ')}', style: tema.textTheme.bodySmall),
            if (testoDi(dati['descrizione']).isNotEmpty)
              Padding(padding: const EdgeInsets.only(top: 8), child: Text(testoDi(dati['descrizione']))),
            if (dati['astratta'] == true) const Text('Classe astratta: nei modelli compaiono le sue figlie.'),
            if (vociDi(dati['tipi']).isNotEmpty)
              Padding(padding: const EdgeInsets.only(top: 8), child: Text('Tipi predefiniti: ${vociDi(dati['tipi']).join(', ')}')),
            if (testoDi(c['uri']).isNotEmpty)
              Padding(padding: const EdgeInsets.only(top: 8), child: SelectableText(testoDi(c['uri']), style: tema.textTheme.bodySmall)),
            for (final p in elencoDi(c['pset']))
              ExpansionTile(
                tilePadding: EdgeInsets.zero,
                shape: const Border(),
                title: Text(testoDi(p['nome'])),
                subtitle: Text('da ${p['da']}${testoDi(p['tipo']).isEmpty ? '' : ', solo ${p['tipo']}'}'),
                children: [
                  for (final x in _proprieta(p['proprieta'])) ListTile(dense: true, title: Text(x.$1), trailing: Text(x.$2)),
                ],
              ),
            if (elencoDi(dati['proprieta']).isNotEmpty) ...[
              const SizedBox(height: 8),
              Text('Proprietà', style: tema.textTheme.titleSmall),
              for (final p in elencoDi(dati['proprieta']))
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  title: Text('${p['etichetta'] ?? p['nome']}'),
                  subtitle: Text([testoDi(p['pset']), testoDi(p['tipo'])].where((x) => x.isNotEmpty).join(' · ')),
                ),
            ],
            if (testoDi(dati['licenza']).isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text('Licenza: ${dati['licenza']}${testoDi(dati['titolare']).isEmpty ? '' : ' (${dati['titolare']})'}',
                    style: tema.textTheme.bodySmall),
              ),
          ]);
        },
      );

  /// Le proprietà di un Pset: {nome: tipo} o elenco.
  static List<(String, String)> _proprieta(Object? v) => v is Map
      ? [for (final e in v.entries) ('${e.key}', testoDi(e.value is Map ? (e.value as Map)['tipo'] : e.value))]
      : [for (final x in vociDi(v)) x is Map ? ('${x['nome']}', testoDi(x['tipo'])) : x is List && x.isNotEmpty ? ('${x.first}', x.length > 1 ? '${x[1]}' : '') : ('$x', '')];
}
