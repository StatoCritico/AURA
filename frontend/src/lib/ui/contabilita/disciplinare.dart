import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'disciplinare_testi.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// Disciplinari del contratto e archivio dei testi dell'ufficio.
class FinestraDisciplinari extends StatefulWidget {
  const FinestraDisciplinari({super.key, required this.api, required this.ambito, this.scegli = scegliFile});

  final ApiClient api;
  final Map<String, String> ambito;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  State<FinestraDisciplinari> createState() => _FinestraDisciplinariState();
}

class _FinestraDisciplinariState extends State<FinestraDisciplinari> {
  List<Dati>? _elenco;
  Object? _errore;
  bool _archivio = false;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final r = await widget.api.get(baseDisciplinari, query: widget.ambito) as Dati;
      if (mounted) {
        setState(() {
          _elenco = elencoDi(r['disciplinari']);
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _apri(Dati d) async {
    await showDialog<void>(context: context, builder: (_) => FinestraDisciplinare(api: widget.api, disciplinare: d));
    if (mounted) await _leggi();
  }

  Future<void> _nuovo() async {
    final d = await showDialog<Dati>(context: context, builder: (_) => _NuovoDisciplinare(api: widget.api, ambito: widget.ambito));
    if (d != null && mounted) await _apri(d);
  }

  Future<void> _tocca(Dati d) async {
    try {
      final intero = await widget.api.get('$baseDisciplinari/${d['id']}') as Dati;
      if (mounted) await _apri(intero);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Dati d) async {
    if (!await conferma(context, 'Elimina il disciplinare', 'Togliere «${d['titolo']}»? I testi dell\'archivio restano.') || !mounted) return;
    try {
      await widget.api.delete('$baseDisciplinari/${d['id']}');
      if (mounted) await _leggi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => FinestraLavori(
        titolo: 'Disciplinare tecnico',
        larghezza: 1050,
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          Wrap(spacing: 8, children: [
            ChoiceChip(label: const Text('Disciplinari'), selected: !_archivio, onSelected: (_) => setState(() => _archivio = false)),
            ChoiceChip(key: const ValueKey('disc-archivio'), label: const Text('Archivio dei testi'), selected: _archivio, onSelected: (_) => setState(() => _archivio = true)),
          ]),
          const SizedBox(height: 12),
          if (_archivio) ArchivioTesti(api: widget.api, scegli: widget.scegli) else ..._disciplinari(context),
        ]),
      );

  List<Widget> _disciplinari(BuildContext context) => [
        const Text('AURA sceglie dall\'archivio i testi che riguardano le voci del computo; tu li controlli, li ordini e scarichi il documento sulla carta intestata.'),
        const SizedBox(height: 12),
        Wrap(spacing: 12, runSpacing: 8, children: [
          AzioneModifica(child: FilledButton.icon(key: const ValueKey('disc-nuovo'), onPressed: _nuovo, icon: const Icon(Icons.add), label: const Text('Nuovo da un computo'))),
          ScaricaTabella.mappe(titolo: 'Disciplinari tecnici', elenco: _elenco ?? const [], colonne: const {
            'Titolo': 'titolo', 'Oggetto': 'oggetto', 'Paragrafi': 'paragrafi', 'Modificato il': 'modificato_il', 'Creato da': 'creato_da',
          }),
        ]),
        if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
        if (_elenco == null && _errore == null) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
        const SizedBox(height: 8),
        if (_elenco?.isEmpty ?? false) const Text('Nessun disciplinare. Creane uno da un computo; se l\'archivio è vuoto comincia da «Archivio dei testi».'),
        for (final d in _elenco ?? const <Dati>[])
          Card(
            child: ListTile(
              leading: const Icon(Icons.article_outlined),
              title: Text('${d['titolo']}'),
              subtitle: Text(['${d['paragrafi']} paragrafi', 'modificato il ${giorno(d['modificato_il'])}', if (d['oggetto'] != null) '${d['oggetto']}'].join(' · ')),
              onTap: () => _tocca(d),
              trailing: AzioneModifica(child: IconButton(tooltip: 'Elimina', icon: const Icon(Icons.delete_outline), onPressed: () => _elimina(d))),
            ),
          ),
      ];
}

/// Un computo in preparazione o un file del contratto, in una tendina. Il valore è «tipo/id».
class SceltaComputo extends StatefulWidget {
  const SceltaComputo({super.key, required this.api, required this.ambito, required this.valore, required this.cambia, this.vuoto});

  final ApiClient api;
  final Map<String, String> ambito;
  final String? valore;

  /// Il valore e il titolo del computo scelto.
  final void Function(String? valore, String titolo) cambia;

  /// Testo della scelta «nessun computo»; null se è obbligatorio.
  final String? vuoto;

  @override
  State<SceltaComputo> createState() => _SceltaComputoState();
}

class _SceltaComputoState extends State<SceltaComputo> {
  Map<String, String>? _computi;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final b = await widget.api.get('$baseContabilita/bozze', query: widget.ambito) as Dati, l = await widget.api.get('$baseContabilita/lavori', query: widget.ambito) as Dati;
      if (!mounted) return;
      setState(() => _computi = {
            for (final x in elencoDi(b['bozze'])) if ((x['numero_voci'] as int? ?? 0) > 0) 'bozza/${x['id']}': '${x['titolo']} (in preparazione)',
            for (final x in elencoDi(l['file'])) if (x['tipo'] != 'contabilita') 'file/${x['id']}': '${x['titolo'] ?? x['nome_file']} (${nomiTipoFile[x['tipo']] ?? 'file'})',
          });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = _computi;
    if (_errore != null) return Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error));
    if (c == null) return const LinearProgressIndicator();
    if (c.isEmpty) return Text(widget.vuoto == null ? 'Non ci sono computi: preparane uno o carica un file XPWE.' : 'Non ci sono computi da cui leggere i dati.');
    return DropdownButtonFormField<String?>(
      key: const ValueKey('scelta-computo'),
      initialValue: c.containsKey(widget.valore) ? widget.valore : null,
      isExpanded: true,
      decoration: const InputDecoration(labelText: 'Computo', isDense: true),
      items: [
        if (widget.vuoto != null) DropdownMenuItem(child: Text(widget.vuoto!)),
        for (final e in c.entries) DropdownMenuItem(value: e.key, child: Text(e.value, overflow: TextOverflow.ellipsis)),
      ],
      onChanged: (v) => widget.cambia(v, c[v] ?? ''),
    );
  }
}

class _NuovoDisciplinare extends StatefulWidget {
  const _NuovoDisciplinare({required this.api, required this.ambito});

  final ApiClient api;
  final Map<String, String> ambito;

  @override
  State<_NuovoDisciplinare> createState() => _NuovoDisciplinareState();
}

class _NuovoDisciplinareState extends State<_NuovoDisciplinare> {
  final _titolo = TextEditingController(text: 'Disciplinare tecnico'), _oggetto = TextEditingController();
  String? _computo;
  bool _lavoro = false;

  @override
  void dispose() {
    _titolo.dispose();
    _oggetto.dispose();
    super.dispose();
  }

  Future<void> _crea() async {
    setState(() => _lavoro = true);
    try {
      final [tipo, id] = _computo!.split('/');
      final r = await widget.api.post(baseDisciplinari, {'titolo': _titolo.text.trim(), 'oggetto': vuoto(_oggetto.text), 'computo_tipo': tipo, 'computo_id': id}) as Dati;
      if (mounted) Navigator.pop(context, r);
    } catch (e) {
      if (!mounted) return;
      setState(() => _lavoro = false);
      mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Nuovo disciplinare'),
        content: SizedBox(
          width: 460,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              SceltaComputo(api: widget.api, ambito: widget.ambito, valore: _computo, cambia: (v, _) => setState(() => _computo = v)),
              const SizedBox(height: 12),
              TextField(controller: _titolo, onChanged: (_) => setState(() {}), decoration: const InputDecoration(labelText: 'Titolo')),
              const SizedBox(height: 12),
              TextField(controller: _oggetto, maxLines: 2, decoration: const InputDecoration(labelText: 'Oggetto dei lavori', helperText: 'Vuoto: quello del computo')),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(key: const ValueKey('disc-crea'), onPressed: _lavoro || _computo == null || _titolo.text.trim().isEmpty ? null : _crea, child: const Text('Crea')),
        ],
      );
}

/// Il documento: paragrafi nell'ordine, voci senza testo, norme.
class FinestraDisciplinare extends StatefulWidget {
  const FinestraDisciplinare({super.key, required this.api, required this.disciplinare});

  final ApiClient api;
  final Dati disciplinare;

  @override
  State<FinestraDisciplinare> createState() => _FinestraDisciplinareState();
}

class _FinestraDisciplinareState extends State<FinestraDisciplinare> {
  late Dati _d = widget.disciplinare;
  late List<Dati> _righe = [...elencoDi(_d['righe'])];
  bool _modificato = false, _lavoro = false;

  String get _base => '$baseDisciplinari/${_d['id']}';

  Future<bool> _chiama(Future<Object?> Function() f) async {
    setState(() => _lavoro = true);
    try {
      final r = await f() as Dati;
      if (!mounted) return false;
      setState(() {
        _d = r;
        _righe = [...elencoDi(r['righe'])];
        _modificato = false;
      });
      return true;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return false;
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<bool> _salva() => _chiama(() => widget.api.put(_base, {
        'versione': _d['versione'], 'titolo': _d['titolo'], 'oggetto': _d['oggetto'], //
        'righe': [for (final r in _righe) {'paragrafo_id': r['paragrafo_id'], 'capitolo': r['capitolo']}],
      }));

  Future<void> _cercaTesti() async {
    if (_modificato && !await _salva()) return;
    final prima = _righe.length;
    if (await _chiama(() => widget.api.post('$_base/ricerca', {'versione': _d['versione']})) && mounted) {
      mostraMessaggio(context, _righe.length == prima ? 'Nessun altro testo riguarda queste voci' : 'Aggiunti ${_righe.length - prima} paragrafi');
    }
  }

  void _sposta(int i, int di) => setState(() {
        final r = _righe.removeAt(i);
        final vicino = _righe[(i + di).clamp(0, _righe.length - 1)];
        _righe.insert(i + di, {...r, if (vicino['capitolo'] != r['capitolo']) 'capitolo': vicino['capitolo']});
        _modificato = true;
      });

  Future<void> _aggiungi() async {
    final altri = [for (final a in elencoDi(_d['altri'])) if (!_righe.any((r) => r['paragrafo_id'] == a['id'])) a];
    final scelto = await showDialog<Dati>(
      context: context,
      builder: (c) => SimpleDialog(title: const Text('Aggiungi un paragrafo'), children: [
        if (altri.isEmpty) const Padding(padding: EdgeInsets.all(24), child: Text('Tutti i testi dell\'archivio sono già nel documento.')),
        for (final a in altri) SimpleDialogOption(onPressed: () => Navigator.pop(c, a), child: Text('${a['titolo']}${a['stato'] == 'approvato' ? '' : ' (in bozza)'}')),
      ]),
    );
    if (scelto == null || !mounted) return;
    setState(() {
      _righe.add({
        'paragrafo_id': scelto['id'], 'titolo': scelto['titolo'], 'capitolo': _righe.lastOrNull?['capitolo'] ?? '', 'presente': true, 'entra': scelto['stato'] == 'approvato', //
        'stato': scelto['stato'], 'motivo': 'aggiunto a mano', 'voci': const [],
      });
      _modificato = true;
    });
  }

  Future<void> _apriTesto(Dati r) async {
    if (r['presente'] != true) return;
    if (_modificato && !await _salva()) return;
    try {
      final p = await widget.api.get('$baseParagrafi/${r['paragrafo_id']}') as Dati;
      if (!mounted) return;
      await showDialog<void>(context: context, builder: (_) => FinestraParagrafo(api: widget.api, paragrafo: p));
      if (mounted) await _chiama(() => widget.api.get(_base));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _scriviTesto(Dati voce) async {
    if (_modificato && !await _salva()) return;
    if (!mounted) return;
    final codice = '${voce['codice'] ?? ''}';
    await showDialog<void>(context: context, builder: (_) => FinestraParagrafo(api: widget.api, codici: [if (codice.isNotEmpty) codice]));
    if (mounted) await _cercaTesti();
  }

  Future<void> _scarica(String formato) async {
    if (_modificato && !soloConsultazione(context) && !await _salva()) return;
    if (!_righe.any((r) => r['entra'] == true)) {
      if (mounted) mostraMessaggio(context, 'Nessun paragrafo approvato: tocca un paragrafo, leggilo e approvalo');
      return;
    }
    await salvaFile(widget.api, '$_base/documento', 'disciplinare.$formato', query: {'formato': formato});
  }

  Future<void> _chiudi() async {
    if (_modificato && !await conferma(context, 'Modifiche non salvate', 'Chiudere senza salvare il disciplinare?')) return;
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final sola = soloConsultazione(context);
    final testi = Theme.of(context).textTheme, colori = Theme.of(context).colorScheme;
    final mancano = elencoDi(_d['senza_testo']);
    final fuori = _righe.where((r) => r['entra'] != true).length;
    return PopScope(
      canPop: !_modificato,
      onPopInvokedWithResult: (fatto, _) => fatto ? null : _chiudi(),
      child: FinestraLavori(
        titolo: '${_d['titolo']}',
        larghezza: 1050,
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          if (_lavoro) const LinearProgressIndicator(),
          Text('Dal computo «${_d['computo']}», ${_d['articoli']} articoli.'),
          if (fuori > 0) Text(fuori == 1 ? 'Un paragrafo non è approvato: non entra nel documento.' : '$fuori paragrafi non sono approvati: non entrano nel documento.', style: TextStyle(color: colori.error)),
          for (final a in (_d['avvisi'] as List? ?? const [])) Text('$a', style: TextStyle(color: colori.error)),
          const SizedBox(height: 12),
          Wrap(spacing: 8, runSpacing: 8, children: [
            if (!sola) ...[
              OutlinedButton.icon(key: const ValueKey('disc-aggiungi'), onPressed: _lavoro ? null : _aggiungi, icon: const Icon(Icons.add), label: const Text('Aggiungi un paragrafo')),
              OutlinedButton.icon(onPressed: _lavoro ? null : _cercaTesti, icon: const Icon(Icons.manage_search), label: const Text('Cerca altri testi')),
            ],
            ScaricaTabella.mappe(titolo: 'Paragrafi del disciplinare', elenco: _righe, colonne: {
              'Capitolo': 'capitolo', 'Paragrafo': 'titolo', 'Stato': 'stato', 'Entra nel documento': (r) => r['entra'] == true ? 'Sì' : 'No', 'Perché': 'motivo', 'Voci': (r) => (r['voci'] as List).join('; '),
            }),
          ]),
          const SizedBox(height: 8),
          if (_righe.isEmpty) const Text('Nessun testo dell\'archivio riguarda queste voci. Scrivi i testi che mancano qui sotto o aggiungi un paragrafo.'),
          for (final (i, r) in _righe.indexed) ...[
            if (i == 0 || _righe[i - 1]['capitolo'] != r['capitolo'])
              Padding(padding: const EdgeInsets.only(top: 12, bottom: 4), child: Text('${r['capitolo']}'.isEmpty ? 'Altre lavorazioni' : '${r['capitolo']}', style: testi.titleSmall)),
            _riga(i, r, sola, colori),
          ],
          const SizedBox(height: 16),
          if (!_modificato) ...[
            Text('Voci senza testo (${mancano.length})', style: testi.titleMedium),
            if (mancano.isEmpty) const Text('Ogni voce del computo ha almeno un paragrafo.'),
            for (final v in mancano)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text('${v['codice'] ?? ''}'.isEmpty ? 'Senza codice' : '${v['codice']}'),
                subtitle: Text('${v['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
                trailing: AzioneModifica(child: TextButton(onPressed: () => _scriviTesto(v), child: const Text('Scrivi il testo'))),
              ),
            if (elencoDi(_d['norme']).isNotEmpty) ...[const SizedBox(height: 16), ElencoNorme(elencoDi(_d['norme']))],
          ],
        ]),
        azioni: [
          if (!sola) ...[
            MenuAnchor(
              builder: (_, c, _) => OutlinedButton.icon(
                  key: const ValueKey('disc-scarica'), onPressed: () => c.isOpen ? c.close() : c.open(), icon: const Icon(Icons.download_outlined), label: const Text('Scarica il documento')),
              menuChildren: [
                for (final (f, t) in const [('docx', 'Word (.docx)'), ('odt', 'LibreOffice (.odt)'), ('pdf', 'PDF')]) MenuItemButton(onPressed: () => _scarica(f), child: Text(t)),
              ],
            ),
            FilledButton(key: const ValueKey('disc-salva'), onPressed: _modificato && !_lavoro ? _salva : null, child: const Text('Salva')),
          ],
        ],
      ),
    );
  }

  Widget _riga(int i, Dati r, bool sola, ColorScheme colori) => Card(
        key: ValueKey('riga-${r['paragrafo_id']}'),
        child: ListTile(
          leading: Icon(r['entra'] == true ? Icons.verified_outlined : Icons.edit_note_outlined, color: r['entra'] == true ? Colors.green.shade700 : colori.error),
          title: Text('${r['titolo']}'),
          subtitle: Text([
            if (r['presente'] != true) 'non è più nell\'archivio' else if (r['entra'] != true) 'in bozza: non entra' else if (r['modifiche_in_bozza'] == true) 'approvato, con modifiche in bozza' else 'approvato',
            '${r['motivo']}',
            if ((r['voci'] as List).isNotEmpty) 'voci ${(r['voci'] as List).join(', ')}',
          ].join(' · ')),
          onTap: () => _apriTesto(r),
          trailing: sola
              ? null
              : PopupMenuButton<String>(
                  tooltip: 'Sposta o togli',
                  onSelected: (a) => a == 'togli'
                      ? setState(() {
                          _righe.removeAt(i);
                          _modificato = true;
                        })
                      : _sposta(i, a == 'su' ? -1 : 1),
                  itemBuilder: (_) => [
                    if (i > 0) const PopupMenuItem(value: 'su', child: Text('Sposta su')),
                    if (i < _righe.length - 1) const PopupMenuItem(value: 'giu', child: Text('Sposta giù')),
                    const PopupMenuItem(value: 'togli', child: Text('Togli dal documento')),
                  ],
                ),
        ),
      );
}
