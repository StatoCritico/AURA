import 'package:flutter/material.dart';

import '../comuni.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import 'albero_adeguamento.dart';

/// Scheda «Adeguamento»: Albero, Piano delle strutture, Lotti e padiglioni, Interventi e costi, Incarichi.
/// Una richiesta del [NavigatorePatrimonio] per una delle sue tabelle apre la sottoscheda giusta.
class AdeguamentoAntincendio extends StatefulWidget {
  const AdeguamentoAntincendio({super.key});

  /// Tabelle delle sottoschede dopo l'Albero, nell'ordine.
  static const tabelle = ['pi_strutture', 'pi_lotti', 'pi_interventi', 'pi_incarichi'];

  @override
  State<AdeguamentoAntincendio> createState() => _AdeguamentoAntincendioState();
}

class _AdeguamentoAntincendioState extends State<AdeguamentoAntincendio> with SingleTickerProviderStateMixin {
  static const _schede = [
    Scheda.testo('Albero', suggerimento: 'Ambiti, sedi e attività con il loro stato'),
    Scheda.testo('Piano delle strutture', suggerimento: 'Stato, percorso e step di ogni struttura del documento'),
    Scheda.testo('Lotti e padiglioni', suggerimento: 'Superfici adeguate e da adeguare'),
    Scheda.testo('Interventi e costi', suggerimento: 'Lavori di adeguamento, importi e step a cui servono'),
    Scheda.testo('Incarichi', suggerimento: 'Professionisti antincendio incaricati'),
  ];
  static const _struttura = FiltroSuperiore('struttura_id', 'pi_strutture', 'Struttura');

  late final TabController _sotto;
  late final NavigatorePatrimonio _nav;

  @override
  void initState() {
    super.initState();
    _nav = navigatoreDi(context);
    _sotto = TabController(
      length: _schede.length,
      vsync: this,
      animationDuration: Duration.zero,
      initialIndex: _richiesta ?? 0,
    );
    _nav.addListener(_ascolta);
  }

  @override
  void dispose() {
    _nav.removeListener(_ascolta);
    _sotto.dispose();
    super.dispose();
  }

  /// Sottoscheda della richiesta in corso (la consuma la sua [PaginaTabella]).
  int? get _richiesta {
    final i = AdeguamentoAntincendio.tabelle.indexOf(_nav.richiesta?.pagina ?? '');
    return i < 0 ? null : i + 1;
  }

  void _ascolta() {
    final i = _richiesta;
    if (i != null && i != _sotto.index) _sotto.animateTo(i);
  }

  Widget _tabella(String tabella, List<FiltroSuperiore> filtri) =>
      PaginaTabella(tabella: tabella, schede: _schede, controllerSchede: _sotto, filtriSuperiori: filtri);

  @override
  Widget build(BuildContext context) =>
      TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
        Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          BarraSecondaria(schede: _schede, controller: _sotto),
          const Expanded(child: AlberoAdeguamento()),
        ]),
        _tabella('pi_strutture', const [FiltroSuperiore('sede_id', 'sedi', 'Sede')]),
        _tabella('pi_lotti', const [_struttura]),
        _tabella('pi_interventi', const [_struttura, FiltroSuperiore('finanziamento_id', 'pi_finanziamenti', 'Finanziamento')]),
        _tabella('pi_incarichi', const [_struttura]),
      ]);
}
