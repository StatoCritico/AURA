import 'dart:async';

import 'package:flutter/material.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'classi_it.dart';
import 'comuni_bim.dart';

/// Ricontrollo delle interferenze sulle ultime versioni dei modelli (api/src/routers/bim_coordinamento.py): si riprovano solo
/// quegli elementi. Il risultato si vede qui; la segnalazione la chiude una persona, AURA lo propone soltanto.
const _attesa = Duration(seconds: 3);

bool _inLavorazione(Riga? r) => r != null && const {'in_coda', 'in_corso'}.contains(r['stato']);

/// Nel dettaglio di una segnalazione. Non si vede se la segnalazione non viene da un controllo delle interferenze.
class RicontrollaSegnalazione extends StatefulWidget {
  const RicontrollaSegnalazione({super.key, required this.id, required this.stato, required this.cambiata});

  final String id;

  /// Lo stato della segnalazione: se è già chiusa non si propone di chiuderla.
  final Object? stato;
  final VoidCallback cambiata;

  @override
  State<RicontrollaSegnalazione> createState() => _RicontrollaSegnalazioneState();
}

class _RicontrollaSegnalazioneState extends State<RicontrollaSegnalazione> {
  int _interferenze = 0;
  Riga? _ultimo;
  bool _invio = false;
  Timer? _timer;

  String get _percorso => '$percorsoBim/segnalazioni/${widget.id}/ricontrolla';

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  @override
  void didUpdateWidget(RicontrollaSegnalazione vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.id == widget.id) return;
    _interferenze = 0;
    _ultimo = null;
    _leggi();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _leggi() async {
    _timer?.cancel();
    final id = widget.id;
    try {
      final r = oggettoDi(await apiDi(context).get(_percorso));
      if (!mounted || id != widget.id) return;
      setState(() {
        _interferenze = (r['interferenze'] as num?)?.toInt() ?? 0;
        _ultimo = r['ultimo'] is Map ? oggettoDi(r['ultimo']) : null;
      });
    } catch (_) {
      // il resto della segnalazione si vede lo stesso; si riprova finché il ricontrollo è in corso
    }
    if (mounted && _inLavorazione(_ultimo)) _timer = Timer(_attesa, _leggi);
  }

  Future<void> _ricontrolla() async {
    setState(() => _invio = true);
    try {
      final r = oggettoDi(await apiDi(context).post(_percorso, {}));
      if (!mounted) return;
      setState(() => _ultimo = r);
      _timer = Timer(_attesa, _leggi);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _invio = false);
    }
  }

  Future<void> _chiudi() async {
    try {
      await apiDi(context).patch('$percorsoBim/segnalazioni/${widget.id}', {'stato': 'Chiusa'});
      widget.cambiata();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_interferenze == 0) return const SizedBox.shrink();
    final tema = Theme.of(context);
    final u = _ultimo;
    final chiusa = widget.stato == 'Chiusa';
    final proposta = oggettoDi(u?['riepilogo'])['proposta'];
    return Card(
      key: const ValueKey('ricontrolla'),
      margin: const EdgeInsets.symmetric(vertical: 8),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(_interferenze == 1 ? 'Interferenza' : '$_interferenze interferenze', style: tema.textTheme.titleSmall),
          const SizedBox(height: 4),
          if (u == null)
            const Text('Dopo una versione nuova dei modelli si può riprovare solo questo punto, senza rifare tutta la verifica.')
          else
            EsitoRicontrollo(u),
          if (u?['stato'] == 'pronto' && proposta != null && !chiusa)
            Container(
              key: const ValueKey('ricontrolla-proposta'),
              margin: const EdgeInsets.only(top: 8),
              padding: const EdgeInsets.all(8),
              decoration: BoxDecoration(color: tema.colorScheme.secondaryContainer, borderRadius: BorderRadius.circular(8)),
              child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Text(proposta == 'chiudi'
                    ? 'Il problema non c\'è più: chiudere la segnalazione?'
                    : 'Il problema non risulta più, ma prima di chiudere guarda nel modello: un elemento tolto può essere stato '
                        'ridisegnato con un altro codice.'),
                AzioneModifica(
                  child: TextButton(key: const ValueKey('ricontrolla-chiudi'), onPressed: _chiudi, child: const Text('Chiudi la segnalazione')),
                ),
              ]),
            ),
          const SizedBox(height: 4),
          AzioneModifica(
            child: OutlinedButton.icon(
              key: const ValueKey('ricontrolla-avvia'),
              onPressed: _invio || _inLavorazione(u) ? null : _ricontrolla,
              icon: const Icon(Icons.published_with_changes, size: 18),
              label: const Text('Ricontrolla sulle ultime versioni'),
            ),
          ),
        ]),
      ),
    );
  }
}

/// Com'è andato un ricontrollo: il riassunto, le versioni usate e le interferenze una per una.
class EsitoRicontrollo extends StatelessWidget {
  const EsitoRicontrollo(this.dati, {super.key});

  final Riga dati;

  static const _mostrate = 6;

  static String riassunto(Riga r) {
    num n(String k) => r[k] is num ? r[k] as num : 0;
    if (n('interferenze') == 1) return '';
    return [
      if (n('risolte') > 0) '${n('risolte')} non ci sono più',
      if (n('presenti') > 0) '${n('presenti')} ci sono ancora',
      if (n('assenti') > 0) '${n('assenti')} con un elemento non più presente',
      if (n('non_verificabili') > 0) '${n('non_verificabili')} non verificabili',
    ].join(', ');
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    if (_inLavorazione(dati)) {
      return Row(children: [
        const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2, semanticsLabel: 'In corso')),
        const SizedBox(width: 8),
        Expanded(child: Text(testoDi(dati['errore']).isEmpty ? 'Ricontrollo in corso…' : testoDi(dati['errore']))),
      ]);
    }
    if (dati['stato'] == 'errore') {
      return Text('Ricontrollo non riuscito: ${testoDi(dati['errore'])}', style: TextStyle(color: tema.colorScheme.error));
    }
    final r = oggettoDi(dati['riepilogo']);
    final esiti = elencoDi(dati['esiti']);
    final modelli = elencoDi(r['modelli']);
    String versioni(Riga m) => '${testoDi(m['titolo'])} ${m['da'] == m['a'] ? 'v${m['a']}' : 'v${m['da']} → v${m['a']}'}';
    (IconData, Color) segno(Object? esito) => switch (esito) {
          'risolta' => (Icons.check_circle_outline, Colors.green.shade800),
          'presente' => (Icons.error_outline, tema.colorScheme.error),
          'assente' => (Icons.remove_circle_outline, Colors.orange.shade900),
          _ => (Icons.help_outline, tema.colorScheme.onSurfaceVariant),
        };
    String nomi(Riga e) => [
          for (final l in ['a', 'b'])
            if (oggettoDi(e[l]) case final x) testoDi(x['nome']).isEmpty ? nomeClasse(x['classe']) : testoDi(x['nome']),
        ].join(' – ');
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (riassunto(r).isNotEmpty) Text(riassunto(r), key: const ValueKey('ricontrollo-riassunto'), style: tema.textTheme.titleSmall),
      for (final e in esiti.take(_mostrate))
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 2),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(segno(e['esito']).$1, size: 18, color: segno(e['esito']).$2),
            const SizedBox(width: 6),
            Expanded(child: Text(esiti.length == 1 ? testoDi(e['testo']) : '${nomi(e)}: ${testoDi(e['testo'])}')),
          ]),
        ),
      Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        if (esiti.length > _mostrate) Text('… e altre ${esiti.length - _mostrate}', style: tema.textTheme.bodySmall),
        ScaricaTabella.mappe(titolo: 'Ricontrollo delle interferenze', compatto: true, elenco: esiti, colonne: {
          'Elementi': (e) => nomi(oggettoDi(e)),
          'Esito': 'testo',
          'Prima (mm)': 'prima_mm',
          'Adesso (mm)': 'distanza_mm',
        }),
      ]),
      Text(
        [
          dataOra(dati['finita_il']),
          if (r['versioni_nuove'] == false) 'le versioni dei modelli sono le stesse di prima',
          modelli.map(versioni).join(', '),
        ].where((x) => x.isNotEmpty).join(' · '),
        style: tema.textTheme.bodySmall,
      ),
    ]);
  }
}

/// Riprova alcuni esiti di una verifica e mostra il risultato. true se si è scelto di segnare come risolti quelli che non
/// ci sono più.
Future<bool> apriRicontrollo(BuildContext context, {required String verifica, required List<String> chiavi}) async {
  final api = apiDi(context);
  final Riga avviato;
  try {
    avviato = oggettoDi(await api.post('$percorsoBim/verifiche/$verifica/ricontrolla', {'chiavi': chiavi}));
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
    return false;
  }
  if (!context.mounted) return false;
  final risolte = <String>[];
  final segna = !soloConsultazione(context);
  final ok = await apriModulo(
    context,
    titolo: 'Ricontrollo sulle ultime versioni',
    etichettaSalva: 'Segna come risolte',
    larghezza: 560,
    contenuto: (_, aggiorna) => _Attesa(avviato, su: (r) {
      risolte
        ..clear()
        ..addAll([for (final e in elencoDi(r['esiti'])) if (e['esito'] == 'risolta' && e['incerta'] != true) '${e['chiave']}']);
    }),
    salva: !segna
        ? null
        : () async {
            if (risolte.isEmpty) throw 'Nessuna di queste interferenze risulta risolta.';
            await api.put('$percorsoBim/verifiche/$verifica/esiti', {'chiavi': risolte, 'stato': 'risolto'});
          },
  );
  return ok;
}

class _Attesa extends StatefulWidget {
  const _Attesa(this.iniziale, {required this.su});

  final Riga iniziale;
  final ValueChanged<Riga> su;

  @override
  State<_Attesa> createState() => _AttesaState();
}

class _AttesaState extends State<_Attesa> {
  late Riga _r = widget.iniziale;
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _aspetta();
  }

  void _aspetta() {
    if (_inLavorazione(_r)) _timer = Timer(_attesa, _leggi);
  }

  Future<void> _leggi() async {
    try {
      final r = oggettoDi(await apiDi(context).get('$percorsoBim/ricontrolli/${_r['id']}'));
      if (!mounted) return;
      setState(() => _r = r);
      widget.su(r);
    } catch (_) {
      // si riprova al giro dopo
    }
    if (mounted) _aspetta();
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => EsitoRicontrollo(_r);
}
