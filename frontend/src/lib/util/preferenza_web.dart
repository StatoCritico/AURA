import 'package:web/web.dart' as web;

/// Preferenza di una pagina ricordata nel browser (come la nota sotto le mappe, nota_mappa_web.dart).
String? leggiPreferenza(String chiave) {
  try {
    return web.window.localStorage.getItem(chiave);
  } catch (_) {
    return null; // memoria del browser non disponibile: vale il predefinito
  }
}

void scriviPreferenza(String chiave, String valore) {
  try {
    web.window.localStorage.setItem(chiave, valore);
  } catch (_) {
    // non si ricorda: la pagina funziona lo stesso
  }
}
