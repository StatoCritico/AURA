import 'package:flutter/widgets.dart';

/// Icone disegnate per AURA (frontend/icone/genera.py), dove il carattere Material non ne ha una adatta.
abstract final class IconeAura {
  /// Frecce che escono verso destra da un punto: Procedimento → Collegamenti.
  static const collegamenti = IconData(0xe000, fontFamily: 'IconeAura');

  /// Tre punti a triangolo con frecce nei due versi: Energia → CER.
  static const cer = IconData(0xe001, fontFamily: 'IconeAura');

  /// Walkie-talkie: Chat AI.
  static const walkieTalkie = IconData(0xe002, fontFamily: 'IconeAura');
}
