import 'package:flutter/material.dart';

import '../comune/avviso_costruzione.dart';
import '../comuni.dart';
import '../scarica_tabella.dart';

/// Sotto-schede di un registro della manutenzione: ogni pagina riceve le voci e il controller da mettere nella propria
/// barra (di solito una PaginaTabella con `schede` e `controllerSchede`).
class SchedeRegistro extends StatefulWidget {
  const SchedeRegistro({super.key, required this.voci});

  final List<(Scheda, Widget Function(List<Scheda> schede, TabController controller))> voci;

  @override
  State<SchedeRegistro> createState() => _SchedeRegistroState();
}

class _SchedeRegistroState extends State<SchedeRegistro> with SingleTickerProviderStateMixin {
  late final TabController _sotto =
      TabController(length: widget.voci.length, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schede = [for (final v in widget.voci) v.$1];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      for (final v in widget.voci) v.$2(schede, _sotto),
    ]);
  }
}

/// Riepilogo per sede (GET [percorso] → `sedi`), con una riga per sede: [riga] dà il testo, l'eventuale avviso in evidenza;
/// [onSede] apre la sede nel registro.
class RiepilogoSedi extends StatefulWidget {
  const RiepilogoSedi({
    super.key,
    required this.percorso,
    required this.schede,
    required this.controller,
    required this.introduzione,
    required this.vuoto,
    required this.riga,
    required this.onSede,
  });

  final String percorso;
  final List<Scheda> schede;
  final TabController controller;
  final String Function(List<Map<String, dynamic>> sedi) introduzione;
  final String vuoto;
  final (String testo, String? avviso) Function(Map<String, dynamic> sede) riga;
  final void Function(BuildContext context, Map<String, dynamic> sede) onSede;

  @override
  State<RiepilogoSedi> createState() => _RiepilogoSediState();
}

class _RiepilogoSediState extends State<RiepilogoSedi> {
  late Future<List<Map<String, dynamic>>> _dati = _leggi();
  Object? _fuori; // sedi in costruzione escluse

  Future<List<Map<String, dynamic>>> _leggi() async {
    final r = await apiDi(context).get(widget.percorso) as Map<String, dynamic>;
    _fuori = r['in_costruzione'];
    return (r['sedi'] as List).cast<Map<String, dynamic>>();
  }

  void _ricarica() => setState(() => _dati = _leggi());

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      BarraSecondaria(schede: widget.schede, controller: widget.controller, centro: [
        IconButton(tooltip: 'Ricarica', onPressed: _ricarica, icon: const Icon(Icons.refresh)),
      ]),
      Expanded(
        child: Caricamento<List<Map<String, dynamic>>>(
          future: _dati,
          riprova: _ricarica,
          builder: (context, sedi) {
            if (sedi.isEmpty) {
              return Center(child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(mainAxisSize: MainAxisSize.min, children: [Text(widget.vuoto, textAlign: TextAlign.center), AvvisoCostruzione(_fuori)]),
              ));
            }
            return ListView.separated(
              itemCount: sedi.length + 1,
              separatorBuilder: (_, _) => const Divider(height: 1),
              itemBuilder: (context, i) {
                if (i == 0) {
                  final campi = [for (final k in sedi.first.keys) if (k != 'sede' && !k.endsWith('id')) k];
                  return Padding(
                    padding: const EdgeInsets.all(12),
                    child: Row(children: [
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [Text(widget.introduzione(sedi)), AvvisoCostruzione(_fuori)]),
                      ),
                      ScaricaTabella(
                        titolo: 'Riepilogo per sede',
                        intestazioni: ['Sede', for (final k in campi) '${k[0].toUpperCase()}${k.substring(1).replaceAll('_', ' ')}', 'Avviso'],
                        righe: () => [for (final s in sedi) [s['sede'], for (final k in campi) s[k], widget.riga(s).$2]],
                      ),
                    ]),
                  );
                }
                final s = sedi[i - 1];
                final (testo, avviso) = widget.riga(s);
                return ListTile(
                  dense: true,
                  title: Text('${s['sede']}'),
                  subtitle: Text.rich(TextSpan(text: testo, children: [
                    if (avviso != null) TextSpan(text: '\n$avviso', style: TextStyle(color: tema.colorScheme.error)),
                  ])),
                  trailing: const Icon(Icons.arrow_forward),
                  onTap: () => widget.onSede(context, s),
                );
              },
            );
          },
        ),
      ),
    ]);
  }
}
