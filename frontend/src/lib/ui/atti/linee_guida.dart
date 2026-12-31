import 'package:flutter/material.dart';

import '../../util/scelta_file.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'documentali.dart';
import 'linee_guida_regole.dart';
import 'linee_guida_revisione.dart';

const percorsoLinee = '/api/v1/linee-guida';

/// Atti → Linee guida (31/12/2026): le regole dell'ufficio e i documenti controllati con quelle regole. Si usano solo le linee guida approvate.
class LineeGuidaPagina extends StatefulWidget {
  const LineeGuidaPagina({super.key});

  static const stati = {'in_lettura': 'AURA sta proponendo le regole', 'bozza': 'In bozza', 'approvata': 'Approvata', 'errore': 'Non riuscita'};
  static const statiRevisione = {'in_coda': 'In corso', 'completata': 'Completata', 'annullata': 'Fermata', 'errore': 'Non riuscita'};

  @override
  State<LineeGuidaPagina> createState() => _LineeGuidaPaginaState();
}

class _LineeGuidaPaginaState extends State<LineeGuidaPagina> with RileggeMentreLavora {
  List<Mappa>? _linee;
  List<Mappa> _revisioni = const [];
  Object? _errore;
  String? _linea, _revisione;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    final api = apiDi(context);
    try {
      final linee = elencoDi((await api.get(percorsoLinee) as Map)['linee']);
      final revisioni = elencoDi((await api.get('$percorsoLinee/revisioni') as Map)['revisioni']);
      if (!mounted) return;
      setState(() {
        _linee = linee;
        _revisioni = revisioni;
        _errore = null;
      });
      rileggiSe(_linea == null && _revisione == null && (linee.any((x) => x['stato'] == 'in_lettura') || revisioni.any((x) => x['stato'] == 'in_coda')), _leggi);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  void _chiudi() {
    setState(() => _linea = _revisione = null);
    _leggi();
  }

  Future<void> _nuova() async {
    final titolo = TextEditingController();
    FileScelto? file;
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, aggiorna) => LiberaAllaFine([titolo], child: FinestraAtti(
          titolo: 'Nuova linea guida',
          larghezza: 480,
          azioni: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Crea')),
          ],
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            TextField(controller: titolo, autofocus: true, decoration: const InputDecoration(labelText: 'Titolo', helperText: 'Per esempio «Capitolati di manutenzione»')),
            const SizedBox(height: 12),
            OutlinedButton.icon(
              onPressed: () async {
                final f = await scegliFile(formatiDocumento);
                if (f != null && c.mounted) aggiorna(() => file = f);
              },
              icon: const Icon(Icons.upload_file),
              label: Text(file?.name ?? 'Parti da una procedura o da un documento tipo'),
            ),
            const Padding(
              padding: EdgeInsets.only(top: 8),
              child: Text('Con un documento AURA propone le regole; senza, le scrivi tu. In ogni caso vanno rilette e approvate prima di usarle.'),
            ),
          ]),
        )),
      ),
    );
    if (ok != true || !mounted) return;
    try {
      final api = apiDi(context);
      final r = file == null
          ? await api.post(percorsoLinee, {'titolo': titolo.text.trim()})
          : await api.postMultipart('$percorsoLinee/da-documento',
              campi: {'titolo': titolo.text.trim()}, campoFile: 'file', bytes: file!.bytes, nomeFile: file!.name);
      if (mounted) setState(() => _linea = '${(r as Map)['id']}');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _controlla(Mappa linea) async {
    final file = await scegliFile(formatiDocumento);
    if (file == null || !mounted) return;
    try {
      final r = await apiDi(context).postMultipart('$percorsoLinee/${linea['id']}/revisioni', campi: const {}, campoFile: 'file', bytes: file.bytes, nomeFile: file.name);
      if (mounted) setState(() => _revisione = '${(r as Map)['id']}');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _tabella(List<String> titoli, List<List<Object>> righe) => SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: TabellaLettura(DataTable(
          columns: [for (final t in titoli) DataColumn(label: Text(t))],
          rows: [
            for (final r in righe) DataRow(cells: [for (final c in r) DataCell(c is Widget ? c : Text('$c'))]),
          ],
        )),
      );

  @override
  Widget build(BuildContext context) {
    if (_linea case final id?) return LineaGuidaAperta(key: ValueKey(id), id: id, suChiudi: _chiudi);
    if (_revisione case final id?) return RevisioneAperta(key: ValueKey(id), id: id, suChiudi: _chiudi);
    final linee = _linee;
    final tema = Theme.of(context).textTheme;
    if (linee == null) {
      return Center(child: _errore == null ? const CircularProgressIndicator() : TextButton(onPressed: _leggi, child: Text('$_errore — Riprova')));
    }
    return ListView(padding: const EdgeInsets.all(12), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Linee guida', style: tema.titleMedium),
        AzioneModifica(child: FilledButton.icon(onPressed: _nuova, icon: const Icon(Icons.add), label: const Text('Nuova linea guida'))),
        ScaricaTabella.mappe(titolo: 'Linee guida', elenco: linee, colonne: {
          'Titolo': 'titolo', 'Stato': (r) => LineeGuidaPagina.stati[r['stato']], 'Regole': 'regole', 'Versione': 'versione',
          'Approvata da': 'approvata_da', 'Approvata il': 'approvata_il',
        }), // fmt: skip
      ]),
      if (linee.isEmpty)
        const Padding(padding: EdgeInsets.all(16), child: Text('Nessuna linea guida. Parti da una procedura o da un capitolato tipo dell\'ufficio.'))
      else
        _tabella(const ['', 'Titolo', 'Stato', 'Regole', 'Versione', 'Approvata'], [
          for (final x in linee)
            [
              Row(mainAxisSize: MainAxisSize.min, children: [
                TextButton(onPressed: () => setState(() => _linea = '${x['id']}'), child: const Text('Apri')),
                if (x['stato'] == 'approvata')
                  AzioneModifica(child: FilledButton.tonal(onPressed: () => _controlla(x), child: const Text('Controlla un documento'))),
              ]),
              '${x['titolo']}',
              LineeGuidaPagina.stati[x['stato']] ?? '${x['stato']}',
              '${x['regole']}',
              x['versione'] == 0 ? '—' : '${x['versione']}',
              x['approvata_il'] == null ? '—' : '${formatData(x['approvata_il'])}, ${x['approvata_da'] ?? ''}',
            ],
        ]),
      const SizedBox(height: 24),
      Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        Text('Documenti controllati', style: tema.titleMedium),
        ScaricaTabella.mappe(titolo: 'Documenti controllati', elenco: _revisioni, colonne: {
          'Documento': 'documento', 'Linea guida': 'linea_guida', 'Versione': 'versione', 'Stato': (r) => LineeGuidaPagina.statiRevisione[r['stato']],
          for (final MapEntry(:key, :value) in etichetteEsitoRegola.entries) value: (r) => (r['conteggi'] as Map)[key], 'Data': 'creata_il',
        }), // fmt: skip
      ]),
      if (_revisioni.isEmpty)
        const Padding(padding: EdgeInsets.all(16), child: Text('Nessun documento controllato.'))
      else
        _tabella(const ['', 'Documento', 'Linea guida', 'Stato', 'Non conformi', 'Assenti', 'Da controllare', 'Data'], [
          for (final r in _revisioni)
            [
              TextButton(onPressed: () => setState(() => _revisione = '${r['id']}'), child: const Text('Apri')),
              '${r['documento']}',
              '${r['linea_guida']} (v. ${r['versione']})',
              r['stato'] == 'in_coda' ? 'In corso: ${r['fatte']} su ${r['regole']}' : LineeGuidaPagina.statiRevisione[r['stato']] ?? '${r['stato']}',
              '${(r['conteggi'] as Map)['non_conforme']}',
              '${(r['conteggi'] as Map)['assente']}',
              '${(r['conteggi'] as Map)['da_controllare']}',
              formatData(r['creata_il']),
            ],
        ]),
    ]);
  }
}
