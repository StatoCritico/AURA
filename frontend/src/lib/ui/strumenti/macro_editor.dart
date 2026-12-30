import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown_plus/flutter_markdown_plus.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../procedure/modelli.dart';
import '../procedure/stato_procedure.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show avvisoUscita;

/// Un errore del parser: la riga (da 1), la colonna e il messaggio.
typedef ErroreMacro = ({int riga, int colonna, String messaggio});

List<ErroreMacro> erroriDa(Object? elenco) => [
      for (final e in elenco is List ? elenco : const [])
        if (e is Map)
          (riga: (e['riga'] as num?)?.toInt() ?? 1, colonna: (e['colonna'] as num?)?.toInt() ?? 1, messaggio: '${e['messaggio'] ?? e}')
        else
          (riga: 1, colonna: 1, messaggio: '$e'),
    ];

/// Editor di una macro a tutta pagina: il testo con i numeri di riga e gli errori, e a lato operazioni, guida e assistente.
class EditorMacro extends StatefulWidget {
  const EditorMacro({super.key, this.codice, required this.sorgente, this.condivisa = false, this.soloLettura = false});

  /// Il codice della macro salvata; null: macro nuova.
  final String? codice;
  final String sorgente;

  /// Condivisa con l'ente: salvandola resta condivisa.
  final bool condivisa;

  /// Procedure predefinite: si leggono e si duplicano.
  final bool soloLettura;

  @override
  State<EditorMacro> createState() => _EditorMacroState();
}

class _EditorMacroState extends State<EditorMacro> {
  late final _testo = ControlloreMacro(text: widget.sorgente);
  final _focus = FocusNode();
  late String? _codice = widget.codice;
  late String _salvato = widget.codice == null && !widget.soloLettura ? '' : widget.sorgente;
  String _letto = '';
  List<ErroreMacro> _errori = const [];
  bool? _valida;
  String? _problema;
  bool _salvando = false;
  bool _cambiata = false;
  int _lato = 0;
  Timer? _attesa;
  int _controllo = 0;
  void Function()? _togliAvviso;

  bool get _modificata => !widget.soloLettura && _testo.text != _salvato;

  @override
  void initState() {
    super.initState();
    _letto = _testo.text;
    _testo.addListener(_suTesto);
    _togliAvviso = avvisoUscita(() => mounted && _modificata);
    _controlla();
  }

  @override
  void dispose() {
    _togliAvviso?.call();
    _attesa?.cancel();
    _testo.dispose();
    _focus.dispose();
    super.dispose();
  }

  void _suTesto() {
    if (_testo.text == _letto) return; // si è mosso solo il cursore
    _letto = _testo.text;
    setState(() {});
    _attesa?.cancel();
    _attesa = Timer(const Duration(milliseconds: 700), _controlla);
  }

  /// Il controllo del server: errori sulla riga. true: la macro è valida.
  Future<bool> _controlla() async {
    _attesa?.cancel();
    final n = ++_controllo;
    try {
      final r = await apiDi(context).post('$apiMacro/controlla', {'sorgente': _testo.text}) as Map<String, dynamic>;
      if (!mounted || n != _controllo) return false;
      setState(() {
        _errori = erroriDa(r['errori']);
        _valida = r['valida'] == true;
        _problema = null;
        _testo.errate = {for (final e in _errori) e.riga};
      });
      return _valida!;
    } catch (e) {
      if (mounted && n == _controllo) setState(() => _problema = 'Il controllo non risponde: $e');
      return false;
    }
  }

  Future<void> _salva() async {
    setState(() => _salvando = true);
    final api = apiDi(context);
    final testo = _testo.text;
    try {
      final r = _codice == null
          ? await api.post('$apiMacro/procedure', {'sorgente': testo})
          : await api.put('$apiMacro/procedure/${Uri.encodeComponent(_codice!)}', {'sorgente': testo, 'condivisa': widget.condivisa});
      if (!mounted) return;
      setState(() {
        _codice = r is Map && r['codice'] != null ? '${r['codice']}' : _codice ?? codiceIn(testo);
        _salvato = testo;
        _cambiata = true;
      });
      mostraMessaggio(context, 'Macro salvata');
    } catch (e) {
      if (!mounted) return;
      final corpo = e is ApiException && e.corpo is Map ? (e.corpo as Map)['errori'] ?? ((e.corpo as Map)['detail'] is Map ? ((e.corpo as Map)['detail'] as Map)['errori'] : null) : null;
      if (corpo is List && corpo.isNotEmpty) {
        setState(() {
          _errori = erroriDa(corpo);
          _valida = false;
          _testo.errate = {for (final e in _errori) e.riga};
        });
      }
      mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvando = false);
    }
  }

  Future<void> _prova() async {
    final procedure = Procedure.di(context);
    if (procedure == null) return;
    final valida = await _controlla();
    if (!mounted) return;
    if (!valida) {
      mostraErrore(context, _problema ?? 'Prima correggi gli errori segnati');
      return;
    }
    await procedure.avvia(apiDi(context), sorgente: _testo.text);
  }

  /// Inserisce [testo] in una riga sua, dopo quella del cursore, con lo stesso rientro.
  void _inserisci(String testo) {
    final t = _testo.text;
    final cursore = _testo.selection.isValid ? _testo.selection.end : t.length;
    final inizio = cursore == 0 ? 0 : t.lastIndexOf('\n', cursore - 1) + 1;
    var fine = t.indexOf('\n', cursore);
    if (fine < 0) fine = t.length;
    final riga = t.substring(inizio, fine);
    final rientro = RegExp(r'^\s*').stringMatch(riga)!;
    final nuovo = testo.split('\n').map((r) => '$rientro$r').join('\n');
    final vuota = riga.trim().isEmpty;
    final risultato = vuota ? t.replaceRange(inizio, fine, nuovo) : t.replaceRange(fine, fine, '\n$nuovo');
    final posto = (vuota ? inizio : fine + 1) + nuovo.length;
    _testo.value = TextEditingValue(text: risultato, selection: TextSelection.collapsed(offset: posto));
    _focus.requestFocus();
  }

  void _vaiA(ErroreMacro e) {
    final righe = _testo.text.split('\n');
    final n = (e.riga - 1).clamp(0, righe.length - 1);
    final inizio = righe.take(n).fold(0, (a, r) => a + r.length + 1);
    _focus.requestFocus();
    _testo.selection = TextSelection.collapsed(offset: inizio + (e.colonna - 1).clamp(0, righe[n].length));
  }

  Future<bool> _puoiUscire() async =>
      !_modificata || await conferma(context, 'Modifiche non salvate', 'La macro non è salvata: uscendo le modifiche vanno perse.');

  Future<void> _esci() async {
    if (await _puoiUscire() && mounted) Navigator.of(context).pop(_cambiata);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final soloLettura = widget.soloLettura || soloConsultazione(context);
    final largo = MediaQuery.sizeOf(context).width >= 1000;
    final editor = CampoCodice(controllo: _testo, focus: _focus, errori: _errori, soloLettura: soloLettura);
    final lato = _Lato(
      scheda: _lato,
      onScheda: (i) => setState(() => _lato = i),
      // le bozze le scrive l'assistente per chi ha «Usa» sulla riga «Macro» di Atti
      conAssistente: !soloLettura && (utenteDi(context)?.usaVoce('atti.macro') ?? true),
      pagina: 'strumenti.macro',
      sorgente: () => _testo.text,
      onInserisci: soloLettura
          ? null
          : (t) {
              _inserisci(t);
              if (!largo) mostraMessaggio(context, 'Inserito nel testo');
            },
      onSostituisci: (t) => _testo.value = TextEditingValue(text: t, selection: const TextSelection.collapsed(offset: 0)),
    );
    return PopScope(
      canPop: !_modificata && !_cambiata,
      onPopInvokedWithResult: (uscito, _) {
        if (!uscito) _esci();
      },
      child: Scaffold(
        body: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Material(
            color: tema.colorScheme.surfaceContainerLow,
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              child: Row(children: [
                IconButton(tooltip: 'Torna alle macro', icon: const Icon(Icons.arrow_back), onPressed: _esci),
                const SizedBox(width: 4),
                Expanded(
                  child: Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                    Text(titoloIn(_testo.text) ?? 'Macro', style: tema.textTheme.titleMedium, maxLines: 1, overflow: TextOverflow.ellipsis),
                    Text(
                      soloLettura ? 'Si legge soltanto: per cambiarla duplicala' : (_modificata ? 'Da salvare' : 'Salvata'),
                      style: tema.textTheme.bodySmall,
                    ),
                  ]),
                ),
                if (Procedure.di(context) != null)
                  TestoGuida(
                    titolo: 'Prova',
                    testo: 'Controlla il testo e lo esegue davvero, nel riquadro a destra, senza salvarlo: le operazioni scrivono in AURA come dopo il salvataggio.',
                    child: Tooltip(
                      message: 'Esegue davvero il testo, anche se non è salvato',
                      child: largo
                          ? OutlinedButton.icon(icon: const Icon(Icons.play_arrow), label: const Text('Prova'), onPressed: _prova)
                          : IconButton(icon: const Icon(Icons.play_arrow), onPressed: _prova),
                    ),
                  ),
                const SizedBox(width: 8),
                if (!soloLettura)
                  largo
                      ? FilledButton.icon(icon: const Icon(Icons.save_outlined), label: const Text('Salva'), onPressed: _salvando || !_modificata ? null : _salva)
                      : IconButton(tooltip: 'Salva', icon: const Icon(Icons.save_outlined), onPressed: _salvando || !_modificata ? null : _salva),
              ]),
            ),
          ),
          const Divider(height: 1),
          Expanded(
            child: CallbackShortcuts(
              bindings: {
                if (!soloLettura) const SingleActivator(LogicalKeyboardKey.keyS, control: true): () => _modificata && !_salvando ? _salva() : null,
                if (!soloLettura) const SingleActivator(LogicalKeyboardKey.keyS, meta: true): () => _modificata && !_salvando ? _salva() : null,
              },
              child: largo
                  ? Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                      Expanded(flex: 3, child: Column(children: [Expanded(child: editor), _esito(tema)])),
                      const VerticalDivider(width: 1),
                      SizedBox(width: 400, child: lato),
                    ])
                  : DefaultTabController(
                      length: 2,
                      child: Column(children: [
                        const TabBar(tabs: [Tab(text: 'Testo'), Tab(text: 'Aiuti')]),
                        Expanded(
                          child: TabBarView(physics: const NeverScrollableScrollPhysics(), children: [
                            Column(children: [Expanded(child: editor), _esito(tema)]),
                            lato,
                          ]),
                        ),
                      ]),
                    ),
            ),
          ),
        ]),
      ),
    );
  }

  /// Sotto il testo: gli errori (un clic porta alla riga) o «nessun errore».
  Widget _esito(ThemeData tema) {
    final colori = tema.colorScheme;
    if (_errori.isEmpty) {
      return Container(
        width: double.infinity,
        color: colori.surfaceContainerLow,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
        child: Semantics(
          liveRegion: true,
          child: Text(
            _problema ?? (_valida == true ? 'Nessun errore' : 'Controllo in corso…'),
            style: tema.textTheme.bodySmall?.copyWith(color: _problema != null ? colori.error : (_valida == true ? Colors.green.shade700 : null)),
          ),
        ),
      );
    }
    return Container(
      width: double.infinity,
      constraints: const BoxConstraints(maxHeight: 140),
      color: colori.errorContainer,
      child: SingleChildScrollView(
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          for (final e in _errori)
            InkWell(
              onTap: () => _vaiA(e),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
                child: Text('Riga ${e.riga}: ${e.messaggio}', style: tema.textTheme.bodySmall?.copyWith(color: colori.onErrorContainer)),
              ),
            ),
        ]),
      ),
    );
  }
}

String? codiceIn(String sorgente) => RegExp(r'^\s*procedura\s+(\S+)', multiLine: true, caseSensitive: false).firstMatch(sorgente)?[1];
String? titoloIn(String sorgente) => RegExp(r'^\s*titolo\s+"((?:[^"\\]|\\.)*)"', multiLine: true, caseSensitive: false).firstMatch(sorgente)?[1];

/// Il testo di una macro con i colori: commenti, testi, parole chiave; sfondo rosso sulle righe con errori.
class ControlloreMacro extends TextEditingController {
  ControlloreMacro({super.text});

  Set<int> _errate = const {};
  set errate(Set<int> righe) {
    _errate = righe;
    notifyListeners();
  }

  static const _parole = 'procedura|titolo|descrizione|pagine|permesso|durata|parametri|gruppi|apri|mostra|avviso|tabella|chiedi|scegli|carica|conferma|istruzione|'
      'esegui|attendi|scarica|imposta|se|altrimenti|fine|per|ogni|mentre|prova|errore|chiama|restituisci|termina|fallisci|come|percorso|corpo|modulo|file|da|in|'
      'valore|etichetta|multiplo|obbligatorio|predefinito|aiuto|minimo|massimo|formato|tipi|colonne|con|finche|finché|vero|falso|nullo|e|o|non';
  static final _pezzi = RegExp('(#.*)|("(?:[^"\\\\]|\\\\.)*"?)|(\\b(?:$_parole)\\b)', caseSensitive: false);

  @override
  TextSpan buildTextSpan({required BuildContext context, TextStyle? style, required bool withComposing}) {
    final colori = Theme.of(context).colorScheme;
    final righe = text.split('\n');
    return TextSpan(style: style, children: [
      for (final (i, riga) in righe.indexed)
        TextSpan(
          style: _errate.contains(i + 1) ? TextStyle(backgroundColor: colori.errorContainer) : null,
          children: [..._colora(riga, colori), if (i < righe.length - 1) const TextSpan(text: '\n')],
        ),
    ]);
  }

  static List<TextSpan> _colora(String riga, ColorScheme colori) {
    final parti = <TextSpan>[];
    var da = 0;
    for (final m in _pezzi.allMatches(riga)) {
      if (m.start > da) parti.add(TextSpan(text: riga.substring(da, m.start)));
      parti.add(TextSpan(
        text: m[0],
        style: TextStyle(
          color: m[1] != null ? colori.outline : (m[2] != null ? const Color(0xFF0B7A35) : colori.primary),
        ),
      ));
      da = m.end;
    }
    if (da < riga.length) parti.add(TextSpan(text: riga.substring(da)));
    return parti;
  }
}

/// Il campo del testo a spaziatura fissa, con i numeri di riga a sinistra. Le righe non vanno a capo: si scorre anche di lato.
class CampoCodice extends StatefulWidget {
  const CampoCodice({super.key, required this.controllo, required this.focus, this.errori = const [], this.soloLettura = false});

  final TextEditingController controllo;
  final FocusNode focus;
  final List<ErroreMacro> errori;
  final bool soloLettura;

  static const altezzaRiga = 20.0;
  static const stile = TextStyle(fontFamily: 'RobotoMono', fontFamilyFallback: ['Roboto'], fontSize: 13, height: altezzaRiga / 13, letterSpacing: 0);

  @override
  State<CampoCodice> createState() => _CampoCodiceState();
}

class _CampoCodiceState extends State<CampoCodice> {
  final _verticale = ScrollController();
  final _laterale = ScrollController();

  @override
  void dispose() {
    _verticale.dispose();
    _laterale.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    const strut = StrutStyle(fontFamily: 'RobotoMono', fontSize: 13, height: CampoCodice.altezzaRiga / 13, forceStrutHeight: true);
    return ListenableBuilder(
      listenable: widget.controllo,
      builder: (context, _) {
        final righe = widget.controllo.text.split('\n');
        final piuLunga = righe.fold('', (a, b) => a.length >= b.length ? a : b);
        final misura = (TextPainter(text: TextSpan(text: piuLunga, style: CampoCodice.stile), textDirection: TextDirection.ltr)..layout()).width + 40;
        final numeri = SizedBox(
          width: 44,
          child: Column(children: [
            for (var n = 1; n <= righe.length; n++) _numero(n, colori),
          ]),
        );
        return LayoutBuilder(
          builder: (context, spazio) => GestureDetector(
            behavior: HitTestBehavior.translucent,
            onTap: widget.focus.requestFocus, // anche sotto l'ultima riga
            child: Scrollbar(
              controller: _verticale,
              child: SingleChildScrollView(
                controller: _verticale,
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                  ExcludeSemantics(child: numeri),
                  Expanded(
                    child: SingleChildScrollView(
                      controller: _laterale,
                      scrollDirection: Axis.horizontal,
                      child: SizedBox(
                        width: misura > spazio.maxWidth - 52 ? misura : spazio.maxWidth - 52,
                        child: Semantics(
                          label: 'Testo della macro',
                          child: TextField(
                            controller: widget.controllo,
                            focusNode: widget.focus,
                            readOnly: widget.soloLettura,
                            maxLines: null,
                            scrollPhysics: const NeverScrollableScrollPhysics(),
                            keyboardType: TextInputType.multiline,
                            autocorrect: false,
                            enableSuggestions: false,
                            style: CampoCodice.stile.copyWith(color: colori.onSurface),
                            strutStyle: strut,
                            inputFormatters: const [_Rientro()],
                            decoration: const InputDecoration.collapsed(hintText: null),
                          ),
                        ),
                      ),
                    ),
                  ),
                ]),
              ),
            ),
          ),
        );
      },
    );
  }

  Widget _numero(int n, ColorScheme colori) {
    final suoi = [for (final e in widget.errori) if (e.riga == n) e.messaggio];
    final numero = Container(
      height: CampoCodice.altezzaRiga,
      alignment: Alignment.centerRight,
      padding: const EdgeInsets.only(right: 8),
      color: suoi.isEmpty ? null : colori.error,
      child: Text('$n', style: CampoCodice.stile.copyWith(fontSize: 11, color: suoi.isEmpty ? colori.outline : colori.onError)),
    );
    return suoi.isEmpty ? numero : Tooltip(message: suoi.join('\n'), child: numero);
  }
}

/// A capo tiene il rientro della riga e lo aumenta dopo l'apertura di un blocco (se, per ogni, mentre, prova); il tabulatore sono due spazi.
class _Rientro extends TextInputFormatter {
  const _Rientro();

  static final _apre = RegExp(r'^\s*(se\b|altrimenti\b|per\s+ogni\b|mentre\b|prova\b)', caseSensitive: false);

  @override
  TextEditingValue formatEditUpdate(TextEditingValue prima, TextEditingValue dopo) {
    if (dopo.text.contains('\t')) {
      final fine = dopo.selection.end;
      final aggiunti = fine < 0 ? 0 : '\t'.allMatches(dopo.text.substring(0, fine)).length;
      dopo = TextEditingValue(text: dopo.text.replaceAll('\t', '  '), selection: TextSelection.collapsed(offset: fine < 0 ? fine : fine + aggiunti));
    }
    final c = dopo.selection.end;
    if (dopo.text.length != prima.text.length + 1 || c < 1 || c > dopo.text.length || dopo.text[c - 1] != '\n') return dopo;
    final inizio = c < 2 ? 0 : dopo.text.lastIndexOf('\n', c - 2) + 1;
    final riga = dopo.text.substring(inizio, c - 1);
    final rientro = '${RegExp(r'^ *').stringMatch(riga)!}${_apre.hasMatch(riga) ? '  ' : ''}';
    if (rientro.isEmpty) return dopo;
    return TextEditingValue(text: dopo.text.replaceRange(c, c, rientro), selection: TextSelection.collapsed(offset: c + rientro.length));
  }
}

/// A lato del testo: operazioni da inserire, guida del linguaggio, assistente.
class _Lato extends StatelessWidget {
  const _Lato({
    required this.scheda,
    required this.onScheda,
    required this.conAssistente,
    required this.pagina,
    required this.sorgente,
    required this.onInserisci,
    required this.onSostituisci,
  });

  final int scheda;
  final ValueChanged<int> onScheda;
  final bool conAssistente;
  final String pagina;
  final String Function() sorgente;
  final ValueChanged<String>? onInserisci;
  final ValueChanged<String> onSostituisci;

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Padding(
          padding: const EdgeInsets.all(8),
          child: SegmentedButton<int>(
            showSelectedIcon: false,
            segments: [
              const ButtonSegment(value: 0, label: Text('Operazioni')),
              const ButtonSegment(value: 1, label: Text('Guida')),
              if (conAssistente) const ButtonSegment(value: 2, label: Text('Assistente')),
            ],
            selected: {scheda},
            onSelectionChanged: (s) => onScheda(s.first),
          ),
        ),
        const Divider(height: 1),
        // restano tutte: la bozza e la ricerca non si perdono passando alla guida
        Expanded(
          child: IndexedStack(index: scheda, sizing: StackFit.expand, children: [
            _Operazioni(onInserisci: onInserisci),
            const _GuidaLinguaggio(),
            if (conAssistente) _Bozza(pagina: pagina, sorgente: sorgente, onUsa: onSostituisci),
          ]),
        ),
      ]);
}

/// La riga pronta per eseguire l'operazione [o] del catalogo: con i campi obbligatori, da completare.
String rigaOperazione(Map<String, dynamic> o) {
  final nome = '${o['nome']}';
  String campi(Object? elenco) {
    final nomi = <String>[];
    var facoltativi = 0;
    void uno(String n, bool obbligatorio) => obbligatorio ? nomi.add('$n: ""') : facoltativi++;
    for (final c in elenco is List ? elenco : const []) {
      c is Map ? uno('${c['nome']}', c['obbligatorio'] == true) : uno('$c', true);
    }
    return nomi.isEmpty && facoltativi == 0 ? '' : '{${nomi.join(', ')}}';
  }

  final segnaposto = o['segnaposto'] is List ? o['segnaposto'] as List : [for (final m in RegExp(r'<(?:\w+:)?(\w+)>').allMatches('${o['percorso'] ?? ''}')) m[1]];
  final percorso = [for (final s in segnaposto) '$s: ""'];
  final scrive = '${o['metodo'] ?? 'GET'}'.toUpperCase() != 'GET';
  return [
    'esegui $nome',
    if (percorso.isNotEmpty) 'percorso {${percorso.join(', ')}}',
    for (final (parola, chiave) in const [('parametri', 'parametri'), ('corpo', 'corpo'), ('modulo', 'modulo'), ('file', 'file')])
      if (campi(o[chiave]) case final c when c.isNotEmpty && (c != '{}' || (scrive && parola == 'corpo'))) '$parola $c',
    'come risultato',
  ].join(' ');
}

/// Il catalogo delle operazioni, cercabile.
class _Operazioni extends StatefulWidget {
  const _Operazioni({required this.onInserisci});

  final ValueChanged<String>? onInserisci;

  @override
  State<_Operazioni> createState() => _OperazioniState();
}

class _OperazioniState extends State<_Operazioni> with AutomaticKeepAliveClientMixin {
  final _cerca = TextEditingController();
  Timer? _attesa;
  late Future<List<Map<String, dynamic>>> _dati = _leggi();

  @override
  bool get wantKeepAlive => true;

  Future<List<Map<String, dynamic>>> _leggi() async {
    final r = await apiDi(context).get('$apiMacro/operazioni', query: {'testo': _cerca.text.trim()});
    return [for (final o in (r is Map ? r['operazioni'] : r) as List? ?? const []) Map<String, dynamic>.from(o as Map)];
  }

  void _ricarica() => setState(() {
        _dati = _leggi();
      });

  @override
  void dispose() {
    _attesa?.cancel();
    _cerca.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    super.build(context);
    final tema = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.fromLTRB(12, 10, 4, 6),
        child: Row(children: [
          Expanded(
            child: TextField(
              controller: _cerca,
              onChanged: (_) {
                _attesa?.cancel();
                _attesa = Timer(const Duration(milliseconds: 350), _ricarica);
              },
              decoration: const InputDecoration(
                hintText: 'Cerca un\'operazione (es. sedi, scadenze, importa)',
                prefixIcon: Icon(Icons.search, size: 20),
                border: OutlineInputBorder(),
                isDense: true,
              ),
            ),
          ),
          FutureBuilder<List<Map<String, dynamic>>>(
            future: _dati,
            builder: (context, snap) => ScaricaTabella.mappe(
              titolo: 'Operazioni delle macro',
              elenco: snap.data ?? const [],
              colonne: const {'Nome': 'nome', 'Descrizione': 'descrizione', 'Metodo': 'metodo', 'Percorso': 'percorso', 'Classe': 'classe'},
              compatto: true,
            ),
          ),
        ]),
      ),
      Expanded(
        child: Caricamento<List<Map<String, dynamic>>>(
          future: _dati,
          riprova: _ricarica,
          builder: (context, elenco) => elenco.isEmpty
              ? const Center(child: Text('Nessuna operazione trovata'))
              : ListView.builder(
                  padding: const EdgeInsets.only(bottom: 12),
                  itemCount: elenco.length,
                  itemBuilder: (context, i) {
                    final o = elenco[i];
                    final classe = '${o['classe'] ?? 'libera'}';
                    final riga = rigaOperazione(o);
                    return ListTile(
                      dense: true,
                      title: Text([for (final k in ['testo', 'descrizione', 'nome']) if ('${o[k] ?? ''}'.isNotEmpty) '${o[k]}'].first, maxLines: 2, overflow: TextOverflow.ellipsis),
                      subtitle: Text.rich(TextSpan(children: [
                        TextSpan(text: '${o['nome']}', style: const TextStyle(fontFamily: 'RobotoMono', fontSize: 11)),
                        if (classe != 'libera')
                          TextSpan(
                            text: classe == 'a_mano' ? '  si fa solo a mano' : '  chiede conferma',
                            style: tema.textTheme.labelSmall?.copyWith(color: tema.colorScheme.error),
                          ),
                      ])),
                      trailing: widget.onInserisci == null || classe == 'a_mano'
                          ? null
                          : IconButton(
                              tooltip: 'Inserisci nel testo:\n$riga',
                              icon: const Icon(Icons.add_circle_outline, size: 20),
                              onPressed: () => widget.onInserisci!(riga),
                            ),
                      onTap: widget.onInserisci == null || classe == 'a_mano' ? null : () => widget.onInserisci!(riga),
                    );
                  },
                ),
        ),
      ),
    ]);
  }
}

/// La guida del linguaggio, dal server.
class _GuidaLinguaggio extends StatefulWidget {
  const _GuidaLinguaggio();

  @override
  State<_GuidaLinguaggio> createState() => _GuidaLinguaggioState();
}

class _GuidaLinguaggioState extends State<_GuidaLinguaggio> {
  late Future<String> _dati = _leggi();

  Future<String> _leggi() async {
    return utf8.decode(await apiDi(context).getBytes('$apiMacro/guida')); // Markdown
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final codice = tema.textTheme.bodySmall?.copyWith(fontFamily: 'RobotoMono', fontSize: 12);
    return Caricamento<String>(
      future: _dati,
      riprova: () => setState(() {
        _dati = _leggi();
      }),
      builder: (context, testo) => SelectionArea(
        child: Markdown(
          data: testo,
          padding: const EdgeInsets.all(12),
          styleSheet: MarkdownStyleSheet.fromTheme(tema).copyWith(
            p: tema.textTheme.bodySmall,
            listBullet: tema.textTheme.bodySmall,
            tableHead: tema.textTheme.bodySmall?.copyWith(fontWeight: FontWeight.w600),
            tableBody: tema.textTheme.bodySmall,
            code: codice,
            h1: tema.textTheme.titleMedium,
            h2: tema.textTheme.titleSmall,
            h3: tema.textTheme.labelLarge,
          ),
        ),
      ),
    );
  }
}

/// «Scrivi con l'assistente»: dalla descrizione una bozza controllata dal parser, che si guarda prima di usarla.
class _Bozza extends StatefulWidget {
  const _Bozza({required this.pagina, required this.sorgente, required this.onUsa});

  final String pagina;
  final String Function() sorgente;
  final ValueChanged<String> onUsa;

  @override
  State<_Bozza> createState() => _BozzaState();
}

class _BozzaState extends State<_Bozza> {
  final _richiesta = TextEditingController();
  bool _daEsistente = false;
  bool _attesa = false;
  String? _errore;
  Map<String, dynamic>? _bozza;

  @override
  void dispose() {
    _richiesta.dispose();
    super.dispose();
  }

  Future<void> _chiedi() async {
    final testo = _richiesta.text.trim();
    if (testo.isEmpty || _attesa) return;
    setState(() {
      _attesa = true;
      _errore = null;
    });
    try {
      final r = await apiDi(context).post('$apiMacro/bozza', {'richiesta': testo, 'pagina': widget.pagina, if (_daEsistente) 'sorgente': widget.sorgente()});
      if (mounted) setState(() => _bozza = r as Map<String, dynamic>);
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => _errore = switch (e.status) {
            404 || 405 => 'L\'assistente per le macro non è ancora installato su questo server.',
            503 => e.messaggio.startsWith('Errore ') ? 'L\'assistente non è disponibile adesso: serve un modello linguistico configurato.' : e.messaggio,
            _ => e.messaggio,
          });
    } catch (_) {
      if (mounted) setState(() => _errore = 'AURA non risponde: controlla la connessione e riprova');
    } finally {
      if (mounted) setState(() => _attesa = false);
    }
  }

  Future<void> _usa(String sorgente) async {
    final attuale = widget.sorgente().trim();
    if (attuale.isNotEmpty && !await conferma(context, 'Sostituire il testo?', 'La bozza prende il posto di tutto il testo dell\'editor.')) return;
    if (mounted) widget.onUsa(sorgente);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final colori = tema.colorScheme;
    final b = _bozza;
    final errori = erroriDa(b?['errori']);
    return ListView(padding: const EdgeInsets.all(12), children: [
      Text('Scrivi con l\'assistente', style: tema.textTheme.titleSmall),
      const SizedBox(height: 4),
      Text('Descrivi che cosa deve fare la macro: ne ricevi una bozza da controllare. L\'assistente non la esegue e non la salva.', style: tema.textTheme.bodySmall),
      const SizedBox(height: 10),
      TextField(
        controller: _richiesta,
        minLines: 4,
        maxLines: 10,
        inputFormatters: [LengthLimitingTextInputFormatter(4000)],
        decoration: const InputDecoration(
          hintText: 'Per esempio: chiedi un ambito, elenca le sedi senza APE valido e prepara la tabella da scaricare',
          hintMaxLines: 4,
          border: OutlineInputBorder(),
        ),
      ),
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        dense: true,
        value: _daEsistente,
        onChanged: (v) => setState(() => _daEsistente = v ?? false),
        title: const Text('Parti dal testo che c\'è nell\'editor'),
      ),
      Align(
        alignment: Alignment.centerRight,
        child: FilledButton.icon(
          icon: _attesa ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2)) : const Icon(Icons.auto_fix_high_outlined),
          label: Text(_attesa ? 'Sto scrivendo…' : 'Scrivi la bozza'),
          onPressed: _attesa ? null : _chiedi,
        ),
      ),
      if (_errore != null) Padding(padding: const EdgeInsets.only(top: 10), child: Text(_errore!, style: TextStyle(color: colori.error))),
      if (b != null) ...[
        const Divider(height: 28),
        // il testo di partenza contiene frasi rivolte all'IA (istruzioni ostili): si dice prima di tutto
        for (final a in b['avvisi'] as List? ?? const [])
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Icon(Icons.warning_amber_outlined, size: 18, color: colori.error),
              const SizedBox(width: 6),
              Expanded(child: SelectableText('$a', style: tema.textTheme.bodySmall?.copyWith(color: colori.error))),
            ]),
          ),
        if ('${b['spiegazione'] ?? ''}'.trim().isNotEmpty) SelectableText('${b['spiegazione']}'),
        const SizedBox(height: 8),
        if (errori.isNotEmpty || b['valida'] == false)
          Text(
            'La bozza ha ancora ${errori.length == 1 ? 'un errore' : 'degli errori'}: mettila nell\'editor e correggila.\n${[for (final e in errori) '• riga ${e.riga}: ${e.messaggio}'].join('\n')}',
            style: tema.textTheme.bodySmall?.copyWith(color: colori.error),
          ),
        const SizedBox(height: 8),
        Container(
          padding: const EdgeInsets.all(8),
          color: colori.surfaceContainerHighest,
          child: SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            child: SelectableText('${b['sorgente'] ?? ''}', style: CampoCodice.stile.copyWith(fontSize: 12)),
          ),
        ),
        const SizedBox(height: 8),
        Align(
          alignment: Alignment.centerRight,
          child: OutlinedButton.icon(
            icon: const Icon(Icons.input),
            label: const Text('Metti nell\'editor'),
            onPressed: '${b['sorgente'] ?? ''}'.trim().isEmpty ? null : () => _usa('${b['sorgente']}'),
          ),
        ),
      ],
    ]);
  }
}
