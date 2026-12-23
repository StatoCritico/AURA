import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../manutenzione/documenti_cartella.dart';
import '../patrimonio/edifici_mappa_page.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import 'adeguamento.dart';
import 'comuni_pi.dart';
import 'documento_strategia.dart';
import 'programma.dart';
import 'riferimenti.dart';
import 'scadenze.dart';
import 'sgsa.dart';

export 'comuni_pi.dart' show percorsoPrevenzione;

/// Voce «Prev. incendi» del menu, dal 23/12/2026 in otto schede: Sedi, Adeguamento (stato delle strutture), Attività
/// soggette (con pratiche, scadenze ed elenco del D.P.R. 151), Documenti VVF, SGSA, Programma e risorse, Documento di strategia,
/// Riferimenti. Una pagina che chiede al navigatore una tabella ([schedaDellaTabella]) porta alla sua scheda.
class PrevenzioneIncendiPage extends StatefulWidget {
  const PrevenzioneIncendiPage({super.key, this.azione});

  /// Pulsante in alto a destra, per chi ha «Usa» su almeno una scheda (importazione della strategia). Chiama
  /// [ricarica] quando ha scritto dei dati: la pagina aperta si rilegge.
  final Widget Function(VoidCallback ricarica)? azione;

  static const voci = <Scheda>[
    Scheda(Icon(Icons.apartment_outlined), 'Sedi'),
    Scheda(Icon(Icons.account_tree_outlined), 'Adeguamento',
        suggerimento: 'Stato delle strutture, lotti, interventi e incarichi'),
    Scheda(Icon(Icons.local_fire_department_outlined), 'Attività soggette',
        suggerimento: 'Attività delle sedi, pratiche, scadenze ed elenco del D.P.R. 151'),
    Scheda(Icon(Icons.folder_outlined), 'Documenti VVF',
        suggerimento: 'PDF e planimetrie della cartella VVF di ogni ambito, sede per sede'),
    Scheda(Icon(Icons.groups_outlined), 'SGSA',
        suggerimento: 'Gestione della sicurezza: squadre, addetti, formazione, piani di emergenza, eventi'),
    Scheda(Icon(Icons.savings_outlined), 'Programma e risorse',
        suggerimento: 'Fabbisogno, finanziamenti, stime comunicate e spese'),
    Scheda(Icon(Icons.description_outlined), 'Documento di strategia', suggerimento: 'Edizioni annuali del documento'),
    Scheda(Icon(Icons.gavel_outlined), 'Riferimenti',
        suggerimento: 'Scadenze di legge, norme e procedure, gruppo di lavoro'),
  ];

  /// Le schede dei permessi che bastano, una qualsiasi, a mostrare la scheda.
  static List<String> permessi(String scheda) =>
      scheda == 'Attività soggette' ? const ['Attività soggette', 'Scadenze', 'Elenco DPR 151'] : [scheda];

  @override
  State<PrevenzioneIncendiPage> createState() => _PrevenzioneIncendiPageState();
}

class _PrevenzioneIncendiPageState extends State<PrevenzioneIncendiPage> with SingleTickerProviderStateMixin {
  final _navigatore = NavigatorePatrimonio();
  late final List<Scheda> _visibili;
  late final TabController _schede;
  int _letture = 0;

  static bool _vede(BuildContext context, String scheda) => vedeScheda(context, 'prevenzione_incendi', scheda);

  @override
  void initState() {
    super.initState();
    _visibili = [
      for (final v in PrevenzioneIncendiPage.voci)
        if (PrevenzioneIncendiPage.permessi(v.testo).any((p) => _vede(context, p))) v,
    ];
    _schede = TabController(length: _visibili.length, vsync: this);
    _navigatore.addListener(_ascolta);
  }

  /// Porta alla scheda della tabella chiesta. La richiesta resta per la sottoscheda e la griglia, che la consuma.
  void _ascolta() {
    final dove = schedaDellaTabella[_navigatore.richiesta?.pagina];
    if (dove == null || !_vede(context, dove.$2)) return;
    final i = _visibili.indexWhere((v) => v.testo == dove.$1);
    if (i >= 0 && i != _schede.index) _schede.animateTo(i);
  }

  static Widget _pagina(String scheda) => switch (scheda) {
        'Sedi' => const EdificiMappaPage(titolo: 'Prev. incendi'),
        'Adeguamento' => const AdeguamentoAntincendio(),
        'Attività soggette' => const AttivitaSoggette(),
        'Documenti VVF' => const DocumentiCartella(materia: 'antincendio'),
        'SGSA' => const SgsaAntincendio(),
        'Programma e risorse' => const ProgrammaAntincendio(),
        'Documento di strategia' => const DocumentoStrategia(),
        _ => const RiferimentiAntincendio(),
      };

  @override
  void dispose() {
    _navigatore.removeListener(_ascolta);
    _schede.dispose();
    _navigatore.dispose();
    super.dispose();
  }

  Widget _barra(BuildContext context) {
    final barra = BarraSchede(
      controller: _schede,
      schede: _visibili,
      guida: Guida('Prev. incendi', [for (final v in _visibili) '${v.testo}: ${v.testoSuggerimento}.']),
    );
    if (widget.azione == null || (utenteDi(context)?.permessoVoce('prevenzione_incendi') ?? 'usa') != 'usa') return barra;
    final azione = widget.azione!(() => setState(() => _letture++));
    return LayoutBuilder(
      builder: (context, spazio) => spazio.maxWidth < 700
          ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              barra,
              Padding(
                padding: const EdgeInsets.fromLTRB(8, 4, 8, 0),
                child: Align(alignment: Alignment.centerRight, child: azione),
              ),
            ])
          : Row(children: [
              Expanded(child: barra),
              Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: azione),
            ]),
    );
  }

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider<NavigatorePatrimonio>.value(
      value: _navigatore,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        _barra(context),
        Expanded(
          child: TabBarView(key: ValueKey(_letture), controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
            for (final v in _visibili)
              PermessoScheda.di(context, 'prevenzione_incendi', v.testo, child: _pagina(v.testo)),
          ]),
        ),
      ]),
    );
  }
}

/// Attività soggette: le attività delle sedi, lo storico delle pratiche, le scadenze dei rinnovi e l'elenco del D.P.R.
/// 151 (Allegato I). Scadenze ed Elenco seguono il loro permesso.
class AttivitaSoggette extends StatelessWidget {
  const AttivitaSoggette({super.key});

  @override
  Widget build(BuildContext context) => SottoschedePI(voci: [
        SottoschedaPI(
          const Scheda.testo('Attività delle sedi', suggerimento: 'Attività soggette di ogni sede, con SCIA o CPI e prossimo rinnovo'),
          tabelle: const ['sedi_attivita_pi'],
          permesso: 'Attività soggette',
          (schede, c) => PaginaTabella(
            tabella: 'sedi_attivita_pi',
            schede: schede,
            controllerSchede: c,
            filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')],
          ),
        ),
        SottoschedaPI(
          const Scheda.testo('Pratiche', suggerimento: 'Storico: SCIA, rinnovi, varianti, con la sottoclasse di allora'),
          tabelle: const ['pi_pratiche'],
          permesso: 'Attività soggette',
          (schede, c) => PaginaTabella(
            tabella: 'pi_pratiche',
            schede: schede,
            controllerSchede: c,
            filtriSuperiori: const [FiltroSuperiore('sede_attivita_id', 'sedi_attivita_pi', 'Attività della sede')],
          ),
        ),
        SottoschedaPI(
          const Scheda.testo('Scadenze', suggerimento: 'Rinnovi periodici scaduti e in scadenza'),
          permesso: 'Scadenze',
          (schede, c) => PaginaConSchede(schede: schede, controller: c, child: const ScadenzeAntincendio()),
        ),
        SottoschedaPI(
          const Scheda.testo('Elenco DPR 151', suggerimento: 'Le attività soggette dell\'Allegato I'),
          tabelle: const ['pi_attivita'],
          permesso: 'Elenco DPR 151',
          (schede, c) => PaginaTabella(tabella: 'pi_attivita', schede: schede, controllerSchede: c),
        ),
      ]);
}
