/// Preferenze di una pagina (nei test: niente browser, restano in memoria).
final Map<String, String> _valori = {};

String? leggiPreferenza(String chiave) => _valori[chiave];

void scriviPreferenza(String chiave, String valore) => _valori[chiave] = valore;
