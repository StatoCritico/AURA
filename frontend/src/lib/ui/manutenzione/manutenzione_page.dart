import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../patrimonio/edifici_mappa_page.dart';
import '../patrimonio/griglia.dart';
import '../patrimonio/navigazione.dart';
import '../lavori_in_corso.dart';
import '../permessi.dart';
import 'acqua_page.dart';
import 'autorizzazioni_page.dart';
import 'comune_manutenzione.dart';
import 'criter_page.dart';
import 'fascicolo_page.dart';
import 'impianti_tecnici_page.dart';
import 'locali_medici_page.dart';
import 'nuovi_impianti_page.dart';
import 'referenti_page.dart';
import 'registro_eventi_page.dart';

/// Una scheda di un gruppo: icona, etichetta di common/gruppi.py (dà il permesso) e pagina.
typedef VoceManutenzione = (IconData, String, Widget);

/// Voce «Manutenzione» del menu. Dal 25/12/2026 otto gruppi: Sedi (elenco con la mappa e padiglioni), Fascicolo (tutte le
/// scadenze e il fascicolo di una sede), Nuovi impianti, Autorizzazioni (AUA e scarichi), Impianti elettrici (con ascensori, terra e ATEX), Impianti
/// meccanici, Sanità, Referenti. Gli impianti censiti hanno mappatura e documenti; le pratiche degli edifici stanno nelle loro schede.
class ManutenzionePage extends StatefulWidget {
  const ManutenzionePage({super.key});

  static const gruppi = <(IconData, String, List<VoceManutenzione>)>[
    (Icons.apartment_outlined, 'Sedi', [
      (Icons.apartment_outlined, 'Sedi', EdificiMappaPage(titolo: 'Manutenzione')),
      (Icons.domain_outlined, 'Padiglioni', PadiglioniSedi()),
    ]),
    (Icons.folder_zip_outlined, 'Fascicolo', [
      (Icons.folder_zip_outlined, 'Fascicolo', FascicoloPage()),
    ]),
    (Icons.add_task_outlined, 'Nuovi impianti', [
      (Icons.add_task_outlined, 'Nuovi impianti', NuoviImpiantiPage()),
    ]),
    (Icons.verified_outlined, 'Autorizzazioni', [
      (Icons.verified_outlined, 'Autorizzazioni', AutorizzazioniPage()),
    ]),
    (Icons.electrical_services_outlined, 'Impianti elettrici', [
      (Icons.elevator_outlined, 'Ascensori', ImpiantiTecniciPage(tabella: 'mt_ascensori', materia: 'ascensori')),
      (Icons.south_outlined, 'Impianti di terra', ImpiantiTecniciPage(tabella: 'mt_terra', materia: 'impianti_terra')),
      (Icons.warning_amber_outlined, 'ATEX', ImpiantiTecniciPage(tabella: 'mt_atex', materia: 'atex', nome: 'Luoghi')),
      (Icons.emergency_outlined, 'Illuminazione di emergenza', ImpiantiTecniciPage(tabella: 'mt_illum', materia: 'illum')),
      (Icons.notifications_active_outlined, 'Rivelazione incendi (IRAI)', ImpiantiTecniciPage(tabella: 'mt_irai', materia: 'irai')),
      (Icons.electrical_services_outlined, 'Quadri elettrici', ImpiantiTecniciPage(tabella: 'mt_quadri', materia: 'quadri', nome: 'Quadri')),
      (Icons.thunderstorm_outlined, 'Scariche atmosferiche', ScaricheAtmosfericePage()),
      (Icons.battery_charging_full_outlined, 'UPS e gruppi elettrogeni', ImpiantiTecniciPage(tabella: 'mt_ups_ge', materia: 'ups_ge', nome: 'Macchine')),
    ]),
    (Icons.hvac_outlined, 'Impianti meccanici', [
      (Icons.health_and_safety_outlined, 'INAIL', ImpiantiTecniciPage(tabella: 'mt_inail_pratiche', materia: 'inail', nome: 'Pratiche CIVA')),
      (Icons.compress_outlined, 'PED', ImpiantiTecniciPage(tabella: 'mt_ped', materia: 'ped', nome: 'Attrezzature')),
      (Icons.precision_manufacturing_outlined, 'Apparecchi di sollevamento', ImpiantiTecniciPage(tabella: 'mt_sollevamento', materia: 'sollevamento', nome: 'Apparecchi')),
      (Icons.local_fire_department_outlined, 'CRITER', CriterPage()),
      (Icons.ac_unit_outlined, 'F-gas', ImpiantiTecniciPage(tabella: 'mt_fgas_apparecchiature', materia: 'fgas', nome: 'Apparecchiature', altre: [('Dichiarazioni annuali', 'mt_fgas_dichiarazioni')])),
      (Icons.air_outlined, 'UTA', ImpiantiTecniciPage(tabella: 'mt_uta', materia: 'uta', nome: 'UTA')),
    ]),
    (Icons.local_hospital_outlined, 'Sanità', [
      (Icons.medical_services_outlined, 'Locali medici', LocaliMediciPage()),
      (Icons.water_drop_outlined, 'Acque a uso umano', AcquaLegionellaPage()),
      (Icons.event_note_outlined, 'Registro eventi', RegistroEventiPage()),
      (Icons.local_hospital_outlined, 'Accreditamento', LavoriInCorsoPage(
        titolo: 'Accreditamento',
        dettaglio: 'Requisiti tecnici e documenti per l\'autorizzazione all\'esercizio e l\'accreditamento di ogni struttura.',
      )),
    ]),
    (Icons.contacts_outlined, 'Referenti', [
      (Icons.contacts_outlined, 'Referenti', ReferentiPage()),
    ]),
  ];

  @override
  State<ManutenzionePage> createState() => _ManutenzionePageState();
}

class _ManutenzionePageState extends State<ManutenzionePage> with TickerProviderStateMixin {
  final _navigatore = NavigatorePatrimonio();
  late final List<(IconData, String, List<VoceManutenzione>)> _gruppi = [
    for (final (icona, nome, voci) in ManutenzionePage.gruppi)
      if ([for (final v in voci) if (vedeScheda(context, 'manutenzione', v.$2)) v] case final viste when viste.isNotEmpty) (icona, nome, viste),
  ];
  int _chiesta(List<VoceManutenzione> voci) => VoceAttiva.primaScheda(context, [for (final v in voci) v.$2]);
  late final TabController _primo = TabController(
    length: _gruppi.length,
    vsync: this,
    animationDuration: Duration.zero,
    initialIndex: math.max(0, _gruppi.indexWhere((g) => _chiesta(g.$3) > 0 || (g.$3.isNotEmpty && g.$3.first.$2 == VoceAttiva.schedaDi(context)))),
  );
  late final List<TabController> _secondi = [
    for (final g in _gruppi) TabController(length: g.$3.length, vsync: this, animationDuration: Duration.zero, initialIndex: _chiesta(g.$3)),
  ];

  /// La sede (e il padiglione) che la pagina Fascicolo deve aprire.
  final _fascicolo = ValueNotifier<(int, int?)?>(null);

  @override
  void dispose() {
    _primo.dispose();
    for (final c in _secondi) {
      c.dispose();
    }
    _fascicolo.dispose();
    _navigatore.dispose();
    super.dispose();
  }

  void _apriFascicolo(int sede, {int? padiglione}) {
    for (final (g, gruppo) in _gruppi.indexed) {
      final v = gruppo.$3.indexWhere((v) => v.$2 == 'Fascicolo');
      if (v < 0) continue;
      _fascicolo.value = (sede, padiglione);
      _secondi[g].index = v;
      _primo.index = g;
    }
  }

  Widget _pagina(VoceManutenzione v) => PermessoScheda.di(
        context,
        'manutenzione',
        v.$2,
        child: v.$2 == 'Fascicolo' ? FascicoloPage(richiesta: _fascicolo) : v.$3,
      );

  Widget _gruppo(int g) {
    final voci = _gruppi[g].$3;
    if (voci.length == 1) return _pagina(voci.single);
    return Column(children: [
      BarraSchede(controller: _secondi[g], schede: [for (final v in voci) Scheda.testo(v.$2)]),
      Expanded(
        child: TabBarView(
          controller: _secondi[g],
          physics: const NeverScrollableScrollPhysics(),
          children: [for (final v in voci) _pagina(v)],
        ),
      ),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    final corpo = Column(
      children: [
        BarraSchede(controller: _primo, schede: [for (final g in _gruppi) Scheda(Icon(g.$1), g.$2)]),
        Expanded(
          child: TabBarView(
            controller: _primo,
            physics: const NeverScrollableScrollPhysics(),
            children: [for (var g = 0; g < _gruppi.length; g++) _gruppo(g)],
          ),
        ),
      ],
    );
    return ChangeNotifierProvider<NavigatorePatrimonio>.value(
      value: _navigatore,
      child: vedeScheda(context, 'manutenzione', 'Fascicolo') ? ApriFascicolo(apri: _apriFascicolo, child: corpo) : corpo,
    );
  }
}

/// Manutenzione → Padiglioni: a sinistra le sedi con almeno due padiglioni validi (filtro `piu_padiglioni`),
/// a destra i padiglioni della sede scelta con un clic (le righe nuove nascono già nella sede). «Vai al fascicolo», nella barra e nel
/// menu del tasto destro, apre quello della sede o del padiglione.
class PadiglioniSedi extends StatefulWidget {
  const PadiglioniSedi({super.key});

  @override
  State<PadiglioniSedi> createState() => _PadiglioniSediState();
}

class _PadiglioniSediState extends State<PadiglioniSedi> {
  int? _sede;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final apri = ApriFascicolo.di(context);
    Widget titolo(String t) => Padding(
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 4),
      child: Text(t, style: tema.textTheme.titleSmall),
    );
    final sedi = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        titolo('Sedi con più padiglioni'),
        Expanded(
          child: GrigliaPatrimonio(
            key: const ValueKey('sedi-piu-padiglioni'),
            tabella: 'sedi',
            filtri: const {'piu_padiglioni': '1'},
            onSelezione: (id) {
              if (id != null && id != _sede) setState(() => _sede = id);
            },
            nomeScheda: 'Vai al fascicolo',
            onApri: apri == null ? null : (id, _) => apri(id),
          ),
        ),
      ],
    );
    final padiglioni = Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        titolo(_sede == null ? 'Padiglioni' : 'Padiglioni della sede (ID $_sede)'),
        Expanded(
          child: _sede == null
              ? const Center(child: Text('Scegli una sede nella tabella a sinistra'))
              : GrigliaPatrimonio(
                  key: ValueKey('padiglioni-$_sede'),
                  tabella: 'padiglioni',
                  filtri: {'sede_id': '$_sede'},
                  valoriNuove: {'sede_id': '$_sede'},
                  nomeScheda: 'Vai al fascicolo',
                  onApri: apri == null ? null : (id, _) => apri(_sede!, padiglione: id),
                ),
        ),
      ],
    );
    // affiancate; sugli schermi stretti (telefono) una sopra l'altra
    return LayoutBuilder(
      builder: (context, vincoli) {
        if (vincoli.maxWidth < 900) {
          return Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Expanded(child: sedi),
              const Divider(height: 1),
              Expanded(child: padiglioni),
            ],
          );
        }
        return Row(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Expanded(flex: 2, child: sedi),
            const VerticalDivider(width: 1),
            Expanded(flex: 3, child: padiglioni),
          ],
        );
      },
    );
  }
}
