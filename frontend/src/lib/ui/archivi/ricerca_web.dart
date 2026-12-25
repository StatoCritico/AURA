import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import '../comuni.dart';
import '../crediti.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

/// Archivi → Ricerca web (AURA, 10/12/2026, progettazione/aura_specialistica.md): il motore di
/// ricerca su internet dell'assistente specialistico («Integra con ricerche su internet»): Brave
/// Search API, Tavily, lo strumento web_search di Anthropic (solo con il modello di Anthropic) o
/// SearXNG (20/12/2026: gratuito, contenitore sul server dell'ente, indirizzo al posto della
/// chiave), con le chiavi salvate cifrate e mai rilette, i domini preferiti e il numero massimo di
/// risultati; «Prova» con una domanda. Le domande sono pseudonimizzate prima di uscire dall'ente.
/// API: /api/v1/specialistica/ricerca-web.
const _base = '/api/v1/specialistica/ricerca-web';

const _provider = {
  'nessuno': 'Nessuno',
  'brave': 'Brave Search',
  'tavily': 'Tavily',
  'anthropic': 'Anthropic (web_search)',
  'searxng': 'SearXNG (gratuito, sul server dell\'ente)',
};

/// Indirizzo predefinito del servizio `searxng` di docker compose (profilo `ricerca`).
const indirizzoSearxngPredefinito = 'http://searxng:8080';

/// Le opzioni dei motori, in breve (sotto la scelta e nella guida «?»).
const opzioniMotori = [
  'Tavily: piano gratuito di 1.000 ricerche al mese, senza carta di credito; serve la chiave API.',
  'Brave Search: circa 1.000 ricerche al mese con il credito mensile gratuito di 5 dollari; serve la chiave API e '
      'la registrazione chiede la carta di credito.',
  'Anthropic: a pagamento (10 dollari ogni 1.000 ricerche, più il modello), solo se il modello linguistico di AURA '
      'è Claude di Anthropic; usa la sua chiave.',
  'SearXNG: gratuito e senza chiave; è un contenitore sul server dell\'ente (servizio «searxng», profilo «ricerca» '
      'di docker compose) che interroga i motori pubblici. Serve solo l\'indirizzo, di solito http://searxng:8080.',
];

/// Domini ufficiali consigliati (contratto dell'assistente specialistico).
const dominiConsigliati = [
  'normattiva.it',
  'gazzettaufficiale.it',
  'mit.gov.it',
  'serviziocontrattipubblici.it',
  'gse.it',
  'corteconti.it',
  'vigilfuoco.it',
  'mase.gov.it',
  'italgiure.giustizia.it',
  'regione.emilia-romagna.it',
];

const guidaRicercaWeb = Guida('Ricerca web', [
  'Il motore di ricerca che l\'assistente usa quando si spunta «Integra con ricerche su internet».',
  'Motore: Tavily o Brave Search (serve la chiave API del servizio), lo strumento di ricerca di Anthropic, '
      'disponibile solo se il modello linguistico di AURA è quello di Anthropic (usa la sua chiave), oppure SearXNG '
      'sul server dell\'ente (serve l\'indirizzo, nessuna chiave). «Nessuno» spegne la ricerca su internet: la '
      'casella dell\'assistente resta disattivata.',
  ...opzioniMotori,
  'La chiave si salva cifrata e non si rilegge: «impostata» dice che c\'è; per sostituirla se ne scrive una nuova.',
  'SearXNG: l\'indirizzo del server (es. http://searxng:8080) lo imposta solo l\'amministratore dell\'ente, perché '
      'può essere un indirizzo della rete interna. La chiave è facoltativa: serve solo se il server è protetto '
      '(si invia nell\'intestazione Authorization). Se la prova risponde 403, nel server SearXNG manca il formato '
      'json (search.formats nel file settings.yml).',
  'Domini preferiti: i siti ufficiali da cui preferire i risultati (Normattiva, Gazzetta Ufficiale, MIT, GSE, Corte '
      'dei conti, Vigili del fuoco, MASE, Cassazione, Regione Emilia-Romagna…).',
  'Riservatezza: prima di uscire dall\'ente la domanda viene pseudonimizzata (nomi, codici fiscali e altri dati '
      'personali sostituiti) e ogni invio resta nel registro delle uscite (Amministrazione → Riservatezza).',
  '«Prova» invia una domanda al motore con la configurazione salvata e mostra i risultati.',
]);

class RicercaWebPanel extends StatefulWidget {
  const RicercaWebPanel({super.key});

  @override
  State<RicercaWebPanel> createState() => _RicercaWebPanelState();
}

class _RicercaWebPanelState extends State<RicercaWebPanel> {
  late Future<Map<String, dynamic>> _config;
  final _chiave = TextEditingController();
  final _indirizzo = TextEditingController();
  final _chiaveSearxng = TextEditingController();
  final _nuovoDominio = TextEditingController();
  final _massimo = TextEditingController();
  final _domanda = TextEditingController();
  String _scelto = 'nessuno';
  List<String> _domini = [];
  bool _occupato = false;
  bool _provando = false;
  Object? _prova;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    _chiave.dispose();
    _indirizzo.dispose();
    _chiaveSearxng.dispose();
    _nuovoDominio.dispose();
    _massimo.dispose();
    _domanda.dispose();
    super.dispose();
  }

  void _carica() {
    setState(() {
      _config = apiDi(context).get(_base).then((v) {
        final c = Map<String, dynamic>.from(v as Map);
        _scelto = _provider.containsKey(c['provider']) ? c['provider'] as String : 'nessuno';
        _domini = [for (final d in c['domini_preferiti'] as List? ?? const []) '$d'];
        _massimo.text = '${c['max_risultati'] ?? 5}';
        _indirizzo.text = '${c['indirizzo'] ?? ''}';
        return c;
      });
    });
  }

  bool get _conChiave => _scelto == 'brave' || _scelto == 'tavily';
  bool get _searxng => _scelto == 'searxng';

  Future<void> _salva({bool togliChiave = false, bool togliChiaveSearxng = false}) async {
    final massimo = int.tryParse(_massimo.text.trim());
    if (massimo == null || massimo < 1 || massimo > 20) {
      mostraErrore(context, 'Numero massimo di risultati: da 1 a 20');
      return;
    }
    final indirizzo = _indirizzo.text.trim();
    if (_searxng && !RegExp(r'^https?://[^\s/?#]+').hasMatch(indirizzo)) {
      mostraErrore(context, 'Indirizzo del server SearXNG: es. $indirizzoSearxngPredefinito');
      return;
    }
    setState(() => _occupato = true);
    try {
      await apiDi(context).put(_base, {
        'provider': _scelto,
        'domini_preferiti': _domini,
        'max_risultati': massimo,
        if (togliChiave) 'chiave': '' else if (_chiave.text.trim().isNotEmpty) 'chiave': _chiave.text.trim(),
        if (_searxng) 'indirizzo': indirizzo,
        if (togliChiaveSearxng)
          'chiave_searxng': ''
        else if (_searxng && _chiaveSearxng.text.trim().isNotEmpty)
          'chiave_searxng': _chiaveSearxng.text.trim(),
      });
      _chiave.clear();
      _chiaveSearxng.clear();
      if (mounted) {
        mostraMessaggio(context, togliChiave || togliChiaveSearxng ? 'Chiave tolta' : 'Configurazione salvata');
      }
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _occupato = false);
    }
  }

  void _aggiungiDominio(String testo) {
    final nuovi = [
      for (final d in testo.split(RegExp(r'[\s,;]+')))
        if (d.trim().isNotEmpty)
          d.trim().toLowerCase().replaceFirst(RegExp(r'^https?://'), '').replaceFirst(RegExp(r'/.*$'), ''),
    ];
    setState(() {
      for (final d in nuovi) {
        if (!_domini.contains(d)) _domini.add(d);
      }
      _nuovoDominio.clear();
    });
  }

  Future<void> _provaRicerca() async {
    final domanda = _domanda.text.trim();
    if (domanda.isEmpty || soloConsultazione(context)) return;
    setState(() {
      _provando = true;
      _prova = null;
    });
    try {
      final r = await apiDi(context).post('$_base/prova', {'domanda': domanda});
      if (mounted) setState(() => _prova = r);
    } catch (e) {
      if (mounted) setState(() => _prova = e);
    } finally {
      if (mounted) setState(() => _provando = false);
    }
  }

  /// Risultati della prova: `{risultati: [{titolo, url, estratto}], domanda_inviata}` o l'elenco.
  Widget _risultati() {
    final r = _prova;
    final tema = Theme.of(context);
    if (r == null) return const SizedBox.shrink();
    if (r is Exception || r is Error) {
      return Text('Prova non riuscita: $r', style: TextStyle(color: tema.colorScheme.error));
    }
    final mappa = r is Map ? r : const {};
    final elenco = r is List ? r : (mappa['risultati'] as List? ?? const []);
    final inviata = mappa['domanda_inviata'] ?? mappa['domanda_pseudonimizzata'];
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        if (inviata != null)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text('Domanda inviata (pseudonimizzata): $inviata', style: tema.textTheme.bodySmall),
          ),
        if (mappa['errore'] case final String e when e.isNotEmpty)
          Text(e, style: TextStyle(color: tema.colorScheme.error)),
        if (elenco.isEmpty)
          const Text('Nessun risultato.')
        else
          Align(
            alignment: Alignment.centerRight,
            child: ScaricaTabella.mappe(titolo: 'Risultati della ricerca web', elenco: elenco.whereType<Map>(), colonne: {
              'Titolo': (x) => x['titolo'] ?? x['title'],
              'Indirizzo': 'url',
              'Estratto': (x) => x['estratto'] ?? x['snippet'] ?? x['testo'],
            }),
          ),
        for (final x in elenco)
          if (x is Map)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: const Icon(Icons.public, size: 18),
              title: Text('${x['titolo'] ?? x['title'] ?? x['url'] ?? ''}'),
              subtitle: Text(
                [x['url'], x['estratto'] ?? x['snippet'] ?? x['testo']].whereType<String>().join('\n'),
                maxLines: 4,
                overflow: TextOverflow.ellipsis,
              ),
              trailing: x['url'] is String ? const Icon(Icons.open_in_new, size: 16) : null,
              onTap: x['url'] is String
                  ? () => launchUrl(Uri.parse(x['url'] as String), webOnlyWindowName: '_blank')
                  : null,
            ),
      ],
    );
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
    future: _config,
    riprova: _carica,
    builder: (context, c) {
      final tema = Theme.of(context);
      final chiaveImpostata = c['chiave_impostata'] == true;
      final chiaveSearxngImpostata = c['chiave_searxng_impostata'] == true;
      return MarcaGuida(
        sezione: true,
        guida: () => guidaRicercaWeb,
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Sezione(
              titolo: 'Motore di ricerca',
              azioni: [
                AzioneModifica(
                  child: FilledButton.tonalIcon(
                    onPressed: _occupato ? null : _salva,
                    icon: const Icon(Icons.save_outlined),
                    label: const Text('Salva'),
                  ),
                ),
              ],
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('Il motore che l\'assistente specialistico usa con «Integra con ricerche su internet».'),
                  const SizedBox(height: 12),
                  // scelte che vanno a capo (le etichette sono lunghe: SearXNG su schermi stretti)
                  AzioneModifica(
                    child: Wrap(
                      spacing: 8,
                      runSpacing: 8,
                      children: [
                        for (final e in _provider.entries)
                          ChoiceChip(
                            label: Text(e.value),
                            selected: _scelto == e.key,
                            onSelected: _occupato
                                ? null
                                : (_) => setState(() {
                                    _scelto = e.key;
                                    if (_searxng && _indirizzo.text.trim().isEmpty) {
                                      _indirizzo.text = indirizzoSearxngPredefinito;
                                    }
                                  }),
                          ),
                      ],
                    ),
                  ),
                  const SizedBox(height: 8),
                  for (final o in opzioniMotori)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 2),
                      child: Text('• $o', style: tema.textTheme.bodySmall),
                    ),
                  if (_scelto == 'anthropic')
                    Padding(
                      padding: const EdgeInsets.only(top: 8),
                      child: Text(
                        'Lo strumento web_search di Anthropic funziona solo se il modello linguistico di AURA è quello di '
                        'Anthropic (LLM_PROVIDER=anthropic) e ne usa la chiave.',
                        style: tema.textTheme.bodySmall,
                      ),
                    ),
                  if (_conChiave)
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            controller: _chiave,
                            obscureText: true,
                            autofillHints: const <String>[],
                            decoration: InputDecoration(
                              labelText: 'Chiave API di ${_provider[_scelto]}',
                              helperText: chiaveImpostata
                                  ? 'Chiave impostata (cifrata): scrivine una nuova per sostituirla'
                                  : 'Nessuna chiave impostata',
                            ),
                          ),
                        ),
                        if (chiaveImpostata)
                          AzioneModifica(
                            child: IconButton(
                              tooltip: 'Togli la chiave',
                              onPressed: _occupato ? null : () => _salva(togliChiave: true),
                              icon: const IconaElimina(),
                            ),
                          ),
                      ],
                    ),
                  if (_searxng) ...[
                    TextField(
                      controller: _indirizzo,
                      readOnly: soloConsultazione(context),
                      keyboardType: TextInputType.url,
                      autofillHints: const <String>[],
                      decoration: const InputDecoration(
                        labelText: 'Indirizzo del server SearXNG',
                        hintText: indirizzoSearxngPredefinito,
                        helperText: 'Lo imposta l\'amministratore dell\'ente: con il servizio «searxng» di docker compose '
                            'è $indirizzoSearxngPredefinito',
                      ),
                    ),
                    Row(
                      children: [
                        Expanded(
                          child: TextField(
                            controller: _chiaveSearxng,
                            obscureText: true,
                            autofillHints: const <String>[],
                            decoration: InputDecoration(
                              labelText: 'Chiave del server SearXNG (facoltativa)',
                              helperText: chiaveSearxngImpostata
                                  ? 'Chiave impostata (cifrata): scrivine una nuova per sostituirla'
                                  : 'Solo se il server è protetto (intestazione Authorization)',
                            ),
                          ),
                        ),
                        if (chiaveSearxngImpostata)
                          AzioneModifica(
                            child: IconButton(
                              tooltip: 'Togli la chiave',
                              onPressed: _occupato ? null : () => _salva(togliChiaveSearxng: true),
                              icon: const IconaElimina(),
                            ),
                          ),
                      ],
                    ),
                  ],
                  const SizedBox(height: 8),
                  SizedBox(
                    width: 240,
                    child: TextField(
                      controller: _massimo,
                      keyboardType: TextInputType.number,
                      decoration: const InputDecoration(labelText: 'Numero massimo di risultati'),
                    ),
                  ),
                ],
              ),
            ),
            Sezione(
              titolo: 'Domini preferiti',
              azioni: [
                AzioneModifica(
                  child: TextButton.icon(
                    onPressed: dominiConsigliati.every(_domini.contains)
                        ? null
                        : () => setState(() {
                            for (final d in dominiConsigliati) {
                              if (!_domini.contains(d)) _domini.add(d);
                            }
                          }),
                    icon: const Icon(Icons.playlist_add),
                    label: const Text('Aggiungi i consigliati'),
                  ),
                ),
              ],
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text('I risultati di questi siti hanno la precedenza. Le modifiche valgono dopo «Salva».'),
                  const SizedBox(height: 8),
                  if (_domini.isEmpty) const Text('Nessun dominio preferito: si cerca su tutto il web.'),
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: [
                      for (final d in _domini)
                        InputChip(
                          label: Text(d),
                          onDeleted: soloConsultazione(context) ? null : () => setState(() => _domini.remove(d)),
                          deleteButtonTooltipMessage: 'Togli',
                        ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Row(
                    children: [
                      Expanded(
                        child: TextField(
                          controller: _nuovoDominio,
                          readOnly: soloConsultazione(context),
                          decoration: const InputDecoration(labelText: 'Nuovo dominio', hintText: 'es. anac.it'),
                          onSubmitted: _aggiungiDominio,
                        ),
                      ),
                      AzioneModifica(
                        child: IconButton(
                          tooltip: 'Aggiungi il dominio',
                          onPressed: () => _aggiungiDominio(_nuovoDominio.text),
                          icon: const Icon(Icons.add),
                        ),
                      ),
                    ],
                  ),
                ],
              ),
            ),
            Sezione(
              titolo: 'Prova',
              azioni: [
                AzioneModifica(
                  child: OutlinedButton.icon(
                    onPressed: _provando || c['provider'] == null || c['provider'] == 'nessuno' ? null : _provaRicerca,
                    icon: _provando
                        ? const SizedBox(width: 16, height: 16, child: CircularProgressIndicator(strokeWidth: 2))
                        : const Icon(Icons.search),
                    label: const Text('Prova'),
                  ),
                ),
              ],
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Icon(Icons.shield_outlined, size: 18, color: tema.colorScheme.primary),
                      const SizedBox(width: 6),
                      const Expanded(
                        child: Text(
                          'Le domande sono pseudonimizzate prima di uscire dall\'ente (nomi, codici fiscali e '
                          'altri dati personali sostituiti) e ogni invio resta nel registro delle uscite. La prova usa '
                          'la configurazione salvata.',
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  TextField(
                    controller: _domanda,
                    decoration: const InputDecoration(
                      labelText: 'Domanda di prova',
                      hintText: 'es. conto termico 3.0 regole applicative',
                    ),
                    onSubmitted: (_) => _provaRicerca(),
                  ),
                  const SizedBox(height: 12),
                  _risultati(),
                ],
              ),
            ),
            const CreditiPagina(['searxng']),
          ],
        ),
      );
    },
  );
}
