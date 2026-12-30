import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/widgets.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../pagina_aperta.dart';
import '../riquadro.dart';
import 'modelli.dart';

/// AURA – procedure guidate (26/12/2026, progettazione/aura_macro.md): il riquadro a destra come quello della Chat AI, con le
/// procedure della pagina aperta e l'esecuzione passo per passo. Sta in home_shell.dart: la procedura continua cambiando voce
/// del menu, ed è proprio lei a cambiarla (`apri`). L'interprete è sul server: qui si chiede di andare avanti (`avanza`) finché non
/// serve una risposta dell'utente.
class StatoProcedure extends StatoRiquadro {
  StatoProcedure({super.area});

  /// La pagina aperta, sottoschede comprese.
  final pagina = StatoPagina();

  /// Apre una pagina (`apri "…"`): lo fa home_shell.dart. false: non si può (permesso, scheda che non c'è).
  Future<bool> Function(String pagina)? suApri;

  /// La procedura è finita (o si è fermata) dopo aver scritto dei dati: la pagina sotto si rilegge. false: non si può adesso
  /// (dettaglio aperto, modifiche non salvate) e l'utente la aggiorna quando vuole.
  Future<bool> Function()? suScritto;

  /// L'esecuzione aperta nel riquadro.
  EsecuzioneMacro? esecuzione;

  /// La procedura scelta, prima di avviarla (dalla Chat AI con i valori proposti, o dall'elenco).
  ProceduraProposta? scelta;

  /// Si aspetta il server.
  bool lavora = false;

  /// L'ultima richiesta all'API non è riuscita (rete, risposta rifiutata).
  String? errore;

  /// L'errore viene dal server che non risponde: la procedura si può riprendere da dove era.
  bool interrotta = false;

  /// Una pagina chiesta dalla macro non si è aperta.
  final paginaMancante = <String>{};

  /// Ci sono dati nuovi ma la pagina non si è potuta aggiornare da sola.
  bool daAggiornare = false;
  bool _scritto = false;
  int _giro = 0;

  bool get occupata => esecuzione != null && !esecuzione!.finita;

  // --- elenchi ----------------------------------------------------------------------------------

  final _elenchi = <String, Future<List<ProceduraGuidata>>>{};

  /// Le procedure della [chiave] (null: tutte quelle che l'utente può vedere). Restano in memoria fino a [dimentica].
  Future<List<ProceduraGuidata>> procedure(ApiClient api, [String? chiave]) => _elenchi[chiave ?? ''] ??= _leggi(api, chiave);

  Future<List<ProceduraGuidata>> _leggi(ApiClient api, String? chiave) async {
    try {
      final r = await api.get('$apiMacro/procedure', query: chiave == null ? null : {'pagina': chiave});
      final elenco = r is Map ? r['procedure'] : r;
      return [for (final p in elenco is List ? elenco : const []) if (p is Map) ProceduraGuidata.daJson(Map<String, dynamic>.from(p))];
    } catch (_) {
      _elenchi.remove(chiave ?? ''); // si riprova alla prossima apertura
      rethrow;
    }
  }

  /// Le macro sono cambiate (Strumenti → Macro).
  void dimentica() {
    _elenchi.clear();
    avvisa();
  }

  /// Quante procedure deve offrire una pagina: sotto, si aggiungono quelle della voce che la contiene.
  static const minime = 3;

  /// Le procedure della [pagina] aperta, con un gruppo per livello: la sottoscheda e, se sono poche, la scheda e la voce.
  Future<List<({String chiave, List<ProceduraGuidata> procedure})>> diPagina(ApiClient api, PaginaAperta pagina) async {
    final gruppi = <({String chiave, List<ProceduraGuidata> procedure})>[];
    final viste = <String>{};
    for (final livello in pagina.livelli) {
      // l'API risale da sé alla scheda che contiene una sottoscheda senza procedure: qui si tengono solo quelle del livello
      final elenchi = await Future.wait([
        for (final k in livello) procedure(api, k).then((e) => [for (final p in e) if (p.pagine.isEmpty || p.pagine.contains(k)) p]),
      ]);
      final nuove = [for (final e in elenchi) for (final p in e) if (viste.add(p.codice)) p];
      if (nuove.isNotEmpty) gruppi.add((chiave: livello.first, procedure: nuove));
      if (viste.length >= minime) break;
    }
    return gruppi;
  }

  Future<List<EsecuzioneMacro>> esecuzioni(ApiClient api) async {
    final r = await api.get('$apiMacro/esecuzioni');
    final elenco = r is Map ? r['esecuzioni'] : r;
    return [for (final e in elenco is List ? elenco : const []) if (e is Map) EsecuzioneMacro.daJson(Map<String, dynamic>.from(e))];
  }

  // --- avvio e ripresa ----------------------------------------------------------------------------

  /// Mostra la procedura [p] pronta da avviare: la avvia l'utente.
  void proponi(ProceduraProposta p) {
    scelta = p;
    apri();
    avvisa();
  }

  void lasciaScelta() {
    scelta = null;
    avvisa();
  }

  /// Avvia la procedura [codice], o il testo [sorgente] di una macro (la «Prova» dell'editor).
  Future<void> avvia(ApiClient api, {String? codice, String? sorgente, Map<String, dynamic> valori = const {}}) async {
    final giro = _nuovoGiro();
    esecuzione = null;
    lavora = true;
    apri();
    avvisa();
    try {
      final r = await api.post('$apiMacro/esecuzioni', {'codice': ?codice, 'sorgente': ?sorgente, if (valori.isNotEmpty) 'valori': valori});
      if (giro != _giro || chiusa) return;
      scelta = null;
      esecuzione = EsecuzioneMacro.daJson(r as Map<String, dynamic>);
      await _nuovi(esecuzione!.eventi.toList(), giro);
      await _avanza(api, giro);
    } catch (e) {
      // l'errore si legge nella pagina della procedura, dove c'è ancora «Avvia»
      if (giro == _giro && esecuzione == null && codice != null) scelta ??= ProceduraProposta(codice, valori: valori);
      _nonRiuscita(giro, e);
    }
  }

  /// Riprende un'esecuzione lasciata in sospeso, dalla pagina in cui era.
  Future<void> riprendi(ApiClient api, String id) async {
    final giro = _nuovoGiro();
    esecuzione = null;
    scelta = null;
    lavora = true;
    apri();
    avvisa();
    try {
      final r = await api.get('$apiMacro/esecuzioni/$id');
      if (giro != _giro || chiusa) return;
      final e = esecuzione = EsecuzioneMacro.daJson(r as Map<String, dynamic>);
      if (!e.finita) {
        final ultima = e.eventi.where((v) => v.tipo == 'apri').lastOrNull;
        if (ultima != null) await _apriPagina(ultima, giro);
      }
      await _avanza(api, giro);
    } catch (e) {
      _nonRiuscita(giro, e);
    }
  }

  /// Rilegge lo stato dopo un problema di rete e va avanti se si può: una scrittura interrotta la segnala il server.
  Future<void> riallinea(ApiClient api) async {
    final e = esecuzione;
    if (e == null) return;
    final giro = ++_giro;
    lavora = true;
    errore = null;
    interrotta = false;
    avvisa();
    try {
      final r = await api.get('$apiMacro/esecuzioni/${e.id}');
      if (giro != _giro || chiusa) return;
      await _nuovi(e.unisci(r as Map<String, dynamic>), giro);
      await _avanza(api, giro);
    } catch (x) {
      _nonRiuscita(giro, x);
    }
  }

  int _nuovoGiro() {
    errore = null;
    interrotta = false;
    daAggiornare = false;
    _scritto = false;
    paginaMancante.clear();
    return ++_giro;
  }

  void _nonRiuscita(int giro, Object e) {
    if (giro != _giro || chiusa) return;
    lavora = false;
    interrotta = e is! ApiException || e.status >= 500;
    errore = e is ApiException ? e.messaggio : 'AURA non risponde: controlla la connessione e riprova';
    avvisa();
  }

  // --- esecuzione ----------------------------------------------------------------------------------

  /// Risponde alla richiesta aperta (null: lasciata vuota) e va avanti.
  Future<void> rispondi(ApiClient api, Object? risposta) async {
    final e = esecuzione;
    if (e == null || lavora) return;
    final giro = ++_giro;
    errore = null;
    interrotta = false;
    try {
      await _avanza(api, giro, corpo: {'richiesta_id': ?e.richiesta?.id, 'risposta': risposta});
    } on ApiException catch (x) {
      // una richiesta superata (409: la procedura è andata avanti altrove): si rilegge lo stato
      if (x.status == 409) return riallinea(api);
      _nonRiuscita(giro, x);
    } catch (x) {
      _nonRiuscita(giro, x);
    }
  }

  Future<void> _avanza(ApiClient api, int giro, {Map<String, Object?>? corpo}) async {
    final e = esecuzione!;
    var dati = corpo;
    while (dati != null || e.inCorso) {
      lavora = true;
      avvisa();
      final inizio = DateTime.now();
      final r = await api.post('$apiMacro/esecuzioni/${e.id}/avanza', {...?dati, 'dopo': e.ultimo});
      dati = null;
      if (giro != _giro || chiusa) return;
      await _nuovi(e.unisci(r as Map<String, dynamic>), giro);
      if (giro != _giro || chiusa) return;
      // il server dice quando richiamarlo mentre aspetta un lavoro del worker; senza, non lo si tempesta
      final pausa = switch (e.attesa) {
        final s? => Duration(milliseconds: (s * 1000).round().clamp(300, 30000)),
        null when DateTime.now().difference(inizio) < const Duration(milliseconds: 400) => const Duration(milliseconds: 600),
        _ => null,
      };
      if (e.inCorso && pausa != null) {
        avvisa();
        await Future<void>.delayed(pausa);
        if (giro != _giro || chiusa) return;
      }
    }
    lavora = false;
    avvisa();
    if (e.finita) await _finita(giro);
  }

  Future<void> _nuovi(List<EventoMacro> eventi, int giro) async {
    if (eventi.any((e) => e.scrittura)) _scritto = true;
    avvisa();
    // di più pagine aperte di fila conta l'ultima
    final ultima = eventi.where((e) => e.tipo == 'apri').lastOrNull;
    if (ultima != null) await _apriPagina(ultima, giro);
  }

  Future<void> _apriPagina(EventoMacro e, int giro) async {
    final chiave = '${e.dati['pagina']}';
    // non si aspetta: alcune pagine leggono i dati prima di mostrare le schede, e intanto la procedura va avanti
    unawaited(Future(() async {
      final aperta = await suApri?.call(chiave) ?? true;
      if (aperta || giro != _giro || chiusa) return;
      paginaMancante.add(chiave);
      avvisa();
    }));
  }

  Future<void> _finita(int giro) async {
    if (!_scritto) return;
    _scritto = false;
    final fatta = await suScritto?.call() ?? true;
    if (giro != _giro || chiusa || fatta) return;
    daAggiornare = true;
    avvisa();
  }

  Future<void> aggiornaPagina() async {
    daAggiornare = !(await suScritto?.call() ?? true);
    avvisa();
  }

  /// Carica un file per la richiesta aperta; restituisce il suo codice.
  Future<String> carica(ApiClient api, FileScelto f) async {
    final r = await api.postMultipart('$apiMacro/esecuzioni/${esecuzione!.id}/file', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name);
    return '${(r as Map)['file']}';
  }

  /// Annulla l'esecuzione aperta (o quella [id] dell'elenco): quello che ha già fatto resta.
  Future<void> annulla(ApiClient api, [String? id]) async {
    final e = esecuzione;
    final quale = id ?? e?.id;
    if (quale == null) return;
    final aperto = e?.id == quale;
    if (aperto) {
      _giro++;
      lavora = false;
      errore = null;
      avvisa();
    }
    try {
      final r = await api.post('$apiMacro/esecuzioni/$quale/annulla');
      if (!aperto || chiusa) return;
      if (r is Map<String, dynamic> && r['stato'] != null) {
        e!.unisci(r);
      } else {
        e!.stato = 'annullata';
        e.richiesta = null;
      }
      avvisa();
      await _finita(_giro);
    } on ApiException catch (x) {
      if (!aperto) rethrow;
      errore = x.messaggio;
      avvisa();
    }
  }

  /// Torna all'elenco: un'esecuzione non finita resta in sospeso e si riprende da lì.
  void lascia() {
    _giro++;
    esecuzione = null;
    scelta = null;
    lavora = false;
    errore = null;
    interrotta = false;
    daAggiornare = false;
    avvisa();
  }

  /// Quanto manca, da 0 a 1; null se non si sa.
  double? get avanzamento {
    final e = esecuzione;
    if (e == null || e.istruzioni <= 0) return null;
    return e.stato == 'conclusa' ? 1 : math.min(1, e.istruzione / e.istruzioni);
  }

  @override
  void dispose() {
    _giro++;
    pagina.dispose();
    super.dispose();
  }
}

/// Mette [stato] a disposizione delle barre e delle pagine. Senza (test delle singole pagine) il pulsante non c'è.
class Procedure extends InheritedWidget {
  const Procedure({super.key, required this.stato, required super.child});

  final StatoProcedure stato;

  static StatoProcedure? di(BuildContext context) => context.getInheritedWidgetOfExactType<Procedure>()?.stato;

  @override
  bool updateShouldNotify(Procedure oldWidget) => stato != oldWidget.stato;
}
