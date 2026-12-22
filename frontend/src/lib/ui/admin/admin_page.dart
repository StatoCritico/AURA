import 'package:flutter/material.dart';

import '../../util/download.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'package:provider/provider.dart';

import '../../stato/auth_state.dart';
import 'ente_accesso.dart';
import 'gruppi.dart';
import 'percorsi.dart';
import 'utenti.dart';
import 'ente_posta.dart';
import 'ente_rag.dart';
import 'pacchetti.dart';
import 'singoli_utenti.dart';
import 'profilo_ente.dart';
import 'stato_servizi.dart';
import 'registro_ia.dart';
import 'riservatezza.dart';
import 'strutture.dart';
import '../../util/scelta_file.dart';
import '../../util/formati.dart';

/// Da dove viene un modello o una checklist: dal pacchetto standard (eventualmente
/// modificato dall'ente) oppure creato dall'ente.
String provenienza(Map<String, dynamic> o) => o['pacchetto'] == null
    ? 'creato dall\'ente'
    : o['impronta'] == o['impronta_base']
        ? 'standard (${o['pacchetto']})'
        : 'standard modificato dall\'ente';

/// Amministrazione dell'ente: profilo, accesso, strutture organizzative, gruppi (AURA), utenti, percorsi (AURA), collegamento al RAG,
/// posta e stato dei servizi (AURA) sempre;
/// dati per gli atti e pacchetti se l'ente usa la redazione degli atti (gli aggiornamenti delle norme sono in Archivi).
class AdminPage extends StatelessWidget {
  const AdminPage({super.key});

  @override
  Widget build(BuildContext context) {
    final redazione = context.read<AuthState>().utente?.modulo('redazione') ?? false;
    final anticorruzione = context.read<AuthState>().utente?.modulo('anticorruzione') ?? false;
    final amministratore = context.read<AuthState>().utente?.isAdmin ?? false; // S2: Registro IA
    final schede = <(Scheda, Widget)>[
      const (Scheda(Icon(Icons.badge_outlined), 'Profilo dell\'ente'), ProfiloEntePage()),
      const (Scheda(Icon(Icons.login), 'Accesso'), AccessoEntePage()),
      const (Scheda(Icon(Icons.account_tree_outlined), 'Strutture organizzative'), StrutturePage()),
      // 21/12/2026: con la sottoscheda «Singoli utenti» (permessi personali)
      const (Scheda(Icon(Icons.groups_outlined), 'Gruppi'), GruppiEUtentiPage(gruppi: GruppiPage())),
      const (Scheda(Icon(Icons.people_outline), 'Utenti'), UtentiEntePage()),
      const (Scheda(Icon(Icons.folder_open_outlined), 'Percorsi'), PercorsiPage()),
      const (Scheda(Icon(Icons.hub_outlined), 'Collegamento al RAG'), RagEntePage()),
      const (Scheda(Icon(Icons.outgoing_mail), 'Posta in uscita'), PostaEntePage()),
      // AURA: verifica dei servizi da cui dipende AURA (come /doctor di BetterCallClaude)
      const (Scheda(Icon(Icons.monitor_heart_outlined), 'Stato dei servizi'), StatoServiziPage()),
      const (Scheda(Icon(Icons.shield_outlined), 'Riservatezza'), RiservatezzaPage()),
      // S2: attività svolte con l'IA, solo per l'amministratore (anche se il gruppo avesse la scheda)
      if (amministratore) const (Scheda(Icon(Icons.fact_check_outlined), 'Registro IA'), RegistroIaPage()),
      if (redazione) const (Scheda(Icon(Icons.apartment), 'Dati per gli atti'), _ModelliEnte()),
      if (redazione || anticorruzione)
        const (Scheda(Icon(Icons.inventory_2_outlined), 'Pacchetti'), PacchettiPage()),
      // AURA: gli aggiornamenti Normattiva sono in Archivi → Aggiornamenti (archivi/archivi_page.dart)
    ];
    // AURA (Gruppi): come nelle altre voci (l'amministratore vede comunque tutto)
    final visibili = schedeVisibili(context, 'amministrazione', schede, (s) => s.$1.testo);
    return DefaultTabController(
      length: visibili.length,
      child: Column(children: [
        BarraSchede(schede: [for (final s in visibili) s.$1]),
        Expanded(child: TabBarView(children: [
          for (final s in visibili) PermessoScheda.di(context, 'amministrazione', s.$1.testo, child: s.$2),
        ])),
        // riconoscimento all'originale (NOTICE di atti-pa), a BetterCallClaude Italia, a MikeOSS, a
        // visura-api e a SearXNG: sempre visibili in fondo (sul telefono quelli dopo atti-pa in una riga sola)
        const Divider(height: 1),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 6, 16, 6),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: MediaQuery.sizeOf(context).width < 700
                ? const [CreditiAttiPa(), CreditiTerziCompatti()]
                : const [
                    CreditiAttiPa(),
                    CreditiBetterCallClaude(),
                    CreditiMikeOss(),
                    CreditiVisuraApi(),
                    CreditiSearxng(),
                  ],
          ),
        ),
      ]),
    );
  }
}

// --- Modelli di atto e dati dell'ente ------------------------------------------------

/// Dati dell'ente usati da tutti i modelli e carta intestata. Modelli, specificità e
/// checklist si gestiscono in "Modelli e checklist".
class _ModelliEnte extends StatefulWidget {
  const _ModelliEnte();

  @override
  State<_ModelliEnte> createState() => _ModelliEnteState();
}

class _ModelliEnteState extends State<_ModelliEnte> {
  late Future<Map<String, dynamic>> _ente;
  final Map<String, TextEditingController> _valori = {};
  bool _salvataggio = false;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void dispose() {
    for (final c in _valori.values) {
      c.dispose();
    }
    super.dispose();
  }

  void _carica() {
    final api = apiDi(context);
    setState(() {
      _ente = api.get('/api/v1/ente').then((v) {
        final dati = v as Map<String, dynamic>;
        final valori = Map<String, dynamic>.from(dati['valori'] as Map);
        for (final c in List<Map<String, dynamic>>.from(dati['campi'] as List)) {
          _valori.putIfAbsent(c['nome'] as String, TextEditingController.new).text =
              valori[c['nome']]?.toString() ?? '';
        }
        return dati;
      });
    });
  }

  Future<void> _salvaDati() async {
    setState(() => _salvataggio = true);
    try {
      await apiDi(context).put('/api/v1/ente', {
        'valori': {for (final e in _valori.entries) e.key: e.value.text.trim()},
      });
      if (mounted) mostraMessaggio(context, 'Dati dell\'ente salvati');
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _salvataggio = false);
    }
  }

  Future<void> _caricaCarta() async {
    final file = await scegliFile(formatiTesto); // il DOCX lo converte in ODT l'API
    if (file == null || !mounted) return;
    try {
      await apiDi(context).postMultipart(
        '/api/v1/ente/carta-intestata',
        campi: {},
        campoFile: 'file',
        bytes: file.bytes,
        nomeFile: file.name,
      );
      if (mounted) mostraMessaggio(context, 'Carta intestata caricata');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _eliminaCarta() async {
    if (!await conferma(context, 'Togliere la carta intestata?',
        'I documenti useranno l\'impaginazione semplice predefinita.')) {
      return;
    }
    if (!mounted) return;
    try {
      await apiDi(context).delete('/api/v1/ente/carta-intestata');
      _carica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    return ListView(padding: const EdgeInsets.all(16), children: [
      Caricamento<Map<String, dynamic>>(
        future: _ente,
        riprova: _carica,
        builder: (context, ente) {
          final campi = List<Map<String, dynamic>>.from(ente['campi'] as List);
          final segnaposto = List<String>.from(ente['segnaposto_carta'] as List)
              .map((s) => '{{$s}}')
              .join(', ');
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Sezione(
              titolo: 'Dati dell\'ente',
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                const Text('Dati che si ripetono in tutti gli atti (delibere di programmazione, '
                    'luogo, sezione del TAR...). Negli atti sono proposti in automatico e '
                    'l\'utente può comunque modificarli. Vanno aggiornati a ogni nuovo esercizio.'),
                const SizedBox(height: 12),
                if (campi.isEmpty) const Text('Nessun modello attivo richiede dati dell\'ente.'),
                Wrap(spacing: 16, runSpacing: 12, children: [
                  for (final c in campi)
                    SizedBox(
                      width: 360,
                      child: TextField(
                        controller: _valori.putIfAbsent(c['nome'] as String, TextEditingController.new),
                        decoration: InputDecoration(
                          labelText: c['etichetta'] as String,
                          helperText: c['aiuto'] as String?,
                          helperMaxLines: 3,
                        ),
                      ),
                    ),
                ]),
                const SizedBox(height: 12),
                Align(
                  alignment: Alignment.centerLeft,
                  child: FilledButton.icon(
                    onPressed: _salvataggio ? null : _salvaDati,
                    icon: const Icon(Icons.save),
                    label: const Text('Salva i dati dell\'ente'),
                  ),
                ),
              ]),
            ),
            Sezione(
              titolo: 'Carta intestata',
              child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                Text('Documento ODT o DOCX (convertito in ODT al caricamento) con logo e impaginazione dell\'ente, con i segnaposto '
                    '$segnaposto nei punti in cui inserire le quattro parti dell\'atto. '
                    'Senza carta intestata si usa un\'impaginazione semplice.'),
                const SizedBox(height: 8),
                Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
                  Text(ente['carta_intestata'] == null
                      ? 'Nessuna carta intestata caricata.'
                      : 'In uso: ${ente['carta_intestata']}'),
                  OutlinedButton.icon(
                    onPressed: _caricaCarta,
                    icon: const Icon(Icons.upload_file),
                    label: const Text('Carica .odt o .docx'),
                  ),
                  if (ente['carta_intestata'] != null) ...[
                    OutlinedButton.icon(
                      onPressed: () => salvaFile(apiDi(context), '/api/v1/ente/carta-intestata',
                          ente['carta_intestata'] as String),
                      icon: const Icon(Icons.download),
                      label: const Text('Scarica'),
                    ),
                    TextButton(onPressed: _eliminaCarta, child: const Text('Togli')),
                  ],
                ]),
              ]),
            ),
          ]);
        },
      ),
    ]);
  }
}
