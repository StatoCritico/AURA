import 'package:flutter/material.dart';

import '../../../util/download.dart';
import '../../comuni.dart';
import '../../permessi.dart';
import '../../scarica_tabella.dart';
import 'documenti_comune.dart';
import 'materiali.dart' show baseMateriali;

/// Verifica dei criteri ambientali minimi: edizione fissata per il contratto, criteri che si applicano, prove e avanzamento.
class CamEsecuzione extends StatefulWidget {
  const CamEsecuzione({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<CamEsecuzione> createState() => _CamEsecuzioneState();
}

class _CamEsecuzioneState extends State<CamEsecuzione> {
  late Future<Riga> _dati = _leggi();
  bool _aperti = false, _occupato = false;

  String get _base => '$baseMateriali/${widget.contrattoId}';

  Future<Riga> _leggi() async => await apiDi(context).get('$_base/cam') as Riga;

  void _ricarica() {
    if (!mounted) return;
    setState(() {
      _dati = _leggi();
    });
  }

  Future<void> _edizione(Riga d, String codice, {int versione = 0, String? motivo}) async {
    setState(() => _occupato = true);
    try {
      await apiDi(context).put('$_base/cam/edizione', {'edizione': codice, 'motivo': motivo, 'versione': versione});
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _cambiaEdizione(Riga d) async {
    final scelta = d['scelta'] as Map;
    final altre = [for (final e in righeDi(d['edizioni'])) if (e['codice'] != scelta['edizione']) e];
    final r = await showDialog<(String, String)>(context: context, builder: (_) => _CambiaEdizione(altre));
    if (r != null && mounted) await _edizione(d, r.$1, versione: scelta['versione'] as int, motivo: r.$2);
  }

  /// Segna in una volta i criteri ancora da decidere di un gruppo.
  Future<void> _nonApplicabili(String gruppo, List<Riga> criteri) async {
    final motivo = await showDialog<String>(context: context, builder: (_) => _Motivo('$gruppo: ${criteri.length} criteri non si applicano'));
    if (motivo == null || !mounted) return;
    setState(() => _occupato = true);
    try {
      for (final c in criteri) {
        if (!mounted) return;
        await apiDi(context).put('$_base/cam/criteri/${c['codice']}', {'applicabile': false, 'motivo': motivo, 'versione': c['versione']});
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) {
        setState(() => _occupato = false);
        _ricarica();
      }
    }
  }

  Future<void> _apri(Riga d, Riga c) async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => FinestraCriterio(base: _base, dati: d, criterio: c));
    if (fatto == true) _ricarica();
  }

  @override
  Widget build(BuildContext context) => Caricamento<Riga>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) => d['scelta'] == null
            ? _scelta(context, d)
            : d['edizione'] == null
                ? Center(child: Text('L\'edizione «${(d['scelta'] as Map)['edizione']}» scelta per il contratto non è in questa versione di AURA.'))
                : _criteri(context, d),
      );

  Widget _scelta(BuildContext context, Riga d) => ListView(padding: const EdgeInsets.all(12), children: [
        const Text('Scegli quale edizione dei criteri ambientali minimi vale per questo contratto: è scritta nel capitolato o nella relazione CAM.'),
        const SizedBox(height: 8),
        Text('${d['proposta_motivo']}', style: Theme.of(context).textTheme.bodySmall),
        for (final e in righeDi(d['edizioni']))
          Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 4, children: [
                Text('${e['titolo']}${e['codice'] == d['proposta'] ? ' (proposta)' : ''}', style: Theme.of(context).textTheme.titleSmall),
                Text('${e['pubblicazione']}. In vigore dal ${formatData(e['dal'])}${e['al'] == null ? '' : ' al ${formatData(e['al'])}'}. ${e['numero_criteri']} criteri${(e['da_confrontare'] as num? ?? 0) == 0 ? ', tutti confrontati con il decreto' : ', ${e['da_confrontare']} non ancora confrontati con il decreto'}.'),
                if (d['modificabile'] == true)
                  AzioneModifica(child: FilledButton.tonal(onPressed: _occupato ? null : () => _edizione(d, '${e['codice']}'), child: const Text('Usa questa edizione'))),
              ]),
            ),
          ),
        ScaricaTabella.mappe(titolo: 'Edizioni dei CAM', elenco: righeDi(d['edizioni']), compatto: true, colonne: const {
          'Edizione': 'titolo', 'Pubblicazione': 'pubblicazione', 'Dal': 'dal', 'Al': 'al', 'Criteri': 'numero_criteri', 'Da confrontare con il decreto': 'da_confrontare', 'Fonte': 'fonte',
        }),
      ]);

  Widget _criteri(BuildContext context, Riga d) {
    final tema = Theme.of(context);
    final a = d['avanzamento'] as Map, e = d['edizione'] as Map, scelta = d['scelta'] as Map;
    final modificabile = d['modificabile'] == true;
    final tutti = righeDi(d['criteri']);
    final visti = [for (final c in tutti) if (!_aperti || (c['conta'] == true && c['fatto'] != true)) c];
    final daConfrontare = tutti.where((c) => c['conta'] == true && c['da_verificare'] == true).length;
    final gruppi = <String, List<Riga>>{};
    for (final c in visti) {
      gruppi.putIfAbsent('${c['gruppo_nome']}', () => []).add(c);
    }
    return ListView(padding: const EdgeInsets.all(12), children: [
      Text('Completato ${a['percentuale']}%: ${a['fatti']} criteri su ${a['totale']}', style: tema.textTheme.titleMedium),
      const SizedBox(height: 4),
      LinearProgressIndicator(value: (a['percentuale'] as num) / 100, semanticsLabel: 'Criteri completati'),
      const SizedBox(height: 4),
      Text('${a['da_decidere']} da decidere, ${a['verificati']} verificati, ${a['non_applicabili']} non applicabili. '
          '${e['titolo']}, scelta da ${scelta['scelta_da']} il ${formatData(scelta['scelta_il'])}${scelta['motivo'] == null ? '' : ': ${scelta['motivo']}'}.'),
      if (daConfrontare > 0)
        Text('$daConfrontare criteri non sono ancora stati confrontati con il decreto: per quelli controlla numero e contenuto prima di usarli.',
            style: TextStyle(color: tema.colorScheme.tertiary)),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        FilterChip(label: const Text('Solo quelli aperti'), selected: _aperti, onSelected: (v) => setState(() => _aperti = v)),
        ScaricaTabella.server(titolo: 'Verifica CAM', percorso: '$_base/cam/esporta'),
        AzioneModifica(
          child: OutlinedButton.icon(
              onPressed: () => salvaFile(apiDi(context), '$_base/cam/esporta', 'CAM.pdf', query: const {'formato': 'pdf'}), icon: const Icon(Icons.picture_as_pdf_outlined), label: const Text('PDF')),
        ),
        if (modificabile) AzioneModifica(child: TextButton(onPressed: _occupato ? null : () => _cambiaEdizione(d), child: const Text('Cambia edizione'))),
      ]),
      if (_occupato) const LinearProgressIndicator(),
      if (visti.isEmpty) const Padding(padding: EdgeInsets.all(12), child: Text('Nessun criterio aperto.')),
      for (final g in gruppi.entries) _gruppo(context, d, g.key, g.value, modificabile),
      Text('Titoli e indicazioni sono riassunti di AURA e non sostituiscono il decreto: prima di contestare o accettare una prova leggi il criterio. Fonte: ${e['fonte']} Letto il ${formatData(e['letto_il'])}.', style: tema.textTheme.bodySmall),
    ]);
  }

  Widget _gruppo(BuildContext context, Riga d, String nome, List<Riga> criteri, bool modificabile) {
    final daDecidere = [for (final c in criteri) if (c['applicabile'] == null && c['premiante'] != true) c];
    return Padding(
      padding: const EdgeInsets.only(top: 12),
      child: Sezione(
        titolo: nome,
        azioni: [
          if (modificabile && daDecidere.isNotEmpty)
            AzioneModifica(child: TextButton(onPressed: _occupato ? null : () => _nonApplicabili(nome, daDecidere), child: const Text('Non si applicano'))),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [for (final c in criteri) _criterio(context, d, c)]),
      ),
    );
  }

  Widget _criterio(BuildContext context, Riga d, Riga c) {
    final tema = Theme.of(context);
    final colore = c['fatto'] == true
        ? tema.colorScheme.primary
        : c['conta'] == true
            ? tema.colorScheme.tertiary
            : tema.colorScheme.outline;
    return InkWell(
      key: Key('criterio-${c['codice']}'),
      onTap: () => _apri(d, c),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 8),
        child: Row(crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
          Icon(c['fatto'] == true ? Icons.check_circle_outline : Icons.radio_button_unchecked, size: 18, color: colore),
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('${c['codice']} ${c['titolo']}'),
              Text([
                '${c['stato']}',
                '${c['compete_nome']}',
                if (c['motivo'] != null) '${c['motivo']}',
                if (c['prova_documento'] != null || c['prova_testo'] != null) 'prova: ${[c['prova_documento'], c['prova_testo']].nonNulls.join(', ')}',
              ].join(' · '), style: tema.textTheme.bodySmall?.copyWith(color: colore)),
            ]),
          ),
          const Icon(Icons.chevron_right, size: 18),
        ]),
      ),
    );
  }
}

class _Motivo extends StatefulWidget {
  const _Motivo(this.titolo);

  final String titolo;

  @override
  State<_Motivo> createState() => _MotivoState();
}

class _MotivoState extends State<_Motivo> {
  final _testo = TextEditingController();

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.titolo),
        content: SizedBox(width: 480, child: CampoTesto('Perché non si applicano', _testo, righe: 4, massimo: 1000, cambia: (_) => setState(() {}))),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _testo.text.trim().isEmpty ? null : () => Navigator.pop(context, _testo.text.trim()), child: const Text('Segna')),
        ],
      );
}

class _CambiaEdizione extends StatefulWidget {
  const _CambiaEdizione(this.edizioni);

  final List<Riga> edizioni;

  @override
  State<_CambiaEdizione> createState() => _CambiaEdizioneState();
}

class _CambiaEdizioneState extends State<_CambiaEdizione> {
  String? _scelta;
  final _motivo = TextEditingController();

  @override
  void dispose() {
    _motivo.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Cambia edizione dei CAM'),
        content: SizedBox(
          width: 480,
          child: Column(mainAxisSize: MainAxisSize.min, spacing: 10, children: [
            const Text('Le verifiche già fatte restano legate alla vecchia edizione: se torni indietro le ritrovi.'),
            DropdownButtonFormField<String>(
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Edizione'),
              items: [for (final e in widget.edizioni) DropdownMenuItem(value: '${e['codice']}', child: Text('${e['titolo']}', overflow: TextOverflow.ellipsis))],
              onChanged: (v) => setState(() => _scelta = v),
            ),
            CampoTesto('Perché la cambi', _motivo, righe: 3, massimo: 500, cambia: (_) => setState(() {})),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
              onPressed: _scelta == null || _motivo.text.trim().isEmpty ? null : () => Navigator.pop(context, (_scelta!, _motivo.text.trim())), child: const Text('Cambia')),
        ],
      );
}

/// Un criterio: che cosa si verifica, se si applica, e la prova.
class FinestraCriterio extends StatefulWidget {
  const FinestraCriterio({super.key, required this.base, required this.dati, required this.criterio});

  final String base;
  final Riga dati, criterio;

  @override
  State<FinestraCriterio> createState() => _FinestraCriterioState();
}

class _FinestraCriterioState extends State<FinestraCriterio> {
  late final Riga _c = widget.criterio;
  late bool? _applicabile = _c['applicabile'] as bool?;
  late bool _verificato = _c['verificato'] == true;
  late String? _documento = _c['prova_documento_id'] as String?;
  late final _motivo = TextEditingController(text: '${_c['motivo'] ?? ''}'), _prova = TextEditingController(text: '${_c['prova_testo'] ?? ''}');
  late final List<Riga> _prove = [...righeDi(widget.dati['prove'])];

  Future<void> _carica() async {
    Riga? nuovo;
    await showDialog<bool>(
      context: context,
      builder: (_) => FinestraDocumento(tipi: vociDi(widget.dati['tipi_documento']), tipo: 'cam', indirizzo: '${widget.base}/cam/criteri/${_c['codice']}/documenti'),
    );
    if (!mounted) return;
    try {
      final d = await apiDi(context).get('${widget.base}/cam') as Riga;
      final prima = {for (final p in _prove) p['id']};
      final ora = righeDi(d['prove']);
      nuovo = ora.where((p) => !prima.contains(p['id'])).lastOrNull;
      if (!mounted) return;
      setState(() {
        _prove
          ..clear()
          ..addAll(ora);
        if (nuovo != null) _documento = '${nuovo['id']}';
      });
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _salva() => apiDi(context).put('${widget.base}/cam/criteri/${_c['codice']}', {
        'applicabile': _applicabile,
        'motivo': _applicabile == false ? testoO(_motivo) : null,
        'verificato': _applicabile == true && _verificato,
        'prova': _applicabile == true ? testoO(_prova) : null,
        'prova_documento_id': _applicabile == true ? _documento : null,
        'versione': _c['versione'],
      });

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final modificabile = widget.dati['modificabile'] == true && !soloConsultazione(context);
    return LiberaAllaFine(
      [_motivo, _prova],
      child: FinestraModulo(
        titolo: '${_c['codice']} ${_c['titolo']}',
        pronto: modificabile,
        salva: _salva,
        campi: [
          Text('${_c['verifica']}'),
          Text('Prova: ${_c['prova']}. Compete a: ${_c['compete_nome']}.', style: tema.textTheme.bodySmall),
          Text('${_c['riferimento']}${_c['nota'] == null ? '' : '. ${_c['nota']}'}', style: tema.textTheme.bodySmall),
          if (_c['da_verificare'] == true) Text('Non ancora confrontato con il testo del decreto.', style: TextStyle(color: tema.colorScheme.tertiary)),
          if (modificabile) ...[
            SegmentedButton<bool?>(
              showSelectedIcon: false,
              segments: const [
                ButtonSegment(value: null, label: Text('Da decidere')),
                ButtonSegment(value: true, label: Text('Si applica')),
                ButtonSegment(value: false, label: Text('No')),
              ],
              selected: {_applicabile},
              onSelectionChanged: (s) => setState(() => _applicabile = s.first),
            ),
            if (_applicabile == false) CampoTesto('Perché non si applica', _motivo, righe: 4, massimo: 1000),
            if (_applicabile == true) ...[
              DropdownButtonFormField<String?>(
                key: ValueKey('prova-$_documento-${_prove.length}'),
                initialValue: _prove.any((p) => p['id'] == _documento) ? _documento : null,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Documento di prova'),
                items: [
                  const DropdownMenuItem(value: null, child: Text('Nessuno')),
                  for (final p in _prove) DropdownMenuItem(value: '${p['id']}', child: Text('${p['nome']} (${p['di']})', overflow: TextOverflow.ellipsis)),
                ],
                onChanged: (v) => setState(() => _documento = v),
              ),
              Align(
                alignment: Alignment.centerLeft,
                child: Wrap(spacing: 8, children: [
                  TextButton.icon(onPressed: _carica, icon: const Icon(Icons.upload_file_outlined), label: const Text('Carica una prova')),
                  if (_documento != null)
                    TextButton.icon(
                        onPressed: () => salvaFile(apiDi(context), '${widget.base}/documenti/$_documento/file', 'prova'), icon: const Icon(Icons.open_in_new), label: const Text('Apri')),
                ]),
              ),
              CampoTesto('Oppure dove si trova la prova', _prova, righe: 3, massimo: 1000),
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                value: _verificato,
                onChanged: (v) => setState(() => _verificato = v ?? false),
                title: const Text('Verificato'),
                subtitle: _c['verificato'] == true ? Text('Da ${_c['verificato_da']} il ${formatData(_c['verificato_il'])}') : null,
              ),
            ],
          ] else
            Text('${_c['stato']}${_c['motivo'] == null ? '' : ': ${_c['motivo']}'}'),
        ],
      ),
    );
  }
}
