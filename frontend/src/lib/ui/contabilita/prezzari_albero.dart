import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../scarica_tabella.dart';
import 'prezzari_comune.dart';
import 'prezzari_ricerca.dart';

/// Contabilità → Prezzari → Categorie: tutti i prezzari, anche superati, come albero: Regione → edizione → categorie; a destra le
/// voci della categoria scelta. Le edizioni superate restano: servono ai contratti che le hanno.
class AlberoPrezzariPagina extends StatefulWidget {
  const AlberoPrezzariPagina({super.key, this.stato});

  /// Quello della pagina Prezzari; senza, i prezzari si leggono qui.
  final StatoPrezzari? stato;

  @override
  State<AlberoPrezzariPagina> createState() => _AlberoPrezzariPaginaState();
}

/// Un ramo dell'albero: una Regione ([prezzario] null), un'edizione ([percorso] null) o una categoria.
class _Ramo {
  const _Ramo(this.chiave, this.nome, this.livello, {this.prezzario, this.percorso, this.voci, this.apribile = true});

  final String chiave, nome;
  final int livello;
  final Dati? prezzario;
  final String? percorso;
  final int? voci;
  final bool apribile;
}

class _AlberoPrezzariPaginaState extends State<AlberoPrezzariPagina> {
  late final StatoPrezzari _stato;
  final _aperti = <String>{};
  final _capitoli = <String, List<Dati>>{};
  final _errori = <String, String>{};
  final _filtro = TextEditingController();
  _Ramo? _scelto;
  bool _tutti = false;

  @override
  void initState() {
    super.initState();
    _stato = widget.stato ?? StatoPrezzari(context.read<ApiClient>());
    (widget.stato?.prezzari == null ? (widget.stato == null ? _stato.carica() : _pronti()) : Future<void>.value()).then((_) {
      if (!mounted) return;
      // aperta la Regione dell'edizione più recente
      final primo = _elenco.firstOrNull;
      setState(() {
        if (primo != null) _aperti.add('r:${_regione(primo)}');
      });
    });
  }

  /// La pagina Prezzari li sta già leggendo.
  Future<void> _pronti() {
    final fatto = Completer<void>();
    void ascolta() {
      if (_stato.prezzari == null && _stato.errore == null || fatto.isCompleted) return;
      _stato.removeListener(ascolta);
      fatto.complete();
    }

    _stato.addListener(ascolta);
    return fatto.future;
  }

  @override
  void dispose() {
    if (widget.stato == null) _stato.dispose();
    _filtro.dispose();
    super.dispose();
  }

  List<Dati> get _elenco => [for (final p in _stato.prezzari ?? const <Dati>[]) if (_tutti || p['tipo'] == 'regionale') p];

  static String _regione(Dati p) => p['tipo'] == 'regionale' ? vuoto('${p['territorio'] ?? ''}') ?? 'Regione non indicata' : 'Elenchi dei contratti e altri';

  Future<void> _caricaCapitoli(String id) async {
    if (_capitoli.containsKey(id)) return;
    try {
      final r = await _stato.api.get('$basePrezzari/$id/capitoli') as Dati;
      if (mounted) {
        setState(() {
          _capitoli[id] = (r['capitoli'] as List).cast<Dati>();
          _errori.remove(id);
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errori[id] = '$e');
    }
  }

  void _apri(_Ramo r) {
    setState(() => _aperti.contains(r.chiave) ? _aperti.remove(r.chiave) : _aperti.add(r.chiave));
    if (r.prezzario != null && _aperti.contains(r.chiave)) unawaited(_caricaCapitoli('${r.prezzario!['id']}'));
  }

  void _scegli(_Ramo r) {
    if (r.prezzario == null) return _apri(r);
    setState(() => _scelto = r);
    if (r.apribile && !_aperti.contains(r.chiave)) _apri(r);
  }

  /// I rami visibili. Con un filtro: le categorie che lo contengono, con quelle che le comprendono.
  List<_Ramo> get _rami {
    final out = <_Ramo>[];
    final f = _filtro.text.trim().toLowerCase();
    final regioni = <String, List<Dati>>{};
    for (final p in _elenco) {
      regioni.putIfAbsent(_regione(p), () => []).add(p);
    }
    for (final nome in regioni.keys.toList()..sort()) {
      final edizioni = regioni[nome]!;
      out.add(_Ramo('r:$nome', nome, 0));
      if (!_aperti.contains('r:$nome')) continue;
      for (final p in edizioni) {
        final id = '${p['id']}', chiave = 'p:$id';
        out.add(_Ramo(chiave, nomePrezzario(p), 1, prezzario: p, voci: p['numero_voci'] as int?));
        if (!_aperti.contains(chiave)) continue;
        final capitoli = _capitoli[id];
        if (capitoli == null) continue;
        final percorsi = [for (final c in capitoli) '${c['percorso']}'];
        final trovati = f.isEmpty
            ? null
            : {
                for (final c in capitoli)
                  if ('${c['nome']}'.toLowerCase().contains(f)) '${c['percorso']}',
              };
        for (final (i, c) in capitoli.indexed) {
          final percorso = percorsi[i];
          final figli = i + 1 < percorsi.length && percorsi[i + 1].startsWith('$percorso > ');
          final padri = percorso.split(' > ');
          final visibile = trovati == null
              ? [for (var n = 1; n < padri.length; n++) padri.take(n).join(' > ')].every((x) => _aperti.contains('c:$id:$x'))
              : trovati.any((t) => t == percorso || t.startsWith('$percorso > '));
          if (visibile) {
            out.add(_Ramo('c:$id:$percorso', '${c['nome']}', 2 + (c['livello'] as int), prezzario: p, percorso: percorso, voci: c['voci'] as int?, apribile: figli && trovati == null));
          }
        }
      }
    }
    return out;
  }

  Widget _riga(_Ramo r) {
    final tema = Theme.of(context);
    final aperto = _aperti.contains(r.chiave), scelto = r.chiave == _scelto?.chiave;
    final id = '${r.prezzario?['id']}';
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      Material(
        color: scelto ? tema.colorScheme.secondaryContainer : Colors.transparent,
        child: InkWell(
          key: ValueKey('ramo-${r.chiave}'),
          onTap: () => _scegli(r),
          child: Padding(
            padding: EdgeInsets.only(left: 4 + 18.0 * r.livello, right: 20),
            child: Row(children: [
              if (r.apribile)
                IconButton(
                  visualDensity: VisualDensity.compact,
                  icon: Icon(aperto ? Icons.expand_more : Icons.chevron_right),
                  tooltip: aperto ? 'Chiudi' : 'Apri',
                  onPressed: () => _apri(r),
                )
              else
                const SizedBox(width: 40, height: 40),
              Icon(r.prezzario == null ? Icons.map_outlined : r.percorso == null ? Icons.menu_book_outlined : (aperto && r.apribile ? Icons.folder_open_outlined : Icons.folder_outlined),
                  size: 18, color: tema.colorScheme.primary),
              const SizedBox(width: 8),
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.symmetric(vertical: 6),
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                    Text(r.nome, style: r.livello < 2 ? tema.textTheme.titleSmall : null),
                    if (r.prezzario != null && r.percorso == null && statoEdizione(r.prezzario!) != null) Text(statoEdizione(r.prezzario!)!, style: tema.textTheme.bodySmall),
                  ]),
                ),
              ),
              if (r.voci != null) Text('${r.voci}', style: tema.textTheme.bodySmall),
            ]),
          ),
        ),
      ),
      if (r.prezzario != null && r.percorso == null && aperto) ...[
        if (_errori[id] != null)
          Padding(padding: const EdgeInsets.only(left: 64), child: Text(_errori[id]!, style: TextStyle(color: tema.colorScheme.error)))
        else if (!_capitoli.containsKey(id))
          const LinearProgressIndicator()
        else if (_capitoli[id]!.isEmpty)
          Padding(padding: const EdgeInsets.fromLTRB(64, 4, 8, 8), child: Text('Il file importato non porta le categorie: le voci si vedono tutte insieme.', style: tema.textTheme.bodySmall)),
      ],
    ]);
  }

  Widget _albero() {
    final rami = _rami;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
        child: Row(children: [
          Expanded(
            child: TextField(
              key: const ValueKey('filtro-categorie'),
              controller: _filtro,
              onChanged: (_) => setState(() {}),
              decoration: InputDecoration(
                labelText: 'Filtra le categorie delle edizioni aperte',
                isDense: true,
                border: const OutlineInputBorder(),
                prefixIcon: const Icon(Icons.filter_list),
                suffixIcon: _filtro.text.isEmpty ? null : IconButton(icon: const Icon(Icons.clear), tooltip: 'Svuota', onPressed: () => setState(_filtro.clear)),
              ),
            ),
          ),
          IconButton(icon: const Icon(Icons.unfold_less), tooltip: 'Comprimi tutto', onPressed: () => setState(_aperti.clear)),
        ]),
      ),
      Padding(
        padding: const EdgeInsets.symmetric(horizontal: 12),
        child: Align(
          alignment: Alignment.centerLeft,
          child: FilterChip(label: const Text('Anche gli elenchi dei contratti'), selected: _tutti, onSelected: (v) => setState(() => _tutti = v)),
        ),
      ),
      Expanded(child: ListView.builder(key: const PageStorageKey('albero-prezzari'), itemCount: rami.length, itemBuilder: (_, i) => _riga(rami[i]))),
    ]);
  }

  Widget _voci({VoidCallback? indietro}) {
    final r = _scelto;
    if (r == null) {
      return const Center(child: Padding(padding: EdgeInsets.all(24), child: Text('Apri un\'edizione e scegli una categoria per vederne le voci.')));
    }
    return VociCategoria(key: ValueKey(r.chiave), stato: _stato, prezzario: r.prezzario!, percorso: r.percorso, indietro: indietro);
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: _stato,
        builder: (context, _) {
          if (_stato.prezzari == null) {
            return Center(child: _stato.errore == null ? const CircularProgressIndicator() : Text('${_stato.errore}'));
          }
          if (_elenco.isEmpty && !_tutti) {
            return const Center(
                child: Padding(padding: EdgeInsets.all(24), child: Text('Nessun prezzario regionale: importalo da «Elenco» (XML, Excel, OpenOffice, CSV o XPWE) o accendi la tua Regione in «Aggiornamenti».')));
          }
          return LayoutBuilder(builder: (context, spazio) {
            if (spazio.maxWidth >= 900) {
              return Row(children: [
                SizedBox(width: (spazio.maxWidth * 0.4).clamp(360, 560), child: _albero()),
                const VerticalDivider(width: 1),
                Expanded(child: _voci()),
              ]);
            }
            return _scelto == null ? _albero() : _voci(indietro: () => setState(() => _scelto = null));
          });
        },
      );
}

/// Le voci di una categoria (o di tutta l'edizione), con la ricerca al suo interno.
class VociCategoria extends StatefulWidget {
  const VociCategoria({super.key, required this.stato, required this.prezzario, this.percorso, this.indietro});

  final StatoPrezzari stato;
  final Dati prezzario;
  final String? percorso;
  final VoidCallback? indietro;

  @override
  State<VociCategoria> createState() => _VociCategoriaState();
}

class _VociCategoriaState extends State<VociCategoria> {
  final _testo = TextEditingController();
  Timer? _attesa;
  List<Dati> _voci = const [];
  int? _totale;
  Object? _errore;
  bool _lavoro = false;
  int _giro = 0;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    _testo.dispose();
    super.dispose();
  }

  Future<void> _carica({bool altre = false}) async {
    final giro = ++_giro;
    setState(() => _lavoro = true);
    try {
      final r = await widget.stato.api.get('$basePrezzari/voci', query: {
        'prezzario': '${widget.prezzario['id']}', 'capitolo': ?widget.percorso, 'q': _testo.text, 'n': '50', if (altre) 'da': '${_voci.length}', //
      }) as Dati;
      if (!mounted || giro != _giro) return;
      setState(() {
        _voci = [if (altre) ..._voci, ...(r['voci'] as List).cast<Dati>()];
        _totale = r['totale'] as int;
        _errore = null;
        _lavoro = false;
      });
    } catch (e) {
      if (mounted && giro == _giro) {
        setState(() {
          _errore = e;
          _lavoro = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    return ListView.builder(
      padding: const EdgeInsets.all(16),
      itemCount: _voci.length + 2,
      itemBuilder: (context, i) {
        if (i == 0) {
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (widget.indietro != null) TextButton.icon(onPressed: widget.indietro, icon: const Icon(Icons.arrow_back), label: const Text('Categorie')),
            Text(widget.percorso?.split(' > ').last ?? nomePrezzario(widget.prezzario), style: testi.titleMedium),
            Text([nomePrezzario(widget.prezzario), if (widget.percorso != null) ...widget.percorso!.split(' > ')].join(' › '), style: testi.bodySmall),
            AvvisoValidita(widget.prezzario),
            const SizedBox(height: 8),
            TextField(
              key: const ValueKey('cerca-nella-categoria'),
              controller: _testo,
              onChanged: (_) {
                _attesa?.cancel();
                _attesa = Timer(const Duration(milliseconds: 400), _carica);
              },
              decoration: const InputDecoration(labelText: 'Cerca in questa categoria: codice o parole', isDense: true, border: OutlineInputBorder(), prefixIcon: Icon(Icons.search)),
            ),
            const SizedBox(height: 4),
            if (_lavoro) const LinearProgressIndicator() else const SizedBox(height: 4),
            if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if (_totale != null)
              Row(children: [
                Expanded(child: Text(_totale == 1 ? '1 voce' : '$_totale voci', style: testi.bodySmall)),
                ScaricaTabella.mappe(
                  titolo: 'Voci ${widget.percorso?.split(' > ').last ?? nomePrezzario(widget.prezzario)}',
                  elenco: _voci,
                  totale: _totale,
                  tutte: () => ScaricaTabella.tutteLePagine(_totale!, (lette) async => (await widget.stato.api.get('$basePrezzari/voci', query: {
                        'prezzario': '${widget.prezzario['id']}', 'capitolo': ?widget.percorso, 'q': _testo.text, 'n': '100', 'da': '$lette', //
                      }) as Map)['voci'] as List),
                  colonne: colonneVoci,
                ),
              ]),
          ]);
        }
        if (i == _voci.length + 1) {
          return _voci.length < (_totale ?? 0)
              ? Padding(
                  padding: const EdgeInsets.all(12),
                  child: Center(child: OutlinedButton(onPressed: _lavoro ? null : () => _carica(altre: true), child: const Text('Mostra altre'))))
              : const SizedBox(height: 24);
        }
        final v = _voci[i - 1];
        return RigaVoce(
          voce: v,
          scambia: () {},
          apri: () async {
            if (await showDialog<bool>(context: context, builder: (_) => FinestraVoce(stato: widget.stato, id: v['id'] as int, scelte: false)) == true && mounted) await _carica();
          },
        );
      },
    );
  }
}
