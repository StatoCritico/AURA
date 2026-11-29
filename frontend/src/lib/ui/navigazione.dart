import 'package:flutter/material.dart';

import 'bozze/bozza_editor_page.dart';
import 'bozze/nuovo_atto.dart';

/// Passaggi tra le aree di AURA senza dipendenze incrociate tra le pagine.
///
/// Versione minima dell'area Atti: se l'area Contratti ne fornisce una più completa, si tiene
/// quella e si conserva `apriCreaAtto` con questa firma.
///
/// [chiaveNavigatore] va assegnata al `navigatorKey` di MaterialApp (main.dart, coordinatore):
/// serve solo quando si chiama [apriCreaAtto] senza un BuildContext.
class NavigazioneAura {
  NavigazioneAura._();

  static final GlobalKey<NavigatorState> chiaveNavigatore = GlobalKey<NavigatorState>();

  /// Ingresso da Contratti: "Nuovo atto" con il contratto preimpostato (si sceglie poi modello,
  /// fase e codice); creato l'atto si apre l'editor. Restituisce l'id dell'atto o null.
  static Future<String?> apriCreaAtto(String? contrattoId, {BuildContext? context}) async {
    final ctx = context ?? chiaveNavigatore.currentContext;
    if (ctx == null || !ctx.mounted) return null;
    final atto = await creaNuovoAtto(ctx, contrattoId: contrattoId);
    if (atto == null || !ctx.mounted) return null;
    final id = atto['id'] as String;
    await Navigator.of(ctx).push(MaterialPageRoute(builder: (_) => BozzaEditorPage(bozzaId: id)));
    return id;
  }
}
