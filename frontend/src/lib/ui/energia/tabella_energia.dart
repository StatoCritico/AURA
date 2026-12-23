import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comuni.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import 'importa.dart';

const filtroSede = FiltroSuperiore('sede_id', 'sedi', 'Sede');

/// Archivio di Energia: la griglia di Patrimonio con il filtro della sede e, dove c'è un foglio dell'ufficio da
/// leggere, la barra con «Importa da Excel o CSV». Dopo l'importazione la tabella si ricarica. Nella scheda singola
/// [percorso] (campo con un file o una cartella) ha il pulsante «Copia il percorso».
class TabellaEnergia extends StatefulWidget {
  const TabellaEnergia({
    super.key,
    required this.tabella,
    this.schede = const [],
    this.controllerSchede,
    this.importa = false,
    this.spiegazione,
    this.percorso,
    this.suImportato,
  });

  final String tabella;
  final List<Scheda> schede;
  final TabController? controllerSchede;
  final bool importa;
  final String? spiegazione;
  final String? percorso;
  final VoidCallback? suImportato;

  @override
  State<TabellaEnergia> createState() => _TabellaEnergiaState();
}

class _TabellaEnergiaState extends State<TabellaEnergia> {
  int _versione = 0;

  List<Widget> _azioni(BuildContext context, Map<String, dynamic> riga) {
    final percorso = '${riga[widget.percorso] ?? ''}';
    return [
      if (percorso.isNotEmpty)
        OutlinedButton.icon(
          key: const ValueKey('copia-percorso'),
          icon: const Icon(Icons.content_copy_outlined),
          label: const Text('Copia il percorso'),
          onPressed: () async {
            await Clipboard.setData(ClipboardData(text: percorso));
            if (context.mounted) mostraMessaggio(context, 'Copiato: $percorso');
          },
        ),
    ];
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (widget.importa || widget.spiegazione != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
            child: Row(children: [
              if (widget.importa) ...[
                AzioneModifica(child: ImportaEnergia(suImportato: () {
                  setState(() => _versione++);
                  widget.suImportato?.call();
                })),
                const SizedBox(width: 12),
              ],
              if (MediaQuery.sizeOf(context).width >= 600) // sul telefono il testo resterebbe schiacciato accanto al pulsante
                Expanded(child: Text(widget.spiegazione ?? '', style: Theme.of(context).textTheme.bodySmall)),
            ]),
          ),
        Expanded(
          child: PaginaTabella(
            key: ValueKey('${widget.tabella}-$_versione'),
            tabella: widget.tabella,
            schede: widget.schede,
            controllerSchede: widget.controllerSchede,
            filtriSuperiori: const [filtroSede],
            azioniScheda: widget.percorso == null ? null : _azioni,
          ),
        ),
      ]);
}
