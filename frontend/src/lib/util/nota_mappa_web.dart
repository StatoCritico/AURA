import 'dart:js_interop';

import 'package:flutter/foundation.dart';
import 'package:web/web.dart' as web;

/// Stessa chiave di web/mappa3d/aura_mappa.js, dove si preme il pulsante.
const _chiave = 'aura.mappa.nota_chiusa';

bool _leggi() {
  try {
    return web.window.localStorage.getItem(_chiave) == '1';
  } catch (_) {
    return false; // memoria del browser non disponibile: la nota si vede
  }
}

/// La nota sotto le mappe è ridotta a icona: si sceglie nella mappa, si ricorda nel browser e vale per tutte le
/// pagine con la mappa. La mappa è in un iframe: il cambio arriva con l'evento «storage».
final ValueNotifier<bool> notaMappaChiusa = () {
  final n = ValueNotifier(_leggi());
  web.window.addEventListener('storage', ((web.Event _) => n.value = _leggi()).toJS);
  return n;
}();
