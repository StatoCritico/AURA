import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../comuni.dart';
import '../crediti.dart';
import '../permessi.dart';
import 'strumenti_server_mcp.dart'; // A5: classificazione degli strumenti (mikeoss/strumenti)
import '../scarica_tabella.dart';
import 'anac.dart';
import 'protocollo.dart';
import 'siseps.dart';

/// Archivi → Server MCP (AURA, 29/11/2026): i server Model Context Protocol che danno ad AURA dati
/// esterni (norme di Normattiva, dati catastali di Zornade, contratti pubblici di ANAC...). Una
/// sottoscheda per server: indirizzo, chiave API (salvata cifrata, mai mostrata), attivo, prova
/// della connessione con l'elenco degli strumenti. API: /api/v1/archivi/mcp.
class ServerMcpPanel extends StatefulWidget {
  const ServerMcpPanel({super.key});

  @override
  State<ServerMcpPanel> createState() => _ServerMcpPanelState();
}

class _ServerMcpPanelState extends State<ServerMcpPanel> {
  late Future<List<Map<String, dynamic>>> _server;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<List<Map<String, dynamic>>> _leggi() async =>
      ((await apiDi(context).get('/api/v1/archivi/mcp') as Map)['server'] as List).cast<Map<String, dynamic>>();

  void _carica() => setState(() {
    _dati = null;
    _server = _leggi();
  });

  /// Dati già letti: dopo una modifica si aggiornano senza ricostruire le schede (resta aperta la stessa).
  List<Map<String, dynamic>>? _dati;

  Future<void> _aggiorna() async {
    final nuovi = await _leggi();
    if (mounted) setState(() => _dati = nuovi);
  }

  static IconData _icona(String codice) => switch (codice) {
    'zornade' => Icons.map_outlined,
    'anac' => Icons.gavel_outlined,
    'protocollo' => Icons.confirmation_number_outlined,
    'specialistica' => Icons.school_outlined,
    'siseps' => Icons.local_hospital_outlined,
    'energia' => Icons.bolt_outlined,
    'contabilita' => Icons.calculate_outlined,
    _ when codice.startsWith('normattiva') => Icons.menu_book_outlined,
    _ => Icons.hub_outlined,
  };

  @override
  Widget build(BuildContext context) => Caricamento<List<Map<String, dynamic>>>(
    future: _server,
    riprova: _carica,
    // stessa struttura dopo un aggiornamento: resta aperta la stessa sottoscheda
    builder: (context, server) => _schede(_dati ?? server),
  );

  Widget _schede(List<Map<String, dynamic>> server) {
    if (server.isEmpty) return const Center(child: Text('Nessun server MCP configurato'));
    return DefaultTabController(
      key: ValueKey(server.map((s) => s['id']).join(',')),
      length: server.length,
      child: Column(
        children: [
          BarraSchede(
            schede: [
              for (final s in server)
                Scheda(
                  Icon(_icona(s['codice'] as String)),
                  s['nome'] as String,
                  suggerimento: (s['descrizione'] as String?) ?? 'Server MCP',
                ),
            ],
            guida: const Guida('Server MCP', [
              'I server MCP (Model Context Protocol) danno all\'assistente di AURA dati esterni aggiornati: '
                  'norme vigenti di Normattiva, dati catastali e territoriali, contratti pubblici di ANAC.',
              'Per ogni server: l\'indirizzo, l\'eventuale chiave API (salvata cifrata, non si rilegge), '
                  'l\'interruttore Attivo e «Prova connessione», che mostra gli strumenti offerti.',
              'I server con contenitore proprio si avviano con «docker compose --profile mcp up -d».',
              '«Assistente specialistico» dà all\'assistente le fonti ufficiali per argomento e i bandi aperti '
                  '(contenitore mcp-specialistica): se è disattivato o non risponde l\'assistente usa il recupero '
                  'interno e lo dice nella risposta.',
              '«Dati ospedalieri SISEPS» dà posti letto e giornate di degenza dell\'azienda (contenitore mcp-siseps) '
                  'dalla copia che il worker controlla ogni notte; nella sua scheda si abbinano gli stabilimenti '
                  'alle sedi di AURA.',
              '«Contratti pubblici (ANAC)» dà i contratti dell\'ente pubblicati da ANAC e il confronto con quelli di '
                  'AURA (contenitore mcp-anac), dalla copia che si scarica con «Aggiorna ora» nella sua scheda.',
              '«ISTAT» dà le statistiche ufficiali (contenitore mcp-istat, server di onData): AURA lo usa per l\'indice FOI dei '
                  'canoni di Affitti. Deve poter uscire verso esploradati.istat.it; la prima risposta può richiedere più di un minuto.',
              '«Energia» dà in sola lettura sedi, APE e diagnosi, impianti, consumi, CER e pratiche GSE degli archivi di '
                  'AURA (contenitore mcp-energia), senza nominativi. Li legge chiunque usi l\'assistente, anche senza permessi '
                  'sulla voce Energia. Si attiva qui a mano dopo aver avviato il contenitore.',
              '«Protocollo» cerca nella corrispondenza dei contratti e controlla i numeri nel protocollo '
                  'informatico, in sola lettura (contenitore mcp-protocollo). Indirizzo e utenza si scrivono nella sua scheda.',
              '«Contabilità» dà fatture, quadro economico, SAL, certificati, prezzari e computi dei contratti (contenitore '
                  'mcp-contabilita), senza IBAN né codici fiscali di persone, e il gestionale contabile se è collegato. Li legge '
                  'chiunque usi l\'assistente, anche senza permessi sulla voce Contabilità.',
              'Interno o esterno: un server esterno riceve dati che escono dall\'ente, perciò ogni richiesta passa '
                  'dal controllo delle uscite (Amministrazione → Riservatezza) e resta nel registro. I server nuovi '
                  'sono esterni; interno solo se gira nella rete dell\'ente.',
            ]),
          ),
          Expanded(
            child: TabBarView(
              children: [
                for (final s in server) _SchedaServer(key: ValueKey(s['id']), server: s, aggiornato: _aggiorna),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _SchedaServer extends StatefulWidget {
  const _SchedaServer({super.key, required this.server, required this.aggiornato});
  final Map<String, dynamic> server;
  final Future<void> Function() aggiornato;

  @override
  State<_SchedaServer> createState() => _SchedaServerState();
}

class _SchedaServerState extends State<_SchedaServer> {
  late final _url = TextEditingController(text: widget.server['url'] as String? ?? '');
  late final _intestazione = TextEditingController(text: widget.server['intestazione'] as String? ?? '');
  final _chiave = TextEditingController();
  bool _occupato = false;

  Map<String, dynamic> get s => widget.server;
  String get _base => '/api/v1/archivi/mcp/${s['id']}';

  Future<void> _esegui(Future<void> Function() azione, [String? fatto]) async {
    setState(() => _occupato = true);
    try {
      await azione();
      await widget.aggiornato();
      if (mounted && fatto != null) mostraMessaggio(context, fatto);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  Future<void> _salva() {
    final api = apiDi(context);
    return _esegui(() async {
      await api.put(_base, {
        'url': _url.text.trim(),
        'intestazione': _intestazione.text.trim(),
        if (_chiave.text.trim().isNotEmpty) 'chiave': _chiave.text.trim(),
      });
      _chiave.clear();
    }, 'Configurazione salvata');
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final attivo = s['attivo'] == true;
    final esterno = s['esterno'] != false;
    final esito = s['ultimo_esito'] as String?;
    final strumenti = (s['strumenti'] as List? ?? const []).cast<Map<String, dynamic>>();
    final api = apiDi(context);
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Sezione(
          titolo: s['nome'] as String,
          azioni: [
            // AURA riservatezza: i dati inviati a un server esterno passano dal controllo delle uscite
            Tooltip(
              message: esterno
                  ? 'Esterno: i dati inviati escono dall\'ente e passano dal controllo delle uscite'
                  : 'Interno: nella rete dell\'ente, nessun controllo delle uscite',
              child: AzioneModifica(child: SegmentedButton<bool>(
                segments: const [
                  ButtonSegment(value: false, label: Text('Interno'), icon: Icon(Icons.lan_outlined)),
                  ButtonSegment(value: true, label: Text('Esterno'), icon: Icon(Icons.public)),
                ],
                selected: {esterno},
                showSelectedIcon: false,
                onSelectionChanged: _occupato
                    ? null
                    : (v) => _esegui(() async => api.put(_base, {'esterno': v.first}),
                        v.first ? 'Server esterno' : 'Server interno'),
              )),
            ),
            const SizedBox(width: 8),
            Tooltip(
              message: attivo ? 'Attivo: AURA lo usa' : 'Disattivato',
              child: AzioneModifica(child: Switch(
                value: attivo,
                onChanged: _occupato ? null : (v) => _esegui(() async => api.put(_base, {'attivo': v})),
              )),
            ),
          ],
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (s['descrizione'] != null) Text(s['descrizione'] as String),
              const SizedBox(height: 6),
              Wrap(
                spacing: 16,
                runSpacing: 4,
                crossAxisAlignment: WrapCrossAlignment.center,
                children: [
                  if (s['sorgente'] case final String src)
                    TextButton.icon(
                      onPressed: () => launchUrl(Uri.parse(src)),
                      icon: const Icon(Icons.open_in_new, size: 16),
                      label: Text(src.replaceFirst('https://', '')),
                    ),
                  Text(
                    'Licenza: ${s['licenza'] ?? '—'}',
                    style: s['licenza'] == 'non dichiarata' ? TextStyle(color: tema.colorScheme.error) : null,
                  ),
                ],
              ),
              if (s['note'] case final String n when n.isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 4),
                  child: Text(n, style: tema.textTheme.bodySmall),
                ),
            ],
          ),
        ),
        Sezione(
          titolo: 'Collegamento',
          azioni: [
            AzioneModifica(child: FilledButton.tonalIcon(
              onPressed: _occupato ? null : _salva,
              icon: const Icon(Icons.save_outlined),
              label: const Text('Salva'),
            )),
          ],
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              TextField(
                controller: _url,
                decoration: InputDecoration(
                  labelText: 'Indirizzo del server (Streamable HTTP)',
                  hintText: 'https://.../mcp',
                  helperText: s['url_alternativo'] == null ? null : 'In alternativa: ${s['url_alternativo']}',
                ),
              ),
              Row(
                children: [
                  SizedBox(
                    width: 220,
                    child: TextField(
                      controller: _intestazione,
                      decoration: const InputDecoration(labelText: 'Intestazione della chiave', hintText: 'x-api-key'),
                    ),
                  ),
                  const SizedBox(width: 16),
                  Expanded(
                    child: TextField(
                      controller: _chiave,
                      obscureText: true,
                      decoration: InputDecoration(
                        labelText: 'Chiave API',
                        helperText: s['chiave_impostata'] == true
                            ? 'Chiave salvata (cifrata): scrivine una nuova per sostituirla'
                            : 'Nessuna chiave salvata',
                      ),
                    ),
                  ),
                  if (s['chiave_impostata'] == true)
                    AzioneModifica(child: IconButton(
                      tooltip: 'Togli la chiave',
                      onPressed: _occupato
                          ? null
                          : () => _esegui(() async => api.put(_base, {'chiave': ''}), 'Chiave tolta'),
                      icon: const IconaElimina(),
                    )),
                ],
              ),
            ],
          ),
        ),
        Sezione(
          titolo: 'Prova e strumenti',
          azioni: [
            AzioneModifica(child: OutlinedButton.icon(
              onPressed: _occupato || (s['url'] as String? ?? '').isEmpty
                  ? null
                  : () => _esegui(() async => api.post('$_base/prova')),
              icon: _occupato
                  ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                  : const Icon(Icons.network_check),
              label: const Text('Prova connessione'),
            )),
          ],
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              if (s['ultima_prova'] == null)
                const Text('Mai provato.')
              else
                Text(
                  'Ultima prova: ${formatData(s['ultima_prova'])} · ${s['ultimo_messaggio'] ?? ''}',
                  style: TextStyle(color: esito == 'OK' ? Colors.green.shade700 : tema.colorScheme.error),
                ),
              if (strumenti.isNotEmpty)
                Align(
                  alignment: Alignment.centerRight,
                  child: ScaricaTabella.mappe(
                    titolo: 'Strumenti di ${s['nome']}',
                    elenco: strumenti,
                    colonne: const {'Strumento': 'nome', 'Descrizione': 'descrizione'},
                  ),
                ),
              for (final t in strumenti)
                ListTile(
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  leading: const Icon(Icons.build_outlined, size: 18),
                  title: Text('${t['nome']}', style: const TextStyle(fontFamily: 'monospace')),
                  subtitle: (t['descrizione'] as String? ?? '').isEmpty
                      ? null
                      : Text(t['descrizione'] as String, maxLines: 2, overflow: TextOverflow.ellipsis),
                ),
            ],
          ),
        ),
        // A5 (mikeoss/strumenti): strumenti con classificazione lettura/scrittura, per ente
        StrumentiServerMcp(serverId: s['id'] as String, abilitato: (s['url'] as String? ?? '').isNotEmpty),
        // SISEPS (19/12/2026): copia locale dei dati e abbinamento stabilimenti → sedi
        if (s['codice'] == 'siseps') const SisepsPanel(),
        // ANAC (22/12/2026): copia locale dei contratti dell'ente
        if (s['codice'] == 'anac') const AnacPanel(),
        // Protocollo (23/12/2026): web service del protocollo informatico, sola lettura
        if (s['codice'] == 'protocollo') const ProtocolloPanel(),
        CreditiPagina(switch (s['codice']) {
          'normattiva' => const ['normattiva-mcp', 'supergateway', 'normattiva'],
          'zornade' => const ['zornade-mcp'],
          'anac' => const ['anac-opendata'],
          'istat' => const ['istat-mcp', 'istat-foi'],
          _ => const <String>[],
        }),
      ],
    );
  }
}
