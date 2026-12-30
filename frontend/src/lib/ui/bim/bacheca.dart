import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'comuni_bim.dart';
import 'segnalazione_nuova.dart';

Color coloreStatoSegnalazione(BuildContext context, Object? stato) => switch (stato) {
      'Aperta' => Theme.of(context).colorScheme.error,
      'In corso' => Colors.orange.shade900,
      'Da verificare' => Colors.purple.shade700,
      'Risolta' || 'Chiusa' => Colors.green.shade800,
      _ => Theme.of(context).colorScheme.onSurfaceVariant,
    };

/// Risolta o chiusa, anche con le parole di un BCF inglese (le stesse di common/bim/avvisi.py).
bool segnalazioneChiusa(Riga s) => const {'risolta', 'chiusa', 'resolved', 'closed'}.contains(testoDi(s['stato']).toLowerCase());

bool segnalazioneScaduta(Riga s) {
  final d = daIso(s['scadenza'] as String?);
  return d != null && isoData(d).compareTo(isoData(DateTime.now())) < 0 && !segnalazioneChiusa(s);
}

/// Le segnalazioni per stato. Sul computer le colonne stanno affiancate e le schede si trascinano; sul telefono si vede una colonna
/// alla volta e si usa «Sposta in», che c'è sempre (anche per chi non può trascinare).
class BachecaSegnalazioni extends StatefulWidget {
  const BachecaSegnalazioni({super.key, required this.segnalazioni, required this.apri, required this.sposta});

  final List<Riga> segnalazioni;
  final void Function(String id) apri;
  final Future<void> Function(Riga segnalazione, String stato) sposta;

  static const affiancate = 700.0;

  @override
  State<BachecaSegnalazioni> createState() => _BachecaSegnalazioniState();
}

class _BachecaSegnalazioniState extends State<BachecaSegnalazioni> {
  String _colonna = 'Aperta';
  final _orizzontale = ScrollController();

  @override
  void dispose() {
    _orizzontale.dispose();
    super.dispose();
  }

  /// Gli stati dell'app, poi quelli che ha portato un BCF.
  List<String> get _stati => {
        ...statiSegnalazione.keys,
        for (final s in widget.segnalazioni) if (testoDi(s['stato']).isNotEmpty) testoDi(s['stato']),
      }.toList();

  List<Riga> _di(String stato) => [for (final s in widget.segnalazioni) if (testoDi(s['stato']) == stato) s];

  @override
  Widget build(BuildContext context) => LayoutBuilder(builder: (context, spazio) {
        final stati = _stati;
        if (spazio.maxWidth < BachecaSegnalazioni.affiancate) return _stretta(stati);
        final larga = (spazio.maxWidth / stati.length).clamp(230.0, 420.0);
        return Scrollbar(
          controller: _orizzontale,
          child: ListView(controller: _orizzontale, scrollDirection: Axis.horizontal, children: [
            for (final s in stati) SizedBox(width: larga, child: _bersaglio(s)),
          ]),
        );
      });

  Widget _stretta(List<String> stati) {
    if (!stati.contains(_colonna)) _colonna = stati.first;
    final voci = _di(_colonna);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SizedBox(
        height: 48,
        child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 12), children: [
          for (final s in stati)
            Padding(
              padding: const EdgeInsets.only(right: 6),
              child: ChoiceChip(
                key: ValueKey('bacheca-stato-$s'),
                label: Text('$s (${_di(s).length})'),
                selected: s == _colonna,
                onSelected: (_) => setState(() => _colonna = s),
              ),
            ),
        ]),
      ),
      Expanded(
        child: voci.isEmpty
            ? const Center(child: Text('Nessuna segnalazione in questo stato.'))
            : ListView(padding: const EdgeInsets.all(12), children: [for (final s in voci) _scheda(s)]),
      ),
    ]);
  }

  Widget _bersaglio(String stato) => DragTarget<Riga>(
        key: ValueKey('bacheca-$stato'),
        onWillAcceptWithDetails: (d) => testoDi(d.data['stato']) != stato,
        onAcceptWithDetails: (d) => widget.sposta(d.data, stato),
        builder: (context, sopra, _) {
          final tema = Theme.of(context);
          final voci = _di(stato);
          return Container(
            margin: const EdgeInsets.fromLTRB(6, 4, 6, 8),
            decoration: BoxDecoration(
              color: sopra.isEmpty ? tema.colorScheme.surfaceContainerLow : tema.colorScheme.primaryContainer,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Padding(
                padding: const EdgeInsets.all(10),
                child: Row(children: [
                  Icon(Icons.circle, size: 10, color: coloreStatoSegnalazione(context, stato)),
                  const SizedBox(width: 6),
                  Expanded(child: Text(stato, style: tema.textTheme.titleSmall, overflow: TextOverflow.ellipsis)),
                  Text('${voci.length}'),
                ]),
              ),
              Expanded(
                child: ListView(padding: const EdgeInsets.symmetric(horizontal: 8), children: [
                  for (final s in voci)
                    if (soloConsultazione(context))
                      _scheda(s)
                    else
                      Draggable<Riga>(
                        data: s,
                        feedback: SizedBox(width: 230, child: Material(color: Colors.transparent, child: Opacity(opacity: 0.9, child: _scheda(s, viva: false)))),
                        childWhenDragging: Opacity(opacity: 0.35, child: _scheda(s, viva: false)),
                        child: _scheda(s),
                      ),
                ]),
              ),
            ]),
          );
        },
      );

  Widget _scheda(Riga s, {bool viva = true}) {
    final tema = Theme.of(context);
    final scaduta = segnalazioneScaduta(s);
    return Card(
      key: viva ? ValueKey('bacheca-scheda-${s['id']}') : null,
      margin: const EdgeInsets.only(bottom: 8),
      color: Theme.of(context).colorScheme.surfaceContainerLowest, // la colonna ha il colore predefinito delle schede
      child: InkWell(
        onTap: viva ? () => widget.apri('${s['id']}') : null,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(10, 6, 0, 10),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.only(top: 6),
                  child: Text('${s['numero'] == null ? '' : '${s['numero']}. '}${testoDi(s['titolo'])}', maxLines: 3, overflow: TextOverflow.ellipsis),
                ),
              ),
              if (viva)
                AzioneModifica(
                  child: PopupMenuButton<String>(
                    key: ValueKey('bacheca-sposta-${s['id']}'),
                    tooltip: 'Sposta in',
                    icon: const Icon(Icons.more_vert, size: 18),
                    onSelected: (v) => widget.sposta(s, v),
                    itemBuilder: (_) => [
                      const PopupMenuItem(enabled: false, height: 32, child: Text('Sposta in')),
                      for (final v in statiSegnalazione.keys)
                        if (v != s['stato']) voceMenu(v, v),
                    ],
                  ),
                ),
            ]),
            const SizedBox(height: 4),
            Wrap(spacing: 6, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
              if (testoDi(s['priorita']).isNotEmpty) EtichettaStato('Priorità ${testoDi(s['priorita']).toLowerCase()}'),
              if (testoDi(s['assegnato_a']).isNotEmpty) Text(testoDi(s['assegnato_a']), style: tema.textTheme.bodySmall),
              if (s['scadenza'] != null)
                Text('scade il ${formatData(s['scadenza'])}',
                    style: tema.textTheme.bodySmall
                        ?.copyWith(color: scaduta ? tema.colorScheme.error : null, fontWeight: scaduta ? FontWeight.w600 : null)),
            ]),
          ]),
        ),
      ),
    );
  }
}
