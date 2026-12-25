import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'prezzari_comune.dart';
import 'prezzari_importa.dart';
import 'prezzari_ricerca.dart';

/// Nuovi prezzi di un contratto: gli elenchi, le voci e la loro analisi.
class NuoviPrezzi extends StatefulWidget {
  const NuoviPrezzi({super.key, required this.stato});

  final StatoPrezzari stato;

  @override
  State<NuoviPrezzi> createState() => _NuoviPrezziState();
}

class _NuoviPrezziState extends State<NuoviPrezzi> {
  int? _contratto;
  String? _elenco;
  List<Dati>? _voci;
  Object? _errore;

  Iterable<Dati> get _elenchi => (widget.stato.prezzari ?? const <Dati>[]).where((p) => p['tipo'] == 'nuovi_prezzi' && p['contratto_id'] == _contratto);

  Future<void> _carica() async {
    final id = _elenco;
    if (id == null) return;
    try {
      final r = await widget.stato.api.get('$basePrezzari/voci', query: {'prezzario': id, 'n': '100'}) as Dati;
      if (mounted && id == _elenco) {
        setState(() {
          _voci = (r['voci'] as List).cast<Dati>();
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _nuovoElenco(ContrattoScelto contratto) async {
    final fatto = await showDialog<bool>(
        context: context,
        builder: (_) => FinestraDati(
            stato: widget.stato, prezzario: {'nome': 'Nuovi prezzi ${contratto.contratto?['codice'] ?? ''}'.trim(), 'tipo': 'nuovi_prezzi'}, contratto: contratto));
    if (fatto == true) await widget.stato.carica();
  }

  Future<void> _analisi([Dati? v]) async {
    final api = widget.stato.api;
    try {
      final intera = v == null ? null : await api.get('$basePrezzari/voci/${v['id']}') as Dati;
      final parametri = await api.get('$basePrezzari/analisi/parametri', query: {'contratto_id': '$_contratto'}) as Dati;
      if (!mounted) return;
      final fatto = await showDialog<bool>(
          context: context,
          barrierDismissible: false,
          builder: (_) => FinestraAnalisi(stato: widget.stato, prezzarioId: _elenco!, voce: intera, parametri: parametri));
      if (fatto == true) await Future.wait([_carica(), widget.stato.carica()]);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _aMano() async {
    if (await showDialog<bool>(context: context, builder: (_) => ModificaVoce(stato: widget.stato, prezzarioId: _elenco!)) == true) {
      await Future.wait([_carica(), widget.stato.carica()]);
    }
  }

  Future<void> _documento(Dati v, String formato) async {
    try {
      final b = await widget.stato.api.getBytes('$basePrezzari/voci/${v['id']}/analisi/documento', query: {'formato': formato});
      widget.stato.scarica(b, 'analisi_${'${v['codice']}'.replaceAll(RegExp(r'[^\w.-]+'), '_')}.$formato');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _apri(Dati v) async {
    if (await showDialog<bool>(context: context, builder: (_) => FinestraVoce(stato: widget.stato, id: v['id'] as int)) == true) await _carica();
  }

  @override
  Widget build(BuildContext context) {
    final contratto = context.watch<ContrattoScelto>();
    _contratto = contratto.id;
    final elenchi = _elenchi.toList();
    if (!elenchi.any((p) => p['id'] == _elenco)) {
      _elenco = elenchi.firstOrNull?['id'] as String?;
      _voci = null;
      if (_elenco != null) WidgetsBinding.instance.addPostFrameCallback((_) => mounted ? _carica() : null);
    }
    final testi = Theme.of(context).textTheme;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Text(
          'Un prezzo che manca nel contratto si prende dal prezzario; se non c\'è, si ricava da un\'analisi in contraddittorio fra direttore dei lavori ed esecutore, '
          'approvata dal RUP (d.lgs. 36/2023, allegato II.14, art. 5, commi 7 e 8).',
          style: testi.bodySmall),
      const SizedBox(height: 12),
      Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.center, children: [
        const SceltaContratto(),
        if (elenchi.length > 1)
          SceltaPrezzario(
              stato: widget.stato,
              valore: _elenco,
              etichetta: 'Elenco dei nuovi prezzi',
              filtro: (p) => p['tipo'] == 'nuovi_prezzi' && p['contratto_id'] == _contratto,
              cambia: (v) {
                setState(() {
                  _elenco = v;
                  _voci = null;
                });
                _carica();
              }),
        if (_contratto != null && _elenco == null)
          AzioneModifica(child: FilledButton.icon(onPressed: () => _nuovoElenco(contratto), icon: const Icon(Icons.add), label: const Text('Crea l\'elenco dei nuovi prezzi'))),
        if (_elenco != null) ...[
          AzioneModifica(
              child: FilledButton.icon(
                  key: const ValueKey('nuova-analisi'), onPressed: _analisi, icon: const Icon(Icons.functions), label: const Text('Nuova analisi'))),
          AzioneModifica(child: OutlinedButton(onPressed: _aMano, child: const Text('Voce senza analisi'))),
          AzioneModifica(
            child: PopupMenuButton<String>(
              onSelected: (f) => esportaPrezzario(context, widget.stato, widget.stato.conId(_elenco)!, f),
              itemBuilder: (_) => [for (final f in formatiUscita.entries) PopupMenuItem(value: f.key, child: Text(f.value))],
              child: const Padding(
                  padding: EdgeInsets.all(8),
                  child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(Icons.download_outlined, size: 20), SizedBox(width: 6), Text('Esporta l\'elenco')])),
            ),
          ),
        ],
      ]),
      const SizedBox(height: 12),
      if (_contratto == null) const Text('Scegli un contratto per vedere i suoi nuovi prezzi.'),
      if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      if (_elenco != null && _voci == null && _errore == null) const LinearProgressIndicator(),
      if (_voci?.isEmpty ?? false) const Text('Nessun nuovo prezzo in questo elenco.'),
      if (_voci?.isNotEmpty ?? false)
        Align(alignment: Alignment.centerLeft, child: ScaricaTabella.mappe(titolo: 'Nuovi prezzi', elenco: _voci!, colonne: colonneVoci)),
      for (final v in _voci ?? const <Dati>[])
        Card(
          child: ListTile(
            title: Text('${v['codice']} · ${prezzo(v['prezzo'])} €/${v['um'] ?? '–'}'),
            subtitle: Text('${v['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
            onTap: () => _apri(v),
            trailing: v['ha_analisi'] == true
                ? AzioneModifica(
                    child: PopupMenuButton<String>(
                      tooltip: 'Analisi',
                      icon: const Icon(Icons.functions),
                      onSelected: (a) => a == 'apri' ? _analisi(v) : _documento(v, a),
                      itemBuilder: (_) => const [
                        PopupMenuItem(value: 'apri', child: Text('Apri l\'analisi')),
                        PopupMenuItem(value: 'pdf', child: Text('Documento PDF')),
                        PopupMenuItem(value: 'xlsx', child: Text('Documento Excel')),
                      ],
                    ),
                  )
                : AzioneModifica(child: TextButton(onPressed: () => _analisi(v), child: const Text('Analizza'))),
          ),
        ),
      if ((_voci?.length ?? 0) == 100) const Text('Sono mostrate le prime 100 voci: le altre si trovano in «Cerca voci».'),
    ]);
  }
}

class _Riga {
  _Riga(this.tipo, [Dati d = const {}])
      : codice = '${d['codice'] ?? ''}',
        fonte = '${d['fonte'] ?? ''}',
        descrizione = TextEditingController(text: '${d['descrizione'] ?? ''}'),
        um = TextEditingController(text: '${d['um'] ?? ''}'),
        quantita = TextEditingController(text: numero(d['quantita'])),
        prezzoUnitario = TextEditingController(text: d['prezzo'] == null ? '' : prezzo(d['prezzo']));

  String tipo, codice, fonte;
  final TextEditingController descrizione, um, quantita, prezzoUnitario;

  List<TextEditingController> get controllori => [descrizione, um, quantita, prezzoUnitario];
  bool get vuota => controllori.every((c) => c.text.trim().isEmpty);

  Dati json() => {
        'tipo': tipo, 'codice': codice, 'fonte': fonte, 'descrizione': descrizione.text.trim(), 'um': um.text.trim(), //
        'quantita': numeroApi(quantita.text), 'prezzo': numeroApi(prezzoUnitario.text),
      };
}

/// Analisi di un nuovo prezzo: righe di costo, percentuali, risultato calcolato dall'API a ogni modifica.
class FinestraAnalisi extends StatefulWidget {
  const FinestraAnalisi({super.key, required this.stato, required this.prezzarioId, required this.parametri, this.voce});

  final StatoPrezzari stato;
  final String prezzarioId;
  final Dati parametri;
  final Dati? voce;

  @override
  State<FinestraAnalisi> createState() => _FinestraAnalisiState();
}

class _FinestraAnalisiState extends State<FinestraAnalisi> {
  late final Dati _a = (widget.voce?['analisi'] as Dati?) ?? const {};
  late final _codice = TextEditingController(text: '${widget.voce?['codice'] ?? ''}');
  late final _descrizione = TextEditingController(text: '${widget.voce?['descrizione'] ?? ''}');
  late final _um = TextEditingController(text: '${widget.voce?['um'] ?? ''}');
  late final _spese = TextEditingController(text: numero(_a['spese_percento'] ?? widget.parametri['spese_percento']));
  late final _utile = TextEditingController(text: numero(_a['di_sicurezza'] == true ? widget.parametri['utile_percento'] : _a['utile_percento'] ?? widget.parametri['utile_percento']));
  late final _motivazione = TextEditingController(text: '${_a['motivazione'] ?? ''}');
  late final _fonte = TextEditingController(text: '${_a['fonte_percentuali'] ?? ''}');
  late bool _sicurezza = _a['di_sicurezza'] == true;
  late final List<_Riga> _righe = [
    for (final r in ((_a['righe'] as List?) ?? const []).cast<Dati>()) _Riga('${r['tipo']}', r),
    if (_a.isEmpty) ...[_Riga('manodopera'), _Riga('materiali')],
  ];
  final List<TextEditingController> _tolti = [];
  late final Map<String, String> _tipi = (widget.parametri['tipi'] as Map).cast<String, String>();
  Timer? _attesa;
  Dati? _calcolo;
  String? _errore, _manca;
  bool _lavoro = false;
  int _giro = 0;

  @override
  void initState() {
    super.initState();
    if (_a.isNotEmpty) _calcola();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    super.dispose();
  }

  Dati get _dati => {
        'righe': [for (final r in _righe) if (!r.vuota) r.json()],
        'spese_percento': numeroApiONull(_spese.text), 'utile_percento': _sicurezza ? null : numeroApiONull(_utile.text), 'di_sicurezza': _sicurezza,
        'motivazione': vuoto(_motivazione.text), 'fonte_percentuali': vuoto(_fonte.text), //
      };

  void _cambia([String? _]) {
    _attesa?.cancel();
    _attesa = Timer(const Duration(milliseconds: 500), _calcola);
  }

  Future<void> _calcola() async {
    final giro = ++_giro;
    try {
      final r = await widget.stato.api.post('$basePrezzari/analisi/calcola', _dati) as Dati;
      if (mounted && giro == _giro) {
        setState(() {
          _calcolo = r;
          _manca = null;
        });
      }
    } catch (e) {
      if (mounted && giro == _giro) {
        setState(() {
          _calcolo = null;
          _manca = '$e';
        });
      }
    }
  }

  Future<void> _dalPrezzario(_Riga r) async {
    final v = await showDialog<Dati>(
      context: context,
      builder: (c) => Dialog(
        insetPadding: const EdgeInsets.all(12),
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 900, maxHeight: 800),
          child: Column(children: [
            Row(children: [
              const SizedBox(width: 16),
              Expanded(child: Text('Tocca la voce da usare', style: Theme.of(c).textTheme.titleMedium)),
              IconButton(icon: const Icon(Icons.close), tooltip: 'Chiudi', onPressed: () => Navigator.pop(c)),
            ]),
            Expanded(child: RicercaVoci(stato: widget.stato, scegli: (v) => Navigator.pop(c, v))),
          ]),
        ),
      ),
    );
    if (v == null || !mounted) return;
    setState(() {
      r.codice = '${v['codice']}';
      r.fonte = '${v['prezzario'] ?? ''}';
      r.descrizione.text = '${v['descrizione']}'.replaceAll('\n', ' ');
      r.um.text = '${v['um'] ?? ''}';
      r.prezzoUnitario.text = v['prezzo'] == null ? '' : prezzo(v['prezzo']);
    });
    _cambia();
  }

  Future<void> _salva() async {
    if (_codice.text.trim().isEmpty || _descrizione.text.trim().isEmpty || _um.text.trim().isEmpty) {
      return setState(() => _errore = 'Servono il codice, la descrizione e l\'unità di misura');
    }
    final dati = {
      ..._dati, 'prezzario_id': widget.prezzarioId, 'voce_id': widget.voce?['id'], 'codice': _codice.text.trim(), 'descrizione': _descrizione.text.trim(), //
      'um': _um.text.trim(), 'capitolo': widget.voce?['capitolo'],
    };
    if (await salvaDallaFinestra(context, () => widget.stato.api.post('$basePrezzari/analisi', dati), (e, l) => setState(() {
              _errore = e;
              _lavoro = l;
            })) && mounted) {
      Navigator.pop(context, true);
    }
  }

  @override
  Widget build(BuildContext context) {
    final testi = Theme.of(context).textTheme;
    final k = _calcolo;
    return LiberaAllaFine(
      [_codice, _descrizione, _um, _spese, _utile, _motivazione, _fonte, for (final r in _righe) ...r.controllori, ..._tolti],
      child: FinestraLarga(
        titolo: 'Analisi di un nuovo prezzo',
        azioni: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
              key: const ValueKey('salva-analisi'),
              onPressed: _lavoro || k == null ? null : _salva,
              child: Text(k == null ? 'Salva' : 'Salva a ${prezzo(k['prezzo'])} €')),
        ],
        child: Padding(
          padding: const EdgeInsets.only(top: 6),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Wrap(spacing: 12, runSpacing: 12, children: [
              Casella(_codice, 'Codice', larghezza: 200, suggerimento: 'NP.01'),
              Casella(_um, 'Unità di misura', larghezza: 170),
              Casella(_descrizione, 'Descrizione', larghezza: 940, righe: 5),
            ]),
            for (final t in _tipi.entries) ..._gruppo(t.key, t.value, testi),
            const Divider(height: 28),
            Wrap(spacing: 12, runSpacing: 12, crossAxisAlignment: WrapCrossAlignment.start, children: [
              Casella(_spese, 'Spese generali %',
                  larghezza: 220, cambia: _cambia, aiuto: 'Fra ${numero(widget.parametri['spese_minime'])} e ${numero(widget.parametri['spese_massime'])}: usa quella del prezzario di riferimento'),
              if (!_sicurezza) Casella(_utile, 'Utile d\'impresa %', larghezza: 180, cambia: _cambia, aiuto: 'Sul costo più le spese generali'),
              FilterChip(
                  label: const Text('Costo della sicurezza (senza utile)'),
                  selected: _sicurezza,
                  onSelected: (v) {
                    setState(() => _sicurezza = v);
                    _cambia();
                  }),
            ]),
            const SizedBox(height: 4),
            Text('${widget.parametri['fonte']}.', style: testi.bodySmall),
            const SizedBox(height: 12),
            if (k != null) _risultato(k, testi) else if (_manca != null) Text(_manca!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            const SizedBox(height: 12),
            Wrap(spacing: 12, runSpacing: 12, children: [
              Casella(_motivazione, 'Perché serve un nuovo prezzo', larghezza: 460, righe: 4),
              Casella(_fonte, 'Da dove vengono le percentuali', larghezza: 460, righe: 2, suggerimento: 'Prezzario e pagina, o capitolato'),
            ]),
            if (_errore != null) Text(_errore!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ]),
        ),
      ),
    );
  }

  Widget _risultato(Dati k, TextTheme testi) => Card(
        margin: EdgeInsets.zero,
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final (t, v) in [
              ('Costo tecnico', k['costo']), ('Spese generali ${numero(k['spese_percento'])}%', k['spese']), //
              if (!_sicurezza) ('Utile ${numero(k['utile_percento'])}%', k['utile']), ('Arrotondamento', k['arrotondamento']),
            ])
              Row(children: [Expanded(child: Text(t)), Text('${prezzo(v)} €')]),
            const Divider(),
            Row(children: [Expanded(child: Text('Prezzo', style: testi.titleMedium)), Text('${prezzo(k['prezzo'])} €', key: const ValueKey('prezzo-analisi'), style: testi.titleMedium)]),
            Text('Manodopera ${numero(k['manodopera'])}% del prezzo (${numero(k['manodopera_su_costo'])}% del costo tecnico)', style: testi.bodySmall),
            for (final a in (k['avvisi'] as List)) Text('$a', style: TextStyle(color: Theme.of(context).colorScheme.error)),
          ]),
        ),
      );

  List<Widget> _gruppo(String tipo, String nome, TextTheme testi) => [
        const SizedBox(height: 16),
        Row(children: [
          Expanded(child: Text(nome, style: testi.titleSmall)),
          TextButton.icon(onPressed: () => setState(() => _righe.add(_Riga(tipo))), icon: const Icon(Icons.add), label: const Text('Riga')),
        ]),
        for (final r in _righe)
          if (r.tipo == tipo)
            Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Wrap(key: ObjectKey(r), spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Casella(r.descrizione, r.codice.isEmpty ? 'Descrizione' : 'Descrizione (${r.codice})', larghezza: 380, righe: 2, cambia: _cambia),
                Casella(r.um, 'U.M.', larghezza: 80, cambia: _cambia),
                Casella(r.quantita, 'Quantità', larghezza: 110, cambia: _cambia),
                Casella(r.prezzoUnitario, 'Prezzo', larghezza: 110, cambia: _cambia),
                IconButton(icon: const Icon(Icons.menu_book_outlined), tooltip: 'Prendi dal prezzario', onPressed: () => _dalPrezzario(r)),
                IconButton(
                    icon: const Icon(Icons.delete_outline),
                    tooltip: 'Togli la riga',
                    onPressed: () {
                      _tolti.addAll(r.controllori);
                      setState(() => _righe.remove(r));
                      _cambia();
                    }),
              ]),
            ),
      ];
}
