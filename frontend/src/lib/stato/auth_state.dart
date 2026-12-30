import 'package:flutter/foundation.dart';

import '../api/api_client.dart';
import '../util/favicon.dart';
import 'voci_menu.dart';

export 'voci_menu.dart';

/// Ente su cui lavora l'utente, con i moduli abilitati e la presenza del logo.
class EnteUtente {
  EnteUtente.daJson(Map<String, dynamic> j)
      : codice = j['codice'] as String,
        nome = j['nome'] as String,
        moduli = List<String>.from(j['moduli'] as List? ?? const []),
        logo = j['logo'] == true,
        assistenza = (j['assistenza'] as String?)?.trim().isEmpty ?? true ? null : (j['assistenza'] as String).trim();

  final String codice;
  final String nome;
  final List<String> moduli;
  final bool logo;
  final String? assistenza; // testo per l'assistenza agli utenti (null: non configurato)
}

class Utente {
  Utente.daJson(Map<String, dynamic> j)
      : id = j['id'] as String,
        username = j['username'] as String,
        nomeCompleto = (j['nome_completo'] as String?) ?? j['username'] as String,
        ufficio = j['ufficio'] as String?,
        strutturaId = j['struttura_id'] as String?,
        decretoIncarico = j['decreto_incarico'] as String?,
        ruoli = List<String>.from(j['ruoli'] as List),
        origine = (j['origine'] as String?) ?? 'LDAP',
        cambioPassword = j['cambio_password'] == true,
        email = j['email'] as String?,
        gruppo = j['gruppo'] is Map ? Map<String, dynamic>.from(j['gruppo'] as Map) : null,
        voci = j['voci'] is Map ? Map<String, String>.from(j['voci'] as Map) : null,
        ente = EnteUtente.daJson(Map<String, dynamic>.from(j['ente'] as Map));

  final String id;
  final String username;
  final String nomeCompleto;
  final String? ufficio;
  final String? strutturaId; // struttura organizzativa (Amministrazione → Organizzazione → Strutture)
  final String? decretoIncarico;
  final List<String> ruoli;
  final String origine; // LDAP, LOCALE
  final bool cambioPassword; // password iniziale: va cambiata prima di usare l'app
  final String? email;
  /// AURA: gruppo dell'utente ({id, codice, nome}) e permesso di ogni voce del menu
  /// (chiave di [vociMenu], principale o scheda come 'patrimonio.sedi' -> 'usa' | 'mostra' |
  /// 'inattivo'). Null con un'API precedente ad AURA: tutte le voci valgono 'usa'.
  final Map<String, dynamic>? gruppo;
  final Map<String, String>? voci;
  final EnteUtente ente;

  /// Permesso sulla voce del menu: principale (es. 'contratti': il più ampio fra le sue schede)
  /// o scheda (es. 'contratti.operatori'). L'amministratore ha sempre 'usa' (non si chiude
  /// fuori); una scheda che l'API non conosce ancora ha il permesso della sua voce principale.
  String permessoVoce(String chiave) {
    final v = voci;
    if (v == null || isAdmin) return 'usa';
    if (v[chiave] case final p?) return p;
    final schede = schedeDi(chiave);
    if (schede.isNotEmpty && schede.any((s) => v.containsKey(s.chiave))) {
      return piuAmpio([for (final s in schede) v[s.chiave] ?? 'inattivo']);
    }
    final punto = chiave.indexOf('.');
    return punto > 0 ? (v[chiave.substring(0, punto)] ?? 'inattivo') : 'inattivo';
  }

  /// La voce compare nel menu (mostra o usa); per una principale con schede: almeno una scheda.
  bool vedeVoce(String chiave) => permessoVoce(chiave) != 'inattivo';

  /// La voce si usa per intero (non solo in consultazione).
  bool usaVoce(String chiave) => permessoVoce(chiave) == 'usa';

  /// Procedure guidate nella voce principale [principale]: la sua riga «Macro» dei permessi (30/12/2026). AURA-Home non ce l'ha: ne
  /// basta una attiva. Quali procedure si vedono lo decide l'API.
  bool vedeProcedure(String principale) => principale == 'home'
      ? vociMenu.any((v) => (v.rigaMacro || v.chiave == 'strumenti.macro') && vedeVoce(v.chiave))
      : vedeVoce('$principale.macro');

  /// Permesso della scheda [etichetta] della voce [principale]; una scheda che non è in
  /// [vociMenu] ha quello della voce principale.
  String permessoScheda(String principale, String etichetta) =>
      permessoVoce(chiaveScheda(principale, etichetta) ?? principale);

  /// La scheda compare nella barra orizzontale.
  bool vedeScheda(String principale, String etichetta) => permessoScheda(principale, etichetta) != 'inattivo';

  /// La scheda è in sola lettura (permesso 'mostra').
  bool solaLetturaScheda(String principale, String etichetta) => permessoScheda(principale, etichetta) == 'mostra';

  bool get locale => origine == 'LOCALE';
  bool get keycloak => origine == 'OIDC';

  /// Modulo abilitato per l'ente (es. "redazione").
  bool modulo(String nome) => ente.moduli.contains(nome);

  bool get isAdmin => ruoli.contains('ADMIN');
  bool get isRedattore => isAdmin || ruoli.contains('REDATTORE');
  bool get isControllore => isAdmin || ruoli.contains('CONTROLLORE');
  bool get isGestoreModelli => isAdmin || ruoli.contains('GESTORE_MODELLI');
  bool get isTrasparenza => isAdmin || ruoli.contains('TRASPARENZA');
  bool get isAnticorruzioneRpct => isAdmin || ruoli.contains('ANTICORRUZIONE_RPCT');
  bool get isAnticorruzione => isAnticorruzioneRpct || ruoli.contains('ANTICORRUZIONE_REFERENTE');
  bool get isPerformanceAmministratore => isAdmin || ruoli.contains('PERFORMANCE_AMMINISTRATORE');
  bool get isPerformance =>
      isPerformanceAmministratore || ruoli.contains('PERFORMANCE_RESPONSABILE') || ruoli.contains('PERFORMANCE_APPROVATORE');
  bool get isAnalisiRicerche => isAdmin || ruoli.contains('ANALISI_RICERCHE');
}

/// secondoFattore (AURA S1): password giusta di un amministratore, manca il codice dell'app di
/// autenticazione (o la sua attivazione); vedi [AuthState.secondoFattore].
enum StatoAuth { verifica, anonimo, secondoFattore, autenticato }

class AuthState extends ChangeNotifier {
  AuthState(this.api) {
    api.suNonAutenticato = _sessioneScaduta;
  }

  final ApiClient api;
  StatoAuth stato = StatoAuth.verifica;
  Utente? utente;

  /// Accesso appena fatto, non ancora visto dalla schermata principale: gli avvisi dell'accesso si mostrano una volta e
  /// non ricaricando la pagina. Con Keycloak il ritorno dal login è un caricamento della pagina, quindi vale anche quello.
  bool _appenaEntrato = false;

  bool prendiAppenaEntrato() {
    final v = _appenaEntrato;
    _appenaEntrato = false;
    return v;
  }

  /// AURA S1: accesso a metà di un amministratore ({attivazione: bool, username}), null altrimenti.
  Map<String, dynamic>? secondoFattore;

  /// Logo dell'ente (icona dell'app, favicon e sfondo); null se non caricato.
  Uint8List? logo;

  /// All'avvio verifica se esiste già una sessione valida (cookie di sessione).
  Future<void> avvia() async {
    try {
      utente = Utente.daJson(await api.utenteCorrente());
      _appenaEntrato = utente!.keycloak;
      stato = StatoAuth.autenticato;
    } catch (_) {
      stato = await _secondoFattoreInCorso() ? StatoAuth.secondoFattore : StatoAuth.anonimo;
    }
    notifyListeners();
    if (utente != null) await _caricaLogo();
  }

  Future<void> login(String username, String password, {String? modo}) async {
    final r = await api.login(username, password, modo: modo);
    if (r['secondo_fattore'] is Map) {
      secondoFattore = Map<String, dynamic>.from(r['secondo_fattore'] as Map);
      stato = StatoAuth.secondoFattore;
      notifyListeners();
      return;
    }
    await entra(r);
  }

  /// AURA S1: dopo il ritorno da Keycloak (o ricaricando la pagina) l'accesso di un
  /// amministratore può essere a metà: lo dice l'API dal cookie del token intermedio.
  Future<bool> _secondoFattoreInCorso() async {
    try {
      final s = await api.get('/api/v1/auth/secondo-fattore/stato') as Map<String, dynamic>;
      if (s['richiesto'] != true) return false;
      secondoFattore = s;
      return true;
    } catch (_) {
      return false;
    }
  }

  /// Risposta dell'API con la sessione aperta (login, secondo fattore): si entra nell'app.
  Future<void> entra(Map<String, dynamic> risposta) async {
    utente = Utente.daJson(risposta['utente'] as Map<String, dynamic>);
    secondoFattore = null;
    _appenaEntrato = true;
    stato = StatoAuth.autenticato;
    notifyListeners();
    await _caricaLogo();
  }

  /// AURA S1: «Torna all'accesso» dalla pagina del secondo fattore.
  Future<void> annullaSecondoFattore() async {
    secondoFattore = null;
    stato = StatoAuth.anonimo;
    notifyListeners();
    try {
      await api.post('/api/v1/auth/secondo-fattore/annulla');
    } catch (_) {
      // il token intermedio scade comunque in 5 minuti
    }
  }

  Future<void> _caricaLogo() async {
    Uint8List? immagine;
    if (utente?.ente.logo ?? false) {
      try {
        immagine = await api.getBytes('/api/v1/ente/logo');
      } catch (_) {
        // senza logo l'app usa il simbolo di AURA
      }
    }
    impostaLogo(immagine);
  }

  /// Logo caricato o tolto dall'amministratore: l'app si aggiorna subito.
  void impostaLogo(Uint8List? immagine) {
    logo = immagine;
    impostaFavicon(immagine);
    notifyListeners();
  }

  /// Profilo modificato dall'utente (settore usato per precompilare gli atti).
  /// Profilo dell'utente; la struttura si sceglie solo se non è ancora assegnata.
  Future<void> aggiornaProfilo({String? ufficio, String? decretoIncarico, String? strutturaId}) async {
    final r = await api.put('/api/v1/auth/profilo', {
      'ufficio': ufficio,
      'decreto_incarico': decretoIncarico,
      'struttura_id': ?strutturaId,
    }) as Map<String, dynamic>;
    utente = Utente.daJson(r);
    notifyListeners();
  }

  /// Cambio della propria password (utenti locali): le altre sessioni si chiudono.
  Future<void> cambiaPassword(String attuale, String nuova) async {
    final r = await api.put('/api/v1/auth/password', {'attuale': attuale, 'nuova': nuova})
        as Map<String, dynamic>;
    utente = Utente.daJson(r['utente'] as Map<String, dynamic>);
    notifyListeners();
  }

  Future<void> logout() async {
    // prima si esce dall'app (subito, anche se la rete è lenta), poi si chiede al server di
    // cancellare il cookie
    utente = null;
    logo = null;
    impostaFavicon(null);
    stato = StatoAuth.anonimo;
    notifyListeners();
    await api.logout();
  }

  void _sessioneScaduta() {
    if (stato == StatoAuth.autenticato) {
      utente = null;
      logo = null;
      impostaFavicon(null);
      stato = StatoAuth.anonimo;
      notifyListeners();
    }
  }
}
