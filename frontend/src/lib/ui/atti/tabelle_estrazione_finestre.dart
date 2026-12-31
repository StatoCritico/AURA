import 'package:flutter/material.dart';

import '../comune/ricerca_documenti.dart';
import '../comuni.dart';
import '../energia/sottoschede.dart' show numeroItaliano;
import '../permessi.dart';
import 'documentali.dart';
import 'tabelle_estrazione.dart' show percorsoTabelle;

const tipiColonna = {'testo': 'Testo', 'importo': 'Importo', 'data': 'Data', 'si_no': 'Sì/No', 'scelta': 'Scelta'};

/// Il valore conservato («1234.50», «2026-05-04», «si») come si legge.
String testoValore(String tipo, Object? v) {
  if (v == null || '$v'.isEmpty) return '—';
  return switch (tipo) {
    'importo' => '${numeroItaliano(num.tryParse('$v'))} €',
    'data' => formatData(v),
    'si_no' => v == 'si' ? 'Sì' : 'No',
    _ => '$v',
  };
}

/// Titolo e domande di partenza; restituisce l'id della tabella creata.
class NuovaTabella extends StatefulWidget {
  const NuovaTabella({super.key});

  @override
  State<NuovaTabella> createState() => _NuovaTabellaState();
}

class _NuovaTabellaState extends State<NuovaTabella> {
  final _titolo = TextEditingController();
  late final Future<List<Mappa>> _modelli =
      apiDi(context).get('$percorsoTabelle/modelli').then((r) => elencoDi((r as Map)['modelli']));
  String? _modello = 'garanzie';
  String? _errore;
  bool _inCorso = false;

  @override
  void dispose() {
    _titolo.dispose();
    super.dispose();
  }

  Future<void> _crea() async {
    setState(() => _inCorso = true);
    try {
      final r = await apiDi(context).post(percorsoTabelle, {
        'titolo': _titolo.text.trim(),
        if (_modello != null) 'modello': _modello else 'colonne': [{'titolo': 'Oggetto', 'domanda': 'Di che cosa parla il documento?'}],
      }) as Map;
      if (mounted) Navigator.pop(context, '${r['id']}');
    } catch (e) {
      if (mounted) {
        setState(() {
          _errore = '$e';
          _inCorso = false;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) => FinestraAtti(
        titolo: 'Nuova tabella',
        larghezza: 480,
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _inCorso ? null : _crea, child: const Text('Crea')),
        ],
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          TextField(controller: _titolo, autofocus: true, decoration: const InputDecoration(labelText: 'Titolo')),
          const SizedBox(height: 12),
          FutureBuilder<List<Mappa>>(
            future: _modelli,
            builder: (context, s) => DropdownButtonFormField<String?>(
              initialValue: s.hasData ? _modello : null,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Domande di partenza', helperText: 'Si cambiano quando vuoi'),
              items: [
                for (final m in s.data ?? const <Mappa>[]) DropdownMenuItem(value: '${m['codice']}', child: Text('${m['titolo']}')),
                const DropdownMenuItem(child: Text('Le scrivo io')),
              ],
              onChanged: (v) => _modello = v,
            ),
          ),
          if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
        ]),
      );
}

/// I documenti di un contratto, da spuntare; restituisce gli id.
class ScegliDocumenti extends StatefulWidget {
  const ScegliDocumenti({super.key});

  @override
  State<ScegliDocumenti> createState() => _ScegliDocumentiState();
}

class _ScegliDocumentiState extends State<ScegliDocumenti> {
  late final Future<List<Mappa>> _contratti = RicercaDocumentiApi(apiDi(context)).contratti();
  String? _contratto;
  bool _applicativi = false;
  List<Mappa>? _documenti;
  final _scelti = <String>{};
  Object? _errore;

  Future<void> _leggi() async {
    if (_contratto == null) return;
    setState(() => _documenti = null);
    try {
      final r = await apiDi(context).get('$percorsoTabelle/documenti', query: {'contratto_id': _contratto!, if (_applicativi) 'applicativi': '1'});
      if (!mounted) return;
      setState(() {
        _documenti = elencoDi((r as Map)['documenti']);
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final documenti = _documenti ?? const <Mappa>[];
    final leggibili = [for (final d in documenti) if (d['leggibile'] == true) '${d['id']}'];
    return FinestraAtti(
      titolo: 'Documenti di un contratto',
      azioni: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(onPressed: _scelti.isEmpty ? null : () => Navigator.pop(context, _scelti.toList()), child: Text('Aggiungi ${_scelti.length}')),
      ],
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        FutureBuilder<List<Mappa>>(
          future: _contratti,
          builder: (context, s) => LayoutBuilder(
            builder: (context, spazio) => DropdownMenu<String>(
              width: spazio.maxWidth,
              enableFilter: true,
              label: const Text('Contratto'),
              errorText: s.hasError ? '${s.error}' : null,
              dropdownMenuEntries: [for (final c in s.data ?? const <Mappa>[]) DropdownMenuEntry(value: '${c['id']}', label: '${c['etichetta']} (${c['documenti']})')],
              onSelected: (v) {
                _contratto = v;
                _leggi();
              },
            ),
          ),
        ),
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          value: _applicativi,
          onChanged: (v) {
            _applicativi = v ?? false;
            setState(() {});
            _leggi();
          },
          title: const Text('Anche i contratti applicativi dell\'accordo quadro'),
        ),
        if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
        if (_contratto != null && _documenti == null && _errore == null) const LinearProgressIndicator(),
        if (leggibili.isNotEmpty)
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            value: leggibili.every(_scelti.contains),
            onChanged: (v) => setState(() => v == true ? _scelti.addAll(leggibili) : _scelti.removeAll(leggibili)),
            title: Text('Tutti (${leggibili.length})'),
          ),
        for (final d in documenti)
          CheckboxListTile(
            contentPadding: EdgeInsets.zero,
            dense: true,
            value: _scelti.contains('${d['id']}'),
            onChanged: d['leggibile'] == true ? (v) => setState(() => v == true ? _scelti.add('${d['id']}') : _scelti.remove('${d['id']}')) : null,
            title: Text('${d['nome']}'),
            subtitle: Text(d['leggibile'] == true ? '${d['fase'] ?? ''}' : 'Non leggibile: ${d['motivo'] ?? 'testo non ancora letto'}'),
          ),
      ]),
    );
  }
}

/// Le domande della tabella: titolo, domanda, tipo. Restituisce le colonne.
class EditorColonne extends StatefulWidget {
  const EditorColonne({super.key, required this.colonne});

  final List<Mappa> colonne;

  @override
  State<EditorColonne> createState() => _EditorColonneState();
}

class _EditorColonneState extends State<EditorColonne> {
  late final List<Mappa> _colonne = [for (final c in widget.colonne) {...c}];

  Future<void> _salvaModello() async {
    final titolo = TextEditingController();
    var condiviso = false;
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => StatefulBuilder(
        builder: (c, aggiorna) => LiberaAllaFine([titolo], child: FinestraAtti(
          titolo: 'Salva come modello',
          larghezza: 420,
          azioni: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Salva')),
          ],
          child: Column(mainAxisSize: MainAxisSize.min, children: [
            TextField(controller: titolo, autofocus: true, decoration: const InputDecoration(labelText: 'Nome del modello')),
            CheckboxListTile(
                contentPadding: EdgeInsets.zero, value: condiviso, onChanged: (v) => aggiorna(() => condiviso = v ?? false), title: const Text('Visibile a tutto l\'ufficio')),
          ]),
        )),
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await apiDi(context).post('$percorsoTabelle/modelli', {'titolo': titolo.text.trim(), 'colonne': _colonne, 'condiviso': condiviso});
      if (mounted) mostraMessaggio(context, 'Modello salvato');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _riga(int i) {
    final c = _colonne[i];
    return Card(
      key: ObjectKey(c),
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.all(8),
        child: Column(children: [
          Row(children: [
            Expanded(child: TextFormField(initialValue: '${c['titolo'] ?? ''}', decoration: const InputDecoration(labelText: 'Titolo'), onChanged: (v) => c['titolo'] = v)),
            const SizedBox(width: 8),
            SizedBox(
              width: 130,
              child: DropdownButtonFormField<String>(
                initialValue: '${c['tipo'] ?? 'testo'}',
                decoration: const InputDecoration(labelText: 'Tipo'),
                items: [for (final MapEntry(:key, :value) in tipiColonna.entries) DropdownMenuItem(value: key, child: Text(value))],
                onChanged: (v) => setState(() => c['tipo'] = v),
              ),
            ),
            IconButton(tooltip: 'Togli la domanda', onPressed: _colonne.length == 1 ? null : () => setState(() => _colonne.removeAt(i)), icon: const Icon(Icons.delete_outline)),
          ]),
          TextFormField(initialValue: '${c['domanda'] ?? ''}', decoration: const InputDecoration(labelText: 'Domanda'), onChanged: (v) => c['domanda'] = v),
          if (c['tipo'] == 'scelta')
            TextFormField(
              initialValue: (c['opzioni'] as List? ?? const []).join('; '),
              decoration: const InputDecoration(labelText: 'Valori possibili', helperText: 'Separati da punto e virgola'),
              onChanged: (v) => c['opzioni'] = [for (final o in v.split(';')) if (o.trim().isNotEmpty) o.trim()],
            ),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => FinestraAtti(
        titolo: 'Domande',
        larghezza: 720,
        azioni: [
          TextButton(onPressed: _salvaModello, child: const Text('Salva come modello')),
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(context, _colonne), child: const Text('Salva')),
        ],
        child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          const Text('Una colonna con la domanda o il tipo cambiati si riempie di nuovo, e le sue correzioni si perdono.'),
          const SizedBox(height: 8),
          for (var i = 0; i < _colonne.length; i++) _riga(i),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
                onPressed: _colonne.length >= 15 ? null : () => setState(() => _colonne.add({'titolo': '', 'domanda': '', 'tipo': 'testo'})),
                icon: const Icon(Icons.add), label: const Text('Aggiungi una domanda')), // fmt: skip
          ),
        ]),
      );
}

/// Una cella: proposta, frase del documento, correzione.
class FinestraCella extends StatefulWidget {
  const FinestraCella({super.key, required this.tabella, required this.cella, this.bloccata = false});

  final String tabella;
  final Mappa cella;
  final bool bloccata;

  @override
  State<FinestraCella> createState() => _FinestraCellaState();
}

class _FinestraCellaState extends State<FinestraCella> {
  final _valore = TextEditingController();
  Mappa? _dati;
  String? _errore;

  String get _percorso => '$percorsoTabelle/${widget.tabella}/celle/${widget.cella['id']}';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void dispose() {
    _valore.dispose();
    super.dispose();
  }

  Future<void> _leggi() async {
    try {
      final r = (await apiDi(context).get(_percorso) as Map).cast<String, dynamic>();
      if (!mounted) return;
      final tipo = '${(r['colonna'] as Map?)?['tipo'] ?? 'testo'}';
      final v = r['corretta'] == true ? r['valore_corretto'] : r['valore'];
      setState(() {
        _dati = r;
        _valore.text = v == null ? '' : testoValore(tipo, v).replaceAll(' €', '');
      });
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  Future<void> _scrivi(Mappa corpo) async {
    try {
      await apiDi(context).put(_percorso, corpo);
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  Future<void> _rifai() async {
    try {
      await apiDi(context).post('$percorsoTabelle/${widget.tabella}/rifai', {'cella_id': widget.cella['id']});
      if (mounted) Navigator.pop(context);
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _dati;
    final colonna = (d?['colonna'] as Map?) ?? const {};
    final tipo = '${colonna['tipo'] ?? 'testo'}';
    return FinestraAtti(
      titolo: '${colonna['titolo'] ?? 'Risposta'}',
      azioni: [
        if (d?['corretta'] == true) AzioneModifica(child: TextButton(onPressed: () => _scrivi({'ripristina': true}), child: const Text('Torna alla proposta'))),
        if (!widget.bloccata) AzioneModifica(child: TextButton(onPressed: _rifai, child: const Text('Rifai'))),
        if (d?['esito'] == 'da_controllare' && d?['corretta'] != true && d?['controllata'] != true)
          AzioneModifica(child: TextButton(onPressed: () => _scrivi({'controllata': true}), child: const Text('È giusta'))),
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
        AzioneModifica(child: FilledButton(onPressed: d == null ? null : () => _scrivi({'valore': _valore.text}), child: const Text('Correggi'))),
      ],
      child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (d == null && _errore == null) const LinearProgressIndicator(),
        if (d != null) ...[
          Text('${d['documento']}', style: Theme.of(context).textTheme.titleSmall),
          Text('${colonna['domanda'] ?? ''}'),
          const SizedBox(height: 8),
          Text('Proposta di AURA: ${testoValore(tipo, d['valore'])}'),
          if (d['motivo'] != null) Text('${d['motivo']}', style: TextStyle(color: Theme.of(context).colorScheme.tertiary)),
          const SizedBox(height: 8),
          EstrattoDocumento(d['estratto'] as Map, pagina: d['pagina']),
          const SizedBox(height: 8),
          TextField(
            controller: _valore,
            maxLines: null,
            decoration: InputDecoration(labelText: 'Valore corretto', helperText: tipo == 'scelta' ? (colonna['opzioni'] as List).join(', ') : tipiColonna[tipo]),
          ),
        ],
        if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error))),
      ]),
    );
  }
}
