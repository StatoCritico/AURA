import 'dart:async';

import 'package:flutter/material.dart';

import '../atti/gruppi_fasi.dart';
import '../comuni.dart';
import 'cerca_modelli.dart';

/// "Nuovo atto" (AURA): per un contratto o libero, con modello, fase, codice dei contratti
/// (predefinito: quello vigente alla data dell'atto, o oggi) e cartella di salvataggio.
///
/// Per un contratto il documento andrà in `<cartella del contratto>/<sottocartella della fase>`;
/// per l'atto libero (o un contratto senza cartella) si sceglie un percorso dell'archivio e una
/// sottocartella. Con una fase scelta il modello si sceglie in una casella a discesa fra quelli della
/// fase; senza fase si cerca per parole fra tutti e il modello porta con sé la sua fase (23/12/2026).
/// Restituisce la bozza creata (dettaglio dell'API) o null.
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

  /// Chi può dichiarare per il contratto (RUP, DEC o DL, CSE) e chi è stato scelto; null = lo decide AURA (chi crea
  /// l'atto, se è uno di loro, altrimenti il RUP).
  List<Map<String, dynamic>> _dichiaranti = [];
  String? _dichiarante;
  DateTime? _dataAtto;
  String? _chiavePercorso;
  final _sottocartella = TextEditingController();
  bool _tuttiIModelli = false;

  /// La fase scelta è quella predefinita del modello, non dell'utente: si resta nella ricerca per parole.
  bool _faseDalModello = false;

  /// Modello scelto con la ricerca: cambiando poi la fase resta scelto, anche se non è di quella fase.
  bool _modelloDaRicerca = false;
  final _cercaModello = TextEditingController();
  final _fuocoModello = FocusNode();

  /// Ultima sottocartella proposta dalla fase: si sostituisce solo se l'utente non l'ha cambiata.
  String _sottocartellaProposta = '';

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
    _cercaModello.dispose();
    _fuocoModello.dispose();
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
        await _caricaDichiaranti();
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

  /// Per le dichiarazioni di conflitto di interessi si può scegliere chi dichiara, se sono più persone.
  Future<void> _caricaDichiaranti() async {
    _dichiarante = null;
    _dichiaranti = [];
    final id = _contrattoId;
    if (id == null) return;
    try {
      final r = await apiDi(context).get('/api/v1/atti/dichiaranti', query: {'contratto_id': id}) as List;
      if (id == _contrattoId) _dichiaranti = r.cast<Map<String, dynamic>>();
    } catch (_) {
      _dichiaranti = []; // il dichiarante si sceglie nell'atto
    }
  }

  bool get _scegliDichiarante => _contratto != null && _modello?['dichiarante'] == true && _dichiaranti.length > 1;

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

  Map<String, dynamic>? get _modello => _modelli.where((m) => m['id'] == _modelloId).firstOrNull;

  /// Senza una fase scelta dall'utente il modello si cerca per parole.
  bool get _ricercaLibera => _faseId == null || _faseDalModello;

  /// Modelli adatti a fase e tipo di contratto (classificazione del modello; liste vuote =
  /// adatto a tutto), a meno di "mostra tutti".
  List<Map<String, dynamic>> get _modelliAdatti {
    if (_tuttiIModelli) return _modelli;
    final codiceFase = _ricercaLibera ? null : _fase?['codice'];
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

  /// Per l'atto libero (o un contratto senza cartella) si propone la sottocartella della fase, senza
  /// toccare quella scritta dall'utente.
  void _proponiSottocartella() {
    if (!_chiediCartella) return;
    final attuale = _sottocartella.text.trim();
    if (attuale.isNotEmpty && attuale != _sottocartellaProposta) return;
    _sottocartellaProposta = _fase?['nome_sottocartella'] as String? ?? '';
    _sottocartella.text = _sottocartellaProposta;
  }

  /// Fase scelta dall'utente: il modello passa alla casella a discesa.
  void _sceltaFase(String? id) {
    if (id == null) return;
    setState(() {
      _faseId = id;
      _faseDalModello = false;
      if (!_modelloDaRicerca) _togliModelloNonAdatto();
      _proponiSottocartella();
    });
    _aggiornaDestinazione();
  }

  /// Senza fase si torna alla ricerca per parole. Tolta la fase portata dal modello, il modello resta.
  void _togliFase() {
    setState(() {
      if (!_faseDalModello) _scordaModello();
      _faseId = null;
      _faseDalModello = false;
      _proponiSottocartella();
    });
    _aggiornaDestinazione();
  }

  /// Modello scelto con la ricerca: porta con sé la sua fase (la prima della classificazione).
  void _sceltoDallaRicerca(Map<String, dynamic> m) {
    setState(() {
      _modelloId = m['id'] as String;
      _modelloDaRicerca = true;
      _errore = null;
      final f = fasePredefinita(m, _fasi);
      _faseId = f?['id'] as String?;
      _faseDalModello = f != null;
      _proponiSottocartella();
    });
    _aggiornaDestinazione();
  }

  /// Il testo cercato è cambiato dopo una scelta: il modello (e la fase che aveva portato) non vale più.
  void _cambiatoTesto(String testo) {
    if (_modelloId == null || testo == _modello?['titolo']) return;
    setState(() {
      _scordaModello(ancheTesto: false);
      _proponiSottocartella();
    });
    _aggiornaDestinazione();
  }

  void _scordaModello({bool ancheTesto = true}) {
    _modelloId = null;
    _modelloDaRicerca = false;
    if (ancheTesto) _cercaModello.clear();
    if (_faseDalModello) {
      _faseId = null;
      _faseDalModello = false;
    }
  }

  void _togliModelloNonAdatto() {
    if (_modelloId != null && !_modelliAdatti.any((m) => m['id'] == _modelloId)) _scordaModello();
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
      if (_scegliDichiarante) 'dichiarante': ?_dichiarante,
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

  /// Fase scelta: casella a discesa con i suoi modelli.
  Widget _modelloDellaFase() {
    final adatti = _modelliAdatti;
    // il modello trovato con la ricerca resta fra le voci anche se è di un'altra fase
    final estraneo = _modello != null && !adatti.any((m) => m['id'] == _modelloId) ? _modello : null;
    final modelli = [?estraneo, ...adatti];
    return DropdownButtonFormField<String>(
      key: ValueKey('modello-$_faseId-$_modelloId-${modelli.length}'),
      initialValue: _modelloId,
      isExpanded: true,
      decoration: InputDecoration(
        labelText: 'Modello',
        helperText: estraneo != null
            ? 'Questo modello di norma si usa in un\'altra fase'
            : modelli.isEmpty
                ? 'Nessun modello per questa fase: mostra tutti'
                : null,
      ),
      items: [
        for (final m in modelli)
          DropdownMenuItem(
            value: m['id'] as String,
            child: Text(m['titolo'] as String, overflow: TextOverflow.ellipsis),
          ),
      ],
      onChanged: (id) => setState(() {
        _modelloId = id;
        _modelloDaRicerca = false;
      }),
    );
  }

  /// Nessuna fase scelta: si scrive e si vedono i modelli correlati alle parole.
  Widget _modelloPerParole() {
    return LayoutBuilder(
      builder: (context, vincoli) => RawAutocomplete<Map<String, dynamic>>(
        textEditingController: _cercaModello,
        focusNode: _fuocoModello,
        displayStringForOption: (m) => m['titolo'] as String,
        // con un modello già scelto si rivedono tutti, non solo quello
        optionsBuilder: (v) =>
            cercaModelli(_modelloId != null && v.text == _modello?['titolo'] ? '' : v.text, _modelliAdatti, _fasi),
        onSelected: _sceltoDallaRicerca,
        fieldViewBuilder: (context, controller, fuoco, invia) => TextField(
          key: const Key('cerca-modello'),
          controller: controller,
          focusNode: fuoco,
          decoration: InputDecoration(
            labelText: 'Modello',
            hintText: 'Scrivi una o più parole, es. verbale consegna',
            prefixIcon: const Icon(Icons.search),
            suffixIcon: controller.text.isEmpty
                ? null
                : IconButton(
                    icon: const Icon(Icons.clear),
                    tooltip: 'Togli il modello',
                    onPressed: () {
                      controller.clear();
                      _cambiatoTesto('');
                      setState(() {});
                      fuoco.requestFocus();
                    },
                  ),
            helperText: _modelloId == null && controller.text.trim().isNotEmpty
                ? cercaModelli(controller.text, _modelliAdatti, _fasi).isEmpty
                    ? 'Nessun modello con queste parole'
                    : 'Scegli il modello dall\'elenco'
                : null,
          ),
          onChanged: (v) {
            _cambiatoTesto(v);
            setState(() {}); // aiuto e pulsante seguono il testo
          },
          onSubmitted: (_) => invia(),
        ),
        optionsViewBuilder: (context, scegli, opzioni) => Align(
          alignment: AlignmentDirectional.topStart,
          child: Material(
            elevation: 4,
            child: ConstrainedBox(
              constraints: BoxConstraints(maxHeight: 320, maxWidth: vincoli.maxWidth),
              child: ListView.builder(
                padding: EdgeInsets.zero,
                shrinkWrap: true,
                itemCount: opzioni.length,
                itemBuilder: (context, i) {
                  final m = opzioni.elementAt(i);
                  final fase = fasePredefinita(m, _fasi);
                  final evidente = AutocompleteHighlightedOption.of(context) == i;
                  return ListTile(
                    key: Key('modello-trovato-${m['id']}'),
                    dense: true,
                    selected: evidente,
                    title: Text(m['titolo'] as String),
                    subtitle: Text(fase == null ? 'Nessuna fase predefinita' : 'Fase ${fase['codice']} ${fase['nome']}'),
                    onTap: () => scegli(m),
                  );
                },
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _contenuto() {
    final tema = Theme.of(context);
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
          setState(() {
            _libero = s.first;
            _togliModelloNonAdatto();
            _proponiSottocartella();
          });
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
              _togliModelloNonAdatto();
              _proponiSottocartella();
            });
            await _caricaOrdini();
            await _caricaDichiaranti();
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
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Expanded(
          child: DropdownButtonFormField<String>(
            key: ValueKey('fase-$_faseId'),
            initialValue: _faseId,
            isExpanded: true,
            decoration: InputDecoration(
              labelText: 'Fase',
              helperMaxLines: 2,
              helperText: _faseDalModello
                  ? 'Predefinita del modello: si può cambiare'
                  : _faseId == null
                      ? 'Facoltativa: senza fase il modello si cerca per parole e porta con sé la sua'
                      : null,
            ),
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
        ),
        if (_faseId != null)
          IconButton(
            key: const Key('togli-fase'),
            icon: const Icon(Icons.clear),
            tooltip: 'Togli la fase',
            onPressed: _togliFase,
          ),
      ]),
      const SizedBox(height: 12),
      _ricercaLibera ? _modelloPerParole() : _modelloDellaFase(),
      if (_scegliDichiarante) ...[
        const SizedBox(height: 12),
        DropdownButtonFormField<String?>(
          key: ValueKey('dichiarante-$_contrattoId'),
          initialValue: _dichiarante,
          isExpanded: true,
          decoration: const InputDecoration(
            labelText: 'Chi dichiara',
            helperText: 'Ruoli e dati di chi firma saranno già compilati nell\'atto',
          ),
          items: [
            const DropdownMenuItem<String?>(value: null, child: Text('Automatico: tu, se sei fra i dichiaranti, o il RUP')),
            for (final d in _dichiaranti)
              DropdownMenuItem<String?>(
                value: d['sigla'] as String,
                child: Text('${(d['sigla'] as String).replaceAll('-', ' e ')} – ${d['nome']}', overflow: TextOverflow.ellipsis),
              ),
          ],
          onChanged: (v) => setState(() => _dichiarante = v),
        ),
      ],
      // senza fase la casella serve solo per il tipo di contratto
      if (!_ricercaLibera || _contratto != null)
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          dense: true,
          controlAffinity: ListTileControlAffinity.leading,
          title: Text(_ricercaLibera
              ? 'Cerca anche fra i modelli per altri tipi di contratto'
              : 'Mostra tutti i modelli, anche di altre fasi'),
          value: _tuttiIModelli,
          onChanged: (v) => setState(() {
            _tuttiIModelli = v ?? false;
            if (!_modelloDaRicerca) _togliModelloNonAdatto();
          }),
        ),
      const SizedBox(height: 12),
      // su una riga sua: il nome del codice si legge per intero
      DropdownButtonFormField<String>(
        key: ValueKey('codice-$_codiceId'),
        initialValue: _codiceId,
        isExpanded: true,
        itemHeight: null, // i nomi lunghi vanno a capo nell'elenco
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
      Align(
        alignment: AlignmentDirectional.centerStart,
        child: TextButton.icon(
          onPressed: _sceltaData,
          icon: const Icon(Icons.event),
          label: Text(_dataAtto == null ? 'Data dell\'atto: oggi' : 'Data: ${formatData(isoData(_dataAtto!))}'),
        ),
      ),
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
        width: 920, // su schermi più stretti la finestra si adatta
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
