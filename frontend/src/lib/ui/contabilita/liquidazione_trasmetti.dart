import 'dart:math';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../permessi.dart';
import 'comune.dart';
import 'liquidazione_comuni.dart';

/// Passo 3: contratti confermati e invio agli amministrativi.
class PassoTrasmetti extends StatelessWidget {
  const PassoTrasmetti({super.key, required this.situazione, required this.apri, required this.fatto});

  final Riga situazione;
  final Future<bool> Function(String id) apri;
  final VoidCallback fatto;

  @override
  Widget build(BuildContext context) => ElencoLiquidazione(
        stati: const ['firmata'],
        rup: righe(situazione['rup']),
        apri: apri,
        vuoto: 'Nessuna fattura firmata da trasmettere.',
        testata: const Text('Fatture firmate. Il contratto viene dal CIG: tocca la fattura per cambiarlo, dividerla fra più contratti o scrivere '
            'perché non ha un CIG. Poi scegli quelle da trasmettere.'),
        azioni: (scelte, ricarica) => [
          if (scelte.any((r) => r['confermata'] != true && (r['contratti'] as List).isNotEmpty))
            AzioneModifica(
              child: OutlinedButton.icon(
                  key: const ValueKey('conferma-contratti'),
                  onPressed: () async {
                    final r = await prova(context, () async => await context.read<ApiClient>().post(
                        '$baseLiquidazione/fatture/conferma-contratti', {'fatture': [for (final x in scelte) x['id']]}) as Riga);
                    if (r == null) return;
                    await ricarica();
                    if (context.mounted) await mostraEscluse(context, righe(r['escluse']));
                  },
                  icon: const Icon(Icons.link),
                  label: const Text('Conferma i contratti')),
            ),
          AzioneModifica(
            child: FilledButton.icon(
                key: const ValueKey('trasmetti'),
                onPressed: () async {
                  final inviata = await trasmetti(context, situazione, scelte);
                  if (inviata) fatto();
                },
                icon: const Icon(Icons.send_outlined),
                label: const Text('Trasmetti')),
          ),
        ],
      );
}

/// Apre l'anteprima dell'invio; vero se qualcosa è partito.
Future<bool> trasmetti(BuildContext context, Riga situazione, List<Riga> scelte, {bool nuovoInvio = false}) async =>
    await showDialog<bool>(
        context: context,
        barrierDismissible: false,
        builder: (_) => FinestraTrasmissione(api: context.read<ApiClient>(), situazione: situazione, fatture: scelte, nuovoInvio: nuovoInvio)) ??
    false;

String _nuovaChiave() {
  final r = Random.secure();
  return List.generate(32, (_) => r.nextInt(16).toRadixString(16)).join();
}

class FinestraTrasmissione extends StatefulWidget {
  const FinestraTrasmissione({super.key, required this.api, required this.situazione, required this.fatture, this.nuovoInvio = false});

  final ApiClient api;
  final Riga situazione;
  final List<Riga> fatture;
  final bool nuovoInvio;

  @override
  State<FinestraTrasmissione> createState() => _FinestraTrasmissioneState();
}

class _FinestraTrasmissioneState extends State<FinestraTrasmissione> {
  /// Nasce con la finestra: due clic, o un nuovo tentativo dopo un errore di rete, non mandano due e-mail.
  final _chiave = _nuovaChiave();
  final _nota = TextEditingController();
  final Set<String> _destinatari = {};
  Riga? _a, _esito;
  Object? _errore;
  String? _canale; // email se si può, altrimenti la sola pagina
  bool _lavoro = false;
  late bool _salva = (widget.situazione['impostazioni'] as Map)['salva_nel_contratto'] == true;

  @override
  void initState() {
    super.initState();
    _anteprima();
  }

  @override
  void dispose() {
    _nota.dispose();
    super.dispose();
  }

  Future<void> _anteprima() async {
    try {
      final a = await widget.api.post('$baseLiquidazione/trasmissioni/anteprima', {
        'fatture': [for (final f in widget.fatture) f['id']],
        'nota': _nota.text,
        'nuovo_invio': widget.nuovoInvio,
      }) as Riga;
      if (!mounted) return;
      setState(() {
        if (_a == null) _destinatari.addAll([for (final d in righe(a['destinatari'])) '${d['email']}']);
        _a = a;
        _canale ??= righe(a['canali']).where((c) => c['disponibile'] == true).map((c) => '${c['codice']}').firstOrNull;
        _errore = null;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  List<String> get _pronte => [for (final p in righe(_a?['parti'])) for (final i in p['fatture'] as List) '$i'];

  Future<void> _invia() async {
    setState(() {
      _lavoro = true;
      _errore = null;
    });
    try {
      final r = await widget.api.post('$baseLiquidazione/trasmissioni', {
        'fatture': _pronte,
        'chiave': _chiave,
        'canale': _canale,
        'destinatari': _canale == 'email' ? [..._destinatari] : null,
        'nota': _nota.text.trim(),
        'nuovo_invio': widget.nuovoInvio,
        'salva_nel_contratto': _salva,
      }) as Riga;
      if (mounted) setState(() => _esito = r);
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Widget _risultato(Riga r) {
    final t = (r['trasmissione'] as Map).cast<String, dynamic>(), copia = r['copia'] as Map?;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 8, children: [
      if (r['gia_inviata'] == true) const Nota('Questo invio era già stato fatto: non è partito di nuovo.'),
      EsitoTrasmissione(t),
      if (copia != null) ...[
        Text('Copie nella cartella del contratto: ${(copia['salvati'] as List).length}'),
        for (final a in copia['avvisi'] as List) Text('$a', style: TextStyle(color: Theme.of(context).colorScheme.error)),
      ],
    ]);
  }

  Widget _preparazione(Riga a) {
    final tema = Theme.of(context), parti = righe(a['parti']), bloccate = righe(a['bloccate']), canali = righe(a['canali']);
    return Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 10, children: [
      if (bloccate.isNotEmpty)
        Nota('${quante(bloccate.length)} non partono:\n${[for (final b in bloccate) '• ${b['fornitore'] ?? ''} n. ${b['numero']}: ${b['motivo']}'].join('\n')}', errore: true),
      for (final v in a['avvisi'] as List) Nota('$v'),
      RadioGroup<String>(
        groupValue: _canale,
        onChanged: (v) => setState(() => _canale = v ?? _canale),
        child: Column(children: [
          for (final c in canali)
            RadioListTile<String>(
                key: ValueKey('canale-${c['codice']}'),
                value: '${c['codice']}',
                enabled: c['disponibile'] == true,
                title: Text('${c['nome']}'),
                subtitle: c['motivo'] == null ? null : Text('${c['motivo']}'),
                contentPadding: EdgeInsets.zero,
                dense: true),
        ]),
      ),
      if (_canale == 'pagina')
        const Text('Gli Amministrativi scelti in Amministrazione → Destinatari delle e-mail → Liquidazioni le trovano in «Da liquidare», con i documenti firmati.')
      else ...[
        Text('Destinatari', style: tema.textTheme.titleSmall),
        if (righe(a['destinatari']).isEmpty) const Text('Nessuno: si scelgono in Amministrazione → Destinatari delle e-mail → Liquidazioni.'),
        Wrap(spacing: 8, runSpacing: 4, children: [
          for (final d in [...righe(a['destinatari']), ...righe(a['altri'])])
            FilterChip(
                label: Text('${d['nome']}'),
                tooltip: '${d['email']}',
                selected: _destinatari.contains(d['email']),
                onSelected: (v) => setState(() => v ? _destinatari.add('${d['email']}') : _destinatari.remove(d['email']))),
        ]),
        Text(a['rispondi_a'] == null ? 'Il tuo utente non ha un indirizzo e-mail: le risposte andranno al mittente di AURA.' : 'Le risposte arrivano a ${a['rispondi_a']}.',
            style: tema.textTheme.bodySmall),
        TextField(
            controller: _nota,
            minLines: 1,
            maxLines: 5,
            onEditingComplete: _anteprima,
            onTapOutside: (_) => _anteprima(),
            decoration: const InputDecoration(labelText: 'Nota per gli amministrativi (facoltativa)', isDense: true)),
        for (final (i, p) in parti.indexed)
          ExpansionTile(
            key: ValueKey('parte-$i'),
            tilePadding: EdgeInsets.zero,
            initiallyExpanded: parti.length == 1,
            title: Text('${p['oggetto']}', style: tema.textTheme.bodyMedium),
            subtitle: Text((p['allegati'] as List).isEmpty
                ? 'senza allegati'
                : '${(p['allegati'] as List).length == 1 ? '1 allegato' : '${(p['allegati'] as List).length} allegati'}, ${euro(righe(p['allegati']).fold<int>(0, (s, x) => s + (x['dimensione'] as int)) / 1048576, decimali: 1)} MB'),
            children: [
              Align(alignment: Alignment.centerLeft, child: SelectableText('${p['testo']}', style: tema.textTheme.bodySmall)),
              const SizedBox(height: 6),
              for (final x in righe(p['allegati']))
                Align(alignment: Alignment.centerLeft, child: Text('Allegato: ${x['nome']}', style: tema.textTheme.bodySmall)),
            ],
          ),
      ],
      CheckboxListTile(
          value: _salva,
          onChanged: (v) => setState(() => _salva = v ?? false),
          title: const Text('Copia i documenti firmati nella cartella del contratto'),
          controlAffinity: ListTileControlAffinity.leading,
          contentPadding: EdgeInsets.zero,
          dense: true),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final a = _a, esito = _esito;
    final pronto = _pronte.isNotEmpty && (_canale == 'pagina' || _destinatari.isNotEmpty);
    final partita = esito != null && (esito['trasmissione'] as Map)['stato'] != 'non_inviata';
    return AlertDialog(
      title: Text(esito != null ? 'Esito dell\'invio' : widget.nuovoInvio ? 'Invia di nuovo' : 'Trasmetti agli amministrativi'),
      content: SizedBox(
        width: 680,
        child: SingleChildScrollView(
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
            if (a == null && _errore == null || _lavoro) const LinearProgressIndicator(),
            if (esito != null) _risultato(esito) else if (a != null) _preparazione(a),
            if (_errore != null) Padding(padding: const EdgeInsets.only(top: 8), child: Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error))),
          ]),
        ),
      ),
      actions: esito != null
          ? [FilledButton(onPressed: () => Navigator.pop(context, partita), child: const Text('Chiudi'))]
          : [
              TextButton(onPressed: _lavoro ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
              FilledButton(
                  key: const ValueKey('invia'),
                  onPressed: _lavoro || !pronto ? null : _invia,
                  child: Text('${_canale == 'pagina' ? 'Trasmetti' : 'Invia'} ${quante(_pronte.length)}')),
            ],
    );
  }
}

/// Stato di una trasmissione, parte per parte.
class EsitoTrasmissione extends StatelessWidget {
  const EsitoTrasmissione(this.t, {super.key});

  final Riga t;

  static const nomi = {'inviata': 'Inviata', 'parziale': 'Inviata in parte', 'non_inviata': 'Non inviata', 'in_corso': 'In corso'};

  @override
  Widget build(BuildContext context) {
    final rosso = Theme.of(context).colorScheme.error;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, spacing: 4, children: [
      Text('${nomi[t['stato']] ?? t['stato']}${(t['destinatari'] as List).isEmpty ? ' nella pagina «Da liquidare»' : ' a ${(t['destinatari'] as List).join(', ')}'}',
          style: Theme.of(context).textTheme.titleSmall),
      for (final m in righe(t['messaggi']))
        Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Icon(m['stato'] == 'inviata' ? Icons.check : Icons.error_outline, size: 18, color: m['stato'] == 'inviata' ? null : rosso),
          const SizedBox(width: 6),
          Expanded(
            child: Text([
              '${m['oggetto']}: ${quante((m['fatture'] as List).length)}',
              if (m['stato'] != 'inviata') '${m['errore']}',
              if ((m['rifiutati'] as Map?)?.isNotEmpty ?? false) 'Indirizzi rifiutati dal server: ${(m['rifiutati'] as Map).keys.join(', ')}',
            ].join('\n')),
          ),
        ]),
    ]);
  }
}
