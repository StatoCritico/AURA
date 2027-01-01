import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'computi_cambio.dart';
import 'computi_prezzi.dart';
import 'computi_soa.dart';
import 'computi_tol.dart';

const baseVerifiche = '/api/v1/contabilita/computi-verifiche';
const baseTol = '/api/v1/contabilita/computi-tol';

/// Il computo su cui lavorano i controlli: un file XPWE o una bozza.
typedef ComputoScelto = ({String oggetto, String id, String titolo, int? contratto});

extension IndirizzoComputo on ComputoScelto {
  String get verifiche => '$baseVerifiche/$oggetto/$id';
  String get tol => '$baseTol/$oggetto/$id';
}

/// «Controlli e gara»: prezzi, altro prezzario, TOL e categorie SOA di un file o di una bozza. [prima] salva le modifiche in sospeso (falso:
/// non si apre); [cambiato] si chiama quando nasce una bozza nuova.
class MenuControlli extends StatelessWidget {
  const MenuControlli({super.key, required this.api, required this.computo, this.prima, this.cambiato, this.attivo = true});

  final ApiClient api;
  final ComputoScelto computo;
  final Future<bool> Function()? prima;
  final VoidCallback? cambiato;
  final bool attivo;

  Future<void> _apri(BuildContext context, Widget Function() finestra) async {
    if (prima != null && !await prima!()) return;
    if (!context.mounted) return;
    if (await showDialog<bool>(context: context, builder: (_) => finestra()) == true) cambiato?.call();
  }

  @override
  Widget build(BuildContext context) => MenuAnchor(
        builder: (_, c, _) => OutlinedButton.icon(
          key: const ValueKey('controlli'),
          onPressed: attivo ? () => c.isOpen ? c.close() : c.open() : null,
          icon: const Icon(Icons.fact_check_outlined),
          label: const Text('Controlli e gara'),
        ),
        menuChildren: [
          for (final (icona, testo, finestra) in <(IconData, String, Widget Function())>[
            (Icons.price_check_outlined, 'Controlla i prezzi', () => FinestraPrezzi(api: api, computo: computo)),
            (Icons.swap_horiz, 'Passa a un altro prezzario', () => FinestraCambio(api: api, computo: computo)),
            (Icons.pie_chart_outline, 'TOL per la revisione dei prezzi', () => FinestraTol(api: api, computo: computo)),
            (Icons.category_outlined, 'Categorie SOA e manodopera', () => FinestraSoa(api: api, computo: computo)),
          ])
            MenuItemButton(leadingIcon: Icon(icona), onPressed: () => _apri(context, finestra), child: Text(testo)),
        ],
      );
}

/// Stampa di un prospetto preparato dall'API: PDF, Excel, LibreOffice.
class MenuStampa extends StatelessWidget {
  const MenuStampa({super.key, required this.api, required this.percorso, required this.nome, this.testo = 'Stampa', this.query = const {}});

  final ApiClient api;
  final String percorso, nome, testo;
  final Map<String, String> query;

  Future<void> _scarica(BuildContext context, String formato) async {
    try {
      await salvaFile(api, percorso, '$nome.$formato', query: {...query, 'formato': formato});
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => AzioneModifica(
        child: MenuAnchor(
          builder: (_, c, _) => OutlinedButton.icon(onPressed: () => c.isOpen ? c.close() : c.open(), icon: const Icon(Icons.print_outlined), label: Text(testo)),
          menuChildren: [
            for (final (f, t) in const [('pdf', 'PDF'), ('xlsx', 'Excel'), ('ods', 'LibreOffice')]) MenuItemButton(onPressed: () => _scarica(context, f), child: Text(t)),
          ],
        ),
      );
}

/// Righe di avviso, una sotto l'altra.
class Avvisi extends StatelessWidget {
  const Avvisi(this.testi, {super.key});

  final List<Object?> testi;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        for (final t in testi)
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 3),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(Icons.info_outline, size: 18, color: Theme.of(context).colorScheme.tertiary),
              const SizedBox(width: 8),
              Expanded(child: Text('$t')),
            ]),
          ),
      ]);
}
