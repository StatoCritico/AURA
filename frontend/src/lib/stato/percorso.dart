import 'dart:async';

import 'package:flutter/material.dart';

import '../ui/pagina_aperta.dart';
import '../util/indirizzo.dart';

/// Un indirizzo per ogni voce, sottomenu e scheda di AURA (28/12/2026), da mettere nelle e-mail:
///
///     https://aura.ente.it/vai/patrimonio/sedi/terreni
///     https://aura.ente.it/vai/manutenzione/impianti-elettrici/ascensori
///     https://aura.ente.it/vai/patrimonio/sedi/immobili?id=12        (la scheda della riga 12)
///
/// Il primo pezzo è la chiave della voce, gli altri sono le etichette delle schede ([pezzoPercorso]). Non c'è un elenco da
/// tenere aggiornato: ogni barra di schede si iscrive da sola ([BarraNelPercorso], dentro BarraSchede e BarraSecondaria) e
/// riconosce il pezzo che la riguarda, quindi una scheda nuova ha subito il suo indirizzo. Lo stesso lato server:
/// common/collegamenti.py.

/// «Prev. incendi» → «prev-incendi», «Attività soggette» → «attivita-soggette» (uguale a `pezzo` in common/collegamenti.py).
String pezzoPercorso(String etichetta) {
  const da = 'àáâäèéêëìíîïòóôöùúûüç', a = 'aaaaeeeeiiiioooouuuuc';
  final b = StringBuffer();
  // «Modelli di atto (12)»: il conteggio cambia, l'indirizzo no
  for (final c in etichetta.replaceFirst(RegExp(r'\s*\(\d+\)$'), '').toLowerCase().split('')) {
    final i = da.indexOf(c);
    b.write(i < 0 ? c : a[i]);
  }
  return b.toString().replaceAll(RegExp('[^a-z0-9]+'), '-').replaceAll(RegExp(r'^-+|-+$'), '');
}

/// Una pagina chiesta con un indirizzo.
class Arrivo {
  const Arrivo(this.voce, this.pezzi, this.id, {this.oggetto});

  final String voce;
  final List<String> pezzi;
  final int? id;

  /// Quello che apre la pagina della voce, quando non è la riga di una tabella: una segnalazione o un'approvazione del BIM.
  final String? oggetto;

  static const radice = '/vai/';

  /// Null se [percorso] non è un indirizzo di AURA. Valgono anche le forme delle vecchie e-mail, `/#/contratti`, `/#affitti` e
  /// `/#bim/Cantiere%20e%20BCF?oggetto=…`.
  static Arrivo? leggi(String percorso) {
    var u = Uri.tryParse(percorso);
    if (u == null) return null;
    var dove = u.path;
    if (!dove.startsWith(radice)) {
      final f = u.fragment;
      if (!RegExp(r'^/?[a-z]').hasMatch(f)) return null;
      u = Uri.tryParse(f);
      if (u == null || u.hasScheme || u.hasAuthority) return null;
      dove = '${radice.substring(0, radice.length - 1)}${u.path.startsWith('/') ? '' : '/'}${u.path}';
    }
    try {
      final pezzi = [for (final p in dove.substring(radice.length).split('/')) if (p.isNotEmpty) pezzoPercorso(Uri.decodeComponent(p))];
      if (pezzi.isEmpty) return null;
      final oggetto = u.queryParameters['oggetto'] ?? '';
      return Arrivo(pezzi.first, pezzi.sublist(1), int.tryParse(u.queryParameters['id'] ?? ''), oggetto: oggetto.isEmpty ? null : oggetto);
    } catch (_) {
      return null; // caratteri codificati male: si apre la Home
    }
  }
}

/// Chi sa aprire la scheda di una riga (le tabelle): [apri] dice se la riga c'è.
class _Apritore {
  _Apritore(this.profondita, this.apri);

  final int profondita;
  final bool Function(int id) apri;
  int? aperta;
}

class _Barra {
  _Barra(this.profondita, this.controller);

  final int profondita;
  final TabController controller;
  List<String> pezzi = const [];
  ValueChanged<int>? onTap;
}

/// Dove si è e dove si deve arrivare. Le barre delle schede e le tabelle montate si iscrivono; home_shell.dart apre la voce.
class PercorsoAura extends ChangeNotifier {
  PercorsoAura._();

  static final istanza = PercorsoAura._();

  String? _voce;
  final _barre = <_Barra>[];
  final _apritori = <_Apritore>[];
  List<String> _attesa = const [];
  final _usate = <TabController>{};
  int? _id;
  Timer? _scadenza;
  bool _inProgramma = false;
  String _scritto = '';

  /// Che cosa non si è trovato, quando un collegamento non arriva in fondo.
  ValueChanged<String>? suMancante;

  bool get inViaggio => _attesa.isNotEmpty || _id != null;

  /// La voce del menu aperta; con [arrivo] restano da aprire le sue schede.
  void entra(String voce, {Arrivo? arrivo}) {
    _voce = voce;
    _usate.clear();
    _attesa = arrivo?.pezzi ?? const [];
    _id = arrivo?.id;
    _scadenza?.cancel();
    _scadenza = !inViaggio ? null : Timer(const Duration(seconds: 20), _rinuncia);
    programma();
  }

  void _rinuncia() {
    final manca = _attesa.isNotEmpty ? 'la scheda «${_attesa.join(' / ')}»' : 'la riga $_id';
    ferma();
    suMancante?.call(manca);
  }

  /// Chi apre le voci del menu (home_shell.dart).
  ValueChanged<Arrivo>? suArrivo;

  /// Va a una pagina di un'altra voce, con la scheda di una riga.
  void vai(Arrivo a) => suArrivo?.call(a);

  /// L'utente ha preso il comando (un clic su una scheda) o si esce: quello che manca non si cerca più.
  void ferma() {
    _attesa = const [];
    _id = null;
    _scadenza?.cancel();
    _scadenza = null;
  }

  /// All'uscita dall'app.
  void esci() {
    ferma();
    _voce = null;
    _scritto = '';
    scriviIndirizzo('/');
  }

  void programma() {
    if (_inProgramma || _voce == null) return;
    _inProgramma = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _inProgramma = false;
      _passo();
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  void _passo() {
    var mosso = false;
    while (_attesa.isNotEmpty) {
      final trovata = [..._barre]..sort((a, b) => a.profondita - b.profondita);
      final b = trovata.where((b) => !_usate.contains(b.controller) && b.pezzi.contains(_attesa.first)).firstOrNull;
      if (b == null) break;
      final i = b.pezzi.indexOf(_attesa.first);
      _attesa = _attesa.sublist(1);
      _usate.add(b.controller);
      mosso = true;
      if (b.controller.index != i) {
        b.controller.animateTo(i);
        b.onTap?.call(i);
      }
    }
    if (mosso) {
      if (!inViaggio) ferma();
      return programma(); // le schede appena aperte si iscrivono nel prossimo fotogramma
    }
    final id = _id;
    if (id != null) {
      for (final a in [..._apritori]..sort((a, b) => a.profondita - b.profondita)) {
        if (!a.apri(id)) continue;
        _id = null;
        if (!inViaggio) ferma();
        return programma();
      }
    }
    if (!inViaggio && percorso != _scritto) {
      _scritto = percorso;
      scriviIndirizzo(percorso);
      notifyListeners();
    }
  }

  /// L'indirizzo della pagina a video, senza il nome del server.
  String get percorso {
    final voce = _voce;
    if (voce == null) return '/';
    final viste = <TabController>{};
    final barre = [for (final b in [..._barre]..sort((a, b) => a.profondita - b.profondita)) if (viste.add(b.controller)) b];
    final pezzi = [for (final b in barre) if (b.controller.index < b.pezzi.length) b.pezzi[b.controller.index]];
    if (voce == 'home' && (pezzi.isEmpty || pezzi.first == voce)) return '/'; // la scheda «Home» è la radice
    final aperte = [for (final a in _apritori) if (a.aperta != null) a]..sort((a, b) => a.profondita - b.profondita);
    return '${Arrivo.radice}${[pezzoPercorso(voce), ...pezzi].join('/')}${aperte.isEmpty ? '' : '?id=${aperte.first.aperta}'}';
  }

  /// I pezzi della barra numero [livello] (0: le schede della voce); vuoto se non c'è.
  List<String> sorelle(int livello) {
    final viste = <TabController>{};
    final barre = [for (final b in [..._barre]..sort((a, b) => a.profondita - b.profondita)) if (viste.add(b.controller)) b];
    return livello < barre.length ? barre[livello].pezzi : const [];
  }

  /// Le righe di una tabella in [context] hanno un indirizzo: è nella pagina e non dentro la scheda di un'altra riga.
  bool collegabile(BuildContext context) => _profondita(context) != null && _apritori.every((a) => a.aperta == null);

  /// L'indirizzo completo; con [id] quello della scheda di una riga della tabella a video.
  String indirizzo({int? id}) => '$origineApp${id == null ? percorso : '${percorso.split('?').first}?id=$id'}';
}

/// Le profondità nell'albero danno l'ordine dei pezzi. Contano solo le pagine della voce aperta, non le finestre sopra.
int? _profondita(BuildContext context) =>
    (ModalRoute.of(context)?.isFirst ?? true) && context.getInheritedWidgetOfExactType<NelPercorso>() != null
        ? (context as Element).depth
        : null;

/// Segna il contenuto della voce aperta (home_shell.dart): fuori da qui barre e tabelle non hanno un indirizzo.
class NelPercorso extends InheritedWidget {
  const NelPercorso({super.key, required super.child});

  @override
  bool updateShouldNotify(NelPercorso oldWidget) => false;
}

/// Mette una barra di schede nel percorso. [controller] null: il [DefaultTabController] della pagina.
class BarraNelPercorso extends StatefulWidget {
  const BarraNelPercorso({super.key, required this.nomi, this.controller, this.onTap, required this.child});

  final List<String> nomi;
  final TabController? controller;
  final ValueChanged<int>? onTap;
  final Widget child;

  @override
  State<BarraNelPercorso> createState() => _BarraNelPercorsoState();
}

class _BarraNelPercorsoState extends State<BarraNelPercorso> {
  _Barra? _barra;

  void _iscrivi() {
    final p = widget.nomi.isEmpty ? null : _profondita(context);
    final c = p == null ? null : widget.controller ?? DefaultTabController.maybeOf(context);
    if (c != _barra?.controller) {
      _togli();
      if (c != null) {
        _barra = _Barra(p!, c);
        c.addListener(PercorsoAura.istanza.programma);
        PercorsoAura.istanza._barre.add(_barra!);
      }
    }
    _barra
      ?..pezzi = [for (final n in widget.nomi) pezzoPercorso(n)]
      ..onTap = widget.onTap;
    if (_barra != null) PercorsoAura.istanza.programma();
  }

  void _togli() {
    final b = _barra;
    if (b == null) return;
    b.controller.removeListener(PercorsoAura.istanza.programma);
    PercorsoAura.istanza._barre.remove(b);
    PercorsoAura.istanza.programma();
    _barra = null;
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _iscrivi();
  }

  @override
  void didUpdateWidget(BarraNelPercorso vecchio) {
    super.didUpdateWidget(vecchio);
    _iscrivi();
  }

  @override
  void dispose() {
    _togli();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => Listener(
        behavior: HitTestBehavior.translucent,
        // chi sceglie una scheda ha preso il comando; un clic a vuoto mentre la pagina si carica invece non conta
        onPointerDown: (_) => PercorsoAura.istanza.ferma(),
        // la stessa barra dice anche quale pagina è aperta alle procedure guidate (ui/pagina_aperta.dart)
        child: widget.nomi.isEmpty ? widget.child : SegnaSchede(etichette: widget.nomi, controller: widget.controller, onTap: widget.onTap, child: widget.child),
      );
}

/// Una tabella le cui righe hanno una scheda: [apri] apre quella con l'id (falso se non c'è), [aperta] è quella a video.
/// [pronta] falso: le righe si stanno ancora caricando.
class SchedaNelPercorso extends StatefulWidget {
  const SchedaNelPercorso({super.key, required this.apri, required this.aperta, this.pronta = true, required this.child});

  final bool Function(int id) apri;
  final int? aperta;
  final bool pronta;
  final Widget child;

  @override
  State<SchedaNelPercorso> createState() => _SchedaNelPercorsoState();
}

class _SchedaNelPercorsoState extends State<SchedaNelPercorso> {
  _Apritore? _apritore;

  void _iscrivi() {
    final p = _apritore == null ? _profondita(context) : null;
    if (p != null) {
      _apritore = _Apritore(p, (id) => mounted && widget.pronta && widget.apri(id));
      PercorsoAura.istanza._apritori.add(_apritore!);
    }
    _apritore?.aperta = widget.aperta;
    if (_apritore != null) PercorsoAura.istanza.programma();
  }

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    _iscrivi();
  }

  @override
  void didUpdateWidget(SchedaNelPercorso vecchio) {
    super.didUpdateWidget(vecchio);
    _iscrivi();
  }

  @override
  void dispose() {
    if (PercorsoAura.istanza._apritori.remove(_apritore)) PercorsoAura.istanza.programma();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
