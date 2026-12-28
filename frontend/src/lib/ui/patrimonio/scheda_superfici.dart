import 'package:flutter/material.dart';
import 'package:intl/intl.dart';

import '../comune/campi_scheda.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'api_patrimonio.dart';
import 'schema_superfici.dart';

/// Patrimonio → Sedi → scheda della sede → Superfici (28/12/2026): tutte le superfici che il database conosce, ciascuna con
/// che cosa misura, che cosa comprende e da dove viene, e lo schema che le distingue (`GET /patrimonio/sedi/<id>/superfici`).
/// Quelle della sede si modificano qui; le altre si leggono dalla pagina indicata.
class SchedaSuperfici extends StatefulWidget {
  const SchedaSuperfici({super.key, required this.sedeId, this.onModificata});

  final int sedeId;

  /// Dopo una modifica: la scheda generale mostra gli stessi campi.
  final VoidCallback? onModificata;

  @override
  State<SchedaSuperfici> createState() => _SchedaSuperficiState();
}

class _SchedaSuperficiState extends State<SchedaSuperfici> {
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  late Future<Map<String, dynamic>> _dati = _leggi();
  Map<String, dynamic>? _ultimi;
  String? _scelta;

  Future<Map<String, dynamic>> _leggi() async =>
      _ultimi = await _ap.api.get('$percorsoPatrimonio/sedi/${widget.sedeId}/superfici') as Map<String, dynamic>;

  static final _numero = NumberFormat('#,##0.##', 'it_IT');

  Future<void> _salva(Map<String, dynamic> voce, String testo) async {
    await _ap.modifica('sedi', widget.sedeId, {voce['campo'] as String: testo.trim().isEmpty ? null : testo.trim()});
    widget.onModificata?.call();
    final nuovi = _leggi();
    await nuovi;
    if (mounted) setState(() => _dati = nuovi);
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: () => setState(() => _dati = _leggi()),
        builder: (context, dati) => _pagina(context, _ultimi ?? dati),
      );

  Widget _pagina(BuildContext context, Map<String, dynamic> dati) {
    final voci = (dati['voci'] as List? ?? const []).cast<Map<String, dynamic>>();
    final chiavi = [for (final v in voci) if (zoneSchema.containsKey(v['chiave'])) v['chiave'] as String];
    final controlli = (dati['controlli'] as List? ?? const []).cast<String>();
    final tema = Theme.of(context);
    final schema = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SchemaSuperfici(voci: chiavi, scelta: _scelta, onScelta: (v) => setState(() => _scelta = v)),
      const SizedBox(height: 4),
      Text(
        _scelta == null
            ? 'I numeri sono quelli dell\'elenco. Scegli una voce, qui o nell\'elenco, per vedere che cosa misura.'
            : '${voci.firstWhere((v) => v['chiave'] == _scelta)['misura']}',
        key: const ValueKey('superfici-spiegazione'),
        style: tema.textTheme.bodyMedium,
      ),
      if (controlli.isNotEmpty) ...[
        const SizedBox(height: 16),
        Text('Da controllare', style: tema.textTheme.titleSmall),
        for (final c in controlli)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(Icons.report_problem_outlined, size: 18, color: tema.colorScheme.error),
              const SizedBox(width: 8),
              Expanded(child: Text(c)),
            ]),
          ),
      ],
      const SizedBox(height: 12),
      Align(
        alignment: Alignment.centerLeft,
        child: ScaricaTabella(
          titolo: 'Superfici della sede ${widget.sedeId}',
          intestazioni: const ['Superficie', 'm²', 'Che cosa misura', 'Comprende', 'Non comprende', 'Fonte'],
          righe: () => [for (final v in voci) [v['nome'], v['valore'], v['misura'], v['comprende'], v['esclude'], v['fonte']]],
        ),
      ),
    ]);
    final elenco = Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      for (final g in (dati['gruppi'] as List? ?? const []).cast<Map<String, dynamic>>())
        if (voci.any((v) => v['gruppo'] == g['chiave'])) ...[
          Padding(
            padding: const EdgeInsets.only(top: 12, bottom: 4),
            child: Text('${g['nome']}', style: tema.textTheme.titleSmall),
          ),
          for (final v in voci) if (v['gruppo'] == g['chiave']) _voce(context, v, chiavi.indexOf('${v['chiave']}') + 1),
        ],
    ]);
    return LayoutBuilder(builder: (context, spazio) {
      if (spazio.maxWidth < 1000) {
        return ListView(padding: const EdgeInsets.all(16), children: [schema, elenco]);
      }
      // lo schema resta in vista mentre si scorre l'elenco
      return Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(child: SingleChildScrollView(padding: const EdgeInsets.all(16), child: schema)),
        const VerticalDivider(width: 1),
        Expanded(child: SingleChildScrollView(padding: const EdgeInsets.fromLTRB(16, 4, 16, 16), child: elenco)),
      ]);
    });
  }

  Widget _voce(BuildContext context, Map<String, dynamic> v, int numero) {
    final tema = Theme.of(context);
    final chiave = '${v['chiave']}', scelta = chiave == _scelta;
    final colore = zoneSchema[chiave]?.colore ?? tema.colorScheme.outline;
    final valore = v['valore'] as num?;
    final righe = v['righe'] as int?, senza = v['senza_dato'] as int? ?? 0;
    final modificabile = v['campo'] != null && !soloConsultazione(context);
    final piccolo = tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.onSurfaceVariant);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Material(
        color: scelta ? colore.withValues(alpha: 0.12) : tema.colorScheme.surfaceContainerLowest,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(6),
          side: BorderSide(color: scelta ? colore : tema.colorScheme.outlineVariant, width: scelta ? 1.6 : 1),
        ),
        clipBehavior: Clip.antiAlias,
        child: InkWell(
          key: ValueKey('superficie-$chiave'),
          onTap: () => setState(() => _scelta = scelta ? null : chiave),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(10, 8, 12, 8),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              CircleAvatar(
                radius: 12,
                backgroundColor: colore,
                child: Text('$numero', style: const TextStyle(color: Colors.white, fontSize: 12, fontWeight: FontWeight.w700)),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${v['nome']}', style: tema.textTheme.bodyLarge?.copyWith(fontWeight: FontWeight.w500)),
                  Text('${v['misura']}'),
                  const SizedBox(height: 2),
                  Text('Comprende ${v['comprende']}. Non comprende ${v['esclude']}.', style: piccolo),
                  Text(
                    [
                      'Da ${v['fonte']}',
                      if (righe != null && righe > 0) '$righe ${righe == 1 ? 'riga sommata' : 'righe sommate'}',
                      if (senza > 0) '$senza senza il dato',
                    ].join(' · '),
                    style: piccolo,
                  ),
                ]),
              ),
              const SizedBox(width: 12),
              SizedBox(
                width: 150,
                child: modificabile
                    ? CasellaScheda(
                        key: ValueKey('casella-$chiave-$valore'),
                        etichetta: '${v['nome']} m²',
                        testo: valore == null ? '' : '$valore'.replaceAll('.0', '').replaceAll('.', ','),
                        destra: true,
                        suggerimento: 'm²',
                        onSalva: (t) => _salva(v, t),
                      )
                    : Text(
                        valore == null ? '—' : '${_numero.format(valore)} m²',
                        textAlign: TextAlign.right,
                        style: tema.textTheme.titleMedium,
                      ),
              ),
            ]),
          ),
        ),
      ),
    );
  }
}
