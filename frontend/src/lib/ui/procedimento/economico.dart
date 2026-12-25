import 'package:flutter/material.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import '../permessi.dart';
import 'procedimento_api.dart';

/// La parte del Riepilogo che si scrive a mano: varianti, SAL e pagamenti che non sono in AURA. SAL e pagamenti degli atti compaiono da soli.
class ImportiAMano extends StatefulWidget {
  const ImportiAMano({super.key, required this.contrattoId, required this.cambiato});

  final String contrattoId;
  final Future<void> Function() cambiato;

  @override
  State<ImportiAMano> createState() => _ImportiAManoState();
}

class _ImportiAManoState extends State<ImportiAMano> {
  late Future<Map<String, dynamic>> _dati = _leggi();

  Future<Map<String, dynamic>> _leggi() => ProcedimentoApi(apiDi(context)).leggi(widget.contrattoId, 'economico');

  void _ricarica() {
    setState(() {
      _dati = _leggi();
    });
    widget.cambiato();
  }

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

  @override
  Widget build(BuildContext context) => FutureBuilder<Map<String, dynamic>>(
        future: _dati,
        builder: (context, s) {
          if (s.hasError) return Text('${s.error}', style: TextStyle(color: Theme.of(context).colorScheme.error));
          final d = s.data;
          if (d == null) return const LinearProgressIndicator();
          final voci = (d['voci'] as List).cast<Map<String, dynamic>>();
          return Sezione(
              titolo: 'Varianti, SAL e pagamenti scritti a mano',
              azioni: [
                ScaricaTabella.mappe(titolo: 'Varianti SAL e pagamenti', elenco: voci, colonne: const {
                  'Voce': 'etichetta', 'Numero': 'numero', 'Data': 'data', 'Importo': 'importo', 'Descrizione': 'descrizione', 'Già presente come atto': 'doppia',
                }),
                if (d['modificabile'] == true)
                  AzioneModifica(
                    child: OutlinedButton.icon(
                        onPressed: () => _aggiungi((d['tipi'] as List).cast<Map<String, dynamic>>()),
                        icon: const Icon(Icons.add),
                        label: const Text('Aggiungi')),
                  ),
              ],
              child: voci.isEmpty
                  ? const Text('Nessuno. Servono per i contratti senza SAL e fatture in AURA: dove ci sono, valgono quelli.')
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
            );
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
