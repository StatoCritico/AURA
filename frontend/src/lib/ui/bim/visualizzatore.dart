import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../contabilita/computo_ifc.dart' show ElementoNelComputo;
import '../permessi.dart';
import 'api_bim.dart';
import 'codici_cerca.dart';
import 'comuni_bim.dart';
import 'correzioni.dart';
import 'sedi.dart';
import 'segnalazione_nuova.dart';
import 'stato_bim.dart';
import 'vista_bim.dart';

/// BIM → Visualizzatore ed Esplora: la barra con i modelli aperti e, sotto, la pagina del servizio `bim` (albero delle
/// classi, piani, sezioni, misure, ricerche: tutto nell'iframe).
class VisualizzatoreBim extends StatefulWidget {
  const VisualizzatoreBim({super.key, this.modo = 'visualizzatore', this.controllo});

  final String modo;

  /// Per le prove: collegamento con il visualizzatore.
  final ControlloVistaBim? controllo;

  @override
  State<VisualizzatoreBim> createState() => _VisualizzatoreBimState();
}

class _VisualizzatoreBimState extends State<VisualizzatoreBim> {
  late final ControlloVistaBim _controllo = widget.controllo ?? ControlloVistaBim();

  /// GUID dell'elemento scelto nel modello, se è uno solo: se ne aprono codice, impianto censito e documenti.
  String? _scelto;

  void _messaggio(Map<String, Object?> m) {
    if (m['tipo'] == 'correggi') {
      if (!vedeScheda(context, 'bim', 'Modelli') || solaLetturaScheda(context, 'bim', 'Modelli')) {
        mostraMessaggio(context, 'Per correggere i dati serve il permesso «Usa» su BIM → Modelli: nasce una versione nuova del modello.');
        return;
      }
      final ricerca = oggettoDi(m['ricerca']);
      final versioni = {for (final v in vociDi(ricerca['versioni'])) '$v'};
      final modelli = [for (final a in context.read<StatoBim>().aperti) if (versioni.contains(a.versione)) a];
      if (modelli.isNotEmpty) correggiModello(context, modelli, ricerca: ricerca);
      return;
    }
    if (m['tipo'] != 'selezione') return;
    final elementi = elencoDi(m['elementi']);
    final guid = elementi.length == 1 ? testoDi(elementi.first['guid']) : '';
    if (guid != (_scelto ?? '')) setState(() => _scelto = guid.isEmpty ? null : guid);
  }

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    if (stato.sede == null) return const ServeLaSede(perche: 'Il visualizzatore apre i modelli di una sede.');
    return Column(children: [
      BarraModelli(
        controllo: _controllo,
        altro: _scelto == null || stato.aperti.isEmpty
            ? null
            : Row(mainAxisSize: MainAxisSize.min, children: [
                if (ElementoNelComputo.disponibile(context))
                  IconButton(
                    key: const ValueKey('bim-elemento-computo'),
                    tooltip: 'Dove è misurato l\'elemento scelto nei computi',
                    icon: const Icon(Icons.calculate_outlined),
                    onPressed: () => showDialog<void>(context: context, builder: (_) => ElementoNelComputo(api: context.read<ApiClient>(), guid: _scelto!)),
                  ),
                IconButton(
                key: const ValueKey('bim-codice-elemento'),
                tooltip: 'Codice, impianto censito e documenti dell\'elemento scelto',
                icon: const Icon(Icons.pin_outlined),
                onPressed: () => apriCodiceElemento(context, _scelto!),
              ),
              ]),
      ),
      Expanded(child: QuadroBim(modo: widget.modo, controllo: _controllo, suMessaggio: _messaggio)),
    ]);
  }
}

/// I modelli aperti insieme (si tolgono con la X), «Modelli» per sceglierli e «Segnala» per una segnalazione BCF con la
/// vista di adesso. Una riga sola, che scorre: lo spazio è del modello.
class BarraModelli extends StatelessWidget {
  const BarraModelli({super.key, required this.controllo, this.altro});

  final ControlloVistaBim controllo;

  /// Un pulsante in più, prima di «Segnala».
  final Widget? altro;

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    return SizedBox(
      height: 48,
      child: Row(children: [
        const SizedBox(width: 8),
        TextButton.icon(
          key: const ValueKey('bim-scegli-modelli'),
          onPressed: () => scegliModelli(context),
          icon: const Icon(Icons.layers_outlined, size: 18),
          label: const Text('Modelli'),
        ),
        Expanded(
          child: ListView(scrollDirection: Axis.horizontal, padding: const EdgeInsets.symmetric(horizontal: 4), children: [
            for (final m in stato.aperti)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 3),
                child: Center(
                  child: InputChip(
                    avatar: Icon(iconaDisciplina(m.disciplina), size: 16),
                    label: Text(m.etichetta),
                    visualDensity: VisualDensity.compact,
                    deleteButtonTooltipMessage: 'Togli ${m.titolo}',
                    onDeleted: () => stato.cambia(m),
                  ),
                ),
              ),
            for (final n in stato.nuvole.entries)
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 3),
                child: Center(
                  child: InputChip(
                    avatar: const Icon(Icons.blur_on, size: 16),
                    label: Text(n.value),
                    visualDensity: VisualDensity.compact,
                    deleteButtonTooltipMessage: 'Togli ${n.value}',
                    onDeleted: () => stato.togliNuvola(n.key),
                  ),
                ),
              ),
          ]),
        ),
        ?altro,
        if (stato.aperti.isNotEmpty)
          // le segnalazioni sono di «Cantiere e BCF»: conta il permesso di quella scheda
          AzioneModifica(
            consultazione: !vedeScheda(context, 'bim', 'Cantiere e BCF') || solaLetturaScheda(context, 'bim', 'Cantiere e BCF'),
            child: Builder(builder: (context) {
              void segnala() => controllo.invia(const {'tipo': 'viewpoint?'});
              const chiave = ValueKey('bim-segnala');
              // sul telefono lo spazio è dei nomi dei modelli
              return MediaQuery.sizeOf(context).width < 600
                  ? IconButton(key: chiave, tooltip: 'Segnala', onPressed: segnala, icon: const Icon(Icons.add_comment_outlined))
                  : TextButton.icon(
                      key: chiave,
                      onPressed: segnala,
                      icon: const Icon(Icons.add_comment_outlined, size: 18),
                      label: const Text('Segnala'),
                    );
            }),
          ),
        const SizedBox(width: 8),
      ]),
    );
  }
}

/// Finestra per scegliere quali modelli della sede aprire insieme (l'ultima versione pronta di ognuno).
Future<void> scegliModelli(BuildContext context) async {
  final stato = context.read<StatoBim>();
  final scelti = await showDialog<List<ModelloAperto>>(
    context: context,
    builder: (_) => PointerInterceptor(child: _ScegliModelli(sede: stato.sedeId!, aperti: stato.aperti)),
  );
  if (scelti != null) stato.apri(scelti);
}

class _ScegliModelli extends StatefulWidget {
  const _ScegliModelli({required this.sede, required this.aperti});

  final String sede;
  final List<ModelloAperto> aperti;

  @override
  State<_ScegliModelli> createState() => _ScegliModelliState();
}

class _ScegliModelliState extends State<_ScegliModelli> {
  late Future<List<Riga>> _modelli = ApiBim(apiDi(context)).modelli(widget.sede);
  late List<ModelloAperto> _scelti = [...widget.aperti];

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Modelli da aprire insieme'),
        insetPadding: const EdgeInsets.all(12),
        content: SizedBox(
          width: 520,
          height: 420,
          child: Caricamento<List<Riga>>(
            future: _modelli,
            riprova: () => setState(() {
              _modelli = ApiBim(apiDi(context)).modelli(widget.sede);
            }),
            builder: (context, modelli) => modelli.isEmpty
                ? const Center(child: Text('Nessun modello per questa sede: caricali dalla scheda Modelli.', textAlign: TextAlign.center))
                : ListView(children: [
                    for (final m in modelli) _riga(m),
                  ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(
            key: const ValueKey('bim-apri-scelti'),
            onPressed: _scelti.isEmpty && widget.aperti.isEmpty ? null : () => Navigator.pop(context, _scelti),
            child: Text(_scelti.isNotEmpty ? 'Apri (${_scelti.length})' : (widget.aperti.isEmpty ? 'Apri' : 'Chiudi tutti')),
          ),
        ],
      );

  Widget _riga(Riga m) {
    final id = '${m['id']}';
    final pronta = versioniDi(m).where((v) => v['stato'] == 'pronto').firstOrNull;
    final gia = _scelti.where((a) => a.modello == id).firstOrNull;
    return CheckboxListTile(
      value: gia != null,
      onChanged: pronta == null && gia == null
          ? null
          : (v) => setState(() => _scelti = [
                for (final a in _scelti) if (a.modello != id) a,
                if (v == true) aperto(m, pronta!),
              ]),
      title: Text(testoDi(m['titolo'])),
      subtitle: Text([
        disciplineBim[m['disciplina']] ?? '',
        fasiBim[m['fase']] ?? '',
        if (gia?.numero != null) 'versione ${gia!.numero}' else if (pronta != null) 'versione ${pronta['numero']}' else 'non ancora pronto',
      ].where((x) => x.isNotEmpty).join(' · ')),
    );
  }
}

/// Il visualizzatore nell'iframe, con quello che serve intorno: prima si controlla che il servizio `bim` risponda; se
/// non risponde c'è scritto che cosa fare, mai un riquadro vuoto. Il protocollo è in progettazione/aura_bim.md.
class QuadroBim extends StatefulWidget {
  const QuadroBim({super.key, required this.modo, required this.controllo, this.suMessaggio, this.tavola});

  final String modo;
  final ControlloVistaBim controllo;

  /// Con il modo «carta»: la tavola da aprire. Le sue finestre aprono da sé i modelli che servono.
  final String? tavola;

  /// I messaggi che interessano a chi ospita il quadro (ids, selezione).
  final void Function(Map<String, Object?> messaggio)? suMessaggio;

  /// Quanto si aspetta il «pronto» della pagina prima di dirlo (il primo avvio scarica i componenti).
  static const attesaPronto = Duration(seconds: 30);

  /// Ogni quanto si chiede la vista di adesso, per ritrovarla tornando sulla scheda.
  static const ogniStato = Duration(seconds: 5);

  @override
  State<QuadroBim> createState() => _QuadroBimState();
}

enum _Servizio { controllo, attivo, spento }

class _QuadroBimState extends State<QuadroBim> {
  _Servizio _servizio = _Servizio.controllo;
  String _motivo = '';
  late final StatoBim _stato = context.read<StatoBim>();
  bool _pronto = false;
  bool _lento = false;
  bool _caricati = false;
  String? _errore;
  String _inviati = '';
  Timer? _attesa;
  Timer? _memoria;

  @override
  void initState() {
    super.initState();
    widget.controllo.suMessaggio = _messaggio;
    _stato.addListener(_suStato);
    _verifica();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    _memoria?.cancel();
    _stato.removeListener(_suStato);
    if (widget.controllo.suMessaggio == _messaggio) widget.controllo.suMessaggio = null;
    super.dispose();
  }

  /// La pagina del servizio c'è? Senza l'inoltro in nginx al suo posto risponderebbe l'app stessa.
  Future<void> _verifica() async {
    setState(() {
      _servizio = _Servizio.controllo;
      _errore = null;
    });
    String? motivo;
    try {
      final pagina = utf8.decode(await apiDi(context).getBytes('/bim3d/index.html'), allowMalformed: true).toLowerCase();
      if (!pagina.contains('<html') || pagina.contains('flutter_bootstrap')) {
        motivo = 'All\'indirizzo /bim3d/ non c\'è il visualizzatore: manca l\'inoltro al servizio.';
      }
    } on ApiException catch (e) {
      motivo = switch (e.status) {
        503 => 'Su questa installazione il servizio non è configurato (variabile BIM_URL).',
        502 || 504 => 'Il servizio è configurato ma è fermo o non si raggiunge.',
        _ => 'Risposta del server: $e.',
      };
    } catch (e) {
      motivo = 'Il server non risponde: $e';
    }
    if (!mounted) return;
    setState(() {
      _servizio = motivo == null ? _Servizio.attivo : _Servizio.spento;
      _motivo = motivo ?? '';
      _pronto = _lento = _caricati = false;
      _inviati = '';
    });
    _aspetta();
  }

  /// Da quando l'iframe è in pagina (con almeno un modello scelto) si aspetta il suo «pronto».
  void _aspetta() {
    _attesa?.cancel();
    if (_servizio != _Servizio.attivo || (_stato.nienteDaAprire && widget.tavola == null)) return;
    _attesa = Timer(QuadroBim.attesaPronto, () {
      if (mounted && !_pronto) setState(() => _lento = true);
    });
  }

  void _suStato() {
    if (!mounted || widget.tavola != null) return;
    if (_stato.nienteDaAprire) {
      // l'iframe esce dalla pagina: al prossimo modello riparte da capo
      _attesa?.cancel();
      _memoria?.cancel();
      _pronto = _lento = _caricati = false;
      _inviati = '';
      return;
    }
    if (!_pronto) {
      if (!(_attesa?.isActive ?? false) && !_lento) _aspetta();
      return;
    }
    if (_daAprire != _inviati) {
      _apri();
    } else if (_caricati && _stato.daMostrare) {
      _stato.prendiDaMostrare().forEach(widget.controllo.invia);
    }
  }

  /// Modelli e rilievi aperti, in una riga da confrontare.
  String get _daAprire => [for (final m in _stato.aperti) m.versione, ..._stato.nuvole.keys].join('|');

  void _apri() {
    _inviati = _daAprire;
    _caricati = false;
    widget.controllo.invia({
      'tipo': 'apri',
      'versioni': [for (final m in _stato.aperti) m.messaggio],
      if (_stato.nuvole.isNotEmpty) 'nuvole': [..._stato.nuvole.keys],
      'modo': widget.modo,
      'permesso': soloConsultazione(context) ? 'mostra' : 'usa',
      'tema': Theme.of(context).brightness == Brightness.dark ? 'scuro' : 'chiaro',
      'sede_id': _stato.sede?['id'],
      if (widget.tavola != null) 'tavola': widget.tavola,
      // il nome della finestra a pieno schermo
      'sede_nome': _stato.sede == null ? '' : nomeSede(_stato.sede!),
    });
  }

  void _messaggio(Map<String, Object?> m) {
    if (!mounted) return;
    switch (m['tipo']) {
      case 'pronto':
        _attesa?.cancel();
        setState(() {
          _pronto = true;
          _lento = false;
        });
        _apri();
      case 'caricato':
        _caricati = true;
        if (widget.tavola != null) break; // la vista del 3D non c'entra con il foglio
        // lo stato si chiede ogni tanto: cambiando scheda l'iframe sparisce e non farebbe in tempo a darlo
        _memoria?.cancel();
        _memoria = Timer.periodic(QuadroBim.ogniStato, (_) => widget.controllo.invia(const {'tipo': 'stato?'}));
        final mostrare = _stato.prendiDaMostrare();
        // la vista di prima, a meno che non si sia venuti a vedere altro
        if (mostrare.isEmpty && _stato.vista != null) widget.controllo.invia({'tipo': 'vista', 'dati': _stato.vista});
        mostrare.forEach(widget.controllo.invia);
        if (_errore != null) setState(() => _errore = null);
      case 'stato':
        _stato.vista = m['dati'];
      case 'viewpoint':
        nuovaSegnalazioneDaVista(context, bcf: m['bcf'], immagine: m['immagine'] as String?);
      case 'errore':
        _attesa?.cancel(); // se arriva prima del «pronto» la pagina ha già detto perché non parte
        setState(() => _errore = testoDi(m['messaggio']));
    }
    widget.suMessaggio?.call(m);
  }

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    switch (_servizio) {
      case _Servizio.controllo:
        return const Center(child: CircularProgressIndicator(semanticsLabel: 'Controllo del servizio BIM'));
      case _Servizio.spento:
        return ServizioBimSpento(motivo: _motivo, riprova: _verifica);
      case _Servizio.attivo:
        break;
    }
    if (stato.nienteDaAprire && widget.tavola == null) {
      return RiquadroAvviso(
        icona: Icons.layers_outlined,
        titolo: 'Scegli i modelli da aprire',
        righe: const ['Si possono aprire più modelli insieme, per esempio architettonico, strutture e impianti.'],
        azioni: [
          FilledButton.icon(
            key: const ValueKey('bim-scegli-modelli-vuoto'),
            onPressed: () => scegliModelli(context),
            icon: const Icon(Icons.layers_outlined),
            label: const Text('Scegli i modelli'),
          ),
        ],
      );
    }
    final tema = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (_lento)
        _striscia(tema, 'Il visualizzatore non si è ancora avviato. Se la rete è lenta attendi; altrimenti riprova.', _verifica),
      if (_errore != null) _striscia(tema, _errore!, () => setState(() => _errore = null), etichetta: 'Chiudi'),
      Expanded(child: VistaBim(controllo: widget.controllo)),
    ]);
  }

  Widget _striscia(ThemeData tema, String testo, VoidCallback azione, {String etichetta = 'Riprova'}) => Material(
        color: tema.colorScheme.errorContainer,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 8, 4),
          child: Row(children: [
            Expanded(
              child: Semantics(
                liveRegion: true,
                child: Text(testo, style: TextStyle(color: tema.colorScheme.onErrorContainer)),
              ),
            ),
            TextButton(onPressed: azione, child: Text(etichetta)),
          ]),
        ),
      );
}

/// Il servizio dei modelli non risponde: che cosa vuol dire e che cosa fare.
class ServizioBimSpento extends StatelessWidget {
  const ServizioBimSpento({super.key, required this.motivo, required this.riprova});

  final String motivo;
  final VoidCallback riprova;

  @override
  Widget build(BuildContext context) {
    final configura = vedeScheda(context, 'bim', 'Configurazione');
    return RiquadroAvviso(
      key: const ValueKey('bim-servizio-spento'),
      icona: Icons.cloud_off_outlined,
      errore: true,
      titolo: 'Il servizio BIM non risponde',
      righe: [
        'I modelli e le segnalazioni restano in archivio, ma per ora non si possono vedere in 3D.',
        configura
            ? 'In Configurazione → Installazione c\'è lo stato del servizio e che cosa manca per avviarlo.'
            : 'Chiedi all\'amministratore di controllare BIM → Configurazione → Installazione.',
        if (motivo.isNotEmpty) motivo,
      ],
      azioni: [
        FilledButton.icon(onPressed: riprova, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
        if (configura)
          TextButton(
            onPressed: () => context.read<StatoBim>().vaiA?.call('Configurazione'),
            child: const Text('Apri Configurazione'),
          ),
      ],
    );
  }
}
