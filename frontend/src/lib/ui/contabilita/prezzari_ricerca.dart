import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'prezzari_comune.dart';

/// Ricerca delle voci per codice o parole, con capitolo e unità di misura. Con [scegli] un tocco restituisce la voce (analisi di un
/// nuovo prezzo), altrimenti apre la scheda.
class RicercaVoci extends StatefulWidget {
  const RicercaVoci({super.key, required this.stato, this.scegli});

  final StatoPrezzari stato;
  final ValueChanged<Dati>? scegli;

  @override
  State<RicercaVoci> createState() => _RicercaVociState();
}

class _RicercaVociState extends State<RicercaVoci> {
  final _testo = TextEditingController();
  Timer? _attesa;
  String? _prezzario, _capitolo, _um;
  List<Dati> _capitoli = const [], _unita = const [], _voci = const [];
  int? _totale;
  bool _lavoro = false, _perPrezzo = false;
  Object? _errore;
  int _giro = 0;

  @override
  void initState() {
    super.initState();
    widget.stato.addListener(_segui);
    _prezzario = widget.stato.cercaIn;
    widget.stato.cercaIn = null;
    _dopo();
  }

  /// Senza una scelta: il prezzario più recente (l'elenco arriva dopo la pagina).
  void _segui() {
    final chiesto = widget.stato.cercaIn;
    if (chiesto != null && widget.scegli == null) {
      widget.stato.cercaIn = null;
      _cambiaPrezzario(chiesto);
    } else if (_totale == null && !_lavoro && (widget.stato.prezzari?.isNotEmpty ?? false)) {
      _dopo();
    }
  }

  void _dopo() {
    if (widget.stato.prezzari?.isEmpty ?? true) return;
    _prezzario ??= '${widget.stato.prezzari!.first['id']}';
    _cambiaPrezzario(_prezzario);
  }

  @override
  void dispose() {
    widget.stato.removeListener(_segui);
    _attesa?.cancel();
    _testo.dispose();
    super.dispose();
  }

  Future<void> _cambiaPrezzario(String? id) async {
    _prezzario = id;
    _capitolo = _um = null;
    _capitoli = _unita = const [];
    unawaited(_cerca());
    if (id == null) return;
    try {
      final r = await widget.stato.api.get('$basePrezzari/$id/capitoli') as Dati;
      if (mounted && id == _prezzario) {
        setState(() {
          _capitoli = (r['capitoli'] as List).cast<Dati>();
          _unita = (r['um'] as List).cast<Dati>();
        });
      }
    } catch (_) {/* i filtri restano vuoti: la ricerca funziona lo stesso */}
  }

  Map<String, String> get _query => {
        'q': _testo.text, 'prezzario': ?_prezzario, 'capitolo': ?_capitolo, 'um': ?_um, if (_perPrezzo) 'ordina': 'prezzo', //
      };

  Future<void> _cerca({bool altre = false}) async {
    final giro = ++_giro;
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.stato.api.get('$basePrezzari/voci', query: {
        ..._query, //
        'n': '50', if (altre) 'da': '${_voci.length}', //
      }) as Dati;
      if (!mounted || giro != _giro) return;
      final nuove = (r['voci'] as List).cast<Dati>();
      setState(() {
        _voci = altre ? [..._voci, ...nuove] : nuove;
        _totale = r['totale'] as int;
        _lavoro = false;
      });
    } catch (e) {
      if (mounted && giro == _giro) {
        setState(() {
          _errore = e;
          _lavoro = false;
        });
      }
    }
  }

  void _scrive(String _) {
    _attesa?.cancel();
    _attesa = Timer(const Duration(milliseconds: 400), _cerca);
  }

  Future<void> _apri(int id) async {
    if (await showDialog<bool>(context: context, builder: (_) => FinestraVoce(stato: widget.stato, id: id)) == true && mounted) await _cerca();
  }

  Widget _filtro(String etichetta, String? valore, List<(String, String)> voci, ValueChanged<String?> cambia, double larghezza) => ConstrainedBox(
        constraints: BoxConstraints(maxWidth: larghezza),
        child: DropdownButtonFormField<String?>(
          key: ValueKey('$etichetta-$_prezzario-${voci.length}-$valore'),
          initialValue: valore,
          isExpanded: true,
          decoration: InputDecoration(labelText: etichetta, isDense: true, border: const OutlineInputBorder()),
          items: [
            const DropdownMenuItem(child: Text('Tutti')),
            for (final (v, t) in voci) DropdownMenuItem(value: v, child: Text(t, overflow: TextOverflow.ellipsis)),
          ],
          onChanged: cambia,
        ),
      );

  @override
  Widget build(BuildContext context) {
    final vuoti = widget.stato.prezzari?.isEmpty ?? false;
    if (vuoti) return const Center(child: Padding(padding: EdgeInsets.all(24), child: Text('Importa un prezzario in «Elenco» per cercare le voci.')));
    final scelto = widget.stato.conId(_prezzario);
    return ListView.builder(
      padding: const EdgeInsets.all(16),
      itemCount: _voci.length + 2,
      itemBuilder: (context, i) {
        if (i == 0) {
          return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Wrap(spacing: 12, runSpacing: 12, children: [
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 460),
                child: TextField(
                  key: const ValueKey('cerca-voci'),
                  controller: _testo,
                  onChanged: _scrive,
                  onSubmitted: (_) => _cerca(),
                  decoration: InputDecoration(
                    labelText: 'Codice o parole',
                    hintText: 'es. tubazione rame, A01.001',
                    isDense: true,
                    border: const OutlineInputBorder(),
                    prefixIcon: const Icon(Icons.search),
                    suffixIcon: IconButton(
                        icon: const Icon(Icons.clear),
                        tooltip: 'Svuota',
                        onPressed: () {
                          _testo.clear();
                          _cerca();
                        }),
                  ),
                ),
              ),
              SceltaPrezzario(stato: widget.stato, valore: _prezzario, tutti: 'Tutti i prezzari', cambia: _cambiaPrezzario),
              if (_capitoli.isNotEmpty)
                _filtro('Capitolo', _capitolo, [for (final c in _capitoli) ('${c['percorso']}', '${'    ' * (c['livello'] as int)}${c['nome']} (${c['voci']})')], (v) {
                  _capitolo = v;
                  _cerca();
                }, 420),
              if (_unita.length > 1)
                _filtro('Unità di misura', _um, [for (final u in _unita) ('${u['um']}', '${u['um']} (${u['voci']})')], (v) {
                  _um = v;
                  _cerca();
                }, 200),
              FilterChip(
                  label: const Text('Ordina per prezzo'),
                  selected: _perPrezzo,
                  onSelected: (v) {
                    _perPrezzo = v;
                    _cerca();
                  }),
            ]),
            const SizedBox(height: 8),
            AvvisoValidita(scelto),
            const SizedBox(height: 4),
            if (_lavoro) const LinearProgressIndicator() else const SizedBox(height: 4),
            if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if (_totale != null)
              Row(children: [
                Expanded(
                    child: Text(_totale == 0 ? 'Nessuna voce: prova con meno parole o in tutti i prezzari' : '$_totale voci', style: Theme.of(context).textTheme.bodySmall)),
                ScaricaTabella.mappe(
                  titolo: 'Voci trovate',
                  elenco: _voci,
                  totale: _totale,
                  tutte: () => ScaricaTabella.tutteLePagine(_totale!,
                      (lette) async => (await widget.stato.api.get('$basePrezzari/voci', query: {..._query, 'n': '100', 'da': '$lette'}) as Map)['voci'] as List),
                  colonne: colonneVoci,
                ),
              ]),
          ]);
        }
        if (i == _voci.length + 1) {
          return _voci.length < (_totale ?? 0)
              ? Padding(padding: const EdgeInsets.all(12), child: Center(child: OutlinedButton(onPressed: _lavoro ? null : () => _cerca(altre: true), child: const Text('Mostra altre'))))
              : const SizedBox(height: 24);
        }
        final v = _voci[i - 1];
        return RigaVoce(
          voce: v,
          conPrezzario: _prezzario == null,
          scelta: widget.scegli == null ? widget.stato.scelte.containsKey(v['id']) : null,
          scambia: () => widget.stato.scambia(v),
          apri: () => widget.scegli == null ? _apri(v['id'] as int) : widget.scegli!(v),
        );
      },
    );
  }
}

/// Una voce: codice, testo (la parte che la distingue in evidenza), prezzo e incidenza.
class RigaVoce extends StatelessWidget {
  const RigaVoce({super.key, required this.voce, required this.apri, required this.scambia, this.scelta, this.conPrezzario = false});

  final Dati voce;
  final VoidCallback apri, scambia;
  final bool? scelta;
  final bool conPrezzario;

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    final intero = '${voce['descrizione']}', breve = voce['descrizione_ridotta'] as String?;
    final propria = breve != null && intero.endsWith('\n$breve');
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 3),
      child: InkWell(
        onTap: apri,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 6),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (scelta != null) Checkbox(key: ValueKey('scegli-${voce['id']}'), value: scelta, onChanged: (_) => scambia()),
            const SizedBox(width: 4),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Wrap(spacing: 12, children: [
                  Text('${voce['codice']}', style: testi.titleSmall),
                  Text('${prezzo(voce['prezzo'])} €/${voce['um'] ?? '–'}', style: testi.titleSmall?.copyWith(color: Theme.of(context).colorScheme.primary)),
                  if (voce['manodopera'] != null) Text('manodopera ${numero(voce['manodopera'])}%', style: testi.bodySmall),
                ]),
                Text(propria ? intero.substring(0, intero.length - breve.length - 1) : intero, maxLines: 2, overflow: TextOverflow.ellipsis),
                if (propria) Text(breve, maxLines: 2, overflow: TextOverflow.ellipsis, style: const TextStyle(fontWeight: FontWeight.w600)),
                Text([if (conPrezzario) '${voce['prezzario']}', if (voce['capitolo'] != null) '${voce['capitolo']}'].join(' · '),
                    maxLines: 1, overflow: TextOverflow.ellipsis, style: testi.bodySmall),
              ]),
            ),
          ]),
        ),
      ),
    );
  }
}

/// Testo della voce per gli appunti, con le colonne separate da tabulazioni: in un foglio di calcolo finisce in celle distinte.
String testoAppunti(Dati v) =>
    [v['codice'], '${v['descrizione']}'.replaceAll(RegExp(r'\s+'), ' '), v['um'] ?? '', prezzo(v['prezzo']), if (v['manodopera'] != null) '${numero(v['manodopera'])}%'].join('\t');

/// Scheda della voce: testo intero, incidenze, la stessa voce negli altri prezzari. Restituisce true se è stata modificata.
class FinestraVoce extends StatefulWidget {
  const FinestraVoce({super.key, required this.stato, required this.id, this.scelte = true});

  final StatoPrezzari stato;
  final int id;

  /// Con il pulsante delle voci scelte da esportare (non nell'albero di Procedimento → Prezzari, dove non si esporta).
  final bool scelte;

  @override
  State<FinestraVoce> createState() => _FinestraVoceState();
}

class _FinestraVoceState extends State<FinestraVoce> {
  late int _id = widget.id;
  Dati? _voce;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    _carica(widget.id);
  }

  Future<void> _carica(int id) async {
    _id = id;
    setState(() {
      _voce = null;
      _errore = null;
    });
    try {
      final r = await widget.stato.api.get('$basePrezzari/voci/$id') as Dati;
      if (mounted && id == _id) setState(() => _voce = r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _modifica() async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => ModificaVoce(stato: widget.stato, prezzarioId: '${_voce!['prezzario']['id']}', voce: _voce));
    if (fatto == true && mounted) Navigator.pop(context, true);
  }

  Future<void> _elimina() async {
    if (!await conferma(context, 'Togli la voce', 'Togliere «${_voce!['codice']}» da questo elenco?')) return;
    try {
      await widget.stato.api.delete('$basePrezzari/voci/$_id');
      widget.stato.scelte.remove(_id);
      await widget.stato.carica();
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final v = _voce;
    final testi = Theme.of(context).textTheme;
    final altri = ((v?['altri'] as List?) ?? const []).cast<Dati>();
    final modificabile = widget.scelte && v != null && v['prezzario']['modificabile'] == true;
    return FinestraLarga(
      titolo: v == null ? 'Voce' : '${v['codice']}',
      larghezza: 760,
      azioni: [
        if (modificabile) ...[
          AzioneModifica(child: TextButton(onPressed: _elimina, child: const Text('Togli'))),
          if (v['analisi'] == null) AzioneModifica(child: TextButton(onPressed: _modifica, child: const Text('Modifica'))),
        ],
        if (v != null) ...[
          TextButton.icon(
              icon: const Icon(Icons.copy_outlined),
              label: const Text('Copia'),
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: testoAppunti(v)));
                if (context.mounted) mostraMessaggio(context, 'Voce copiata: codice, descrizione, unità di misura e prezzo');
              }),
          if (widget.scelte) ListenableBuilder(
            listenable: widget.stato,
            builder: (_, _) => FilledButton.tonal(
                onPressed: () => widget.stato.scambia({...v, 'prezzario': v['prezzario']['nome']}),
                child: Text(widget.stato.scelte.containsKey(_id) ? 'Togli dalle scelte' : 'Aggiungi alle scelte')),
          ),
        ],
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
      ],
      child: _errore != null
          ? Text('$_errore')
          : v == null
              ? const LinearProgressIndicator()
              : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  Text('${prezzo(v['prezzo'])} €/${v['um'] ?? '–'}', style: testi.headlineSmall),
                  Text('${v['prezzario']['nome']}', style: testi.bodyMedium),
                  AvvisoValidita(v['prezzario'] as Dati),
                  if (v['capitolo'] != null) Text('${v['capitolo']}', style: testi.bodySmall),
                  const SizedBox(height: 12),
                  SelectableText('${v['descrizione']}'),
                  const SizedBox(height: 12),
                  Wrap(spacing: 8, runSpacing: 8, children: [
                    for (final (k, t) in const [('manodopera', 'Manodopera'), ('sicurezza', 'Sicurezza'), ('materiali', 'Materiali'), ('attrezzature', 'Noli e attrezzature')])
                      if (v[k] != null) Chip(label: Text('$t ${numero(v[k])}%')),
                    for (final a in ((v['altri_prezzi'] as Map?) ?? const {}).entries) Chip(label: Text('${a.key}: ${prezzo(a.value)} €')),
                  ]),
                  if (v['manodopera'] == null) Text('Incidenza della manodopera non indicata nel file.', style: testi.bodySmall),
                  const Divider(height: 24),
                  Text('Negli altri prezzari', style: testi.titleSmall),
                  if (altri.isEmpty) const Text('Nessun altro prezzario ha una voce con questo codice.'),
                  for (final a in altri)
                    ListTile(
                      dense: true,
                      contentPadding: EdgeInsets.zero,
                      onTap: () => _carica(a['id'] as int),
                      title: Text('${a['prezzario']}${a['anno'] == null ? '' : ' (${a['anno']})'}: ${prezzo(a['prezzo'])} €/${a['um'] ?? '–'}'),
                      subtitle: Text([
                        if (a['variazione'] != null) 'qui ${variazione(a['variazione'])} rispetto a quel prezzo',
                        if (a['um_diversa'] == true) 'unità di misura diversa',
                        if (a['descrizione_diversa'] == true) 'descrizione diversa',
                        '${a['codice']}',
                      ].join(' · ')),
                    ),
                ]),
    );
  }
}

/// Voce scritta a mano in un elenco del contratto o di nuovi prezzi.
class ModificaVoce extends StatefulWidget {
  const ModificaVoce({super.key, required this.stato, required this.prezzarioId, this.voce});

  final StatoPrezzari stato;
  final String prezzarioId;
  final Dati? voce;

  @override
  State<ModificaVoce> createState() => _ModificaVoceState();
}

class _ModificaVoceState extends State<ModificaVoce> {
  late final _c = {
    for (final k in const ['codice', 'um', 'capitolo', 'descrizione']) k: TextEditingController(text: '${widget.voce?[k] ?? ''}'),
    'prezzo': TextEditingController(text: widget.voce?['prezzo'] == null ? '' : prezzo(widget.voce!['prezzo'])),
    for (final k in const ['manodopera', 'sicurezza']) k: TextEditingController(text: numero(widget.voce?[k])),
  };
  String? _errore;
  bool _lavoro = false;

  Future<void> _salva() async {
    final id = widget.voce?['id'];
    final dati = {
      for (final k in const ['codice', 'um', 'capitolo', 'descrizione']) k: _c[k]!.text.trim(),
      for (final k in const ['prezzo', 'manodopera', 'sicurezza']) k: numeroApiONull(_c[k]!.text),
    };
    final api = widget.stato.api;
    if (await salvaDallaFinestra(context, () => id == null ? api.post('$basePrezzari/${widget.prezzarioId}/voci', dati) : api.put('$basePrezzari/voci/$id', dati),
            (e, l) => setState(() {
              _errore = e;
              _lavoro = l;
            })) &&
        mounted) {
      Navigator.pop(context, true);
    }
  }

  @override
  Widget build(BuildContext context) => LiberaAllaFine(
        _c.values.toList(),
        child: FinestraLarga(
          titolo: widget.voce == null ? 'Nuova voce' : 'Modifica la voce',
          larghezza: 640,
          azioni: [
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
            FilledButton(onPressed: _lavoro ? null : _salva, child: const Text('Salva')),
          ],
          child: Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Wrap(spacing: 12, runSpacing: 12, children: [
              Casella(_c['codice']!, 'Codice', larghezza: 220),
              Casella(_c['um']!, 'Unità di misura', larghezza: 170),
              Casella(_c['prezzo']!, 'Prezzo (euro)', larghezza: 160),
              Casella(_c['descrizione']!, 'Descrizione', larghezza: 600, righe: 8),
              Casella(_c['manodopera']!, 'Manodopera %', larghezza: 160),
              Casella(_c['sicurezza']!, 'Sicurezza %', larghezza: 160),
              Casella(_c['capitolo']!, 'Capitolo', larghezza: 400),
              if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ]),
          ),
        ),
      );
}
