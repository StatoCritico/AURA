import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'api_patrimonio.dart';

/// Visure da SISTER e dalla Consultazione personale (progettazione/aura_visure_sister.md, sezione 5):
/// stato condiviso dalle schede di Visure. La sessione dell'utente nel servizio (accesso assistito con
/// il suo SPID o la sua CIE) e il lavoro di scarico seguito: si interrogano solo mentre la pagina è
/// visibile ([visibile]) e la sessione è aperta; con il permesso «Mostra» ([puoUsare] false) non si
/// interroga l'accesso, che chiede «Usa».

/// Larghezza e altezza della pagina remota (contesto del browser del servizio).
const larghezzaRemota = 1280.0;
const altezzaRemota = 800.0;

/// Canali di accesso: chiave del servizio → etichetta.
const canaliVisure = <String, String>{
  'sister': 'SISTER dell\'ente',
  'personale': 'Consultazione personale',
};

/// Documenti che si possono scaricare, nell'ordine delle caselle: chiave del servizio → etichetta.
const documentiVisure = <String, String>{
  'attuale_pdf': 'Visura aggiornata PDF',
  'attuale_xml': 'Visura aggiornata XML',
  'storica_pdf': 'Visura storica PDF',
  'storica_xml': 'Visura storica XML',
  'planimetria': 'Planimetrie',
  'elaborato': 'Elaborato planimetrico',
  'mappa': 'Estratto di mappa',
  'mappa_vettoriale': 'Mappa vettoriale',
};

/// Stati della sessione → descrizione per la barra.
const statiSessioneVisure = <String, String>{
  'nessuna': 'nessun accesso aperto',
  'accesso': 'in attesa dell\'accesso con SPID o CIE',
  'pronta': 'pronta',
  'occupata': 'occupata da uno scarico',
  'scaduta': 'scaduta per inattività',
  'chiusa': 'chiusa',
  'errore': 'in errore',
};

/// Il punto della pagina remota (pixel 1280×800, interi) per il punto [locale] di un riquadro grande
/// [riquadro] che mostra tutta la schermata.
({int x, int y}) puntoRemoto(Offset locale, Size riquadro) {
  if (riquadro.width <= 0 || riquadro.height <= 0) return (x: 0, y: 0);
  final x = (locale.dx / riquadro.width * larghezzaRemota).round().clamp(0, larghezzaRemota.toInt() - 1);
  final y = (locale.dy / riquadro.height * altezzaRemota).round().clamp(0, altezzaRemota.toInt() - 1);
  return (x: x, y: y);
}

/// Tasti speciali inoltrati come `{"tipo": "tasto"}` (nomi dei tasti di Playwright).
final tastiRemoti = <LogicalKeyboardKey, String>{
  LogicalKeyboardKey.enter: 'Enter',
  LogicalKeyboardKey.numpadEnter: 'Enter',
  LogicalKeyboardKey.tab: 'Tab',
  LogicalKeyboardKey.backspace: 'Backspace',
  LogicalKeyboardKey.delete: 'Delete',
  LogicalKeyboardKey.escape: 'Escape',
  LogicalKeyboardKey.arrowUp: 'ArrowUp',
  LogicalKeyboardKey.arrowDown: 'ArrowDown',
  LogicalKeyboardKey.arrowLeft: 'ArrowLeft',
  LogicalKeyboardKey.arrowRight: 'ArrowRight',
  LogicalKeyboardKey.home: 'Home',
  LogicalKeyboardKey.end: 'End',
  LogicalKeyboardKey.pageUp: 'PageUp',
  LogicalKeyboardKey.pageDown: 'PageDown',
};

/// Che cosa fare di un evento della tastiera nel riquadro remoto.
sealed class AzioneTastiera {
  const AzioneTastiera();
}

/// Da inoltrare così com'è.
class InoltraTastiera extends AzioneTastiera {
  const InoltraTastiera(this.evento);

  final Map<String, Object?> evento;
}

/// Ctrl+V (o Cmd+V): si incolla il testo degli appunti.
class IncollaTastiera extends AzioneTastiera {
  const IncollaTastiera();
}

/// Non riguarda la pagina remota (tasti rilasciati, modificatori, altre scorciatoie).
class IgnoraTastiera extends AzioneTastiera {
  const IgnoraTastiera();
}

/// L'evento da inoltrare per [evento]: caratteri stampabili come `testo`, tasti speciali come
/// `tasto` (Maiuscolo+Tab come `Shift+Tab`), Ctrl+V come incolla. [controllo]: Ctrl o Cmd premuto,
/// [maiuscolo]: Maiuscolo premuto.
AzioneTastiera azioneTastiera(KeyEvent evento, {required bool controllo, required bool maiuscolo}) {
  if (evento is KeyUpEvent) return const IgnoraTastiera();
  final tasto = evento.logicalKey;
  if (controllo) return tasto == LogicalKeyboardKey.keyV ? const IncollaTastiera() : const IgnoraTastiera();
  final speciale = tastiRemoti[tasto];
  if (speciale != null) {
    return InoltraTastiera({'tipo': 'tasto', 'tasto': speciale == 'Tab' && maiuscolo ? 'Shift+Tab' : speciale});
  }
  final c = evento.character;
  if (c != null && c.isNotEmpty && c.runes.every((r) => r >= 32 && r != 127)) {
    return InoltraTastiera({'tipo': 'testo', 'testo': c});
  }
  return const IgnoraTastiera();
}

/// "2026-12-19T10:30:00" → "10:30" (ora locale); null se non è una data.
String? oraDa(Object? valore) {
  final d = DateTime.tryParse('${valore ?? ''}');
  if (d == null) return null;
  final l = d.toLocal();
  return '${l.hour.toString().padLeft(2, '0')}:${l.minute.toString().padLeft(2, '0')}';
}

/// Sessione del servizio delle visure e lavoro seguito, condivisi dalle schede di Visure.
class SessioneVisure extends ChangeNotifier {
  SessioneVisure(this.ap, {required this.puoUsare});

  final ApiPatrimonio ap;

  /// Permesso «Usa» sulla scheda Visure: senza, l'accesso non si interroga né si apre.
  final bool puoUsare;

  /// Stato della sessione (GET /visure/accesso), null se non ce n'è.
  Map<String, dynamic>? sessione;

  /// Ultimo errore nell'interrogare la sessione.
  String? errore;

  /// La pagina è visibile (scheda del browser in primo piano): altrimenti niente interrogazioni.
  bool visibile = true;

  /// Ultimo stato del lavoro seguito (GET /visure/lavori/{id}), null se nessuno.
  Map<String, dynamic>? lavoro;

  /// Prima lettura della sessione fatta.
  bool letta = false;

  Timer? _timerSessione;
  Timer? _timerLavoro;
  bool _chiusa = false;

  static const _attivi = {'accesso', 'pronta', 'occupata'};
  static const _lavoroInCorso = {'in_coda', 'in_corso'};

  String get stato => sessione?['stato'] as String? ?? 'nessuna';
  bool get pronta => stato == 'pronta';

  /// La sessione è aperta (accesso in corso, pronta o occupata).
  bool get attiva => _attivi.contains(stato);
  String? get canale => sessione?['canale'] as String?;
  bool get personale => canale == 'personale';

  /// 21/12/2026: nell'area riservata l'utente opera per conto di qualcuno («Stai operando per conto di …»).
  String? get perContoDi => (sessione?['per_conto_di'] as Map?)?['nome'] as String?;

  /// … ed è l'ente (codice fiscale del Profilo dell'ente): si può leggere l'elenco degli immobili dell'ente.
  bool get perContoDellEnte => (sessione?['per_conto_di'] as Map?)?['ente'] == true;

  /// Id del lavoro seguito.
  Object? get idLavoro => lavoro?['id'] ?? lavoro?['lavoro_id'];
  bool get lavoroInCorso => lavoro != null && _lavoroInCorso.contains(lavoro!['stato']);

  void _notifica() {
    if (!_chiusa) notifyListeners();
  }

  /// Rilegge la sessione e programma la prossima lettura (ogni 4 s durante l'accesso, ogni 20 s dopo).
  Future<void> aggiorna() async {
    if (!puoUsare || _chiusa) return;
    try {
      final s = await ap.visureAccesso();
      if (_chiusa) return;
      sessione = s;
      errore = null;
    } catch (e) {
      if (_chiusa) return;
      errore = '$e';
    }
    letta = true;
    _notifica();
    _programmaSessione();
  }

  void _programmaSessione() {
    _timerSessione?.cancel();
    if (_chiusa || !visibile || !attiva) return;
    _timerSessione = Timer(Duration(seconds: stato == 'accesso' ? 4 : 20), aggiorna);
  }

  /// Apre l'accesso sul [canale].
  Future<void> apri(String canale) async {
    sessione = await ap.apriAccessoVisure(canale);
    errore = null;
    letta = true;
    _notifica();
    _programmaSessione();
  }

  /// Esce dall'Agenzia e chiude la sessione.
  Future<void> esci() async {
    _timerSessione?.cancel();
    final r = await ap.esciVisure();
    if (sessione != null) sessione = {...sessione!, 'stato': r?['stato'] ?? 'chiusa'};
    _notifica();
  }

  /// La pagina è diventata visibile o nascosta: le interrogazioni si fermano e riprendono.
  void impostaVisibile(bool v) {
    if (visibile == v) return;
    visibile = v;
    if (v) {
      aggiorna();
      if (lavoroInCorso) _interrogaLavoro();
    } else {
      _timerSessione?.cancel();
      _timerLavoro?.cancel();
    }
    _notifica();
  }

  /// Segue il lavoro appena avviato ([avvio]: risposta di POST /visure/lavori).
  Future<void> segui(Map<String, dynamic> avvio) async {
    lavoro = {'stato': 'in_coda', 'fatti': 0, ...avvio};
    _notifica();
    await _interrogaLavoro();
  }

  /// Riprende l'ultimo lavoro dell'ente ancora in corso (rientrando nella pagina).
  Future<void> riprendi() async {
    if (lavoro != null || _chiusa) return;
    try {
      final lavori = await ap.lavoriVisure();
      final inCorso = lavori.where((l) => _lavoroInCorso.contains(l['stato'])).toList();
      if (inCorso.isEmpty || lavoro != null || _chiusa) return;
      lavoro = inCorso.first;
      _notifica();
      await _interrogaLavoro();
    } catch (_) {
      // l'elenco dei lavori è un aiuto: se non arriva si avvia un lavoro nuovo
    }
  }

  /// Interroga il lavoro (l'API archivia i file pronti) e, se è ancora in corso, riprova fra 3 s.
  Future<void> _interrogaLavoro() async {
    _timerLavoro?.cancel();
    final id = idLavoro;
    if (id == null || _chiusa) return;
    try {
      final r = await ap.lavoroVisure(id);
      if (_chiusa || idLavoro != id) return;
      lavoro = {...?lavoro, ...r};
    } catch (e) {
      if (_chiusa) return;
      lavoro = {...?lavoro, 'errore_interrogazione': '$e'};
    }
    _notifica();
    if (lavoroInCorso && visibile && !_chiusa) {
      _timerLavoro = Timer(const Duration(seconds: 3), _interrogaLavoro);
    } else if (!lavoroInCorso) {
      aggiorna(); // la sessione torna «pronta»
    }
  }

  /// Ferma il lavoro seguito.
  Future<void> ferma() async {
    final id = idLavoro;
    if (id == null) return;
    await ap.fermaLavoroVisure(id);
    await _interrogaLavoro();
  }

  /// Dimentica il lavoro concluso (per avviarne un altro con la scheda pulita).
  void chiudiLavoro() {
    if (lavoroInCorso) return;
    lavoro = null;
    _notifica();
  }

  @override
  void dispose() {
    _chiusa = true;
    _timerSessione?.cancel();
    _timerLavoro?.cancel();
    super.dispose();
  }
}

/// Barra con lo stato della sessione, visibile in tutte le schede di Visure: stato, canale, pagina e
/// scadenza.
class BarraSessioneVisure extends StatelessWidget {
  const BarraSessioneVisure({super.key, required this.sessione});

  final SessioneVisure sessione;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final s = sessione;
    final Color colore;
    final IconData icona;
    switch (s.stato) {
      case 'pronta':
        colore = Colors.green.shade700;
        icona = Icons.verified_user_outlined;
      case 'accesso':
      case 'occupata':
        colore = Colors.orange.shade800;
        icona = s.stato == 'accesso' ? Icons.login : Icons.downloading;
      case 'errore':
        colore = tema.colorScheme.error;
        icona = Icons.error_outline;
      default:
        colore = tema.colorScheme.onSurfaceVariant;
        icona = Icons.lock_outline;
    }
    final parti = <String>[
      if (!s.puoUsare)
        'Accesso all\'Agenzia: serve il permesso Usa'
      else
        'Sessione: ${statiSessioneVisure[s.stato] ?? s.stato}',
      if (s.attiva && s.canale != null) canaliVisure[s.canale] ?? s.canale!,
      if (s.attiva && s.perContoDi != null) 'per conto di ${s.perContoDi}',
      if (s.attiva && (s.sessione?['pagina'] ?? '').toString().isNotEmpty) '${s.sessione!['pagina']}',
      if (s.attiva && oraDa(s.sessione?['scade_il']) != null) 'scade alle ${oraDa(s.sessione!['scade_il'])}',
      if (s.lavoroInCorso) 'scarico in corso: ${s.lavoro!['fatti'] ?? 0} di ${s.lavoro!['totale'] ?? '?'}',
      if (!s.visibile) 'in pausa (pagina nascosta)',
    ];
    final messaggio = s.errore ?? (s.sessione?['messaggio'] as String?);
    return Semantics(
      liveRegion: true,
      container: true,
      child: Container(
        key: const ValueKey('barra-sessione-visure'),
        width: double.infinity,
        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
        color: tema.colorScheme.surfaceContainerLow,
        child: Wrap(spacing: 8, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
          Icon(icona, size: 18, color: colore),
          Text(parti.join(' · '), style: TextStyle(color: colore)),
          if (messaggio != null && messaggio.isNotEmpty)
            Text('— $messaggio', style: tema.textTheme.bodySmall?.copyWith(color: s.errore != null ? tema.colorScheme.error : null)),
        ]),
      ),
    );
  }
}
