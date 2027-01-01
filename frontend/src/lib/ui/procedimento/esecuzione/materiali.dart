import 'package:flutter/material.dart';

import '../../comuni.dart';
import '../../permessi.dart';
import '../../scarica_tabella.dart';
import 'documenti_comune.dart';
import 'materiali_cam.dart';

const baseMateriali = '/api/v1/esecuzione/materiali';

/// Procedimento → Esecuzione → Materiali e CAM: accettazione dei materiali e verifica dei criteri ambientali minimi.
class MaterialiEsecuzione extends StatefulWidget {
  const MaterialiEsecuzione({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<MaterialiEsecuzione> createState() => _MaterialiEsecuzioneState();
}

class _MaterialiEsecuzioneState extends State<MaterialiEsecuzione> {
  bool _cam = false;

  @override
  Widget build(BuildContext context) => Column(children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
          child: SegmentedButton<bool>(
            showSelectedIcon: false,
            segments: const [ButtonSegment(value: false, label: Text('Materiali')), ButtonSegment(value: true, label: Text('Criteri ambientali (CAM)'))],
            selected: {_cam},
            onSelectionChanged: (s) => setState(() => _cam = s.first),
          ),
        ),
        Expanded(child: _cam ? CamEsecuzione(contrattoId: widget.contrattoId) : RegistroMateriali(contrattoId: widget.contrattoId)),
      ]);
}

class RegistroMateriali extends StatefulWidget {
  const RegistroMateriali({super.key, required this.contrattoId});

  final String contrattoId;

  @override
  State<RegistroMateriali> createState() => _RegistroMaterialiState();
}

class _RegistroMaterialiState extends State<RegistroMateriali> {
  late Future<Riga> _dati = _leggi();
  bool _daSistemare = false;

  String get _base => '$baseMateriali/${widget.contrattoId}';

  Future<Riga> _leggi() async => await apiDi(context).get(_base) as Riga;

  void _ricarica() {
    if (!mounted) return;
    setState(() {
      _dati = _leggi();
    });
  }

  Future<void> _apri(Riga d, [Riga? m]) async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => FinestraMateriale(base: _base, dati: d, materiale: m));
    if (fatto == true) _ricarica();
  }

  Future<void> _documento(Riga d, Riga m) async {
    final fatto = await showDialog<bool>(
        context: context, builder: (_) => FinestraDocumento(tipi: vociDi(d['tipi_documento']), indirizzo: '$_base/registro/${m['id']}/documenti'));
    if (fatto == true) _ricarica();
  }

  Future<void> _elimina(Riga m) async {
    if (!await conferma(context, 'Togliere il materiale?', '«${m['nome']}» esce dal registro. I file restano nella cartella del contratto.') || !mounted) return;
    try {
      await apiDi(context).delete('$_base/registro/${m['id']}');
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Riga>(future: _dati, riprova: _ricarica, builder: (context, d) => _pagina(context, d));

  Widget _pagina(BuildContext context, Riga d) {
    final tutti = righeDi(d['materiali']);
    final modificabile = d['modificabile'] == true;
    final daSistemare = [for (final m in tutti) if ((m['controllo'] as Map)['completo'] != true) m];
    final visti = _daSistemare ? daSistemare : tutti;
    return ListView(padding: const EdgeInsets.all(12), children: [
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (modificabile)
          AzioneModifica(child: FilledButton.icon(onPressed: () => _apri(d), icon: const Icon(Icons.add), label: const Text('Aggiungi materiale'))),
        if (tutti.isNotEmpty)
          FilterChip(label: Text('Da sistemare (${daSistemare.length})'), selected: _daSistemare, onSelected: (v) => setState(() => _daSistemare = v)),
        ScaricaTabella.mappe(titolo: 'Accettazione dei materiali', elenco: visti, colonne: {
          'Materiale': 'nome',
          'Voce': 'voce_codice',
          'Descrizione della voce': 'voce_descrizione',
          'Fornitore': 'fornitore',
          'Marca e modello': 'marca_modello',
          'Richiesta del': 'richiesta_il',
          'Esito': 'esito_nome',
          'Motivo o prescrizioni': 'motivo',
          'Deciso da': 'deciso_da',
          'Deciso il': 'deciso_il',
          'Dove si posa': 'posa_dove',
          'Posa del': 'posa_il',
          'Manca': (Map m) => ((m['controllo'] as Map)['mancano'] as List).join('; '),
          'Avvisi': (Map m) => ((m['controllo'] as Map)['avvisi'] as List).join('; '),
          'Note': 'note',
        }),
      ]),
      const SizedBox(height: 8),
      if (tutti.isEmpty)
        const Text('Nessun materiale nel registro. Aggiungi quelli che l\'impresa propone, con scheda tecnica e DoP: qui si vede quali sono accettati e che cosa manca.')
      else if (visti.isEmpty)
        const Text('Tutti i materiali sono a posto.'),
      for (final m in visti) _materiale(context, d, m, modificabile),
      const SizedBox(height: 8),
      Text('${d['riferimento']}', style: Theme.of(context).textTheme.bodySmall),
    ]);
  }

  Widget _materiale(BuildContext context, Riga d, Riga m, bool modificabile) {
    final tema = Theme.of(context);
    final controllo = m['controllo'] as Map;
    final (icona, colore) = switch (m['esito']) {
      'accettato' || 'accettato_prescrizioni' => (Icons.check_circle_outline, tema.colorScheme.primary),
      'rifiutato' => (Icons.block, tema.colorScheme.error),
      _ => (Icons.hourglass_empty, tema.colorScheme.tertiary),
    };
    return Card(
      key: Key('materiale-${m['id']}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Expanded(child: Text([m['nome'], if (m['marca_modello'] != null) m['marca_modello']].join(' – '), style: tema.textTheme.titleSmall)),
            if (modificabile)
              AzioneModifica(
                child: PopupMenuButton<String>(
                  tooltip: 'Azioni su ${m['nome']}',
                  onSelected: (v) => switch (v) { 'modifica' => _apri(d, m), 'documento' => _documento(d, m), _ => _elimina(m) },
                  itemBuilder: (_) => const [
                    PopupMenuItem(value: 'modifica', child: Text('Modifica o scrivi la decisione')),
                    PopupMenuItem(value: 'documento', child: Text('Aggiungi un documento')),
                    PopupMenuItem(value: 'elimina', child: Text('Togli dal registro')),
                  ],
                ),
              ),
          ]),
          Row(spacing: 6, crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(icona, size: 18, color: colore),
            Expanded(
              child: Text([
                '${m['esito_nome']}',
                if (m['deciso_da'] != null) 'da ${m['deciso_da']}, ${formatData(m['deciso_il'])}',
              ].join(' '), style: TextStyle(color: colore)),
            ),
          ]),
          if (m['motivo'] != null) Text('${m['motivo']}'),
          Text([
            if (m['fornitore'] != null) 'Fornitore: ${m['fornitore']}',
            if (m['richiesta_il'] != null) 'richiesto il ${formatData(m['richiesta_il'])}',
            if (m['voce_codice'] != null || m['voce_descrizione'] != null) 'voce ${m['voce_codice'] ?? ''} ${m['voce_descrizione'] ?? ''}',
            if (m['posa_dove'] != null || m['posa_il'] != null) 'posa: ${[m['posa_dove'], if (m['posa_il'] != null) formatData(m['posa_il'])].nonNulls.join(', ')}',
          ].join(' · '), style: tema.textTheme.bodySmall),
          Problemi(controllo['mancano'] as List, controllo['avvisi'] as List),
          ElencoDocumenti(
            titolo: 'Documenti di ${m['nome']}',
            documenti: righeDi(m['documenti']),
            tipi: vociDi(d['tipi_documento']),
            base: '$_base/documenti',
            modificabile: modificabile,
            ricarica: _ricarica,
            scadenze: m['esito'] != 'rifiutato' && (m['posa_il'] == null || '${m['posa_il']}'.compareTo(isoData(DateTime.now())) > 0),
          ),
        ]),
      ),
    );
  }
}

/// Dati di un materiale e decisione della direzione dei lavori.
class FinestraMateriale extends StatefulWidget {
  const FinestraMateriale({super.key, required this.base, required this.dati, this.materiale});

  final String base;
  final Riga dati;
  final Riga? materiale;

  @override
  State<FinestraMateriale> createState() => _FinestraMaterialeState();
}

class _FinestraMaterialeState extends State<FinestraMateriale> {
  late final Riga _m = widget.materiale ?? const {};
  late final _nome = _c('nome'), _fornitore = _c('fornitore'), _marca = _c('marca_modello'), _motivo = _c('motivo'), _chi = _c('deciso_da'), _dove = _c('posa_dove'), _note = _c('note');
  late String _esito = '${_m['esito'] ?? 'in_esame'}';
  late String? _richiesta = _m['richiesta_il'] as String?, _deciso = _m['deciso_il'] as String?, _posa = _m['posa_il'] as String?;
  late final Set<String> _richiesti = {...((_m['documenti_richiesti'] ?? widget.dati['richiesti_predefiniti']) as List).cast<String>()};
  Riga? _voce;
  bool _togliVoce = false;

  TextEditingController _c(String campo) => TextEditingController(text: '${_m[campo] ?? ''}');

  Future<void> _scegliVoce() async {
    final v = await showDialog<Riga>(context: context, builder: (_) => CercaVoce(base: widget.base));
    if (v != null && mounted) {
      setState(() {
        _voce = v;
        _togliVoce = false;
      });
    }
  }

  Future<void> _salva() async {
    final corpo = {
      'nome': _nome.text.trim(),
      'fornitore': testoO(_fornitore),
      'marca_modello': testoO(_marca),
      'richiesta_il': _richiesta,
      'esito': _esito,
      if (_esito != 'in_esame') ...{'motivo': testoO(_motivo), 'deciso_da': testoO(_chi), 'deciso_il': _deciso},
      'documenti_richiesti': _richiesti.toList(),
      'posa_dove': testoO(_dove),
      'posa_il': _posa,
      'note': testoO(_note),
      if (_voce case final v?) 'voce': {'tipo': v['tipo'], 'id': v['id'], 'numero': v['numero']},
      if (_togliVoce) 'togli_voce': true,
    };
    final api = apiDi(context);
    widget.materiale == null
        ? await api.post('${widget.base}/registro', corpo)
        : await api.put('${widget.base}/registro/${_m['id']}', {...corpo, 'versione': _m['versione']});
  }

  @override
  Widget build(BuildContext context) {
    final esiti = vociDi(widget.dati['esiti']), tipi = vociDi(widget.dati['tipi_documento']);
    final voce = _togliVoce ? null : _voce ?? (_m['voce_fonte'] == null ? null : {'codice': _m['voce_codice'], 'descrizione': _m['voce_descrizione']});
    return LiberaAllaFine(
      [_nome, _fornitore, _marca, _motivo, _chi, _dove, _note],
      child: FinestraModulo(
        titolo: widget.materiale == null ? 'Aggiungi materiale' : 'Modifica materiale',
        pronto: _nome.text.trim().isNotEmpty,
        salva: _salva,
        campi: [
          CampoTesto('Materiale o componente', _nome, massimo: 255, cambia: (_) => setState(() {})),
          CampoTesto('Fornitore', _fornitore, massimo: 200),
          CampoTesto('Marca e modello', _marca, massimo: 255),
          Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            Text(voce == null ? 'Nessuna voce di computo collegata' : 'Voce: ${voce['codice'] ?? ''} ${voce['descrizione'] ?? ''}'),
            TextButton(onPressed: _scegliVoce, child: Text(voce == null ? 'Collega una voce' : 'Cambia')),
            if (voce != null)
              TextButton(
                  onPressed: () => setState(() {
                        _voce = null;
                        _togliVoce = true;
                      }),
                  child: const Text('Togli')),
          ]),
          CampoData('Richiesta dell\'impresa', _richiesta, (v) => setState(() => _richiesta = v)),
          const Text('Documenti da avere'),
          Wrap(spacing: 6, runSpacing: 6, children: [
            for (final t in tipi.entries)
              if (t.key != 'altro')
                FilterChip(label: Text(t.value), selected: _richiesti.contains(t.key), onSelected: (v) => setState(() => v ? _richiesti.add(t.key) : _richiesti.remove(t.key))),
          ]),
          DropdownButtonFormField<String>(
            initialValue: _esito,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Decisione della direzione dei lavori'),
            items: [for (final e in esiti.entries) DropdownMenuItem(value: e.key, child: Text(e.value))],
            onChanged: (v) => setState(() => _esito = v ?? _esito),
          ),
          if (_esito != 'in_esame') ...[
            if (_esito != 'accettato') CampoTesto(_esito == 'rifiutato' ? 'Motivo del rifiuto' : 'Prescrizioni', _motivo, righe: 4, massimo: 2000),
            CampoTesto('Chi ha deciso', _chi, massimo: 150),
            CampoData('Data della decisione', _deciso, (v) => setState(() => _deciso = v)),
          ],
          CampoTesto('Dove si posa', _dove, massimo: 500, righe: 2),
          CampoData('Data della posa', _posa, (v) => setState(() => _posa = v), aiuto: 'I certificati devono valere in questo giorno'),
          CampoTesto('Note', _note, righe: 3, massimo: 5000),
        ],
      ),
    );
  }
}

/// Cerca una voce nei computi del contratto.
class CercaVoce extends StatefulWidget {
  const CercaVoce({super.key, required this.base});

  final String base;

  @override
  State<CercaVoce> createState() => _CercaVoceState();
}

class _CercaVoceState extends State<CercaVoce> {
  final _testo = TextEditingController();
  late Future<Riga> _dati = _leggi();

  Future<Riga> _leggi() async => await apiDi(context).get('${widget.base}/voci', query: {'q': _testo.text.trim()}) as Riga;

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  void _cerca() => setState(() {
        _dati = _leggi();
      });

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Scegli la voce di computo'),
        content: SizedBox(
          width: 600,
          height: 420,
          child: Column(children: [
            TextField(
              controller: _testo,
              autofocus: true,
              onSubmitted: (_) => _cerca(),
              decoration: InputDecoration(labelText: 'Codice o parole', suffixIcon: IconButton(tooltip: 'Cerca', icon: const Icon(Icons.search), onPressed: _cerca)),
            ),
            Expanded(
              child: Caricamento<Riga>(
                future: _dati,
                riprova: _cerca,
                builder: (context, d) {
                  final voci = righeDi(d['voci']);
                  if (voci.isEmpty) {
                    return Center(child: Text(d['nel_contratto'] == 0 ? 'Il contratto non ha computi: caricali in Contabilità → Computi e SAL' : 'Nessuna voce trovata'));
                  }
                  return ListView(children: [
                    if ((d['totale'] as int) > voci.length) Text('Prime ${voci.length} di ${d['totale']}: aggiungi parole per restringere'),
                    for (final v in voci)
                      InkWell(
                        onTap: () => Navigator.pop(context, v),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(vertical: 8),
                          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                            Text('${v['codice'] ?? 'senza codice'} – ${v['descrizione'] ?? ''}'),
                            Text('${v['titolo']}, voce ${v['numero']}', style: Theme.of(context).textTheme.bodySmall),
                          ]),
                        ),
                      ),
                  ]);
                },
              ),
            ),
          ]),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
      );
}
