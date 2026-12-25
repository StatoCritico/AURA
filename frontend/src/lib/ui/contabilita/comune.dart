import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';

const baseContabilita = '/api/v1/contabilita';

/// Importo dell'API (testo con il punto) in forma italiana: «1.234,56»; «–» se manca.
String euro(Object? v, {int decimali = 2}) {
  final n = num.tryParse('${v ?? ''}');
  if (n == null) return '–';
  final parti = n.abs().toStringAsFixed(decimali).split('.');
  final intero = parti[0].replaceAllMapped(RegExp(r'\B(?=(\d{3})+$)'), (_) => '.');
  return '${n < 0 ? '-' : ''}$intero${decimali > 0 ? ',${parti[1]}' : ''}';
}

/// Numero scritto dall'utente in forma italiana → testo per l'API («1.234,56» e «1.234» → 1234.56 e 1234; «12.5» → 12.5).
/// Vuoto se la casella è vuota; un testo che non è un numero passa com'è e lo rifiuta l'API.
String numeroApi(String scritto) {
  final t = scritto.replaceAll(RegExp(r'[\s€%]'), '');
  if (t.contains(',')) return t.replaceAll('.', '').replaceAll(',', '.');
  return RegExp(r'^-?\d{1,3}(\.\d{3})+$').hasMatch(t) ? t.replaceAll('.', '') : t;
}

/// Data dell'API (aaaa-mm-gg) come gg/mm/aaaa; «–» se manca.
String giorno(Object? v) {
  final t = '${v ?? ''}';
  return t.length < 10 ? '–' : '${t.substring(8, 10)}/${t.substring(5, 7)}/${t.substring(0, 4)}';
}

/// Il contratto scelto, uguale in tutte le schede di Contabilità ([ContabilitaPage] lo fornisce con un provider).
class ContrattoScelto extends ChangeNotifier {
  ContrattoScelto({this.soloLavori = false});

  /// La ricerca propone solo i contratti di lavori (Procedimento).
  final bool soloLavori;

  /// Da GET /contabilita/contratti (elenco) o dal singolo contratto.
  Map<String, dynamic>? contratto;

  int? get id => contratto?['id'] as int?;

  void scegli(Map<String, dynamic>? c) {
    if (c?['id'] == id) return;
    contratto = c;
    notifyListeners();
  }
}

/// Casella di ricerca del contratto (codice, titolo, CIG, operatore) che aggiorna [ContrattoScelto].
class SceltaContratto extends StatefulWidget {
  const SceltaContratto({super.key, this.larghezza = 460});

  final double larghezza;

  @override
  State<SceltaContratto> createState() => _SceltaContrattoState();
}

class _SceltaContrattoState extends State<SceltaContratto> {
  int _giro = 0;

  static String etichetta(Map<String, dynamic> c) => [c['codice'], c['titolo']].where((x) => x != null).join(' – ');

  Future<Iterable<Map<String, dynamic>>> _cerca(ApiClient api, String q, {required bool soloLavori}) async {
    final giro = ++_giro;
    await Future<void>.delayed(const Duration(milliseconds: 250));
    if (giro != _giro) return const [];
    try {
      final r = await api.get('$baseContabilita/contratti', query: {'q': q, if (soloLavori) 'lavori': '1'}) as Map<String, dynamic>;
      return giro == _giro ? (r['contratti'] as List).cast<Map<String, dynamic>>() : const [];
    } on ApiException {
      return const [];
    }
  }

  @override
  Widget build(BuildContext context) {
    final scelto = context.watch<ContrattoScelto>();
    final api = context.read<ApiClient>();
    return ConstrainedBox(
      constraints: BoxConstraints(maxWidth: widget.larghezza),
      child: Autocomplete<Map<String, dynamic>>(
        key: ValueKey('scelta-contratto-${scelto.id}'),
        initialValue: TextEditingValue(text: scelto.contratto == null ? '' : etichetta(scelto.contratto!)),
        displayStringForOption: etichetta,
        optionsBuilder: (v) => _cerca(api, scelto.contratto != null && v.text == etichetta(scelto.contratto!) ? '' : v.text, soloLavori: scelto.soloLavori),
        onSelected: scelto.scegli,
        fieldViewBuilder: (_, testo, fuoco, _) => TextField(
          controller: testo,
          focusNode: fuoco,
          decoration: InputDecoration(
            labelText: 'Contratto',
            hintText: 'Codice, titolo, CIG o operatore',
            isDense: true,
            prefixIcon: const Icon(Icons.search),
            suffixIcon: scelto.contratto == null
                ? null
                : IconButton(icon: const Icon(Icons.clear), tooltip: 'Togli il contratto', onPressed: () => scelto.scegli(null)),
          ),
        ),
      ),
    );
  }
}
