import 'package:flutter/material.dart';

import '../stato/auth_state.dart';
import 'comuni.dart';
import 'finestra_calendario.dart';
import 'permessi.dart';
import 'scadenzario.dart';
import 'scarica_tabella.dart';

/// A cosa serve ogni voce del menu (per le schede "I tuoi moduli").
const _descrizioni = {
  'Patrimonio': 'Immobili dell\'azienda: edifici, dati catastali e documenti.',
  'Affitti': 'Locazioni attive e passive, spese condominiali, immobili da reddito e aste, con scadenze e controlli.',
  'BIM': 'Modelli IFC delle sedi: visualizzatore, ricerche, verifiche del progetto, tavole in PDF, rilievi con nuvole di punti, segnalazioni BCF e giornale dei lavori.',
  'Programmazione': 'Cruscotto dei contratti per la direzione e finanziamenti da rendicontare.',
  'Contratti': 'Affidamenti diretti, accordi quadro e gare.',
  'Manutenzione': 'Scadenze, autorizzazioni, impianti e documenti di ogni sede.',
  'Prev. incendi': 'Attività soggette, pratiche e scadenze dei Vigili del fuoco, squadra antincendio.',
  'Contabilità': 'SAL e certificati dai file di PriMus, prezzari, fatture e quadro economico.',
  'Energia': 'APE e diagnosi, autoproduzione, contatori e curve, convenzioni, CER, GSE e ARERA.',
  'Archivi': 'Archivi dei documenti e aggiornamenti delle norme da Normattiva.',
  'Atti': 'Redazione degli atti guidata dai modelli, controllo successivo di regolarità, libreria normativa, '
      'modelli e checklist dell\'ente e l\'assistente, che scrive e rivede testi e risponde sui documenti.',
  'Procedimento': 'Fasi fatte, da fare e saltate di un contratto, attività, corrispondenza e protocollo, riepilogo economico, '
      'CRE e collaudo, incarichi collegati ai lavori, prezzari, adeguamento e revisione dei prezzi.',
  'Trasparenza': 'Obblighi di pubblicazione con le scadenze, contratti pubblicati sul sito, verifiche ANAC dei dati in '
      'Amministrazione Trasparente, anticorruzione (mappatura dei '
      'processi, rischi e misure) e performance (obiettivi del PIAO).',
  'Strumenti': 'Da PDF a documento modificabile e, per chi le segue, ricerche e feedback degli utenti.',
  'Amministrazione': 'Utenti, strutture, accesso e configurazione dell\'ente.',
};

/// AURA-Home, la pagina iniziale: due schede (31/12/2026), «Home» e «Scadenzario» (ui/scadenzario.dart). Chi non ha nessun modulo vede
/// solo la Home.
class HomePage extends StatefulWidget {
  const HomePage({super.key, required this.utente, required this.moduli, required this.onApri});

  final Utente utente;
  final List<(String, IconData)> moduli; // voci del menu (etichetta, icona), senza la Home
  final void Function(String voce, String? scheda) onApri; // apre la voce del menu (e la scheda)

  static const schede = [
    Scheda(Icon(Icons.home_outlined), 'Home', suggerimento: 'Messaggi, cose da fare e i tuoi moduli'),
    Scheda(Icon(Icons.event_note_outlined), 'Scadenzario', suggerimento: 'Le scadenze di tutte le pagine che vedi, in un elenco o in un calendario'),
  ];

  @override
  State<HomePage> createState() => _HomePageState();
}

class _HomePageState extends State<HomePage> with SingleTickerProviderStateMixin {
  late final TabController _schede;

  @override
  void initState() {
    super.initState();
    _schede = TabController(length: HomePage.schede.length, vsync: this);
  }

  @override
  void dispose() {
    _schede.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    Widget permesso(Widget pagina) => PermessoScheda.voce(context, 'home', child: pagina);
    final casa = permesso(_Casa(utente: widget.utente, moduli: widget.moduli, onApri: widget.onApri));
    if (widget.moduli.isEmpty) return casa;
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      BarraSchede(controller: _schede, schede: HomePage.schede),
      Expanded(child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [casa, permesso(const ScadenzarioPagina())])),
    ]);
  }
}

/// Scheda «Home»: saluto, messaggio dell'amministratore dell'ente, le cose da
/// fare per l'utente (con la voce del menu dove si fanno) e i moduli a cui ha accesso.
class _Casa extends StatefulWidget {
  const _Casa({required this.utente, required this.moduli, required this.onApri});

  final Utente utente;
  final List<(String, IconData)> moduli; // voci del menu (etichetta, icona), senza la Home
  final void Function(String voce, String? scheda) onApri; // apre la voce del menu (e la scheda)

  @override
  State<_Casa> createState() => _CasaState();
}

class _CasaState extends State<_Casa> {
  late Future<Map<String, dynamic>> _home;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() => setState(() {
        // senza moduli non c'è niente da chiedere
        _home = widget.moduli.isEmpty
            ? Future.value(const {'da_fare': <dynamic>[]})
            : apiDi(context).get('/api/v1/home').then((v) => v as Map<String, dynamic>);
      });

  static String _saluto(DateTime ora) => ora.hour < 13 ? 'Buongiorno' : (ora.hour < 18 ? 'Buon pomeriggio' : 'Buonasera');

  IconData _icona(String voce) => widget.moduli.where((m) => m.$1 == voce).firstOrNull?.$2 ?? Icons.arrow_forward;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final u = widget.utente;
    return ListView(padding: const EdgeInsets.all(16), children: [
      Text('${_saluto(DateTime.now())}, ${u.nomeCompleto}', style: tema.textTheme.headlineSmall),
      Text([u.ente.nome, ?u.ufficio].join(' · '), style: tema.textTheme.bodyMedium?.copyWith(color: tema.colorScheme.onSurfaceVariant)),
      const SizedBox(height: 16),
      if (widget.moduli.isEmpty)
        const Text('Nessun modulo abilitato per il tuo ente o per i tuoi ruoli: rivolgiti all\'amministratore.')
      else
        Caricamento<Map<String, dynamic>>(
          future: _home,
          riprova: _carica,
          builder: (context, home) {
            final daFare = (home['da_fare'] as List).cast<Map<String, dynamic>>();
            final messaggio = home['benvenuto'] as String?;
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              if (messaggio != null && messaggio.trim().isNotEmpty)
                Card(
                  color: tema.colorScheme.secondaryContainer,
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Icon(Icons.campaign_outlined, color: tema.colorScheme.onSecondaryContainer),
                      const SizedBox(width: 12),
                      Expanded(child: TestoAssistenza(messaggio, stile: TextStyle(color: tema.colorScheme.onSecondaryContainer))),
                    ]),
                  ),
                ),
              Sezione(
                titolo: 'Da fare',
                azioni: [
                  if (daFare.isNotEmpty)
                    ScaricaTabella.mappe(titolo: 'Da fare', elenco: daFare, colonne: const {'Cosa': 'testo', 'Voce': 'voce', 'Scheda': 'dove'}),
                ],
                child: daFare.isEmpty
                    ? const Text('Niente in sospeso.')
                    : Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                        for (final v in daFare)
                          ListTile(
                            contentPadding: EdgeInsets.zero,
                            leading: Icon(_icona(v['voce'] as String)),
                            title: Text('${v['testo']}'),
                            subtitle: Text([v['voce'], ?v['dove']].join(' › ')),
                            trailing: const Icon(Icons.chevron_right),
                            onTap: () => widget.onApri(v['voce'] as String, v['dove'] as String?),
                          ),
                      ]),
              ),
              Align(
                alignment: Alignment.centerLeft,
                child: OutlinedButton.icon(
                  key: const Key('scadenze-calendario'),
                  onPressed: () => showDialog<void>(context: context, builder: (_) => const FinestraCalendario()),
                  icon: const Icon(Icons.event_outlined),
                  label: const Text('Scadenze nel calendario'),
                ),
              ),
            ]);
          },
        ),
      if (widget.moduli.isNotEmpty) ...[
        const SizedBox(height: 16),
        Text('I tuoi moduli', style: tema.textTheme.titleMedium),
        const SizedBox(height: 8),
        Wrap(spacing: 12, runSpacing: 12, children: [
          for (final (etichetta, icona) in widget.moduli)
            SizedBox(
              width: 300,
              child: Card(
                child: InkWell(
                  onTap: () => widget.onApri(etichetta, null),
                  borderRadius: BorderRadius.circular(12),
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
                      Icon(icona, color: tema.colorScheme.primary),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                          Text(etichetta, style: tema.textTheme.titleSmall),
                          if (_descrizioni[etichetta] case final d?) Text(d, style: tema.textTheme.bodySmall),
                        ]),
                      ),
                    ]),
                  ),
                ),
              ),
            ),
        ]),
      ],
    ]);
  }
}
