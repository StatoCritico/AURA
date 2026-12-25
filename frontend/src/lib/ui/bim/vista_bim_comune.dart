/// Collegamento con il visualizzatore dei modelli (servizio `bim`, pagina /bim3d/index.html, libreria di That Open)
/// mostrato in un iframe: messaggi in uscita e in arrivo con postMessage. Protocollo in progettazione/aura_bim.md.
class ControlloVistaBim {
  /// Messaggi mandati al visualizzatore, in ordine (le prove li leggono).
  final List<Map<String, Object?>> inviati = [];

  void Function(Map<String, Object?>)? _mittente;

  /// Riceve i messaggi del visualizzatore (pronto, caricato, selezione, stato, viewpoint, ids, errore).
  void Function(Map<String, Object?>)? suMessaggio;

  /// La vista collega qui il suo modo di spedire (iframe sul web).
  set mittente(void Function(Map<String, Object?>)? m) => _mittente = m;

  void invia(Map<String, Object?> messaggio) {
    inviati.add(messaggio);
    _mittente?.call(messaggio);
  }

  /// Messaggio arrivato dal visualizzatore (dalla vista web, o dalle prove).
  void ricevi(Map<String, Object?> messaggio) => suMessaggio?.call(messaggio);

  /// Ultimo messaggio mandato di un tipo (per le prove).
  Map<String, Object?>? ultimo(String tipo) => inviati.reversed.where((m) => m['tipo'] == tipo).firstOrNull;
}
