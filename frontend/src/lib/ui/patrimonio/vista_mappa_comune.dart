/// Collegamento tra la pagina Mappa del Patrimonio e la pagina web della mappa (web/mappa3d,
/// MapLibre GL, ripresa da EuGEnio) mostrata in un iframe: messaggi in uscita (postMessage verso
/// l'iframe) e in arrivo (dall'iframe). Protocollo descritto in web/mappa3d/aura_mappa.js.
class ControlloVistaMappa {
  /// Messaggi mandati alla mappa, in ordine (le prove li leggono).
  final List<Map<String, Object?>> inviati = [];

  void Function(Map<String, Object?>)? _mittente;

  /// Riceve i messaggi della mappa (pronto, caricata, stato, sede).
  void Function(Map<String, Object?>)? suMessaggio;

  /// La vista collega qui il suo modo di spedire (iframe sul web).
  set mittente(void Function(Map<String, Object?>)? m) => _mittente = m;

  void invia(Map<String, Object?> messaggio) {
    inviati.add(messaggio);
    _mittente?.call(messaggio);
  }

  /// Messaggio arrivato dalla mappa (dalla vista web, o dalle prove).
  void ricevi(Map<String, Object?> messaggio) => suMessaggio?.call(messaggio);

  /// Ultimo messaggio mandato di un tipo (per le prove).
  Map<String, Object?>? ultimo(String tipo) {
    for (final m in inviati.reversed) {
      if (m['tipo'] == tipo) return m;
    }
    return null;
  }
}
