import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:intl/intl.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import 'doppio_clic.dart';
import 'campi_scheda.dart';
import 'suggerimenti.dart';

export 'campi_scheda.dart' show SchedaCampi;

/// Vista doppia comune di AURA: **Elenco** (griglia con tutte le colonne, scorrimento
/// orizzontale, celle modificabili) e **Scheda** singola (doppio clic su una riga, o il
/// pulsante "Scheda"), con il passaggio alla riga precedente e successiva.
///
/// Usata dall'area contratti (contratti, operatori, tabelle di riferimento); pensata anche per
/// patrimonio (sedi). Uso minimo:
/// ```dart
/// TabellaScheda(
///   colonne: const [ColonnaTabella('nome', 'Nome', modificabile: true), ColonnaTabella('anno', 'Anno', tipo: TipoColonna.intero)],
///   righe: righe,
///   onSalvaCampo: (riga, campo, valore) => api.put('/x/${riga['id']}', {campo: valore}),
/// )
/// ```
/// [schedaBuilder] sostituisce la scheda predefinita ([SchedaCampi] con tutte le colonne): per
/// aggiungere schede annidate si usa [SchedaCampi] dentro la propria scheda.
///
/// In alto una sola riga compatta ([BarraSecondaria]): a sinistra le voci del menu secondario
/// della pagina ([schede] con [controllerSchede]), al centro [filtri], il numero di righe e
/// [azioni], a destra «Elenco» e «Scheda singola». Durante il caricamento ([caricamento],
/// [errore]) la riga resta e la tabella mostra l'attesa o l'errore. Le barre di scorrimento,
/// verticale e orizzontale, sono sempre visibili; la tabella occupa tutto lo spazio che ha.
///
/// Come Excel (richiesta dell'utente, 25/12/2026): un clic seleziona la riga e attiva la cella per scrivere; Invio, un'altra
/// cella o un clic fuori salvano da soli, Esc annulla. Scelte e sì/no si scrivono con il completamento ([ConSuggerimenti]).
/// Il doppio clic ([DoppioClic]) salva quello che si sta scrivendo e apre la scheda con attiva la casella della colonna.
/// [nuovo]: il pulsante per aggiungere una riga, in basso a destra, anche con la tabella vuota.

/// Tipo dei valori di una colonna: decide formato, allineamento e campo di modifica.
enum TipoColonna { testo, testoLungo, intero, importo, data, booleano, scelta }

class ColonnaTabella {
  const ColonnaTabella(
    this.campo,
    this.titolo, {
    this.tipo = TipoColonna.testo,
    this.larghezza = 160,
    this.modificabile = false,
    this.scelte,
    this.testo,
    this.nellaScheda = true,
    this.nellElenco = true,
  });

  /// Chiave del valore nella riga (Map) e campo inviato a [TabellaScheda.onSalvaCampo].
  final String campo;
  final String titolo;
  final TipoColonna tipo;
  final double larghezza;
  final bool modificabile;

  /// Per [TipoColonna.scelta]: (valore, etichetta).
  final List<(Object?, String)>? scelte;

  /// Testo da mostrare al posto del valore (es. il nome della voce collegata).
  final String Function(Map<String, dynamic> riga)? testo;

  final bool nellaScheda;
  final bool nellElenco;
}

final _importo = NumberFormat.currency(locale: 'it_IT', symbol: '€', decimalDigits: 2);

/// Il valore di [c] nella [riga] come testo.
String testoCella(ColonnaTabella c, Map<String, dynamic> riga) {
  if (c.testo != null) return c.testo!(riga);
  final v = riga[c.campo];
  if (v == null || v == '') return '';
  switch (c.tipo) {
    case TipoColonna.importo:
      return v is num ? _importo.format(v) : (num.tryParse('$v') != null ? _importo.format(num.parse('$v')) : '$v');
    case TipoColonna.data:
      return formatData(v);
    case TipoColonna.booleano:
      return v == true ? 'Sì' : 'No';
    case TipoColonna.scelta:
      for (final (valore, etichetta) in c.scelte ?? const <(Object?, String)>[]) {
        if (valore == v) return etichetta;
      }
      return '$v';
    default:
      return '$v';
  }
}

/// Il valore di [c] nella [riga] per il foglio di calcolo: numeri, date e sì/no veri, il resto come a video.
Object? valoreCella(ColonnaTabella c, Map<String, dynamic> riga) => c.testo != null
    ? testoCella(c, riga)
    : switch (c.tipo) {
        TipoColonna.importo || TipoColonna.intero => numero(riga[c.campo]) ?? riga[c.campo],
        TipoColonna.data || TipoColonna.booleano => riga[c.campo],
        _ => testoCella(c, riga),
      };

int _confronta(ColonnaTabella c, Map<String, dynamic> a, Map<String, dynamic> b) {
  final va = a[c.campo], vb = b[c.campo];
  if (c.testo == null && va is num && vb is num) return va.compareTo(vb);
  if (c.testo == null && va is bool && vb is bool) return (va ? 1 : 0) - (vb ? 1 : 0);
  return testoCella(c, a).toLowerCase().compareTo(testoCella(c, b).toLowerCase());
}

/// Salva un campo: riga, campo, nuovo valore. Può restituire la riga aggiornata dal server.
typedef SalvaCampo = Future<Map<String, dynamic>?> Function(Map<String, dynamic> riga, String campo, Object? valore);

class TabellaScheda extends StatefulWidget {
  const TabellaScheda({
    super.key,
    required this.colonne,
    required this.righe,
    this.onSalvaCampo,
    this.schedaBuilder,
    this.titoloScheda,
    this.chiave = 'id',
    this.vuota = 'Nessun elemento',
    this.onSelezione,
    this.azioni = const [],
    this.altezzaRiga = 40,
    this.schede = const [],
    this.controllerSchede,
    this.onTapScheda,
    this.filtri = const [],
    this.caricamento = false,
    this.errore,
    this.riprova,
    this.guida,
    this.titolo = 'tabella',
    this.scarica,
    this.solaConsultazione,
    this.nuovo,
  });

  /// Nome del foglio e del file di «Scarica».
  final String titolo;

  /// Pulsante «Nuovo», in basso a destra sotto l'elenco.
  final Widget? nuovo;

  /// Lo scaricamento quando le righe non sono tutte qui (elenco impaginato) o c'è un'esportazione del server;
  /// null: si scaricano le [righe], nell'ordine a video, con tutte le colonne.
  final Widget? scarica;

  /// Sola consultazione decisa da chi chiama (vale per «Scarica»); null: quella della scheda aperta.
  final bool? solaConsultazione;

  final List<ColonnaTabella> colonne;
  final List<Map<String, dynamic>> righe;

  /// null: tabella in sola lettura.
  final SalvaCampo? onSalvaCampo;

  /// Scheda singola personalizzata; [aggiorna] sostituisce la riga dopo una modifica.
  final Widget Function(BuildContext context, Map<String, dynamic> riga, void Function(Map<String, dynamic>) aggiorna)?
      schedaBuilder;

  final String Function(Map<String, dynamic> riga)? titoloScheda;
  final String chiave;
  final String vuota;

  /// Riga selezionata (null se nessuna): per i pulsanti della pagina (es. "Crea atto").
  final ValueChanged<Map<String, dynamic>?>? onSelezione;

  /// Pulsanti in più nella riga in alto, dopo i filtri e il numero di righe.
  final List<Widget> azioni;
  final double altezzaRiga;

  /// Voci del menu secondario della pagina (a sinistra nella riga in alto), con il loro
  /// controller (altrimenti il [DefaultTabController]) e [onTapScheda].
  final List<Scheda> schede;
  final TabController? controllerSchede;
  final ValueChanged<int>? onTapScheda;

  /// Caselle filtro della pagina, al centro della riga in alto.
  final List<Widget> filtri;

  /// Righe in caricamento: la riga in alto resta, al posto della tabella l'attesa.
  final bool caricamento;

  /// Errore del caricamento, con [riprova].
  final Object? errore;
  final VoidCallback? riprova;

  /// Guida della sezione per la modalità guida (altrimenti quella delle voci).
  final Guida? guida;

  @override
  State<TabellaScheda> createState() => _TabellaSchedaState();
}

class _TabellaSchedaState extends State<TabellaScheda> {
  late List<Map<String, dynamic>> _righe;
  Object? _selezionata; // chiave della riga selezionata
  bool _scheda = false;
  ColonnaTabella? _ordine;
  bool _crescente = true;
  final _orizzontale = ScrollController();
  final _verticale = ScrollController();
  final _doppioClic = DoppioClic();
  String? _colonna; // titolo della colonna del doppio clic
  _CampoInLineaState? _inScrittura; // la cella che si sta modificando

  @override
  void initState() {
    super.initState();
    _righe = [for (final r in widget.righe) Map<String, dynamic>.of(r)];
  }

  @override
  void didUpdateWidget(TabellaScheda vecchio) {
    super.didUpdateWidget(vecchio);
    if (!identical(vecchio.righe, widget.righe)) {
      _righe = [for (final r in widget.righe) Map<String, dynamic>.of(r)];
      if (_riga(_selezionata) == null) {
        _selezionata = null;
        _scheda = false;
      }
    }
  }

  @override
  void dispose() {
    _orizzontale.dispose();
    _verticale.dispose();
    super.dispose();
  }

  Map<String, dynamic>? _riga(Object? chiave) {
    if (chiave == null) return null;
    for (final r in _righe) {
      if (r[widget.chiave] == chiave) return r;
    }
    return null;
  }

  List<Map<String, dynamic>> get _ordinate {
    final o = _ordine;
    if (o == null) return _righe;
    final copia = [..._righe]..sort((a, b) => _crescente ? _confronta(o, a, b) : _confronta(o, b, a));
    return copia;
  }

  void _seleziona(Map<String, dynamic>? r, {bool apri = false}) {
    setState(() {
      _selezionata = r?[widget.chiave];
      if (apri && r != null) _scheda = true;
      if (r == null) _scheda = false;
    });
    widget.onSelezione?.call(r);
  }

  /// Rilascio del clic su una cella di [riga]: il primo clic seleziona e apre la [modifica] della cella (se c'è), il
  /// doppio clic salva e apre la scheda.
  Future<void> _rilascio(Map<String, dynamic> riga, ColonnaTabella colonna, PointerUpEvent e, VoidCallback? modifica) async {
    final doppio = _doppioClic.rilascio(e, () => riga[widget.chiave]);
    if (doppio == null) return;
    if (!doppio) {
      if (riga[widget.chiave] != _selezionata) _seleziona(riga);
      modifica?.call();
      return;
    }
    final aperta = _inScrittura;
    if (aperta != null && !await aperta.conferma()) return; // non salvato: si resta qui, con il motivo
    if (!mounted) return;
    _colonna = colonna.titolo;
    _seleziona(_riga(riga[widget.chiave]) ?? riga, apri: true);
  }

  void _vicina(Map<String, dynamic> r) {
    _colonna = null;
    _seleziona(r, apri: true);
  }

  void _aggiorna(Map<String, dynamic> nuova) {
    setState(() {
      final i = _righe.indexWhere((r) => r[widget.chiave] == nuova[widget.chiave]);
      if (i >= 0) _righe[i] = {..._righe[i], ...nuova};
    });
    final sel = _riga(_selezionata);
    if (sel != null) widget.onSelezione?.call(sel);
  }

  Future<bool> _salva(Map<String, dynamic> riga, String campo, Object? valore) async {
    final salva = widget.onSalvaCampo;
    if (salva == null) return false;
    try {
      final nuova = await salva(riga, campo, valore);
      _aggiorna(nuova ?? {widget.chiave: riga[widget.chiave], campo: valore});
      return true;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final selezionata = _riga(_selezionata);
    final Widget corpo;
    if (widget.errore != null) {
      corpo = Center(
        child: Column(mainAxisSize: MainAxisSize.min, children: [
          Semantics(liveRegion: true, child: Text('${widget.errore}', textAlign: TextAlign.center)),
          if (widget.riprova != null)
            TextButton.icon(onPressed: widget.riprova, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        ]),
      );
    } else if (widget.caricamento) {
      corpo = const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'));
    } else {
      corpo = _scheda && selezionata != null ? _vistaScheda(selezionata) : _griglia();
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      BarraSecondaria(
        schede: widget.schede,
        controller: widget.controllerSchede,
        onTap: widget.onTapScheda,
        guida: widget.guida,
        centro: [
          ...widget.filtri,
          if (!widget.caricamento && widget.errore == null)
            Text('${_righe.length} ${_righe.length == 1 ? 'riga' : 'righe'}', style: Theme.of(context).textTheme.bodySmall),
          ...widget.azioni,
          if (!widget.caricamento && widget.errore == null)
            widget.scarica ?? ScaricaTabella(
              titolo: widget.titolo,
              consultazione: widget.solaConsultazione,
              intestazioni: [for (final c in widget.colonne) c.titolo],
              righe: () => [for (final r in _ordinate) [for (final c in widget.colonne) valoreCella(c, r)]],
            ),
        ],
        viste: BarraSecondaria.visteElencoScheda,
        vista: _scheda && selezionata != null ? 1 : 0,
        visteAttive: [true, selezionata != null],
        onVista: (i) => setState(() {
          _scheda = i == 1;
          _colonna = null;
        }),
      ),
      Expanded(child: corpo),
      if (widget.nuovo != null && !(_scheda && selezionata != null))
        Padding(
          padding: const EdgeInsets.fromLTRB(8, 4, 8, 4),
          child: Align(alignment: Alignment.centerRight, child: widget.nuovo),
        ),
    ]);
  }

  // --- Scheda singola ------------------------------------------------------------------------

  Widget _vistaScheda(Map<String, dynamic> riga) {
    final ordinate = _ordinate;
    final i = ordinate.indexWhere((r) => r[widget.chiave] == riga[widget.chiave]);
    final titolo = widget.titoloScheda?.call(riga) ?? testoCella(widget.colonne.first, riga);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Material(
        color: Theme.of(context).colorScheme.surfaceContainerLow,
        child: Row(children: [
          IconButton(
            tooltip: 'Torna all\'elenco',
            icon: const Icon(Icons.arrow_back),
            onPressed: () => setState(() => _scheda = false),
          ),
          Expanded(
            child: Text(titolo, style: Theme.of(context).textTheme.titleMedium, overflow: TextOverflow.ellipsis),
          ),
          IconButton(
            tooltip: 'Precedente',
            icon: const Icon(Icons.chevron_left),
            onPressed: i > 0 ? () => _vicina(ordinate[i - 1]) : null,
          ),
          Text('${i + 1} / ${ordinate.length}'),
          IconButton(
            tooltip: 'Successiva',
            icon: const Icon(Icons.chevron_right),
            onPressed: i >= 0 && i < ordinate.length - 1 ? () => _vicina(ordinate[i + 1]) : null,
          ),
        ]),
      ),
      Expanded(
        // la chiave ricrea la scheda cambiando riga: niente campi della riga precedente
        child: CasellaAttiva(
          key: ValueKey(riga[widget.chiave]),
          etichetta: _colonna,
          child: widget.schedaBuilder?.call(context, riga, _aggiorna) ??
              SingleChildScrollView(
                padding: const EdgeInsets.all(16),
                child: SchedaCampi(
                  colonne: widget.colonne,
                  riga: riga,
                  // l'errore torna alla casella, che lo mostra sotto di sé
                  onSalvaCampo: widget.onSalvaCampo == null
                      ? null
                      : (r, c, v) async {
                          final nuova = await widget.onSalvaCampo!(r, c, v);
                          _aggiorna(nuova ?? {widget.chiave: r[widget.chiave], c: v});
                          return nuova;
                        },
                ),
              ),
        ),
      ),
    ]);
  }

  // --- Griglia -------------------------------------------------------------------------------

  static const _spessoreBarra = 14.0;

  Widget _griglia() {
    final colonne = [for (final c in widget.colonne) if (c.nellElenco) c];
    final larghezza = colonne.fold(0.0, (a, c) => a + c.larghezza);
    final righe = _ordinate;
    final tema = Theme.of(context);
    final bordo = BorderSide(color: tema.dividerColor);
    return LayoutBuilder(builder: (context, vincoli) {
      // spazio per la barra verticale, che sta sul bordo destro visibile sopra l'ultima colonna
      final totale = larghezza + _spessoreBarra < vincoli.maxWidth ? vincoli.maxWidth : larghezza + _spessoreBarra;
      final intestazione = Material(
        color: tema.colorScheme.surfaceContainerHigh,
        child: Row(children: [
          for (final c in colonne)
            InkWell(
              onTap: () => setState(() {
                if (_ordine == c) {
                  _crescente = !_crescente;
                } else {
                  _ordine = c;
                  _crescente = true;
                }
              }),
              child: Container(
                width: c.larghezza,
                height: 40,
                padding: const EdgeInsets.symmetric(horizontal: 8),
                alignment: Alignment.centerLeft,
                decoration: BoxDecoration(border: Border(right: bordo, bottom: bordo)),
                child: Row(children: [
                  Expanded(
                    child: Text(c.titolo, style: tema.textTheme.labelLarge, overflow: TextOverflow.ellipsis, maxLines: 1),
                  ),
                  if (_ordine == c) Icon(_crescente ? Icons.arrow_upward : Icons.arrow_downward, size: 14),
                ]),
              ),
            ),
        ]),
      );
      final elenco = righe.isEmpty
          ? Align(
              alignment: Alignment.topLeft,
              child: SizedBox(
                width: vincoli.maxWidth,
                child: Center(child: Padding(padding: const EdgeInsets.all(24), child: Text(widget.vuota))),
              ),
            )
          : ListView.builder(
              controller: _verticale,
              padding: const EdgeInsets.only(bottom: _spessoreBarra),
              itemCount: righe.length,
              itemExtent: widget.altezzaRiga,
              itemBuilder: (context, i) => _rigaGriglia(righe[i], colonne, i, bordo),
            );
      // barre sempre visibili (richiesta dell'utente del 30/11/2026): l'orizzontale in basso, la
      // verticale fuori dallo scorrimento orizzontale, così resta sul bordo destro visibile
      Widget tabella = Scrollbar(
        controller: _orizzontale,
        thumbVisibility: true,
        trackVisibility: true,
        notificationPredicate: (n) => n.depth == 0 && n.metrics.axis == Axis.horizontal,
        child: SingleChildScrollView(
          controller: _orizzontale,
          scrollDirection: Axis.horizontal,
          child: SizedBox(
            width: totale,
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [intestazione, Expanded(child: elenco)]),
          ),
        ),
      );
      if (righe.isNotEmpty) {
        tabella = Scrollbar(
          controller: _verticale,
          thumbVisibility: true,
          trackVisibility: true,
          notificationPredicate: (n) => n.depth == 1 && n.metrics.axis == Axis.vertical,
          child: tabella,
        );
      }
      // niente barre automatiche in più (desktop): bastano queste
      return ScrollConfiguration(behavior: ScrollConfiguration.of(context).copyWith(scrollbars: false), child: tabella);
    });
  }

  Widget _rigaGriglia(Map<String, dynamic> riga, List<ColonnaTabella> colonne, int i, BorderSide bordo) {
    final tema = Theme.of(context);
    final selezionata = riga[widget.chiave] == _selezionata;
    final colore = selezionata
        ? tema.colorScheme.primaryContainer
        : (i.isOdd ? tema.colorScheme.surfaceContainerLowest : null);
    // Material e non Container colorato: l'evidenziazione al passaggio del mouse (InkWell) si
    // disegna sul Material, e un Container colorato la nascondeva nelle righe a fondo alterno e
    // in quella selezionata (18/12/2026: «alcune celle si evidenziano, altre no»)
    return Material(
        color: colore ?? Colors.transparent,
        child: Row(children: [
          for (final c in colonne)
            Container(
              width: c.larghezza,
              decoration: BoxDecoration(border: Border(right: bordo, bottom: bordo)),
              child: _CellaGriglia(
                // chiave con il valore: la cella si ricrea quando il valore cambia
                key: ValueKey('${riga[widget.chiave]}|${c.campo}|${riga[c.campo]}'),
                colonna: c,
                riga: riga,
                modificabile: c.modificabile && widget.onSalvaCampo != null,
                onPressione: _doppioClic.pressione,
                onRilascio: (e, modifica) => _rilascio(riga, c, e, modifica),
                onScrittura: (campo, aperto) {
                  if (aperto) _inScrittura = campo;
                  if (!aperto && identical(_inScrittura, campo)) _inScrittura = null;
                },
                // da tastiera (Invio sulla cella): selezione della riga
                onTap: () {
                  if (riga[widget.chiave] != _selezionata) _seleziona(riga);
                },
                onSalva: (v) => _salva(riga, c.campo, v),
              ),
            ),
        ]),
    );
  }
}

/// Cella della griglia: testo; se modificabile, un clic la apre in modifica (Invio o uscita dal campo salvano, Esc
/// annulla). Clic e doppio clic li decide la tabella ([_TabellaSchedaState._rilascio]): la cella le passa pressione e
/// rilascio del puntatore, su tutta la sua area, anche mentre si scrive.
class _CellaGriglia extends StatefulWidget {
  const _CellaGriglia({
    super.key,
    required this.colonna,
    required this.riga,
    required this.modificabile,
    required this.onPressione,
    required this.onRilascio,
    required this.onScrittura,
    required this.onTap,
    required this.onSalva,
  });

  final ColonnaTabella colonna;
  final Map<String, dynamic> riga;
  final bool modificabile;
  final ValueChanged<PointerDownEvent> onPressione;

  /// Rilascio del clic, con la modifica della cella se è modificabile e non è già aperta.
  final void Function(PointerUpEvent e, VoidCallback? modifica) onRilascio;

  /// La casella che si apre o si chiude.
  final void Function(_CampoInLineaState campo, bool aperto) onScrittura;

  /// Attivazione da tastiera.
  final VoidCallback onTap;
  final Future<bool> Function(Object? valore) onSalva;

  @override
  State<_CellaGriglia> createState() => _CellaGrigliaState();
}

class _CellaGrigliaState extends State<_CellaGriglia> {
  bool _modifica = false;

  void _apri() {
    if (mounted && !_modifica) setState(() => _modifica = true);
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.colonna;
    final Widget contenuto;
    if (_modifica) {
      contenuto = _CampoInLinea(
        colonna: c,
        valore: widget.riga[c.campo],
        mostrato: testoCella(c, widget.riga),
        onStato: widget.onScrittura,
        onFine: (cambiato, valore) async {
          final riuscito = !cambiato || await widget.onSalva(valore);
          if (mounted) setState(() => _modifica = false);
          return riuscito;
        },
      );
    } else {
      final destra = c.tipo == TipoColonna.importo || c.tipo == TipoColonna.intero;
      final testo = testoCella(c, widget.riga);
      contenuto = InkWell(
        onTap: widget.onTap,
        mouseCursor: widget.modificabile ? SystemMouseCursors.text : SystemMouseCursors.basic,
        child: Tooltip(
          message: testo.length > 30 ? testo : '',
          waitDuration: const Duration(milliseconds: 600),
          child: Container(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            alignment: destra ? Alignment.centerRight : Alignment.centerLeft,
            child: Text(testo, maxLines: 1, overflow: TextOverflow.ellipsis),
          ),
        ),
      );
    }
    // Listener e non onTap/onDoubleTap dell'InkWell: il riconoscitore del doppio clic di Flutter
    // (300 ms) perdeva i doppi clic lenti del mouse ([DoppioClic]). L'InkWell resta per
    // l'evidenziazione e per la tastiera.
    return Listener(
      behavior: HitTestBehavior.opaque,
      onPointerDown: widget.onPressione,
      onPointerUp: (e) => widget.onRilascio(e, widget.modificabile && !_modifica ? _apri : null),
      child: contenuto,
    );
  }
}

/// Testo dei campi di modifica in linea -> valore per il server.
Object? valoreDaTesto(TipoColonna tipo, String testo) {
  final t = testo.trim();
  if (t.isEmpty) return null;
  switch (tipo) {
    case TipoColonna.intero:
      return int.tryParse(t) ?? (throw FormatException('Numero non valido: $t'));
    case TipoColonna.importo:
      // "1.234,56" o "1234.56"
      final normalizzato = t.contains(',') ? t.replaceAll('.', '').replaceAll(',', '.') : t;
      return num.tryParse(normalizzato.replaceAll(RegExp(r'[^\d.\-]'), '')) ?? (throw FormatException('Importo non valido: $t'));
    default:
      return t;
  }
}

String _testoPerModifica(TipoColonna tipo, Object? valore) {
  if (valore == null) return '';
  if (tipo == TipoColonna.importo && valore is num) {
    return valore.toStringAsFixed(2).replaceAll('.', ',');
  }
  return '$valore';
}

/// Le scelte di una colonna come (valore, etichetta); null se si scrive un testo.
List<(Object?, String)>? _scelteDi(ColonnaTabella c) => switch (c.tipo) {
      TipoColonna.booleano => const [(true, 'Sì'), (false, 'No')],
      TipoColonna.scelta => [for (final s in c.scelte ?? const <(Object?, String)>[]) if (s.$1 != null) s],
      _ => null,
    };

class _CampoInLinea extends StatefulWidget {
  const _CampoInLinea({required this.colonna, required this.valore, required this.mostrato, required this.onFine, required this.onStato});

  final ColonnaTabella colonna;
  final Object? valore;

  /// Il testo a video: con un valore vuoto può venire da un altro campo (es. l'oggetto dal titolo) e si parte da quello.
  final String mostrato;

  /// Falso se il salvataggio non è riuscito.
  final Future<bool> Function(bool cambiato, Object? valore) onFine;
  final void Function(_CampoInLineaState campo, bool aperto) onStato;

  @override
  State<_CampoInLinea> createState() => _CampoInLineaState();
}

class _CampoInLineaState extends State<_CampoInLinea> {
  late final _scelte = _scelteDi(widget.colonna);
  late final String _iniziale = _scelte != null
      ? (_scelte.where((s) => s.$1 == widget.valore).firstOrNull?.$2 ?? '')
      : widget.colonna.tipo == TipoColonna.data
          ? formatData(widget.valore)
          : switch (_testoPerModifica(widget.colonna.tipo, widget.valore)) {
              '' when widget.colonna.tipo == TipoColonna.testo || widget.colonna.tipo == TipoColonna.testoLungo => widget.mostrato,
              final t => t,
            };
  late final _testo = TextEditingController(text: _iniziale);
  final _fuoco = FocusNode();
  Future<bool>? _esito;
  bool _calendario = false; // finestra del calendario aperta: l'uscita dal campo non conta

  @override
  void initState() {
    super.initState();
    _fuoco.addListener(() {
      if (!_fuoco.hasFocus && !_calendario) conferma();
    });
    widget.onStato(this, true);
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (mounted) _fuoco.requestFocus();
    });
  }

  @override
  void dispose() {
    if (_esito == null) {
      // pagina cambiata mentre si scriveva: si salva lo stesso, a smontaggio finito
      final testo = _testo.text, salva = _salva;
      Timer.run(() => salva(testo));
    }
    widget.onStato(this, false);
    _testo.dispose();
    _fuoco.dispose();
    super.dispose();
  }

  /// Salva, una volta sola. Falso se il valore non va bene o il server lo rifiuta.
  Future<bool> conferma() => _esito ??= _salva(_testo.text);

  Future<bool> _salva(String testo) async {
    if (testo.trim() == _iniziale.trim()) return widget.onFine(false, null);
    final Object? valore;
    try {
      valore = _valore(testo.trim());
    } on FormatException catch (e) {
      if (mounted) mostraErrore(context, e.message);
      await widget.onFine(false, null);
      return false;
    }
    return widget.onFine(true, valore);
  }

  Object? _valore(String testo) {
    final scelte = _scelte;
    if (testo.isEmpty) return null;
    if (scelte != null) {
      final voce = voceIndicata([for (final s in scelte) s.$2], testo);
      if (voce == null) throw FormatException('«$testo» non è fra le voci di «${widget.colonna.titolo}»');
      return scelte.firstWhere((s) => s.$2 == voce).$1;
    }
    if (widget.colonna.tipo == TipoColonna.data) return isoDaTesto(testo);
    return valoreDaTesto(widget.colonna.tipo, testo);
  }

  Future<void> _scegliData() async {
    _calendario = true;
    DateTime? attuale;
    try {
      attuale = daIso(isoDaTesto(_testo.text));
    } on FormatException {
      attuale = null;
    }
    final d = await scegliData(context, attuale);
    _calendario = false;
    if (!mounted) return;
    if (d != null) _testo.text = formatData(isoData(d));
    await conferma();
  }

  @override
  Widget build(BuildContext context) {
    final c = widget.colonna;
    final lungo = c.tipo == TipoColonna.testoLungo;
    Widget campo = TextField(
      controller: _testo,
      focusNode: _fuoco,
      // testo lungo: gli a capo già scritti restano, Alt+Invio ne aggiunge uno
      maxLines: lungo ? null : 1,
      expands: lungo,
      textAlign: c.tipo == TipoColonna.importo || c.tipo == TipoColonna.intero ? TextAlign.right : TextAlign.left,
      decoration: InputDecoration(
        isDense: true,
        border: const OutlineInputBorder(),
        contentPadding: const EdgeInsets.all(8),
        hintText: c.tipo == TipoColonna.data ? 'gg/mm/aaaa' : null,
        suffixIconConstraints: const BoxConstraints(maxWidth: 30, maxHeight: 30),
        suffixIcon: c.tipo == TipoColonna.data
            ? InkWell(
                onTapDown: (_) => _calendario = true, // prima che il campo perda il fuoco
                onTap: _scegliData,
                child: const Tooltip(message: 'Calendario', child: Icon(Icons.calendar_today_outlined, size: 16)),
              )
            : null,
      ),
      onSubmitted: (_) => conferma(),
    );
    final scelte = _scelte;
    if (scelte != null) {
      final voci = [for (final s in scelte) s.$2];
      campo = ConSuggerimenti(
        controller: _testo,
        fuoco: _fuoco,
        chiuso: true,
        cerca: (q) => filtraVoci(voci, q),
        onScelta: (_) => conferma(),
        child: campo,
      );
    }
    return CallbackShortcuts(
      bindings: {
        const SingleActivator(LogicalKeyboardKey.escape): () => _esito ??= widget.onFine(false, null),
        if (lungo) const SingleActivator(LogicalKeyboardKey.enter): conferma,
        if (lungo)
          const SingleActivator(LogicalKeyboardKey.enter, alt: true): () {
            final s = _testo.selection, t = _testo.text;
            final i = s.isValid ? s.start : t.length, f = s.isValid ? s.end : t.length;
            _testo.value = TextEditingValue(text: t.replaceRange(i, f, '\n'), selection: TextSelection.collapsed(offset: i + 1));
          },
      },
      child: campo,
    );
  }
}
