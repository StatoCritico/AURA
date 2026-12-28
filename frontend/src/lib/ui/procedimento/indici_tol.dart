import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../contabilita/prezzari_comune.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'file_lavori.dart';

/// «2026-09» → «09/2026».
String meseIt(String m) => m.length < 7 ? m : '${m.substring(5, 7)}/${m.substring(0, 4)}';

/// Procedimento → Prezzi → Indici TOL: gli indici ISTAT per la revisione, con importazione e correzione.
class IndiciTol extends StatefulWidget {
  const IndiciTol({super.key, this.scegli = scegliFile});

  final ScegliFile scegli;

  @override
  State<IndiciTol> createState() => _IndiciTolState();
}

class _IndiciTolState extends State<IndiciTol> {
  Dati? _dati;
  Object? _errore;
  String? _anno;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    try {
      final r = await context.read<ApiClient>().get('$basePrezzi/indici') as Dati;
      if (mounted) {
        setState(() {
          _dati = r;
          _anno ??= (r['mesi'] as List).cast<String>().lastOrNull?.substring(0, 4);
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _importa() async {
    final f = await widget.scegli(const ['xlsx', 'xls', 'ods', 'csv']);
    if (f == null || !mounted) return;
    try {
      final r = await context.read<ApiClient>().postMultipart('$basePrezzi/indici/importa', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name) as Dati;
      if (!mounted) return;
      mostraMessaggio(context, '${r['valori']} indici da ${meseIt('${r['dal']}')} a ${meseIt('${r['al']}')}: ${r['nuovi']} nuovi, ${r['cambiati']} cambiati');
      await _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _scrivi() async {
    if (await showDialog<bool>(context: context, builder: (_) => _FinestraIndice(api: context.read<ApiClient>())) == true && mounted) await _carica();
  }

  @override
  Widget build(BuildContext context) {
    final d = _dati;
    final testi = Theme.of(context).textTheme;
    if (d == null) return Center(child: _errore == null ? const CircularProgressIndicator() : Text('$_errore'));
    final mesi = (d['mesi'] as List).cast<String>();
    final anni = {for (final m in mesi) m.substring(0, 4)}.toList();
    final visti = [for (final m in mesi) if (m.startsWith(_anno ?? '')) m];
    final valori = d['valori'] as Dati;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(child: FilledButton.icon(onPressed: _importa, icon: const Icon(Icons.upload_file_outlined), label: const Text('Importa dal file ISTAT'))),
        AzioneModifica(child: OutlinedButton.icon(onPressed: _scrivi, icon: const Icon(Icons.edit_outlined), label: const Text('Scrivi un indice'))),
        ScaricaTabella(
          titolo: 'Indici TOL',
          intestazioni: ['Tipologia', for (final m in visti) meseIt(m)],
          righe: () => [
            for (final t in (d['tol'] as List).cast<Dati>())
              [t['nome'], for (final m in visti) num.tryParse('${(valori['${t['n']}'] as Map)[m]}')],
          ],
        ),
        for (final a in anni) ChoiceChip(label: Text(a), selected: a == _anno, onSelected: (_) => setState(() => _anno = a)),
      ]),
      const SizedBox(height: 8),
      Text('Indici di costo ISTAT delle tipologie omogenee di lavorazioni, base 2022 = 100 (D.D. MIT 743/2026). Fonte: ${(d['fonti'] as List).join('; ')}. '
          'Prima di un SAL controllali su IstatData → Prezzi. Per i mesi che mancano importa la tabella dell\'ISTAT in Excel, OpenOffice o CSV.', style: testi.bodySmall),
      const SizedBox(height: 8),
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: TabellaLettura(DataTable(
          headingRowHeight: 40,
          dataRowMinHeight: 32,
          dataRowMaxHeight: 40,
          columnSpacing: 24,
          columns: [const DataColumn(label: Text('Tipologia')), for (final m in visti) DataColumn(numeric: true, label: Text(meseIt(m)))],
          rows: [
            for (final t in (d['tol'] as List).cast<Dati>())
              DataRow(cells: [
                DataCell(Text('${t['nome']}')),
                for (final m in visti) DataCell(Text(numero((valori['${t['n']}'] as Map)[m]).isEmpty ? '–' : numero((valori['${t['n']}'] as Map)[m]))),
              ]),
          ],
        )),
      ),
    ]);
  }
}

class _FinestraIndice extends StatefulWidget {
  const _FinestraIndice({required this.api});

  final ApiClient api;

  @override
  State<_FinestraIndice> createState() => _FinestraIndiceState();
}

class _FinestraIndiceState extends State<_FinestraIndice> {
  final _tol = TextEditingController(), _mese = TextEditingController(), _valore = TextEditingController();
  String? _errore;
  bool _lavoro = false;

  Future<void> _salva() async {
    final m = RegExp(r'^(\d{1,2})/(20\d\d)$').firstMatch(_mese.text.trim());
    if (m == null || int.tryParse(_tol.text.trim()) == null) return setState(() => _errore = 'Scrivi il numero della TOL e il mese come 09/2026');
    final dati = {'tol': int.parse(_tol.text.trim()), 'mese': '${m[2]}-${m[1]!.padLeft(2, '0')}', 'valore': numeroApiONull(_valore.text)};
    if (await salvaDallaFinestra(context, () => widget.api.put('$basePrezzi/indici', dati), (e, l) => setState(() {
              _errore = e;
              _lavoro = l;
            })) &&
        mounted) {
      Navigator.pop(context, true);
    }
  }

  @override
  Widget build(BuildContext context) => LiberaAllaFine(
        [_tol, _mese, _valore],
        child: FinestraLarga(
          titolo: 'Scrivi un indice',
          larghezza: 480,
          azioni: [
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
            FilledButton(onPressed: _lavoro ? null : _salva, child: const Text('Salva')),
          ],
          child: Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Wrap(spacing: 12, runSpacing: 12, children: [
              Casella(_tol, 'TOL (1-20)', larghezza: 120),
              Casella(_mese, 'Mese', larghezza: 130, suggerimento: '09/2026'),
              Casella(_valore, 'Indice', larghezza: 120),
              if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
          ),
        ),
      );
}

/// Compone gli indici di una revisione dalle TOL del progetto: restituisce [{nome, peso, base, periodo: [..]}].
class FinestraScegliTol extends StatefulWidget {
  const FinestraScegliTol({super.key, required this.api});

  final ApiClient api;

  @override
  State<FinestraScegliTol> createState() => _FinestraScegliTolState();
}

class _FinestraScegliTolState extends State<FinestraScegliTol> {
  Dati? _dati;
  String? _errore, _base, _dal, _al;
  final Map<int, TextEditingController> _pesi = {for (var n = 1; n <= 20; n++) n: TextEditingController()};

  @override
  void initState() {
    super.initState();
    widget.api.get('$basePrezzi/indici').then((r) {
      if (mounted) setState(() => _dati = r as Dati);
    }, onError: (Object e) {
      if (mounted) setState(() => _errore = '$e');
    });
  }

  double get _somma => _pesi.values.fold(0, (a, c) => a + (double.tryParse(numeroApiONull(c.text) ?? '') ?? 0));

  void _usa() {
    final mesi = (_dati!['mesi'] as List).cast<String>();
    final periodo = [for (final m in mesi) if (m.compareTo(_dal!) >= 0 && m.compareTo(_al!) <= 0) m];
    final out = <Dati>[], mancano = <String>[];
    for (final t in (_dati!['tol'] as List).cast<Dati>()) {
      final peso = numeroApiONull(_pesi[t['n']]!.text);
      if (peso == null) continue;
      final v = (_dati!['valori'] as Dati)['${t['n']}'] as Map;
      mancano.addAll([for (final m in {_base!, ...periodo}) if (v[m] == null) 'TOL.${t['n']} ${meseIt(m)}']);
      out.add({'nome': t['nome'], 'peso': peso, 'base': v[_base], 'periodo': [for (final m in periodo) v[m]]});
    }
    if (mancano.isNotEmpty) return setState(() => _errore = 'Indici mancanti: ${mancano.take(6).join(', ')}');
    Navigator.pop(context, out);
  }

  Widget _mese(String etichetta, String? valore, ValueChanged<String?> cambia) => SizedBox(
        width: 200,
        child: DropdownButtonFormField<String>(
          key: ValueKey('mese-$etichetta'),
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true, border: const OutlineInputBorder()),
          items: [for (final m in (_dati!['mesi'] as List).cast<String>()) DropdownMenuItem(value: m, child: Text(meseIt(m)))],
          onChanged: (v) => setState(() => cambia(v)),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final pronto = _base != null && _dal != null && _al != null && _dal!.compareTo(_al!) <= 0 && (_somma - 100).abs() < 0.00001;
    return LiberaAllaFine(
      _pesi.values.toList(),
      child: FinestraLarga(
        titolo: 'Indici dalle TOL del progetto',
        larghezza: 760,
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(key: const ValueKey('usa-tol'), onPressed: pronto ? _usa : null, child: const Text('Usa questi indici')),
        ],
        child: _dati == null
            ? (_errore == null ? const LinearProgressIndicator() : Text(_errore!))
            : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                const Text('Base: il mese del provvedimento di aggiudicazione. Periodo: i mesi del SAL, AURA usa la media. '
                    'Se il mese non c\'è, aggiungilo in Procedimento → Prezzi → Indici TOL.'),
                const SizedBox(height: 12),
                Wrap(spacing: 12, runSpacing: 12, children: [
                  _mese('Mese di aggiudicazione', _base, (v) => _base = v),
                  _mese('Periodo dal', _dal, (v) => _dal = v),
                  _mese('Periodo al', _al, (v) => _al = v),
                ]),
                const SizedBox(height: 12),
                Text('Peso di ogni TOL sull\'importo dei lavori: ${numero('$_somma').isEmpty ? '0' : numero('$_somma')}% su 100%', key: const ValueKey('somma-pesi')),
                for (final t in (_dati!['tol'] as List).cast<Dati>())
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Row(children: [
                      SizedBox(
                        width: 90,
                        child: TextField(
                            key: ValueKey('peso-tol-${t['n']}'),
                            controller: _pesi[t['n']],
                            onChanged: (_) => setState(() => _errore = null),
                            decoration: const InputDecoration(isDense: true, suffixText: '%', border: OutlineInputBorder())),
                      ),
                      const SizedBox(width: 12),
                      Expanded(child: Text('${t['nome']}')),
                    ]),
                  ),
                if (_errore != null) Avviso(_errore!, grave: true),
              ]),
      ),
    );
  }
}
