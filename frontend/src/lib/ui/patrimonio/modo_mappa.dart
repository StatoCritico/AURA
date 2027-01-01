import 'package:flutter/material.dart';

import 'vista_mappa.dart';

/// Segno delle sedi con modelli BIM (COLORE_BIM di web/mappa3d/aura_mappa.js).
const coloreBim = Color(0xFF6A1B9A);

/// I modelli BIM della sede; 0 se non ne ha o se chi guarda non vede il BIM (l'API non manda il dato).
int modelliBimDi(Map<String, dynamic> s) => (s['modelli_bim'] as num?)?.toInt() ?? 0;

/// Viste della mappa, come in EuGEnio: 2D, 3D (edifici estrusi degli archivi di EuGEnio) e Modello
/// (18/12/2026: da vicino gli edifici disegnati con three.js come nei «Modelli 3D» di EuGEnio, con i tetti a falde
/// stimati e le finestre ipotetiche a 1/8 della superficie in pianta per piano; web/mappa3d/aura_modello.js). La vista «3D Tiles» di Google
/// tramite Cesium ion è stata tolta il 17/12/2026 (decisione dell'utente: piano a pagamento).
abstract final class ModiMappa {
  static const due = '2d';
  static const tre = '3d';
  static const modello = 'modello';

  /// Viste che la mappa sa mostrare.
  static const disponibili = {due, tre, modello};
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
            tooltip: 'Modello 3D degli edifici come in EuGEnio (da zoom 15): tetti stimati, finestre indicative '
                '(1/8 della superficie per piano), ombre',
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
