import 'package:flutter/material.dart';

import '../stato/auth_state.dart';
import '../stato/configurazione_voci.dart';
import 'guida.dart';

/// AURA – colori dei pulsanti dei menu secondo permesso e configurazione (richiesta dell'utente
/// dell'8/12/2026, progettazione/aura_colori_voci.md). Un solo punto per i colori: li usano le
/// barre delle schede ([BarraSchede] in comuni.dart), il menu laterale (home_shell.dart) e la
/// matrice dei permessi (Amministrazione → Organizzazione → Gruppi), così i tre restano coerenti.
///
/// - «Usa»: il blu di sempre (nessun cambiamento: [ColoriVoci.usa] è il primario del tema);
/// - «Mostra» (sola consultazione): verde acceso [ColoriVoci.mostra];
/// - funzione non configurata: arancio [ColoriVoci.nonConfigurata], prima del permesso.
/// Le voci «Inattivo» restano nascoste; nella matrice dei Gruppi sono grigie ([ColoriVoci.inattivo]).
///
/// Contrasto (WCAG 2.1, testo normale AA = 4,5:1), calcolato sui fondi dell'app:
/// verde #0B7A35: 5,46 su bianco, 5,19 sulla superficie #F8F9FF, 4,93 su #F2F3F9;
/// arancio #A85200: 5,42 su bianco, 5,16 su #F8F9FF, 4,90 su #F2F3F9. Sulla pillola della voce
/// selezionata del menu (fondo tinto del colore stesso al 12%) le icone superano 3:1.
/// L'app non ha un tema scuro: se arriverà, servono le varianti chiare di questi colori.
class ColoriVoci {
  ColoriVoci._();

  /// Il primario del tema dell'app (ColorScheme.fromSeed(0xFF1F4E79), main.dart): il blu delle
  /// schede aperte di oggi. Un test controlla che coincidano.
  static const usa = Color(0xFF35618E);
  static const mostra = Color(0xFF0B7A35);
  static const nonConfigurata = Color(0xFFA85200);
  static const inattivo = Color(0xFF757575);
}

/// Lo stato di un pulsante di menu (scheda o voce principale).
enum StatoPulsante { usa, mostra, nonConfigurata }

/// Il colore del testo, dell'icona e del bordo per lo stato; null per «Usa»: il pulsante resta
/// com'è oggi (blu quando è aperto, grigio-blu quando non lo è).
Color? colorePulsante(StatoPulsante stato) => switch (stato) {
      StatoPulsante.usa => null,
      StatoPulsante.mostra => ColoriVoci.mostra,
      StatoPulsante.nonConfigurata => ColoriVoci.nonConfigurata,
    };

/// Stato della voce [chiave] di vociMenu (scheda, o principale senza schede) per [utente]:
/// non configurata prima di tutto, poi il permesso. Senza utente (test delle pagine): «Usa».
StatoPulsante statoVoce(Utente? utente, String chiave, {ConfigurazioneVoci? configurazione}) {
  final c = configurazione ?? ConfigurazioneVoci.istanza;
  if (!c.configurata(chiave)) return StatoPulsante.nonConfigurata;
  if (utente == null) return StatoPulsante.usa;
  return utente.permessoVoce(chiave) == 'mostra' ? StatoPulsante.mostra : StatoPulsante.usa;
}

/// Le schede della voce principale [chiave] che l'utente vede.
List<VocePermessi> _schedeVisibili(Utente? utente, String chiave) =>
    [for (final s in schedeDi(chiave)) if (utente == null || utente.vedeVoce(s.chiave)) s];

/// Stato della voce principale [chiave] del menu laterale. Arancio se è non configurata la voce
/// stessa (o, per una voce con schede, tutte le schede che l'utente vede: la voce non serve a
/// niente); NON se lo è solo qualche scheda ([qualcheSchedaNonConfigurata]: un piccolo segno).
/// Verde se l'utente ha al massimo «Mostra» sulle schede che vede, blu se ha «Usa» su almeno una.
/// L'amministratore ha «Usa» ovunque.
StatoPulsante statoPrincipale(Utente? utente, String chiave, {ConfigurazioneVoci? configurazione}) {
  final c = configurazione ?? ConfigurazioneVoci.istanza;
  final schede = _schedeVisibili(utente, chiave);
  if (schede.isEmpty) return statoVoce(utente, chiave, configurazione: c);
  if (!c.configurata(chiave) || schede.every((s) => !c.configurata(s.chiave))) return StatoPulsante.nonConfigurata;
  if (utente == null) return StatoPulsante.usa;
  return schede.any((s) => utente.permessoVoce(s.chiave) == 'usa') ? StatoPulsante.usa : StatoPulsante.mostra;
}

/// Qualche scheda visibile della voce principale [chiave] non è configurata, ma la voce sì: il
/// menu laterale mette un puntino arancio sull'icona.
bool qualcheSchedaNonConfigurata(Utente? utente, String chiave, {ConfigurazioneVoci? configurazione}) {
  final c = configurazione ?? ConfigurazioneVoci.istanza;
  return statoPrincipale(utente, chiave, configurazione: c) != StatoPulsante.nonConfigurata &&
      _schedeVisibili(utente, chiave).any((s) => !c.configurata(s.chiave));
}

/// La prima riga del «?» di un pulsante.
String rigaStato(StatoPulsante stato) => switch (stato) {
      StatoPulsante.usa => 'Stato: puoi usare questa funzione',
      StatoPulsante.mostra => 'Stato: sola consultazione (permesso Mostra)',
      StatoPulsante.nonConfigurata => 'Stato: funzione non ancora configurata',
    };

/// I paragrafi di stato del «?» della voce [chiave] (scheda o principale): la riga di stato e,
/// per una funzione non configurata, che cosa configurare e dove (amministratore) o «chiedi
/// all'amministratore». All'amministratore si dicono anche le parti che mancano a una
/// funzione che va (limitazioni).
List<String> paragrafiStato(Utente? utente, String chiave, {ConfigurazioneVoci? configurazione, bool principale = false}) {
  final c = configurazione ?? ConfigurazioneVoci.istanza;
  final stato = principale
      ? statoPrincipale(utente, chiave, configurazione: c)
      : statoVoce(utente, chiave, configurazione: c);
  final amministratore = utente?.isAdmin ?? false;
  String elenco(List<RequisitoVoce> r) => [for (final x in r) '• ${x.cosa}: ${x.dove}'].join('\n');
  // per una principale: i requisiti suoi e delle schede che l'utente vede
  final chiavi = [chiave, if (principale) for (final s in _schedeVisibili(utente, chiave)) s.chiave];
  final mancanti = [for (final k in chiavi) ...?c.di(k)?.mancanti];
  final limitazioni = [for (final k in chiavi) ...?c.di(k)?.limitazioni];
  return [
    rigaStato(stato),
    if (stato == StatoPulsante.nonConfigurata && amministratore && mancanti.isNotEmpty)
      'Da configurare:\n${elenco(mancanti)}',
    if (stato == StatoPulsante.nonConfigurata && !amministratore) 'Chiedi all\'amministratore di configurarla.',
    if (stato != StatoPulsante.nonConfigurata && principale && amministratore && mancanti.isNotEmpty)
      'Alcune schede non sono configurate:\n${elenco(mancanti)}',
    if (amministratore && limitazioni.isNotEmpty) 'Funziona, ma per alcune parti serve ancora:\n${elenco(limitazioni)}',
  ];
}

/// La [guida] con in testa i paragrafi di stato della voce [chiave].
Guida conStato(Guida guida, Utente? utente, String chiave, {ConfigurazioneVoci? configurazione, bool principale = false}) =>
    Guida(guida.titolo, [
      ...paragrafiStato(utente, chiave, configurazione: configurazione, principale: principale),
      ...guida.paragrafi,
    ]);
