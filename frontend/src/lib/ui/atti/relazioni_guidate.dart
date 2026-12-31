import 'package:flutter/material.dart';

import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'relazione_domande.dart';
import 'relazione_scheda.dart';

const apiRedazione = '/api/v1/redazione';

/// Atti → Relazioni (31/12/2026, progettazione/aura_redazione.md): elenco delle relazioni guidate, nuova relazione e revisione delle sezioni.
class RelazioniGuidatePagina extends StatefulWidget {
  const RelazioniGuidatePagina({super.key});

  @override
  State<RelazioniGuidatePagina> createState() => _RelazioniGuidatePaginaState();
}

class _RelazioniGuidatePaginaState extends State<RelazioniGuidatePagina> {
  late Future<List<Map<String, dynamic>>> _elenco = _leggi();
  String _cerca = '';
  Map<String, dynamic>? _aperta;

  Future<List<Map<String, dynamic>>> _leggi() async => (await apiDi(context).get('$apiRedazione/relazioni') as List).cast<Map<String, dynamic>>();

  void _ricarica() => setState(() {
        _aperta = null;
        _elenco = _leggi();
      });

  Future<void> _apri(String id) async {
    try {
      final r = await apiDi(context).get('$apiRedazione/relazioni/$id') as Map<String, dynamic>;
      if (mounted) setState(() => _aperta = r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _nuova() async {
    final r = await showDialog<Map<String, dynamic>>(context: context, builder: (_) => const NuovaRelazione());
    if (r != null && mounted) setState(() => _aperta = r);
  }

  static const _colonne = {
    'Documento': 'tipo_nome', 'Titolo': 'titolo', 'Contratto o sede': 'oggetto', 'Stato': 'stato_nome', 'Da verificare': 'da_rivedere',
    'Autore': 'autore', 'Modificata': 'updated_at',
  };

  @override
  Widget build(BuildContext context) {
    final aperta = _aperta;
    if (aperta != null) return SchedaRelazione(key: ValueKey(aperta['id']), relazione: aperta, indietro: _ricarica);
    return Caricamento<List<Map<String, dynamic>>>(
      future: _elenco,
      riprova: _ricarica,
      builder: (context, tutte) {
        final parole = _cerca.toLowerCase().split(' ').where((p) => p.isNotEmpty);
        final righe = [
          for (final r in tutte)
            if (parole.every('${r['tipo_nome']} ${r['titolo']} ${r['oggetto']} ${r['autore']}'.toLowerCase().contains)) r,
        ];
        return ListView(padding: const EdgeInsets.all(16), children: [
          Wrap(spacing: 12, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            AzioneModifica(child: FilledButton.icon(icon: const Icon(Icons.add), label: const Text('Nuova relazione'), onPressed: _nuova)),
            SizedBox(
              width: 260,
              child: TextField(
                decoration: const InputDecoration(labelText: 'Cerca', prefixIcon: Icon(Icons.search), isDense: true),
                onChanged: (v) => setState(() => _cerca = v),
              ),
            ),
            ScaricaTabella.mappe(titolo: 'Relazioni', elenco: righe, colonne: _colonne),
          ]),
          const SizedBox(height: 12),
          if (righe.isEmpty)
            const Padding(padding: EdgeInsets.all(24), child: Center(child: Text('Nessuna relazione.')))
          else if (schermoPiccolo(context))
            for (final r in righe)
              Card(
                child: ListTile(
                  title: Text('${r['titolo']}'),
                  subtitle: Text('${r['stato_nome']} · ${formatData(r['updated_at'])}${r['da_rivedere'] > 0 ? ' · ${r['da_rivedere']} da verificare' : ''}'),
                  onTap: () => _apri(r['id'] as String),
                ),
              )
          else
            SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: TabellaLettura(DataTable(
                columns: [const DataColumn(label: Text('')), for (final c in _colonne.keys) DataColumn(label: Text(c))],
                rows: [
                  for (final r in righe)
                    DataRow(cells: [
                      DataCell(TextButton(onPressed: () => _apri(r['id'] as String), child: const Text('Apri'))),
                      for (final campo in _colonne.values)
                        DataCell(ConstrainedBox(
                          constraints: const BoxConstraints(maxWidth: 320),
                          child: Text(campo == 'updated_at' ? formatData(r[campo]) : '${r[campo] ?? ''}'),
                        )),
                    ]),
                ],
              )),
            ),
        ]);
      },
    );
  }
}
