import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

const baseDisciplinari = '$baseContabilita/disciplinari';
const baseParagrafi = '$baseDisciplinari/paragrafi';
const _origini = {'scritto': 'scritto in AURA', 'word': 'da Word', 'modello': 'proposto dal modello', 'esempio': 'esempio di AURA'};

String statoTesto(Dati p) => p['stato'] == 'approvato'
    ? 'approvato da ${p['approvato_da']} il ${giorno(p['approvato_il'])}'
    : p['versione_approvata'] != null
        ? 'approvato, con modifiche in bozza'
        : 'in bozza';

/// L'archivio dei testi dell'ufficio: valgono per tutti i disciplinari dell'ente.
class ArchivioTesti extends StatefulWidget {
  const ArchivioTesti({super.key, required this.api, this.scegli = scegliFile});

  final ApiClient api;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  State<ArchivioTesti> createState() => _ArchivioTestiState();
}

class _ArchivioTestiState extends State<ArchivioTesti> {
  final _cerca = TextEditingController();
  List<Dati>? _testi;
  Object? _errore;
  bool _modello = false, _lavoro = false;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Future<void> _leggi() async {
    try {
      final r = await widget.api.get(baseParagrafi) as Dati;
      if (!mounted) return;
      setState(() {
        _testi = elencoDi(r['paragrafi']);
        _modello = r['modello'] == true;
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  /// Fa una chiamata all'API e rilegge l'elenco; true se è riuscita.
  Future<Object?> _fai(Future<Object?> Function() chiamata) async {
    setState(() => _lavoro = true);
    Object? r;
    try {
      r = await chiamata();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (!mounted) return null;
    setState(() => _lavoro = false);
    await _leggi();
    return r;
  }

  Future<void> _apri(Dati? p) async {
    Dati? intero = p;
    if (p != null) {
      try {
        intero = await widget.api.get('$baseParagrafi/${p['id']}') as Dati;
      } catch (e) {
        if (mounted) mostraErrore(context, e);
        return;
      }
    }
    if (!mounted) return;
    await showDialog<void>(context: context, builder: (_) => FinestraParagrafo(api: widget.api, paragrafo: intero));
    if (mounted) await _leggi();
  }

  Future<void> _word() async {
    final f = await widget.scegli(['docx', 'doc', 'odt']);
    if (f == null || !mounted) return;
    Future<Object?> manda(Map<String, String> campi) => widget.api.postMultipart('$baseParagrafi/importa', campi: campi, campoFile: 'file', bytes: f.bytes, nomeFile: f.name);
    final r = await _fai(() => manda(const {})) as Dati?;
    if (r == null || !mounted) return;
    final scelti = await showDialog<List<int>>(context: context, builder: (_) => _SceltaSezioni(sezioni: elencoDi(r['sezioni'])));
    if (scelti == null || scelti.isEmpty || !mounted) return;
    final fatto = await _fai(() => manda({'conferma': '1', 'scelti': jsonEncode(scelti)})) as Dati?;
    if (fatto != null && mounted) mostraMessaggio(context, 'Aggiunti ${fatto['importati']} testi in bozza: leggili e approvali');
  }

  Future<void> _proponi() async {
    final t = TextEditingController();
    final lavorazione = await showDialog<String>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [t],
        child: AlertDialog(
          title: const Text('Bozza dal modello interno'),
          content: SizedBox(
            width: 460,
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              const Text('Il modello scrive una bozza senza norme né numeri. Resta in bozza: entra nei documenti solo dopo che l\'hai letta, corretta e approvata.'),
              const SizedBox(height: 12),
              TextField(key: const ValueKey('testo-lavorazione'), controller: t, maxLines: 4, decoration: const InputDecoration(labelText: 'Lavorazione', hintText: 'Per esempio: pavimento in gomma per ambulatori')),
            ]),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, t.text.trim()), child: const Text('Scrivi la bozza')),
          ],
        ),
      ),
    );
    if (lavorazione == null || !mounted) return;
    if (lavorazione.length < 3) return mostraMessaggio(context, 'Scrivi la lavorazione, almeno in poche parole');
    final p = await _fai(() => widget.api.post('$baseParagrafi/proponi', {'lavorazione': lavorazione})) as Dati?;
    if (p != null && mounted) await _apri(p);
  }

  Future<void> _elimina(Dati p) async {
    if (!await conferma(context, 'Elimina il testo', 'Togliere «${p['titolo']}» dall\'archivio? I disciplinari che lo usano lo segnaleranno.') || !mounted) return;
    await _fai(() async {
      await widget.api.delete('$baseParagrafi/${p['id']}');
      return null;
    });
  }

  @override
  Widget build(BuildContext context) {
    final parole = _cerca.text.toLowerCase().split(' ').where((x) => x.isNotEmpty);
    final testi = [
      for (final p in _testi ?? const <Dati>[])
        if (parole.every((w) => [p['titolo'], ...p['capitoli'] as List, ...p['codici'] as List, ...p['parole'] as List].join(' ').toLowerCase().contains(w))) p,
    ];
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      const Text('I testi dell\'ufficio, usati da tutti i disciplinari. Un testo nuovo o cambiato è in bozza: entra nei documenti dopo che qualcuno lo approva.'),
      const SizedBox(height: 12),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(child: FilledButton.icon(key: const ValueKey('testo-nuovo'), onPressed: _lavoro ? null : () => _apri(null), icon: const Icon(Icons.add), label: const Text('Nuovo testo'))),
        AzioneModifica(child: OutlinedButton.icon(key: const ValueKey('testo-word'), onPressed: _lavoro ? null : _word, icon: const Icon(Icons.upload_file_outlined), label: const Text('Importa da Word'))),
        if (_modello)
          AzioneModifica(child: OutlinedButton.icon(key: const ValueKey('testo-modello'), onPressed: _lavoro ? null : _proponi, icon: const Icon(Icons.auto_awesome_outlined), label: const Text('Proponi una bozza'))),
        ScaricaTabella.mappe(titolo: 'Testi del disciplinare', elenco: testi, colonne: {
          'Titolo': 'titolo', 'Stato': (p) => statoTesto(p.cast<String, dynamic>()), 'Capitoli': (p) => (p['capitoli'] as List).join('; '), 'Codici': (p) => (p['codici'] as List).join('; '),
          'Parole': (p) => (p['parole'] as List).join('; '), 'Norme': (p) => (p['norme'] as List).join('; '), 'Origine': (p) => _origini[p['origine']], 'Note': 'note',
        }),
        SizedBox(
          width: 240,
          child: TextField(controller: _cerca, onChanged: (_) => setState(() {}), decoration: const InputDecoration(labelText: 'Cerca', prefixIcon: Icon(Icons.search), isDense: true)),
        ),
      ]),
      if (_lavoro || (_testi == null && _errore == null)) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
      if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      const SizedBox(height: 8),
      if (_testi?.isEmpty ?? false) ...[
        const Text('L\'archivio è vuoto. Scrivi un testo, importa un capitolato dell\'ufficio da Word o parti da quattro testi di esempio.'),
        AzioneModifica(
          child: TextButton(
              key: const ValueKey('testi-esempio'), onPressed: _lavoro ? null : () => _fai(() => widget.api.post('$baseParagrafi/esempi')), child: const Text('Aggiungi i testi di esempio')),
        ),
      ],
      for (final p in testi)
        Card(
          child: ListTile(
            leading: Icon(p['stato'] == 'approvato' ? Icons.verified_outlined : Icons.edit_note_outlined, color: p['stato'] == 'approvato' ? Colors.green.shade700 : null),
            title: Text('${p['titolo']}'),
            subtitle: Text([
              statoTesto(p),
              '${_origini[p['origine']]}',
              if ((p['codici'] as List).isNotEmpty) 'codici ${(p['codici'] as List).join(', ')}',
              if ((p['capitoli'] as List).isNotEmpty) 'capitoli ${(p['capitoli'] as List).join(', ')}',
              if ((p['parole'] as List).isNotEmpty) 'parole ${(p['parole'] as List).join(', ')}',
            ].join(' · ')),
            onTap: () => _apri(p),
            trailing: AzioneModifica(child: IconButton(icon: const Icon(Icons.delete_outline), tooltip: 'Elimina', onPressed: _lavoro ? null : () => _elimina(p))),
          ),
        ),
    ]);
  }
}

/// Le sezioni di un Word, da spuntare: quelle con un testo e non ancora nell'archivio sono già scelte.
class _SceltaSezioni extends StatefulWidget {
  const _SceltaSezioni({required this.sezioni});

  final List<Dati> sezioni;

  @override
  State<_SceltaSezioni> createState() => _SceltaSezioniState();
}

class _SceltaSezioniState extends State<_SceltaSezioni> {
  late final Set<int> _scelti = {for (final s in widget.sezioni) if ('${s['testo']}'.isNotEmpty && s['presente'] != true) s['posizione'] as int};

  @override
  Widget build(BuildContext context) => FinestraLavori(
        titolo: 'Testi trovati nel documento',
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          const Text('Un testo per ogni titolo. Entrano in bozza.'),
          for (final s in widget.sezioni)
            CheckboxListTile(
              contentPadding: EdgeInsets.only(left: 16.0 * ((s['livello'] as int) - 1).clamp(0, 4)),
              controlAffinity: ListTileControlAffinity.leading,
              value: _scelti.contains(s['posizione']),
              onChanged: (v) => setState(() => v == true ? _scelti.add(s['posizione'] as int) : _scelti.remove(s['posizione'])),
              title: Text('${s['titolo']}'),
              subtitle: Text(['${s['testo']}'.isEmpty ? 'solo il titolo' : '${s['testo']}'.replaceAll('\n', ' '), if (s['presente'] == true) 'C\'è già un testo con questo titolo'].join(' – '), maxLines: 2, overflow: TextOverflow.ellipsis),
            ),
        ]),
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(key: const ValueKey('sezioni-ok'), onPressed: _scelti.isEmpty ? null : () => Navigator.pop(context, _scelti.toList()..sort()), child: Text('Importa ${_scelti.length}')),
        ],
      );
}

/// Un testo: contenuto, norme, a quali voci si applica, approvazione e versioni. [paragrafo] null: testo nuovo.
class FinestraParagrafo extends StatefulWidget {
  const FinestraParagrafo({super.key, required this.api, this.paragrafo, this.codici = const [], this.titolo});

  final ApiClient api;
  final Dati? paragrafo;

  /// Per un testo nuovo scritto da una voce senza testo.
  final List<String> codici;
  final String? titolo;

  @override
  State<FinestraParagrafo> createState() => _FinestraParagrafoState();
}

class _FinestraParagrafoState extends State<FinestraParagrafo> {
  static const _elenchi = {
    'norme': ('Norme citate', 'Una per riga'), 'codici': ('Codici del prezzario', 'Uno per riga, anche solo l\'inizio'), //
    'capitoli': ('Capitoli del prezzario', 'Uno per riga, con il loro nome'), 'parole': ('Parole della voce', 'Una per riga: «intonaco», «parete divisoria»'), //
  };
  late Dati? _p = widget.paragrafo;
  late final _titolo = TextEditingController(text: '${_p?['titolo'] ?? widget.titolo ?? ''}'), _testo = TextEditingController(text: '${_p?['testo'] ?? ''}');
  late final _ordine = TextEditingController(text: '${_p?['ordine'] ?? 0}');
  late final Map<String, TextEditingController> _righe = {
    for (final k in _elenchi.keys) k: TextEditingController(text: k == 'codici' && _p == null ? widget.codici.join('\n') : ((_p?[k] as List?) ?? const []).join('\n')),
  };
  late bool _modificato = _p == null;
  bool _anteprima = false, _lavoro = false;

  @override
  void dispose() {
    for (final c in [_titolo, _testo, _ordine, ..._righe.values]) {
      c.dispose();
    }
    super.dispose();
  }

  void _cambia([String? _]) => setState(() => _modificato = true);

  /// Mette [prima] e [dopo] attorno al testo scelto, o [prima] all'inizio delle righe scelte.
  void _segno(String prima, {String dopo = '', bool righe = false}) {
    final v = _testo.value, s = v.selection.isValid ? v.selection : TextSelection.collapsed(offset: v.text.length);
    if (righe) {
      final inizio = s.start == 0 ? 0 : v.text.lastIndexOf('\n', s.start - 1) + 1;
      final nuovo = v.text.substring(inizio, s.end).split('\n').map((r) => '$prima$r').join('\n');
      _testo.value = TextEditingValue(text: v.text.replaceRange(inizio, s.end, nuovo), selection: TextSelection.collapsed(offset: inizio + nuovo.length));
    } else {
      final dentro = s.textInside(v.text);
      _testo.value = TextEditingValue(text: v.text.replaceRange(s.start, s.end, '$prima$dentro$dopo'), selection: TextSelection.collapsed(offset: s.start + prima.length + dentro.length));
    }
    _cambia();
  }

  Future<Dati?> _chiama(Future<Object?> Function() f) async {
    setState(() => _lavoro = true);
    try {
      return await f() as Dati?;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return null;
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<bool> _salva() async {
    final corpo = {
      'titolo': _titolo.text.trim(), 'testo': _testo.text, 'ordine': int.tryParse(_ordine.text.trim()) ?? 0, 'note': _p?['note'], //
      for (final e in _righe.entries) e.key: [for (final r in e.value.text.split('\n')) if (r.trim().isNotEmpty) r.trim()],
    };
    final r = await _chiama(() => _p == null ? widget.api.post(baseParagrafi, corpo) : widget.api.put('$baseParagrafi/${_p!['id']}', {...corpo, 'versione': _p!['versione']}));
    if (r == null || !mounted) return false;
    await _rileggi('${r['id']}');
    return true;
  }

  Future<void> _rileggi(String id) async {
    final r = await _chiama(() => widget.api.get('$baseParagrafi/$id'));
    if (r == null || !mounted) return;
    setState(() {
      _p = r;
      _righe['norme']!.text = (r['norme'] as List).join('\n');
      _modificato = false;
    });
  }

  Future<void> _approva(bool si) async {
    if (si && !await conferma(context, 'Approva il testo', 'Approvi la versione ${_p!['versione']} di «${_p!['titolo']}»? Da adesso entra nei disciplinari, con il tuo nome e la data nell\'archivio.')) return;
    if (!mounted) return;
    final r = await _chiama(() => widget.api.post('$baseParagrafi/${_p!['id']}/${si ? 'approva' : 'ritira'}', {'versione': _p!['versione']}));
    if (r != null && mounted) await _rileggi('${r['id']}');
  }

  Future<void> _chiudi() async {
    if (_modificato && (_titolo.text.trim().isNotEmpty || _testo.text.trim().isNotEmpty) && !await conferma(context, 'Modifiche non salvate', 'Chiudere senza salvare il testo?')) return;
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final sola = soloConsultazione(context);
    final colori = Theme.of(context).colorScheme;
    final p = _p;
    final versioni = elencoDi(p?['versioni']);
    return PopScope(
      canPop: !_modificato,
      onPopInvokedWithResult: (fatto, _) => fatto ? null : _chiudi(),
      child: FinestraLavori(
        titolo: p == null ? 'Nuovo testo' : '${p['titolo']}',
        larghezza: 1000,
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          if (_lavoro) const LinearProgressIndicator(),
          if (p != null)
            Text('Versione ${p['versione']}: ${statoTesto(p)}${_modificato ? ', modifiche da salvare' : ''}', key: const ValueKey('testo-stato'),
                style: TextStyle(color: p['stato'] == 'approvato' ? Colors.green.shade700 : colori.error)),
          if ('${p?['note'] ?? ''}'.isNotEmpty) Text('${p!['note']}', style: Theme.of(context).textTheme.bodySmall),
          const SizedBox(height: 12),
          TextField(key: const ValueKey('testo-titolo'), controller: _titolo, readOnly: sola, onChanged: _cambia, decoration: const InputDecoration(labelText: 'Titolo')),
          const SizedBox(height: 12),
          Wrap(spacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
            if (!sola && !_anteprima) ...[
              IconButton(tooltip: 'Grassetto', icon: const Icon(Icons.format_bold), onPressed: () => _segno('**', dopo: '**')),
              IconButton(tooltip: 'Corsivo', icon: const Icon(Icons.format_italic), onPressed: () => _segno('*', dopo: '*')),
              IconButton(tooltip: 'Elenco', icon: const Icon(Icons.format_list_bulleted), onPressed: () => _segno('- ', righe: true)),
              IconButton(tooltip: 'Elenco numerato', icon: const Icon(Icons.format_list_numbered), onPressed: () => _segno('1. ', righe: true)),
              IconButton(tooltip: 'Sottotitolo', icon: const Icon(Icons.title), onPressed: () => _segno('### ', righe: true)),
            ],
            FilterChip(label: const Text('Anteprima'), selected: _anteprima, onSelected: (v) => setState(() => _anteprima = v)),
          ]),
          const SizedBox(height: 8),
          if (_anteprima)
            MarkdownBody(data: _testo.text.isEmpty ? '*Nessun testo*' : _testo.text)
          else
            TextField(
              key: const ValueKey('testo-testo'), controller: _testo, readOnly: sola, onChanged: _cambia, minLines: 10, maxLines: 24, //
              decoration: const InputDecoration(labelText: 'Testo', alignLabelWithHint: true, border: OutlineInputBorder(), helperText: 'Una riga vuota separa i capoversi'),
            ),
          const SizedBox(height: 16),
          Text('A quali voci si applica', style: Theme.of(context).textTheme.titleMedium),
          const Text('Basta uno dei tre: il codice, il capitolo o le parole (tutte quelle di una riga devono essere nella voce).'),
          const SizedBox(height: 8),
          Wrap(spacing: 12, runSpacing: 12, children: [
            for (final k in const ['codici', 'capitoli', 'parole', 'norme'])
              SizedBox(
                width: 300,
                child: TextField(
                  key: ValueKey('testo-$k'), controller: _righe[k], readOnly: sola, onChanged: _cambia, minLines: 2, maxLines: 6, //
                  decoration: InputDecoration(labelText: _elenchi[k]!.$1, helperText: _elenchi[k]!.$2, helperMaxLines: 2, isDense: true, border: const OutlineInputBorder()),
                ),
              ),
            SizedBox(width: 120, child: TextField(controller: _ordine, readOnly: sola, onChanged: _cambia, decoration: const InputDecoration(labelText: 'Ordine', isDense: true))),
          ]),
          if (!_modificato && elencoDi(p?['stato_norme']).isNotEmpty) ...[const SizedBox(height: 12), ElencoNorme(elencoDi(p!['stato_norme']))],
          if (versioni.isNotEmpty)
            ExpansionTile(
              title: Text('Versioni (${versioni.length})'),
              tilePadding: EdgeInsets.zero,
              children: [
                for (final v in versioni)
                  ExpansionTile(
                    title: Text('Versione ${v['versione']}, salvata da ${v['salvato_da']} il ${giorno(v['salvato_il'])}'),
                    subtitle: v['approvato_da'] == null ? null : Text('Approvata da ${v['approvato_da']} il ${giorno(v['approvato_il'])}'),
                    children: [Align(alignment: Alignment.centerLeft, child: SelectableText('${v['titolo']}\n\n${v['testo']}'))],
                  ),
              ],
            ),
        ]),
        azioni: [
          if (!sola) ...[
            if (p?['versione_approvata'] != null && !_modificato) TextButton(onPressed: _lavoro ? null : () => _approva(false), child: const Text('Ritira l\'approvazione')),
            if (p != null && p['stato'] != 'approvato')
              OutlinedButton(key: const ValueKey('testo-approva'), onPressed: _modificato || _lavoro ? null : () => _approva(true), child: const Text('Approva')),
            FilledButton(key: const ValueKey('testo-salva'), onPressed: _lavoro || !_modificato || _titolo.text.trim().isEmpty ? null : _salva, child: const Text('Salva')),
          ],
        ],
      ),
    );
  }
}

/// Le norme citate con ciò che ne sa la libreria normativa.
class ElencoNorme extends StatelessWidget {
  const ElencoNorme(this.norme, {super.key});

  final List<Dati> norme;

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Norme citate', style: Theme.of(context).textTheme.titleSmall),
      for (final n in norme)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(switch (n['stato']) { 'in_vigore' => Icons.check_circle_outlined, 'non_in_vigore' => Icons.error_outline, _ => Icons.help_outline },
                size: 18, color: switch (n['stato']) { 'in_vigore' => Colors.green.shade700, 'non_in_vigore' => colori.error, _ => colori.outline }),
            const SizedBox(width: 8),
            Expanded(child: Text('${n['norma']}: ${n['messaggio']}')),
          ]),
        ),
    ]);
  }
}
