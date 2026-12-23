import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:provider/provider.dart';

import '../api/api_client.dart';
import '../stato/auth_state.dart';
import 'comuni.dart';
import 'logo_ente.dart';
import 'trasparenza/browser.dart' show scaricaBytes;

/// AURA S1 – secondo fattore degli amministratori (app di autenticazione, codici a 6 cifre).
/// Dopo la password (o il ritorno da Keycloak) l'amministratore arriva qui: se il secondo
/// fattore non è ancora attivo lo attiva (codice QR o chiave, primo codice, 10 codici di
/// recupero da salvare), altrimenti inserisce il codice dell'app o un codice di recupero.
/// Gli altri utenti non vedono mai questa pagina.
class SecondoFattorePage extends StatefulWidget {
  const SecondoFattorePage({super.key});

  @override
  State<SecondoFattorePage> createState() => _SecondoFattorePageState();
}

class _SecondoFattorePageState extends State<SecondoFattorePage> {
  final _codice = TextEditingController();
  bool _inCorso = false;
  bool _recupero = false; // codice di recupero al posto di quello dell'app
  bool _scaduto = false; // token intermedio scaduto: si torna all'accesso
  String? _errore;
  Map<String, dynamic>? _attivazione; // QR e chiave (solo in attivazione)

  AuthState get _auth => context.read<AuthState>();
  bool get _daAttivare => _auth.secondoFattore?['attivazione'] == true;

  @override
  void initState() {
    super.initState();
    if (_daAttivare) _caricaAttivazione();
  }

  @override
  void dispose() {
    _codice.dispose();
    super.dispose();
  }

  void _gestisciErrore(Object e) {
    if (!mounted) return;
    setState(() {
      _scaduto = e is ApiException && e.status == 401;
      _errore = e.toString();
    });
  }

  Future<void> _caricaAttivazione() async {
    setState(() => _errore = null);
    try {
      final r = await _auth.api.post('/api/v1/auth/secondo-fattore/attivazione') as Map<String, dynamic>;
      if (mounted) setState(() => _attivazione = r);
    } catch (e) {
      _gestisciErrore(e);
    }
  }

  Future<void> _invia() async {
    final codice = _codice.text.trim();
    if (_inCorso || codice.isEmpty) return;
    setState(() {
      _inCorso = true;
      _errore = null;
    });
    final auth = _auth;
    try {
      final percorso = _daAttivare ? 'attivazione/conferma' : 'verifica';
      final r = await auth.api.post('/api/v1/auth/secondo-fattore/$percorso', {'codice': codice}) as Map<String, dynamic>;
      if (!mounted) return;
      if (r['codici_recupero'] is List) {
        await mostraCodiciRecupero(context, List<String>.from(r['codici_recupero'] as List),
            (r['testo_codici'] as String?) ?? '', primaVolta: true);
      } else if (r['codici_recupero_rimasti'] case final int rimasti when rimasti <= 3) {
        await showDialog<void>(
          context: context,
          builder: (c) => AlertDialog(
            title: const Text('Codici di recupero quasi finiti'),
            content: Text(rimasti == 0
                ? 'Hai usato l\'ultimo codice di recupero. Generane di nuovi dal menu utente → Secondo fattore.'
                : 'Ti restano $rimasti codici di recupero. Generane di nuovi dal menu utente → Secondo fattore.'),
            actions: [FilledButton(onPressed: () => Navigator.pop(c), child: const Text('Continua'))],
          ),
        );
      }
      await auth.entra(r);
    } catch (e) {
      _codice.clear();
      _gestisciErrore(e);
    } finally {
      if (mounted) setState(() => _inCorso = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final auth = context.watch<AuthState>();
    final username = auth.secondoFattore?['username'] as String? ?? '';
    final daAttivare = _daAttivare;
    final att = _attivazione;
    return Scaffold(
      body: Center(
        child: SingleChildScrollView(
          child: ConstrainedBox(
            constraints: BoxConstraints(maxWidth: daAttivare ? 520 : 420),
            child: Card(
              margin: const EdgeInsets.all(24),
              child: Padding(
                padding: const EdgeInsets.all(32),
                child: Column(
                  mainAxisSize: MainAxisSize.min,
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    const Center(child: IconaEnte(logo: null, dimensione: 60)),
                    const SizedBox(height: 12),
                    Text(daAttivare ? 'Attiva il secondo fattore' : 'Secondo fattore',
                        textAlign: TextAlign.center, style: tema.textTheme.headlineSmall),
                    if (username.isNotEmpty)
                      Text(username, textAlign: TextAlign.center, style: tema.textTheme.titleMedium),
                    const SizedBox(height: 12),
                    if (_scaduto) ...[
                      Text(_errore ?? 'Accesso scaduto', textAlign: TextAlign.center,
                          style: TextStyle(color: tema.colorScheme.error)),
                      const SizedBox(height: 20),
                      FilledButton(onPressed: auth.annullaSecondoFattore, child: const Text('Torna all\'accesso')),
                    ] else ...[
                      if (daAttivare) ...[
                        const Text(
                          'Gli amministratori di AURA entrano con un secondo fattore: un codice a 6 cifre '
                          'che cambia ogni 30 secondi, generato da un\'app di autenticazione sul telefono '
                          '(Microsoft Authenticator, Google Authenticator, FreeOTP, Aegis…).',
                        ),
                        const SizedBox(height: 12),
                        const Text('1. Nell\'app aggiungi un account inquadrando il codice QR:'),
                        const SizedBox(height: 8),
                        if (att == null && _errore == null)
                          const Center(child: Padding(padding: EdgeInsets.all(24), child: CircularProgressIndicator()))
                        else if (att != null) ...[
                          Center(
                            child: Semantics(
                              label: 'Codice QR per l\'app di autenticazione',
                              child: Image.memory(base64Decode(att['qr_png'] as String),
                                  width: 200, height: 200, filterQuality: FilterQuality.none),
                            ),
                          ),
                          const SizedBox(height: 8),
                          Text('oppure inserisci a mano la chiave (${att['emittente']}, account ${att['account']}):',
                              style: tema.textTheme.bodySmall),
                          Row(children: [
                            Expanded(
                              child: SelectableText(att['segreto'] as String,
                                  style: const TextStyle(fontFamily: 'monospace', fontWeight: FontWeight.w500)),
                            ),
                            IconButton(
                              tooltip: 'Copia la chiave',
                              icon: const Icon(Icons.copy, size: 18),
                              onPressed: () async {
                                await Clipboard.setData(
                                    ClipboardData(text: (att['segreto'] as String).replaceAll(' ', '')));
                                if (context.mounted) mostraMessaggio(context, 'Chiave copiata');
                              },
                            ),
                          ]),
                        ],
                        const SizedBox(height: 12),
                        const Text('2. Scrivi qui il codice a 6 cifre che l\'app mostra:'),
                        const SizedBox(height: 8),
                      ] else
                        Text(
                          _recupero
                              ? 'Scrivi uno dei codici di recupero che hai salvato: vale una sola volta.'
                              : 'Scrivi il codice a 6 cifre dell\'app di autenticazione.',
                          textAlign: TextAlign.center,
                        ),
                      if (!daAttivare) const SizedBox(height: 16),
                      CampoCodice(
                        key: ValueKey(_recupero),
                        controller: _codice,
                        recupero: _recupero,
                        abilitato: !_inCorso && (!daAttivare || att != null),
                        onInvio: _invia,
                      ),
                      if (_errore != null) ...[
                        const SizedBox(height: 12),
                        Text(_errore!, style: TextStyle(color: tema.colorScheme.error)),
                      ],
                      const SizedBox(height: 20),
                      FilledButton(
                        onPressed: _inCorso || (daAttivare && att == null) ? null : _invia,
                        child: _inCorso
                            ? const SizedBox(height: 20, width: 20, child: CircularProgressIndicator(strokeWidth: 2))
                            : Text(daAttivare ? 'Attiva ed entra' : 'Verifica'),
                      ),
                      if (!daAttivare)
                        TextButton(
                          onPressed: _inCorso
                              ? null
                              : () => setState(() {
                                    _recupero = !_recupero;
                                    _codice.clear();
                                    _errore = null;
                                  }),
                          child: Text(_recupero ? 'Usa il codice dell\'app' : 'Usa un codice di recupero'),
                        ),
                      TextButton(
                        onPressed: _inCorso ? null : auth.annullaSecondoFattore,
                        child: const Text('Torna all\'accesso'),
                      ),
                      if (!daAttivare) ...[
                        const SizedBox(height: 8),
                        Text(
                          'Hai perso il telefono e i codici di recupero? Chiedi a un altro amministratore di '
                          'azzerare il tuo secondo fattore (Amministrazione → Organizzazione → Utenti).',
                          textAlign: TextAlign.center,
                          style: tema.textTheme.bodySmall,
                        ),
                      ],
                    ],
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Campo del codice: 6 cifre (si invia da solo alla sesta cifra, anche incollando «123 456»)
/// oppure, con [recupero], un codice di recupero XXXX-XXXX-XXXX-XXXX.
class CampoCodice extends StatelessWidget {
  const CampoCodice({
    super.key,
    required this.controller,
    required this.onInvio,
    this.recupero = false,
    this.abilitato = true,
  });

  final TextEditingController controller;
  final VoidCallback onInvio;
  final bool recupero;
  final bool abilitato;

  Future<void> _incolla() async {
    final dati = await Clipboard.getData(Clipboard.kTextPlain);
    final testo = dati?.text ?? '';
    final pulito = recupero ? testo.trim().toUpperCase() : testo.replaceAll(RegExp(r'\D'), '');
    controller.text = recupero ? pulito : pulito.substring(0, pulito.length.clamp(0, 6));
    controller.selection = TextSelection.collapsed(offset: controller.text.length);
    if (!recupero && controller.text.length == 6) onInvio();
  }

  @override
  Widget build(BuildContext context) {
    return TextField(
      controller: controller,
      enabled: abilitato,
      autofocus: true,
      keyboardType: recupero ? TextInputType.text : TextInputType.number,
      autofillHints: const [AutofillHints.oneTimeCode],
      textAlign: TextAlign.center,
      style: TextStyle(fontSize: recupero ? 18 : 24, letterSpacing: recupero ? 2 : 8, fontFamily: 'monospace'),
      inputFormatters: recupero
          ? [
              FilteringTextInputFormatter.allow(RegExp(r'[A-Za-z0-9 \-]')),
              LengthLimitingTextInputFormatter(24),
            ]
          : [const _SoloSeiCifre()],
      decoration: InputDecoration(
        labelText: recupero ? 'Codice di recupero' : 'Codice a 6 cifre',
        hintText: recupero ? 'XXXX-XXXX-XXXX-XXXX' : '000000',
        suffixIcon: IconButton(tooltip: 'Incolla', icon: const Icon(Icons.content_paste), onPressed: abilitato ? _incolla : null),
      ),
      onChanged: (v) {
        if (!recupero && v.length == 6) onInvio();
      },
      onSubmitted: (_) => onInvio(),
    );
  }
}

/// Tiene solo le cifre (anche di un codice incollato con spazi o trattini), al massimo 6.
class _SoloSeiCifre extends TextInputFormatter {
  const _SoloSeiCifre();

  @override
  TextEditingValue formatEditUpdate(TextEditingValue vecchio, TextEditingValue nuovo) {
    var cifre = nuovo.text.replaceAll(RegExp(r'\D'), '');
    if (cifre.length > 6) cifre = cifre.substring(0, 6);
    if (cifre == nuovo.text) return nuovo;
    return TextEditingValue(text: cifre, selection: TextSelection.collapsed(offset: cifre.length));
  }
}

/// Finestra dei 10 codici di recupero, mostrati una volta sola: «Copia» e «Scarica .txt». Con
/// [primaVolta] (attivazione) si chiude solo dopo aver confermato di averli salvati.
Future<void> mostraCodiciRecupero(BuildContext context, List<String> codici, String testo,
    {bool primaVolta = false}) async {
  final contenuto = testo.isNotEmpty ? testo : '${codici.join('\n')}\n';
  var salvati = !primaVolta;
  await showDialog<void>(
    context: context,
    barrierDismissible: !primaVolta,
    builder: (c) => StatefulBuilder(
      builder: (c, aggiorna) => AlertDialog(
        title: const Text('Codici di recupero'),
        content: SizedBox(
          width: 420,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              const Text(
                'Se non hai il telefono, ognuno di questi codici vale una volta sola al posto del codice '
                'a 6 cifre. Salvali in un posto sicuro, separato dal telefono: non si potranno più vedere.',
              ),
              const SizedBox(height: 12),
              Wrap(spacing: 24, runSpacing: 6, children: [
                for (final codice in codici)
                  SizedBox(
                    width: 180,
                    child: SelectableText(codice,
                        style: const TextStyle(fontFamily: 'monospace', fontSize: 15, fontWeight: FontWeight.w500)),
                  ),
              ]),
              const SizedBox(height: 12),
              Wrap(spacing: 8, children: [
                OutlinedButton.icon(
                  icon: const Icon(Icons.copy, size: 18),
                  label: const Text('Copia'),
                  onPressed: () async {
                    await Clipboard.setData(ClipboardData(text: contenuto));
                    if (c.mounted) mostraMessaggio(c, 'Codici copiati');
                  },
                ),
                OutlinedButton.icon(
                  icon: const Icon(Icons.download, size: 18),
                  label: const Text('Scarica .txt'),
                  onPressed: () => scaricaBytes(utf8.encode(contenuto), 'aura-codici-di-recupero.txt'),
                ),
              ]),
              if (primaVolta)
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  value: salvati,
                  onChanged: (v) => aggiorna(() => salvati = v ?? false),
                  title: const Text('Ho salvato i codici di recupero'),
                ),
            ]),
          ),
        ),
        actions: [
          FilledButton(
            onPressed: salvati ? () => Navigator.pop(c) : null,
            child: Text(primaVolta ? 'Entra in AURA' : 'Chiudi'),
          ),
        ],
      ),
    ),
  );
}

/// Menu utente → «Secondo fattore» (amministratori): stato, data di attivazione, codici di
/// recupero rimasti e nuovi codici (serve un codice dell'app).
Future<void> mostraSecondoFattore(BuildContext context) async {
  final api = apiDi(context);
  Future<Map<String, dynamic>> carica() async =>
      await api.get('/api/v1/auth/secondo-fattore') as Map<String, dynamic>;
  var dati = carica();
  await showDialog<void>(
    context: context,
    builder: (c) => StatefulBuilder(
      builder: (c, aggiorna) => AlertDialog(
        title: const Text('Secondo fattore'),
        content: SizedBox(
          width: 420,
          child: FutureBuilder<Map<String, dynamic>>(
            future: dati,
            builder: (c, snap) {
              if (snap.connectionState != ConnectionState.done) {
                return const SizedBox(height: 80, child: Center(child: CircularProgressIndicator()));
              }
              if (snap.hasError) return Text('${snap.error}');
              final d = snap.data!;
              if (d['attivo'] != true) {
                return Text(d['obbligatorio'] == true
                    ? 'Non attivo: lo attiverai al prossimo accesso.'
                    : 'Non attivo: per il tuo utente non è richiesto.');
              }
              return Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
                Text('Attivo dal ${formatData(d['attivato_il'])} (app di autenticazione, codici a 6 cifre).'),
                const SizedBox(height: 8),
                Text('Codici di recupero non ancora usati: ${d['codici_rimasti']}'
                    '${d['codici_generati_il'] != null ? ' (generati il ${formatData(d['codici_generati_il'])})' : ''}.'),
                if (d['ultimo_uso'] != null) ...[
                  const SizedBox(height: 8),
                  Text('Ultimo accesso con il secondo fattore: ${formatData(d['ultimo_uso'])}.'),
                ],
                const SizedBox(height: 16),
                OutlinedButton.icon(
                  icon: const Icon(Icons.refresh),
                  label: const Text('Genera nuovi codici di recupero'),
                  onPressed: () async {
                    final nuovi = await _chiediCodice(c, api);
                    if (nuovi == null || !c.mounted) return;
                    await mostraCodiciRecupero(c, List<String>.from(nuovi['codici_recupero'] as List),
                        (nuovi['testo_codici'] as String?) ?? '');
                    aggiorna(() => dati = carica());
                  },
                ),
                const SizedBox(height: 8),
                Text(
                  'Telefono perso o cambiato? Un altro amministratore può azzerare il tuo secondo fattore '
                  '(Amministrazione → Organizzazione → Utenti): al prossimo accesso lo attiverai di nuovo.',
                  style: Theme.of(c).textTheme.bodySmall,
                ),
              ]);
            },
          ),
        ),
        actions: [TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi'))],
      ),
    ),
  );
}

/// Chiede il codice dell'app e genera i nuovi codici di recupero (null se annullato).
Future<Map<String, dynamic>?> _chiediCodice(BuildContext context, ApiClient api) {
  final codice = TextEditingController();
  String? errore;
  var inCorso = false;
  return showDialog<Map<String, dynamic>>(
    context: context,
    builder: (c) => StatefulBuilder(builder: (c, aggiorna) {
      Future<void> invia() async {
        if (inCorso || codice.text.length != 6) return;
        aggiorna(() => (inCorso, errore) = (true, null));
        try {
          final r = await api.post('/api/v1/auth/secondo-fattore/codici-recupero', {'codice': codice.text})
              as Map<String, dynamic>;
          if (c.mounted) Navigator.pop(c, r);
        } catch (e) {
          codice.clear();
          if (c.mounted) aggiorna(() => (inCorso, errore) = (false, e.toString()));
        }
      }

      return AlertDialog(
        title: const Text('Nuovi codici di recupero'),
        content: SizedBox(
          width: 360,
          child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            const Text('I codici di recupero attuali non varranno più. Per confermare scrivi il codice dell\'app.'),
            const SizedBox(height: 12),
            CampoCodice(controller: codice, onInvio: invia, abilitato: !inCorso),
            if (errore != null) ...[
              const SizedBox(height: 8),
              Text(errore!, style: TextStyle(color: Theme.of(c).colorScheme.error)),
            ],
          ]),
        ),
        actions: [
          TextButton(onPressed: inCorso ? null : () => Navigator.pop(c), child: const Text('Annulla')),
          FilledButton(onPressed: inCorso ? null : invia, child: const Text('Genera')),
        ],
      );
    }),
  );
}
