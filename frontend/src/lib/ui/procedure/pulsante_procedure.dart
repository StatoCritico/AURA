import 'package:flutter/material.dart';

import '../comuni.dart';
import '../riquadro.dart';
import 'stato_procedure.dart';

/// Pulsante «Procedure», in tutte le voci, fra il «Guida» e la Chat AI: stesso stile e stesse regole di quello della Chat AI
/// (icona sopra, scritta sotto; con poco spazio solo l'icona o nella barra con il nome della voce). Il puntino dice che una
/// procedura aspetta una risposta mentre il riquadro è chiuso.
class PulsanteProcedure extends StatefulWidget {
  const PulsanteProcedure({super.key, required this.stato, this.soloIcona = false, this.senzaIcona = false, this.nellaBarra = true, this.alto = false});

  final StatoProcedure stato;
  final bool soloIcona;

  /// Barre di soli testi: solo la scritta.
  final bool senzaIcona;

  /// Alto come le schede con icona e nome, anche con la sola icona.
  final bool alto;

  /// Sta in una barra delle schede ([BarraSchede]), non in quella con il nome della voce.
  final bool nellaBarra;

  static const testo = 'Procedure';
  static const icona = Icons.playlist_play;
  static const suggerimento = 'Procedure: le attività di questa pagina guidate passo per passo';

  static const guida = Guida(testo, [
    'Apre un riquadro sul lato destro con le attività che AURA sa fare in questa pagina: inserire, importare, controllare, preparare un documento. '
        'Scegli una procedura e fai clic su «Avvia».',
    'La procedura fa da sola quello che può, apre le pagine che servono e si ferma quando le occorre un dato, una scelta o un file. '
        'Prima di eliminare, inviare o pubblicare chiede sempre conferma. Firme, approvazioni e password restano a te: ti porta nella pagina e ti dice che cosa fare.',
    'Ogni operazione usa i tuoi permessi, come se la facessi a mano. Se chiudi il riquadro o il browser la riprendi da dove era, in «In sospeso».',
    'Per scrivere le tue procedure: Strumenti → Macro.',
  ]);

  static double larghezza(BuildContext context) => larghezzeSchede(context, const [Scheda.testo(testo)]).first + 32;

  @override
  State<PulsanteProcedure> createState() => _PulsanteProcedureState();
}

class _PulsanteProcedureState extends State<PulsanteProcedure> {
  StatoRiquadro get _s => widget.stato;

  @override
  void initState() {
    super.initState();
    if (widget.nellaBarra) _s.registra(this);
  }

  @override
  void dispose() {
    if (widget.nellaBarra) _s.togli(this);
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!mounted) return;
      final box = context.findRenderObject();
      if (box is RenderBox && box.hasSize) _s.misura(box);
    });
    final tema = Theme.of(context);
    final stile = tema.tabBarTheme.labelStyle ?? tema.textTheme.titleSmall ?? const TextStyle(fontSize: 14);
    return ListenableBuilder(
      listenable: _s,
      builder: (context, _) {
        final aperta = _s.aperta;
        final colore = aperta ? tema.colorScheme.primary : (tema.tabBarTheme.unselectedLabelColor ?? tema.colorScheme.onSurfaceVariant);
        final conScritta = !widget.soloIcona || widget.senzaIcona;
        final aspetta = !aperta && widget.stato.occupata;
        return MarcaGuida(
          guida: () => PulsanteProcedure.guida,
          child: Tooltip(
            message: aspetta ? 'Procedure: una procedura è in corso' : PulsanteProcedure.suggerimento,
            waitDuration: ritardoSuggerimento,
            child: Semantics(
              button: true,
              toggled: aperta,
              label: aspetta ? '${PulsanteProcedure.testo}, una procedura è in corso' : PulsanteProcedure.testo,
              excludeSemantics: true,
              child: InkWell(
                onTap: _s.apriOChiudi,
                child: Container(
                  height: !widget.nellaBarra ? 44 : (widget.alto || (conScritta && !widget.senzaIcona) ? 72 : 46),
                  color: aperta ? tema.colorScheme.primary.withValues(alpha: 0.08) : null,
                  padding: const EdgeInsets.symmetric(horizontal: 16),
                  child: Column(mainAxisAlignment: MainAxisAlignment.center, children: [
                    if (!widget.senzaIcona)
                      Badge(isLabelVisible: aspetta, smallSize: 8, child: Icon(PulsanteProcedure.icona, color: colore, size: 24)),
                    if (conScritta) ...[
                      if (!widget.senzaIcona) SizedBox(height: tema.useMaterial3 ? 2 : 10),
                      Text(PulsanteProcedure.testo, style: stile.copyWith(color: colore)),
                    ],
                  ]),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}
