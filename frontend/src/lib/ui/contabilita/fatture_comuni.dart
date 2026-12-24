import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import 'comune.dart';

const percorsoFatture = '$baseContabilita/fatture';

const nomiStati = {
  'ricevuta': 'Ricevuta', 'verificata': 'Verificata', 'contestata': 'Contestata', 'rifiutata': 'Rifiutata',
  'liquidata': 'Liquidata', 'pagata': 'Pagata', //
};

const nomiCampi = {
  'numero': 'numero', 'data': 'data', 'fornitore': 'fornitore', 'fornitore_piva': 'partita IVA', 'imponibile': 'imponibile',
  'iva': 'IVA', 'totale': 'totale', //
};

/// Icona, colore e nome di un esito: il colore non è mai l'unica informazione.
(IconData, Color, String) aspettoEsito(BuildContext context, String? esito) {
  final scuro = Theme.of(context).brightness == Brightness.dark;
  return switch (esito) {
    'ok' => (Icons.check_circle_outline, scuro ? Colors.green.shade300 : Colors.green.shade800, 'A posto'),
    'attenzione' => (Icons.warning_amber_outlined, scuro ? Colors.orange.shade300 : Colors.orange.shade900, 'Da controllare'),
    'errore' => (Icons.error_outline, Theme.of(context).colorScheme.error, 'Non torna'),
    'info' => (Icons.info_outline, Theme.of(context).colorScheme.primary, 'Nota'),
    _ => (Icons.help_outline, Theme.of(context).colorScheme.outline, 'Non verificabile'),
  };
}

class IconaEsito extends StatelessWidget {
  const IconaEsito(this.esito, {super.key, this.dettaglio, this.dimensione = 20});

  final String? esito, dettaglio;
  final double dimensione;

  @override
  Widget build(BuildContext context) {
    final (icona, colore, nome) = aspettoEsito(context, esito);
    return Tooltip(
        message: dettaglio == null || dettaglio!.isEmpty ? nome : '$nome: $dettaglio',
        child: Icon(icona, color: colore, size: dimensione, semanticLabel: nome));
  }
}

/// Una verifica con icona, testo e, se c'è, la differenza in euro.
class RigaVerifica extends StatelessWidget {
  const RigaVerifica({super.key, required this.esito, required this.testo, this.titolo, this.differenza});

  final String esito, testo;
  final String? titolo;
  final Object? differenza;

  @override
  Widget build(BuildContext context) => Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          IconaEsito(esito),
          const SizedBox(width: 8),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              if (titolo != null) Text(titolo!, style: const TextStyle(fontWeight: FontWeight.w600)),
              Text(testo),
              if (_scarto != 0) Text('Differenza: ${euro(differenza)} €', style: Theme.of(context).textTheme.bodySmall),
            ]),
          ),
        ]),
      );

  num get _scarto => num.tryParse('${differenza ?? 0}') ?? 0;
}

class EtichettaStato extends StatelessWidget {
  const EtichettaStato(this.testo, {super.key, this.allarme = false});

  final String testo;
  final bool allarme;

  @override
  Widget build(BuildContext context) {
    final c = Theme.of(context).colorScheme;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(color: allarme ? c.errorContainer : c.secondaryContainer, borderRadius: BorderRadius.circular(8)),
      child: Text(testo, style: TextStyle(fontSize: 12, color: allarme ? c.onErrorContainer : c.onSecondaryContainer)),
    );
  }
}

/// Coppie nome e valore che vanno a capo secondo lo spazio.
class Dati extends StatelessWidget {
  const Dati(this.voci, {super.key});

  final List<(String, String?)> voci;

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant);
    return Wrap(spacing: 24, runSpacing: 10, children: [
      for (final (nome, valore) in voci)
        if (valore != null && valore.isNotEmpty)
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 420),
            child: MergeSemantics(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                Text(nome, style: stile),
                SelectableText(valore),
              ]),
            ),
          ),
    ]);
  }
}

/// Data scelta dal calendario, che si può togliere. [valore] in forma aaaa-mm-gg.
class CampoData extends StatelessWidget {
  const CampoData({super.key, required this.etichetta, required this.valore, required this.suCambio, this.larghezza = 190, this.obbligatoria = false});

  final String etichetta;
  final String? valore;
  final ValueChanged<String?> suCambio;
  final double larghezza;
  final bool obbligatoria;

  @override
  Widget build(BuildContext context) {
    Future<void> scegli() async {
      final d = await scegliData(context, daIso(valore));
      if (d != null) suCambio(isoData(d));
    }

    return SizedBox(
      width: larghezza,
      child: InkWell(
        onTap: scegli,
        child: InputDecorator(
          isEmpty: valore == null,
          decoration: InputDecoration(
            labelText: etichetta,
            isDense: true,
            suffixIcon: valore == null || obbligatoria
                ? const Icon(Icons.calendar_today_outlined, size: 18)
                : IconButton(icon: const Icon(Icons.clear, size: 18), tooltip: 'Togli la data', onPressed: () => suCambio(null)),
          ),
          child: Text(valore == null ? '' : giorno(valore)),
        ),
      ),
    );
  }
}

/// Finestra con un modulo: larghezza adatta al telefono, errore dentro la finestra, pulsanti fermi durante l'invio.
class FinestraModulo extends StatefulWidget {
  const FinestraModulo({super.key, required this.titolo, required this.contenuto, required this.salva, this.etichetta = 'Salva', this.larghezza = 560});

  final String titolo, etichetta;
  final double larghezza;
  final Widget contenuto;

  /// Il risultato con cui si chiude la finestra; un'eccezione resta scritta nella finestra.
  final Future<Object?> Function() salva;

  @override
  State<FinestraModulo> createState() => _FinestraModuloState();
}

class _FinestraModuloState extends State<FinestraModulo> {
  String? _errore;
  bool _inCorso = false;

  Future<void> _salva() async {
    setState(() {
      _inCorso = true;
      _errore = null;
    });
    try {
      final r = await widget.salva();
      if (mounted) Navigator.pop(context, r ?? true);
    } on Annullato {
      if (mounted) setState(() => _inCorso = false);
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _inCorso = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => PointerInterceptor(
        child: AlertDialog(
          insetPadding: const EdgeInsets.symmetric(horizontal: 12, vertical: 24),
          title: Text(widget.titolo),
          content: SizedBox(
            width: widget.larghezza,
            child: SingleChildScrollView(
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
                const SizedBox(height: 6),
                widget.contenuto,
                if (_errore != null)
                  Padding(
                    padding: const EdgeInsets.only(top: 12),
                    child: Semantics(liveRegion: true, child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
                  ),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: _inCorso ? null : () => Navigator.pop(context), child: const Text('Annulla')),
            FilledButton(
              key: const ValueKey('salva-modulo'),
              onPressed: _inCorso ? null : _salva,
              child: _inCorso ? const SizedBox.square(dimension: 18, child: CircularProgressIndicator(strokeWidth: 2)) : Text(widget.etichetta),
            ),
          ],
        ),
      );
}

/// Importo da mostrare in una casella: «1234.50» → «1.234,50».
String inCasella(Object? v) => v == null ? '' : euro(v);
