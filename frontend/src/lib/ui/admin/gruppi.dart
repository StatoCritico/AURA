import 'package:flutter/material.dart';

import '../comuni.dart';
import 'ente_accesso.dart' show etichettaRuolo;

/// Permesso di una voce del menu: aspetto e testo.
const _permessi = {
  'usa': (Icons.check_circle, 'Usa', Color(0xFF2E7D32)),
  'mostra': (Icons.visibility_outlined, 'Mostra', Color(0xFF1565C0)),
  'inattivo': (Icons.block, 'Inattivo', Color(0xFF757575)),
};

/// Prossimo permesso al clic su una cella: usa → mostra → inattivo → usa.
String _successivo(String p) => switch (p) {
      'usa' => 'mostra',
      'mostra' => 'inattivo',
      _ => 'usa',
    };

/// AURA – gruppi di utenti (righe) e voci del menu principale (colonne). Ogni cella vale
/// Usa (la funzione si usa), Mostra (si vede in consultazione) o Inattivo (la voce non
/// compare); un clic passa al permesso successivo e si salva subito. Admin ha tutto attivo e
/// Visitatori solo Mostra: sono bloccati. Ogni gruppo ha anche i ruoli interni di atti-pa
/// che ne derivano (redattore, controllore...), modificabili tranne che per i bloccati.
class GruppiPage extends StatefulWidget {
  const GruppiPage({super.key});

  @override
  State<GruppiPage> createState() => _GruppiPageState();
}

class _GruppiPageState extends State<GruppiPage> {
  late Future<Map<String, dynamic>> _dati;
  final Set<String> _inInvio = {}; // "gruppo:voce" in salvataggio

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() => setState(() {
        _dati = apiDi(context).get('/api/v1/amministrazione/gruppi').then((v) => v as Map<String, dynamic>);
      });

  Future<void> _cambia(Map<String, dynamic> g, String voce) async {
    final voci = g['voci'] as Map;
    final prima = voci[voce] as String;
    final dopo = _successivo(prima);
    final chiave = '${g['id']}:$voce';
    setState(() {
      voci[voce] = dopo; // subito a video; se il server rifiuta si torna indietro
      _inInvio.add(chiave);
    });
    try {
      await apiDi(context).put('/api/v1/amministrazione/gruppi/${g['id']}', {
        'voci': {voce: dopo},
      });
    } catch (e) {
      if (mounted) {
        setState(() => voci[voce] = prima);
        mostraErrore(context, e);
      }
    } finally {
      if (mounted) setState(() => _inInvio.remove(chiave));
    }
  }

  Future<void> _ruoli(Map<String, dynamic> g, List<String> tutti) async {
    final scelti = <String>{...List<String>.from(g['ruoli'] as List)};
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, aggiorna) => AlertDialog(
          title: Text('Ruoli interni di ${g['nome']}'),
          content: SizedBox(
            width: 440,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Funzioni di atti-pa che gli utenti del gruppo possono svolgere (redazione e '
                    'controllo degli atti, trasparenza, anticorruzione, performance). Si applicano subito '
                    'a tutti gli utenti del gruppo.'),
                for (final r in tutti)
                  if (r != 'ADMIN')
                    CheckboxListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      title: Text(etichettaRuolo(r)),
                      value: scelti.contains(r),
                      onChanged: (v) => aggiorna(() => v == true ? scelti.add(r) : scelti.remove(r)),
                    ),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Salva')),
          ],
        ),
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await apiDi(context).put('/api/v1/amministrazione/gruppi/${g['id']}', {'ruoli': scelti.toList()});
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _nome({Map<String, dynamic>? g}) async {
    final nome = TextEditingController(text: g?['nome'] as String? ?? '');
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => AlertDialog(
        title: Text(g == null ? 'Nuovo gruppo' : 'Rinomina ${g['nome']}'),
        content: TextField(
          controller: nome,
          autofocus: true,
          decoration: const InputDecoration(labelText: 'Nome del gruppo'),
          onSubmitted: (_) => Navigator.pop(c, true),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Salva')),
        ],
      ),
    );
    final testo = nome.text.trim();
    nome.dispose();
    if (ok != true || testo.isEmpty || !mounted) return;
    try {
      if (g == null) {
        await apiDi(context).post('/api/v1/amministrazione/gruppi', {'nome': testo});
      } else {
        await apiDi(context).put('/api/v1/amministrazione/gruppi/${g['id']}', {'nome': testo});
      }
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Map<String, dynamic> g) async {
    if (!await conferma(context, 'Eliminare il gruppo ${g['nome']}?',
        'I suoi ${g['utenti']} utenti tornano nel gruppo Visitatori.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('/api/v1/amministrazione/gruppi/${g['id']}');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _cella(Map<String, dynamic> g, String voce) {
    final permesso = (g['voci'] as Map)[voce] as String? ?? 'mostra';
    final (icona, testo, colore) = _permessi[permesso] ?? _permessi['mostra']!;
    final bloccato = g['bloccato'] == true;
    final inInvio = _inInvio.contains('${g['id']}:$voce');
    return Tooltip(
      message: bloccato ? '$testo (fisso per ${g['nome']})' : '$testo – clic per cambiare',
      child: InkWell(
        onTap: (bloccato || inInvio) ? null : () => _cambia(g, voce),
        borderRadius: BorderRadius.circular(16),
        child: Semantics(
          button: !bloccato,
          label: '${g['nome']}, $voce: $testo',
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
            decoration: BoxDecoration(
              color: colore.withValues(alpha: bloccato ? 0.06 : 0.12),
              borderRadius: BorderRadius.circular(16),
              border: Border.all(color: colore.withValues(alpha: 0.5)),
            ),
            child: Row(mainAxisSize: MainAxisSize.min, children: [
              Icon(icona, size: 16, color: colore),
              const SizedBox(width: 4),
              Text(testo, style: TextStyle(fontSize: 12, color: colore)),
              if (bloccato) ...[const SizedBox(width: 2), Icon(Icons.lock_outline, size: 12, color: colore)],
            ]),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Caricamento<Map<String, dynamic>>(
      future: _dati,
      riprova: _carica,
      builder: (context, d) {
        final voci = (d['voci'] as List).cast<Map<String, dynamic>>();
        final gruppi = (d['gruppi'] as List).cast<Map<String, dynamic>>();
        final ruoli = List<String>.from(d['ruoli'] as List);
        return ListView(padding: const EdgeInsets.all(16), children: [
          Sezione(
            titolo: 'Gruppi e voci del menu',
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text('Ogni utente fa parte di un solo gruppo (Amministrazione → Utenti). Per ogni voce del '
                  'menu principale scegli se il gruppo la usa, la vede soltanto o non la vede. Le modifiche '
                  'valgono dal prossimo caricamento della pagina degli utenti.'),
              const SizedBox(height: 8),
              Wrap(spacing: 16, runSpacing: 4, children: [
                for (final e in _permessi.entries)
                  Row(mainAxisSize: MainAxisSize.min, children: [
                    Icon(e.value.$1, size: 16, color: e.value.$3),
                    const SizedBox(width: 4),
                    Text(switch (e.key) {
                      'usa' => 'Usa: la funzione si usa per intero',
                      'mostra' => 'Mostra: si vede in consultazione',
                      _ => 'Inattivo: la voce non compare',
                    }),
                  ]),
              ]),
              const SizedBox(height: 8),
              FilledButton.icon(
                onPressed: () => _nome(),
                icon: const Icon(Icons.group_add_outlined),
                label: const Text('Nuovo gruppo'),
              ),
            ]),
          ),
          Card(
            child: SingleChildScrollView(
                scrollDirection: Axis.horizontal,
                padding: const EdgeInsets.all(8),
                child: DataTable(
                  columnSpacing: 12,
                  headingRowHeight: 64,
                  dataRowMinHeight: 48,
                  dataRowMaxHeight: 64,
                  columns: [
                    const DataColumn(label: Text('Gruppo')),
                    for (final v in voci)
                      DataColumn(
                        label: SizedBox(
                          width: 92,
                          child: Text(v['etichetta'] as String, textAlign: TextAlign.center, maxLines: 2, softWrap: true),
                        ),
                      ),
                    const DataColumn(label: Text('Ruoli interni')),
                  ],
                  rows: [
                    for (final g in gruppi)
                      DataRow(cells: [
                        DataCell(Row(mainAxisSize: MainAxisSize.min, children: [
                          Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Text(g['nome'] as String, style: const TextStyle(fontWeight: FontWeight.bold)),
                            Text('${g['utenti']} utenti', style: Theme.of(context).textTheme.bodySmall),
                          ]),
                          if (g['bloccato'] != true) ...[
                            IconButton(
                              tooltip: 'Rinomina',
                              icon: const Icon(Icons.edit_outlined, size: 18),
                              onPressed: () => _nome(g: g),
                            ),
                            if (g['predefinito'] != true)
                              IconButton(
                                tooltip: 'Elimina il gruppo',
                                icon: const IconaElimina(size: 18),
                                onPressed: () => _elimina(g),
                              ),
                          ],
                        ])),
                        for (final v in voci) DataCell(Center(child: _cella(g, v['chiave'] as String))),
                        DataCell(
                          Row(mainAxisSize: MainAxisSize.min, children: [
                            SizedBox(
                              width: 200,
                              child: Text(
                                g['codice'] == 'ADMIN'
                                    ? 'Tutti (amministratore dell\'ente)'
                                    : (g['ruoli'] as List).isEmpty
                                        ? 'Nessuno'
                                        : (g['ruoli'] as List).map((r) => etichettaRuolo('$r')).join(', '),
                                maxLines: 3,
                                overflow: TextOverflow.ellipsis,
                                style: Theme.of(context).textTheme.bodySmall,
                              ),
                            ),
                            if (g['bloccato'] != true)
                              IconButton(
                                tooltip: 'Modifica i ruoli interni',
                                icon: const Icon(Icons.tune, size: 18),
                                onPressed: () => _ruoli(g, ruoli),
                              ),
                          ]),
                        ),
                      ]),
                  ],
                ),
            ),
          ),
        ]);
      },
    );
  }
}
