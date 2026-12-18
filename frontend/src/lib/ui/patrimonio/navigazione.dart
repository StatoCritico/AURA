import 'package:flutter/widgets.dart';
import 'package:provider/provider.dart';

/// Pagine del menu Patrimonio, nell'ordine delle schede di [PatrimonioPage].
const paginePatrimonio = <String>[
  'mappa',
  'identifica',
  'ambiti',
  'comuni',
  'sedi',
  'padiglioni',
  'catasto',
  'visure',
  'rendicontazioni',
];

/// Sottopagine della pagina Sedi (sottomenu come nella libreria normativa).
const sottopagineSedi = <String>['immobili', 'terreni', 'reddito', 'dismessi'];

/// Una richiesta di navigazione interna al modulo: apri [pagina] (e [sottopagina]), con i
/// [filtri] della categoria superiore già scelti e, se c'è, la scheda singola di [id].
@immutable
class RichiestaPatrimonio {
  const RichiestaPatrimonio(this.pagina, {this.sottopagina, this.id, this.filtri = const {}, required this.numero});

  final String pagina;
  final String? sottopagina;
  final int? id;
  final Map<String, String> filtri;

  /// Progressivo: due richieste uguali in tempi diversi restano distinte.
  final int numero;
}

/// Servizio di navigazione del modulo Patrimonio ("Vai a scheda…", freccia della scheda
/// sintetica, "Apri catasto" dalla sede...). Le pagine ascoltano e, quando la richiesta è per
/// loro, la "consumano": la richiesta resta finché qualcuno non la consuma, così una pagina
/// costruita dopo (le schede si costruiscono quando si aprono) la trova in initState.
class NavigatorePatrimonio extends ChangeNotifier {
  RichiestaPatrimonio? _richiesta;
  int _numero = 0;

  RichiestaPatrimonio? get richiesta => _richiesta;

  void vai(String pagina, {String? sottopagina, int? id, Map<String, String> filtri = const {}}) {
    _richiesta = RichiestaPatrimonio(pagina, sottopagina: sottopagina, id: id, filtri: filtri, numero: ++_numero);
    notifyListeners();
  }

  /// La richiesta per [pagina] (e [sottopagina], se indicata) da consumare, o null.
  RichiestaPatrimonio? perMe(String pagina, {String? sottopagina}) {
    final r = _richiesta;
    if (r == null || r.pagina != pagina) return null;
    if (sottopagina != null && r.sottopagina != sottopagina) return null;
    return r;
  }

  void consuma(RichiestaPatrimonio r) {
    if (identical(_richiesta, r)) _richiesta = null;
  }
}

NavigatorePatrimonio navigatoreDi(BuildContext context) => context.read<NavigatorePatrimonio>();
