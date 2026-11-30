import 'dart:js_interop';
import 'dart:ui_web' as ui_web;

import 'package:flutter/material.dart';
import 'package:web/web.dart' as web;

import 'vista_mappa_comune.dart';

/// Mappa del Patrimonio: la pagina statica mappa3d/index.html (MapLibre GL, codice ripreso da
/// EuGEnio) in un iframe della stessa origine, con una policy di sicurezza propria (location
/// /mappa3d/ di nginx). Si parla con postMessage, come l'editor della trasparenza.
class VistaMappa extends StatefulWidget {
  const VistaMappa({super.key, required this.controllo});

  final ControlloVistaMappa controllo;

  @override
  State<VistaMappa> createState() => _VistaMappaState();
}

class _VistaMappaState extends State<VistaMappa> {
  static int _contatore = 0;
  late final String _tipoVista = 'patrimonio-mappa3d-${_contatore++}';
  late final JSFunction _ascolto = _messaggio.toJS;
  web.HTMLIFrameElement? _iframe;

  @override
  void initState() {
    super.initState();
    ui_web.platformViewRegistry.registerViewFactory(_tipoVista, (int _) {
      return _iframe = web.HTMLIFrameElement()
        ..src = 'mappa3d/index.html'
        ..title = 'Mappa delle sedi del Patrimonio'
        ..style.border = 'none'
        ..style.width = '100%'
        ..style.height = '100%';
    });
    web.window.addEventListener('message', _ascolto);
    widget.controllo.mittente = _invia;
  }

  @override
  void didUpdateWidget(VistaMappa vecchio) {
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
    // solo i messaggi della mappa di questo widget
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
