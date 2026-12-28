import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:provider/provider.dart';

import 'api/api_client.dart';
import 'config.dart';
import 'stato/auth_state.dart';
import 'stato/percorso.dart';
import 'ui/cambio_password_page.dart';
import 'ui/home_shell.dart';
import 'ui/login_page.dart';
import 'ui/logo_ente.dart';
import 'ui/pubblico/accessibile.dart';
import 'ui/pubblico/mappatura_pubblica.dart';
import 'ui/pubblico/procedimenti_pubblici.dart';
import 'ui/secondo_fattore.dart';
import 'util/indirizzo.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  await Config.carica();
  final api = ApiClient(Config.apiUrl);
  // pagine pubbliche (link dal sito dell'ente): si aprono senza accesso
  final percorso = Uri.base.path.replaceFirst(RegExp(r'/+$'), '');
  final Widget? pubblica = switch (percorso) {
    percorsoMappaturaPubblica => const MappaturaPubblicaPage(),
    percorsoProcedimentiPubblici => const ProcedimentiPubbliciPage(),
    _ => null,
  };
  // collegamento a una pagina di AURA (stato/percorso.dart): si apre dopo l'accesso
  if (Arrivo.leggi(Uri.base.toString()) != null) ricordaArrivo(Uri.base.toString());
  // pagine per i cittadini: albero di accessibilità sempre attivo per i lettori di schermo
  if (pubblica != null) attivaAccessibilita();
  runApp(MultiProvider(
    providers: [
      Provider<ApiClient>.value(value: api),
      ChangeNotifierProvider(create: (_) {
        final auth = AuthState(api);
        if (pubblica == null) auth.avvia();
        return auth;
      }),
    ],
    child: AttiPaApp(pubblica: pubblica),
  ));
}

/// Tema dell'app (AttiPaApp).
ThemeData temaApp() {
  final tema = ColorScheme.fromSeed(seedColor: const Color(0xFF1F4E79));
  return ThemeData(
    colorScheme: tema,
    fontFamily: 'Roboto',
    // frecce, spunte e altri simboli che Roboto non ha: senza riserva Flutter li chiede a un sito esterno, vietato dalla CSP
    fontFamilyFallback: const ['SimboliAura'],
    useMaterial3: true,
    // righe degli elenchi e altre voci cliccabili: al passaggio del mouse si evidenziano
    // con un colore pieno, che copre il logo di sfondo (il testo resta sopra)
    hoverColor: Color.alphaBlend(tema.primary.withValues(alpha: 0.16), tema.surface),
    inputDecorationTheme: const InputDecorationTheme(border: OutlineInputBorder()),
    cardTheme: const CardThemeData(elevation: 0.5),
    // barre di scorrimento sempre visibili (cursore e binario), anche per le tabelle
    // (DataTable) di Admin, Anticorruzione, Performance e Ricerche: si vede che c'è altro
    scrollbarTheme: const ScrollbarThemeData(
      thumbVisibility: WidgetStatePropertyAll(true),
      trackVisibility: WidgetStatePropertyAll(true),
    ),
    // fondo con il logo dell'ente sotto ogni pagina (TransizioneConSfondo): gli Scaffold
    // sono trasparenti
    scaffoldBackgroundColor: Colors.transparent,
    pageTransitionsTheme: PageTransitionsTheme(builders: {
      for (final piattaforma in TargetPlatform.values) piattaforma: const TransizioneConSfondo(),
    }),
  );
}

class AttiPaApp extends StatelessWidget {
  const AttiPaApp({super.key, this.pubblica});

  final Widget? pubblica; // pagina pubblica (mappatura, procedimenti) al posto dell'app

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: pubblica == null ? 'AURA' : 'Amministrazione trasparente',
      debugShowCheckedModeBanner: false,
      theme: temaApp(),
      locale: const Locale('it'),
      supportedLocales: const [Locale('it')],
      localizationsDelegates: const [
        GlobalMaterialLocalizations.delegate,
        GlobalWidgetsLocalizations.delegate,
        GlobalCupertinoLocalizations.delegate,
      ],
      home: pubblica ?? const _Radice(),
    );
  }
}

class _Radice extends StatelessWidget {
  const _Radice();

  @override
  Widget build(BuildContext context) {
    final auth = context.watch<AuthState>();
    return switch (auth.stato) {
      StatoAuth.verifica => const Scaffold(body: Center(child: CircularProgressIndicator())),
      StatoAuth.anonimo => const LoginPage(),
      StatoAuth.secondoFattore => const SecondoFattorePage(), // AURA S1: amministratori
      StatoAuth.autenticato =>
        auth.utente!.cambioPassword ? const CambioPasswordPage() : HomeShell(utente: auth.utente!),
    };
  }
}
