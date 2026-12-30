import '../stato/auth_state.dart';
import 'admin/gruppi_schede.dart';
import 'manutenzione/manutenzione_page.dart';
import 'prevenzione_incendi/comuni_pi.dart';

/// Le schede da aprire, dalla barra più esterna, per arrivare alla scheda [chiave] (`amministrazione.percorsi` → Configurazione,
/// Percorsi). Quasi tutte stanno nella prima barra della voce; le altre sono in un gruppo o dentro un'altra scheda. Vuoto: la voce
/// principale, o una chiave sconosciuta.
List<String> schedeDellaVoce(String chiave, Utente utente) {
  final voce = vociMenu.where((v) => v.chiave == chiave).firstOrNull;
  final principale = voce?.principale;
  if (voce == null || principale == null || voce.rigaMacro) return const [];
  final nome = voce.etichetta;
  switch (principale) {
    case 'manutenzione':
      for (final (_, gruppo, voci) in ManutenzionePage.gruppi) {
        if (!voci.any((v) => v.$2 == nome)) continue;
        // il gruppo con una sola scheda visibile non ha la seconda barra
        return [gruppo, if (voci.where((v) => utente.vedeScheda('manutenzione', v.$2)).length > 1) nome];
      }
    case 'amministrazione':
      for (final (gruppo, voci) in const [('Organizzazione', vociOrganizzazione), ('Configurazione', vociConfigurazione)]) {
        if (voci.any((v) => v.scheda.testo == nome)) return [gruppo, nome];
      }
    case 'prevenzione_incendi':
      if (sottoschedeAttivita.contains(nome)) return ['Attività soggette', nome];
  }
  // solo un permesso, dentro un'altra scheda
  if (chiave == 'contratti.presa_in_carico') return const ['Nuovi affidamenti'];
  return [nome];
}

/// Una pagina chiesta con la sua chiave (`energia.arera#Indagini`): la voce del menu e le schede da aprire, una dentro l'altra.
class DestinazionePagina {
  const DestinazionePagina._(this.principale, this.scheda, this.sottoscheda, this.schede);

  /// null se la chiave non è di nessuna voce.
  static DestinazionePagina? da(String pagina, Utente utente) {
    final parti = [for (final p in pagina.split('#')) p.trim()];
    final voce = vociMenu.where((v) => v.chiave == parti.first).firstOrNull;
    if (voce == null) return null;
    final sotto = [for (final p in parti.skip(1)) if (p.isNotEmpty) p];
    return DestinazionePagina._(voce.principale ?? voce.chiave, voce.principale == null ? sotto.firstOrNull : voce.etichetta,
        voce.principale == null ? sotto.elementAtOrNull(1) : sotto.firstOrNull, [...schedeDellaVoce(voce.chiave, utente), ...sotto]);
  }

  final String principale;

  /// Scheda e sottoscheda per le pagine che le ricevono da home_shell.dart: si aprono subito lì, le altre dopo.
  final String? scheda;
  final String? sottoscheda;
  final List<String> schede;
}

/// [tutte] comincia con [prime].
bool inizianoCon(List<String> tutte, List<String> prime) =>
    prime.length <= tutte.length && [for (final (i, e) in prime.indexed) e == tutte[i]].every((x) => x);
