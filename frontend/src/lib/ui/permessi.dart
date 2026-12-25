import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:provider/provider.dart';

import '../stato/auth_state.dart';
import 'guida.dart';

/// AURA – permessi dei gruppi sulle schede delle voci del menu (Amministrazione → Organizzazione → Gruppi), per
/// le pagine: una scheda «Inattivo» non compare nella barra, una scheda «Mostra» è in sola
/// consultazione. Senza utente (test delle singole pagine, API precedente ad AURA) tutto si vede
/// e si usa.
///
/// «Mostra» (decisione dell'utente dell'1/12/2026, uguale in TUTTE le schede): si guardano le
/// voci e le schede, si usano filtri e ricerche, si cambia la visualizzazione (Elenco / Scheda
/// singola, ordinamento, colonne, espandi/comprimi, livelli e viste della mappa, 2D/3D), si
/// aprono schede e dettagli, si usa la «Guida»; NON si modifica né si esporta niente (salva,
/// aggiungi, elimina, chiudi/riapri, importa, carica, scarica/esporta, crea atto, genera, avvia
/// scaricamenti e importazioni, aggiorna ora, controlla ora, prova, configura...). Quei pulsanti
/// restano visibili ma disattivati, con il suggerimento [suggerimentoSoloConsultazione].
///
/// Il meccanismo:
/// - [PermessoScheda]: messo dalla navigazione intorno al contenuto di ogni scheda (e delle voci
///   senza schede, in home_shell.dart) con il permesso del gruppo dell'utente su quella scheda;
/// - [soloConsultazione]: la scheda corrente è in sola consultazione? Vale anche nelle finestre
///   e nelle pagine di dettaglio aperte dalla scheda, che stanno fuori dal suo albero: per loro
///   conta l'ultima scheda in cui si è fatto clic ([PermessoScheda] lo registra);
/// - [AzioneModifica]: avvolge un pulsante (o un altro controllo) di modifica o di
///   esportazione; in sola consultazione resta visibile ma disattivato, con il suggerimento.
///   Per le voci dei menu a comparsa e i campi con `enabled` c'è [consentito].
///
/// L'API rifiuta comunque le modifiche e le esportazioni a chi ha solo «Mostra» (403).

/// Suggerimento dei pulsanti disattivati dal permesso «Mostra» (lo stesso testo dell'errore
/// dell'API).
const suggerimentoSoloConsultazione = 'Solo consultazione: permesso Mostra';

/// L'utente collegato, se c'è.
Utente? utenteDi(BuildContext context) {
  try {
    return Provider.of<AuthState>(context, listen: false).utente;
  } on ProviderNotFoundException {
    return null;
  }
}

/// La scheda [etichetta] della voce [principale] compare per l'utente collegato.
bool vedeScheda(BuildContext context, String principale, String etichetta) =>
    utenteDi(context)?.vedeScheda(principale, etichetta) ?? true;

/// La scheda [etichetta] della voce [principale] è in sola lettura per l'utente collegato.
bool solaLetturaScheda(BuildContext context, String principale, String etichetta) =>
    utenteDi(context)?.solaLetturaScheda(principale, etichetta) ?? false;

/// La voce [chiave] (senza schede, es. 'manutenzione') è in sola lettura per l'utente collegato.
bool solaLetturaVoce(BuildContext context, String chiave) => utenteDi(context)?.permessoVoce(chiave) == 'mostra';

/// Le schede di una pagina che l'utente vede: [elenco] filtrato con l'etichetta di ognuna.
List<T> schedeVisibili<T>(BuildContext context, String principale, List<T> elenco, String Function(T) etichetta) =>
    [for (final s in elenco) if (vedeScheda(context, principale, etichetta(s))) s];

/// La scheda corrente è in sola consultazione (permesso «Mostra» del gruppo): niente modifiche
/// né esportazioni. Dentro una [PermessoScheda] vale il suo permesso; fuori (finestre, pagine di
/// dettaglio aperte dalla scheda) quello dell'ultima scheda in cui si è fatto clic. Si legge
/// anche fuori da build (es. costruendo le colonne di una griglia).
bool soloConsultazione(BuildContext context) =>
    context.getInheritedWidgetOfExactType<_PermessoEreditato>()?.soloConsultazione ?? PermessoScheda._ultimo;

/// La chiave della voce del menu o della scheda corrente (es. 'contratti.operatori'), con la stessa regola di
/// [soloConsultazione]; null se non si sa (test delle singole pagine, finestre del menu dell'utente).
String? voceCorrente(BuildContext context) =>
    context.getInheritedWidgetOfExactType<_PermessoEreditato>()?.voce ?? PermessoScheda._ultimaVoce ?? VoceAttiva.di(context);

/// [azione] se la scheda corrente permette le modifiche, altrimenti null (controllo
/// disattivato): per `onPressed`, `onTap`, `onChanged`... Il suggerimento lo aggiunge
/// [AzioneModifica].
T? consentito<T extends Object>(BuildContext context, T? azione) => soloConsultazione(context) ? null : azione;

/// Il permesso del gruppo sul contenuto sotto ([child] = una scheda o una voce senza schede):
/// [soloConsultazione] true per «Mostra». Lo mette la navigazione (le pagine con la barra delle
/// schede, home_shell.dart); [soloConsultazione] lo legge. Un clic dentro [child] lo fa valere
/// anche per le finestre e le pagine aperte da lì.
class PermessoScheda extends StatefulWidget {
  const PermessoScheda({super.key, required this.soloConsultazione, this.voce, required this.child});

  /// Il permesso dell'utente collegato sulla scheda [etichetta] della voce [principale].
  PermessoScheda.di(BuildContext context, String principale, String etichetta, {super.key, required this.child})
      : soloConsultazione = solaLetturaScheda(context, principale, etichetta),
        voce = chiaveScheda(principale, etichetta);

  /// Il permesso dell'utente collegato sulla voce senza schede [chiave] (es. 'energia').
  PermessoScheda.voce(BuildContext context, String chiave, {super.key, required this.child})
      : soloConsultazione = solaLetturaVoce(context, chiave),
        voce = chiave;

  final bool soloConsultazione;

  /// Chiave della voce (vocabolario di voci_menu.dart); null: quella che sta fuori.
  final String? voce;
  final Widget child;

  /// Il permesso dell'ultima scheda in cui si è fatto clic (per le finestre e le pagine aperte
  /// da lì) e chi l'ha registrato.
  static bool _ultimo = false;
  static String? _ultimaVoce;
  static _PermessoSchedaState? _da;
  static PointerDownEvent? _evento;

  /// Torna allo stato iniziale (si usa tutto): cambiando voce del menu e nei test.
  static void azzera() {
    _ultimo = false;
    _ultimaVoce = null;
    _da = null;
    _evento = null;
  }

  @override
  State<PermessoScheda> createState() => _PermessoSchedaState();
}

class _PermessoSchedaState extends State<PermessoScheda> {
  @override
  void dispose() {
    if (PermessoScheda._da == this) PermessoScheda.azzera();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final voce =
        widget.voce ?? context.getInheritedWidgetOfExactType<_PermessoEreditato>()?.voce ?? VoceAttiva.di(context);
    return Listener(
        behavior: HitTestBehavior.translucent,
        // il clic arriva prima alla scheda più interna: le esterne non la sovrascrivono
        onPointerDown: (e) {
          if (identical(PermessoScheda._evento, e)) return;
          PermessoScheda._evento = e;
          PermessoScheda._ultimo = widget.soloConsultazione;
          PermessoScheda._ultimaVoce = voce;
          PermessoScheda._da = this;
        },
        child: _PermessoEreditato(soloConsultazione: widget.soloConsultazione, voce: voce, child: widget.child),
      );
  }
}

class _PermessoEreditato extends InheritedWidget {
  const _PermessoEreditato({required this.soloConsultazione, this.voce, required super.child});

  final bool soloConsultazione;
  final String? voce;

  @override
  bool updateShouldNotify(_PermessoEreditato oldWidget) => soloConsultazione != oldWidget.soloConsultazione || voce != oldWidget.voce;
}

/// Un pulsante (o un altro controllo: menu, interruttore, riga cliccabile) che modifica o
/// esporta. Se la scheda corrente è in sola consultazione ([soloConsultazione], permesso
/// «Mostra») resta visibile ma disattivato: aspetto attenuato, niente clic né fuoco da
/// tastiera, suggerimento [suggerimentoSoloConsultazione] al passaggio del mouse; in modalità
/// guida apre comunque la sua guida. Altrimenti è [child] così com'è.
///
/// ```dart
/// AzioneModifica(child: FilledButton.icon(onPressed: _salva, icon: ..., label: const Text('Salva')))
/// ```
/// [consultazione]: sola consultazione decisa da chi chiama (es. le schede di Contratti che la
/// ricevono come parametro); null = quella della scheda corrente.
class AzioneModifica extends StatelessWidget {
  const AzioneModifica({super.key, required this.child, this.consultazione});

  final Widget child;

  /// Sola consultazione decisa da chi chiama (null: quella della scheda corrente).
  final bool? consultazione;

  @override
  Widget build(BuildContext context) {
    if (!(consultazione ?? soloConsultazione(context))) return child;
    return Tooltip(
      message: suggerimentoSoloConsultazione,
      waitDuration: ritardoSuggerimento,
      child: MouseRegion(
        cursor: SystemMouseCursors.forbidden,
        child: Semantics(
          enabled: false,
          child: _Disattivato(
            child: ExcludeFocus(child: Opacity(opacity: 0.38, child: child)),
          ),
        ),
      ),
    );
  }
}

/// Prende i clic al posto del figlio (che non li riceve); durante la ricerca della modalità guida
/// lascia passare, così il controllo mostra la sua guida.
class _Disattivato extends SingleChildRenderObjectWidget {
  const _Disattivato({super.child});

  @override
  RenderObject createRenderObject(BuildContext context) => _RenderDisattivato();
}

class _RenderDisattivato extends RenderProxyBox {
  @override
  bool hitTest(BoxHitTestResult result, {required Offset position}) {
    if (ModalitaGuida.inRicerca) return super.hitTest(result, position: position);
    if (!size.contains(position)) return false;
    result.add(BoxHitTestEntry(this, position));
    return true;
  }
}

/// La voce del menu principale aperta (chiave di vociMenu, es. 'patrimonio'): la mette
/// home_shell.dart intorno alla pagina. [BarraSchede] la legge per colorare le schede della sua
/// barra di primo livello secondo permesso e configurazione (colori_voci.dart).
class VoceAttiva extends InheritedWidget {
  const VoceAttiva({super.key, required this.chiave, this.scheda, required super.child});

  final String chiave;

  /// Scheda da aprire per prima (es. da un dato letto dalla Chat AI); null: la prima.
  final String? scheda;

  static String? schedaDi(BuildContext context) => context.getInheritedWidgetOfExactType<VoceAttiva>()?.scheda;

  /// L'indice in [etichette] della scheda chiesta, 0 se non è stata chiesta o non c'è.
  static int primaScheda(BuildContext context, List<String> etichette) {
    final chiesta = schedaDi(context);
    final i = chiesta == null ? -1 : etichette.indexOf(chiesta);
    return i < 0 ? 0 : i;
  }

  /// La voce aperta; null fuori da home_shell (test delle singole pagine).
  static String? di(BuildContext context) => context.getInheritedWidgetOfExactType<VoceAttiva>()?.chiave;

  @override
  bool updateShouldNotify(VoceAttiva oldWidget) => chiave != oldWidget.chiave;
}

/// [context] sta dentro il contenuto di una scheda ([PermessoScheda]): una barra qui è annidata,
/// non è quella di primo livello della voce.
bool dentroScheda(BuildContext context) => context.getInheritedWidgetOfExactType<_PermessoEreditato>() != null;
