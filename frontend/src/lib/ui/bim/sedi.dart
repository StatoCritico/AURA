import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import 'api_bim.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

/// Finestra «Scegli la sede», aperta dalla barra in alto; null se si annulla.
Future<Riga?> sceglieSede(BuildContext context) => showDialog<Riga>(
      context: context,
      builder: (c) => PointerInterceptor(
        child: Dialog(
          insetPadding: const EdgeInsets.all(12),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720, maxHeight: 640),
            child: Column(children: [
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 8, 8, 0),
                child: Row(children: [
                  Expanded(child: Text('Scegli la sede', style: Theme.of(c).textTheme.titleLarge)),
                  IconButton(tooltip: 'Chiudi', icon: const Icon(Icons.close), onPressed: () => Navigator.pop(c)),
                ]),
              ),
              Expanded(child: ElencoSedi(onScelta: (s) => Navigator.pop(c, s))),
            ]),
          ),
        ),
      ),
    );

/// BIM → Sedi: la sede scelta vale per tutta la voce; un secondo passo porta ai suoi modelli.
class SediBim extends StatelessWidget {
  const SediBim({super.key});

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    return ElencoSedi(
      scelta: stato.sedeId,
      onScelta: stato.scegliSede,
      onModelli: (s) {
        stato.scegliSede(s);
        stato.vaiA?.call('Modelli');
      },
    );
  }
}

/// Elenco delle sedi con la ricerca (codice, nome, comune), l'ambito, il comune, Ospedali/Distretto/Territorio (in
/// partenza tutti accesi) e «Solo con modelli».
class ElencoSedi extends StatefulWidget {
  const ElencoSedi({super.key, required this.onScelta, this.onModelli, this.scelta});

  final ValueChanged<Riga> onScelta;
  final ValueChanged<Riga>? onModelli;
  final String? scelta;

  @override
  State<ElencoSedi> createState() => _ElencoSediState();
}

class _ElencoSediState extends State<ElencoSedi> {
  final _q = TextEditingController();
  String? _ambito;
  String? _comune;
  final _livelli = {..._nomiLivelli.keys}; // in partenza tutte accese, come in Energia e Manutenzione
  bool _conModelli = false;
  List<String> _ambiti = const [];

  /// Comuni visti finora: id → (nome, ambito); con un ambito scelto si offrono solo i suoi.
  final _comuni = <String, (String, String)>{};

  static const _nomiLivelli = {'ospedale': 'Ospedali', 'distretto': 'Distretto', 'territorio': 'Territorio'};
  late Future<List<Riga>> _sedi;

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

  void _carica() => setState(() {
        _sedi = ApiBim(apiDi(context))
            .sedi(q: _q.text.trim(), ambito: _ambito ?? '', comune: _comune ?? '', livelli: _livelli.length == _nomiLivelli.length ? null : _livelli, conModelli: _conModelli)
            .then((sedi) {
          // gli ambiti visti finora: il filtro non perde le voci restringendo la ricerca
          final ambiti = {..._ambiti, for (final s in sedi) if (testoDi(s['ambito']).isNotEmpty) testoDi(s['ambito'])}.toList()
            ..sort();
          final prima = _comuni.length;
          for (final s in sedi) {
            if (s['comune_id'] != null) _comuni['${s['comune_id']}'] = (testoDi(s['comune']), testoDi(s['ambito']));
          }
          if (mounted && (ambiti.length != _ambiti.length || _comuni.length != prima)) setState(() => _ambiti = ambiti);
          return sedi;
        });
      });

  Map<String, String> get _vociComuni {
    final voci = [
      for (final c in _comuni.entries)
        if (_ambito == null || c.value.$2 == _ambito) MapEntry(c.key, c.value.$1),
    ]..sort((a, b) => a.value.toLowerCase().compareTo(b.value.toLowerCase()));
    return Map.fromEntries(voci);
  }

  Widget _conScarica(List<Riga> sedi, Widget elenco) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Align(
          alignment: Alignment.centerRight,
          child: ScaricaTabella.mappe(titolo: 'Sedi con i modelli', elenco: sedi, colonne: const {
            'Codice': 'codice', 'Sede': 'nome', 'Comune': 'comune', 'Ambito': 'ambito', 'Modelli': 'modelli', //
          }),
        ),
        Expanded(child: elenco),
      ]);

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
        child: Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
          SizedBox(
            width: 320,
            child: TextField(
              key: const ValueKey('bim-cerca-sede'),
              controller: _q,
              textInputAction: TextInputAction.search,
              onSubmitted: (_) => _carica(),
              decoration: InputDecoration(
                labelText: 'Codice, nome o comune',
                isDense: true,
                prefixIcon: const Icon(Icons.search),
                suffixIcon: IconButton(
                  tooltip: 'Cerca',
                  icon: const Icon(Icons.arrow_forward),
                  onPressed: _carica,
                ),
              ),
            ),
          ),
          SceltaBim(
            etichetta: 'Ambito',
            larghezza: 180,
            tutti: 'Tutti',
            valore: _ambito,
            voci: {for (final a in _ambiti) a: a},
            onCambia: (v) {
              _ambito = v;
              if (v != null && _comuni[_comune]?.$2 != v) _comune = null;
              _carica();
            },
          ),
          SceltaBim(
            etichetta: 'Comune',
            larghezza: 220,
            tutti: 'Tutti',
            valore: _comune,
            voci: _vociComuni,
            onCambia: (v) {
              _comune = v;
              _carica();
            },
          ),
          for (final l in _nomiLivelli.entries)
            FilterChip(
              key: ValueKey('bim-livello-${l.key}'),
              label: Text(l.value),
              tooltip: l.key == 'territorio' ? 'Territorio, supporto e sedi senza categoria' : null,
              selected: _livelli.contains(l.key),
              onSelected: (v) {
                v ? _livelli.add(l.key) : _livelli.remove(l.key);
                _carica();
              },
            ),
          FilterChip(
            key: const ValueKey('bim-con-modelli'),
            label: const Text('Solo con modelli'),
            selected: _conModelli,
            onSelected: (v) {
              _conModelli = v;
              _carica();
            },
          ),
        ]),
      ),
      Expanded(
        child: Caricamento<List<Riga>>(
          future: _sedi,
          riprova: _carica,
          builder: (context, sedi) => sedi.isEmpty
              ? Center(
                  child: Text(_conModelli
                      ? 'Nessuna sede con modelli per questa ricerca: caricali dalla scheda Modelli.'
                      : 'Nessuna sede per questa ricerca.', textAlign: TextAlign.center))
              : _conScarica(sedi, ListView.builder(
                  itemCount: sedi.length,
                  itemBuilder: (context, i) {
                    final s = sedi[i];
                    final n = (s['modelli'] as num?)?.toInt() ?? 0;
                    final scelta = '${s['id']}' == widget.scelta;
                    return ListTile(
                      key: ValueKey('bim-sede-${s['id']}'),
                      selected: scelta,
                      selectedTileColor: tema.colorScheme.primaryContainer,
                      leading: Icon(scelta ? Icons.check_circle : Icons.apartment_outlined),
                      title: Text(nomeSede(s)),
                      subtitle: Text([
                        testoDi(s['comune']),
                        testoDi(s['ambito']),
                        if (n > 0) n == 1 ? '1 modello' : '$n modelli' else if (widget.onModelli == null) 'nessun modello',
                      ].where((x) => x.isNotEmpty).join(' · ')),
                      trailing: widget.onModelli == null
                          ? null
                          : n == 0
                              ? Text('Modelli non presenti', style: tema.textTheme.bodySmall)
                              : IconButton(
                              tooltip: 'Apri i modelli della sede',
                              icon: const Icon(Icons.view_in_ar_outlined),
                              onPressed: () => widget.onModelli!(s),
                            ),
                      onTap: () => widget.onScelta(s),
                    );
                  },
                )),
        ),
      ),
    ]);
  }
}

/// Al posto di una pagina che ha bisogno della sede, finché non è scelta.
class ServeLaSede extends StatelessWidget {
  const ServeLaSede({super.key, required this.perche});

  final String perche;

  @override
  Widget build(BuildContext context) => RiquadroAvviso(
        icona: Icons.apartment_outlined,
        titolo: 'Scegli la sede',
        righe: [perche],
        azioni: [
          FilledButton.icon(
            key: const ValueKey('bim-scegli-sede'),
            onPressed: () async {
              final stato = context.read<StatoBim>();
              final s = await sceglieSede(context);
              if (s != null) stato.scegliSede(s);
            },
            icon: const Icon(Icons.search),
            label: const Text('Scegli la sede'),
          ),
        ],
      );
}
