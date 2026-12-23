import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../stato/auth_state.dart';
import '../../stato/configurazione_voci.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../contratti/rup.dart';
import 'dati_atti.dart';
import 'dati_strutture.dart';
import 'destinatari_email.dart';
import 'ente_posta.dart';
import 'ente_rag.dart';
import 'gruppi.dart';
import 'percorsi.dart';
import 'profilo_ente.dart';
import 'singoli_utenti.dart';
import 'stato_servizi.dart';
import 'strutture.dart';
import 'utenti.dart';

/// Una sottovoce di Amministrazione → Organizzazione o Configurazione: tiene il permesso della scheda [permesso]
/// (etichetta in vociMenu), che di solito è il suo nome.
class SottovoceAdmin {
  const SottovoceAdmin(this.scheda, this.pagina, {this.permesso});

  final Scheda scheda;
  final Widget pagina;
  final String? permesso;

  String get etichettaPermesso => permesso ?? scheda.testo;
}

/// L'unica scheda di Amministrazione che può avere anche chi non è amministratore (permesso «Usa» o «Mostra»).
const schedaRup = 'RUP';

/// Amministrazione → Organizzazione (23/12/2026): chi è l'ente e chi ci lavora.
const vociOrganizzazione = [
  SottovoceAdmin(Scheda.testo('Profilo dell\'ente'), ProfiloEntePage()),
  SottovoceAdmin(Scheda.testo('Strutture organizzative'), StrutturePage()),
  // tutti i dati delle strutture in tabella, con l'albero, o in scheda: stesso permesso
  SottovoceAdmin(Scheda.testo('Dati strutture'), DatiStrutturePage(), permesso: 'Strutture organizzative'),
  // con la sottoscheda «Singoli utenti» (permessi personali)
  SottovoceAdmin(Scheda.testo('Gruppi'), GruppiEUtentiPage(gruppi: GruppiPage())),
  SottovoceAdmin(Scheda.testo('Utenti'), UtentiEntePage()),
  // anagrafica dei RUP per gli atti (progettazione/aura_rup.md); fino al 23/12/2026 era in Contratti
  SottovoceAdmin(Scheda.testo(schedaRup), RupPage()),
  // erano una finestra di Gruppi: ne seguono il permesso
  SottovoceAdmin(Scheda.testo('Destinatari delle e-mail'), DestinatariEmailPage(), permesso: 'Gruppi'),
  SottovoceAdmin(Scheda.testo('Dati per gli atti'), DatiAttiPage()),
];

/// Amministrazione → Configurazione (23/12/2026): collegamenti e servizi di cui AURA ha bisogno.
const vociConfigurazione = [
  SottovoceAdmin(Scheda.testo('Percorsi'), PercorsiPage()),
  SottovoceAdmin(Scheda.testo('Collegamento al RAG'), RagEntePage()),
  SottovoceAdmin(Scheda.testo('Posta in uscita'), PostaEntePage()),
  // verifica dei servizi da cui dipende AURA (come /doctor di BetterCallClaude)
  SottovoceAdmin(Scheda.testo('Stato dei servizi'), StatoServiziPage()),
];

/// Le sottovoci che l'utente vede: secondo i permessi e, per i dati degli atti, solo se l'ente redige gli atti.
List<SottovoceAdmin> sottovociVisibili(BuildContext context, List<SottovoceAdmin> voci) {
  final utente = context.read<AuthState>().utente;
  final redazione = utente?.modulo('redazione') ?? false;
  final amministratore = utente?.isAdmin ?? true;
  return [
    for (final v in voci)
      if ((amministratore || v.scheda.testo == schedaRup) &&
          vedeScheda(context, 'amministrazione', v.etichettaPermesso) && (redazione || v.pagina is! DatiAttiPage)) v,
  ];
}

/// Qualche sottovoce non è ancora configurata: la scheda che le raccoglie ha un puntino arancio.
bool qualcunaDaConfigurare(List<SottovoceAdmin> voci) => voci.any((v) {
      final chiave = chiaveScheda('amministrazione', v.etichettaPermesso);
      return chiave != null && !ConfigurazioneVoci.istanza.configurata(chiave);
    });

/// La pagina con le sottovoci in una seconda barra; i colori (arancio = da configurare) li mette [BarraSchede].
class GruppoSchedeAdmin extends StatefulWidget {
  const GruppoSchedeAdmin({super.key, required this.voci});

  final List<SottovoceAdmin> voci;

  @override
  State<GruppoSchedeAdmin> createState() => _GruppoSchedeAdminState();
}

class _GruppoSchedeAdminState extends State<GruppoSchedeAdmin> with SingleTickerProviderStateMixin {
  late final _voci = widget.voci;
  late final _sotto = TabController(length: _voci.length, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        BarraSchede(controller: _sotto, schede: [for (final v in _voci) v.scheda]),
        Expanded(
          child: TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
            for (final v in _voci) PermessoScheda.di(context, 'amministrazione', v.etichettaPermesso, child: v.pagina),
          ]),
        ),
      ]);
}
