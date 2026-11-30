import 'package:flutter/material.dart';

/// Filtro per RUP di "I miei atti" (AURA). La configurazione è quella di
/// GET /api/v1/atti/filtro-rup, decisa dal server secondo il gruppo dell'utente:
/// - `tutti` (Admin, Amministrativi): modificabile, con "Tutti" (predefinito) e i RUP;
/// - `rup` (chi è RUP): bloccato sul RUP dell'utente, il server ignora comunque il parametro;
/// - `propri` (altri gruppi): modificabile, restringe soltanto i propri atti.
///
/// [valore] è l'e-mail del RUP scelto, null = tutti.
class FiltroRup extends StatelessWidget {
  const FiltroRup({super.key, required this.configurazione, required this.valore, required this.onChanged});

  final Map<String, dynamic> configurazione;
  final String? valore;
  final ValueChanged<String?> onChanged;

  bool get bloccato => configurazione['bloccato'] == true;

  /// RUP fisso dell'utente (modalità `rup`), null se non è nella tabella dei RUP.
  Map<String, dynamic>? get rupFisso => configurazione['rup'] as Map<String, dynamic>?;

  /// Valore iniziale del filtro: il RUP dell'utente se è bloccato, altrimenti "Tutti".
  static String? valoreIniziale(Map<String, dynamic> configurazione) => configurazione['bloccato'] == true
      ? ((configurazione['rup'] as Map<String, dynamic>?)?['email'] as String?)
      : null;

  @override
  Widget build(BuildContext context) {
    final elenco = ((configurazione['elenco'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final propri = configurazione['modalita'] == 'propri';
    final voci = <(String?, String)>[
      if (bloccato)
        (rupFisso?['email'] as String?, (rupFisso?['nome'] as String?) ?? 'Solo i miei atti')
      else ...[
        (null, propri ? 'Tutti (i miei atti)' : 'Tutti'),
        for (final r in elenco) (r['email'] as String, (r['nome'] as String?) ?? r['email'] as String),
      ],
    ];
    final scelto = voci.any((v) => v.$1 == valore) ? valore : voci.first.$1;
    final messaggio = configurazione['messaggio'] as String?;
    final campo = DropdownButtonFormField<String?>(
      key: ValueKey('filtro-rup-$scelto-${voci.length}-$bloccato'),
      initialValue: scelto,
      isExpanded: true,
      decoration: InputDecoration(
        prefixIcon: const Icon(Icons.badge_outlined),
        suffixIcon: bloccato ? const Icon(Icons.lock_outline, semanticLabel: 'Filtro bloccato') : null,
        labelText: 'RUP',
        helperText: messaggio,
        helperMaxLines: 3,
      ),
      items: [
        for (final v in voci)
          DropdownMenuItem<String?>(
            value: v.$1,
            child: Text(v.$2, overflow: TextOverflow.ellipsis),
          ),
      ],
      // null: menu disabilitato (filtro bloccato)
      onChanged: bloccato ? null : onChanged,
    );
    if (!bloccato) return campo;
    return Tooltip(message: 'Come RUP vedi gli atti dei tuoi contratti: il filtro non si può cambiare', child: campo);
  }
}
