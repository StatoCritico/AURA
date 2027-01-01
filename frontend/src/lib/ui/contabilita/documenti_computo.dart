import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import 'computo_pdf.dart';
import 'disciplinare.dart';
import 'offerta.dart';

/// Strumenti che lavorano su un computo (progettazione/aura_computi_documenti.md): lettura da PDF, disciplinare tecnico, congruità
/// dell'offerta. Pulsanti in fila sul computer, un menu solo sul telefono; ognuno apre la sua finestra.
class StrumentiComputo extends StatelessWidget {
  const StrumentiComputo({super.key, required this.api, required this.ambito, required this.alCambio, this.scegli = scegliFile});

  final ApiClient api;

  /// `contratto_id` e `ordine_id`, se scelti.
  final Map<String, String> ambito;

  /// Dopo una finestra che può aver creato un computo o un file.
  final VoidCallback alCambio;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  Widget build(BuildContext context) {
    final voci = <(String, String, IconData, Widget Function())>[
      ('computo-da-pdf', 'Computo da PDF', Icons.picture_as_pdf_outlined, () => FinestraPdf(api: api, ambito: ambito, scegli: scegli)),
      ('disciplinare', 'Disciplinare tecnico', Icons.article_outlined, () => FinestraDisciplinari(api: api, ambito: ambito, scegli: scegli)),
      ('congruita', 'Congruità dell\'offerta', Icons.balance_outlined, () => FinestraOfferte(api: api, ambito: ambito, scegli: scegli)),
    ];
    Future<void> apri(Widget Function() finestra) async {
      await showDialog<void>(context: context, builder: (_) => finestra());
      if (context.mounted) alCambio();
    }

    if (MediaQuery.sizeOf(context).width < 700) {
      return MenuAnchor(
        builder: (_, c, _) => OutlinedButton.icon(
            key: const ValueKey('strumenti-computo'), onPressed: () => c.isOpen ? c.close() : c.open(), icon: const Icon(Icons.handyman_outlined), label: const Text('PDF, disciplinare, offerta')),
        menuChildren: [for (final (k, t, i, f) in voci) MenuItemButton(key: ValueKey(k), leadingIcon: Icon(i), onPressed: () => apri(f), child: Text(t))],
      );
    }
    return Wrap(spacing: 8, runSpacing: 8, children: [for (final (k, t, i, f) in voci) OutlinedButton.icon(key: ValueKey(k), onPressed: () => apri(f), icon: Icon(i), label: Text(t))]);
  }
}
