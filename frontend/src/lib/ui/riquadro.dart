import 'package:flutter/widgets.dart';

/// Un riquadro di home_shell.dart che si apre a destra sopra la pagina (Chat AI, Procedure): se è aperto, da che altezza
/// comincia e se il suo pulsante sta nella barra delle schede della pagina o in quella con il nome della voce.
class StatoRiquadro extends ChangeNotifier {
  StatoRiquadro({GlobalKey? area}) : area = area ?? GlobalKey();

  bool aperta = false;

  /// Dove comincia il riquadro nell'area della pagina: sotto la barra con il pulsante.
  double alto = 0;

  /// Area della pagina (lo Stack di home_shell.dart): da lì si misura [alto].
  final GlobalKey area;

  /// L'altro riquadro: se ne vede uno alla volta, aprendo questo si chiude.
  StatoRiquadro? altro;

  bool _chiusa = false;
  bool get chiusa => _chiusa;

  final _pulsanti = <Object>{};
  int _pagine = 1;
  bool _inBarra = false;
  bool _programmato = false;

  /// Il pulsante è nella barra delle schede della pagina; altrimenti (Home, pagine di dettaglio aperte sopra) lo
  /// mostra la barra con il nome della voce, in alto.
  bool get inBarra => _inBarra;

  void registra(Object pulsante) => _cambia(() => _pulsanti.add(pulsante));
  void togli(Object pulsante) => _cambia(() => _pulsanti.remove(pulsante));

  /// Quante pagine sono aperte una sopra l'altra nell'area dei contenuti.
  void pagineAperte(int n) => _cambia(() => _pagine = n);

  /// Le barre nascono e muoiono mentre Flutter costruisce la pagina: si avvisa una volta sola, a pagina finita.
  void _cambia(VoidCallback f) {
    f();
    if (_programmato || _chiusa) return;
    _programmato = true;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      _programmato = false;
      final ora = _pulsanti.isNotEmpty && _pagine <= 1;
      if (ora == _inBarra) return;
      _inBarra = ora;
      avvisa();
    });
    WidgetsBinding.instance.ensureVisualUpdate();
  }

  void misura(RenderBox pulsante) {
    final box = area.currentContext?.findRenderObject();
    if (box is! RenderBox || !pulsante.attached || !box.attached) return;
    final y = pulsante.localToGlobal(Offset(0, pulsante.size.height)).dy - box.localToGlobal(Offset.zero).dy;
    final nuovo = y.clamp(0.0, box.size.height / 2);
    if ((nuovo - alto).abs() < 0.5) return;
    alto = nuovo;
    if (aperta) avvisa();
  }

  @protected
  void avvisa() {
    if (!_chiusa) notifyListeners();
  }

  void apri() {
    altro?.chiudi();
    if (aperta) return;
    aperta = true;
    avvisa();
  }

  void apriOChiudi() => aperta ? chiudi() : apri();

  void chiudi() {
    if (!aperta) return;
    aperta = false;
    avvisa();
  }

  @override
  void dispose() {
    _chiusa = true;
    super.dispose();
  }
}
