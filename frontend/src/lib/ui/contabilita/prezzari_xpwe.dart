import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune.dart';
import 'prezzari_comune.dart';

/// Un computo XPWE contro un prezzario: prezzi diversi, voci che non ci sono, e un XPWE nuovo con i prezzi scelti.
class VerificaXpwe extends StatefulWidget {
  const VerificaXpwe({super.key, required this.stato});

  final StatoPrezzari stato;

  @override
  State<VerificaXpwe> createState() => _VerificaXpweState();
}

class _VerificaXpweState extends State<VerificaXpwe> {
  static const _filtri = {
    'da_vedere': 'Da guardare', 'prezzo_diverso': 'Prezzo diverso', 'assente': 'Non nel prezzario', 'um_diversa': 'U.M. diversa',
    'descrizione_diversa': 'Descrizione diversa', 'uguale': 'Prezzo uguale', 'tutte': 'Tutte', //
  };
  FileScelto? _file;
  String? _fileId, _prezzario;
  Dati? _delContratto;
  List<Dati> _daComputi = const [];
  int? _contratto;
  Dati? _esito;
  String? _errore;
  bool _lavoro = false, _usate = true, _prezzi = true, _descrizioni = false, _codici = false;
  String _filtro = 'da_vedere';
  final Map<int, bool> _scelte = {};
  int _mostrate = 50;

  /// Il prezzario applicabile al contratto, se è indicato.
  Future<void> _propone(int? id) async {
    final p = await prezzarioDelContratto(widget.stato.api, id);
    if (!mounted || id != _contratto) return;
    setState(() {
      _delContratto = p;
      if (p != null && _esito == null) _prezzario = '${p['id']}';
    });
  }

  Future<void> _caricaComputi(int? id) async {
    _daComputi = const [];
    if (id == null) return;
    try {
      final r = await widget.stato.api.get('$basePrezzari/file-computi', query: {'contratto_id': '$id'}) as Dati;
      if (mounted && id == _contratto) setState(() => _daComputi = (r['file'] as List).cast<Dati>());
    } catch (_) {/* resta il caricamento dal computer */}
  }

  String _opzioni([Map<String, Object?> altre = const {}]) => opzioniJson({'prezzario_id': _prezzario, 'file_id': _fileId, 'solo_usate': _usate, ...altre});

  Future<dynamic> _chiama(String percorso, [Map<String, Object?> altre = const {}]) => _file == null
      ? widget.stato.api.postMultipartFiles('$basePrezzari/xpwe/$percorso', campi: {'opzioni': _opzioni(altre)}, campoFile: 'file', files: const [])
      : widget.stato.api.postMultipart('$basePrezzari/xpwe/$percorso',
          campi: {'opzioni': _opzioni(altre)}, campoFile: 'file', bytes: _file!.bytes, nomeFile: _file!.name);

  Future<void> _esegui(Future<void> Function() azione) async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      await azione();
    } catch (e) {
      if (mounted) _errore = '$e';
    }
    if (mounted) setState(() => _lavoro = false);
  }

  Future<void> _esamina() async {
    if (_prezzario == null || (_file == null && _fileId == null)) return;
    await _esegui(() async {
      _esito = null;
      final r = await _chiama('esame') as Dati;
      _scelte.clear();
      _mostrate = 50;
      _esito = r;
    });
  }

  Future<void> _scegliFile() async {
    final f = await widget.stato.scegli(const ['xpwe', 'xml', 'zip']);
    if (f == null) return;
    _file = f;
    _fileId = null;
    _esito = null;
    setState(() {});
    await _esamina();
  }

  String get _nome => (_file?.name ?? '${_esito?['file'] ?? 'computo'}').replaceFirst(RegExp(r'\.[^.]+$'), '');

  Future<void> _scarica(String percorso, String nome, {Map<String, Object?> altre = const {}, Map<String, String>? query}) => _esegui(() async {
        final b = await widget.stato.api.postMultipartBytes('$basePrezzari/xpwe/$percorso',
            campi: {'opzioni': _opzioni(altre)}, bytes: _file?.bytes, nomeFile: _file?.name ?? 'file', query: query);
        widget.stato.scarica(b, nome);
      });

  Future<void> _salvaNuovi() async {
    final contratto = context.read<ContrattoScelto>();
    final id = await showDialog<String>(context: context, builder: (_) => _Destinazione(stato: widget.stato, contratto: contratto));
    if (id == null || !mounted) return;
    await _esegui(() async {
      final r = await _chiama('nuovi', {'destinazione_id': id}) as Dati;
      await widget.stato.carica();
      if (mounted) {
        mostraMessaggio(context, '${r['aggiunte']} voci aggiunte ai nuovi prezzi${r['gia_presenti'] == 0 ? '' : ', ${r['gia_presenti']} c\'erano già'}');
      }
    });
  }

  bool _usaNuovo(Dati r) => _scelte[r['id']] ?? r['um_diversa'] != true;

  static num _n(Object? v) => num.tryParse('${v ?? ''}') ?? 0;

  bool _passa(Dati r) => switch (_filtro) {
        'tutte' => true,
        'da_vedere' => r['stato'] != 'uguale' || r['um_diversa'] == true || r['descrizione_diversa'] == true,
        'um_diversa' || 'descrizione_diversa' => r[_filtro] == true,
        _ => r['stato'] == _filtro,
      };

  @override
  Widget build(BuildContext context) {
    final contratto = context.watch<ContrattoScelto>().id;
    if (contratto != _contratto) {
      _contratto = contratto;
      _fileId = null;
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _caricaComputi(contratto);
        _propone(contratto);
      });
    }
    final testi = Theme.of(context).textTheme;
    final e = _esito;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Text('AURA confronta le voci del computo con un prezzario per codice. Il file resta com\'è: con «XPWE aggiornato» ne ottieni uno nuovo.', style: testi.bodySmall),
      const SizedBox(height: 12),
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SceltaPrezzario(
            stato: widget.stato,
            valore: _prezzario,
            cambia: (v) {
              setState(() => _prezzario = v);
              _esamina();
            }),
        OutlinedButton.icon(
            key: const ValueKey('scegli-xpwe'),
            onPressed: _lavoro ? null : _scegliFile,
            icon: const Icon(Icons.upload_file_outlined),
            label: ConstrainedBox(constraints: const BoxConstraints(maxWidth: 220), child: Text(_file?.name ?? 'Scegli il file XPWE', overflow: TextOverflow.ellipsis))),
        const SceltaContratto(larghezza: 420),
        if (_daComputi.isNotEmpty)
          ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 420),
            child: DropdownButtonFormField<String>(
              key: ValueKey('computi-$_contratto-$_fileId'),
              initialValue: _fileId,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Oppure un file di Computi e SAL', isDense: true, border: OutlineInputBorder()),
              items: [for (final f in _daComputi) DropdownMenuItem(value: '${f['id']}', child: Text('${f['titolo'] ?? f['nome_file']}', overflow: TextOverflow.ellipsis))],
              onChanged: (v) {
                _file = null;
                _fileId = v;
                _esamina();
              },
            ),
          ),
        FilterChip(
            label: const Text('Solo le voci usate nel computo'),
            selected: _usate,
            onSelected: (v) {
              _usate = v;
              _esamina();
            }),
      ]),
      const SizedBox(height: 8),
      AvvisoValidita(widget.stato.conId(_prezzario)),
      if (_delContratto != null)
        Text(
            _delContratto!['id'] == _prezzario
                ? 'È il prezzario ${_delContratto!['ereditato'] == true ? 'dell\'accordo quadro' : 'del contratto'}.'
                : 'Il prezzario del contratto è «${_delContratto!['nome']}».',
            style: testi.bodySmall),
      if (_lavoro) const LinearProgressIndicator(),
      if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (e != null) ..._risultato(e, testi),
    ]);
  }

  List<Widget> _risultato(Dati e, TextTheme testi) {
    final r = e['riepilogo'] as Dati, n = r['conteggi'] as Dati;
    final righe = (e['righe'] as List).cast<Dati>();
    final visibili = righe.where(_passa).toList();
    // solo per mostrare l'effetto delle scelte: il totale vero lo calcola l'API nel file
    final differenza = _prezzi ? righe.where((x) => x['stato'] == 'prezzo_diverso' && _usaNuovo(x)).fold<num>(0, (a, x) => a + _n(x['differenza'])) : 0;
    final cambiano = righe.where((x) => x['stato'] == 'prezzo_diverso' && _usaNuovo(x)).length;
    return [
      const SizedBox(height: 12),
      Text('${r['oggetto'] ?? e['file']}', style: testi.titleMedium),
      Wrap(spacing: 24, runSpacing: 4, children: [
        Text('Totale del file: ${euro(r['totale'])} €'),
        Text('Con le scelte qui sotto: ${euro(_n(r['totale']) + differenza)} €'),
        if (n['assente'] != 0) Text('Voci non nel prezzario: ${euro(r['importo_assenti'])} €'),
      ]),
      for (final a in (r['avvisi'] as List).take(5)) Text('$a', style: testi.bodySmall),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, children: [
        for (final f in _filtri.entries)
          ChoiceChip(
            label: Text(n.containsKey(f.key) ? '${f.value} (${n[f.key]})' : f.value),
            selected: _filtro == f.key,
            onSelected: (_) => setState(() {
              _filtro = f.key;
              _mostrate = 50;
            }),
          ),
      ]),
      const Divider(height: 24),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        const Text('Aggiorna:'),
        FilterChip(label: const Text('Prezzi'), selected: _prezzi, onSelected: (v) => setState(() => _prezzi = v)),
        FilterChip(label: const Text('Descrizioni'), selected: _descrizioni, onSelected: (v) => setState(() => _descrizioni = v)),
        FilterChip(label: const Text('Codici dell\'edizione'), selected: _codici, onSelected: (v) => setState(() => _codici = v)),
        TextButton(onPressed: () => setState(() => _tutte(righe, true)), child: const Text('Tutte dal prezzario')),
        TextButton(onPressed: () => setState(() => _tutte(righe, false)), child: const Text('Tutte dal file')),
      ]),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, children: [
        AzioneModifica(
          child: FilledButton.icon(
              key: const ValueKey('xpwe-aggiornato'),
              onPressed: _lavoro
                  ? null
                  : () => _scarica('aggiorna', '${_nome}_aggiornato.xpwe', altre: {
                        'scelte': {for (final s in _scelte.entries) '${s.key}': s.value}, 'prezzi': _prezzi, 'descrizioni': _descrizioni, 'codici': _codici, //
                      }),
              icon: const Icon(Icons.download_outlined),
              label: Text(_prezzi ? 'XPWE aggiornato ($cambiano ${cambiano == 1 ? 'prezzo' : 'prezzi'})' : 'XPWE aggiornato')),
        ),
        for (final (f, t) in const [('pdf', 'Rapporto PDF'), ('xlsx', 'Rapporto Excel')])
          AzioneModifica(child: OutlinedButton(onPressed: _lavoro ? null : () => _scarica('rapporto', 'verifica_$_nome.$f', query: {'formato': f}), child: Text(t))),
        if (n['assente'] != 0)
          AzioneModifica(child: OutlinedButton(key: const ValueKey('salva-nuovi'), onPressed: _lavoro ? null : _salvaNuovi, child: const Text('Metti fra i nuovi prezzi'))),
        ScaricaTabella.mappe(titolo: 'Verifica $_nome', elenco: visibili, colonne: {
          'Codice': 'codice', 'Descrizione': 'descrizione', 'U.M.': 'um', 'Esito': (x) => _filtri[x['stato']] ?? x['stato'],
          'Differenza €': (x) => num.tryParse('${x['differenza']}'), 'Prezzo del prezzario €': (x) => num.tryParse('${(x['prezzario'] as Map?)?['prezzo']}'),
          'Prezzo nel file €': (x) => num.tryParse('${x['prezzo']}'),
        }),
      ]),
      const SizedBox(height: 8),
      if (visibili.isEmpty) const Padding(padding: EdgeInsets.all(12), child: Text('Nessuna voce in questo elenco.')),
      for (final x in visibili.take(_mostrate)) _riga(x, testi),
      if (visibili.length > _mostrate) Center(child: OutlinedButton(onPressed: () => setState(() => _mostrate += 100), child: Text('Mostra altre (${visibili.length - _mostrate})'))),
    ];
  }

  void _tutte(List<Dati> righe, bool dalPrezzario) {
    for (final r in righe) {
      if (r['prezzario'] != null) _scelte[r['id'] as int] = dalPrezzario;
    }
  }

  Widget _riga(Dati r, TextTheme testi) {
    final p = r['prezzario'] as Dati?;
    final scelta = p != null && (r['stato'] == 'prezzo_diverso' || r['descrizione_diversa'] == true);
    return Card(
      margin: const EdgeInsets.symmetric(vertical: 3),
      child: Padding(
        padding: const EdgeInsets.all(10),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('${r['codice'] == '' ? 'Senza codice' : r['codice']} · ${prezzo(r['prezzo'])} €/${r['um'] == '' ? '–' : r['um']}', style: testi.titleSmall),
          Text('${r['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
          if (p == null)
            Text('Non è nel prezzario: è un nuovo prezzo${r['importo'] == null ? '' : ' per ${euro(r['importo'])} €'}', style: TextStyle(color: Theme.of(context).colorScheme.error))
          else ...[
            if (r['um_diversa'] == true)
              Text('Unità di misura diversa: ${r['um'] == '' ? '–' : r['um']} nel file, ${p['um'] ?? '–'} nel prezzario. Il prezzo non cambia finché non lo scegli.',
                  style: TextStyle(color: Theme.of(context).colorScheme.error)),
            if (r['descrizione_diversa'] == true) Text('Nel prezzario: ${p['descrizione']}', maxLines: 3, overflow: TextOverflow.ellipsis, style: testi.bodySmall),
            if (r['analisi'] == true && r['stato'] == 'prezzo_diverso') Text('Ha un\'analisi nel file: con il prezzo nuovo l\'analisi si toglie.', style: testi.bodySmall),
          ],
          if (scelta)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                ChoiceChip(
                    label: Text('File: ${prezzo(r['prezzo'])}'), selected: !_usaNuovo(r), onSelected: (_) => setState(() => _scelte[r['id'] as int] = false)),
                ChoiceChip(
                    label: Text('Prezzario: ${prezzo(p['prezzo'])}'), selected: _usaNuovo(r), onSelected: (_) => setState(() => _scelte[r['id'] as int] = true)),
                if (r['differenza'] != null && _n(r['differenza']) != 0) Text('${_n(r['differenza']) > 0 ? '+' : ''}${euro(r['differenza'])} € sull\'importo'),
              ]),
            ),
        ]),
      ),
    );
  }
}

/// Elenco di nuovi prezzi in cui mettere le voci: uno che c'è o uno nuovo del contratto.
class _Destinazione extends StatefulWidget {
  const _Destinazione({required this.stato, required this.contratto});

  final StatoPrezzari stato;
  final ContrattoScelto contratto;

  @override
  State<_Destinazione> createState() => _DestinazioneState();
}

class _DestinazioneState extends State<_Destinazione> {
  String? _id, _errore;
  bool _lavoro = false;

  Future<void> _ok() async {
    if (_id != null) return Navigator.pop(context, _id);
    Dati? creato;
    final c = widget.contratto.contratto!;
    if (await salvaDallaFinestra(context, () async {
          creato = await widget.stato.api.post(basePrezzari, {'nome': 'Nuovi prezzi ${c['codice'] ?? ''}'.trim(), 'tipo': 'nuovi_prezzi', 'contratto_id': c['id']}) as Dati;
        }, (e, l) => setState(() {
              _errore = e;
              _lavoro = l;
            })) &&
        mounted) {
      Navigator.pop(context, '${creato!['id']}');
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Metti fra i nuovi prezzi'),
        content: SizedBox(
          width: 460,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            SceltaPrezzario(
                stato: widget.stato,
                valore: _id,
                etichetta: 'Elenco',
                tutti: 'Crea un elenco nuovo del contratto scelto',
                filtro: (p) => p['tipo'] == 'nuovi_prezzi' && (widget.contratto.id == null || p['contratto_id'] == widget.contratto.id),
                cambia: (v) => setState(() => _id = v)),
            if (_id == null && widget.contratto.id == null)
              const Padding(padding: EdgeInsets.only(top: 8), child: Text('Per creare un elenco nuovo scegli prima il contratto nella pagina.')),
            if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ]),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: _lavoro || (_id == null && widget.contratto.id == null) ? null : _ok, child: const Text('Aggiungi')),
        ],
      );
}
