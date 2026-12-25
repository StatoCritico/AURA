import 'dart:js_interop';
import 'dart:ui_web' as ui_web;

import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;

import 'vista_bim_comune.dart';

/// Il visualizzatore dei modelli: la pagina /bim3d/index.html del servizio `bim` in un iframe della stessa origine
/// (nginx la inoltra, con la sua policy di sicurezza). Si parla con postMessage, come la mappa del Patrimonio.
class VistaBim extends StatefulWidget {
  const VistaBim({super.key, required this.controllo});

  final ControlloVistaBim controllo;

  @override
  State<VistaBim> createState() => _VistaBimState();
}

class _VistaBimState extends State<VistaBim> {
  static int _contatore = 0;
  late final String _tipoVista = 'bim3d-${_contatore++}';
  late final JSFunction _ascolto = _messaggio.toJS;
  web.HTMLIFrameElement? _iframe;

  @override
  void initState() {
    super.initState();
    ui_web.platformViewRegistry.registerViewFactory(_tipoVista, (int _) {
      return _iframe = web.HTMLIFrameElement()
        ..src = 'bim3d/index.html'
        ..title = 'Visualizzatore dei modelli BIM'
        ..allow = 'fullscreen'
        ..style.border = 'none'
        ..style.width = '100%'
        ..style.height = '100%';
    });
    web.window.addEventListener('message', _ascolto);
    widget.controllo.mittente = _invia;
  }

  @override
  void didUpdateWidget(VistaBim vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.controllo != widget.controllo) {
      vecchio.controllo.mittente = null;
      widget.controllo.mittente = _invia;
    }
  }

  @override
  void dispose() {
    web.window.removeEventListener('message', _ascolto);
    widget.controllo.mittente = null;
    super.dispose();
  }

  void _invia(Map<String, Object?> messaggio) =>
      _iframe?.contentWindow?.postMessage(messaggio.jsify(), web.window.location.origin.toJS);

  void _messaggio(web.MessageEvent evento) {
    // solo i messaggi del visualizzatore di questo widget
    final finestra = _iframe?.contentWindow;
    if (finestra == null || evento.origin != web.window.location.origin) return;
    if (!evento.source.strictEquals(finestra).toDart) return;
    final dati = evento.data.dartify();
    if (dati is! Map) return;
    widget.controllo.ricevi(dati.map((k, v) => MapEntry('$k', v)));
  }

  @override
  Widget build(BuildContext context) => HtmlElementView(viewType: _tipoVista);
}
