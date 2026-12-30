import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';
import 'verifiche_riquadro.dart';
import 'vista_bim.dart';

const esitiSpecifica = <String, String>{
  'superata': 'Superata',
  'non_superata': 'Non superata',
  'non_applicabile': 'Nessun elemento interessato',
  'non_eseguita': 'Non eseguita',
};

/// L'esito di ogni specifica di un IDS (`riepilogo.specifiche`), con il perché di quelle non eseguite: l'elenco degli elementi
/// da correggere, da solo, non le direbbe.
class SpecificheIds extends StatelessWidget {
  const SpecificheIds(this.riepilogo, {super.key});

  final Riga riepilogo;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final specifiche = elencoDi(riepilogo['specifiche']);
    if (specifiche.isEmpty) return const SizedBox.shrink();
    final ferme = specifiche.where((s) => s['esito'] == 'non_eseguita').length;
    return ExpansionTile(
      key: const ValueKey('esito-specifiche'),
      dense: true,
      shape: const Border(),
      title: Text('${conta(specifiche.length, 'specifica', 'specifiche')}${ferme == 0 ? '' : ', ${conta(ferme, 'non eseguita', 'non eseguite')}'}'),
      children: [
        ConstrainedBox(
          constraints: const BoxConstraints(maxHeight: 280),
          child: ListView(shrinkWrap: true, children: [
            Padding(
              padding: const EdgeInsets.only(left: 12),
              child: Align(
                alignment: Alignment.centerLeft,
                child: ScaricaTabella.mappe(titolo: 'Specifiche ${testoDi(riepilogo['titolo'])}', compatto: true, elenco: specifiche, colonne: {
                  'Specifica': 'nome',
                  'Esito': (s) => esitiSpecifica[s['esito']] ?? s['esito'],
                  'Elementi interessati': 'applicabili',
                  'Superati': 'superati',
                  'Da correggere': 'falliti',
                  'Nota': 'nota',
                }),
              ),
            ),
            for (final s in specifiche)
              ListTile(
                dense: true,
                leading: switch (s['esito']) {
                  'superata' => Icon(Icons.check_circle_outline, color: Colors.green.shade800, semanticLabel: 'Superata'),
                  'non_superata' => Icon(Icons.error_outline, color: tema.colorScheme.error, semanticLabel: 'Non superata'),
                  _ => Icon(Icons.remove_circle_outline, color: tema.colorScheme.onSurfaceVariant, semanticLabel: esitiSpecifica[s['esito']]),
                },
                title: Text(testoDi(s['nome'])),
                subtitle: Text([
                  esitiSpecifica[s['esito']] ?? testoDi(s['esito']),
                  if ((s['applicabili'] as num? ?? 0) > 0) '${s['falliti'] ?? 0} da correggere su ${s['applicabili']}',
                  testoDi(s['nota']),
                ].where((x) => x.isNotEmpty).join(' · ')),
              ),
          ]),
        ),
      ],
    );
  }
}

/// Gli esiti di una verifica in una finestra, da una scheda senza il modello accanto: toccando un esito si va al
/// Visualizzatore, che lo evidenzia.
Future<void> apriVerificaBim(BuildContext context, String id) {
  final stato = context.read<StatoBim>();
  return showDialog<void>(
    context: context,
    builder: (c) => PointerInterceptor(
      child: ChangeNotifierProvider.value(
        value: stato,
        child: Dialog(
          insetPadding: const EdgeInsets.all(12),
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 720, maxHeight: 760),
            child: EsitiVerifica(
              id: id,
              controllo: _VersoIlVisualizzatore((m) {
                Navigator.pop(c);
                stato.mostraNelModello([m]);
              }),
              indietro: () => Navigator.pop(c),
            ),
          ),
        ),
      ),
    ),
  );
}

class _VersoIlVisualizzatore extends ControlloVistaBim {
  _VersoIlVisualizzatore(this.vai);

  final void Function(Map<String, Object?>) vai;

  @override
  void invia(Map<String, Object?> messaggio) => vai(messaggio);
}
