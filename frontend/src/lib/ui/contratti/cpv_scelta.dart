import 'package:flutter/material.dart';

import '../comuni.dart';
import 'cpv_api.dart';

/// Campo del codice CPV con l'assistenza di AURA (20/12/2026): mostra il codice scelto con la
/// descrizione e il percorso nell'albero (divisione › gruppo › …), l'avviso ANAC se la divisione non è
/// coerente con la natura della prestazione, e apre il dialogo di scelta con tre schede:
/// «Proposte di AURA» (4-5 codici con motivo, dalla callback [suggerimenti]), «Cerca» (per parole o per
/// codice, filtrata per natura) e «Albero» (divisione → gruppo → classe → categoria → sottocategoria).
/// Divisioni, gruppi, classi e codici «-0» restano visibili ma non si possono scegliere.
/// Quando c'è già un codice scelto (o [posizione], l'ultimo scelto, anche fra i secondari) il dialogo
/// si apre sull'«Albero» posizionato lì: ramo aperto, voce evidenziata e visibile (19/12/2026).
///
/// [suggerimenti]: la chiamata che produce le proposte (es. l'endpoint della proposta di affidamento,
/// che compone oggetto, motivazione e preventivi); restituisce le mappe di `SuggerimentoCpv.come_dict()`.
class CampoCpv extends StatefulWidget {
  const CampoCpv(
      {super.key, required this.valore, this.natura, required this.onChanged, this.suggerimenti, this.rapidi, this.posizione,
       this.abilitato = true, this.etichetta = 'Codice CPV', this.aiuto, this.errore}); // fmt: skip

  final String? valore;
  final String? natura;
  final void Function(String? codice) onChanged;

  /// false: il codice si vede ma non si cambia.
  final bool abilitato;
  final String etichetta;
  final String? aiuto;
  final String? errore;
  final Future<List<Map>> Function()? suggerimenti;

  /// Le proposte della sola ricerca nel vocabolario: arrivano subito, intanto il modello linguistico le affina.
  final Future<List<Map>> Function()? rapidi;

  /// Dove riaprire l'albero (l'ultimo codice scelto); se manca, il codice del campo.
  final String? posizione;

  @override
  State<CampoCpv> createState() => _CampoCpvState();
}

class _CampoCpvState extends State<CampoCpv> {
  Map<String, dynamic>? _dettaglio;
  String? _caricato;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    _caricaDettaglio();
  }

  @override
  void didUpdateWidget(CampoCpv vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.valore != widget.valore) _caricaDettaglio();
  }

  Future<void> _caricaDettaglio() async {
    final codice = widget.valore;
    if (codice == null || codice.isEmpty) {
      setState(() {
        _dettaglio = null;
        _caricato = null;
        _errore = null;
      });
      return;
    }
    if (_caricato == codice) return;
    _caricato = codice;
    try {
      final d = await CpvApi(apiDi(context)).dettaglio(codice);
      if (mounted && _caricato == codice) {
        setState(() {
          _dettaglio = d;
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted && _caricato == codice) {
        setState(() {
          _dettaglio = null;
          _errore = e;
        });
      }
    }
  }

  Future<void> _scegli() async {
    final scelto = await mostraSceltaCpv(context,
        natura: widget.natura,
        valore: widget.valore,
        suggerimenti: widget.suggerimenti,
        rapidi: widget.rapidi,
        posizione: widget.posizione ?? widget.valore);
    if (scelto != null && scelto != widget.valore) widget.onChanged(scelto);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final codice = widget.valore;
    final d = _dettaglio;
    final avvisi = <String>[
      if (d != null && d['proponibile'] != true) 'Codice non selezionabile: ${d['non_proponibile'] ?? 'raggruppamento'}.',
      if (codice != null && codice.isNotEmpty && !coerenteCpv(codice, widget.natura))
        'La divisione ${codice.substring(0, 2)} non è della natura «${etichetteNaturaCpv[widget.natura]}»: '
            'verificare la coerenza con l\'oggetto (ANAC).',
      if (_errore != null) 'Codice non trovato nel vocabolario.',
    ];
    return InputDecorator(
      decoration: InputDecoration(
        labelText: widget.etichetta,
        helperText: widget.aiuto != null ? widget.aiuto : codice == null ? 'Scegliere il codice con «Scegli»: AURA propone i più probabili' : null,
        errorText: widget.errore == null && avvisi.isEmpty ? null : [?widget.errore, ...avvisi].join(' '),
        errorMaxLines: 4,
        suffixIcon: !widget.abilitato ? null : Row(mainAxisSize: MainAxisSize.min, children: [
          if (codice != null)
            IconButton(tooltip: 'Togli il codice', icon: const Icon(Icons.clear), onPressed: () => widget.onChanged(null)),
          TextButton.icon(onPressed: _scegli, icon: const Icon(Icons.account_tree_outlined), label: const Text('Scegli')),
        ]),
      ),
      child: codice == null
          ? Text('Nessun codice', style: TextStyle(color: tema.hintColor))
          : Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              SelectableText('${d?['codice'] ?? codice}  ${d?['descrizione'] ?? ''}',
                  style: const TextStyle(fontWeight: FontWeight.w600)),
              if (d != null) PercorsoCpv(percorso: (d['percorso'] as List? ?? const []).cast<Map>(), senzaUltimo: true),
            ]),
    );
  }
}

/// Il percorso nell'albero: divisione › gruppo › classe › … (sempre visibile, ANAC).
class PercorsoCpv extends StatelessWidget {
  const PercorsoCpv({super.key, required this.percorso, this.senzaUltimo = false});

  final List<Map> percorso;
  final bool senzaUltimo;

  @override
  Widget build(BuildContext context) {
    final pezzi = senzaUltimo && percorso.isNotEmpty ? percorso.sublist(0, percorso.length - 1) : percorso;
    if (pezzi.isEmpty) return const SizedBox.shrink();
    return Text(
      pezzi.map((p) => '${(p['codice'] as String).substring(0, 8).replaceFirst(RegExp(r'0+$'), '')} ${p['descrizione']}').join(' › '),
      style: Theme.of(context).textTheme.bodySmall,
    );
  }
}

/// Apre il dialogo di scelta: restituisce il codice scelto («45331000-6») o null se annullato.
/// Con [posizione] (l'ultimo codice scelto) si apre sull'albero posizionato su quel codice.
Future<String?> mostraSceltaCpv(BuildContext context,
        {String? natura, String? valore, Future<List<Map>> Function()? suggerimenti, Future<List<Map>> Function()? rapidi, String? posizione}) =>
    showDialog<String>(
      context: context,
      builder: (c) => DialogoCpv(natura: natura, valore: valore, suggerimenti: suggerimenti, rapidi: rapidi, posizione: posizione),
    );

class DialogoCpv extends StatefulWidget {
  const DialogoCpv({super.key, this.natura, this.valore, this.suggerimenti, this.rapidi, this.posizione});

  final String? natura;
  final String? valore;
  final Future<List<Map>> Function()? suggerimenti;
  final Future<List<Map>> Function()? rapidi;

  /// L'ultimo codice scelto: l'albero riparte con il suo ramo aperto e la voce evidenziata.
  final String? posizione;

  @override
  State<DialogoCpv> createState() => _DialogoCpvState();
}

class _DialogoCpvState extends State<DialogoCpv> {
  Future<List<Map>>? _proposte;
  bool _affina = false; // il modello linguistico sta ancora lavorando
  List<Map>? _affinate; // pronte: si mostrano con un pulsante, l'elenco non cambia sotto il cursore
  int _giro = 0;

  // Cerca
  final _testo = TextEditingController();
  Future<List<Map<String, dynamic>>>? _risultati;
  late bool _soloNatura = widget.natura != null;

  // Albero: la catena dei nodi aperti (null = le divisioni)
  final List<Map<String, dynamic>> _aperti = [];
  late Future<Map<String, dynamic>> _figli;
  // l'ultimo codice scelto, evidenziato nell'albero e portato in vista una volta
  String? _evidenziato;
  final _chiaveEvidenziato = GlobalKey();
  bool _daMostrare = false;

  CpvApi get _api => CpvApi(apiDi(context));

  bool get _posizionato => (widget.posizione ?? '').isNotEmpty;

  @override
  void initState() {
    super.initState();
    if (widget.suggerimenti != null) _proposte = _chiedi();
    _figli = _posizionato ? _posiziona(widget.posizione!) : _caricaFigli();
  }

  /// Le proposte: con [DialogoCpv.rapidi] quelle del vocabolario, e intanto si chiedono quelle affinate.
  Future<List<Map>> _chiedi() {
    final rapidi = widget.rapidi;
    if (rapidi == null) return widget.suggerimenti!();
    final giro = ++_giro;
    _affina = true;
    _affinate = null;
    widget.suggerimenti!().then<List<Map>?>((l) => l, onError: (_) => null).then((l) {
      if (!mounted || giro != _giro) return;
      setState(() {
        _affina = false;
        _affinate = l == null || l.isEmpty || !l.any((x) => x['fonte'] == 'modello') ? null : l;
      });
    });
    return rapidi();
  }

  void _mostraAffinate() {
    final l = _affinate!;
    setState(() {
      _affinate = null;
      _proposte = Future.value(l);
    });
  }

  /// Apre i rami dalla divisione fino al padre di [codice] (percorso del dettaglio) e ne carica i figli,
  /// con [codice] evidenziato. Se il codice non si trova, l'albero parte dalle divisioni.
  Future<Map<String, dynamic>> _posiziona(String codice) async {
    final api = _api;
    try {
      final d = await api.dettaglio(codice);
      final percorso = (d['percorso'] as List? ?? const []).cast<Map>();
      _aperti
        ..clear()
        ..addAll([
          for (final n in percorso.take(percorso.isEmpty ? 0 : percorso.length - 1))
            {'codice': n['codice'], 'descrizione': n['descrizione']},
        ]);
      _evidenziato = '${d['codice'] ?? codice}';
      _daMostrare = true;
    } catch (_) {
      _aperti.clear();
    }
    if (mounted) setState(() {}); // la barra del percorso
    return api.albero(padre: _aperti.isEmpty ? null : _aperti.last['codice'] as String, natura: widget.natura);
  }

  void _mostraEvidenziato() {
    if (!_daMostrare) return;
    _daMostrare = false;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final c = _chiaveEvidenziato.currentContext;
      if (c != null) Scrollable.ensureVisible(c, alignment: 0.3);
    });
  }

  @override
  void dispose() {
    _testo.dispose();
    super.dispose();
  }

  Future<Map<String, dynamic>> _caricaFigli() =>
      CpvApi(apiDi(context)).albero(padre: _aperti.isEmpty ? null : _aperti.last['codice'] as String, natura: widget.natura);

  void _apri(Map<String, dynamic>? nodo, {int? finoA}) {
    setState(() {
      if (finoA != null) {
        _aperti.removeRange(finoA, _aperti.length);
      } else if (nodo != null) {
        _aperti.add(nodo);
      }
      _figli = _caricaFigli();
    });
  }

  void _ricalcola() {
    final proposte = _chiedi();
    setState(() {
      _proposte = proposte;
    });
  }

  void _cerca() {
    final q = _testo.text.trim();
    if (q.length < 2) return;
    final risultati = _api.cerca(q, natura: _soloNatura ? widget.natura : null);
    setState(() {
      _risultati = risultati;
    });
  }

  Future<void> _scegli(Map voce) async {
    if (voce['proponibile'] == false) return;
    final codice = voce['codice'] as String;
    if (!coerenteCpv(codice, widget.natura)) {
      final ok = await conferma(context, 'Codice di un\'altra natura',
          'La divisione ${codice.substring(0, 2)} non è della natura «${etichetteNaturaCpv[widget.natura]}». '
          'Sceglierlo solo se è davvero coerente con l\'oggetto del contratto (comunicato ANAC del 9/5/2023).');
      if (!ok) return;
    }
    if (mounted) Navigator.pop(context, codice);
  }

  @override
  Widget build(BuildContext context) {
    final natura = widget.natura;
    return Dialog(
      insetPadding: const EdgeInsets.all(24),
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 900, maxHeight: 760),
        child: DefaultTabController(
          length: 3,
          initialIndex: _posizionato ? 2 : (widget.suggerimenti == null ? 1 : 0),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 20, 24, 0),
              child: Text('Scelta del codice CPV${natura != null ? ' – ${etichetteNaturaCpv[natura]}' : ''}',
                  style: Theme.of(context).textTheme.titleLarge),
            ),
            const TabBar(tabs: [
              Tab(icon: Icon(Icons.auto_awesome, size: 18), text: 'Proposte di AURA'),
              Tab(icon: Icon(Icons.search, size: 18), text: 'Cerca'),
              Tab(icon: Icon(Icons.account_tree_outlined, size: 18), text: 'Albero'),
            ]),
            Expanded(child: TabBarView(children: [_schedaProposte(), _schedaCerca(), _schedaAlbero()])),
            Padding(
              padding: const EdgeInsets.fromLTRB(24, 8, 24, 0),
              child: Text(avvisoAnacCpv, style: Theme.of(context).textTheme.bodySmall),
            ),
            Padding(
              padding: const EdgeInsets.all(12),
              child: Row(mainAxisAlignment: MainAxisAlignment.end, children: [
                TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
              ]),
            ),
          ]),
        ),
      ),
    );
  }

  Widget _schedaProposte() {
    final proposte = _proposte;
    if (proposte == null) {
      return const Center(
        child: Padding(
          padding: EdgeInsets.all(24),
          child: Text('Le proposte di AURA si calcolano dal testo dell\'affidamento: qui non è disponibile. '
              'Usare «Cerca» o «Albero».'),
        ),
      );
    }
    return Caricamento<List<Map>>(
      future: proposte,
      riprova: _ricalcola,
      builder: (context, lista) {
        if (lista.isEmpty) {
          return const Center(child: Text('Nessuna proposta: aggiungere dettagli all\'oggetto o usare «Cerca».'));
        }
        return ListView(padding: const EdgeInsets.all(12), children: [
          Row(mainAxisAlignment: MainAxisAlignment.end, children: [
            if (_affina) ...[
              const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)),
              const SizedBox(width: 8),
              const Expanded(child: Text('Puoi già scegliere: AURA sta affinando le proposte')),
            ] else if (_affinate != null)
              Expanded(
                child: Align(
                  alignment: Alignment.centerLeft,
                  child: FilledButton.tonalIcon(
                    key: const Key('mostra-affinate'),
                    onPressed: _mostraAffinate,
                    icon: const Icon(Icons.auto_awesome, size: 18),
                    label: const Text('Mostra le proposte affinate da AURA'),
                  ),
                ),
              ),
            TextButton.icon(onPressed: _ricalcola, icon: const Icon(Icons.refresh), label: const Text('Ricalcola')),
          ]),
          for (final p in lista) _proposta(p),
        ]);
      },
    );
  }

  Widget _proposta(Map p) {
    final tema = Theme.of(context);
    final parole = (p['parole'] as List? ?? const []).cast<String>();
    final punteggio = (p['punteggio'] as num?)?.toDouble() ?? 0;
    final scelto = p['codice'] == widget.valore;
    return Card(
      color: scelto ? tema.colorScheme.secondaryContainer : null,
      child: ListTile(
        isThreeLine: true,
        title: Text('${p['codice']}  ${p['descrizione']}', style: const TextStyle(fontWeight: FontWeight.w600)),
        subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          PercorsoCpv(percorso: (p['percorso'] as List? ?? const []).cast<Map>(), senzaUltimo: true),
          const SizedBox(height: 4),
          Text('${p['motivo'] ?? ''}'),
          if (parole.isNotEmpty)
            Wrap(spacing: 4, runSpacing: 4, children: [
              for (final x in parole)
                Chip(label: Text(x), visualDensity: VisualDensity.compact, materialTapTargetSize: MaterialTapTargetSize.shrinkWrap),
            ]),
          const SizedBox(height: 4),
          Semantics(
            label: 'Pertinenza ${(punteggio * 100).round()}%',
            child: LinearProgressIndicator(value: punteggio.clamp(0, 1)),
          ),
        ]),
        trailing: FilledButton(onPressed: () => _scegli(p), child: const Text('Scegli')),
      ),
    );
  }

  Widget _schedaCerca() {
    final natura = widget.natura;
    return Padding(
      padding: const EdgeInsets.all(12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Row(children: [
          Expanded(
            child: TextField(
              controller: _testo,
              autofocus: widget.suggerimenti == null,
              decoration: const InputDecoration(
                labelText: 'Parola chiave o codice',
                helperText: 'es. «impianti elettrici» o «4531»; meglio provare più parole (ANAC)',
                prefixIcon: Icon(Icons.search),
              ),
              onSubmitted: (_) => _cerca(),
            ),
          ),
          const SizedBox(width: 8),
          FilledButton(onPressed: _cerca, child: const Text('Cerca')),
        ]),
        if (natura != null)
          SwitchListTile(
            dense: true,
            contentPadding: EdgeInsets.zero,
            title: Text('Solo codici della natura «${etichetteNaturaCpv[natura]}»'),
            value: _soloNatura,
            onChanged: (v) {
              setState(() => _soloNatura = v);
              _cerca();
            },
          ),
        Expanded(
          child: _risultati == null
              ? const Center(child: Text('Scrivere almeno due lettere e premere «Cerca».'))
              : Caricamento<List<Map<String, dynamic>>>(
                  future: _risultati!,
                  riprova: _cerca,
                  builder: (context, lista) => lista.isEmpty
                      ? const Center(child: Text('Nessun codice trovato: provare con un\'altra parola.'))
                      : ListView(children: [for (final r in lista) _voce(r, conPercorso: true)]),
                ),
        ),
      ]),
    );
  }

  Widget _schedaAlbero() {
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
        child: Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
          TextButton(onPressed: _aperti.isEmpty ? null : () => _apri(null, finoA: 0), child: const Text('Divisioni')),
          for (var i = 0; i < _aperti.length; i++) ...[
            const Icon(Icons.chevron_right, size: 18),
            TextButton(
              onPressed: i == _aperti.length - 1 ? null : () => _apri(null, finoA: i + 1),
              child: Text('${(_aperti[i]['codice'] as String).substring(0, 8).replaceFirst(RegExp(r'0+$'), '')} '
                  '${_aperti[i]['descrizione']}'),
            ),
          ],
        ]),
      ),
      Expanded(
        child: Caricamento<Map<String, dynamic>>(
          future: _figli,
          riprova: () => _apri(null),
          builder: (context, dati) {
            final figli = (dati['figli'] as List).cast<Map<String, dynamic>>();
            final padre = dati['padre'] as Map<String, dynamic>?;
            if (figli.any((f) => f['codice'] == _evidenziato)) _mostraEvidenziato();
            // tutte le voci costruite (non pigro): la voce evidenziata si porta in vista con ensureVisible
            return SingleChildScrollView(
              padding: const EdgeInsets.symmetric(horizontal: 12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                if (padre != null && padre['proponibile'] == true)
                  ListTile(
                    leading: const Icon(Icons.subdirectory_arrow_left),
                    title: Text('Scegli «${padre['codice']} ${padre['descrizione']}»'),
                    onTap: () => _scegli(padre),
                  ),
                for (final f in figli) _voce(f, apribile: true),
              ]),
            );
          },
        ),
      ),
    ]);
  }

  /// Una voce dell'albero o della ricerca: i codici non proponibili sono in grigio, con il motivo.
  Widget _voce(Map<String, dynamic> v, {bool conPercorso = false, bool apribile = false}) {
    final tema = Theme.of(context);
    final proponibile = v['proponibile'] == true;
    final coerente = v['coerente'] != false;
    final figli = (v['figli'] as num?)?.toInt() ?? 0;
    final percorso = (v['percorso'] as List? ?? const []).cast<Map>();
    final evidenziato = apribile && v['codice'] == _evidenziato;
    return ListTile(
      key: evidenziato ? _chiaveEvidenziato : null,
      dense: true,
      selected: evidenziato,
      selectedTileColor: evidenziato ? tema.colorScheme.primaryContainer.withValues(alpha: 0.5) : null,
      enabled: proponibile || (apribile && figli > 0),
      leading: Tooltip(
        message: '${v['livello_nome'] ?? ''}${proponibile ? '' : ' – ${v['non_proponibile'] ?? 'non selezionabile'}'}',
        child: Icon(proponibile ? Icons.check_circle_outline : Icons.folder_outlined,
            color: proponibile ? (coerente ? tema.colorScheme.primary : Colors.orange.shade800) : tema.disabledColor),
      ),
      title: Text('${v['codice']}  ${v['descrizione']}',
          style: TextStyle(color: proponibile ? null : tema.disabledColor)),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        if (conPercorso && percorso.isNotEmpty) PercorsoCpv(percorso: percorso, senzaUltimo: true),
        if (!proponibile) Text('Non selezionabile: ${v['non_proponibile'] ?? 'raggruppamento'}', style: tema.textTheme.bodySmall),
        if (proponibile && !coerente)
          Text('Altra natura: verificare la coerenza con l\'oggetto',
              style: tema.textTheme.bodySmall?.copyWith(color: Colors.orange.shade800)),
      ]),
      trailing: Row(mainAxisSize: MainAxisSize.min, children: [
        if (proponibile) TextButton(onPressed: () => _scegli(v), child: const Text('Scegli')),
        if (apribile && figli > 0)
          IconButton(tooltip: 'Apri ($figli)', icon: const Icon(Icons.chevron_right), onPressed: () => _apri(v)),
      ]),
      onTap: apribile && figli > 0 ? () => _apri(v) : (proponibile ? () => _scegli(v) : null),
    );
  }
}
