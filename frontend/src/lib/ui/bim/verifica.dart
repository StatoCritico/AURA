import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import 'sedi.dart';
import 'stato_bim.dart';
import 'verifiche_riquadro.dart';
import 'visualizzatore.dart';
import 'vista_bim.dart';

/// BIM → Verifica progetto: il modello con il riquadro delle verifiche accanto (sotto, sugli schermi stretti). Gli IDS
/// li esegue e li salva il visualizzatore: qui compaiono nell'elenco come le altre verifiche.
class VerificaBim extends StatefulWidget {
  const VerificaBim({super.key, this.controllo, this.verifica, this.indietro});

  /// Aperta da una matrice: solo gli esiti di questa verifica, e [indietro] torna alla matrice.
  final String? verifica;
  final VoidCallback? indietro;

  final ControlloVistaBim? controllo;

  static const larghezzaRiquadro = 400.0;
  static const affiancati = 900.0;

  @override
  State<VerificaBim> createState() => _VerificaBimState();
}

class _VerificaBimState extends State<VerificaBim> {
  late final ControlloVistaBim _controllo = widget.controllo ?? ControlloVistaBim();
  final _riquadro = GlobalKey<RiquadroVerificheState>();

  /// Sugli schermi stretti, quanto spazio va alle verifiche: 0 poco (il modello è grande), 1 metà, 2 quasi tutto.
  int _quota = 1;

  void _messaggio(Map<String, Object?> m) {
    // gli esiti li salva il visualizzatore («Salva gli esiti»): l'elenco si rilegge finché non compaiono
    if (m['tipo'] == 'ids' || m['tipo'] == 'verifica_avviata') _riquadro.currentState?.aspettaNuova();
    // interferenze avviate dal pannello «Verifica» del modello: gli esiti si aprono anche qui
    if (m['tipo'] == 'verifica') _riquadro.currentState?.segui('${m['id']}');
  }

  @override
  Widget build(BuildContext context) {
    final stato = context.watch<StatoBim>();
    if (stato.sede == null) return const ServeLaSede(perche: 'Le verifiche si fanno sui modelli di una sede.');
    final riquadro = RiquadroVerifiche(
      key: _riquadro,
      controllo: _controllo,
      verifica: widget.verifica,
      indietro: widget.indietro,
      suMostra: () {
        if (_quota == 2) setState(() => _quota = 1); // l'elemento evidenziato si deve vedere
      },
    );
    return Column(children: [
      BarraModelli(controllo: _controllo),
      Expanded(
        child: LayoutBuilder(builder: (context, spazio) {
          // il quadro resta sempre nella pagina (anche piccolo): toglierlo ricaricherebbe i modelli
          final largo = spazio.maxWidth >= VerificaBim.affiancati;
          // stretto: il modello senza il suo pannello, che lo coprirebbe; gli IDS si aprono da «Verifica» nel modello
          final quadro = QuadroBim(modo: largo ? 'verifica' : 'visualizzatore', controllo: _controllo, suMessaggio: _messaggio);
          if (largo) {
            return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              Expanded(child: quadro),
              const VerticalDivider(width: 1),
              SizedBox(width: VerificaBim.larghezzaRiquadro, child: riquadro),
            ]);
          }
          return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
            Expanded(flex: const [8, 5, 1][_quota], child: quadro),
            Material(
              color: Theme.of(context).colorScheme.surfaceContainerHigh,
              child: Row(children: [
                const SizedBox(width: 16),
                Expanded(child: Text('Verifiche', style: Theme.of(context).textTheme.titleSmall)),
                IconButton(
                  key: const ValueKey('verifiche-giu'),
                  tooltip: 'Più spazio al modello (IDS: «Verifica» nella sua barra)',
                  icon: const Icon(Icons.keyboard_arrow_down),
                  onPressed: _quota == 0 ? null : () => setState(() => _quota--),
                ),
                IconButton(
                  key: const ValueKey('verifiche-su'),
                  tooltip: 'Più spazio alle verifiche',
                  icon: const Icon(Icons.keyboard_arrow_up),
                  onPressed: _quota == 2 ? null : () => setState(() => _quota++),
                ),
              ]),
            ),
            Expanded(flex: const [1, 6, 9][_quota], child: riquadro),
          ]);
        }),
      ),
    ]);
  }
}
