import 'package:flutter/widgets.dart';
import 'package:provider/provider.dart';

import '../stato/auth_state.dart';

/// AURA – permessi dei gruppi sulle schede delle voci del menu (Amministrazione → Gruppi), per
/// le pagine: una scheda «Inattivo» non compare nella barra, una scheda «Mostra» è in sola
/// lettura dove la pagina lo sa fare ([SolaLettura]). Senza utente (test delle singole pagine,
/// API precedente ad AURA) tutto si vede e si usa.

/// L'utente collegato, se c'è.
Utente? utenteDi(BuildContext context) {
  try {
    return Provider.of<AuthState>(context, listen: false).utente;
  } on ProviderNotFoundException {
    return null;
  }
}

/// La scheda [etichetta] della voce [principale] compare per l'utente collegato.
bool vedeScheda(BuildContext context, String principale, String etichetta) =>
    utenteDi(context)?.vedeScheda(principale, etichetta) ?? true;

/// La scheda [etichetta] della voce [principale] è in sola lettura per l'utente collegato.
bool solaLetturaScheda(BuildContext context, String principale, String etichetta) =>
    utenteDi(context)?.solaLetturaScheda(principale, etichetta) ?? false;

/// Le schede di una pagina che l'utente vede: [elenco] filtrato con l'etichetta di ognuna.
List<T> schedeVisibili<T>(BuildContext context, String principale, List<T> elenco, String Function(T) etichetta) =>
    [for (final s in elenco) if (vedeScheda(context, principale, etichetta(s))) s];

/// Il contenuto sotto è in sola lettura (permesso «Mostra» del gruppo sulla scheda): le
/// griglie e le schede che lo sanno fare non offrono modifiche (l'API le rifiuta comunque).
class SolaLettura extends InheritedWidget {
  const SolaLettura({super.key, required this.attiva, required super.child});

  final bool attiva;

  /// Senza dipendenza: si legge anche fuori da build (es. costruendo le colonne).
  static bool di(BuildContext context) => context.getInheritedWidgetOfExactType<SolaLettura>()?.attiva ?? false;

  @override
  bool updateShouldNotify(SolaLettura oldWidget) => attiva != oldWidget.attiva;
}
