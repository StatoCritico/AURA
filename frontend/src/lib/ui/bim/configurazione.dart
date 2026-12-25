import 'package:flutter/material.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../comuni.dart';
import '../permessi.dart';
import 'classi_openbim.dart';
import 'comuni_bim.dart';
import 'ontologia.dart';
import 'stato_bim.dart';

/// BIM → Configurazione (nasce solo per l'amministratore): servizio, aggiornamenti della libreria, server MCP, cartelle,
/// classi openBIM e ontologia dell'ente.
class ConfigurazioneBim extends StatefulWidget {
  const ConfigurazioneBim({super.key});

  static const schede = [
    Scheda.testo('Installazione', suggerimento: 'Stato del servizio BIM, versioni, indirizzo e passi che mancano'),
    Scheda.testo('Aggiornamenti', suggerimento: 'Versioni installate e disponibili della libreria, avviso del lunedì'),
    Scheda.testo('Server MCP', suggerimento: 'Il server MCP del BIM per l\'assistente e gli strumenti esterni'),
    Scheda.testo('Cartelle', suggerimento: 'Cartella dei modelli nell\'archivio, limiti dei caricamenti'),
    Scheda.testo('Classi openBIM', suggerimento: 'Classi IFC, dizionari di bSDD e file importati'),
    Scheda.testo('Ontologia', suggerimento: 'Le classi dell\'ente, le proprietà attese e le relazioni'),
  ];

  @override
  State<ConfigurazioneBim> createState() => _ConfigurazioneBimState();
}

class _ConfigurazioneBimState extends State<ConfigurazioneBim> with SingleTickerProviderStateMixin {
  late final TabController _sotto;

  @override
  void initState() {
    super.initState();
    _sotto = TabController(length: ConfigurazioneBim.schede.length, vsync: this, animationDuration: Duration.zero);
  }

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(children: [
        BarraSchede(controller: _sotto, aiuto: false, schede: ConfigurazioneBim.schede),
        Expanded(
          child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: const [
            _DaConfigurazione(vista: _Installazione.new),
            AggiornamentiBim(),
            _ServerMcpBim(),
            _DaConfigurazione(vista: _Cartelle.new),
            ClassiOpenBim(),
            OntologiaBim(),
          ]),
        ),
      ]);
}

/// Legge `GET /configurazione` e la dà alla [vista], che può chiedere di rileggerla.
class _DaConfigurazione extends StatefulWidget {
  const _DaConfigurazione({required this.vista});

  final Widget Function(Riga dati, VoidCallback ricarica) vista;

  @override
  State<_DaConfigurazione> createState() => _DaConfigurazioneState();
}

class _DaConfigurazioneState extends State<_DaConfigurazione> {
  late Future<Riga> _dati = _leggi();

  Future<Riga> _leggi() async => oggettoDi(await apiDi(context).get('$percorsoBim/configurazione'));

  void _carica() => setState(() {
        _dati = _leggi();
      });

  @override
  Widget build(BuildContext context) => Caricamento<Riga>(
        future: _dati,
        riprova: _carica,
        builder: (context, d) => widget.vista(d, _carica),
      );
}

Widget _rigaDato(BuildContext context, String etichetta, String valore) => Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Wrap(spacing: 8, children: [
        Text('$etichetta:', style: const TextStyle(fontWeight: FontWeight.w600)),
        SelectableText(valore.isEmpty ? 'non indicato' : valore),
      ]),
    );

/// Una riga con segno di spunta o croce.
Widget _passo(BuildContext context, bool? fatto, String testo, [String? comeFare]) => ListTile(
      contentPadding: EdgeInsets.zero,
      dense: true,
      leading: Icon(
        switch (fatto) { true => Icons.check_circle_outline, false => Icons.cancel_outlined, null => Icons.help_outline },
        color: switch (fatto) { true => Colors.green.shade800, false => Theme.of(context).colorScheme.error, null => null },
        semanticLabel: switch (fatto) { true => 'A posto', false => 'Da fare', null => 'Non verificato' },
      ),
      title: Text(testo),
      subtitle: fatto == true || comeFare == null ? null : Text(comeFare),
    );

class _Installazione extends StatelessWidget {
  const _Installazione(this.dati, this.ricarica);

  final Riga dati;
  final VoidCallback ricarica;

  @override
  Widget build(BuildContext context) {
    final servizio = oggettoDi(dati['servizio']);
    final indirizzo = testoDi(servizio['url']);
    final configurato = servizio['configurato'] == true;
    final risponde = servizio['raggiungibile'] == true;
    final componenti = oggettoDi(servizio['componenti']);
    final cartella = oggettoDi(dati['percorsi']);
    final conversioni = oggettoDi(dati['conversioni']);
    return ListView(padding: const EdgeInsets.all(16), children: [
      Sezione(
        titolo: risponde ? 'Il servizio BIM è attivo' : 'Il servizio BIM non risponde',
        azioni: [IconButton(tooltip: 'Controlla di nuovo', icon: const Icon(Icons.refresh), onPressed: ricarica)],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _passo(context, configurato, 'Indirizzo del servizio impostato', 'Scrivi BIM_URL nel file .env del server.'),
          _passo(context, configurato ? risponde : false, 'Servizio raggiungibile',
              testoDi(servizio['errore']).isEmpty ? 'Avvia il contenitore «bim» e controlla che AURA lo raggiunga.' : testoDi(servizio['errore'])),
          _passo(context, cartella.isEmpty ? null : cartella['scrivibile'] == true, 'Cartella dei modelli scrivibile',
              testoDi(cartella['messaggio']).isEmpty ? 'Vedi la sottoscheda Cartelle.' : testoDi(cartella['messaggio'])),
          const SizedBox(height: 8),
          if (indirizzo.isNotEmpty) _rigaDato(context, 'Indirizzo', indirizzo),
          if (risponde) ...[
            _rigaDato(context, 'Versione', testoDi(servizio['versione'])),
            _rigaDato(context, 'Node', testoDi(servizio['node'])),
          ],
          if (conversioni.isNotEmpty)
            _rigaDato(context, 'Conversioni', '${conversioni['pronto'] ?? 0} riuscite, ${conversioni['in_corso'] ?? 0} in corso, '
                '${conversioni['in_coda'] ?? 0} in coda, ${conversioni['errore'] ?? 0} non riuscite'),
        ]),
      ),
      if (componenti.isNotEmpty)
        Sezione(
          titolo: 'Componenti in uso',
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            for (final c in componenti.entries) _rigaDato(context, c.key, testoDi(c.value)),
          ]),
        ),
      const Sezione(
        titolo: 'Dove sta il servizio',
        child: Text('Il servizio che converte i modelli può stare sullo stesso server di AURA o su un altro: cambia solo '
            'BIM_URL. I modelli e i dati restano sempre nell\'archivio e nel database di AURA. I passi sono in '
            'deploy/, nelle istruzioni di aggiornamento della voce BIM.'),
      ),
    ]);
  }
}

class _Cartelle extends StatefulWidget {
  const _Cartelle(this.dati, this.ricarica);

  final Riga dati;
  final VoidCallback ricarica;

  @override
  State<_Cartelle> createState() => _CartelleState();
}

class _CartelleState extends State<_Cartelle> {
  static const _campi = {
    'dimensione_massima_mb': ('Dimensione massima di un modello (MB)', 'Il servizio BIM può avere un limite più basso (BIM_MASSIMO_MB, nel suo file .env): vale il minore'),
    'conversioni_parallele': ('Conversioni insieme', 'Ognuna usa molta memoria: 1 va bene quasi sempre'),
    'ore_caricamenti': ('Ore prima di cancellare un caricamento interrotto', null),
  };
  late final Riga _impostazioni = oggettoDi(widget.dati['impostazioni']);
  late final _testi = {for (final k in _campi.keys) if (_impostazioni.containsKey(k)) k: TextEditingController(text: testoDi(_impostazioni[k]))};
  bool _salvo = false;

  @override
  void dispose() {
    for (final c in _testi.values) {
      c.dispose();
    }
    super.dispose();
  }

  Future<void> _salva() async {
    final corpo = <String, Object?>{};
    for (final e in _testi.entries) {
      final n = int.tryParse(e.value.text.trim());
      if (n == null || n <= 0) return mostraErrore(context, '«${_campi[e.key]!.$1}» è un numero intero maggiore di zero.');
      corpo[e.key] = n;
    }
    setState(() => _salvo = true);
    try {
      await apiDi(context).put('$percorsoBim/configurazione', corpo);
      if (!mounted) return;
      mostraMessaggio(context, 'Impostazioni salvate');
      widget.ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvo = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = oggettoDi(widget.dati['percorsi']);
    return ListView(padding: const EdgeInsets.all(16), children: [
      Sezione(
        titolo: 'Cartella dei modelli',
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          _rigaDato(context, 'Cartella', testoDi(c['cartella'])),
          if (c['spazio_libero'] is num) _rigaDato(context, 'Spazio libero', dimensioneFile(c['spazio_libero'])),
          _passo(context, c.isEmpty ? null : c['scrivibile'] == true, 'AURA può scriverci', testoDi(c['messaggio'])),
          if (c['scrivibile'] == true && testoDi(c['messaggio']).isNotEmpty) Text(testoDi(c['messaggio'])),
          const SizedBox(height: 8),
          const Text('La cartella si cambia in Archivi → Percorsi (voce BIM). Dentro c\'è una cartella per sede e per modello, '
              'con le versioni numerate; gli originali IFC non si modificano mai.'),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              onPressed: () => context.read<StatoBim>().apriArchivi('Percorsi'),
              icon: const Icon(Icons.folder_open_outlined),
              label: const Text('Apri Percorsi'),
            ),
          ),
        ]),
      ),
      if (_testi.isNotEmpty)
        Sezione(
          titolo: 'Caricamenti e conversioni',
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            for (final e in _testi.entries)
              Padding(
                padding: const EdgeInsets.only(top: 12),
                child: SizedBox(
                  width: 420,
                  child: TextField(
                    key: ValueKey('impostazione-${e.key}'),
                    controller: e.value,
                    readOnly: soloConsultazione(context),
                    keyboardType: TextInputType.number,
                    decoration: InputDecoration(
                        labelText: _campi[e.key]!.$1, helperText: _campi[e.key]!.$2, helperMaxLines: 4, isDense: true),
                  ),
                ),
              ),
            const SizedBox(height: 12),
            AzioneModifica(
              child: FilledButton.icon(
                key: const ValueKey('impostazioni-salva'),
                onPressed: _salvo ? null : _salva,
                icon: const Icon(Icons.save_outlined),
                label: const Text('Salva'),
              ),
            ),
          ]),
        ),
    ]);
  }
}

/// Le versioni della libreria di That Open: installate, disponibili, compatibili; l'avviso del lunedì.
class AggiornamentiBim extends StatefulWidget {
  const AggiornamentiBim({super.key});

  @override
  State<AggiornamentiBim> createState() => _AggiornamentiBimState();
}

class _AggiornamentiBimState extends State<AggiornamentiBim> {
  static const _radice = '$percorsoBim/configurazione';
  Riga? _dati;
  bool? _avviso;
  Object? _errore;
  bool _controllo = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  Future<void> _carica() async {
    setState(() => _errore = null);
    final api = apiDi(context);
    try {
      final d = oggettoDi(await api.get('$_radice/aggiornamenti'));
      final c = oggettoDi(await api.get(_radice));
      if (!mounted) return;
      setState(() {
        _dati = d;
        _avviso = oggettoDi(c['impostazioni'])['avviso_aggiornamenti'] as bool?;
      });
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _controlla() async {
    setState(() => _controllo = true);
    try {
      final d = oggettoDi(await apiDi(context).post('$_radice/aggiornamenti/controlla'));
      if (mounted) setState(() => _dati = d.isEmpty ? _dati : d);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _controllo = false);
    }
  }

  Future<void> _cambiaAvviso(bool v) async {
    setState(() => _avviso = v);
    try {
      await apiDi(context).put(_radice, {'avviso_aggiornamenti': v});
    } catch (e) {
      if (!mounted) return;
      setState(() => _avviso = !v);
      mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final d = _dati;
    if (d == null) {
      return _errore == null
          ? const Center(child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'))
          : RiquadroAvviso(icona: Icons.error_outline, errore: true, titolo: 'Versioni non disponibili', righe: ['$_errore'],
              azioni: [TextButton.icon(onPressed: _carica, icon: const Icon(Icons.refresh), label: const Text('Riprova'))]);
    }
    final tema = Theme.of(context);
    final componenti = elencoDi(d['componenti']);
    final n = (d['da_aggiornare'] as num?)?.toInt() ?? 0;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Sezione(
        titolo: componenti.isEmpty
            ? 'Versioni mai controllate'
            : (n == 0 ? 'Nessun aggiornamento trovato' : (n == 1 ? 'C\'è 1 versione nuova' : 'Ci sono $n versioni nuove')),
        azioni: [
          AzioneModifica(
            child: FilledButton.icon(
              key: const ValueKey('aggiornamenti-controlla'),
              onPressed: _controllo ? null : _controlla,
              icon: const Icon(Icons.refresh),
              label: Text(_controllo ? 'Controllo…' : 'Controlla ora'),
            ),
          ),
        ],
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Text(d['controllato_il'] == null
              ? 'AURA legge ogni notte le versioni pubblicate; con «Controlla ora» lo fa subito.'
              : 'Ultimo controllo: ${dataOra(d['controllato_il'])}'
                  '${d['riuscito_il'] != null && d['riuscito_il'] != d['controllato_il'] ? ' (l\'ultimo riuscito: ${dataOra(d['riuscito_il'])})' : ''}'),
          if (testoDi(d['errore']).isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(testoDi(d['errore']), style: TextStyle(color: tema.colorScheme.error)),
            ),
          for (final c in componenti) _componente(tema, c),
        ]),
      ),
      Sezione(
        titolo: 'Avviso del lunedì',
        child: SwitchListTile(
          key: const ValueKey('avviso-lunedi'),
          contentPadding: EdgeInsets.zero,
          title: const Text('E-mail agli amministratori se c\'è una versione nuova'),
          subtitle: const Text('Il lunedì dalle 7, solo se è uscito qualcosa. Chi la riceve si sceglie in Amministrazione → '
              'Organizzazione → Destinatari delle e-mail.'),
          value: _avviso ?? true,
          onChanged: _avviso == null || soloConsultazione(context) ? null : _cambiaAvviso,
        ),
      ),
      const Sezione(
        titolo: 'Come si aggiorna',
        child: Text('L\'aggiornamento non è automatico. Sul server si lancia bim/aggiorna.sh: cambia le versioni, esegue le '
            'prove e costruisce l\'immagine nuova; se una prova non passa resta la versione di prima.'),
      ),
    ]);
  }

  Widget _componente(ThemeData tema, Riga c) {
    final nuova = c['nuova'] == true;
    final incompatibile = vociDi(c['incompatibile']);
    final note = testoDi(c['note']);
    final indirizzo = Uri.tryParse(note);
    final link = indirizzo != null && indirizzo.isScheme('https');
    return Padding(
      key: ValueKey('componente-${c['pacchetto']}'),
      padding: const EdgeInsets.only(top: 12),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Text('${c['pacchetto']}', style: tema.textTheme.titleSmall),
          Text(nuova
              ? 'installata ${c['installata'] ?? 'non nota'}, disponibile ${c['disponibile']}'
              : testoDi(c['installata']).isEmpty ? 'versione installata non nota' : 'installata ${c['installata']}'),
          if (nuova) EtichettaStato('nuova${testoDi(c['tipo']).isEmpty ? '' : ' (${c['tipo']})'}', colore: Colors.orange.shade900),
          if (c['pubblicata_il'] != null && nuova) Text('del ${formatData(c['pubblicata_il'])}', style: tema.textTheme.bodySmall),
        ]),
        if (link)
          TextButton(
            onPressed: () => launchUrl(indirizzo, webOnlyWindowName: '_blank'),
            child: const Text('Note di rilascio'),
          )
        else if (note.isNotEmpty)
          Text(note, style: tema.textTheme.bodySmall),
        for (final i in incompatibile) Text('Da non aggiornare da sola: $i', style: TextStyle(color: tema.colorScheme.error)),
        if (vociDi(c['insieme']).isNotEmpty) Text('Da aggiornare insieme a ${vociDi(c['insieme']).join(', ')}'),
      ]),
    );
  }
}

class _ServerMcpBim extends StatefulWidget {
  const _ServerMcpBim();

  @override
  State<_ServerMcpBim> createState() => _ServerMcpBimState();
}

class _ServerMcpBimState extends State<_ServerMcpBim> {
  late Future<Riga?> _dati = _leggi();

  Future<Riga?> _leggi() async => elencoDi(await apiDi(context).get('/api/v1/archivi/mcp'), 'server')
      .where((s) => s['codice'] == 'bim')
      .firstOrNull;

  @override
  Widget build(BuildContext context) => ListView(padding: const EdgeInsets.all(16), children: [
        Caricamento<Riga?>(
          future: _dati,
          riprova: () => setState(() {
            _dati = _leggi();
          }),
          builder: (context, s) => Sezione(
            titolo: 'Server MCP del BIM',
            child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              const Text('Dà all\'assistente di AURA e agli strumenti esterni autorizzati la lettura dei modelli: elementi, '
                  'quantità, segnalazioni, verifiche e giornale. Non modifica niente. Vede tutti i modelli dell\'ente, senza i '
                  'permessi del singolo utente.'),
              const SizedBox(height: 8),
              if (s == null)
                _passo(context, false, 'Server MCP non registrato', 'Manca la migrazione 0211 del database.')
              else ...[
                _passo(context, s['attivo'] == true, s['attivo'] == true ? 'Attivo' : 'Spento',
                    'Si accende in Archivi → Server MCP, dopo aver avviato il contenitore mcp-bim.'),
                _rigaDato(context, 'Indirizzo', testoDi(s['url'])),
                _rigaDato(context, 'Ultima prova', [
                  dataOra(s['ultima_prova']),
                  testoDi(s['ultimo_messaggio']).isEmpty ? testoDi(s['ultimo_esito']) : testoDi(s['ultimo_messaggio']),
                ].where((x) => x.isNotEmpty).join(' · ').ifEmpty('mai provato')),
              ],
            ]),
          ),
        ),
        Align(
          alignment: Alignment.centerLeft,
          child: FilledButton.tonalIcon(
            key: const ValueKey('bim-apri-mcp'),
            onPressed: () => context.read<StatoBim>().apriArchivi('Server MCP'),
            icon: const Icon(Icons.hub_outlined),
            label: const Text('Apri Archivi → Server MCP'),
          ),
        ),
      ]);
}

extension on String {
  String ifEmpty(String altro) => isEmpty ? altro : this;
}
