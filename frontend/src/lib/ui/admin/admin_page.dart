import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../stato/auth_state.dart';
import '../../stato/configurazione_voci.dart';
import '../colori_voci.dart';
import '../comuni.dart';
import '../permessi.dart';
import 'ente_accesso.dart';
import 'gruppi_schede.dart';
import 'pacchetti.dart';
import 'registro_ia.dart';
import 'riservatezza.dart';

/// Da dove viene un modello o una checklist: dal pacchetto standard (eventualmente
/// modificato dall'ente) oppure creato dall'ente.
String provenienza(Map<String, dynamic> o) => o['pacchetto'] == null
    ? 'creato dall\'ente'
    : o['impronta'] == o['impronta_base']
        ? 'standard (${o['pacchetto']})'
        : 'standard modificato dall\'ente';

/// Amministrazione dell'ente: accesso, organizzazione (profilo, strutture, gruppi, utenti, destinatari delle e-mail, dati
/// per gli atti), configurazione (percorsi, RAG, posta, stato dei servizi), riservatezza, registro IA e, se l'ente li usa,
/// pacchetti (gli aggiornamenti delle norme sono in Archivi). Le sottovoci sono in gruppi_schede.dart.
class AdminPage extends StatelessWidget {
  const AdminPage({super.key});

  @override
  Widget build(BuildContext context) {
    final redazione = context.read<AuthState>().utente?.modulo('redazione') ?? false;
    final anticorruzione = context.read<AuthState>().utente?.modulo('anticorruzione') ?? false;
    final amministratore = context.read<AuthState>().utente?.isAdmin ?? false; // S2: Registro IA
    final organizzazione = sottovociVisibili(context, vociOrganizzazione);
    final configurazione = sottovociVisibili(context, vociConfigurazione);
    final schede = <(Scheda, Widget)>[
      const (Scheda(Icon(Icons.login), 'Accesso'), AccessoEntePage()),
      const (Scheda(Icon(Icons.shield_outlined), 'Riservatezza'), RiservatezzaPage()),
      // S2: attività svolte con l'IA, solo per l'amministratore (anche se il gruppo avesse la scheda)
      if (amministratore) const (Scheda(Icon(Icons.fact_check_outlined), 'Registro IA'), RegistroIaPage()),
      if (redazione || anticorruzione)
        const (Scheda(Icon(Icons.inventory_2_outlined), 'Pacchetti'), PacchettiPage()),
      // AURA: gli aggiornamenti Normattiva sono in Archivi → Aggiornamenti (archivi/archivi_page.dart)
    ];
    // AURA (Gruppi): come nelle altre voci (l'amministratore vede comunque tutto)
    final visibili = [
      if (amministratore) // le altre schede sono degli amministratori
        for (final s in schedeVisibili(context, 'amministrazione', schede, (s) => s.$1.testo))
        (s.$1, PermessoScheda.di(context, 'amministrazione', s.$1.testo, child: s.$2) as Widget),
    ];
    // 23/12/2026: Organizzazione e Configurazione raccolgono più schede, ognuna con il suo permesso; subito dopo Accesso
    Scheda gruppo(IconData icona, String nome, List<SottovoceAdmin> voci) => Scheda(
          Badge(
            isLabelVisible: qualcunaDaConfigurare(voci),
            smallSize: 8,
            backgroundColor: ColoriVoci.nonConfigurata,
            child: Icon(icona),
          ),
          nome,
        );
    final posto = visibili.isNotEmpty && visibili.first.$1.testo == 'Accesso' ? 1 : 0;
    final tutte = <(Scheda Function(), Widget)>[
      for (final s in visibili.take(posto)) (() => s.$1, s.$2),
      if (organizzazione.isNotEmpty)
        (() => gruppo(Icons.account_tree_outlined, 'Organizzazione', organizzazione),
            GruppoSchedeAdmin(key: const ValueKey('organizzazione'), voci: organizzazione)),
      if (configurazione.isNotEmpty)
        (() => gruppo(Icons.settings_outlined, 'Configurazione', configurazione),
            GruppoSchedeAdmin(key: const ValueKey('configurazione'), voci: configurazione)),
      for (final s in visibili.skip(posto)) (() => s.$1, s.$2),
    ];
    return DefaultTabController(
      length: tutte.length,
      child: Column(children: [
        ListenableBuilder(
          listenable: ConfigurazioneVoci.istanza,
          builder: (context, _) => BarraSchede(schede: [for (final s in tutte) s.$1()]),
        ),
        Expanded(child: TabBarView(children: [for (final s in tutte) s.$2])),
        // riconoscimento all'originale (NOTICE di atti-pa), a BetterCallClaude Italia, a MikeOSS, a
        // visura-api, a SearXNG, a istat_mcp_server e a That Open: sempre visibili in fondo (sul telefono quelli dopo atti-pa in una riga sola)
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
                    CreditiIstatMcp(),
                    CreditiThatOpen(),
                  ],
          ),
        ),
      ]),
    );
  }
}
