import 'dart:async';

import 'package:flutter/material.dart';

import '../atti/gruppi_fasi.dart';
import '../comuni.dart';

/// "Nuovo atto" (AURA): per un contratto o libero, con modello, fase, codice dei contratti
/// (predefinito: quello vigente alla data dell'atto, o oggi) e cartella di salvataggio.
///
/// Per un contratto il documento andrà in `<cartella del contratto>/<sottocartella della fase>`;
/// per l'atto libero (o un contratto senza cartella) si sceglie un percorso dell'archivio e una
/// sottocartella. Restituisce la bozza creata (dettaglio dell'API) o null.
Future<Map<String, dynamic>?> creaNuovoAtto(BuildContext context, {String? contrattoId}) =>
    showDialog<Map<String, dynamic>>(
      context: context,
      builder: (_) => NuovoAttoDialog(contrattoId: contrattoId),
    );

/// Il modello classificato per i tipi di contratto [tipi] (famiglie: common/contratti) va bene
/// per un contratto della famiglia [tipo]. «diretto» vale per affidamenti e servizi
/// professionali; gare e global service fino al 18/12/2026 erano affidamenti, quindi i modelli
/// per «affidamento» restano proposti anche per loro.
bool tipoContrattoAdatto(List<String> tipi, String tipo) =>
    tipi.contains(tipo) ||
    (tipi.contains('diretto') && (tipo == 'affidamento' || tipo == 'servizio_professionale')) ||
    ((tipo == 'gara' || tipo == 'global') && tipi.contains('affidamento'));

class NuovoAttoDialog extends StatefulWidget {
  const NuovoAttoDialog({super.key, this.contrattoId});

  /// Contratto preimpostato (ingresso da Contratti): si può comunque cambiare.
  final String? contrattoId;

  @override
  State<NuovoAttoDialog> createState() => _NuovoAttoDialogState();
}

class _NuovoAttoDialogState extends State<NuovoAttoDialog> {
  // dati caricati
  bool _caricato = false;
  Object? _erroreCaricamento;
  bool _contrattiDisponibili = false;
  List<Map<String, dynamic>> _contratti = [];
  List<Map<String, dynamic>> _fasi = [];
  List<Map<String, dynamic>> _modelli = [];
  List<Map<String, dynamic>> _codici = [];
  List<Map<String, dynamic>> _percorsi = [];
  bool _codiciDaTabella = false;

  // scelte
  bool _libero = false;
  String? _contrattoId;
  // ordine di lavoro dell'atto contabile (19/12/2026): solo dove l'OdL ha contabilità propria
  String? _ordineId;
  List<Map<String, dynamic>> _ordini = [];
  String? _faseId;
  String? _modelloId;
  String? _codiceId;
  DateTime? _dataAtto;
  String? _chiavePercorso;
  final _sottocartella = TextEditingController();
  bool _tuttiIModelli = false;

  // destinazione calcolata dal server
  String? _destinazione;
  String? _motivo;
  Timer? _ritardo;

  String? _errore;
  bool _inCorso = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _ritardo?.cancel();
    _sottocartella.dispose();
    super.dispose();
  }

  Future<void> _carica() async {
    final api = apiDi(context);
    try {
      final risposte = await Future.wait([
        api.get('/api/v1/atti/contratti'),
        api.get('/api/v1/fasi'),
        api.get('/api/v1/modelli'),
        api.get('/api/v1/atti/percorsi'),
      ]);
      final contratti = risposte[0] as Map<String, dynamic>;
      _contrattiDisponibili = contratti['disponibili'] == true;
      _contratti = (contratti['contratti'] as List).cast<Map<String, dynamic>>();
      _fasi = (risposte[1] as List).cast<Map<String, dynamic>>();
      _modelli = (risposte[2] as List).cast<Map<String, dynamic>>();
      _percorsi = (risposte[3] as List).cast<Map<String, dynamic>>();
      if (widget.contrattoId != null && _contratti.any((c) => c['id'] == widget.contrattoId)) {
        _contrattoId = widget.contrattoId;
        await _caricaOrdini();
      }
      _libero = !_contrattiDisponibili || _contratti.isEmpty;
      if (_percorsi.isNotEmpty) _chiavePercorso = _percorsi.first['chiave'] as String;
      await _caricaCodici();
      if (!mounted) return;
      setState(() => _caricato = true);
      _aggiornaDestinazione();
    } catch (e) {
      if (mounted) setState(() => _erroreCaricamento = e);
    }
  }

  /// Codici dei contratti e quello vigente alla data dell'atto (o oggi): diventa il predefinito.
  Future<void> _caricaCodici() async {
    final r = await apiDi(context).get('/api/v1/atti/codici',
        query: {if (_dataAtto != null) 'data': isoData(_dataAtto!)}) as Map<String, dynamic>;
    _codici = (r['codici'] as List).cast<Map<String, dynamic>>();
    _codiciDaTabella = r['da_tabella'] == true;
    _codiceId = r['vigente_id'] as String? ?? (_codici.isNotEmpty ? _codici.first['id'] as String : null);
  }

  /// Ordini di lavoro del contratto a cui collegare l'atto (vuoto nei contratti applicativi: SAL e
  /// certificati seguono il contratto).
  Future<void> _caricaOrdini() async {
    _ordineId = null;
    _ordini = [];
    final id = _contrattoId;
    if (id == null) return;
    try {
      final r = await apiDi(context).get('/api/v1/atti/ordini', query: {'contratto_id': id}) as Map<String, dynamic>;
      if (id == _contrattoId) _ordini = (r['ordini'] as List? ?? const []).cast<Map<String, dynamic>>();
    } catch (_) {
      _ordini = []; // senza OdL l'atto è del contratto
    }
  }

  Map<String, dynamic>? get _contratto =>
      _libero ? null : _contratti.where((c) => c['id'] == _contrattoId).firstOrNull;

  Map<String, dynamic>? get _fase => _fasi.where((f) => f['id'] == _faseId).firstOrNull;

  /// Fase scelta mostrata nel campo: gruppo, codice e nome.
  String _etichettaFase(String? id) {
    final f = _fasi.where((f) => f['id'] == id).firstOrNull;
    if (f == null) return '';
    final g = gruppoDellaFase(f);
    return '${g != null ? '${g.nome} › ' : ''}${f['codice']} ${f['nome']}';
  }

  /// Modelli adatti a fase e tipo di contratto (classificazione del modello; liste vuote =
  /// adatto a tutto), a meno di "mostra tutti".
  List<Map<String, dynamic>> get _modelliAdatti {
    if (_tuttiIModelli) return _modelli;
    final codiceFase = _fase?['codice'];
    final tipo = _contratto?['tipo']?.toString();
    return _modelli.where((m) {
      final cl = m['classificazione'] as Map<String, dynamic>?;
      if (cl == null) return true;
      final fasi = (cl['fasi'] as List?)?.cast<String>() ?? const [];
      final tipi = (cl['tipi_contratto'] as List?)?.cast<String>() ?? const [];
      if (codiceFase != null && fasi.isNotEmpty && !fasi.contains(codiceFase)) return false;
      if (tipo != null && tipi.isNotEmpty && !tipoContrattoAdatto(tipi, tipo)) return false;
      return true;
    }).toList();
  }

  /// Serve scegliere la cartella: atto libero o contratto senza cartella nell'archivio.
  bool get _chiediCartella => _libero || (_contratto != null && _contratto!['cartella'] == null);

  void _aggiornaDestinazione() {
    _ritardo?.cancel();
    _ritardo = Timer(const Duration(milliseconds: 300), () async {
      if (!mounted) return;
      final api = apiDi(context);
      final query = <String, String>{
        if (_contratto != null) 'contratto_id': _contrattoId!,
        if (_contratto != null) 'ordine_id': ?_ordineId,
        'fase_id': ?_faseId,
      };
      try {
        var r = await api.get('/api/v1/atti/destinazione', query: query) as Map<String, dynamic>;
        if (r['percorso'] == null && _chiediCartella && _chiavePercorso != null) {
          r = await api.get('/api/v1/atti/destinazione', query: {
            'fase_id': ?_faseId,
            'chiave': _chiavePercorso!,
            'sottocartella': _sottocartella.text.trim(),
          }) as Map<String, dynamic>;
        }
        if (mounted) {
          setState(() {
            _destinazione = r['percorso'] as String?;
            _motivo = r['motivo'] as String?;
          });
        }
      } catch (e) {
        if (mounted) {
          setState(() {
            _destinazione = null;
            _motivo = '$e';
          });
        }
      }
    });
  }

  void _sceltaFase(String? id) {
    setState(() {
      _faseId = id;
      // per l'atto libero si propone la sottocartella della fase
      final f = _fase;
      if (_chiediCartella && f != null && _sottocartella.text.trim().isEmpty) {
        _sottocartella.text = f['nome_sottocartella'] as String;
      }
      if (_modelloId != null && !_modelliAdatti.any((m) => m['id'] == _modelloId)) _modelloId = null;
    });
    _aggiornaDestinazione();
  }

  Future<void> _sceltaData() async {
    final d = await scegliData(context, _dataAtto ?? DateTime.now());
    if (d == null || !mounted) return;
    _dataAtto = d;
    try {
      await _caricaCodici();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
    if (mounted) setState(() {});
  }

  Future<void> _crea() async {
    if (_modelloId == null) {
      setState(() => _errore = 'Scegli il modello');
      return;
    }
    if (!_libero && _contrattoId == null) {
      setState(() => _errore = 'Scegli il contratto o crea un atto libero');
      return;
    }
    final corpo = <String, dynamic>{
      'modello_id': _modelloId,
      'contratto_id': _libero ? null : _contrattoId,
      if (!_libero) 'ordine_id': ?_ordineId,
      'fase_id': _faseId,
      'codice_id': _codiceId,
      if (_dataAtto != null) 'data_atto': isoData(_dataAtto!),
      if (_chiediCartella && _chiavePercorso != null)
        'cartella': {'chiave': _chiavePercorso, 'sottocartella': _sottocartella.text.trim()},
    };
    final api = apiDi(context);
    Map<String, dynamic>? creato;
    final ok = await salvaDallaFinestra(context, () async {
      creato = await api.post('/api/v1/bozze', corpo) as Map<String, dynamic>;
    }, (errore, inCorso) => setState(() {
          _errore = errore;
          _inCorso = inCorso;
        }));
    if (ok && mounted) Navigator.pop(context, creato);
  }

  Widget _contenuto() {
    final tema = Theme.of(context);
    final modelli = _modelliAdatti;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      // contratto o libero
      SegmentedButton<bool>(
        segments: [
          ButtonSegment(
              value: false,
              icon: const Icon(Icons.handshake_outlined),
              label: const Text('Per un contratto'),
              enabled: _contrattiDisponibili && _contratti.isNotEmpty),
          const ButtonSegment(value: true, icon: Icon(Icons.folder_open), label: Text('Atto libero')),
        ],
        selected: {_libero},
        onSelectionChanged: (s) {
          setState(() => _libero = s.first);
          _aggiornaDestinazione();
        },
      ),
      if (!_contrattiDisponibili)
        Padding(
          padding: const EdgeInsets.only(top: 4),
          child: Text('I contratti non sono ancora disponibili: si può creare solo un atto libero.',
              style: tema.textTheme.bodySmall),
        ),
      const SizedBox(height: 12),
      if (!_libero)
        DropdownMenu<String>(
          key: ValueKey('contratto-$_contrattoId'),
          initialSelection: _contrattoId,
          expandedInsets: EdgeInsets.zero,
          enableFilter: true,
          requestFocusOnTap: true,
          label: const Text('Contratto'),
          menuHeight: 320,
          dropdownMenuEntries: [
            for (final c in _contratti)
              DropdownMenuEntry(value: c['id'] as String, label: c['etichetta'] as String),
          ],
          onSelected: (id) async {
            setState(() {
              _contrattoId = id;
              if (_modelloId != null && !_modelliAdatti.any((m) => m['id'] == _modelloId)) _modelloId = null;
            });
            await _caricaOrdini();
            if (mounted) setState(() {});
            _aggiornaDestinazione();
          },
        ),
      if (!_libero && _ordini.isNotEmpty) ...[
        const SizedBox(height: 12),
        // contabilità per OdL (19/12/2026): SAL e certificati dell'OdL nella sua sottocartella di 49_Contab
        DropdownButtonFormField<String?>(
          key: ValueKey('ordine-$_contrattoId-$_ordineId'),
          initialValue: _ordineId,
          isExpanded: true,
          decoration: const InputDecoration(
            labelText: 'Ordine di lavoro',
            helperText: 'Per gli atti contabili dell\'OdL: sottocartella «OdL NN» in 49_Contab e numerazione propria',
          ),
          items: [
            const DropdownMenuItem<String?>(value: null, child: Text('Nessuno: atto del contratto')),
            for (final o in _ordini)
              DropdownMenuItem<String?>(
                value: o['id'] as String,
                child: Text([o['nome'], o['oggetto']].whereType<String>().join(' – '), overflow: TextOverflow.ellipsis),
              ),
          ],
          onChanged: (v) {
            setState(() => _ordineId = v);
            _aggiornaDestinazione();
          },
        ),
      ],
      const SizedBox(height: 12),
      DropdownButtonFormField<String>(
        key: ValueKey('fase-$_faseId'),
        initialValue: _faseId,
        isExpanded: true,
        decoration: const InputDecoration(labelText: 'Fase'),
        // fasi raggruppate per intervallo di codice (intestazioni non selezionabili)
        items: vociFasiRaggruppate(context, _fasi),
        selectedItemBuilder: (context) => [
          for (final v in vociFasiRaggruppate(context, _fasi))
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: Text(_etichettaFase(v.value), overflow: TextOverflow.ellipsis),
            ),
        ],
        onChanged: _sceltaFase,
      ),
      const SizedBox(height: 12),
      DropdownButtonFormField<String>(
        key: ValueKey('modello-$_modelloId-${modelli.length}'),
        initialValue: modelli.any((m) => m['id'] == _modelloId) ? _modelloId : null,
        isExpanded: true,
        decoration: InputDecoration(
          labelText: 'Modello',
          helperText: modelli.isEmpty ? 'Nessun modello per questa fase: mostra tutti' : null,
        ),
        items: [
          for (final m in modelli)
            DropdownMenuItem(
              value: m['id'] as String,
              child: Text(m['titolo'] as String, overflow: TextOverflow.ellipsis),
            ),
        ],
        onChanged: (id) => setState(() => _modelloId = id),
      ),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        dense: true,
        controlAffinity: ListTileControlAffinity.leading,
        title: const Text('Mostra tutti i modelli, anche di altre fasi'),
        value: _tuttiIModelli,
        onChanged: (v) => setState(() => _tuttiIModelli = v ?? false),
      ),
      Row(children: [
        Expanded(
          child: DropdownButtonFormField<String>(
            key: ValueKey('codice-$_codiceId'),
            initialValue: _codiceId,
            isExpanded: true,
            decoration: InputDecoration(
              labelText: 'Codice dei contratti pubblici',
              helperText: _codiciDaTabella ? 'Predefinito: vigente alla data dell\'atto' : 'Predefinito: vigente alla data dell\'atto (elenco standard)',
            ),
            items: [
              for (final c in _codici)
                DropdownMenuItem(value: c['id'] as String, child: Text(c['nome'] as String)),
            ],
            onChanged: (id) => setState(() => _codiceId = id),
          ),
        ),
        const SizedBox(width: 12),
        TextButton.icon(
          onPressed: _sceltaData,
          icon: const Icon(Icons.event),
          label: Text(_dataAtto == null ? 'Data dell\'atto: oggi' : 'Data: ${formatData(isoData(_dataAtto!))}'),
        ),
      ]),
      if (_chiediCartella) ...[
        const SizedBox(height: 12),
        Text(_libero ? 'Cartella in cui salvare l\'atto' : 'Il contratto non ha una cartella: scegli dove salvare',
            style: tema.textTheme.titleSmall),
        if (_percorsi.isEmpty)
          Text('Nessun percorso dell\'archivio configurato (Archivi → Percorsi): l\'atto si potrà solo scaricare.',
              style: tema.textTheme.bodySmall)
        else
          Row(children: [
            Expanded(
              child: DropdownButtonFormField<String>(
                initialValue: _chiavePercorso,
                isExpanded: true,
                decoration: const InputDecoration(labelText: 'Percorso'),
                items: [
                  for (final p in _percorsi)
                    DropdownMenuItem(value: p['chiave'] as String, child: Text(p['etichetta'] as String)),
                ],
                onChanged: (v) {
                  setState(() => _chiavePercorso = v);
                  _aggiornaDestinazione();
                },
              ),
            ),
            const SizedBox(width: 12),
            Expanded(
              child: TextField(
                controller: _sottocartella,
                decoration: const InputDecoration(labelText: 'Sottocartella', hintText: 'es. 2026/Varie'),
                onChanged: (_) => _aggiornaDestinazione(),
              ),
            ),
          ]),
      ],
      const SizedBox(height: 12),
      ListTile(
        contentPadding: EdgeInsets.zero,
        leading: Icon(_destinazione != null ? Icons.folder : Icons.folder_off_outlined),
        title: Text(_destinazione ?? 'Cartella non ancora determinata'),
        subtitle: _destinazione == null && _motivo != null ? Text(_motivo!) : null,
      ),
      if (_errore != null) Text(_errore!, style: TextStyle(color: tema.colorScheme.error)),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Nuovo atto'),
      content: SizedBox(
        width: 620,
        child: _erroreCaricamento != null
            ? Text('$_erroreCaricamento')
            : !_caricato
                ? const LinearProgressIndicator()
                : SingleChildScrollView(child: _contenuto()),
      ),
      actions: [
        TextButton(onPressed: _inCorso ? null : () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(onPressed: !_caricato || _inCorso ? null : _crea, child: const Text('Crea')),
      ],
    );
  }
}
