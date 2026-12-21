import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../patrimonio/edifici_mappa_page.dart';
import '../patrimonio/griglia.dart';
import '../patrimonio/navigazione.dart';
import '../permessi.dart';

/// Voce «Manutenzione» del menu (21/12/2026): Sedi (elenco degli edifici con la mappa 2D/3D, come prima) e
/// Padiglioni (due tabelle: a sinistra le sedi con più di un padiglione, a destra i padiglioni della sede scelta).
class ManutenzionePage extends StatefulWidget {
  const ManutenzionePage({super.key});

  /// Le schede, con le etichette di common/gruppi.py.
  static const voci = <(IconData, String)>[(Icons.apartment_outlined, 'Sedi'), (Icons.domain_outlined, 'Padiglioni')];

  @override
  State<ManutenzionePage> createState() => _ManutenzionePageState();
}

class _ManutenzionePageState extends State<ManutenzionePage> with SingleTickerProviderStateMixin {
  final _navigatore = NavigatorePatrimonio();
  late final List<int> _visibili = [
    for (final (i, v) in ManutenzionePage.voci.indexed)
      if (vedeScheda(context, 'manutenzione', v.$2)) i,
  ];
  late final TabController _schede = TabController(length: _visibili.length, vsync: this);

  static const _pagine = <Widget>[EdificiMappaPage(titolo: 'Manutenzione'), PadiglioniSedi()];

  @override
  void dispose() {
    _schede.dispose();
    _navigatore.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider<NavigatorePatrimonio>.value(
      value: _navigatore,
      child: Column(
        children: [
          BarraSchede(
            controller: _schede,
            schede: [for (final i in _visibili) Scheda(Icon(ManutenzionePage.voci[i].$1), ManutenzionePage.voci[i].$2)],
          ),
          Expanded(
            child: TabBarView(
              controller: _schede,
              physics: const NeverScrollableScrollPhysics(),
              children: [
                for (final i in _visibili)
                  PermessoScheda.di(context, 'manutenzione', ManutenzionePage.voci[i].$2, child: _pagine[i]),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// Manutenzione → Padiglioni: a sinistra le sedi con almeno due padiglioni validi (filtro `piu_padiglioni`),
/// a destra i padiglioni della sede scelta con un clic (le righe nuove nascono già nella sede).
class PadiglioniSedi extends StatefulWidget {
  const PadiglioniSedi({super.key});

  @override
  State<PadiglioniSedi> createState() => _PadiglioniSediState();
}

class _PadiglioniSediState extends State<PadiglioniSedi> {
  int? _sede;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    Widget titolo(String t) => Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
      child: Text(t, style: tema.textTheme.titleSmall),
    );
    final sedi = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        titolo('Sedi con più padiglioni'),
        Expanded(
          child: GrigliaPatrimonio(
            key: const ValueKey('sedi-piu-padiglioni'),
            tabella: 'sedi',
            filtri: const {'piu_padiglioni': '1'},
            onSelezione: (id) {
              if (id != null && id != _sede) setState(() => _sede = id);
            },
          ),
        ),
      ],
    );
    final padiglioni = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        titolo(_sede == null ? 'Padiglioni' : 'Padiglioni della sede (ID $_sede)'),
        Expanded(
          child: _sede == null
              ? const Center(child: Text('Scegli una sede nella tabella a sinistra'))
              : GrigliaPatrimonio(
                  key: ValueKey('padiglioni-$_sede'),
                  tabella: 'padiglioni',
                  filtri: {'sede_id': '$_sede'},
                  valoriNuove: {'sede_id': '$_sede'},
                ),
        ),
      ],
    );
    // affiancate; sugli schermi stretti (telefono) una sopra l'altra
    return LayoutBuilder(
      builder: (context, vincoli) {
        if (vincoli.maxWidth < 900) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(child: sedi),
              const Divider(height: 1),
              Expanded(child: padiglioni),
            ],
          );
        }
        return Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(flex: 2, child: sedi),
            const VerticalDivider(width: 1),
            Expanded(flex: 3, child: padiglioni),
          ],
        );
      },
    );
  }
}
