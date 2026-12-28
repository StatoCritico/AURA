import 'package:web/web.dart' as web;

const _chiave = 'aura.vai';
const _durata = 15 * 60 * 1000; // un accesso con Keycloak lasciato a metà non deve portare altrove il giorno dopo

String get origineApp => web.window.location.origin;

/// Cambia l'indirizzo mostrato senza ricaricare. Lo stato della cronologia è di Flutter e resta com'è.
void scriviIndirizzo(String percorso) {
  try {
    web.window.history.replaceState(web.window.history.state, '', percorso);
  } catch (_) {
    // il browser limita quante volte al secondo si può fare: resta l'indirizzo di prima
  }
}

/// La pagina chiesta dal collegamento, tenuta mentre si fa l'accesso (Keycloak ricarica la pagina senza il percorso).
void ricordaArrivo(String percorso) {
  try {
    web.window.sessionStorage.setItem(_chiave, '${DateTime.now().millisecondsSinceEpoch}|$percorso');
  } catch (_) {}
}

String? prendiArrivo() {
  try {
    final v = web.window.sessionStorage.getItem(_chiave);
    if (v == null) return null;
    web.window.sessionStorage.removeItem(_chiave);
    final i = v.indexOf('|');
    final quando = int.tryParse(v.substring(0, i < 0 ? 0 : i)) ?? 0;
    return DateTime.now().millisecondsSinceEpoch - quando > _durata ? null : v.substring(i + 1);
  } catch (_) {
    return null;
  }
}
