import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

const percorsoTrasparenzaSito = '/api/v1/trasparenza-sito';

Future<void> apriSito(String indirizzo) => launchUrl(Uri.parse(indirizzo), webOnlyWindowName: '_blank');

/// Stato di un obbligo: etichetta, icona e colore (null = colore del testo secondario).
(String, IconData, Color?) statoObbligo(BuildContext context, String stato) {
  final c = Theme.of(context).colorScheme;
  return switch (stato) {
    'ok' => ('A posto', Icons.check_circle_outline, Colors.green.shade700),
    'in_scadenza' => ('In scadenza', Icons.schedule, Colors.orange.shade800),
    'scaduto' => ('Scaduto', Icons.error_outline, c.error),
    'vuota' => ('Pagina vuota', Icons.error_outline, c.error),
    'errore' => ('Pagina non letta', Icons.link_off, c.error),
    'da_configurare' => ('Manca l\'indirizzo', Icons.edit_location_alt_outlined, null),
    _ => ('Da controllare', Icons.help_outline, null),
  };
}

const frequenze = {
  'tempestivo': 'Tempestivo',
  'trimestrale': 'Ogni trimestre',
  'semestrale': 'Ogni semestre',
  'annuale': 'Ogni anno',
};

const elenchiContratti = {
  'affidamenti': 'Affidamenti diretti',
  'lavori': 'Procedure per lavori',
  'servizi_forniture': 'Procedure per forniture e servizi',
  'somma_urgenza': 'Somma urgenza',
};

/// Trasparenza → Obblighi (22/12/2026): registro degli obblighi di pubblicazione dell'ufficio con lo stato, l'ultima
/// pubblicazione, la scadenza e l'esito del controllo delle pagine (lo fa il worker di notte o con «Controlla ora»).
class ObblighiPage extends StatefulWidget {
  const ObblighiPage({super.key});

  @override
  State<ObblighiPage> createState() => _ObblighiPageState();
}

class _ObblighiPageState extends State<ObblighiPage> {
  late Future<List<Map<String, dynamic>>> _dati = _leggi();
  bool _nonAttivi = false;

  Future<List<Map<String, dynamic>>> _leggi() async {
    final r = await context.read<ApiClient>().get('$percorsoTrasparenzaSito/obblighi') as Map<String, dynamic>;
    return [for (final o in r['obblighi'] as List) o as Map<String, dynamic>];
  }

  void _ricarica() => setState(() {
        _dati = _leggi();
      });

  Future<void> _controlla([int? id]) async {
    try {
      final r = await context.read<ApiClient>().post('$percorsoTrasparenzaSito/controlla', {'id': ?id});
      if (!mounted) return;
      mostraMessaggio(context, 'Controllo chiesto per ${r['richiesti']} obblighi: l\'esito arriva entro qualche minuto (Aggiorna)');
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _modifica(Map<String, dynamic>? o) async {
    final salvato = await showDialog<bool>(context: context, builder: (_) => FinestraObbligo(obbligo: o));
    if ((salvato ?? false) && mounted) _ricarica();
  }

  @override
  Widget build(BuildContext context) => Caricamento<List<Map<String, dynamic>>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, tutti) {
          final righe = [for (final o in tutti) if (_nonAttivi || o['attivo'] == true) o];
          int conta(Set<String> stati) => tutti.where((o) => o['attivo'] == true && stati.contains(o['stato'])).length;
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 12, 12, 8),
              child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Text(
                  '${conta({'scaduto', 'vuota', 'errore'})} da sistemare · ${conta({'in_scadenza'})} in scadenza · '
                  '${conta({'ok'})} a posto',
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                AzioneModifica(
                  child: FilledButton.icon(
                    key: const Key('controlla-tutti'),
                    onPressed: consentito(context, () => _controlla()),
                    icon: const Icon(Icons.travel_explore),
                    label: const Text('Controlla ora il sito'),
                  ),
                ),
                OutlinedButton.icon(onPressed: _ricarica, icon: const Icon(Icons.refresh), label: const Text('Aggiorna')),
                AzioneModifica(
                  child: OutlinedButton.icon(
                    key: const Key('nuovo-obbligo'),
                    onPressed: consentito(context, () => _modifica(null)),
                    icon: const Icon(Icons.add),
                    label: const Text('Aggiungi obbligo'),
                  ),
                ),
                ScaricaTabella(
                  titolo: 'Obblighi di pubblicazione',
                  intestazioni: const [
                    'Codice', 'Titolo', 'Norma', 'Stato', 'Frequenza', 'Responsabile', 'Ultima pubblicazione', 'Scadenza', 'Giorni alla scadenza',
                    'Elementi', 'Esito del controllo', 'Pagina dei dati', 'Portale di pubblicazione', 'Attivo', 'Note',
                  ],
                  righe: () => [
                    for (final o in righe)
                      [
                        o['codice'], o['titolo'], o['norma'], statoObbligo(context, '${o['stato']}').$1, frequenze[o['frequenza']] ?? o['frequenza'],
                        o['responsabile'], o['ultima'], o['scadenza'], o['giorni'], (o['controllo'] as Map?)?['elementi'],
                        (o['controllo'] as Map?)?['messaggio'], o['url'], o['url_portale'], o['attivo'], o['note'],
                      ],
                  ],
                ),
                FilterChip(
                  label: const Text('Anche non attivi'),
                  selected: _nonAttivi,
                  onSelected: (v) => setState(() => _nonAttivi = v),
                ),
              ]),
            ),
            const Divider(height: 1),
            Expanded(
              child: righe.isEmpty
                  ? const Center(child: Text('Nessun obbligo attivo'))
                  : ListView.separated(
                      itemCount: righe.length,
                      separatorBuilder: (_, _) => const Divider(height: 1),
                      itemBuilder: (context, i) => _riga(righe[i]),
                    ),
            ),
          ]);
        },
      );

  Widget _riga(Map<String, dynamic> o) {
    final (etichetta, icona, colore) = statoObbligo(context, '${o['stato']}');
    final controllo = o['controllo'] as Map<String, dynamic>?;
    final portale = o['controllo_portale'] as Map<String, dynamic>?;
    final giorni = o['giorni'] as int?;
    final dettagli = [
      frequenze[o['frequenza']] ?? '${o['frequenza']}',
      if (o['responsabile'] != null) 'responsabile ${o['responsabile']}',
      if (o['ultima'] != null) 'ultima pubblicazione ${formatData(o['ultima'])}',
      if (o['scadenza'] != null)
        'entro il ${formatData(o['scadenza'])}${giorni == null ? '' : giorni < 0 ? ' (scaduto da ${-giorni} gg)' : ' (tra $giorni gg)'}',
      if (controllo?['elementi'] != null) '${controllo!['elementi']} elementi',
    ].join(' · ');
    return ListTile(
      key: Key('obbligo-${o['codice']}'),
      isThreeLine: true,
      leading: Tooltip(message: etichetta, child: Icon(icona, color: colore)),
      title: Text('${o['titolo']}${o['attivo'] == true ? '' : ' (non attivo)'}'),
      subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text(etichetta, style: TextStyle(color: colore, fontWeight: FontWeight.w600)),
        Text(dettagli),
        if (controllo?['messaggio'] != null) Text('${controllo!['messaggio']}'),
        if (controllo?['titolo_ultima'] != null)
          Text('Più recente: ${controllo!['titolo_ultima']}', maxLines: 1, overflow: TextOverflow.ellipsis),
        if (portale != null)
          Text(switch (portale['esito']) {
            'ok' => 'Portale di pubblicazione: ${portale['elementi'] ?? 'contenuti'} elementi',
            'vuota' => 'Portale di pubblicazione: ancora senza contenuti',
            _ => 'Portale di pubblicazione non letto: ${portale['messaggio'] ?? ''}',
          }),
        if (o['in_attesa'] == true) const Text('Controllo in corso o in attesa…'),
      ]),
      trailing: Wrap(children: [
        if (o['url'] != null)
          IconButton(tooltip: 'Apri la pagina', icon: const Icon(Icons.open_in_new), onPressed: () => apriSito('${o['url']}')),
        if (o['url_portale'] != null)
          IconButton(
              tooltip: 'Apri il portale di pubblicazione',
              icon: const Icon(Icons.publish_outlined),
              onPressed: () => apriSito('${o['url_portale']}')),
        if (o['url'] != null || o['url_portale'] != null)
          AzioneModifica(
            child: IconButton(
                tooltip: 'Controlla ora',
                icon: const Icon(Icons.travel_explore),
                onPressed: consentito(context, () => _controlla(o['id'] as int))),
          ),
        AzioneModifica(
          child: IconButton(
              key: Key('modifica-${o['codice']}'),
              tooltip: 'Modifica',
              icon: const Icon(Icons.edit_outlined),
              onPressed: consentito(context, () => _modifica(o))),
        ),
      ]),
    );
  }
}

/// Modifica di un obbligo (o nuovo, [obbligo] null).
class FinestraObbligo extends StatefulWidget {
  const FinestraObbligo({super.key, this.obbligo});

  final Map<String, dynamic>? obbligo;

  @override
  State<FinestraObbligo> createState() => _FinestraObbligoState();
}

class _FinestraObbligoState extends State<FinestraObbligo> {
  static const _campi = [
    ('titolo', 'Titolo', null),
    ('norma', 'Norma', null),
    ('responsabile', 'Responsabile', null),
    ('responsabile_email', 'E-mail del responsabile', 'Riceve il lunedì le scadenze dei suoi obblighi'),
    ('url', 'Pagina dove si leggono i dati', 'La pagina del sito controllata ogni notte'),
    ('url_portale', 'Portale di pubblicazione', 'Solo se è un sito diverso dalla pagina dei dati'),
    ('filtro', 'Conta solo le righe con', 'Per le pagine di tutto l\'ente; più alternative separate da |'),
    ('note', 'Note', null),
  ];
  late final _testi = {
    for (final (c, _, _) in _campi) c: TextEditingController(text: '${widget.obbligo?[c] ?? ''}'),
  };
  late String _frequenza = '${widget.obbligo?['frequenza'] ?? 'tempestivo'}';
  late String? _tabella = widget.obbligo?['tabella'] as String?;
  late String? _manuale = widget.obbligo?['ultima_manuale'] as String?;
  late bool _attivo = widget.obbligo?['attivo'] as bool? ?? true;
  bool _salvo = false;

  @override
  void dispose() {
    for (final t in _testi.values) {
      t.dispose();
    }
    super.dispose();
  }

  Future<void> _salva() async {
    setState(() => _salvo = true);
    final api = context.read<ApiClient>();
    final corpo = {
      for (final e in _testi.entries) e.key: e.value.text.trim(),
      'frequenza': _frequenza,
      'tabella': _tabella,
      'ultima_manuale': _manuale,
      'attivo': _attivo,
    };
    try {
      final id = widget.obbligo?['id'];
      id == null
          ? await api.post('$percorsoTrasparenzaSito/obblighi', corpo)
          : await api.put('$percorsoTrasparenzaSito/obblighi/$id', corpo);
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _salvo = false);
      mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.obbligo == null ? 'Nuovo obbligo' : 'Modifica obbligo'),
        content: SizedBox(
          width: 640,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              for (final (campo, etichetta, aiuto) in _campi)
                Padding(
                  padding: const EdgeInsets.only(bottom: 12),
                  child: TextField(
                    key: Key('campo-$campo'),
                    controller: _testi[campo],
                    maxLines: campo == 'note' ? 3 : 1,
                    decoration: InputDecoration(labelText: etichetta, helperText: aiuto, border: const OutlineInputBorder()),
                  ),
                ),
              DropdownButtonFormField<String>(
                initialValue: _frequenza,
                decoration: const InputDecoration(labelText: 'Frequenza', border: OutlineInputBorder()),
                items: [for (final f in frequenze.entries) DropdownMenuItem(value: f.key, child: Text(f.value))],
                onChanged: (v) => _frequenza = v ?? _frequenza,
              ),
              const SizedBox(height: 12),
              DropdownButtonFormField<String?>(
                initialValue: _tabella,
                decoration: const InputDecoration(
                    labelText: 'Elenco di contratti', helperText: 'Entra nel confronto dei CIG', border: OutlineInputBorder()),
                items: [
                  const DropdownMenuItem(value: null, child: Text('No')),
                  for (final t in elenchiContratti.entries) DropdownMenuItem(value: t.key, child: Text(t.value)),
                ],
                onChanged: (v) => _tabella = v,
              ),
              const SizedBox(height: 12),
              Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                Text('Ultima pubblicazione scritta a mano: ${_manuale == null ? 'nessuna' : formatData(_manuale)}'),
                TextButton(
                  onPressed: () async {
                    final d = await scegliData(context, daIso(_manuale));
                    if (d != null && mounted) setState(() => _manuale = isoData(d));
                  },
                  child: const Text('Scegli'),
                ),
                if (_manuale != null)
                  TextButton(onPressed: () => setState(() => _manuale = null), child: const Text('Togli')),
              ]),
              SwitchListTile(
                contentPadding: EdgeInsets.zero,
                title: const Text('Attivo'),
                value: _attivo,
                onChanged: (v) => setState(() => _attivo = v),
              ),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: _salvo ? null : () => Navigator.pop(context, false), child: const Text('Annulla')),
          FilledButton(key: const Key('salva-obbligo'), onPressed: _salvo ? null : _salva, child: const Text('Salva')),
        ],
      );
}
