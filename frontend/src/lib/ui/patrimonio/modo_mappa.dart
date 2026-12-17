import 'package:flutter/material.dart';

import 'vista_mappa.dart';

/// Viste della mappa, come in EuGEnio: 2D, 3D (edifici estrusi degli archivi di EuGEnio) e Modello
/// (modello 3D degli edifici con tetti e finestre: in preparazione). La vista «3D Tiles» di Google
/// tramite Cesium ion è stata tolta il 17/12/2026 (decisione dell'utente: piano a pagamento).
abstract final class ModiMappa {
  static const due = '2d';
  static const tre = '3d';
  static const modello = 'modello';

  /// Viste che la mappa sa già mostrare (Modello arriva con un aggiornamento successivo).
  static const disponibili = {due, tre};
}

/// Scelta della vista sulla riga dei comandi della mappa.
class SceltaModoMappa extends StatelessWidget {
  const SceltaModoMappa({super.key, required this.modo, required this.onCambia});

  final String modo;
  final ValueChanged<String> onCambia;

  @override
  Widget build(BuildContext context) => SegmentedButton<String>(
        key: const ValueKey('modo-mappa'),
        segments: const [
          ButtonSegment(value: ModiMappa.due, label: Text('2D'), tooltip: 'Mappa dall\'alto'),
          ButtonSegment(value: ModiMappa.tre, label: Text('3D'), tooltip: 'Vista 3D con gli edifici (da zoom 15)'),
          ButtonSegment(
            value: ModiMappa.modello,
            label: Text('Modello'),
            enabled: false,
            tooltip: 'Modello 3D degli edifici come in EuGEnio (tetti, finestre, ombre): in preparazione',
          ),
        ],
        selected: {modo},
        showSelectedIcon: false,
        onSelectionChanged: (s) => onCambia(s.first),
      );
}

/// Vista della mappa con la scelta 2D / 3D / Modello, per le pagine con la mappa (Patrimonio →
/// Mappa, Manutenzione, Energia).
mixin VistaMappaModo<T extends StatefulWidget> on State<T> {
  ControlloVistaMappa get vistaMappa;

  /// Vista attuale (ModiMappa).
  String modoMappa = ModiMappa.due;

  /// Cambia vista e lo dice alla mappa.
  void scegliModoMappa(String modo) {
    if (!ModiMappa.disponibili.contains(modo)) return;
    setState(() => modoMappa = modo);
    vistaMappa.invia({'tipo': 'modo', 'modo': modo});
  }

  /// Messaggio `stato` della mappa: vista attuale.
  void messaggioVistaMappa(Map<String, Object?> m) {
    if (m['tipo'] == 'stato') {
      final modo = '${m['modo'] ?? ''}';
      if (ModiMappa.disponibili.contains(modo)) modoMappa = modo;
    }
  }
}
