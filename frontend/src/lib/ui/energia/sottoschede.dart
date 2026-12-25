import 'package:flutter/material.dart';

import '../comuni.dart';

/// Una sottoscheda di una pagina di Energia: la pagina riceve le voci della riga in alto e il loro controller, da
/// passare a `PaginaTabella` o a `BarraSecondaria`.
class Sottoscheda {
  const Sottoscheda(this.scheda, this.pagina);

  final Scheda scheda;
  final Widget Function(List<Scheda> schede, TabController controller) pagina;
}

/// Pagina di Energia divisa in sottoschede (come Attività soggette di Prev. incendi).
class SottoschedeEnergia extends StatefulWidget {
  const SottoschedeEnergia({super.key, required this.voci});

  final List<Sottoscheda> voci;

  @override
  State<SottoschedeEnergia> createState() => _SottoschedeEnergiaState();
}

class _SottoschedeEnergiaState extends State<SottoschedeEnergia> with SingleTickerProviderStateMixin {
  late final TabController _sotto =
      TabController(length: widget.voci.length, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schede = [for (final v in widget.voci) v.scheda];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      for (final v in widget.voci) v.pagina(schede, _sotto),
    ]);
  }
}

/// Controller delle schede che, se la pagina aperta ha un lavoro non salvato (il disegno di un impianto), prima di
/// cambiare scheda lo fa chiedere a lei.
class TabControllerGuardato extends TabController {
  TabControllerGuardato({required super.length, required super.vsync, super.animationDuration, super.initialIndex});

  static ({bool Function() serve, Future<bool> Function() chiedi})? guardia;

  @override
  void animateTo(int value, {Duration? duration, Curve curve = Curves.ease}) {
    final g = guardia;
    if (value == index || g == null || !g.serve()) {
      super.animateTo(value, duration: duration, curve: curve);
      return;
    }
    g.chiedi().then((si) {
      if (si) super.animateTo(value, duration: duration, curve: curve);
    });
  }
}

/// Tabella con un riquadro sotto (avvisi, controlli, spiegazioni), alto al più un terzo dello spazio.
class TabellaConRiquadro extends StatelessWidget {
  const TabellaConRiquadro({super.key, required this.tabella, required this.riquadro});

  final Widget tabella;
  final Widget riquadro;

  @override
  Widget build(BuildContext context) => LayoutBuilder(
        builder: (context, spazio) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(child: tabella),
          const Divider(height: 1),
          ConstrainedBox(
            constraints: BoxConstraints(maxHeight: spazio.maxHeight / 3),
            child: SingleChildScrollView(padding: const EdgeInsets.all(12), child: riquadro),
          ),
        ]),
      );
}

/// Dati chiesti al server con «Aggiorna»: le modifiche della tabella si vedono dopo averlo premuto.
class DatiAggiornabili extends StatefulWidget {
  const DatiAggiornabili({super.key, required this.carica, required this.mostra});

  final Future<Map<String, dynamic>> Function() carica;
  final Widget Function(BuildContext context, Map<String, dynamic> dati, Widget aggiorna) mostra;

  @override
  State<DatiAggiornabili> createState() => _DatiAggiornabiliState();
}

class _DatiAggiornabiliState extends State<DatiAggiornabili> {
  late Future<Map<String, dynamic>> _dati = widget.carica();

  @override
  Widget build(BuildContext context) {
    final aggiorna = IconButton(
      tooltip: 'Aggiorna',
      icon: const Icon(Icons.refresh, size: 20),
      onPressed: () => setState(() {
        _dati = widget.carica();
      }),
    );
    return FutureBuilder<Map<String, dynamic>>(
      future: _dati,
      builder: (context, s) {
        if (s.connectionState != ConnectionState.done) return const LinearProgressIndicator();
        if (s.hasError) return Row(children: [Expanded(child: Text('Dati non disponibili: ${s.error}')), aggiorna]);
        return widget.mostra(context, s.data!, aggiorna);
      },
    );
  }
}

/// «2026-12-14» → «14/12/2026».
String dataItaliana(Object? iso) {
  final s = '${iso ?? ''}';
  return s.length >= 10 ? '${s.substring(8, 10)}/${s.substring(5, 7)}/${s.substring(0, 4)}' : '–';
}

/// Numero con la virgola, senza decimali inutili.
String numeroItaliano(Object? v) {
  if (v is! num) return '–';
  final parti = v.toStringAsFixed(2).split('.');
  final intero = parti[0].replaceAllMapped(RegExp(r'(\d)(?=(\d{3})+$)'), (m) => '${m[1]}.');
  return parti[1] == '00' ? intero : '$intero,${parti[1]}';
}
