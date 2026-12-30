import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../util/scelta_file.dart';
import '../../util/trascina.dart';
import '../comuni.dart';
import 'modelli.dart';

/// La richiesta di una macro all'utente (progettazione/aura_macro.md): un dato, una scelta, un file, una conferma o un passo da fare
/// a mano. [onRisposta] riceve il valore nel formato dell'API (null: lasciata vuota).
class ModuloRichiesta extends StatefulWidget {
  const ModuloRichiesta({
    super.key,
    required this.richiesta,
    required this.onRisposta,
    this.onVediPagina,
    this.carica,
    this.attiva = true,
    this.scegli = scegliFiles,
  });

  final RichiestaMacro richiesta;
  final ValueChanged<Object?> onRisposta;

  /// Sul telefono il riquadro copre la pagina: per i passi da fare a mano bisogna vederla.
  final VoidCallback? onVediPagina;

  /// Carica un file e restituisce il suo codice.
  final Future<String> Function(FileScelto file)? carica;
  final bool attiva;

  /// Scelta dei file dal computer (sostituibile nei test).
  final Future<List<FileScelto>> Function(List<String> estensioni) scegli;

  @override
  State<ModuloRichiesta> createState() => _ModuloRichiestaState();
}

class _FileCaricato {
  _FileCaricato(this.nome);

  final String nome;
  String? codice;
  String? errore;
}

class _ModuloRichiestaState extends State<ModuloRichiesta> {
  RichiestaMacro get _r => widget.richiesta;

  late final _testo = TextEditingController(text: _iniziale());
  final _cerca = TextEditingController();
  final _focus = FocusNode();
  final _scorri = ScrollController();
  final _zona = GlobalKey();
  final _scelte = <int>{};
  int _evidenziata = 0;
  String? _errore;
  final _file = <_FileCaricato>[];
  bool _sopra = false;
  void Function()? _smetti;

  /// Le conferme delicate si attivano dopo un istante: un doppio clic sul passo prima non deve confermare.
  bool _pronta = false;
  Timer? _attesa;

  static const _altezzaOpzione = 40.0;

  @override
  void initState() {
    super.initState();
    if (_r.tipo == 'scelta') {
      final p = _r.predefinito;
      final opzioni = _r.opzioni;
      for (final v in p is List ? p : [p]) {
        final i = opzioni.indexWhere((o) => v != null && (o.valore == v || '${o.valore}' == '$v'));
        if (i >= 0) _scelte.add(i);
      }
      if (_scelte.isNotEmpty) _evidenziata = _scelte.first;
    }
    if (_r.tipo == 'file') {
      _smetti = ascoltaTrascinamento(
        dentro: (x, y) {
          final box = _zona.currentContext?.findRenderObject();
          return widget.attiva && box is RenderBox && box.attached && (Offset.zero & box.size).contains(box.globalToLocal(Offset(x, y)));
        },
        sopra: (si) {
          if (mounted) setState(() => _sopra = si);
        },
        rilascio: (file) {
          if (file.isEmpty) {
            if (mounted) setState(() => _errore = 'Non riesco a leggere quello che hai trascinato: scegli dei file, non una cartella');
          } else {
            _aggiungi(file);
          }
        },
      );
    }
    if (_r.tipo == 'conferma') _attesa = Timer(const Duration(milliseconds: 600), () => setState(() => _pronta = true));
  }

  @override
  void dispose() {
    _smetti?.call();
    _attesa?.cancel();
    _testo.dispose();
    _cerca.dispose();
    _focus.dispose();
    _scorri.dispose();
    super.dispose();
  }

  String _iniziale() => switch ((_r.tipo, _r.predefinito)) {
        (_, null) => '',
        ('numero', final num n) => numeroItaliano(n),
        ('numero', final v) => num.tryParse('$v') == null ? '$v' : numeroItaliano(num.parse('$v')),
        ('data', final v) => formatData(v),
        (_, final v) => '$v',
      };

  void _rispondi(Object? v) {
    if (widget.attiva) widget.onRisposta(v);
  }

  /// Controlla e risponde; l'errore compare sotto la casella.
  void _invia() {
    if (!widget.attiva) return;
    Object? valore;
    String? errore;
    final testo = _testo.text.trim();
    switch (_r.tipo) {
      case 'numero':
        final n = valore = testo.isEmpty ? null : numeroScritto(testo);
        if (testo.isNotEmpty && n == null) {
          errore = 'Scrivi un numero, per esempio 1.234,50';
        } else if (n is num && _r.minimo != null && n < _r.minimo!) {
          errore = 'Al minimo ${numeroItaliano(_r.minimo!)}';
        } else if (n is num && _r.massimo != null && n > _r.massimo!) {
          errore = 'Al massimo ${numeroItaliano(_r.massimo!)}';
        }
      case 'data':
        valore = testo.isEmpty ? null : dataScritta(testo);
        if (testo.isNotEmpty && valore == null) errore = 'Scrivi una data vera, per esempio 31/12/2026';
      case 'scelta':
        final opzioni = _r.opzioni;
        final scelte = [for (final i in _scelte.toList()..sort()) opzioni[i].valore];
        valore = scelte.isEmpty ? null : (_r.multiplo ? scelte : scelte.first);
      case 'file':
        if (_file.any((f) => f.codice == null && f.errore == null)) return; // si sta caricando
        final codici = [for (final f in _file) ?f.codice];
        valore = codici.isEmpty ? null : codici;
      case _:
        valore = _r.tipo == 'testo_lungo' ? (testo.isEmpty ? null : _testo.text.trimRight()) : (testo.isEmpty ? null : testo);
        final f = _r.formato;
        if (testo.isNotEmpty && f != null) {
          try {
            if (!RegExp(f).hasMatch(testo)) errore = _r.aiuto ?? 'Il formato non è quello richiesto';
          } on FormatException {
            // espressione che Dart non conosce: controlla il server
          }
        }
    }
    if (errore == null && valore == null && _r.obbligatorio) {
      errore = switch (_r.tipo) { 'scelta' => 'Scegli una voce', 'file' => 'Scegli un file', _ => 'Serve una risposta' };
    }
    if (errore != null) {
      setState(() => _errore = errore);
      return;
    }
    _rispondi(valore);
  }

  // --- file ------------------------------------------------------------------------------------------

  bool _ammesso(String nome) => _r.tipi.isEmpty || _r.tipi.contains(nome.split('.').last.toLowerCase());

  Future<void> _aggiungi(List<FileScelto> scelti) async {
    if (!mounted || scelti.isEmpty) return;
    final rifiutati = [for (final f in scelti) if (!_ammesso(f.name)) f.name];
    var buoni = [for (final f in scelti) if (_ammesso(f.name)) f];
    var errore = rifiutati.isEmpty ? null : '${rifiutati.join(', ')}: servono file ${_r.tipi.join(', ')}';
    if (!_r.multiplo && buoni.length > 1) {
      buoni = [buoni.first];
      errore ??= 'Basta un file: ho preso ${buoni.first.name}';
    }
    final nuovi = [for (final f in buoni) (f, _FileCaricato(f.name))];
    setState(() {
      _errore = errore;
      if (!_r.multiplo && nuovi.isNotEmpty) _file.clear();
      _file.addAll([for (final n in nuovi) n.$2]);
    });
    for (final (f, c) in nuovi) {
      try {
        c.codice = await widget.carica!(f);
      } catch (e) {
        c.errore = '$e';
      }
      if (!mounted) return;
      setState(() {});
    }
  }

  Future<void> _scegliFile() async {
    try {
      await _aggiungi(await widget.scegli(_r.tipi.isEmpty ? const ['pdf', 'xlsx', 'xls', 'ods', 'csv', 'docx', 'odt', 'txt', 'xml', 'json', 'zip', 'jpg', 'png'] : _r.tipi));
    } catch (e) {
      if (mounted) setState(() => _errore = '$e');
    }
  }

  // --- scelta ------------------------------------------------------------------------------------------

  List<int> get _trovate {
    final parole = senzaAccenti(_cerca.text.trim()).split(RegExp(r'\s+'));
    return [
      for (final (i, o) in _r.opzioni.indexed)
        if (parole.every(senzaAccenti(o.etichetta).contains)) i,
    ];
  }

  void _scegliOpzione(int i) => setState(() {
        _errore = null;
        _evidenziata = i;
        if (_r.multiplo) {
          _scelte.contains(i) ? _scelte.remove(i) : _scelte.add(i);
        } else {
          _scelte
            ..clear()
            ..add(i);
        }
      });

  /// Frecce: scorrono le voci; Invio (o spazio nella scelta multipla, a casella vuota): sceglie la voce evidenziata; Invio su quella già
  /// scelta continua.
  KeyEventResult _tasto(FocusNode _, KeyEvent e) {
    if (e is KeyUpEvent) return KeyEventResult.ignored;
    final trovate = _trovate;
    if (trovate.isEmpty) return KeyEventResult.ignored;
    final p = trovate.indexOf(_evidenziata);
    void vai(int nuovo) {
      setState(() => _evidenziata = trovate[nuovo.clamp(0, trovate.length - 1)]);
      final y = trovate.indexOf(_evidenziata) * _altezzaOpzione;
      if (!_scorri.hasClients) return;
      final pos = _scorri.position;
      if (y < pos.pixels) _scorri.jumpTo(y);
      if (y + _altezzaOpzione > pos.pixels + pos.viewportDimension) _scorri.jumpTo((y + _altezzaOpzione - pos.viewportDimension).clamp(0, pos.maxScrollExtent));
    }

    switch (e.logicalKey) {
      case LogicalKeyboardKey.arrowDown:
        vai(p + 1);
      case LogicalKeyboardKey.arrowUp:
        vai(p < 0 ? 0 : p - 1);
      case LogicalKeyboardKey.enter || LogicalKeyboardKey.numpadEnter when e is KeyDownEvent:
        final i = p < 0 ? trovate.first : _evidenziata;
        _scelte.contains(i) ? _invia() : _scegliOpzione(i);
      case _:
        return KeyEventResult.ignored;
    }
    return KeyEventResult.handled;
  }

  Widget _scelta(ThemeData tema) {
    final opzioni = _r.opzioni;
    final trovate = _trovate;
    final colori = tema.colorScheme;
    final altezza = (trovate.length * _altezzaOpzione).clamp(_altezzaOpzione, 280.0);
    return Focus(
      onKeyEvent: _tasto,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (opzioni.length > 7 || _r.multiplo)
          Padding(
            padding: const EdgeInsets.only(bottom: 6),
            child: TextField(
              controller: _cerca,
              focusNode: _focus,
              autofocus: true,
              enabled: widget.attiva,
              onChanged: (_) => setState(() {
                final t = _trovate;
                if (t.isNotEmpty && !t.contains(_evidenziata)) _evidenziata = t.first;
              }),
              decoration: InputDecoration(
                hintText: 'Cerca fra ${opzioni.length} voci',
                prefixIcon: const Icon(Icons.search, size: 20),
                border: const OutlineInputBorder(),
                isDense: true,
              ),
            ),
          ),
        if (_r.multiplo)
          Wrap(crossAxisAlignment: WrapCrossAlignment.center, spacing: 4, children: [
            TextButton(
              onPressed: !widget.attiva || trovate.isEmpty ? null : () => setState(() => _scelte.addAll(trovate)),
              child: Text(trovate.length == opzioni.length ? 'Tutte' : (trovate.length == 1 ? 'Aggiungi la trovata' : 'Aggiungi le ${trovate.length} trovate')),
            ),
            TextButton(onPressed: !widget.attiva || _scelte.isEmpty ? null : () => setState(_scelte.clear), child: const Text('Nessuna')),
            Text(_scelte.length == 1 ? '1 scelta' : '${_scelte.length} scelte', style: tema.textTheme.bodySmall),
          ]),
        if (opzioni.isEmpty)
          Text('Non c\'è niente da scegliere.', style: tema.textTheme.bodySmall)
        else if (trovate.isEmpty)
          const Padding(padding: EdgeInsets.all(8), child: Text('Nessuna voce trovata'))
        else
          Container(
            height: altezza + 2,
            decoration: BoxDecoration(border: Border.all(color: colori.outlineVariant), borderRadius: BorderRadius.circular(6)),
            child: Material(
              type: MaterialType.transparency,
              child: Focus(
                autofocus: opzioni.length <= 7 && !_r.multiplo,
                child: Scrollbar(
                  controller: _scorri,
                  thumbVisibility: trovate.length * _altezzaOpzione > 280,
                  child: ListView.builder(
                    controller: _scorri,
                    itemCount: trovate.length,
                    itemExtent: _altezzaOpzione,
                    itemBuilder: (context, n) {
                      final i = trovate[n];
                      final scelta = _scelte.contains(i);
                      return Semantics(
                        button: true,
                        selected: scelta,
                        child: InkWell(
                          canRequestFocus: false, // con la tastiera si usano le frecce
                          onTap: !widget.attiva ? null : () => _scegliOpzione(i),
                          onDoubleTap: !widget.attiva || _r.multiplo
                              ? null
                              : () {
                                  _scegliOpzione(i);
                                  _invia();
                                },
                          child: Container(
                            color: i == _evidenziata ? colori.primary.withValues(alpha: 0.08) : null,
                            padding: const EdgeInsets.symmetric(horizontal: 8),
                            child: Row(children: [
                              Icon(
                                _r.multiplo
                                    ? (scelta ? Icons.check_box : Icons.check_box_outline_blank)
                                    : (scelta ? Icons.radio_button_checked : Icons.radio_button_unchecked),
                                size: 20,
                                color: scelta ? colori.primary : colori.onSurfaceVariant,
                              ),
                              const SizedBox(width: 8),
                              Expanded(
                                child: Tooltip(
                                  message: opzioni[i].etichetta,
                                  waitDuration: const Duration(milliseconds: 600),
                                  child: Text(opzioni[i].etichetta, maxLines: 2, overflow: TextOverflow.ellipsis, style: tema.textTheme.bodyMedium?.copyWith(height: 1.15)),
                                ),
                              ),
                            ]),
                          ),
                        ),
                      );
                    },
                  ),
                ),
              ),
            ),
          ),
        // la voce scelta può essere fuori dalla ricerca
        if (!_r.multiplo && _scelte.isNotEmpty && !trovate.contains(_scelte.first))
          Padding(padding: const EdgeInsets.only(top: 6), child: Text('Scelta: ${opzioni[_scelte.first].etichetta}', style: tema.textTheme.bodySmall)),
      ]),
    );
  }

  // --- aspetto --------------------------------------------------------------------------------------------

  Widget _casella({TextInputType? tastiera, int righe = 1, String? esempio, Widget? pulsante}) => TextField(
        controller: _testo,
        focusNode: _focus,
        autofocus: true,
        enabled: widget.attiva,
        keyboardType: righe > 1 ? TextInputType.multiline : tastiera,
        minLines: righe,
        maxLines: righe > 1 ? 10 : 1,
        onSubmitted: righe > 1 ? null : (_) => _invia(),
        onChanged: (_) => setState(() => _errore = null),
        decoration: InputDecoration(
          labelText: _r.obbligatorio ? '${_r.etichetta} *' : _r.etichetta,
          helperText: [
            ?_r.aiuto,
            if (_r.tipo == 'numero' && _testo.text.contains('.') && !_testo.text.contains(','))
              if (numeroScritto(_testo.text) case final n?) 'Letto come ${numeroItaliano(n)}',
          ].join('\n'),
          helperMaxLines: 6,
          errorText: _errore,
          errorMaxLines: 4,
          hintText: esempio,
          border: const OutlineInputBorder(),
          isDense: true,
          suffixIcon: pulsante,
        ),
      );

  Widget _zonaFile(ThemeData tema) {
    final colori = tema.colorScheme;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Container(
        key: _zona,
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: _sopra ? colori.primaryContainer : colori.surfaceContainerLow,
          border: Border.all(color: _sopra ? colori.primary : colori.outlineVariant, width: _sopra ? 2 : 1),
          borderRadius: BorderRadius.circular(8),
        ),
        child: Column(children: [
          Icon(Icons.upload_file_outlined, color: colori.primary),
          const SizedBox(height: 6),
          Text(_r.multiplo ? 'Trascina qui i file, oppure' : 'Trascina qui il file, oppure', textAlign: TextAlign.center),
          const SizedBox(height: 6),
          OutlinedButton(autofocus: true, onPressed: widget.attiva ? _scegliFile : null, child: const Text('Scegli dal computer')),
          if (_r.tipi.isNotEmpty)
            Padding(padding: const EdgeInsets.only(top: 6), child: Text('Tipi ammessi: ${_r.tipi.join(', ')}', style: tema.textTheme.bodySmall, textAlign: TextAlign.center)),
        ]),
      ),
      for (final f in _file)
        Row(children: [
          SizedBox(
            width: 32,
            child: Center(
              child: f.errore != null
                  ? Icon(Icons.error_outline, size: 18, color: colori.error)
                  : f.codice != null
                      ? Icon(Icons.check_circle_outline, size: 18, color: Colors.green.shade700)
                      : const SizedBox(width: 14, height: 14, child: CircularProgressIndicator(strokeWidth: 2)),
            ),
          ),
          Expanded(
            child: Text(f.errore == null ? f.nome : '${f.nome}: ${f.errore}',
                style: f.errore == null ? null : TextStyle(color: colori.error), maxLines: 3, overflow: TextOverflow.ellipsis),
          ),
          IconButton(
            tooltip: 'Togli ${f.nome}',
            icon: const Icon(Icons.close, size: 18),
            onPressed: widget.attiva ? () => setState(() => _file.remove(f)) : null,
          ),
        ]),
    ]);
  }

  Widget _pulsanti(List<Widget> figli) => Padding(
        padding: const EdgeInsets.only(top: 12),
        child: Wrap(spacing: 8, runSpacing: 8, alignment: WrapAlignment.end, children: figli),
      );

  Widget get _continua => FilledButton(onPressed: widget.attiva ? _invia : null, child: const Text('Continua'));

  Widget _titolo(ThemeData tema, {bool aiuto = true}) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(_r.obbligatorio ? '${_r.etichetta} *' : _r.etichetta, style: tema.textTheme.titleSmall),
        if (aiuto && (_r.aiuto ?? '').isNotEmpty)
          Padding(padding: const EdgeInsets.only(top: 2), child: Text(_r.aiuto!, style: tema.textTheme.bodySmall)),
        const SizedBox(height: 8),
      ]);

  Widget _conferma(ThemeData tema) {
    final colori = tema.colorScheme;
    final pericolo = _r.pericolo;
    final testo = _r.testo.isNotEmpty ? _r.testo : _r.etichetta;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Icon(pericolo ? Icons.warning_amber_rounded : Icons.help_outline, color: pericolo ? colori.error : colori.primary, size: 24),
        const SizedBox(width: 8),
        Expanded(
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (pericolo)
              Text('Controlla prima di continuare', style: tema.textTheme.titleSmall?.copyWith(color: colori.error, fontWeight: FontWeight.w700)),
            Text(testo, style: tema.textTheme.bodyLarge),
          ]),
        ),
      ]),
      if (_r.dettagli.isNotEmpty)
        Container(
          margin: const EdgeInsets.only(top: 8),
          padding: const EdgeInsets.all(8),
          constraints: const BoxConstraints(maxHeight: 220),
          decoration: BoxDecoration(color: colori.surface, borderRadius: BorderRadius.circular(6), border: Border.all(color: colori.outlineVariant)),
          child: SingleChildScrollView(
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              for (final d in _r.dettagli) Padding(padding: const EdgeInsets.symmetric(vertical: 1), child: Text('• $d', style: tema.textTheme.bodySmall)),
            ]),
          ),
        ),
      // nessun pulsante ha il fuoco: Invio non conferma per sbaglio, con la tastiera ci si arriva con Tab
      _pulsanti([
        OutlinedButton(onPressed: widget.attiva ? () => _rispondi(false) : null, child: const Text('Annulla')),
        FilledButton(
          style: pericolo ? FilledButton.styleFrom(backgroundColor: colori.error, foregroundColor: colori.onError, overlayColor: Colors.black) : null,
          onPressed: widget.attiva && _pronta ? () => _rispondi(true) : null,
          child: Text(pericolo ? 'Sì, esegui' : 'Continua'),
        ),
      ]),
    ]);
  }

  Widget _siNo(ThemeData tema) {
    final p = _r.predefinito;
    Widget pulsante(bool v) {
      void rispondi() => _rispondi(v);
      final testo = Text(v ? 'Sì' : 'No');
      final onPressed = widget.attiva ? rispondi : null;
      return p == v
          ? FilledButton(autofocus: true, onPressed: onPressed, child: testo)
          : OutlinedButton(autofocus: p is! bool && v, onPressed: onPressed, child: testo);
    }

    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      _titolo(tema),
      _pulsanti([
        if (!_r.obbligatorio && p is! bool) TextButton(onPressed: widget.attiva ? () => _rispondi(null) : null, child: const Text('Salta')),
        pulsante(false),
        pulsante(true),
      ]),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final colori = tema.colorScheme;
    final contenuto = switch (_r.tipo) {
      'conferma' => _conferma(tema),
      'si_no' => _siNo(tema),
      'istruzione' => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(Icons.pan_tool_alt_outlined, color: colori.primary),
            const SizedBox(width: 8),
            Expanded(
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('Tocca a te', style: tema.textTheme.titleSmall),
                const SizedBox(height: 2),
                SelectableText(_r.testo.isNotEmpty ? _r.testo : _r.etichetta),
              ]),
            ),
          ]),
          _pulsanti([
            if (widget.onVediPagina != null) OutlinedButton(onPressed: widget.onVediPagina, child: const Text('Vedi la pagina')),
            FilledButton(onPressed: widget.attiva ? () => _rispondi(true) : null, child: const Text('Fatto')),
          ]),
        ]),
      'scelta' => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_titolo(tema), _scelta(tema), _rigaErrore(tema), _pulsanti([_continua])]),
      'file' => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _titolo(tema),
          _zonaFile(tema),
          _rigaErrore(tema),
          _pulsanti([
            FilledButton(
              onPressed: widget.attiva && !_file.any((f) => f.codice == null && f.errore == null) ? _invia : null,
              child: Text(_file.isEmpty && !_r.obbligatorio ? 'Continua senza file' : 'Continua'),
            ),
          ]),
        ]),
      'data' => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _casella(
            tastiera: TextInputType.datetime,
            esempio: 'gg/mm/aaaa',
            pulsante: IconButton(
              tooltip: 'Scegli la data dal calendario',
              icon: const Icon(Icons.calendar_month_outlined, size: 20),
              onPressed: !widget.attiva
                  ? null
                  : () async {
                      final d = await scegliData(context, daIso(dataScritta(_testo.text)));
                      if (d == null || !mounted) return;
                      setState(() {
                        _testo.text = formatData(isoData(d));
                        _errore = null;
                      });
                    },
            ),
          ),
          _pulsanti([_continua]),
        ]),
      'numero' => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _casella(tastiera: const TextInputType.numberWithOptions(decimal: true, signed: true)),
          _pulsanti([_continua]),
        ]),
      'testo_lungo' => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_casella(righe: 4), _pulsanti([_continua])]),
      _ => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [_casella(), _pulsanti([_continua])]),
    };
    final pericolo = _r.tipo == 'conferma' && _r.pericolo;
    return Semantics(
      container: true,
      liveRegion: true,
      child: Container(
        padding: const EdgeInsets.all(12),
        decoration: BoxDecoration(
          color: pericolo ? colori.errorContainer : colori.surfaceContainerLowest,
          border: Border.all(color: pericolo ? colori.error : colori.primary, width: pericolo ? 2 : 1.5),
          borderRadius: BorderRadius.circular(10),
        ),
        child: contenuto,
      ),
    );
  }

  Widget _rigaErrore(ThemeData tema) => _errore == null
      ? const SizedBox.shrink()
      : Padding(padding: const EdgeInsets.only(top: 6), child: Text(_errore!, style: TextStyle(color: tema.colorScheme.error)));
}
