import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comuni_bim.dart';
import 'vista_bim.dart';

/// Le rotte delle tavole (api/src/routers/bim_tavole.py).
const percorsoTavole = '$percorsoBim/tavole';

const formatiCarta = <String, String>{'A4': 'A4', 'A3': 'A3', 'A2': 'A2', 'A1': 'A1', 'A0': 'A0'};
const statiSerie = <String, String>{
  'in_lavorazione': 'In lavorazione',
  'condivisa': 'Condivisa',
  'in_verifica': 'In verifica',
  'approvata': 'Approvata',
  'respinta': 'Respinta',
  'superata': 'Superata',
};

Riga? revisioneDi(Riga tavola) => tavola['revisione'] is Map ? oggettoDi(tavola['revisione']) : null;

/// «A3 · 1:100 · rev. 01 del 25/12/2026 · cambiata dopo».
String sottotitoloTavola(Riga t) {
  final r = revisioneDi(t);
  return [
    testoDi(t['formato']),
    testoDi(t['scale']),
    r == null ? 'mai emessa' : 'rev. ${r['indice']} del ${formatData(r['data'])}',
    if (t['cambiata_dopo'] == true) 'cambiata dopo l\'emissione',
  ].where((x) => x.isNotEmpty).join(' · ');
}

/// Miniatura di una tavola; se non c'è ancora, il foglio bianco con il formato.
class MiniaturaTavola extends StatefulWidget {
  const MiniaturaTavola(this.tavola, {super.key});

  final Riga tavola;

  @override
  State<MiniaturaTavola> createState() => _MiniaturaTavolaState();
}

class _MiniaturaTavolaState extends State<MiniaturaTavola> {
  Uint8List? _byte;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void didUpdateWidget(MiniaturaTavola vecchia) {
    super.didUpdateWidget(vecchia);
    if (vecchia.tavola['id'] != widget.tavola['id'] || vecchia.tavola['aggiornato_il'] != widget.tavola['aggiornato_il']) _leggi();
  }

  Future<void> _leggi() async {
    if (widget.tavola['ha_miniatura'] != true) return;
    try {
      final b = await apiDi(context).getBytes('$percorsoTavole/${widget.tavola['id']}/miniatura');
      if (mounted) setState(() => _byte = b);
    } catch (_) {
      // resta il foglio bianco: la miniatura è un aiuto, non un dato
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final vuoto = Center(
      child: Column(mainAxisSize: MainAxisSize.min, children: [
        Icon(Icons.architecture, color: tema.colorScheme.outline),
        Text(testoDi(widget.tavola['formato']), style: tema.textTheme.bodySmall),
      ]),
    );
    return ColoredBox(
      color: Colors.white,
      child: _byte == null ? vuoto : Image.memory(_byte!, fit: BoxFit.contain, gaplessPlayback: true, errorBuilder: (_, _, _) => vuoto),
    );
  }
}

/// Che cosa deve fare il visualizzatore, e che cosa farne alla fine.
class LavoroTavole {
  const LavoroTavole.stampa(Riga this.stampa) : richiesta = null;
  const LavoroTavole.genera(Map<String, Object?> this.richiesta) : stampa = null;

  /// Stampa o emissione aperta con POST /tavole/stampe.
  final Riga? stampa;

  /// Richiesta di generazione di una serie (bim/src/web/dati/genera.ts).
  final Map<String, Object?>? richiesta;

  bool get emissione => stampa?['scopo'] == 'emissione';
}

/// Apre il riquadro che fa il lavoro: disegno nel visualizzatore (un iframe quasi invisibile), avanzamento, annulla, ripresa delle sole
/// tavole non riuscite, unione dei file e scaricamento. Restituisce true se qualcosa è cambiato.
Future<bool> eseguiLavoroTavole(BuildContext context, LavoroTavole lavoro) async =>
    await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => PointerInterceptor(child: RiquadroLavoro(lavoro: lavoro)),
    ) ??
    false;

enum _Fase { avvio, lavoro, unione, fine, errore }

class RiquadroLavoro extends StatefulWidget {
  const RiquadroLavoro({super.key, required this.lavoro});

  final LavoroTavole lavoro;

  /// Le prove mettono qui il loro collegamento.
  static ControlloVistaBim Function() nuovoControllo = ControlloVistaBim.new;

  /// Quanto si aspetta l'avvio del visualizzatore, e ogni quanto si guarda se i file sono uniti.
  static const attesaPronto = Duration(seconds: 60);
  static Duration ogni = const Duration(seconds: 1);

  @override
  State<RiquadroLavoro> createState() => _RiquadroLavoroState();
}

class _RiquadroLavoroState extends State<RiquadroLavoro> {
  late final ControlloVistaBim _controllo = RiquadroLavoro.nuovoControllo();
  late final ApiClient _api = apiDi(context);
  late Riga? _stampa = widget.lavoro.stampa;
  _Fase _fase = _Fase.avvio;
  bool _vista = false; // il visualizzatore è in pagina
  bool _pronto = false;
  bool _cambiato = false;
  bool _annullato = false;
  int _fatte = 0, _totale = 0;
  String _testo = '';
  double? _quota;
  String _errore = '';
  Timer? _attesa;

  /// Tavole non riuscite (numero, motivo) o disegni che non stanno nel foglio.
  final List<(String, String)> _problemi = [];
  List<Riga> _create = const [];
  int _emesse = 0;

  bool get _emissione => widget.lavoro.emissione;
  bool get _genera => widget.lavoro.richiesta != null;
  String get _idStampa => '${_stampa!['id']}';

  @override
  void initState() {
    super.initState();
    _controllo.suMessaggio = _messaggio;
    WidgetsBinding.instance.addPostFrameCallback((_) => _parti());
  }

  @override
  void dispose() {
    _attesa?.cancel();
    _controllo.invia(const {'tipo': 'annulla'});
    _controllo.suMessaggio = null;
    super.dispose();
  }

  void _guasto(String perche) {
    if (!mounted) return;
    _attesa?.cancel();
    setState(() {
      _fase = _Fase.errore;
      _errore = perche;
    });
  }

  Future<void> _parti() async {
    // dai PDF già in archivio non c'è niente da disegnare
    if (_stampa?['sorgente'] == 'emessa') {
      for (final t in elencoDi(_stampa!['tavole'])) {
        if (t['stato'] != 'fatta') _problemi.add((_nome(t), testoDi(t['errore'])));
      }
      return _problemi.isEmpty ? _unisci() : setState(() => _fase = _Fase.fine);
    }
    try {
      final pagina = utf8.decode(await _api.getBytes('/bim3d/index.html'), allowMalformed: true).toLowerCase();
      if (!pagina.contains('<html') || pagina.contains('flutter_bootstrap')) throw 'manca l\'inoltro a /bim3d/';
    } catch (e) {
      return _guasto('Il servizio BIM, che disegna le tavole, non risponde ($e).');
    }
    if (!mounted) return;
    setState(() => _vista = true);
    _attesa = Timer(RiquadroLavoro.attesaPronto, () {
      if (!_pronto) _guasto('Il visualizzatore non si è avviato: controllare la rete e riprovare.');
    });
  }

  void _comincia() {
    _problemi.clear();
    setState(() {
      _fase = _Fase.lavoro;
      _annullato = false;
      _fatte = 0;
      _totale = _genera ? 0 : elencoDi(_stampa!['tavole']).where((t) => t['stato'] != 'fatta').length;
      _testo = 'Preparo…';
      _quota = null;
    });
    _controllo.invia(_genera
        ? {'tipo': 'genera', 'richiesta': widget.lavoro.richiesta}
        : {'tipo': 'stampa', 'tavole': const <Object?>[], 'opzioni': {'stampa': _idStampa}});
  }

  Riga? _tavola(Object? id) => elencoDi(_stampa?['tavole']).where((t) => t['tavola_id'] == id).firstOrNull;

  /// «101 – Pianta piano terra (PE-ARCH)»: in una stampa di più serie il numero si ripete.
  String _nome(Riga t) => [
        [testoDi(t['numero']), testoDi(t['titolo'])].where((x) => x.isNotEmpty).join(' – '),
        if (testoDi(t['serie']).isNotEmpty) '(${testoDi(t['serie'])})',
      ].join(' ');

  void _messaggio(Map<String, Object?> m) {
    if (!mounted) return;
    switch (m['tipo']) {
      case 'pronto':
        if (_pronto) return;
        _pronto = true;
        _attesa?.cancel();
        _comincia();
      case 'errore' when !_pronto:
        _guasto(testoDi(m['messaggio']));
      case 'stampa':
        _avanza(m);
        if (m['fase'] == 'tavola') {
          _cambiato = true;
          if (testoDi(m['errore']).isNotEmpty) _problemi.add((_nome(_tavola(m['tavola']) ?? m), testoDi(m['errore'])));
        }
        if (m['fase'] == 'finita') _disegnate();
      case 'generazione':
        _avanza(m);
        _create = elencoDi(m['create']);
        _cambiato = _cambiato || _create.isNotEmpty;
        if (const {'finita', 'annullata'}.contains(m['fase'])) {
          setState(() {
            _problemi
              ..clear()
              ..addAll([for (final p in elencoDi(m['problemi'])) (testoDi(p['titolo']), testoDi(p['testo']))]);
            _fase = _Fase.fine;
          });
        }
    }
  }

  void _avanza(Map<String, Object?> m) => setState(() {
        _fatte = (m['fatte'] as num?)?.toInt() ?? _fatte;
        _totale = (m['totale'] as num?)?.toInt() ?? _totale;
        _quota = (m['quota'] as num?)?.toDouble();
        _testo = [testoDi(m['numero']), testoDi(m['testo'])].where((x) => x.isNotEmpty).join(': ');
        if (m['fase'] == 'errore') {
          _fase = _Fase.errore;
          _errore = testoDi(m['errore']);
        }
        if (m['fase'] == 'annullata') {
          _annullato = true;
          _fase = _Fase.fine;
        }
      });

  Future<void> _disegnate() async {
    if (_problemi.isNotEmpty) return setState(() => _fase = _Fase.fine);
    return _emissione ? _emetti() : _unisci();
  }

  Future<void> _emetti() async {
    setState(() {
      _fase = _Fase.unione;
      _testo = 'Registro la revisione…';
    });
    try {
      final r = elencoDi(await _api.post('$percorsoTavole/revisioni', {'stampa_id': _idStampa}));
      _cambiato = true;
      if (mounted) {
        setState(() {
          _emesse = r.length;
          _fase = _Fase.fine;
        });
      }
    } catch (e) {
      _guasto('Nessuna revisione è stata emessa. $e');
    }
  }

  Future<void> _unisci({bool incompleta = false}) async {
    setState(() {
      _fase = _Fase.unione;
      _testo = 'Unisco i PDF…';
      _quota = null;
    });
    try {
      var s = oggettoDi(await _api.post('$percorsoTavole/stampe/$_idStampa/componi', {'incompleta': incompleta}));
      while (s['stato'] == 'in_corso') {
        await Future<void>.delayed(RiquadroLavoro.ogni);
        if (!mounted) return;
        s = oggettoDi(await _api.get('$percorsoTavole/stampe/$_idStampa'));
      }
      if (s['stato'] != 'pronta') throw testoDi(s['errore']);
      _cambiato = true;
      if (mounted) {
        setState(() {
          _stampa = s;
          _fase = _Fase.fine;
        });
      }
    } catch (e) {
      _guasto('$e');
    }
  }

  /// Riprende: il visualizzatore rifà solo le tavole che mancano.
  Future<void> _riprendi() async {
    try {
      if (!_genera) _stampa = oggettoDi(await _api.get('$percorsoTavole/stampe/$_idStampa'));
    } catch (e) {
      return _guasto('$e');
    }
    if (!mounted) return;
    if (_pronto) return _comincia();
    setState(() {
      _fase = _Fase.avvio;
      _vista = false;
    });
    await _parti();
  }

  String get _titolo => switch (_fase) {
        _Fase.errore => 'Non riuscito',
        _Fase.fine when _genera => _annullato ? 'Generazione interrotta' : 'Tavole create: ${_create.length}',
        _Fase.fine when _emesse > 0 => _emesse == 1 ? 'Emessa 1 tavola' : 'Emesse $_emesse tavole',
        _Fase.fine when elencoDi(_stampa?['file']).isNotEmpty => 'File pronti',
        _Fase.fine => _annullato ? 'Interrotto' : 'Tavole non riuscite: ${_problemi.length}',
        _ when _genera => 'Genero le tavole',
        _ when _emissione => 'Emissione della revisione',
        _ => 'Stampa in PDF',
      };

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final file = elencoDi(_stampa?['file']);
    final aperta = _fase == _Fase.fine || _fase == _Fase.errore;
    final mancano = !_genera && _problemi.isNotEmpty && file.isEmpty;
    return AlertDialog(
      insetPadding: const EdgeInsets.all(16),
      title: Text(_titolo),
      content: SizedBox(
        width: 520,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            // deve stare in pagina perché il browser non lo rallenti, ma non c'è niente da guardare
            if (_vista) Align(alignment: Alignment.topLeft, child: SizedBox(width: 2, height: 2, child: VistaBim(controllo: _controllo))),
            if (!aperta) ...[
              LinearProgressIndicator(
                value: _fase == _Fase.lavoro && _totale > 0 ? ((_fatte + (_quota ?? 0)) / _totale).clamp(0, 1).toDouble() : null,
                semanticsLabel: 'Avanzamento',
              ),
              const SizedBox(height: 8),
              Semantics(
                liveRegion: true,
                child: Text(_fase == _Fase.avvio
                    ? 'Avvio il visualizzatore…'
                    : [if (_totale > 0 && _fase == _Fase.lavoro) '$_fatte di $_totale', _testo].where((x) => x.isNotEmpty).join(' · ')),
              ),
              if (_problemi.isNotEmpty) Text('Non riuscite finora: ${_problemi.length}', style: TextStyle(color: tema.colorScheme.error)),
              const SizedBox(height: 8),
              const Text('Lasciare aperta questa scheda del browser fino alla fine.'),
            ],
            if (_fase == _Fase.errore) Text(_errore, style: TextStyle(color: tema.colorScheme.error)),
            if (_fase == _Fase.fine) ...[
              for (final (i, f) in file.indexed)
                ListTile(
                  key: ValueKey('scarica-file-$i'),
                  contentPadding: EdgeInsets.zero,
                  leading: Icon(testoDi(f['nome']).endsWith('.zip') ? Icons.folder_zip_outlined : Icons.picture_as_pdf_outlined),
                  title: Text(testoDi(f['nome'])),
                  subtitle: Text([dimensioneFile(f['dimensione']), if (f['pagine'] != null) '${f['pagine']} pagine'].join(' · ')),
                  trailing: const Icon(Icons.download_outlined),
                  onTap: () => salvaFile(_api, '$percorsoTavole/stampe/$_idStampa/file/$i', testoDi(f['nome'])),
                ),
              if (file.isNotEmpty) const Text('I file restano a disposizione 7 giorni in «Stampe».'),
              if (_emesse > 0) const Text('I PDF sono nell\'archivio BIM e non si possono più modificare.'),
              if (mancano)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 8),
                  child: Text(_emissione
                      ? 'Non è stato emesso niente: si emette solo se ci sono tutte.'
                      : 'Il file non è stato fatto: si può riprovare con le sole mancanti, oppure fare un file dichiarato incompleto.'),
                ),
              if (_create.isNotEmpty) Text(_create.map((t) => '${t['numero']} ${t['titolo']}').join('\n')),
            ],
            if (aperta && _problemi.isNotEmpty) ...[
              const Divider(),
              Row(children: [
                Expanded(child: Text(_genera ? 'Da sistemare' : 'Non riuscite', style: tema.textTheme.titleSmall)),
                if (_genera)
                  ScaricaTabella(
                    titolo: 'Tavole non generate',
                    intestazioni: const ['Disegno', 'Motivo'],
                    righe: () => [for (final p in _problemi) [p.$1, p.$2]],
                    compatto: true,
                  ),
              ]),
              for (final (n, t) in _problemi.take(100))
                Padding(padding: const EdgeInsets.symmetric(vertical: 2), child: SelectableText('$n: $t')),
              if (_problemi.length > 100) Text('…e altre ${_problemi.length - 100}.'),
            ],
            if (_fase == _Fase.fine && !_genera && !_emissione)
              Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
                const Text('Elenco degli elaborati:'),
                ScaricaTabella.server(titolo: 'Elenco degli elaborati', percorso: '$percorsoTavole/stampe/$_idStampa/elenco'),
              ]),
          ]),
        ),
      ),
      actions: [
        if (!aperta)
          TextButton(
            key: const ValueKey('lavoro-annulla'),
            onPressed: _fase == _Fase.unione
                ? null
                : _pronto
                    ? () => _controllo.invia(const {'tipo': 'annulla'})
                    : () => Navigator.pop(context, _cambiato),
            child: const Text('Annulla'),
          ),
        if (aperta) ...[
          if (mancano && !_emissione && _fase == _Fase.fine && !_annullato)
            TextButton(
              key: const ValueKey('lavoro-incompleto'),
              onPressed: () => _unisci(incompleta: true),
              child: const Text('File incompleto'),
            ),
          if (file.isEmpty && _emesse == 0 && _stampa?['sorgente'] != 'emessa' && !(_genera && !_annullato && _fase == _Fase.fine))
            OutlinedButton(
              key: const ValueKey('lavoro-riprova'),
              onPressed: _riprendi,
              child: Text(_genera ? 'Riprova' : 'Riprendi dalle mancanti'),
            ),
          FilledButton(
            key: const ValueKey('lavoro-chiudi'),
            onPressed: () => Navigator.pop(context, _cambiato),
            child: const Text('Chiudi'),
          ),
        ],
      ],
    );
  }
}

/// Opzioni di stampa. [suggerito]: nome del file.
Future<Map<String, Object?>?> chiediOpzioniStampa(BuildContext context, {required int tavole, required int emesse, String suggerito = 'Tavole'}) async {
  final o = <String, Object?>{
    'uscita': 'unico', 'titolo': suggerito, 'nome': '{numero}_{titolo}_rev{revisione}', 'formato': null, 'colori': 'colori', 'spessori': 1.0,
    'senza_segnalazioni': false, 'filigrana': '', 'non_approvata': false, 'elenco': true,
  };
  var sorgente = 'attuale';
  final ok = await apriModulo(
    context,
    titolo: tavole == 1 ? 'Stampa di una tavola' : 'Stampa di $tavole tavole',
    etichettaSalva: 'Stampa in PDF',
    contenuto: (context, aggiorna) {
      Widget interruttore(String chiave, String testo, [String? sotto]) => SwitchListTile(
            key: ValueKey('stampa-$chiave'),
            contentPadding: EdgeInsets.zero,
            dense: true,
            title: Text(testo),
            subtitle: sotto == null ? null : Text(sotto),
            value: o[chiave] == true,
            onChanged: (v) => aggiorna(() => o[chiave] = v),
          );
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SceltaBim(
          etichetta: 'Che cosa si stampa',
          valore: sorgente,
          voci: {'attuale': 'Lo stato attuale, ridisegnato dal modello', 'emessa': 'L\'ultima revisione emessa, dall\'archivio (veloce)'},
          onCambia: (v) => aggiorna(() => sorgente = v ?? sorgente),
        ),
        if (sorgente == 'emessa' && emesse < tavole)
          Padding(
            padding: const EdgeInsets.only(top: 4),
            child: Text('${tavole - emesse} tavole non hanno revisioni emesse: resteranno fuori, e il file lo dirà.'),
          ),
        const SizedBox(height: 12),
        SceltaBim(
          etichetta: 'File',
          valore: o['uscita'] as String,
          voci: const {'unico': 'Un PDF unico', 'serie': 'Un PDF per ogni serie', 'zip': 'Un PDF per tavola, in uno ZIP'},
          onCambia: (v) => aggiorna(() => o['uscita'] = v),
        ),
        const SizedBox(height: 12),
        TextFormField(
          initialValue: suggerito,
          maxLength: 200,
          decoration: const InputDecoration(labelText: 'Nome del file', isDense: true, counterText: ''),
          onChanged: (v) => o['titolo'] = v,
        ),
        if (o['uscita'] == 'zip') ...[
          const SizedBox(height: 12),
          TextFormField(
            key: const ValueKey('stampa-nome'),
            initialValue: '${o['nome']}',
            maxLength: 200,
            decoration: const InputDecoration(
              labelText: 'Nome di ogni PDF',
              isDense: true,
              counterText: '',
              helperMaxLines: 3,
              helperText: 'Segnaposto: {numero} {titolo} {revisione} {serie} {codice_serie} {sede} {sede_codice} {formato} {scala} {data} '
                  '{contratto} {cig} {posizione}',
            ),
            onChanged: (v) => o['nome'] = v,
          ),
        ],
        const SizedBox(height: 12),
        Wrap(spacing: 12, runSpacing: 12, children: [
          SceltaBim(
            etichetta: 'Ridimensiona',
            valore: o['formato'] as String?,
            tutti: 'No, formati originali',
            voci: {for (final f in formatiCarta.keys) f: 'Tutto in $f'},
            larghezza: 220,
            onCambia: (v) => aggiorna(() => o['formato'] = v),
          ),
          SceltaBim(
            etichetta: 'Colori',
            valore: o['colori'] as String,
            voci: const {'colori': 'A colori', 'grigi': 'Toni di grigio', 'nero': 'Bianco e nero'},
            larghezza: 160,
            onCambia: (v) => aggiorna(() => o['colori'] = v),
          ),
          SceltaBim(
            etichetta: 'Spessori',
            valore: '${o['spessori']}',
            voci: const {'0.5': '× 0,5', '0.75': '× 0,75', '1.0': '× 1', '1.5': '× 1,5', '2.0': '× 2'},
            larghezza: 110,
            onCambia: (v) => aggiorna(() => o['spessori'] = double.parse(v ?? '1')),
          ),
        ]),
        if (o['formato'] != null)
          const Padding(
            padding: EdgeInsets.only(top: 4),
            child: Text('Su ogni tavola ridotta si scrivono «ridotta» e la scala vera.'),
          ),
        const SizedBox(height: 4),
        if (sorgente == 'attuale') interruttore('senza_segnalazioni', 'Senza le segnalazioni appuntate'),
        interruttore('non_approvata', 'Scrivi «NON APPROVATA»', 'Solo sulle tavole delle serie non approvate'),
        TextFormField(
          maxLength: 40,
          decoration: const InputDecoration(labelText: 'Altra filigrana (es. BOZZA)', isDense: true, counterText: ''),
          onChanged: (v) => o['filigrana'] = v,
        ),
        interruttore('elenco', 'Elenco degli elaborati', o['uscita'] == 'zip' ? 'Foglio Excel nello ZIP' : 'In prima pagina, con i segnalibri'),
      ]);
    },
    salva: () async {
      if (testoDi(o['titolo']).isEmpty) throw 'Scrivere il nome del file.';
      if (o['uscita'] == 'zip' && !'${o['nome']}'.contains('{')) throw 'Nel nome di ogni PDF serve almeno un segnaposto, per esempio {numero}.';
    },
  );
  return ok ? {'sorgente': sorgente, 'opzioni': o} : null;
}

/// Chiede le opzioni, apre la stampa e la esegue.
Future<bool> stampaTavole(BuildContext context, List<Riga> tavole, {String suggerito = 'Tavole'}) async {
  if (tavole.isEmpty) {
    mostraMessaggio(context, 'Scegliere almeno una tavola.');
    return false;
  }
  final scelte = await chiediOpzioniStampa(
    context,
    tavole: tavole.length,
    emesse: tavole.where((t) => revisioneDi(t) != null).length,
    suggerito: suggerito,
  );
  if (scelte == null || !context.mounted) return false;
  try {
    final s = oggettoDi(await apiDi(context).post('$percorsoTavole/stampe', {...scelte, 'tavole': [for (final t in tavole) t['id']]}));
    if (!context.mounted) return false;
    return await eseguiLavoroTavole(context, LavoroTavole.stampa(s));
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return false;
  }
}

/// Un pulsante che modifica, disattivato con «Mostra».
Widget azioneTavole({required String chiave, required IconData icona, required String testo, required VoidCallback? su, bool principale = false}) =>
    AzioneModifica(
      child: principale
          ? FilledButton.icon(key: ValueKey(chiave), onPressed: su, icon: Icon(icona, size: 18), label: Text(testo))
          : OutlinedButton.icon(key: ValueKey(chiave), onPressed: su, icon: Icon(icona, size: 18), label: Text(testo)),
    );
