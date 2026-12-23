import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'procedimento_api.dart';

/// Procedimento → Riepilogo economico: dal contratto al pagato, con varianti, SAL, pagamenti e incarichi collegati.
class EconomicoProcedimento extends StatefulWidget {
  const EconomicoProcedimento({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<EconomicoProcedimento> createState() => _EconomicoProcedimentoState();
}

class _EconomicoProcedimentoState extends State<EconomicoProcedimento> {
  late Future<Map<String, dynamic>> _dati = _leggi();

  Future<Map<String, dynamic>> _leggi() => ProcedimentoApi(apiDi(context)).leggi(widget.contrattoId, 'economico');

  void _ricarica() => setState(() {
              _dati = _leggi();
            });

  Future<void> _aggiungi(List<Map<String, dynamic>> tipi) async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => _NuovaVoce(contrattoId: widget.contrattoId, tipi: tipi));
    if (fatto == true && mounted) _ricarica();
  }

  Future<void> _togli(Map<String, dynamic> v) async {
    if (!await conferma(context, 'Togli la voce', '${v['etichetta']} di ${euro(v['importo'])}: la voce si cancella dal riepilogo.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('${ProcedimentoApi.base}/${widget.contrattoId}/economico/voci/${v['id']}');
      if (mounted) _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Un incarico con più ruoli sullo stesso lavoro è una riga sola: il suo importo si conta una volta.
  static List<(String, Object?)> _righeIncarichi(List<Map<String, dynamic>> incarichi) {
    final gruppi = <String, List<Map<String, dynamic>>>{};
    for (final i in incarichi) {
      if (i['interno'] == true) continue;
      gruppi.putIfAbsent(i['importo_dal_contratto'] == true ? 'c${i['contratto_id']}' : 'r${i['id']}', () => []).add(i);
    }
    return [
      for (final g in gruppi.values)
        ('${g.first['nome'] ?? '—'}${g.first['contratto'] == null ? '' : ' (${g.first['contratto']})'}: '
            '${g.map((i) => i['tipo_ruolo'] ?? 'ruolo').join(', ')}', g.first['compenso']),
    ];
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final r = d['riepilogo'] as Map<String, dynamic>;
          final voci = (d['voci'] as List).cast<Map<String, dynamic>>();
          final incarichi = (d['incarichi'] as List).cast<Map<String, dynamic>>();
          final tema = Theme.of(context);
          String perc(Object? v) => v is num ? ' (${v.toStringAsFixed(2).replaceAll('.', ',')}%)' : '';
          Widget riga(String nome, Object? valore, {String coda = '', bool forte = false}) {
            if (valore == null && !forte) return const SizedBox.shrink();
            final stile = forte ? tema.textTheme.titleSmall : null;
            return Container(
              constraints: const BoxConstraints(maxWidth: 760), // l'importo resta vicino al suo nome
              padding: const EdgeInsets.symmetric(vertical: 3),
              child: Row(children: [
                Expanded(flex: 3, child: Text(nome, style: stile)),
                const SizedBox(width: 12),
                Expanded(flex: 2, child: Text(valore == null ? 'manca' : '${euro(valore)}$coda', style: stile, textAlign: TextAlign.right)),
              ]),
            );
          }

          return ListView(padding: const EdgeInsets.all(12), children: [
            Avvisi(r['avvisi'] as List),
            const Padding(padding: EdgeInsets.symmetric(vertical: 8), child: Text('Importi al netto dell\'IVA. Le quantità che mancano non sono contate.')),
            Sezione(
              titolo: 'Contratto',
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                riga('Base di gara o preventivo', r['importo_base']),
                riga('Importo del contratto', r['importo_contratto'], forte: true, coda: r['ribasso'] is num ? ' · ribasso${perc(r['ribasso'])}' : ''),
                riga('di cui oneri della sicurezza', r['oneri_sicurezza']),
                riga('di cui manodopera', r['manodopera']),
                riga('Varianti e modifiche', r['varianti'], coda: perc(r['varianti_percentuale'])),
                riga('Opzioni attivate', r['opzioni_attivate']),
                riga('Opzioni previste, non ancora conteggiate', r['opzioni_attivate'] == null ? r['opzioni_previste'] : null),
                riga('Revisione prezzi', r['revisione_prezzi']),
                const Divider(),
                riga('Importo aggiornato', r['importo_aggiornato'], forte: true),
                riga('Importo finale (conto finale)', r['importo_finale']),
                riga('Importo con IVA', r['importo_con_iva'], coda: perc(r['iva_percentuale'])),
              ]),
            ),
            Sezione(
              titolo: 'Esecuzione',
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                riga('Ordini di lavoro emessi', r['ordinato']),
                riga('Contabilizzato (ultimo SAL)', r['contabilizzato'], coda: perc(r['contabilizzato_percentuale'])),
                riga('Pagato', r['pagato']),
                riga('Ancora da pagare', r['da_pagare'], forte: true),
                riga('Penali', r['penali']),
              ]),
            ),
            if (incarichi.isNotEmpty || r['altre_spese'] != null || r['incentivi'] != null)
              Sezione(
                titolo: 'Costo complessivo del lavoro',
                child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  riga('Incarichi e servizi collegati (${r['numero_incarichi']})', r['incarichi']),
                  riga('Altre spese', r['altre_spese']),
                  riga('Lavori, incarichi e altre spese', r['costo_complessivo'], forte: true),
                  riga('Incentivi (a parte)', r['incentivi']),
                  const Divider(),
                  for (final (nome, importo) in _righeIncarichi(incarichi)) riga(nome, importo, forte: importo == null),
                ]),
              ),
            Sezione(
              titolo: 'Varianti, SAL e pagamenti',
              azioni: [
                if (d['modificabile'] == true)
                  AzioneModifica(
                    child: OutlinedButton.icon(
                        onPressed: () => _aggiungi((d['tipi'] as List).cast<Map<String, dynamic>>()),
                        icon: const Icon(Icons.add),
                        label: const Text('Aggiungi')),
                  ),
              ],
              child: voci.isEmpty
                  ? const Text('Nessuna voce. SAL e certificati di pagamento redatti in AURA compaiono da soli; gli altri si aggiungono a mano.')
                  : Column(children: [
                      for (final v in voci)
                        ListTile(
                          dense: true,
                          contentPadding: EdgeInsets.zero,
                          title: Text('${v['etichetta']}${v['numero'] == null ? '' : ' n. ${v['numero']}'}: ${euro(v['importo'])}'),
                          subtitle: Text([
                            formatData(v['data']),
                            if (v['descrizione'] != null) '${v['descrizione']}',
                            if (v['bozza_id'] != null) 'atto di AURA',
                            if (v['doppia'] == true) 'già presente come atto: non conteggiata',
                          ].join(' · ')),
                          onTap: v['bozza_id'] == null ? null : () => apriBozza(context, '${v['bozza_id']}'),
                          trailing: v['bozza_id'] != null || d['modificabile'] != true
                              ? null
                              : AzioneModifica(child: IconButton(onPressed: () => _togli(v), icon: const Icon(Icons.delete_outline), tooltip: 'Togli')),
                        ),
                    ]),
            ),
          ]);
        },
      );
}

class _NuovaVoce extends StatefulWidget {
  const _NuovaVoce({required this.contrattoId, required this.tipi});

  final String contrattoId;
  final List<Map<String, dynamic>> tipi;

  @override
  State<_NuovaVoce> createState() => _NuovaVoceState();
}

class _NuovaVoceState extends State<_NuovaVoce> {
  late String _tipo = '${widget.tipi.first['codice']}';
  final _importo = TextEditingController(), _numero = TextEditingController(), _descrizione = TextEditingController();
  DateTime? _data;
  bool _occupato = false;

  @override
  void dispose() {
    _importo.dispose();
    _numero.dispose();
    _descrizione.dispose();
    super.dispose();
  }

  Future<void> _salva() async {
    setState(() => _occupato = true);
    String? t(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
    try {
      await apiDi(context).post('${ProcedimentoApi.base}/${widget.contrattoId}/economico/voci', {
        'tipo': _tipo,
        'importo': leggiImporto(_importo.text)!.toStringAsFixed(2),
        'data': _data?.toIso8601String().substring(0, 10),
        'numero': t(_numero),
        'descrizione': t(_descrizione),
      });
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _occupato = false);
        mostraErrore(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Nuova voce'),
        content: SizedBox(
          width: 460,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              DropdownButtonFormField<String>(
                initialValue: _tipo,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Tipo'),
                items: [for (final t in widget.tipi) DropdownMenuItem(value: '${t['codice']}', child: Text('${t['nome']}', overflow: TextOverflow.ellipsis))],
                onChanged: (v) => setState(() => _tipo = v!),
              ),
              TextField(
                controller: _importo,
                keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
                decoration: InputDecoration(
                    labelText: _tipo == 'sal' ? 'Importo progressivo dei lavori, IVA esclusa' : 'Importo, IVA esclusa',
                    helperText: 'Es. 12.500,00; in diminuzione con il segno meno'),
                onChanged: (_) => setState(() {}),
              ),
              TextButton.icon(
                onPressed: () async {
                  final d = await scegliData(context, _data);
                  if (d != null && mounted) setState(() => _data = d);
                },
                icon: const Icon(Icons.event_outlined),
                label: Text(_data == null ? 'Data' : 'Data: ${formatData(_data!.toIso8601String())}'),
              ),
              TextField(controller: _numero, maxLength: 40, decoration: const InputDecoration(labelText: 'Numero')),
              TextField(controller: _descrizione, maxLength: 300, decoration: const InputDecoration(labelText: 'Descrizione')),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _occupato || leggiImporto(_importo.text) == null ? null : _salva, child: const Text('Aggiungi')),
        ],
      );
}
