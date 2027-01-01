import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';
import 'package:provider/provider.dart';
import 'package:url_launcher/url_launcher.dart';

import '../api/api_client.dart';
import '../config.dart';
import '../stato/auth_state.dart';
import '../stato/configurazione_voci.dart';
import '../stato/percorso.dart';
import 'chat_ai.dart' show ChatAi, PulsanteChatAi, StatoChatAi;
import 'colori_voci.dart';
import 'crediti.dart';
import 'guida.dart';
import 'pagina_aperta.dart' show SegnaSchede;
import 'permessi.dart';
import 'procedure/pulsante_procedure.dart' show PulsanteProcedure;
import 'procedure/stato_procedure.dart' show Procedure, StatoProcedure;

export 'guida.dart'
    show Guida, MarcaGuida, ModalitaGuida, TestoGuida, apriGuida, guidaDi, guidaVoce, ritardoSuggerimento, suggerimentoDi;
export 'pagina_aperta.dart' show SegnaSchede;

ApiClient apiDi(BuildContext context) => context.read<ApiClient>();

/// Il salvataggio fatto da una finestra si ferma senza errore (es. l'utente non conferma): la
/// finestra resta aperta così com'è.
class Annullato implements Exception {
  const Annullato();
}

/// Il salvataggio fatto da una finestra ([salva] null: niente da salvare): [stato] riceve
/// l'errore da mostrare nella finestra e se il salvataggio è in corso (pulsanti disattivati).
/// true se è riuscito e la finestra è ancora aperta, cioè si può chiudere; altrimenti resta
/// aperta con i dati inseriti.
Future<bool> salvaDallaFinestra(
    BuildContext c, Future<void> Function()? salva, void Function(String? errore, bool inCorso) stato) async {
  if (salva == null) return true;
  stato(null, true);
  try {
    await salva();
  } on Annullato {
    if (c.mounted) stato(null, false);
    return false;
  } catch (e) {
    if (c.mounted) stato('$e', false);
    return false;
  }
  return c.mounted;
}

/// Libera i campi di testo quando il widget sparisce: si mette intorno al contenuto di una
/// finestra, perché l'animazione di chiusura li usa ancora dopo che la finestra ha risposto.
class LiberaAllaFine extends StatefulWidget {
  const LiberaAllaFine(this.controllori, {super.key, required this.child});

  final List<TextEditingController> controllori;
  final Widget child;

  @override
  State<LiberaAllaFine> createState() => _LiberaAllaFineState();
}

class _LiberaAllaFineState extends State<LiberaAllaFine> {
  @override
  void dispose() {
    for (final c in widget.controllori) {
      c.dispose();
    }
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

void mostraErrore(BuildContext context, Object errore) => _avvisa(context, errore.toString(), errore: true);

void mostraMessaggio(BuildContext context, String testo) => _avvisa(context, testo);

/// Il messaggio in basso. Da una finestra aperta non si usa lo SnackBar della pagina: resterebbe sotto il velo scuro, illeggibile.
void _avvisa(BuildContext context, String testo, {bool errore = false}) {
  if (!context.mounted) return;
  final sfondo = errore ? Theme.of(context).colorScheme.error : null;
  final sopra = ModalRoute.of(context) is PopupRoute ? Overlay.maybeOf(context, rootOverlay: true) : null;
  _togliAvviso?.call();
  if (sopra == null) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(testo), backgroundColor: sfondo, behavior: SnackBarBehavior.floating));
    return;
  }
  late final OverlayEntry voce;
  void togli() {
    if (_togliAvviso != togli) return;
    _togliAvviso = null;
    voce.remove();
  }

  voce = OverlayEntry(builder: (_) => _AvvisoSopra(testo: testo, sfondo: sfondo, errore: errore, onFine: togli));
  _togliAvviso = togli;
  sopra.insert(voce);
}

VoidCallback? _togliAvviso;

class _AvvisoSopra extends StatefulWidget {
  const _AvvisoSopra({required this.testo, required this.sfondo, required this.errore, required this.onFine});

  final String testo;
  final Color? sfondo;
  final bool errore;
  final VoidCallback onFine;

  @override
  State<_AvvisoSopra> createState() => _AvvisoSopraState();
}

class _AvvisoSopraState extends State<_AvvisoSopra> {
  late final Timer _fine;

  @override
  void initState() {
    super.initState();
    // un errore si deve poter leggere: resta un po' di più
    _fine = Timer(Duration(seconds: widget.errore ? 8 : 4), widget.onFine);
  }

  @override
  void dispose() {
    _fine.cancel();
    if (_togliAvviso == widget.onFine) _togliAvviso = null;
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colori = Theme.of(context).colorScheme;
    final testo = widget.errore ? colori.onError : colori.onInverseSurface;
    return Positioned(
      left: 16,
      right: 16,
      bottom: 16 + MediaQuery.viewInsetsOf(context).bottom,
      child: Semantics(
        liveRegion: true,
        child: Material(
          color: widget.sfondo ?? colori.inverseSurface,
          elevation: 6,
          borderRadius: BorderRadius.circular(4),
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 4, 4),
            child: Row(children: [
              Expanded(child: Text(widget.testo, style: Theme.of(context).textTheme.bodyMedium?.copyWith(color: testo))),
              IconButton(icon: Icon(Icons.close, color: testo), tooltip: 'Chiudi il messaggio', onPressed: widget.onFine),
            ]),
          ),
        ),
      ),
    );
  }
}

/// "2026-10-12" o "2026-10-12T10:00:00" -> "12/10/2026"
String formatData(Object? valore) {
  if (valore == null) return '—';
  final testo = valore.toString();
  if (testo.length < 10) return testo;
  final p = testo.substring(0, 10).split('-');
  return p.length == 3 ? '${p[2]}/${p[1]}/${p[0]}' : testo;
}

String isoData(DateTime d) =>
    '${d.year.toString().padLeft(4, '0')}-${d.month.toString().padLeft(2, '0')}-${d.day.toString().padLeft(2, '0')}';

DateTime? daIso(String? valore) => valore == null ? null : DateTime.tryParse(valore);

Future<DateTime?> scegliData(BuildContext context, DateTime? iniziale) => showDatePicker(
      context: context,
      initialDate: iniziale ?? DateTime.now(),
      firstDate: DateTime(1990),
      lastDate: DateTime(2100),
      locale: const Locale('it'),
    );

const _coloriEsito = {
  'CONFORME': Colors.green,
  'VIGENTE': Colors.green,
  'NON_CONFORME': Colors.red,
  'NON_TROVATO': Colors.red,
  'ABROGATO': Colors.red,
  'PARTIZIONE_INESISTENTE': Colors.red,
  'ERRORE': Colors.red,
  'ERRORE_VERIFICA': Colors.orange,
  'DUBBIO': Colors.orange,
  'ATTO_SENZA_ARTICOLO': Colors.orange,
  'NON_APPLICABILE': Colors.grey,
  'NON_VALUTATO': Colors.grey,
};

const _etichetteEsito = {
  'CONFORME': 'Conforme',
  'NON_CONFORME': 'Non conforme',
  'NON_APPLICABILE': 'Non applicabile',
  'NON_VALUTATO': 'Non valutato',
  'DUBBIO': 'Dubbio',
  'VIGENTE': 'Vigente',
  'NON_TROVATO': 'Non trovato',
  'ABROGATO': 'Abrogata',
  'PARTIZIONE_INESISTENTE': 'Comma/lettera inesistente',
  'ATTO_SENZA_ARTICOLO': 'Senza articolo',
  'ERRORE_VERIFICA': 'Non verificabile',
  'ERRORE': 'Errore',
};

String etichettaEsito(String? esito) => _etichetteEsito[esito] ?? (esito ?? '—');

class EsitoChip extends StatelessWidget {
  const EsitoChip(this.esito, {super.key});

  final String? esito;

  @override
  Widget build(BuildContext context) {
    final colore = _coloriEsito[esito] ?? Colors.blueGrey;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
      decoration: BoxDecoration(
        color: colore.withValues(alpha: 0.12),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(color: colore.withValues(alpha: 0.6)),
      ),
      child: Text(etichettaEsito(esito),
          style: TextStyle(color: colore, fontSize: 12, fontWeight: FontWeight.w600)),
    );
  }
}

class Sezione extends StatelessWidget {
  const Sezione({super.key, required this.titolo, required this.child, this.azioni});

  final String titolo;
  final Widget child;
  final List<Widget>? azioni;

  @override
  Widget build(BuildContext context) {
    final intestazione = Semantics(
      header: true,
      headingLevel: 2,
      child: Text(titolo, style: Theme.of(context).textTheme.titleMedium),
    );
    return Card(
      margin: const EdgeInsets.only(bottom: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: LayoutBuilder(
          builder: (context, vincoli) => Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              // spazio stretto: le azioni vanno sotto il titolo, che resta a tutta larghezza
              if (azioni == null || azioni!.isEmpty)
                intestazione
              else if (spazioStretto(context, vincoli.maxWidth)) ...[
                intestazione,
                Wrap(spacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: azioni!),
              ] else
                Row(children: [Expanded(child: intestazione), ...azioni!]),
              const SizedBox(height: 8),
              child,
            ],
          ),
        ),
      ),
    );
  }
}

/// Spazio stretto (telefono, zoom, testo ingrandito): le azioni e gli stati che stanno a
/// destra di un testo vanno sotto, perché il testo non resti chiuso in una colonna sottile
/// (WCAG 1.4.10).
bool spazioStretto(BuildContext context, double larghezza) =>
    larghezza < 560 * MediaQuery.textScalerOf(context).scale(1);

/// Schermo piccolo o basso: i menu e le schede mostrano solo le icone.
bool schermoPiccolo(BuildContext context) {
  final misura = MediaQuery.sizeOf(context);
  return misura.width < 700 || misura.height < 600;
}

/// Copia negli appunti l'indirizzo della pagina a video o, con [id], della scheda di una sua riga.
Future<void> copiaCollegamento(BuildContext context, {int? id}) async {
  final indirizzo = PercorsoAura.istanza.indirizzo(id: id);
  try {
    await Clipboard.setData(ClipboardData(text: indirizzo));
    if (context.mounted) mostraMessaggio(context, 'Collegamento copiato: $indirizzo');
  } catch (_) {
    if (context.mounted) mostraMessaggio(context, indirizzo); // appunti negati dal browser: si copia da qui
  }
}

/// Una scheda di [BarraSchede]: icona e testo, o solo testo ([Scheda.testo]). [suggerimento]:
/// testo che compare dopo 0,2 s di attesa del puntatore (predefinito da [suggerimentoDi]).
class Scheda extends StatelessWidget {
  const Scheda(Widget this.icona, this.testo, {super.key, this.suggerimento});
  const Scheda.testo(this.testo, {super.key, this.suggerimento}) : icona = null;

  final Widget? icona;
  final String testo;
  final String? suggerimento;

  String get testoSuggerimento => suggerimento ?? suggerimentoDi(testo);

  @override
  Widget build(BuildContext context) => icona == null ? Tab(text: testo) : Tab(icon: icona, text: testo);
}

/// Come si mostra [BarraSchede] nello spazio che ha.
enum ModoSchede { intera, icone, selettore }

/// Larghezze dei testi delle [schede] con lo stile delle Tab.
List<double> larghezzeSchede(BuildContext context, List<Scheda> schede) {
  final tema = Theme.of(context);
  final stile = tema.tabBarTheme.labelStyle ?? tema.textTheme.titleSmall ?? const TextStyle(fontSize: 14);
  final scala = MediaQuery.textScalerOf(context);
  return [
    for (final s in schede)
      (TextPainter(
        text: TextSpan(text: s.testo, style: stile),
        textDirection: TextDirection.ltr,
        textScaler: scala,
      )..layout()).width,
  ];
}

/// Barra delle schede di una pagina, al posto di [TabBar]: le schede si vedono tutte o non si
/// vedono. Con icona e nome se ci stanno, altrimenti con le sole icone (il nome al passaggio
/// del mouse), altrimenti un selettore con la scheda aperta che apre l'elenco di tutte le
/// schede: una barra che scorre ne nasconderebbe alcune senza dirlo. Usa [controller] o il
/// [DefaultTabController] della pagina; [onTap] come in [TabBar]; [scorrevole] false: schede
/// di larghezza uguale (come `TabBar(isScrollable: false)`).
///
/// AURA: ogni voce mostra il suo suggerimento dopo 0,2 s ([ritardoSuggerimento]). La barra di
/// primo livello della pagina (non dentro un [TabBarView]; [aiuto] lo forza) ha subito a destra
/// dell'ultima voce il pulsante «Guida», con icona e scritta come le voci: avvia la
/// [ModalitaGuida], in cui un clic su una voce (di qualsiasi barra) o su un controllo apre la
/// sua guida; la guida della sezione è [guida], altrimenti [guidaDi] sulle voci. Le barre
/// annidate non hanno il pulsante: uno solo per pagina.
///
/// Chat AI (25/12/2026): nella barra di primo livello della voce, all'estrema destra oltre il «Guida», c'è il
/// pulsante con il walkie-talkie ([PulsanteChatAi]), se home_shell.dart lo mette a disposizione ([ChatAi]).
class BarraSchede extends StatelessWidget {
  const BarraSchede({
    super.key,
    required this.schede,
    this.controller,
    this.onTap,
    this.scorrevole = true,
    this.guida,
    this.aiuto,
    this.azione,
  });

  final List<Scheda> schede;
  final TabController? controller;
  final ValueChanged<int>? onTap;
  final bool scorrevole;
  final Guida? guida;

  /// Un pulsante della pagina in fondo alla barra, prima della Chat AI (es. «Importa da Excel»). Si misura prima lui: le
  /// schede si adattano allo spazio che resta.
  final Widget? azione;

  /// Pulsante «Guida»: null = solo se la barra non è dentro un [TabBarView] (primo livello).
  final bool? aiuto;

  /// Le barre annidate (sottomenu) che non stanno in una riga vanno a capo, al massimo su tre righe (richiesta dell'utente del
  /// 25/12/2026: «su due righe, non in una casella a discesa»). Sul telefono resta l'elenco: le righe sarebbero troppe.
  static const righeMassime = 3;

  /// Le [testi] su più righe in [larghezza]: quante ne servono; null se non è il caso (spazio stretto o troppe righe).
  static int? righe(double larghezza, List<double> testi, {required bool conIcone}) {
    if (larghezza < 600) return null;
    var righe = 1;
    var usata = 0.0;
    for (final t in testi) {
      final voce = t + _SchedeSuRighe.margini + (conIcone ? _SchedeSuRighe.icona : 0);
      if (voce > larghezza) return null;
      if (usata > 0 && usata + voce > larghezza) {
        righe++;
        usata = 0;
      }
      usata += voce;
    }
    return righe <= righeMassime ? righe : null;
  }

  static const _margineScheda = 32.0; // labelPadding della TabBar: 16 per lato
  static const _icona = 24.0;

  /// Il modo per una barra larga [larghezza], con i testi larghi [testi] (con l'icona se
  /// [conIcone]).
  static ModoSchede modo(double larghezza, List<double> testi, {required bool conIcone, required bool scorrevole}) {
    final necessaria = larghezzaIntera(testi, conIcone: conIcone, scorrevole: scorrevole);
    if (necessaria <= larghezza) return ModoSchede.intera;
    // oltre 12 le sole icone non si distinguono: meglio l'elenco con i nomi (Manutenzione, 23/12/2026)
    if (conIcone && testi.length <= 12 && testi.length * (_icona + _margineScheda) <= larghezza) return ModoSchede.icone;
    return ModoSchede.selettore;
  }

  /// Larghezza delle schede con il nome.
  static double larghezzaIntera(List<double> testi, {required bool conIcone, required bool scorrevole}) {
    final schede = [for (final t in testi) (conIcone && t < _icona ? _icona : t) + _margineScheda];
    return scorrevole ? schede.fold(0.0, (a, b) => a + b) : schede.fold(0.0, (a, b) => a > b ? a : b) * schede.length;
  }

  /// Larghezza delle schede in [modo] (non per il selettore).
  static double larghezzaNelModo(
    ModoSchede modo,
    List<double> testi, {
    required bool conIcone,
    required bool scorrevole,
  }) => modo == ModoSchede.icone
      ? testi.length * (_icona + _margineScheda)
      // un poco di margine: le misure del testo e della Tab non coincidono al pixel
      : larghezzaIntera(testi, conIcone: conIcone, scorrevole: scorrevole) + testi.length * 2;

  Guida get _guida => guida ?? guidaDi([for (final s in schede) s.testo]);

  /// AURA (8/12/2026): la barra di primo livello di una voce del menu (dentro [VoceAttiva], non
  /// dentro una scheda) colora le schede secondo permesso e configurazione (colori_voci.dart):
  /// testo, icona e linea della scheda aperta in verde per «Mostra», in arancio se la funzione
  /// non è configurata; «Usa» resta com'è. Il «?» di ogni scheda inizia con il suo stato.
  ///
  /// La barra si registra ([BarraNelPercorso]): AURA sa quale pagina è aperta, sottoschede comprese (procedure guidate).
  @override
  Widget build(BuildContext context) {
    return BarraNelPercorso(
      nomi: [for (final s in schede) s.testo],
      controller: controller,
      onTap: onTap,
      child: Builder(builder: _colorata),
    );
  }

  Widget _colorata(BuildContext context) {
    final voce = VoceAttiva.di(context);
    if (voce == null || dentroScheda(context)) return _barra(context, null, const []);
    final chiavi = [for (final s in schede) chiaveScheda(voce, s.testo)];
    if (chiavi.every((c) => c == null)) return _barra(context, null, const []);
    return ListenableBuilder(
      listenable: ConfigurazioneVoci.istanza,
      builder: (context, _) => _barra(context, utenteDi(context), chiavi),
    );
  }

  /// La barra; [chiavi]: chiave di vociMenu di ogni scheda (null o vuota: senza colori).
  Widget _barra(BuildContext context, Utente? utente, List<String?> chiavi) {
    final colori = [
      for (final (i, _) in schede.indexed)
        i < chiavi.length && chiavi[i] != null ? colorePulsante(statoVoce(utente, chiavi[i]!)) : null,
    ];
    Guida guidaScheda(int i) {
      final g = guidaVoce(schede[i].testo, sezione: _guida);
      return i < chiavi.length && chiavi[i] != null ? conStato(g, utente, chiavi[i]!) : g;
    }

    final tema = Theme.of(context);
    final testi = larghezzeSchede(context, schede);
    final conIcone = schede.every((s) => s.icona != null);
    final conAiuto = aiuto ?? context.findAncestorWidgetOfExactType<TabBarView>() == null;
    // Chat AI: solo nella prima barra della voce, non nelle pagine aperte sopra (lì sta nella barra con il nome)
    final prima = conAiuto && VoceAttiva.di(context) != null && !dentroScheda(context) && (ModalRoute.of(context)?.isFirst ?? true);
    final chat = prima ? ChatAi.di(context) : null;
    // Procedure (26/12/2026): fra il «Guida» e la Chat AI, con le stesse regole
    final procedure = prima ? Procedure.di(context) : null;
    final riquadri = (chat == null ? 0 : 1) + (procedure == null ? 0 : 1);
    final larghezzaIcone = riquadri * PulsanteChatAi.larghezzaIcona;
    final larghezzaGuida = conAiuto ? PulsanteGuida.larghezza(context) : 0.0;
    final linea = BorderSide(color: tema.tabBarTheme.dividerColor ?? tema.colorScheme.outlineVariant);
    return MarcaGuida(
      sezione: true,
      guida: () => _guida,
      child: _conAzione(context, procedure, chat, LayoutBuilder(
        builder: (context, vincoli) {
          ModoSchede modoCon(double occupata) =>
              BarraSchede.modo(vincoli.maxWidth - occupata, testi, conIcone: conIcone, scorrevole: scorrevole);
          // i nomi delle schede contano più di Procedure e Chat AI: se manca poco spazio i loro pulsanti restano con la sola icona e,
          // se nemmeno così ci stanno, passano nella barra con il nome della voce, sempre all'estrema destra
          bool nomiCon(double chat) => modoCon(larghezzaGuida + chat) == ModoSchede.intera;
          final conChat = riquadri > 0 && azione == null && !(conIcone && nomiCon(0) && !nomiCon(larghezzaIcone));
          final larghezzaScritte = (chat == null ? 0.0 : PulsanteChatAi.larghezza(context)) + (procedure == null ? 0.0 : PulsanteProcedure.larghezza(context));
          final chatSoloIcona = conChat && conIcone && !nomiCon(larghezzaScritte);
          final larghezzaChat = !conChat ? 0.0 : (chatSoloIcona ? larghezzaIcone : larghezzaScritte);
          final larghezzaAiuto = larghezzaGuida + larghezzaChat;
          final modo = modoCon(larghezzaAiuto);
          if (!conAiuto && modo != ModoSchede.intera && BarraSchede.righe(vincoli.maxWidth, testi, conIcone: conIcone) != null) {
            return _SchedeSuRighe(
              schede: schede,
              controller: controller ?? DefaultTabController.of(context),
              onTap: onTap,
              sezione: _guida,
              colori: colori,
              guidaScheda: guidaScheda,
            );
          }
          if (modo == ModoSchede.selettore) {
            final selettore = _SelettoreSchede(
              schede: schede,
              controller: controller ?? DefaultTabController.of(context),
              onTap: onTap,
              sezione: _guida,
              colori: colori,
              guidaScheda: guidaScheda,
            );
            if (!conAiuto) return selettore;
            return DecoratedBox(
              decoration: BoxDecoration(border: Border(bottom: linea)),
              child: Row(
                children: [
                  Expanded(child: selettore),
                  PulsanteGuida(sezione: () => _guida, soloIcona: true),
                  if (conChat && procedure != null) PulsanteProcedure(stato: procedure, soloIcona: true),
                  if (conChat && chat != null) PulsanteChatAi(stato: chat, soloIcona: true),
                ],
              ),
            );
          }
          Widget tabBar(Color? indicatore) => TabBar(
            controller: controller,
            isScrollable: scorrevole,
            tabAlignment: scorrevole ? TabAlignment.start : null,
            onTap: onTap,
            dividerHeight: conAiuto ? 0 : null,
            indicatorColor: indicatore,
            tabs: [
              for (final (i, s) in schede.indexed)
                Tooltip(
                  message: modo == ModoSchede.icone ? '${s.testo}: ${s.testoSuggerimento}' : s.testoSuggerimento,
                  waitDuration: ritardoSuggerimento,
                  child: MarcaGuida(
                    guida: () => guidaScheda(i),
                    child: _schedaColorata(s, colori[i], soloIcona: modo == ModoSchede.icone),
                  ),
                ),
            ],
          );
          // la linea sotto la scheda aperta ha il colore della scheda (verde, arancio o il blu di sempre)
          final barra = colori.every((c) => c == null)
              ? tabBar(null)
              : Builder(builder: (context) {
                  final aperta = controller ?? DefaultTabController.of(context);
                  return ListenableBuilder(
                    listenable: aperta,
                    builder: (context, _) => tabBar(colori[aperta.index.clamp(0, colori.length - 1)]),
                  );
                });
          if (!conAiuto) return barra;
          // il pulsante «Guida» subito dopo l'ultima voce; la linea sotto prosegue fino al bordo
          final larghezza = BarraSchede.larghezzaNelModo(modo, testi, conIcone: conIcone, scorrevole: scorrevole);
          return DecoratedBox(
            decoration: BoxDecoration(border: Border(bottom: linea)),
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SizedBox(width: larghezza.clamp(0.0, vincoli.maxWidth - larghezzaAiuto), child: barra),
                PulsanteGuida(
                  sezione: () => _guida,
                  soloIcona: modo == ModoSchede.icone || !conIcone,
                  senzaIcona: !conIcone,
                ),
                const Spacer(),
                if (conChat && procedure != null)
                  PulsanteProcedure(
                    stato: procedure,
                    soloIcona: chatSoloIcona || !conIcone,
                    senzaIcona: !conIcone,
                    alto: modo == ModoSchede.intera && conIcone,
                  ),
                if (conChat && chat != null)
                  PulsanteChatAi(
                    stato: chat,
                    soloIcona: chatSoloIcona || !conIcone,
                    senzaIcona: !conIcone,
                    alto: modo == ModoSchede.intera && conIcone,
                  ),
              ],
            ),
          );
        },
      )),
    );
  }

  /// La barra con il pulsante [azione] della pagina e poi Procedure e la Chat AI, che resta all'estrema destra.
  Widget _conAzione(BuildContext context, StatoProcedure? procedure, StatoChatAi? chat, Widget barra) => azione == null
      ? barra
      : Row(children: [
          Expanded(child: barra),
          Padding(padding: const EdgeInsets.symmetric(horizontal: 12), child: azione),
          if (procedure != null) PulsanteProcedure(stato: procedure, soloIcona: MediaQuery.sizeOf(context).width < 1700),
          if (chat != null) PulsanteChatAi(stato: chat, soloIcona: MediaQuery.sizeOf(context).width < 1700),
        ]);

  /// La scheda [s] con testo e icona del [colore] (null: com'è, con i colori della TabBar).
  static Widget _schedaColorata(Scheda s, Color? colore, {required bool soloIcona}) {
    if (colore == null) return soloIcona ? Tab(icon: s.icona) : s;
    final icona = s.icona == null ? null : IconTheme.merge(data: IconThemeData(color: colore), child: s.icona!);
    if (soloIcona) return Tab(icon: icona);
    return Tab(icon: icona, child: Text(s.testo, style: TextStyle(color: colore), overflow: TextOverflow.fade, softWrap: false));
  }
}

/// Pulsante «Guida» delle barre, nello stile delle voci (icona sopra, scritta sotto): avvia la
/// [ModalitaGuida]; un secondo clic la annulla.
class PulsanteGuida extends StatelessWidget {
  const PulsanteGuida({super.key, required this.sezione, this.soloIcona = false, this.senzaIcona = false});

  /// Guida della sezione (Invio in modalità guida).
  final Guida Function() sezione;
  final bool soloIcona;

  /// Barre di soli testi: solo la scritta «Guida».
  final bool senzaIcona;

  static const testo = 'Guida';
  static const suggerimento = 'Guida: poi fai clic su una voce o su un controllo';

  /// Larghezza del pulsante con la scritta.
  static double larghezza(BuildContext context) => larghezzeSchede(context, const [Scheda.testo(testo)]).first + 32;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final stile = tema.tabBarTheme.labelStyle ?? tema.textTheme.titleSmall ?? const TextStyle(fontSize: 14);
    return ValueListenableBuilder<bool>(
      valueListenable: ModalitaGuida.attiva,
      builder: (context, attiva, _) {
        final colore = attiva
            ? tema.colorScheme.primary
            : (tema.tabBarTheme.unselectedLabelColor ?? tema.colorScheme.onSurfaceVariant);
        final icona = Icon(Icons.help_outline, color: colore, size: 24);
        final scritta = Text(testo, style: stile.copyWith(color: colore));
        return MarcaGuida(
          guida: null, // in modalità guida un clic qui annulla
          child: Tooltip(
            message: suggerimento,
            waitDuration: ritardoSuggerimento,
            child: Semantics(
              button: true,
              toggled: attiva,
              label: testo,
              excludeSemantics: true,
              child: InkWell(
                mouseCursor: SystemMouseCursors.help,
                onTap: () => attiva ? ModalitaGuida.annulla() : ModalitaGuida.avvia(context, sezione: sezione()),
                child: SizedBox(
                  height: senzaIcona ? 46 : (soloIcona ? 46 : 72),
                  child: Padding(
                    padding: const EdgeInsets.symmetric(horizontal: 16),
                    child: Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        if (!senzaIcona) icona,
                        // come il margine dell'icona delle Tab (Material 3: 2, Material 2: 10)
                        if (!soloIcona || senzaIcona) ...[
                          if (!senzaIcona) SizedBox(height: tema.useMaterial3 ? 2 : 10),
                          scritta,
                        ],
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}

/// Riga unica compatta delle pagine con tabella (richiesta dell'utente del 30/11/2026), al posto
/// di sotto-menu, filtri ed «Elenco / Scheda singola» uno sotto l'altro:
///
/// - a sinistra le voci del menu secondario [schede] ([controller] o il [DefaultTabController];
///   stesso stile del menu primario, icona sopra e testo sotto); la linea sotto finisce dopo
///   l'ultima voce e risale con un tratto verticale;
/// - al centro [centro]: caselle filtro e pulsanti (testo ridotto, campi compatti); se non ci
///   stanno vanno a capo dentro la zona centrale;
/// - a destra la linea riparte (tratto che scende e linea) con le [viste] (es. Elenco e Scheda
///   singola): quella aperta ([vista]) ha sotto una freccia piena appoggiata sulla linea;
///   [onVista] riceve la scelta, [visteAttive] disattiva quelle non disponibili.
///
/// ```dart
/// BarraSecondaria(
///   schede: const [Scheda(Icon(Icons.apartment_outlined), 'Immobili'), Scheda(Icon(Icons.grass_outlined), 'Terreni')],
///   controller: schede,
///   centro: [filtroAmbito, pulsanteVaiAScheda],
///   viste: BarraSecondaria.visteElencoScheda,
///   vista: 0,
///   onVista: (i) => ...,
/// )
/// ```
/// Le voci hanno il suggerimento dopo 0,2 s e la guida ([guida], altrimenti [guidaDi] sulle voci)
/// per la [ModalitaGuida]. Non ha il pulsante «Guida»: è quello della barra di primo livello.
class BarraSecondaria extends StatelessWidget {
  const BarraSecondaria({
    super.key,
    this.schede = const [],
    this.controller,
    this.onTap,
    this.centro = const [],
    this.viste = const [],
    this.vista = 0,
    this.onVista,
    this.visteAttive,
    this.guida,
  });

  /// Le due viste delle tabelle.
  static const visteElencoScheda = [
    Scheda(Icon(Icons.table_rows_outlined), 'Elenco'),
    Scheda(Icon(Icons.article_outlined), 'Scheda singola'),
  ];

  static const altezza = 72.0; // come una Tab con icona e testo
  static const _rientro = 14.0; // tratti verticali: dal bordo alto della riga

  final List<Scheda> schede;
  final TabController? controller;
  final ValueChanged<int>? onTap;
  final List<Widget> centro;
  final List<Scheda> viste;
  final int vista;
  final ValueChanged<int>? onVista;
  final List<bool>? visteAttive;
  final Guida? guida;

  Guida get _guida =>
      guida ??
      guidaDi([
        for (final s in [...schede, ...viste]) s.testo,
      ]);

  /// Tema compatto della zona centrale: testo come quello della tabella, campi bassi.
  static ThemeData temaCompatto(ThemeData t) {
    TextStyle? piccolo(TextStyle? s) => s?.copyWith(fontSize: 13);
    return t.copyWith(
      visualDensity: VisualDensity.compact,
      materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
      textTheme: t.textTheme.copyWith(
        bodyLarge: piccolo(t.textTheme.bodyLarge),
        bodyMedium: piccolo(t.textTheme.bodyMedium),
        titleMedium: piccolo(t.textTheme.titleMedium),
        labelLarge: piccolo(t.textTheme.labelLarge),
      ),
      inputDecorationTheme: t.inputDecorationTheme.copyWith(
        isDense: true,
        contentPadding: const EdgeInsets.symmetric(horizontal: 10, vertical: 10),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final linea = tema.colorScheme.outlineVariant;
    final conIcone = schede.every((s) => s.icona != null);
    final testi = larghezzeSchede(context, schede);
    final testiViste = larghezzeSchede(context, viste);
    final larghezzaConTesto = testiViste.fold(0.0, (a, b) => a > b ? a : b) + 32;
    return BarraNelPercorso(nomi: [for (final s in schede) s.testo], controller: controller, onTap: onTap, child: MarcaGuida(
      sezione: true,
      guida: () => _guida,
      child: LayoutBuilder(
        builder: (context, vincoli) {
          final stretta = vincoli.maxWidth < 640;
        // spazio stretto: le viste con la sola icona (il nome al passaggio del mouse)
        final visteSoloIcona = stretta && (larghezzaConTesto * viste.length + 8) > vincoli.maxWidth / 2;
        final larghezzaVista = visteSoloIcona ? 56.0 : larghezzaConTesto;
        final larghezzaViste = viste.isEmpty ? 0.0 : larghezzaVista * viste.length + 8;
          Widget? sinistra;
          Widget? suRighe;
          if (schede.isNotEmpty) {
            final spazio = stretta ? vincoli.maxWidth - larghezzaViste : vincoli.maxWidth - larghezzaViste - 280;
            final modo = BarraSchede.modo(spazio, testi, conIcone: conIcone, scorrevole: true);
            // senza filtri né viste le voci hanno tutta la riga
            final libero = centro.isEmpty && viste.isEmpty ? vincoli.maxWidth : spazio;
            if (modo != ModoSchede.intera && BarraSchede.righe(libero, testi, conIcone: conIcone) != null) {
              suRighe = SizedBox(
                width: libero,
                child: _SchedeSuRighe(
                  schede: schede,
                  controller: controller ?? DefaultTabController.of(context),
                  onTap: onTap,
                  sezione: _guida,
                ),
              );
            }
            final Widget voci;
            final double larghezza;
            if (modo == ModoSchede.selettore) {
              larghezza = spazio.clamp(160.0, 260.0);
              voci = Align(
                alignment: Alignment.bottomCenter,
                child: _SelettoreSchede(
                  schede: schede,
                  controller: controller ?? DefaultTabController.of(context),
                  onTap: onTap,
                  sezione: _guida,
                ),
              );
            } else {
              larghezza = BarraSchede.larghezzaNelModo(modo, testi, conIcone: conIcone, scorrevole: true) + 1;
              voci = TabBar(
                controller: controller,
                isScrollable: true,
                tabAlignment: TabAlignment.start,
                onTap: onTap,
                dividerHeight: 0,
                tabs: [
                  for (final s in schede)
                    Tooltip(
                      message: modo == ModoSchede.icone ? '${s.testo}: ${s.testoSuggerimento}' : s.testoSuggerimento,
                      waitDuration: ritardoSuggerimento,
                      child: MarcaGuida(
                        guida: () => guidaVoce(s.testo, sezione: _guida),
                        child: modo == ModoSchede.icone ? Tab(icon: s.icona) : s,
                      ),
                    ),
                ],
              );
            }
            sinistra = suRighe ?? CustomPaint(
              foregroundPainter: _LineeBarra(colore: linea, chiusa: true, rientro: _rientro),
              // tutta l'altezza della riga (voce più indicatore), le voci in basso sulla linea
              child: SizedBox(
                width: larghezza,
                height: altezza + 4,
                child: Align(alignment: Alignment.bottomLeft, child: voci),
              ),
            );
          }
          final Widget? destra = viste.isEmpty
              ? null
              : CustomPaint(
                  foregroundPainter: _LineeBarra(
                    colore: linea,
                    chiusa: false,
                    rientro: _rientro,
                    freccia: 8 + larghezzaVista * (vista + .5),
                    coloreFreccia: tema.colorScheme.primary,
                  ),
                  child: SizedBox(
                    height: altezza,
                    child: Padding(
                      padding: const EdgeInsets.only(left: 8),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          for (final (i, v) in viste.indexed)
                            _VoceVista(
                              scheda: v,
                              larghezza: larghezzaVista,
                              soloIcona: visteSoloIcona,
                              aperta: i == vista,
                              attiva: visteAttive == null || (i < visteAttive!.length && visteAttive![i]),
                              onTap: () => onVista?.call(i),
                              sezione: _guida,
                            ),
                        ],
                      ),
                    ),
                  ),
                );
          final zonaCentrale = Theme(
            data: temaCompatto(tema),
            child: Container(
              constraints: BoxConstraints(minHeight: stretta ? 0 : altezza),
              alignment: Alignment.centerLeft,
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
              child: Wrap(spacing: 8, runSpacing: 6, crossAxisAlignment: WrapCrossAlignment.center, children: centro),
            ),
          );
          if (stretta) {
            return Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              mainAxisSize: MainAxisSize.min,
              children: [
                Row(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    if (sinistra != null) Flexible(child: sinistra),
                    const Spacer(),
                    ?destra,
                  ],
                ),
                if (centro.isNotEmpty) zonaCentrale,
              ],
            );
          }
          return Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              ?sinistra,
              Expanded(child: zonaCentrale),
              ?destra,
            ],
          );
        },
      ),
    ));
  }
}

/// Le linee sottili di [BarraSecondaria]: la linea in basso e un tratto verticale, a destra
/// ([chiusa]: il menu secondario che si chiude in alto) o a sinistra (le viste); [freccia]: la
/// x della freccia piena della vista aperta, con la punta sulla linea.
class _LineeBarra extends CustomPainter {
  const _LineeBarra({
    required this.colore,
    required this.chiusa,
    required this.rientro,
    this.freccia,
    this.coloreFreccia,
  });

  final Color colore;
  final bool chiusa;
  final double rientro;
  final double? freccia;
  final Color? coloreFreccia;

  @override
  void paint(Canvas canvas, Size size) {
    final p = Paint()
      ..color = colore
      ..strokeWidth = 1;
    final y = size.height - .5;
    final x = chiusa ? size.width - .5 : .5;
    canvas.drawLine(Offset(0, y), Offset(size.width, y), p);
    canvas.drawLine(Offset(x, rientro), Offset(x, y), p);
    final f = freccia;
    if (f != null) {
      canvas.drawPath(
        Path()
          ..moveTo(f - 7, y - 7)
          ..lineTo(f + 7, y - 7)
          ..lineTo(f, y)
          ..close(),
        Paint()..color = coloreFreccia ?? colore,
      );
    }
  }

  @override
  bool shouldRepaint(_LineeBarra vecchio) =>
      vecchio.colore != colore ||
      vecchio.chiusa != chiusa ||
      vecchio.freccia != freccia ||
      vecchio.coloreFreccia != coloreFreccia;
}

/// Una vista di [BarraSecondaria] (Elenco, Scheda singola): icona sopra e testo sotto.
class _VoceVista extends StatelessWidget {
  const _VoceVista({
    required this.scheda,
    required this.larghezza,
    required this.aperta,
    required this.attiva,
    required this.onTap,
    required this.sezione,
    this.soloIcona = false,
  });

  final Scheda scheda;
  final double larghezza;
  final bool soloIcona;
  final bool aperta;
  final bool attiva;
  final VoidCallback onTap;
  final Guida sezione;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final stile = tema.tabBarTheme.labelStyle ?? tema.textTheme.titleSmall ?? const TextStyle(fontSize: 14);
    final colore = !attiva
        ? tema.disabledColor
        : aperta
        ? tema.colorScheme.primary
        : (tema.tabBarTheme.unselectedLabelColor ?? tema.colorScheme.onSurfaceVariant);
    return Tooltip(
      message:
          '${soloIcona ? '${scheda.testo}: ' : ''}${scheda.testoSuggerimento}${attiva ? '' : ' (seleziona prima una riga)'}',
      waitDuration: ritardoSuggerimento,
      child: MarcaGuida(
        guida: () => guidaVoce(scheda.testo, sezione: sezione),
        child: Semantics(
          button: true,
          selected: aperta,
          enabled: attiva,
          label: scheda.testo,
          excludeSemantics: true,
          child: InkWell(
            onTap: attiva && !aperta ? onTap : null,
            child: SizedBox(
              width: larghezza,
              height: BarraSecondaria.altezza,
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  if (scheda.icona != null) ...[
                    IconTheme.merge(
                      data: IconThemeData(color: colore, size: 24),
                      child: scheda.icona!,
                    ),
                    if (!soloIcona) const SizedBox(height: 6),
                  ],
                  if (!soloIcona || scheda.icona == null)
                    Text(scheda.testo, style: stile.copyWith(color: colore), maxLines: 1),
                  const SizedBox(height: 8), // spazio per la freccia
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Le voci di un sottomenu su più righe, tutte con il nome: icona accanto al testo, sottolineata quella aperta.
class _SchedeSuRighe extends StatelessWidget {
  const _SchedeSuRighe({
    required this.schede,
    required this.controller,
    this.onTap,
    this.sezione,
    this.colori = const [],
    this.guidaScheda,
  });

  final List<Scheda> schede;
  final TabController controller;
  final ValueChanged<int>? onTap;
  final Guida? sezione;
  final List<Color?> colori;
  final Guida Function(int)? guidaScheda;

  static const margini = 26.0; // 12 per lato, più un poco: le misure del testo non coincidono al pixel
  static const icona = 26.0; // 20 e lo spazio prima del nome
  static const altezza = 40.0;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final stile = tema.tabBarTheme.labelStyle ?? tema.textTheme.titleSmall ?? const TextStyle(fontSize: 14);
    final spento = tema.tabBarTheme.unselectedLabelColor ?? tema.colorScheme.onSurfaceVariant;
    return ListenableBuilder(
      listenable: controller,
      builder: (context, _) => DecoratedBox(
        decoration: BoxDecoration(border: Border(bottom: BorderSide(color: tema.colorScheme.outlineVariant))),
        child: Wrap(children: [
          for (final (i, s) in schede.indexed) _voce(context, i, s, stile, spento, tema.colorScheme.primary),
        ]),
      ),
    );
  }

  Widget _voce(BuildContext context, int i, Scheda s, TextStyle stile, Color spento, Color primario) {
    final aperta = i == controller.index;
    final suo = i < colori.length ? colori[i] : null;
    final colore = suo ?? (aperta ? primario : spento);
    return Tooltip(
      message: s.testoSuggerimento,
      waitDuration: ritardoSuggerimento,
      child: MarcaGuida(
        guida: () => guidaScheda?.call(i) ?? guidaVoce(s.testo, sezione: sezione),
        child: Semantics(
          button: true,
          selected: aperta,
          child: InkWell(
            onTap: () {
              controller.animateTo(i);
              onTap?.call(i);
            },
            child: Container(
              height: altezza,
              padding: const EdgeInsets.symmetric(horizontal: 12),
              decoration: BoxDecoration(border: Border(bottom: BorderSide(width: 2, color: aperta ? colore : Colors.transparent))),
              child: Row(mainAxisSize: MainAxisSize.min, children: [
                if (s.icona != null) ...[
                  IconTheme.merge(data: IconThemeData(color: colore, size: 20), child: s.icona!),
                  const SizedBox(width: 6),
                ],
                Text(s.testo, style: stile.copyWith(color: colore), maxLines: 1),
              ]),
            ),
          ),
        ),
      ),
    );
  }
}

/// La scheda aperta, con la freccia: apre l'elenco di tutte le schede.
class _SelettoreSchede extends StatelessWidget {
  const _SelettoreSchede({
    required this.schede,
    required this.controller,
    this.onTap,
    this.sezione,
    this.colori = const [],
    this.guidaScheda,
  });

  final List<Scheda> schede;
  final TabController controller;
  final ValueChanged<int>? onTap;
  final Guida? sezione;

  /// Colore di ogni scheda (colori_voci.dart; null: il blu di sempre).
  final List<Color?> colori;

  /// Guida della scheda i (con lo stato); null: [guidaVoce].
  final Guida Function(int)? guidaScheda;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
    listenable: controller,
    builder: (context, _) {
      final aperta = schede[controller.index];
      final indice = controller.index;
      final colore = (indice < colori.length ? colori[indice] : null) ?? Theme.of(context).colorScheme.primary;
      return MarcaGuida(
        guida: () => guidaScheda?.call(indice) ?? guidaVoce(aperta.testo, sezione: sezione),
        child: Material(
          color: Colors.transparent,
          shape: Border(bottom: BorderSide(color: Theme.of(context).dividerColor)),
          child: PopupMenuButton<int>(
            tooltip: 'Scegli la scheda',
            initialValue: controller.index,
            position: PopupMenuPosition.under,
            onSelected: (i) {
              controller.animateTo(i);
              onTap?.call(i);
            },
            // PointerInterceptor: l'elenco può aprirsi sopra un iframe (editor della
            // trasparenza), che altrimenti riceverebbe i clic
            itemBuilder: (_) => [
              for (final (i, s) in schede.indexed)
                PopupMenuItem(
                  value: i,
                  padding: EdgeInsets.zero,
                  child: VoceSopraIframe(
                    child: ListTile(
                      leading: s.icona,
                      title: Text(s.testo),
                      selected: i == controller.index,
                      iconColor: i < colori.length ? colori[i] : null,
                      textColor: i < colori.length ? colori[i] : null,
                      selectedColor: i < colori.length ? colori[i] : null,
                    ),
                  ),
                ),
            ],
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
              child: Row(
                children: [
                  if (aperta.icona != null) ...[
                    IconTheme.merge(
                      data: IconThemeData(color: colore),
                      child: aperta.icona!,
                    ),
                    const SizedBox(width: 12),
                  ],
                  Expanded(
                    child: Text(
                      aperta.testo,
                      overflow: TextOverflow.ellipsis,
                      style: Theme.of(context).textTheme.titleSmall?.copyWith(color: colore),
                    ),
                  ),
                  Icon(Icons.arrow_drop_down, color: colore),
                ],
              ),
            ),
          ),
        ),
      );
    },
  );
}

/// Icona di cancellazione: rossa in tutta l'app, grigia (dal pulsante) se non è attiva.
class IconaElimina extends StatelessWidget {
  const IconaElimina({super.key, this.size, this.attiva = true});

  final double? size;
  final bool attiva;

  @override
  Widget build(BuildContext context) =>
      Icon(Icons.delete_outline, size: size, color: attiva ? Theme.of(context).colorScheme.error : null);
}

/// Contenuto di una voce di menu che può aprirsi sopra un iframe (mappa, PDF, editor): i clic arrivano al menu su tutta la
/// riga. Con il solo PointerInterceptor rispondeva soltanto il testo: nel resto della riga il clic finiva nell'intercettore
/// (25/12/2026, menu «Scarica»). Nei PopupMenuItem usare questo, con `padding: EdgeInsets.zero`.
class VoceSopraIframe extends StatelessWidget {
  const VoceSopraIframe({super.key, required this.child});

  final Widget child;

  @override
  Widget build(BuildContext context) =>
      PointerInterceptor(child: Listener(behavior: HitTestBehavior.opaque, child: child));
}

/// Mostra il risultato di un Future con indicatore di caricamento ed errore riprovabile.
class Caricamento<T> extends StatelessWidget {
  const Caricamento({super.key, required this.future, required this.builder, this.riprova});

  final Future<T> future;
  final Widget Function(BuildContext, T) builder;
  final VoidCallback? riprova;

  @override
  Widget build(BuildContext context) {
    return FutureBuilder<T>(
      future: future,
      builder: (context, snap) {
        if (snap.connectionState != ConnectionState.done) {
          return const Center(child: Padding(
            padding: EdgeInsets.all(24),
            child: CircularProgressIndicator(semanticsLabel: 'Caricamento in corso'),
          ));
        }
        if (snap.hasError) {
          return Center(
            child: Column(mainAxisSize: MainAxisSize.min, children: [
              // annunciato ai lettori di schermo (WCAG 4.1.3)
              Semantics(liveRegion: true, child: Text(snap.error.toString(), textAlign: TextAlign.center)),
              if (riprova != null)
                TextButton.icon(
                    onPressed: riprova, icon: const Icon(Icons.refresh), label: const Text('Riprova')),
            ]),
          );
        }
        return builder(context, snap.data as T);
      },
    );
  }
}

Future<bool> conferma(BuildContext context, String titolo, String testo) async {
  final esito = await showDialog<bool>(
    context: context,
    // PointerInterceptor: la conferma può comparire sopra l'editor dei risultati della
    // trasparenza (un iframe), che altrimenti prenderebbe i clic sui pulsanti
    builder: (c) => PointerInterceptor(
      child: AlertDialog(
        title: Text(titolo),
        content: Text(testo),
        actions: [
          TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
          FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Conferma')),
        ],
      ),
    ),
  );
  return esito ?? false;
}

/// Testo per l'assistenza agli utenti configurato dall'ente (Amministrazione → Organizzazione → Profilo): gli
/// indirizzi email e i link diventano cliccabili.
class TestoAssistenza extends StatelessWidget {
  const TestoAssistenza(this.testo, {super.key, this.stile, this.allineamento = TextAlign.start});

  final String testo;
  final TextStyle? stile;
  final TextAlign allineamento;

  static final _collegamento = RegExp(r'(https?://[^\s<>"]+[^\s<>".,;:!?)]|[\w.+-]+@[\w-]+(?:\.[\w-]+)+)');

  @override
  Widget build(BuildContext context) {
    final colore = Theme.of(context).colorScheme.primary;
    final parti = <InlineSpan>[];
    var inizio = 0;
    for (final m in _collegamento.allMatches(testo)) {
      if (m.start > inizio) parti.add(TextSpan(text: testo.substring(inizio, m.start)));
      final valore = m.group(0)!;
      final destinazione = valore.contains('@') && !valore.startsWith('http') ? Uri(scheme: 'mailto', path: valore) : Uri.parse(valore);
      parti.add(WidgetSpan(
        alignment: PlaceholderAlignment.baseline,
        baseline: TextBaseline.alphabetic,
        child: Semantics(
          link: true,
          hint: 'si apre in una nuova finestra',
          child: InkWell(
            onTap: () => launchUrl(destinazione, webOnlyWindowName: '_blank'),
            child: Text(valore, style: (stile ?? const TextStyle()).copyWith(color: colore, decoration: TextDecoration.underline)),
          ),
        ),
      ));
      inizio = m.end;
    }
    if (inizio < testo.length) parti.add(TextSpan(text: testo.substring(inizio)));
    return Text.rich(TextSpan(style: stile, children: parti), textAlign: allineamento);
  }
}

/// Controlli oggettivi (proposte dell'anticorruzione, obiettivi della performance): avvisi
/// in arancio, informazioni in grigio. Calcolati dal server sulle regole, senza modello.
class ElencoControlli extends StatelessWidget {
  const ElencoControlli(this.controlli, {super.key});

  final List<Map<String, dynamic>> controlli;

  @override
  Widget build(BuildContext context) {
    final grigio = Theme.of(context).colorScheme.onSurfaceVariant;
    if (controlli.isEmpty) {
      return const Row(children: [
        Icon(Icons.check_circle_outline, color: Colors.green, size: 20),
        SizedBox(width: 8),
        Expanded(child: Text('Nessun problema trovato dai controlli.')),
      ]);
    }
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      for (final c in controlli)
        Padding(
          padding: const EdgeInsets.only(bottom: 4),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Icon(c['livello'] == 'AVVISO' ? Icons.warning_amber_rounded : Icons.info_outline,
                size: 20, color: c['livello'] == 'AVVISO' ? Colors.orange.shade800 : grigio),
            const SizedBox(width: 8),
            Expanded(child: Text('${c['testo']}')),
          ]),
        ),
    ]);
  }
}

/// Link della pagina da seguire nella lettura di una fonte web (default e limite del server).
const linkPredefiniti = 5;
const linkMassimi = 15;

/// Documenti collegati alla pagina da leggere (default e limite del server).
const documentiPredefiniti = 5;
const documentiMassimi = 10;

/// Formati dei documenti collegati che si leggono, per le etichette.
const formatiDocumentiCollegati = 'PDF, Word, OpenDocument, fogli di calcolo, CSV, XML, JSON';

/// Casella "segui i link" con il numero massimo di pagine collegate da leggere (5-15): più
/// link rendono la lettura più completa ma più lunga. Con [minimo], [massimo] e [unita] vale
/// anche per i documenti collegati ([SceltaLink.documenti]).
class SceltaLink extends StatelessWidget {
  const SceltaLink({
    super.key,
    required this.titolo,
    required this.segui,
    required this.numero,
    required this.onSegui,
    required this.onNumero,
    this.dense = false,
    this.minimo = linkPredefiniti,
    this.massimo = linkMassimi,
    this.unita = 'link',
  });

  /// "Leggi anche i documenti collegati" con il numero massimo di documenti (5-10).
  const SceltaLink.documenti({
    super.key,
    required this.titolo,
    required this.segui,
    required this.numero,
    required this.onSegui,
    required this.onNumero,
    this.dense = false,
  })  : minimo = documentiPredefiniti,
        massimo = documentiMassimi,
        unita = 'documenti';

  final String titolo;
  final bool segui;
  final int numero;
  final ValueChanged<bool>? onSegui; // null: disabilitata
  final ValueChanged<int> onNumero;
  final bool dense;
  final int minimo;
  final int massimo;
  final String unita;

  @override
  Widget build(BuildContext context) => CheckboxListTile(
        title: Text(titolo),
        value: segui,
        onChanged: onSegui == null ? null : (v) => onSegui!(v ?? false),
        controlAffinity: ListTileControlAffinity.leading,
        contentPadding: EdgeInsets.zero,
        dense: dense,
        secondary: DropdownButton<int>(
          value: numero,
          underline: const SizedBox.shrink(),
          items: [
            for (var n = minimo; n <= massimo; n++) DropdownMenuItem(value: n, child: Text('fino a $n $unita')),
          ],
          onChanged: segui && onSegui != null ? (v) => onNumero(v ?? numero) : null,
        ),
      );
}


/// Informazioni sull'applicazione: licenza (AGPL-3.0), link al codice sorgente e licenze dei
/// componenti usati (pagina standard di Flutter).
void mostraInformazioni(BuildContext context) {
  showAboutDialog(
    context: context,
    applicationName: 'AURA',
    applicationLegalese: 'AURA – Azienda USL Risorse e Automazione: versione '
        'modificata di "atti-pa – Francesco Bertozzi", non è la versione originale dell\'autore.\n'
        '© 2026 Francesco Bertozzi (atti-pa) e contributori di AURA\n'
        'Software libero, distribuito con licenza GNU Affero General Public License v3.0 o '
        'successiva, senza alcuna garanzia.',
    children: [
      const SizedBox(height: 16),
      const LinkSorgente(),
      const SizedBox(height: 8),
      const CreditiAttiPa(),
      const SizedBox(height: 4),
      const CreditiBetterCallClaude(),
      const SizedBox(height: 4),
      const CreditiMikeOss(),
      const SizedBox(height: 4),
      const CreditiVisuraApi(),
      const SizedBox(height: 4),
      const CreditiSearxng(),
      const SizedBox(height: 4),
      const CreditiIstatMcp(),
      const SizedBox(height: 4),
      const CreditiThatOpen(),
      const SizedBox(height: 12),
      const ElencoComponentiEsterni(),
    ],
  );
}

/// Indirizzo del progetto originale da cui deriva AURA.
const urlAttiPa = 'https://github.com/francesco74/atti-pa';

/// Riconoscimento all'originale atti-pa (NOTICE, termini aggiuntivi della licenza): una riga con
/// il link al repository dell'autore. In fondo alla pagina Amministrazione e nelle informazioni.
class CreditiAttiPa extends StatelessWidget {
  const CreditiAttiPa({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Wrap(
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text('AURA è una versione modificata di «atti-pa – Francesco Bertozzi», software libero (AGPL-3.0). ',
            style: stile),
        Tooltip(
          message: urlAttiPa,
          child: InkWell(
            onTap: () => launchUrl(Uri.parse(urlAttiPa), webOnlyWindowName: '_blank'),
            child: Text('Progetto originale su GitHub',
                style: stile?.copyWith(
                    color: Theme.of(context).colorScheme.primary, decoration: TextDecoration.underline)),
          ),
        ),
      ],
    );
  }
}

/// Sito e repository di BetterCallClaude Italia (Federico Cesconi, AGPL-3.0), da cui AURA riprende
/// logica e idee di riservatezza, verifiche e servizio MCP (README, Crediti; crediti.dart).
const urlBetterCallClaude = 'https://bettercallclaude.it/';
const urlBetterCallClaudeGitHub = 'https://github.com/fedec65/bettercallclaude_italia';

/// Link in una nuova finestra con l'indirizzo nel suggerimento, nello stile dei riconoscimenti.
class _LinkCrediti extends StatelessWidget {
  const _LinkCrediti(this.testo, this.url);

  final String testo;
  final String url;

  @override
  Widget build(BuildContext context) => Tooltip(
        message: url,
        child: InkWell(
          onTap: () => launchUrl(Uri.parse(url), webOnlyWindowName: '_blank'),
          child: Text(testo,
              style: Theme.of(context).textTheme.bodySmall?.copyWith(
                  color: Theme.of(context).colorScheme.primary, decoration: TextDecoration.underline)),
        ),
      );
}

/// Riconoscimento a BetterCallClaude Italia: una riga sotto quella di atti-pa, in fondo alla pagina
/// Amministrazione e nelle informazioni.
class CreditiBetterCallClaude extends StatelessWidget {
  const CreditiBetterCallClaude({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Wrap(
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text('Funzioni di riservatezza, verifica e servizio MCP ispirate a «BetterCallClaude Italia – Federico '
            'Cesconi» (AGPL-3.0). ', style: stile),
        const _LinkCrediti('bettercallclaude.it', urlBetterCallClaude),
        Text(' · ', style: stile),
        const _LinkCrediti('Repository su GitHub', urlBetterCallClaudeGitHub),
      ],
    );
  }
}

/// Sito e repository di MikeOSS (open-legal-products, AGPL-3.0), da cui AURA riprende idee per l'assistente,
/// i documenti e la sicurezza (README, Crediti; crediti.dart).
const urlMikeOss = 'https://mikeoss.com';
const urlMikeOssGitHub = 'https://github.com/open-legal-products/mike';

/// Riconoscimento a MikeOSS: una riga sotto quella di BetterCallClaude, in fondo alla pagina
/// Amministrazione e nelle informazioni.
class CreditiMikeOss extends StatelessWidget {
  const CreditiMikeOss({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Wrap(
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text('Citazioni verificate, versioni dei documenti, Registro IA e altre funzioni ispirate a «MikeOSS – '
            'open-legal-products» (AGPL-3.0). ', style: stile),
        const _LinkCrediti('mikeoss.com', urlMikeOss),
        Text(' · ', style: stile),
        const _LinkCrediti('Repository su GitHub', urlMikeOssGitHub),
      ],
    );
  }
}

/// Repository di visura-api (zornade, AGPL-3.0-only; vendor/visura-api, NOTICE), da cui deriva il
/// servizio visure-sister delle visure catastali.
const urlVisuraApi = 'https://github.com/zornade/visura-api';

/// Repository di SearXNG (AGPL-3.0), il motore di ricerca su internet gratuito sul server dell'ente.
const urlSearxng = 'https://github.com/searxng/searxng';

/// Riconoscimento a visura-api: una riga sotto quelle di atti-pa e BetterCallClaude, in fondo alla
/// pagina Amministrazione e nelle informazioni (attribuzione chiesta dal NOTICE di visura-api).
class CreditiVisuraApi extends StatelessWidget {
  const CreditiVisuraApi({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Wrap(
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text('Visure catastali con il servizio visure-sister, derivato da «Visura API – zornade» (AGPL-3.0). ',
            style: stile),
        const _LinkCrediti('Repository su GitHub', urlVisuraApi),
      ],
    );
  }
}

/// Riconoscimento a SearXNG: una riga sotto quella di visura-api, in fondo alla pagina
/// Amministrazione e nelle informazioni.
class CreditiSearxng extends StatelessWidget {
  const CreditiSearxng({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Wrap(
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text('Ricerca su internet gratuita con «SearXNG» (AGPL-3.0), sul server dell\'ente. ', style: stile),
        const _LinkCrediti('Repository su GitHub', urlSearxng),
      ],
    );
  }
}

/// Repository di istat_mcp_server (onData, MIT), il server MCP da cui AURA legge gli indici dell'ISTAT.
const urlIstatMcp = 'https://github.com/ondata/istat_mcp_server';

/// Riconoscimento a istat_mcp_server (24/12/2026): una riga sotto quella di SearXNG, in fondo alla pagina Amministrazione e
/// nelle informazioni.
class CreditiIstatMcp extends StatelessWidget {
  const CreditiIstatMcp({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Wrap(
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text('Indici ISTAT con il server MCP «istat_mcp_server – Vincenzo Patruno e Andrea Borruso, onData» (MIT); dati ISTAT, CC BY 4.0. ', style: stile),
        const _LinkCrediti('Repository su GitHub', urlIstatMcp),
      ],
    );
  }
}

/// Sito e repository di That Open Company (That Open Engine e Fragments, MIT) e di web-ifc (MPL-2.0): la libreria aperta
/// con cui il servizio `bim` converte e mostra i modelli IFC (24/12/2026, crediti.dart).
const urlThatOpen = 'https://thatopen.com';
const urlThatOpenGitHub = 'https://github.com/ThatOpen';
const urlWebIfc = 'https://github.com/ThatOpen/engine_web-ifc';

/// Riconoscimento a That Open Company: una riga sotto quella di istat_mcp_server, in fondo alla pagina Amministrazione e nelle
/// informazioni. Dice che la libreria è usata, non che AURA sia un loro prodotto.
class CreditiThatOpen extends StatelessWidget {
  const CreditiThatOpen({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Wrap(
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Tooltip(
          message: 'AURA usa queste librerie senza modificarle; non è un prodotto di That Open Company né è approvata da loro',
          child: Text('Modelli BIM con le librerie aperte «That Open Engine e Fragments – That Open Company» (MIT) e '
              '«web-ifc» (MPL-2.0). ', style: stile),
        ),
        const _LinkCrediti('thatopen.com', urlThatOpen),
        Text(' · ', style: stile),
        const _LinkCrediti('Repository su GitHub', urlThatOpenGitHub),
        Text(' · ', style: stile),
        const _LinkCrediti('web-ifc', urlWebIfc),
      ],
    );
  }
}

/// Su schermi stretti (telefono) i riconoscimenti dopo quello di atti-pa stanno in una riga sola,
/// con gli stessi nomi e link di CreditiBetterCallClaude, CreditiMikeOss, CreditiVisuraApi,
/// CreditiSearxng, CreditiIstatMcp e CreditiThatOpen.
class CreditiTerziCompatti extends StatelessWidget {
  const CreditiTerziCompatti({super.key});

  @override
  Widget build(BuildContext context) {
    final stile = Theme.of(context).textTheme.bodySmall;
    return Wrap(
      alignment: WrapAlignment.center,
      crossAxisAlignment: WrapCrossAlignment.center,
      children: [
        Text('Riconoscimenti: ', style: stile),
        const _LinkCrediti('BetterCallClaude Italia', urlBetterCallClaudeGitHub),
        Text(' · ', style: stile),
        const _LinkCrediti('MikeOSS', urlMikeOssGitHub),
        Text(' · ', style: stile),
        const _LinkCrediti('Visura API – zornade', urlVisuraApi),
        Text(' · ', style: stile),
        const _LinkCrediti('SearXNG', urlSearxng),
        Text(' (AGPL-3.0) · ', style: stile),
        const _LinkCrediti('ISTAT MCP', urlIstatMcp),
        Text(' (MIT) · ', style: stile),
        const _LinkCrediti('That Open', urlThatOpenGitHub),
        Text(' (MIT) · ', style: stile),
        const _LinkCrediti('web-ifc', urlWebIfc),
        Text(' (MPL-2.0)', style: stile),
      ],
    );
  }
}

/// Link al codice sorgente dell'app (Config.sorgenteUrl), in una nuova finestra.
class LinkSorgente extends StatelessWidget {
  const LinkSorgente({super.key, this.icona = false});

  final bool icona;

  void _apri() => launchUrl(Uri.parse(Config.sorgenteUrl), webOnlyWindowName: '_blank');

  @override
  Widget build(BuildContext context) {
    const testo = Text('Codice sorgente (AGPL-3.0)');
    return Semantics(
      hint: 'si apre in una nuova finestra',
      child: icona
          ? TextButton.icon(icon: const Icon(Icons.code), label: testo, onPressed: _apri)
          : TextButton(onPressed: _apri, child: testo),
    );
  }
}

/// Lunghezza minima della password, come sul server (auth/password.py): più alta per gli
/// amministratori dell'ente.
int lunghezzaMinimaPassword({bool amministratore = false}) => amministratore ? 16 : 8;

/// Testo d'aiuto dei campi password.
String aiutoPassword({bool amministratore = false}) =>
    'Almeno ${lunghezzaMinimaPassword(amministratore: amministratore)} caratteri'
    '${amministratore ? ' (utente amministratore)' : ''}, con lettere e numeri o simboli';

/// Errore della nuova password con le stesse regole del server (auth/password.py), così lo
/// si vede subito; il server resta il controllo definitivo.
String? erroreNuovaPassword(String password, {bool amministratore = false}) {
  final minima = lunghezzaMinimaPassword(amministratore: amministratore);
  if (password.length < minima) {
    return 'La password deve avere almeno $minima caratteri${amministratore ? ' per un amministratore' : ''}.';
  }
  if (RegExp(r'^\p{L}+$', unicode: true).hasMatch(password) || RegExp(r'^\d+$').hasMatch(password)) {
    return 'La password deve contenere sia lettere sia numeri o simboli.';
  }
  return null;
}
