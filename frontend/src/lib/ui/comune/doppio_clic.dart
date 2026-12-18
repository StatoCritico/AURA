import 'package:clock/clock.dart';
import 'package:flutter/gestures.dart';

/// Doppio clic sulle righe degli elenchi (Contratti, Operatori, RUP, tabelle di riferimento:
/// [TabellaScheda]; Patrimonio: la griglia delle Sedi e delle altre tabelle).
///
/// Si riconosce da due clic (pressione e rilascio del tasto principale nello stesso punto)
/// sulla stessa riga, con l'ora del rilascio ([clock]: nei test quella finta), invece che con il
/// riconoscitore dei gesti di ogni cella. Quello (300 ms tra i due clic, almeno 40 ms tra il
/// rilascio e la seconda pressione) perdeva i doppi clic un po' lenti, come quelli del mouse
/// del PC (Windows: 500 ms), e quelli molto rapidi: il primo clic diventava un clic singolo che
/// nella riga selezionata apre la modifica della cella, e il secondo finiva nel campo di
/// modifica (18/12/2026: «con i filtri attivi il doppio clic non sempre apre la scheda»).
/// La riga si ricava al rilascio, quindi il doppio clic vale anche se tra i due clic la riga
/// viene ricostruita (selezione, ricaricamento dei dati).
class DoppioClic {
  /// Tempo massimo tra due clic dello stesso doppio clic (quello predefinito di Windows).
  static const intervallo = Duration(milliseconds: 500);

  /// Distanza massima tra i due clic, in pixel logici.
  static const distanza = 24.0;

  PointerDownEvent? _pressione;
  Object? _chiave;
  DateTime? _tempo;
  Offset? _punto;

  /// Da chiamare alla pressione del puntatore.
  void pressione(PointerDownEvent e) => _pressione = e;

  /// Da chiamare al rilascio: null se non è un clic (altro tasto, trascinamento, nessuna
  /// pressione), altrimenti true se il clic su [chiave] completa un doppio clic.
  /// [chiave] si calcola solo per i clic veri.
  bool? rilascio(PointerUpEvent e, Object? Function() chiave) {
    final p = _pressione;
    _pressione = null;
    if (p == null || p.pointer != e.pointer || p.buttons != kPrimaryButton) return null;
    if ((e.position - p.position).distance > kTouchSlop) return null; // trascinamento
    final k = chiave();
    if (k == null) {
      azzera();
      return null;
    }
    final ora = clock.now();
    final doppio =
        k == _chiave &&
        _tempo != null &&
        ora.difference(_tempo!) <= intervallo &&
        (e.position - _punto!).distance <= distanza;
    if (doppio) {
      azzera();
    } else {
      _chiave = k;
      _tempo = ora;
      _punto = e.position;
    }
    return doppio;
  }

  /// Dimentica il clic precedente (es. dopo un ricaricamento dei dati).
  void azzera() {
    _chiave = null;
    _tempo = null;
    _punto = null;
  }
}
