import 'dart:async';

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../bozze/bozza_editor_page.dart';
import '../comuni.dart';
import '../crediti.dart';
import '../permessi.dart';
import 'rapporto.dart';

/// Documenti degli affitti (24/12/2026): i modelli del pacchetto «Documenti degli affitti», l'intestazione della struttura che scrive
/// e la creazione, vuoti da qui o già compilati dalla scheda di un contratto, di un'asta o di un'offerta. Si completano in Atti.

const _gruppi = {
  'Locazioni': ['affitti_attive', 'affitti_passive'],
  'Aste': ['affitti_aste', 'affitti_offerte'],
};
const _da = {
  'affitti_attive': 'locazione attiva', 'affitti_passive': 'locazione passiva', 'affitti_aste': 'asta', 'affitti_offerte': 'offerta',
}; // fmt: skip

Future<Map<String, dynamic>> _leggi(BuildContext context) =>
    context.read<ApiClient>().get('$percorsoAffitti/documenti').then((r) => r as Map<String, dynamic>);

/// Crea l'atto dal modello, con i dati della riga [id] di [tabella] se indicata, e lo apre nell'editor.
Future<void> creaDocumentoAffitti(BuildContext context, String modello, {String? tabella, Object? id}) async {
  try {
    final r = await context.read<ApiClient>().post('$percorsoAffitti/documenti',
        {'modello': modello, 'tabella': ?tabella, 'id': ?id}) as Map<String, dynamic>;
    if (!context.mounted) return;
    final n = r['precompilati'] as int? ?? 0;
    if (n > 0) mostraMessaggio(context, n == 1 ? 'Un dato è già compilato: controllalo' : '$n dati e risposte già compilati: controllali');
    await Navigator.of(context).push(MaterialPageRoute<void>(builder: (_) => BozzaEditorPage(bozzaId: '${r['id']}')));
  } catch (e) {
    if (context.mounted) mostraErrore(context, e);
  }
}

/// «Crea documento» nella scheda di una riga: i modelli che si creano da quella [tabella].
class PulsanteDocumento extends StatelessWidget {
  const PulsanteDocumento({super.key, required this.tabella, required this.riga});

  final String tabella;
  final Map<String, dynamic> riga;

  Future<void> _scegli(BuildContext context) async {
    final List<Map<String, dynamic>> modelli;
    try {
      final r = await _leggi(context);
      modelli = [
        for (final m in (r['modelli'] as List).cast<Map<String, dynamic>>())
          if ((m['tabelle'] as List).contains(tabella)) m,
      ];
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
      return;
    }
    if (!context.mounted) return;
    final scelto = await showDialog<String>(
      context: context,
      builder: (context) => SimpleDialog(title: const Text('Crea documento'), children: [
        for (final m in modelli)
          SimpleDialogOption(
            onPressed: m['installato'] == true ? () => Navigator.pop(context, '${m['codice']}') : null,
            child: Text('${m['titolo']}${m['installato'] == true ? '' : ' (modello non caricato)'}'),
          ),
      ]),
    );
    if (scelto != null && context.mounted) await creaDocumentoAffitti(context, scelto, tabella: tabella, id: riga['id']);
  }

  @override
  Widget build(BuildContext context) {
    if (!vedeScheda(context, 'affitti', 'Documenti') || solaLetturaScheda(context, 'affitti', 'Documenti')) return const SizedBox.shrink();
    return OutlinedButton.icon(
      key: const ValueKey('crea-documento'),
      icon: const Icon(Icons.description_outlined),
      label: const Text('Crea documento'),
      onPressed: () => _scegli(context),
    );
  }
}

class DocumentiAffitti extends StatefulWidget {
  const DocumentiAffitti({super.key});

  @override
  State<DocumentiAffitti> createState() => _DocumentiAffittiState();
}

class _DocumentiAffittiState extends State<DocumentiAffitti> {
  late Future<Map<String, dynamic>> _dati = _leggi(context);

  void _ricarica() => setState(() => _dati = _leggi(context));

  Future<void> _intesta(String? struttura) async {
    try {
      await context.read<ApiClient>().put('$percorsoAffitti/documenti/intestazione', {'struttura_id': struttura});
      if (mounted) _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Widget _intestazione(BuildContext context, Map<String, dynamic> d) {
    final tema = Theme.of(context);
    final i = d['intestazione'] as Map<String, dynamic>;
    final strutture = (d['strutture'] as List).cast<Map<String, dynamic>>();
    final scelta = strutture.any((s) => s['id'] == i['scelta']) ? i['scelta'] as String? : null;
    final mancano = (i['mancano'] as List).join(', ');
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Intestazione dei documenti', style: tema.textTheme.titleSmall),
          const SizedBox(height: 8),
          AzioneModifica(
            child: DropdownButtonFormField<String?>(
              key: ValueKey('intestazione-$scelta'),
              initialValue: scelta,
              isExpanded: true,
              decoration: const InputDecoration(labelText: 'Struttura', border: OutlineInputBorder(), isDense: true),
              items: [
                DropdownMenuItem(value: null, child: Text(i['predefinita'] == null ? 'La struttura di chi scrive' : 'Predefinita: ${i['predefinita']}', overflow: TextOverflow.ellipsis)),
                for (final s in strutture) DropdownMenuItem(value: '${s['id']}', child: Text('${s['nome']}', overflow: TextOverflow.ellipsis)),
              ],
              onChanged: _intesta,
            ),
          ),
          const SizedBox(height: 6),
          Text(
            i['usata'] == null
                ? 'Nessuna struttura amministrativa del patrimonio fra le strutture: aggiungila in Amministrazione → Organizzazione → Dati strutture o scegline una.'
                : mancano.isEmpty
                    ? 'Nome, recapiti, responsabile e qualifica vengono da Amministrazione → Organizzazione → Dati strutture.'
                    : 'Da completare in Amministrazione → Organizzazione → Dati strutture: $mancano.',
            style: tema.textTheme.bodySmall?.copyWith(color: i['usata'] == null || mancano.isNotEmpty ? tema.colorScheme.error : null),
          ),
        ]),
      ),
    );
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final tema = Theme.of(context);
          final modelli = (d['modelli'] as List).cast<Map<String, dynamic>>();
          final mancano = modelli.where((m) => m['installato'] != true).length;
          return ListView(padding: const EdgeInsets.all(12), children: [
            _intestazione(context, d),
            const SizedBox(height: 12),
            Text(
              'Per avere i dati già compilati apri la scheda di un contratto, di un\'asta o di un\'offerta e premi «Crea documento». Da qui il documento nasce '
              'vuoto. Si completa in Atti; le frasi in giallo contengono norme o termini da confermare.',
              style: tema.textTheme.bodySmall,
            ),
            if (mancano > 0)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text(
                  '${mancano == modelli.length ? 'I modelli non sono ancora caricati' : 'Modelli non ancora caricati: $mancano'}. '
                  'Un amministratore li importa da Amministrazione → Pacchetti (pacchetto «Documenti degli affitti»).',
                  style: tema.textTheme.bodySmall?.copyWith(color: tema.colorScheme.error),
                ),
              ),
            for (final g in _gruppi.entries) ...[
              Padding(padding: const EdgeInsets.only(top: 16, bottom: 4), child: Text(g.key, style: tema.textTheme.titleSmall)),
              for (final m in modelli)
                if (g.value.contains((m['tabelle'] as List).first))
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    enabled: m['installato'] == true,
                    leading: const Icon(Icons.description_outlined),
                    title: Text('${m['titolo']}'),
                    subtitle: Text([
                      if (m['descrizione'] != null) '${m['descrizione']}',
                      'Dalla scheda: ${[for (final t in m['tabelle'] as List) _da[t] ?? '$t'].join(', ')}.',
                    ].join(' ')),
                    trailing: AzioneModifica(
                      child: IconButton(
                        key: ValueKey('nuovo-${m['codice']}'),
                        tooltip: 'Crea vuoto',
                        icon: const Icon(Icons.add),
                        onPressed: m['installato'] == true ? () => creaDocumentoAffitti(context, '${m['codice']}') : null,
                      ),
                    ),
                  ),
            ],
          ]);
        },
      );
}

/// Sotto la tabella dell'indice FOI: ultimo controllo sull'ISTAT, «Aggiorna da ISTAT» e fonte. [suNuovi]: il controllo è finito.
class StatoIndiceFoi extends StatefulWidget {
  const StatoIndiceFoi({super.key, required this.suNuovi});

  final VoidCallback suNuovi;

  @override
  State<StatoIndiceFoi> createState() => _StatoIndiceFoiState();
}

class _StatoIndiceFoiState extends State<StatoIndiceFoi> {
  static const _percorso = '$percorsoAffitti/indici/istat';
  Map<String, dynamic>? _stato;
  Timer? _attesa;

  bool get _inCorso => _stato?['in_corso'] == true;

  @override
  void initState() {
    super.initState();
    _leggiStato();
  }

  @override
  void dispose() {
    _attesa?.cancel();
    super.dispose();
  }

  void _mostra(Object? r) {
    if (!mounted) return;
    final prima = _inCorso;
    setState(() => _stato = r as Map<String, dynamic>);
    if (prima && !_inCorso) widget.suNuovi();
    _attesa?.cancel();
    if (_inCorso) _attesa = Timer(const Duration(seconds: 10), _leggiStato);
  }

  Future<void> _leggiStato() async {
    try {
      _mostra(await context.read<ApiClient>().get(_percorso));
    } catch (_) {
      // la tabella resta usabile anche senza lo stato
    }
  }

  Future<void> _aggiorna() async {
    try {
      _mostra(await context.read<ApiClient>().post(_percorso, {}));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final s = _stato;
    final testo = s == null
        ? 'L\'indice si aggiorna da solo dall\'ISTAT.'
        : _inCorso
            ? 'Lettura dall\'ISTAT in corso: può durare qualche minuto.'
            : [
                s['ultimo'] == null ? 'Nessun controllo ancora.' : 'Ultimo controllo ${formatData(s['ultimo'])}: ${s['messaggio'] ?? 'senza esito'}',
                if (s['manca'] != null) 'Manca ${s['manca']}.',
              ].join(' ');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, mainAxisSize: MainAxisSize.min, children: [
      const Divider(height: 1),
      if (_inCorso) const LinearProgressIndicator(minHeight: 2),
      Padding(
        padding: const EdgeInsets.fromLTRB(16, 6, 16, 0),
        child: Wrap(spacing: 12, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          AzioneModifica(
            child: OutlinedButton.icon(
              key: const ValueKey('aggiorna-foi'),
              icon: const Icon(Icons.cloud_download_outlined),
              label: const Text('Aggiorna da ISTAT'),
              onPressed: s == null || _inCorso ? null : _aggiorna,
            ),
          ),
          Text(testo, maxLines: 3, overflow: TextOverflow.ellipsis,
              style: tema.textTheme.bodySmall?.copyWith(color: s?['esito'] == 'ERRORE' && !_inCorso ? tema.colorScheme.error : null)),
        ]),
      ),
      const CreditiPagina(['istat-mcp', 'istat-foi']),
    ]);
  }
}
