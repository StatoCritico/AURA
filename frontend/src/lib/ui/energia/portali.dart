import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../patrimonio/visure_sessione.dart' show altezzaRemota, azioneTastiera, IgnoraTastiera, IncollaTastiera,
    InoltraTastiera, larghezzaRemota, oraDa, puntoRemoto, tastiRemoti;
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'curve_grafico.dart' show numeroIt;
import 'scheda_sede.dart' show percorsoEnergia;

/// Portali dell'energia con l'accesso dell'utente (progettazione/aura_energia_curve.md): come le visure, l'utente entra
/// da solo nella pagina del portale mostrata qui (password, codici e CAPTCHA sono sempre suoi) e poi AURA scarica.
/// I tasti passano solo verso la pagina: non si registrano e non si scrivono nella console.

const statiPortale = <String, String>{
  'nessuna': 'nessun accesso aperto',
  'accesso': 'in attesa del tuo accesso',
  'pronta': 'pronta',
  'occupata': 'scarico in corso',
  'attesa': 'serve il tuo intervento nella pagina',
  'scaduta': 'chiusa per inattività',
  'chiusa': 'chiusa',
  'errore': 'in errore',
};

/// Sessione del portale e lavoro seguito, condivisi dalle schede di Curve di carico.
class SessionePortali extends ChangeNotifier {
  SessionePortali(this.api, {required this.puoUsare});

  final ApiClient api;
  final bool puoUsare;
  Map<String, dynamic>? sessione;
  Map<String, dynamic>? servizio;
  Map<String, dynamic>? lavoro;
  String? errore;
  bool visibile = true;
  Timer? _timer, _timerLavoro;
  bool _chiusa = false;

  static const base = '$percorsoEnergia/portali';
  static const _attivi = {'accesso', 'pronta', 'occupata', 'attesa'};
  static const _inCorso = {'in_coda', 'in_corso', 'in_pausa'};

  String get stato => sessione?['stato'] as String? ?? 'nessuna';
  bool get attiva => _attivi.contains(stato);
  bool get pronta => stato == 'pronta';
  String? get canale => sessione?['canale'] as String?;
  List<Map<String, dynamic>> get canali => ((servizio?['canali'] as List?) ?? const []).cast<Map<String, dynamic>>();
  String nomeCanale(String? c) => '${canali.where((x) => x['chiave'] == c).firstOrNull?['etichetta'] ?? c ?? ''}';
  List<Map<String, dynamic>> get raccolti => ((sessione?['raccolti'] as List?) ?? const []).cast<Map<String, dynamic>>();
  bool get lavoroInCorso => lavoro != null && _inCorso.contains(lavoro!['stato']);
  bool get inPausa => lavoro?['stato'] == 'in_pausa';

  void _notifica() {
    if (!_chiusa) notifyListeners();
  }

  Future<void> avvia() async {
    try {
      servizio = await api.get('$base/servizio') as Map<String, dynamic>;
      final elenco = (await api.get('$base/lavori') as Map<String, dynamic>)['lavori'] as List;
      final mio = elenco.cast<Map<String, dynamic>>().where((l) => l['mio'] == true && l['concluso'] != true).firstOrNull;
      if (mio != null && lavoro == null) {
        lavoro = mio;
        _interrogaLavoro();
      }
    } catch (e) {
      errore = '$e';
    }
    _notifica();
    await aggiorna();
  }

  Future<void> aggiorna() async {
    if (!puoUsare || _chiusa || servizio?['servizio']?['configurato'] == false) return;
    try {
      sessione = (await api.get('$base/accesso') as Map<String, dynamic>)['sessione'] as Map<String, dynamic>?;
      errore = null;
    } catch (e) {
      errore = '$e';
    }
    _notifica();
    _timer?.cancel();
    if (!_chiusa && visibile && attiva) _timer = Timer(const Duration(seconds: 4), aggiorna);
  }

  Future<void> apri(String canale) async {
    sessione = (await api.post('$base/accesso', {'canale': canale}) as Map<String, dynamic>)['sessione'] as Map<String, dynamic>?;
    errore = null;
    _notifica();
    await aggiorna();
  }

  Future<void> esci() async {
    _timer?.cancel();
    await api.post('$base/accesso/esci');
    await aggiorna();
  }

  void impostaVisibile(bool v) {
    if (visibile == v) return;
    visibile = v;
    if (v) {
      aggiorna();
      if (lavoroInCorso) _interrogaLavoro();
    } else {
      _timer?.cancel();
      _timerLavoro?.cancel();
    }
    _notifica();
  }

  Future<List<String>> scarica(List<String> codici, List<String> grandezze, String dal, String al, bool soloMancanti) async {
    final r = await api.post('$base/lavori', {
      'codici': codici, 'grandezze': grandezze, 'dal': dal, 'al': al, 'solo_mancanti': soloMancanti,
    }) as Map<String, dynamic>;
    lavoro = r;
    _notifica();
    _interrogaLavoro();
    return ((r['avvisi'] as List?) ?? const []).cast<String>();
  }

  Future<void> _interrogaLavoro() async {
    _timerLavoro?.cancel();
    final id = lavoro?['id'];
    if (id == null || _chiusa) return;
    try {
      lavoro = await api.get('$base/lavori/$id') as Map<String, dynamic>;
      errore = null;
    } catch (e) {
      errore = '$e';
    }
    _notifica();
    if (_chiusa) return;
    if (lavoro?['concluso'] != true) {
      if (visibile) _timerLavoro = Timer(const Duration(seconds: 4), _interrogaLavoro);
    } else {
      await aggiorna();
    }
  }

  Future<void> riprendi() async {
    await api.post('$base/lavori/${lavoro!['id']}/riprendi');
    await _interrogaLavoro();
  }

  Future<void> ferma() async {
    await api.delete('$base/lavori/${lavoro!['id']}');
    await _interrogaLavoro();
  }

  @override
  void dispose() {
    _chiusa = true;
    _timer?.cancel();
    _timerLavoro?.cancel();
    super.dispose();
  }
}

/// Riga con lo stato dell'accesso e del lavoro, visibile in tutte le schede quando c'è qualcosa da dire.
class BarraPortali extends StatelessWidget {
  const BarraPortali({super.key, required this.sessione, this.suIntervento});

  final SessionePortali sessione;
  final VoidCallback? suIntervento;

  @override
  Widget build(BuildContext context) {
    final s = sessione;
    if (!s.attiva && !s.lavoroInCorso && s.errore == null) return const SizedBox.shrink();
    final tema = Theme.of(context);
    final serve = s.stato == 'attesa' || s.inPausa;
    final testo = [
      if (s.attiva) '${s.nomeCanale(s.canale)}: ${statiPortale[s.stato] ?? s.stato}',
      if (s.attiva && oraDa(s.sessione?['scade_il']) != null) 'si chiude alle ${oraDa(s.sessione!['scade_il'])} se non la usi',
      if (s.lavoroInCorso) 'scarico: ${s.lavoro!['fatti']} di ${s.lavoro!['totale']} mesi',
    ].join(' · ');
    final delLavoro = serve ? (s.lavoro?['messaggio']) : null;
    final messaggio = s.errore ?? delLavoro ?? (s.sessione?['messaggio']);
    return Semantics(
      liveRegion: true,
      container: true,
      child: Container(
        key: const ValueKey('barra-portali'),
        width: double.infinity,
        color: serve ? tema.colorScheme.errorContainer : tema.colorScheme.surfaceContainerLow,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Icon(serve || s.errore != null ? Icons.warning_amber : s.pronta ? Icons.verified_user_outlined : Icons.login, size: 18),
          if (testo.isNotEmpty) Text(testo),
          if (messaggio != null) Text('$messaggio', style: tema.textTheme.bodySmall),
          if (serve && suIntervento != null) TextButton(onPressed: suIntervento, child: const Text('Vai alla pagina')),
        ]),
      ),
    );
  }
}

/// Scheda «Accedi»: scelta del portale, pagina remota, file scaricati a mano.
class AccessoPortali extends StatefulWidget {
  const AccessoPortali({super.key, required this.archivia});

  /// Archivia un file scaricato dall'utente (finestra con punto e grandezza); true se qualcosa è cambiato.
  final Future<bool> Function(BuildContext context, Map<String, dynamic> file) archivia;

  @override
  State<AccessoPortali> createState() => _AccessoPortaliState();
}

class _AccessoPortaliState extends State<AccessoPortali> {
  bool _lavoro = false;

  Future<void> _fai(Future<void> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = context.watch<SessionePortali>();
    final tema = Theme.of(context);
    final stato = s.servizio?['servizio'] as Map<String, dynamic>?;
    if (!s.puoUsare) {
      return const Center(child: Text('Per entrare nei portali serve il permesso «Usa» su Curve di carico.'));
    }
    if (!s.attiva) {
      return ListView(padding: const EdgeInsets.all(16), children: [
        const Text('Entri tu nel portale, nella pagina che si apre qui: password, codici e controlli «sei una persona?» li '
            'completi tu. AURA non li chiede, non li salva e non li registra.'),
        const SizedBox(height: 12),
        if (stato?['configurato'] == false)
          const Text('Il servizio dei portali non è attivo: chiedi all\'amministratore di avviare «portali-energia». I file CSV '
              'si possono comunque importare a mano dalla scheda Consulta.')
        else ...[
          if (stato?['raggiungibile'] == false)
            Text('Il servizio dei portali non risponde. ${stato?['errore'] ?? ''}', style: TextStyle(color: tema.colorScheme.error)),
          for (final c in s.canali)
            Card(
              child: ListTile(
                title: Text('${c['etichetta']}'),
                subtitle: Text(c['automatico'] == true
                    ? 'Dopo l\'accesso AURA scarica da sola le curve dei POD e delle grandezze scelti.'
                    : 'Si entra con SPID o CIE (per l\'ente: identità «Persona giuridica»). AURA non scarica da sola: usa i '
                        'pulsanti della pagina, i file scaricati compaiono qui sotto per l\'archiviazione.'),
                trailing: FilledButton(
                  key: ValueKey('apri-${c['chiave']}'),
                  onPressed: _lavoro ? null : () => _fai(() => s.apri(c['chiave'] as String)),
                  child: const Text('Apri l\'accesso'),
                ),
              ),
            ),
        ],
      ]);
    }
    return Padding(
      padding: const EdgeInsets.all(12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 8, children: [
          for (final (icona, testo, azione) in [(Icons.arrow_back, 'Indietro', 'indietro'), (Icons.refresh, 'Ricarica', 'ricarica')])
            OutlinedButton.icon(
              onPressed: _lavoro || s.stato == 'occupata'
                  ? null
                  : () => _fai(() async => s.api.post('${SessionePortali.base}/accesso/input', {'tipo': azione})),
              icon: Icon(icona),
              label: Text(testo),
            ),
          OutlinedButton.icon(onPressed: _lavoro ? null : () => _fai(s.esci), icon: const Icon(Icons.logout), label: const Text('Esci')),
        ]),
        for (final f in s.raccolti)
          Row(children: [
            const Icon(Icons.description_outlined, size: 18),
            const SizedBox(width: 8),
            Expanded(child: Text('${f['nome_originale'] ?? f['nome']} (${((f['byte'] as num) / 1024).ceil()} kB)')),
            TextButton(
              onPressed: () => _fai(() async {
                if (await widget.archivia(context, f)) await s.aggiorna();
              }),
              child: const Text('Archivia'),
            ),
            TextButton(
              onPressed: () => _fai(() => salvaFile(s.api, '${SessionePortali.base}/raccolti/${f['nome']}', '${f['nome']}')),
              child: const Text('Scarica'),
            ),
            TextButton(
              onPressed: () => _fai(() async {
                await s.api.post('${SessionePortali.base}/raccolti', {'file': f['nome'], 'scarta': true});
                await s.aggiorna();
              }),
              child: const Text('Scarta'),
            ),
          ]),
        const SizedBox(height: 8),
        Expanded(child: SchermoRemoto(sessione: s)),
      ]),
    );
  }
}

/// La pagina del portale nel browser del servizio: schermate, clic, rotella e tastiera (quando ha il fuoco).
class SchermoRemoto extends StatefulWidget {
  const SchermoRemoto({super.key, required this.sessione});

  final SessionePortali sessione;

  @override
  State<SchermoRemoto> createState() => _SchermoRemotoState();
}

class _SchermoRemotoState extends State<SchermoRemoto> {
  final _fuoco = FocusNode(debugLabel: 'pagina del portale');
  Uint8List? _immagine;
  int _numero = 0;
  bool _inCiclo = false;
  Timer? _pausa;
  Completer<void>? _attesa;
  Future<void> _coda = Future.value();
  bool _erroreMostrato = false;
  Offset _doppio = Offset.zero;

  SessionePortali get _s => widget.sessione;
  bool get _gira => mounted && _s.attiva && _s.visibile;

  @override
  void initState() {
    super.initState();
    _s.addListener(_cambiata);
    _cambiata();
  }

  @override
  void dispose() {
    _s.removeListener(_cambiata);
    _pausa?.cancel();
    if (_attesa case final a? when !a.isCompleted) a.complete();
    _fuoco.dispose();
    super.dispose();
  }

  void _cambiata() {
    if (_gira && !_inCiclo) _ciclo();
  }

  Future<void> _aspetta(int millisecondi) {
    final a = _attesa = Completer<void>();
    _pausa = Timer(Duration(milliseconds: millisecondi), () {
      if (!a.isCompleted) a.complete();
    });
    return a.future;
  }

  Future<void> _ciclo() async {
    _inCiclo = true;
    try {
      while (_gira) {
        try {
          final r = await _s.api.getRisposta('${SessionePortali.base}/accesso/schermo', query: {'dopo': '$_numero'});
          if (!mounted) return;
          final n = int.tryParse(r.intestazioni['x-schermo-n'] ?? '') ?? 0;
          if (r.stato == 200 && n > _numero) {
            setState(() {
              _immagine = r.byte;
              _numero = n;
            });
          } else {
            await _aspetta(300);
          }
        } catch (_) {
          if (mounted) await _aspetta(2000);
        }
      }
    } finally {
      _inCiclo = false;
    }
  }

  void _invia(Map<String, Object?> evento) {
    // in ordine: l'ordine dei tasti conta. Il contenuto non si registra
    _coda = _coda.then((_) async {
      if (!mounted || !_s.attiva || _s.stato == 'occupata') return;
      try {
        await _s.api.post('${SessionePortali.base}/accesso/input', evento);
        _erroreMostrato = false;
      } catch (e) {
        if (mounted && !_erroreMostrato) {
          _erroreMostrato = true;
          mostraErrore(context, e);
        }
      }
    });
  }

  KeyEventResult _tasto(FocusNode _, KeyEvent e) {
    final t = HardwareKeyboard.instance;
    switch (azioneTastiera(e, controllo: t.isControlPressed || t.isMetaPressed, maiuscolo: t.isShiftPressed)) {
      case InoltraTastiera(:final evento):
        _invia(evento);
        return KeyEventResult.handled;
      case IncollaTastiera():
        Clipboard.getData(Clipboard.kTextPlain).then((d) {
          if (d?.text?.isNotEmpty ?? false) _invia({'tipo': 'testo', 'testo': d!.text});
        });
        return KeyEventResult.handled;
      case IgnoraTastiera():
        return e is KeyUpEvent && tastiRemoti.containsKey(e.logicalKey) ? KeyEventResult.handled : KeyEventResult.ignored;
    }
  }

  void _clic(String tipo, Offset p, Size riquadro) {
    final q = puntoRemoto(p, riquadro);
    _invia({'tipo': tipo, 'x': q.x, 'y': q.y});
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return LayoutBuilder(builder: (context, v) {
      final larghezza = math.min(v.maxWidth, v.maxHeight * larghezzaRemota / altezzaRemota);
      final riquadro = Size(larghezza, larghezza * altezzaRemota / larghezzaRemota);
      return Align(
        alignment: Alignment.topCenter,
        child: SizedBox.fromSize(
          size: riquadro,
          child: Focus(
            focusNode: _fuoco,
            onKeyEvent: _tasto,
            child: ListenableBuilder(
              listenable: _fuoco,
              builder: (context, figlio) => DecoratedBox(
                position: DecorationPosition.foreground,
                decoration: BoxDecoration(
                  border: Border.all(
                    color: _fuoco.hasFocus ? tema.colorScheme.primary : tema.colorScheme.outlineVariant,
                    width: _fuoco.hasFocus ? 2 : 1,
                  ),
                ),
                child: figlio,
              ),
              child: Semantics(
                label: 'Pagina del portale: fai clic qui per usare mouse e tastiera',
                child: Listener(
                  onPointerDown: (_) => _fuoco.requestFocus(),
                  onPointerSignal: (e) {
                    if (e is! PointerScrollEvent) return;
                    GestureBinding.instance.pointerSignalResolver.register(e, (_) {
                      final q = puntoRemoto(e.localPosition, riquadro);
                      _invia({'tipo': 'rotella', 'x': q.x, 'y': q.y,
                        'dy': (e.scrollDelta.dy * larghezzaRemota / riquadro.width).round().clamp(-5000, 5000)});
                    });
                  },
                  child: GestureDetector(
                    key: const ValueKey('pagina-portale'),
                    behavior: HitTestBehavior.opaque,
                    onTapUp: (d) => _clic('clic', d.localPosition, riquadro),
                    onDoubleTapDown: (d) => _doppio = d.localPosition,
                    onDoubleTap: () => _clic('doppio_clic', _doppio, riquadro),
                    child: ColoredBox(
                      color: tema.colorScheme.surfaceContainerHighest,
                      child: _immagine == null
                          ? const Center(child: Text('In attesa della pagina del portale…'))
                          : Image.memory(_immagine!, fit: BoxFit.fill, gaplessPlayback: true, filterQuality: FilterQuality.medium,
                              errorBuilder: (_, _, _) => const Center(child: Text('Schermata non leggibile'))),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      );
    });
  }
}

/// Scheda «Scarica»: POD, grandezze e periodo, poi l'avanzamento mese per mese.
class ScaricaPortali extends StatefulWidget {
  const ScaricaPortali({super.key, required this.punti, required this.grandezze, required this.ultimoMese, this.suFine});

  final List<Map<String, dynamic>> punti, grandezze;
  final String ultimoMese;
  final VoidCallback? suFine;

  @override
  State<ScaricaPortali> createState() => _ScaricaPortaliState();
}

/// Gli ultimi [n] mesi fino a [ultimo] (AAAA-MM), dal più vecchio.
List<String> ultimiMesi(String ultimo, int n) {
  final a = int.parse(ultimo.substring(0, 4)) * 12 + int.parse(ultimo.substring(5)) - 1;
  return [for (var i = a - n + 1; i <= a; i++) '${i ~/ 12}-${'${i % 12 + 1}'.padLeft(2, '0')}'];
}

class _ScaricaPortaliState extends State<ScaricaPortali> {
  final _scelti = <String>{};
  final _grandezze = <String>{'attiva_prelevata'};
  final _altro = TextEditingController();
  final _aggiunti = <String>{};
  late String _dal = ultimiMesi(widget.ultimoMese, 18).first;
  late String _al = widget.ultimoMese;
  String _cerca = '';
  bool _soloMancanti = true;
  bool _lavoro = false;
  bool _concluso = true;

  @override
  void dispose() {
    _altro.dispose();
    super.dispose();
  }

  Future<void> _fai(Future<void> Function() azione) async {
    setState(() => _lavoro = true);
    try {
      await azione();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  void _aggiungi() {
    final p = _altro.text.replaceAll(RegExp(r'\s'), '').toUpperCase();
    final m = RegExp(r'^IT\d{3}E\d{8}').stringMatch(p);
    if (m == null || p.length > 15) {
      mostraMessaggio(context, 'POD non valido: IT, tre cifre, E, otto cifre');
      return;
    }
    setState(() {
      _aggiunti.add(m);
      _scelti.add(m);
      _altro.clear();
    });
  }

  @override
  Widget build(BuildContext context) {
    final s = context.watch<SessionePortali>();
    final tema = Theme.of(context);
    final l = s.lavoro;
    if (l != null && (l['concluso'] == true) != _concluso) {
      _concluso = l['concluso'] == true;
      if (_concluso) WidgetsBinding.instance.addPostFrameCallback((_) => widget.suFine?.call());
    }
    final mesi = ultimiMesi(widget.ultimoMese, 18);
    final pod = [for (final p in widget.punti) if (p['tipo'] == 'pod') p];
    final noti = {for (final p in pod) p['codice']};
    final righe = [
      for (final c in _aggiunti) if (!noti.contains(c)) {'codice': c},
      ...pod,
    ].where((p) => '${p['codice']} ${p['sede'] ?? ''} ${p['descrizione'] ?? ''}'.toLowerCase().contains(_cerca.toLowerCase())).toList();
    final conImpianti = {for (final p in pod) if (p['immette'] == true) '${p['codice']}'};
    final senzaImpianti = _scelti.difference(conImpianti).length;
    Widget mese(String etichetta, String valore, void Function(String) su) => DropdownButton<String>(
          value: valore,
          items: [for (final m in mesi) DropdownMenuItem(value: m, child: Text('$etichetta $m'))],
          onChanged: (v) => setState(() => su(v!)),
        );
    return ListView(padding: const EdgeInsets.all(16), children: [
      Text('Curve dal portale di e-distribuzione, un mese per file, fino a 18 mesi indietro. Serve circa mezzo minuto per ogni '
          'mese, POD e grandezza. Se nella pagina del portale AURA non trova la grandezza scelta lo dice, e il CSV si importa a '
          'mano.', style: tema.textTheme.bodySmall),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 4, children: [
        for (final g in widget.grandezze)
          if (g['chiave'] != 'produzione')
            FilterChip(
              key: ValueKey('grandezza-${g['chiave']}'),
              label: Text('${g['etichetta']}'),
              selected: _grandezze.contains(g['chiave']),
              onSelected: (v) => setState(() => v ? _grandezze.add('${g['chiave']}') : _grandezze.remove(g['chiave'])),
            ),
      ]),
      if (_grandezze.any((g) => g.endsWith('_immessa')))
        Row(children: [
          Expanded(
            child: Text(senzaImpianti == 0
                ? 'L\'energia immessa c\'è di solito solo dove ci sono impianti di produzione.'
                : 'L\'energia immessa c\'è di solito solo dove ci sono impianti di produzione: $senzaImpianti dei POD scelti sono '
                    'di sedi senza impianti realizzati in AURA.', style: tema.textTheme.bodySmall),
          ),
          TextButton(
            key: const ValueKey('solo-impianti'),
            onPressed: conImpianti.isEmpty
                ? null
                : () => setState(() => _scelti
                    ..clear()
                    ..addAll(conImpianti)),
            child: Text('Scegli i ${conImpianti.length} POD di sedi con impianti'),
          ),
        ]),
      const SizedBox(height: 8),
      Wrap(spacing: 16, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        mese('da', _dal, (v) => _dal = v),
        mese('a', _al, (v) => _al = v),
        Row(mainAxisSize: MainAxisSize.min, children: [
          Checkbox(value: _soloMancanti, onChanged: (v) => setState(() => _soloMancanti = v!)),
          const Text('solo i mesi mancanti o incompleti (e l\'ultimo in archivio)'),
        ]),
        AzioneModifica(
          child: FilledButton.icon(
            key: const ValueKey('scarica-curve'),
            onPressed: _lavoro || !s.pronta || s.canale != 'e_distribuzione' || s.lavoroInCorso || _scelti.isEmpty || _grandezze.isEmpty
                ? null
                : () => _fai(() async {
                      final avvisi = await s.scarica(_scelti.toList(), _grandezze.toList(), _dal, _al, _soloMancanti);
                      if (context.mounted && avvisi.isNotEmpty) mostraMessaggio(context, avvisi.join('. '));
                    }),
            icon: const Icon(Icons.cloud_download_outlined),
            label: Text('Scarica (${_scelti.length} POD)'),
          ),
        ),
        if (!s.pronta && !s.lavoroInCorso) const Text('Prima entra nel portale nella scheda Accedi.'),
      ]),
      if (l != null) _avanzamento(tema, s, l),
      const SizedBox(height: 12),
      Row(children: [
        Expanded(
          child: TextField(
            decoration: const InputDecoration(prefixIcon: Icon(Icons.search), hintText: 'Cerca POD o sede', isDense: true),
            onChanged: (v) => setState(() => _cerca = v),
          ),
        ),
        const SizedBox(width: 12),
        SizedBox(
          width: 220,
          child: TextField(
            key: const ValueKey('altro-pod'),
            controller: _altro,
            decoration: const InputDecoration(labelText: 'Aggiungi un altro POD', isDense: true),
            onSubmitted: (_) => _aggiungi(),
          ),
        ),
        IconButton(onPressed: _aggiungi, tooltip: 'Aggiungi il POD', icon: const Icon(Icons.add)),
        TextButton(
          onPressed: () => setState(() {
            final tutti = {for (final p in righe) p['codice'] as String};
            _scelti.containsAll(tutti) ? _scelti.removeAll(tutti) : _scelti.addAll(tutti);
          }),
          child: const Text('Tutti / nessuno'),
        ),
      ]),
      if (righe.isEmpty) const Padding(padding: EdgeInsets.all(12), child: Text('Nessun POD: aggiungine uno o registra i contatori.')),
      for (final p in righe)
        CheckboxListTile(
          dense: true,
          controlAffinity: ListTileControlAffinity.leading,
          value: _scelti.contains(p['codice']),
          title: Text([p['codice'], if (p['sede'] != null) p['sede']].join(' · ')),
          subtitle: Text([
            for (final x in widget.grandezze)
              if (_grandezze.contains(x['chiave']))
                '${x['etichetta']}: ${switch ((p['grandezze'] as Map?)?[x['chiave']]) {
                  final Map g => 'in archivio da ${g['primo']} a ${g['ultimo']}'
                      '${g['incompleti'] == 0 ? '' : ', ${g['incompleti']} mesi incompleti'}',
                  _ => 'niente in archivio',
                }}',
          ].join(' · ')),
          onChanged: (v) => setState(() => v! ? _scelti.add(p['codice'] as String) : _scelti.remove(p['codice'])),
        ),
    ]);
  }

  Widget _avanzamento(ThemeData tema, SessionePortali s, Map<String, dynamic> l) {
    final risultati = ((l['risultati'] as List?) ?? const []).cast<Map<String, dynamic>>();
    final altri = [for (final r in risultati) if (r['esito'] != 'ok') r];
    final ok = risultati.length - altri.length;
    final totale = (l['totale'] as num? ?? 0).toInt();
    final nomi = {for (final g in widget.grandezze) g['chiave']: '${g['etichetta']}'.toLowerCase()};
    String riga(Map<String, dynamic> r) => '${r['pod']} ${nomi[r['grandezza']] ?? ''} ${r['mese']}';
    const stati = {'in_coda': 'In coda', 'in_corso': 'In corso', 'in_pausa': 'In pausa', 'completato': 'Completato',
        'fermato': 'Fermato', 'errore': 'Errore'};
    return Card(
      key: const ValueKey('avanzamento-curve'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text('${stati[l['stato']] ?? l['stato']}: ${l['fatti']} di $totale mesi · $ok archiviati · '
                '${altri.length} non ottenuti', style: tema.textTheme.titleSmall)),
            ScaricaTabella.mappe(titolo: 'Esiti dello scarico delle curve', compatto: true, elenco: risultati, colonne: {
              'POD': 'pod', 'Grandezza': (r) => nomi[r['grandezza']] ?? r['grandezza'], 'Mese': 'mese', 'Esito': 'esito', 'Intervalli': 'presenti',
              'Intervalli attesi': 'attesi', 'Messaggio': 'messaggio',
            }),
            if (s.inPausa) TextButton(onPressed: _lavoro ? null : () => _fai(s.riprendi), child: const Text('Riprendi')),
            if (s.lavoroInCorso) TextButton(onPressed: _lavoro ? null : () => _fai(s.ferma), child: const Text('Ferma')),
          ]),
          if (s.lavoroInCorso) LinearProgressIndicator(value: totale == 0 ? null : (l['fatti'] as num) / totale),
          if ('${l['messaggio'] ?? ''}'.isNotEmpty)
            Padding(padding: const EdgeInsets.only(top: 6), child: Text('${l['messaggio']}')),
          for (final r in altri.take(60))
            Text('${riga(r)}: ${r['esito'] == 'errore' ? 'errore' : 'non disponibile'} – ${r['messaggio']}',
                style: tema.textTheme.bodySmall),
          for (final r in risultati.where((r) => r['esito'] == 'ok' && '${r['messaggio'] ?? ''}'.isNotEmpty).take(60))
            Text('${riga(r)}: ${r['messaggio']}', style: tema.textTheme.bodySmall),
          for (final r in risultati.where((r) => r['esito'] == 'ok' && (r['presenti'] as num) < (r['attesi'] as num)).take(60))
            Text('${riga(r)}: mese incompleto, ${numeroIt(r['presenti'] as num)} intervalli su '
                '${numeroIt(r['attesi'] as num)}', style: tema.textTheme.bodySmall),
          if ((l['ricognizione'] as List? ?? const []).isNotEmpty)
            ExpansionTile(
              tilePadding: EdgeInsets.zero,
              title: Text('Voci viste nella pagina delle curve (utili a chi segue AURA se una grandezza non si trova)', style: tema.textTheme.bodySmall),
              children: [for (final x in l['ricognizione'] as List) Text('$x', style: tema.textTheme.bodySmall)],
            ),
        ]),
      ),
    );
  }
}
