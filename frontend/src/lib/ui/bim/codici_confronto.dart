import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'codici.dart';
import 'comuni_bim.dart';
import 'stato_bim.dart';

const tipiCodici = <String, String>{'locali': 'Locali', 'asset': 'Asset'};

const esitiCodici = <String, String>{
  'solo_modello': 'Solo nel modello',
  'solo_gestionale': 'Solo nel gestionale',
  'diversi': 'Dati diversi',
  'uguali': 'Uguali',
};

/// Per le prove: il file scelto al posto della finestra del browser.
Future<FileScelto?> Function()? elencoDiProva;

/// L'ultimo elenco esportato dal gestionale tecnico e le differenze con i modelli della sede.
class ConfrontoCodici extends StatefulWidget {
  const ConfrontoCodici({super.key, required this.dati, required this.suCambio});

  final Riga dati;

  /// L'elenco importato è cambiato: si rileggono i dati.
  final Future<void> Function() suCambio;

  @override
  State<ConfrontoCodici> createState() => _ConfrontoCodiciState();
}

class _ConfrontoCodiciState extends State<ConfrontoCodici> {
  String _tipo = 'locali';
  String? _esito;
  String? _sede;
  Riga? _confronto;
  Object? _errore;
  bool _inCorso = false;
  final _q = TextEditingController();

  Riga? get _elenco => switch (oggettoDi(widget.dati['elenchi'])[_tipo]) { final Map<dynamic, dynamic> m => oggettoDi(m), _ => null };

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final sede = context.watch<StatoBim>().sedeId;
    if (sede != _sede) {
      _sede = sede;
      _azzera();
    }
  }

  @override
  void dispose() {
    _q.dispose();
    super.dispose();
  }

  void _azzera() {
    _confronto = null;
    _errore = null;
    _esito = null;
  }

  Future<void> _confronta() async {
    final sede = _sede, tipo = _tipo;
    if (sede == null) return;
    setState(() {
      _inCorso = true;
      _errore = null;
    });
    try {
      final r = oggettoDi(await apiDi(context).get('$percorsoBim/codici/confronto', query: {'sede_id': sede, 'tipo': tipo}));
      if (mounted && sede == _sede && tipo == _tipo) setState(() => _confronto = r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  Future<void> _carica() async {
    final f = await (elencoDiProva?.call() ?? scegliFile(const ['xlsx', 'ods', 'csv']));
    if (f == null || !mounted) return;
    final api = apiDi(context);
    final tipo = _tipo;
    Future<Riga> invia(String rotta, Map<String, String> campi) async => oggettoDi(await api.postMultipartFiles('$percorsoBim/codici/elenchi$rotta',
        campi: {'tipo': tipo, ...campi}, campoFile: 'file', files: [(f.name, f.bytes)]));
    final Riga letto;
    try {
      letto = await invia('/leggi', const {});
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return;
    }
    if (!mounted) return;
    final titoli = [for (final t in vociDi(letto['titoli'])) '$t'];
    final a = oggettoDi(letto['associazione']);
    final dati = elencoDi(a['dati']);
    var scarto = '${a['scarto'] ?? 1}'.replaceAll('.0', '').replaceAll('.', ',');
    var estratto = '';
    final ok = await apriModulo(
      context,
      titolo: 'Elenco ${tipo == 'locali' ? 'dei locali' : 'degli asset'}: ${f.name}',
      etichettaSalva: 'Importa',
      larghezza: 640,
      contenuto: (context, aggiorna) {
        final voci = {for (final t in titoli) t: t};
        Widget colonna(String k, String etichetta, {String? tutti}) => Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: SceltaBim(
                  etichetta: etichetta, valore: a[k] as String?, voci: voci, tutti: tutti, onCambia: (v) => aggiorna(() => a[k] = v)),
            );
        return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text('${letto['totale']} righe. Associa le colonne: solo quelle scelte entrano in AURA, al posto dell\'elenco di prima. '
              'La volta prossima si ritrovano.'),
          const SizedBox(height: 12),
          colonna('codice', 'Colonna del codice'),
          colonna('descrizione', 'Descrizione', tutti: '(nessuna)'),
          colonna('piano', 'Piano, da confrontare con quello del modello', tutti: '(nessuna)'),
          colonna('sede', 'Codice della sede', tutti: '(si legge dal codice)'),
          Text('Altri dati da confrontare', style: Theme.of(context).textTheme.titleSmall),
          Text('Per ogni colonna, dove sta il dato nel modello: nome, nome_lungo, codice, tipo, quantita.NetFloorArea, pset.NomePset.Proprietà.',
              style: Theme.of(context).textTheme.bodySmall),
          for (final d in dati)
            Padding(
              key: ObjectKey(d),
              padding: const EdgeInsets.only(top: 8),
              child: Row(children: [
                Expanded(child: SceltaBim(etichetta: 'Colonna', valore: d['colonna'] as String?, voci: voci, onCambia: (v) => aggiorna(() => d['colonna'] = v))),
                const SizedBox(width: 8),
                Expanded(
                  child: TextFormField(
                    initialValue: testoDi(d['campo']),
                    onChanged: (v) => d['campo'] = v.trim(),
                    decoration: const InputDecoration(labelText: 'Dato nel modello', isDense: true),
                  ),
                ),
                IconButton(tooltip: 'Togli', icon: const Icon(Icons.close), onPressed: () => aggiorna(() => dati.remove(d))),
              ]),
            ),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              onPressed: () => aggiorna(() => dati.add(<String, dynamic>{'colonna': null, 'campo': ''})),
              icon: const Icon(Icons.add),
              label: const Text('Aggiungi un dato'),
            ),
          ),
          const SizedBox(height: 8),
          TextFormField(
            initialValue: scarto,
            onChanged: (v) => scarto = v,
            decoration: const InputDecoration(labelText: 'Scarto ammesso fra i numeri (%)', isDense: true),
          ),
          const SizedBox(height: 12),
          TextFormField(
            onChanged: (v) => estratto = v.trim(),
            decoration: const InputDecoration(labelText: 'Data dell\'esportazione dal gestionale (gg/mm/aaaa, facoltativa)', isDense: true),
          ),
        ]);
      },
      salva: () async {
        if (testoDi(a['codice']).isEmpty) throw 'Scegli la colonna del codice.';
        if (dati.any((d) => testoDi(d['colonna']).isEmpty || testoDi(d['campo']).isEmpty)) throw 'Completa o togli i dati da confrontare.';
        final percento = double.tryParse(scarto.trim().replaceAll(',', '.'));
        if (percento == null) throw 'Lo scarto è un numero.';
        await invia('', {
          'associazione': jsonEncode({...a, 'dati': dati, 'scarto': percento}),
          if (estratto.isNotEmpty) 'estratto_il': dataIso(estratto) ?? (throw 'La data è gg/mm/aaaa.'),
        });
      },
    );
    if (!ok || !mounted) return;
    await widget.suCambio();
    if (mounted) {
      setState(_azzera);
      _confronta();
    }
  }

  Future<void> _togli() async {
    if (!await conferma(context, 'Togliere l\'elenco importato?', 'Le colonne associate restano ricordate per il prossimo file.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('$percorsoBim/codici/elenchi/$_tipo');
      await widget.suCambio();
      if (mounted) setState(_azzera);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final elenco = _elenco;
    final c = _confronto;
    final riepilogo = oggettoDi(c?['riepilogo']);
    final cerca = _q.text.trim().toLowerCase();
    final righe = [
      for (final r in elencoDi(c?['righe']))
        if (_esito == null ? r['esito'] != 'uguali' : r['esito'] == _esito)
          if (cerca.isEmpty || '${r['codice']} ${r['descrizione'] ?? ''} ${r['piano'] ?? ''}'.toLowerCase().contains(cerca)) r,
    ];
    final testa = [
      Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        for (final t in tipiCodici.entries)
          ChoiceChip(
            key: ValueKey('codici-tipo-${t.key}'),
            label: Text(t.value),
            selected: _tipo == t.key,
            onSelected: (_) => setState(() {
              _tipo = t.key;
              _azzera();
            }),
          ),
        AzioneModifica(
          child: OutlinedButton.icon(
              key: const ValueKey('codici-carica-elenco'), onPressed: _carica, icon: const Icon(Icons.upload_file_outlined), label: const Text('Carica elenco')),
        ),
        if (elenco != null) ...[
          FilledButton.icon(
            key: const ValueKey('codici-confronta'),
            onPressed: _inCorso ? null : _confronta,
            icon: const Icon(Icons.compare_arrows),
            label: Text(_inCorso ? 'Attendi…' : 'Confronta'),
          ),
          AzioneModifica(child: IconButton(tooltip: 'Togli l\'elenco', icon: const IconaElimina(size: 20), onPressed: _togli)),
        ],
      ]),
      const SizedBox(height: 4),
      Text(
        elenco == null
            ? 'Carica l\'elenco esportato dal gestionale tecnico (Excel, LibreOffice o CSV). AURA ne tiene l\'ultima fotografia per il confronto: '
                'l\'anagrafica resta nel gestionale.'
            : 'Ultimo elenco: ${elenco['nome_file']}, ${elenco['numero_righe']} righe, caricato il ${dataOra(elenco['creato_il'])}'
                '${elenco['estratto_il'] == null ? '' : ', esportato il ${formatData(elenco['estratto_il'])}'}.',
        key: const ValueKey('codici-elenco'),
        style: tema.textTheme.bodySmall,
      ),
      if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$_errore', style: TextStyle(color: tema.colorScheme.error))),
      if (c != null) ...[
        const SizedBox(height: 4),
        Text('Modelli letti: ${[for (final m in elencoDi(c['modelli'])) '${m['titolo']} (v${m['numero']})'].join(', ')}.', style: tema.textTheme.bodySmall),
        for (final n in vociDi(c['note'])) Text('$n', style: tema.textTheme.bodySmall),
        const SizedBox(height: 4),
        Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          for (final e in esitiCodici.entries)
            FilterChip(
              key: ValueKey('codici-esito-${e.key}'),
              label: Text('${e.value}: ${riepilogo[e.key] ?? 0}'),
              selected: _esito == e.key,
              onSelected: (si) => setState(() => _esito = si ? e.key : null),
            ),
          SizedBox(
            width: 180,
            child: TextField(
              controller: _q,
              onChanged: (_) => setState(() {}),
              decoration: const InputDecoration(labelText: 'Filtra', isDense: true, prefixIcon: Icon(Icons.search, size: 18)),
            ),
          ),
          ScaricaTabella.server(
            titolo: 'Differenze dei codici',
            percorso: '$percorsoBim/codici/confronto',
            query: () => {'sede_id': '$_sede', 'tipo': _tipo, 'esito': ?_esito},
            compatto: true,
          ),
        ]),
      ],
    ];
    return ListView.builder(
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 12),
      itemCount: 1 + (c == null ? 0 : (righe.isEmpty ? 1 : righe.length)),
      itemBuilder: (context, i) {
        if (i == 0) return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: testa);
        if (righe.isEmpty) {
          return const Padding(padding: EdgeInsets.all(16), child: Text('Nessuna riga con questi filtri.', textAlign: TextAlign.center));
        }
        final r = righe[i - 1];
        final elementi = elencoDi(r['elementi']);
        return ListTile(
          key: ValueKey('confronto-${r['codice']}'),
          contentPadding: EdgeInsets.zero,
          dense: true,
          title: Text('${r['codice']}'),
          subtitle: Text([
            esitiCodici[r['esito']] ?? '',
            testoDi(r['descrizione']),
            testoDi(r['piano']),
            for (final d in elencoDi(r['differenze'])) '${d['dato']}: nel modello ${d['modello'] ?? '–'}, nel gestionale ${d['gestionale'] ?? '–'}',
          ].where((x) => x.isNotEmpty).join(' · ')),
          trailing: elementi.isEmpty
              ? null
              : IconButton(tooltip: 'Vedi nel modello', icon: const Icon(Icons.threed_rotation), onPressed: () => mostraElementi(context, elementi)),
        );
      },
    );
  }
}

/// «24/12/2026» → «2026-12-24»; null se non è una data.
String? dataIso(String t) {
  final m = RegExp(r'^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$').firstMatch(t);
  if (m == null) return null;
  final iso = '${m[3]}-${m[2]!.padLeft(2, '0')}-${m[1]!.padLeft(2, '0')}';
  final d = DateTime.tryParse(iso);
  return d != null && d.day == int.parse(m[1]!) ? iso : null;
}
