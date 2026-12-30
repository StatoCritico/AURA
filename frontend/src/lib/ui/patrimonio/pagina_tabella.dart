import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../../stato/percorso.dart';
import '../comuni.dart';
import 'api_patrimonio.dart';
import 'griglia.dart';
import 'navigazione.dart';
import 'scheda_singola.dart';

/// Casella di selezione della categoria superiore in cima a una pagina (es. ambito e comune
/// per le sedi, sede per padiglioni e catasto).
class FiltroSuperiore {
  const FiltroSuperiore(this.campo, this.tabella, this.etichetta, {this.filtriVoci = const {}, this.dipendeDa}) : scelte = const {};

  /// Casella con voci fisse: valore del filtro → testo (es. in uso o in costruzione).
  const FiltroSuperiore.scelte(this.campo, this.etichetta, this.scelte)
      : tabella = '',
        filtriVoci = const {},
        dipendeDa = null;

  final Map<String, String> scelte;

  /// Colonna filtrata nella tabella della pagina (es. "ambito_id").
  final String campo;

  /// Tabella delle voci della casella (es. "ambiti").
  final String tabella;
  final String etichetta;

  /// Filtri delle voci (es. solo le sedi divise in padiglioni).
  final Map<String, String> filtriVoci;

  /// Le voci dipendono da un'altra casella (es. comuni dell'ambito scelto): campo di quella.
  final String? dipendeDa;
}

/// (26/12/2026) Sedi e padiglioni in costruzione stanno con gli altri: qui si cercano o si tolgono.
const filtroLavori = FiltroSuperiore.scelte('in_costruzione', 'Lavori', {'0': 'In uso', '1': 'In costruzione'});

/// Pagina di una tabella del Patrimonio: in alto una sola riga ([BarraSecondaria]) con le voci
/// del menu secondario della pagina ([schede], es. le sottopagine delle Sedi), le caselle della
/// categoria superiore, "Vai a scheda…" e le viste Elenco (griglia tipo foglio di calcolo) e
/// Scheda singola (si apre con «Vai a scheda», qui o nel menu del tasto destro). Con una riga selezionata
/// nell'elenco «Vai a scheda» apre direttamente la sua scheda; senza, chiede quale. Ascolta il
/// [NavigatorePatrimonio] per aprire una riga chiesta da un'altra pagina.
class PaginaTabella extends StatefulWidget {
  const PaginaTabella({
    super.key,
    required this.tabella,
    this.sottopagina,
    this.filtriSuperiori = const [],
    this.filtriFissi = const {},
    this.azioniScheda,
    this.schede = const [],
    this.controllerSchede,
    this.valoriNuove = const {},
    this.filtroObbligatorio,
    this.sopra,
  });

  final String tabella;

  /// Valori iniziali delle righe nuove, oltre a quelli delle caselle in alto (es. la materia di un'autorizzazione).
  final Map<String, String> valoriNuove;

  /// Casella da scegliere prima di caricare l'elenco (es. "sede_id" per i locali medici, che sono migliaia).
  final String? filtroObbligatorio;
  /// Riepilogo sopra la griglia nella vista Elenco, alto al più un terzo dello spazio.
  final Widget? sopra;

  /// Voci del menu secondario (a sinistra nella riga in alto) e il loro controller.
  final List<Scheda> schede;
  final TabController? controllerSchede;
  final String? sottopagina;
  final List<FiltroSuperiore> filtriSuperiori;

  /// Filtri della sottopagina (es. tipologia=terreno), non modificabili dall'utente.
  final Map<String, String> filtriFissi;
  final List<Widget> Function(BuildContext context, Map<String, dynamic> riga)? azioniScheda;

  @override
  State<PaginaTabella> createState() => _PaginaTabellaState();
}

class _PaginaTabellaState extends State<PaginaTabella> with SingleTickerProviderStateMixin {
  late final TabController _schede = TabController(length: 2, vsync: this, animationDuration: Duration.zero);
  late final ApiPatrimonio _ap = ApiPatrimonio(apiDi(context));
  late final NavigatorePatrimonio _nav;
  final Map<String, String> _scelti = {};
  final Map<String, List<Voce>> _voci = {};
  int? _id;
  int? _selezionata; // riga selezionata nell'elenco
  String? _colonna; // colonna della cella attiva: la sua casella si attiva nella scheda
  String _ricerca = ''; // casella «Cerca» dell'elenco: resta tornando dalla scheda singola
  bool _costruita = false;

  @override
  void initState() {
    super.initState();
    _nav = navigatoreDi(context);
    _nav.addListener(_ascolta);
    _ascolta();
    _costruita = true;
    for (final f in widget.filtriSuperiori) {
      _caricaVoci(f);
    }
  }

  @override
  void dispose() {
    _nav.removeListener(_ascolta);
    _schede.dispose();
    super.dispose();
  }

  void _ascolta() {
    final r = _nav.perMe(widget.tabella, sottopagina: widget.sottopagina);
    if (r == null) return;
    _nav.consuma(r);
    void applica() {
      _scelti
        ..clear()
        ..addAll({
          for (final f in widget.filtriSuperiori)
            if (r.filtri[f.campo] != null) f.campo: r.filtri[f.campo]!,
        });
      _id = r.id;
      _colonna = null;
    }

    if (_costruita) {
      setState(applica);
      for (final f in widget.filtriSuperiori) {
        _caricaVoci(f);
      }
    } else {
      applica();
    }
    _schede.index = r.id != null ? 1 : 0;
  }

  Future<void> _caricaVoci(FiltroSuperiore f) async {
    if (f.scelte.isNotEmpty) return;
    final filtri = {...f.filtriVoci};
    if (f.dipendeDa != null && (_scelti[f.dipendeDa!] ?? '').isNotEmpty) filtri[f.dipendeDa!] = _scelti[f.dipendeDa!]!;
    try {
      final voci = await _ap.voci(f.tabella, filtri: filtri);
      if (mounted) setState(() => _voci[f.campo] = voci);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Map<String, String> get _filtri => {
        ...widget.filtriFissi,
        for (final e in _scelti.entries)
          if (e.value.isNotEmpty) e.key: e.value,
      };

  void _scegli(FiltroSuperiore f, String? valore) {
    setState(() {
      _scelti[f.campo] = valore ?? '';
      for (final d in widget.filtriSuperiori.where((d) => d.dipendeDa == f.campo)) {
        _scelti.remove(d.campo);
      }
    });
    for (final d in widget.filtriSuperiori.where((d) => d.dipendeDa == f.campo)) {
      _caricaVoci(d);
    }
  }

  /// Con una riga selezionata nell'elenco: la sua scheda; altrimenti si chiede quale.
  bool get _direttaAllaScheda => _selezionata != null && _schede.index == 0;

  Future<void> _vaiAScheda() async {
    if (_direttaAllaScheda) {
      setState(() {
        _id = _selezionata;
        _colonna = null;
      });
      _schede.animateTo(1);
      return;
    }
    final nav = _nav;
    final scelta = await showDialog<(String, int)>(
      context: context,
      builder: (c) => PointerInterceptor(child: _VaiAScheda(ap: _ap, tabella: widget.tabella, id: _id)),
    );
    if (scelta != null) nav.vai(scelta.$1, id: scelta.$2);
  }

  Widget _conRiepilogo(Widget griglia) {
    final sopra = widget.sopra;
    if (sopra == null) return griglia;
    return LayoutBuilder(
      builder: (context, spazio) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        ConstrainedBox(
          constraints: BoxConstraints(maxHeight: spazio.maxHeight / 3),
          child: SingleChildScrollView(padding: const EdgeInsets.fromLTRB(12, 8, 12, 8), child: sopra),
        ),
        const Divider(height: 1),
        Expanded(child: griglia),
      ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    final manca = widget.filtriSuperiori
        .where((f) => f.campo == widget.filtroObbligatorio && (_scelti[f.campo] ?? '').isEmpty)
        .firstOrNull;
    final valoriNuove = <String, String>{
      ...widget.valoriNuove,
      for (final f in widget.filtriSuperiori)
        if (f.scelte.isEmpty && (_scelti[f.campo] ?? '').isNotEmpty)
          f.campo: _voci[f.campo]?.where((v) => '${v.id}' == _scelti[f.campo]).map((v) => v.etichetta).firstOrNull ?? '',
    };
    final filtri = [
      for (final f in widget.filtriSuperiori)
        TestoGuida(
          titolo: f.etichetta,
          testo: 'Categoria superiore: «${f.etichetta}» mostra solo le righe collegate alla voce scelta; «Tutti» '
              'toglie il filtro. Si può scrivere per cercare la voce.',
          child: DropdownMenu<String>(
            key: ValueKey('${f.campo}-${_scelti[f.campo]}-${_voci[f.campo]?.length}'),
            width: 210,
            initialSelection: _scelti[f.campo] ?? '',
            label: Text(f.etichetta),
            enableFilter: true,
            requestFocusOnTap: true,
            menuHeight: 360,
            textStyle: const TextStyle(fontSize: 13),
            inputDecorationTheme: const InputDecorationTheme(
              isDense: true,
              border: OutlineInputBorder(),
              contentPadding: EdgeInsets.symmetric(horizontal: 10, vertical: 8),
              constraints: BoxConstraints(maxHeight: 40),
            ),
            dropdownMenuEntries: [
              const DropdownMenuEntry(value: '', label: 'Tutti'),
              for (final v in f.scelte.entries) DropdownMenuEntry(value: v.key, label: v.value),
              for (final v in _voci[f.campo] ?? const <Voce>[]) DropdownMenuEntry(value: '${v.id}', label: v.etichetta),
            ],
            onSelected: (v) => _scegli(f, v),
          ),
        ),
    ];
    return ListenableBuilder(
      listenable: _schede,
      builder: (context, pagina) => SchedaNelPercorso(
        aperta: _schede.index == 1 ? _id : null,
        apri: (id) {
          setState(() {
            _id = id;
            _colonna = null;
          });
          _schede.animateTo(1);
          return true;
        },
        child: pagina!,
      ),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      ListenableBuilder(
        listenable: _schede,
        builder: (context, _) {
          final diretta = _direttaAllaScheda;
          final vai = diretta
              ? FilledButton.tonalIcon(
                  onPressed: _vaiAScheda, icon: const Icon(Icons.open_in_new), label: const Text('Vai a scheda'))
              : OutlinedButton.icon(
                  onPressed: _vaiAScheda, icon: const Icon(Icons.open_in_new), label: const Text('Vai a scheda…'));
          return BarraSecondaria(
            schede: widget.schede,
            controller: widget.controllerSchede,
            centro: [
              ...filtri,
              TestoGuida(
                titolo: 'Vai a scheda',
                testo: 'Con una riga selezionata nell\'elenco (clic sulla riga o sulla casella dell\'ID) apre '
                    'direttamente la sua scheda singola. Senza selezione chiede la pagina e l\'oggetto da aprire, '
                    'anche tra quelli collegati alla riga aperta (es. i padiglioni di una sede).',
                child: Tooltip(
                  message: diretta
                      ? 'Apre la scheda della riga selezionata (ID $_selezionata)'
                      : 'Scegli la pagina e l\'oggetto da aprire',
                  waitDuration: ritardoSuggerimento,
                  child: vai,
                ),
              ),
            ],
            viste: BarraSecondaria.visteElencoScheda,
            vista: _schede.index,
            onVista: _schede.animateTo,
          );
        },
      ),
      Expanded(
        child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
          if (manca != null)
            Center(child: Text('${manca.etichetta}: scegli una voce in alto per vedere l\'elenco'))
          else _conRiepilogo(
            GrigliaPatrimonio(
              tabella: widget.tabella,
              filtri: _filtri,
              valoriNuove: valoriNuove,
              pulsanteScheda: false, // è nella riga in alto
              onSelezione: (id) => setState(() => _selezionata = id),
              ricerca: _ricerca,
              onRicerca: (testo) => _ricerca = testo,
              onApri: (id, colonna) {
                setState(() {
                  _id = id;
                  _colonna = colonna;
                });
                _schede.animateTo(1);
              },
            ),
          ),
          SchedaSingola(
            tabella: widget.tabella,
            id: _id,
            filtri: _filtri,
            colonna: _colonna,
            onScegli: (id) => setState(() {
              _id = id;
              _colonna = null;
            }),
            azioni: widget.azioniScheda,
          ),
        ]),
      ),
    ]));
  }
}

/// "Vai a scheda…": si sceglie la pagina e l'oggetto; con una riga aperta si propongono gli
/// oggetti collegati (es. dalla sede i suoi padiglioni).
class _VaiAScheda extends StatefulWidget {
  const _VaiAScheda({required this.ap, required this.tabella, required this.id});

  final ApiPatrimonio ap;
  final String tabella;
  final int? id;

  @override
  State<_VaiAScheda> createState() => _VaiASchedaState();
}

class _VaiASchedaState extends State<_VaiAScheda> {
  late String _destinazione = titoliTabelle.keys.firstWhere((t) => t != widget.tabella);
  final _cerca = TextEditingController();
  bool _soloCollegati = true;
  String? _campoCollegamento;
  Future<List<Voce>>? _voci;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Future<void> _carica() async {
    final colonne = await widget.ap.colonne(_destinazione);
    final campo = colonne.where((c) => c.tipo == 'rif' && c.rif == widget.tabella).map((c) => c.campo).firstOrNull;
    if (!mounted) return;
    setState(() {
      _campoCollegamento = widget.id == null ? null : campo;
      _voci = widget.ap.voci(_destinazione,
          q: _cerca.text.trim(),
          filtri: {if (_campoCollegamento != null && _soloCollegati) _campoCollegamento!: '${widget.id}'});
    });
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: const Text('Vai a scheda…'),
      content: SizedBox(
        width: 520,
        height: 480,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          DropdownButtonFormField<String>(
            initialValue: _destinazione,
            decoration: const InputDecoration(labelText: 'Pagina'),
            items: [
              for (final e in titoliTabelle.entries)
                if (e.key != widget.tabella) DropdownMenuItem(value: e.key, child: Text(e.value.$2)),
            ],
            onChanged: (v) {
              _destinazione = v ?? _destinazione;
              _carica();
            },
          ),
          TextField(
            controller: _cerca,
            decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Cerca'),
            onSubmitted: (_) => _carica(),
          ),
          if (_campoCollegamento != null)
            CheckboxListTile(
              value: _soloCollegati,
              title: const Text('Solo quelli collegati alla riga aperta'),
              onChanged: (v) {
                _soloCollegati = v ?? true;
                _carica();
              },
            ),
          const SizedBox(height: 8),
          Expanded(
            child: _voci == null
                ? const SizedBox()
                : Caricamento<List<Voce>>(
                    future: _voci!,
                    riprova: _carica,
                    builder: (c, voci) => voci.isEmpty
                        ? const Center(child: Text('Nessun elemento'))
                        : ListView(children: [
                            for (final v in voci)
                              ListTile(
                                dense: true,
                                title: Text(v.etichetta),
                                trailing: const Icon(Icons.arrow_forward),
                                onTap: () => Navigator.pop(context, (_destinazione, v.id)),
                              ),
                          ]),
                  ),
          ),
        ]),
      ),
      actions: [TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla'))],
    );
  }
}
