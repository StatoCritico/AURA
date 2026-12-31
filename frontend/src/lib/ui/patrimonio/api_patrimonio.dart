import 'dart:typed_data';

import '../../api/api_client.dart';

const percorsoPatrimonio = '/api/v1/patrimonio';

/// Titoli delle tabelle (singolare e plurale) per i pulsanti e "Vai a scheda…".
const titoliTabelle = <String, (String, String)>{
  'ambiti': ('Ambito', 'Ambiti'),
  'comuni': ('Comune', 'Comuni'),
  'sedi': ('Sede', 'Sedi'),
  'padiglioni': ('Padiglione', 'Padiglioni'),
  'catasto': ('Unità catastale', 'Catasto'),
  'visure': ('Visura', 'Visure'),
};

/// Titoli delle tabelle di Energia e di Affitti (23/12/2026): solo per i nomi nella scheda singola, non fra le destinazioni di
/// «Vai a scheda…», che sono le pagine di Patrimonio.
const titoliEnergia = <String, (String, String)>{
  'affitti_attive': ('Locazione attiva', 'Locazioni attive'),
  'affitti_passive': ('Locazione passiva', 'Locazioni passive'),
  'affitti_incassi': ('Rata', 'Incassi'),
  'affitti_pagamenti': ('Rata', 'Pagamenti'),
  'affitti_condomini': ('Condominio', 'Condomini'),
  'affitti_spese': ('Spesa', 'Spese condominiali'),
  'affitti_stime': ('Stima', 'Stime'),
  'affitti_costi': ('Costo', 'Costi degli immobili'),
  // Contratti → Subappalti (31/12/2026)
  'subappalti': ('Subappalto', 'Subappalti'),
  'subappalti_documenti': ('Documento', 'Documenti dei subappalti'),
  'subappalti_tipi_documento': ('Documento', 'Elenco dei documenti'),
  'affitti_aste': ('Asta', 'Aste'),
  'affitti_offerte': ('Offerta', 'Offerte'),
  'affitti_indici': ('Indice', 'Indice FOI'),
  'affitti_tassi': ('Tasso', 'Interesse legale'),
  // Finanziamenti e Incentivi tecnici (31/12/2026)
  'finanziamenti': ('Finanziamento', 'Finanziamenti'),
  'finanziamenti_riparto': ('Quota', 'Quote sui contratti'),
  'finanziamenti_scadenze': ('Scadenza', 'Scadenze dei finanziamenti'),
  'finanziamenti_documenti': ('Documento', 'Documenti da rendicontare'),
  'incentivi_regolamenti': ('Regolamento', 'Regolamenti'),
  'incentivi_aliquote': ('Fascia', 'Aliquote'),
  'incentivi_funzioni': ('Quota', 'Quote per funzione'),
  'incentivi_riduzioni': ('Riduzione', 'Riduzioni'),
  'incentivi_fondi': ('Fondo', 'Fondi'),
  'incentivi_persone': ('Persona', 'Persone'),
  'incentivi_limiti': ('Limite', 'Limiti annui'),
  'incentivi_incarichi': ('Incarico', 'Gruppo di lavoro'),
  'incentivi_liquidazioni': ('Quota', 'Quote liquidate'),
  'garanzie': ('Garanzia', 'Garanzie e polizze'), // 31/12/2026
  'energia_codici_sede': ('Codice', 'Codici delle sedi'),
  'energia_codici_impianto': ('Codice', 'Codici degli impianti'),
  'energia_ape': ('APE', 'APE'),
  'energia_diagnosi': ('Diagnosi', 'Diagnosi energetiche'),
  'energia_interventi': ('Intervento', 'Interventi di efficientamento'),
  'energia_clienti_nascosti': ('Utenza', 'Clienti nascosti'),
  'energia_impianti': ('Impianto', 'Impianti di produzione'),
  'energia_officine': ('Officina', 'Officine elettriche'),
  'energia_contatori': ('Contatore', 'Contatori'),
  'energia_consumi': ('Consumo', 'Consumi'),
  'energia_convenzioni': ('Convenzione', 'Convenzioni di fornitura'),
  'energia_convenzioni_punti': ('Punto', 'Punti delle convenzioni'),
  'energia_curve': ('Curva', 'Curve di carico'),
  'energia_portali_lavori': ('Scarico', 'Scarichi dai portali'),
  'energia_cer': ('Comunità', 'Comunità energetiche'),
  'energia_cer_cabine': ('Cabina', 'Cabine primarie'),
  'energia_cer_ruoli': ('Ruolo', 'Ruoli nelle CER'),
  'energia_cer_pod': ('POD', 'POD nelle CER'),
  'energia_gse_convenzioni': ('Convenzione', 'Convenzioni GSE'),
  'energia_gse_conto_termico': ('Pratica', 'Pratiche conto termico'),
  'energia_gse_car': ('Pratica', 'Pratiche CAR'),
  'energia_arera_anagrafica': ('Voce', 'Anagrafica operatori ARERA'),
  'energia_arera_adempimenti': ('Adempimento', 'Adempimenti ARERA'),
  'energia_arera_produzioni': ('Produzione', 'Produzioni per ARERA'),
  'energia_rendicontazioni': ('Rendicontazione', 'Rendicontazioni'),
};

/// Titoli delle tabelle di Prev. incendi, usati come quelli di Energia.
const titoliPrevenzione = <String, (String, String)>{
  'sedi_attivita_pi': ('Attività', 'Attività soggette'),
  'pi_pratiche': ('Pratica', 'Pratiche antincendio'),
  'pi_attivita': ('Attività', 'Elenco DPR 151'),
  'pi_strutture': ('Struttura', 'Strutture'),
  'pi_lotti': ('Lotto', 'Lotti'),
  'pi_interventi': ('Intervento', 'Interventi di adeguamento'),
  'pi_incarichi': ('Incarico', 'Incarichi'),
  'pi_finanziamenti': ('Finanziamento', 'Finanziamenti'),
  'pi_stime': ('Stima', 'Stime comunicate'),
  'pi_spese_sgsa': ('Spesa', 'Spese SGSA'),
  'pi_sgsa': ('Squadra', 'Squadre e CGE'),
  'pi_addetti': ('Rilevazione', 'Addetti designati'),
  'pi_formazione': ('Corso', 'Formazione ed esercitazioni'),
  'pi_piani_emergenza': ('Piano', 'Piani di emergenza'),
  'pi_eventi': ('Evento', 'Eventi'),
  'pi_scadenze_legge': ('Scadenza', 'Scadenze di legge'),
  'pi_riferimenti': ('Riferimento', 'Norme e procedure'),
  'pi_gruppo': ('Componente', 'Gruppo di lavoro'),
  'pi_edizioni': ('Edizione', 'Edizioni del documento'),
  'pi_testi': ('Paragrafo', 'Testi del documento'),
};

/// Una colonna di una tabella (da GET /patrimonio/tabelle).
class ColonnaPatrimonio {
  ColonnaPatrimonio.daJson(Map<String, dynamic> j)
      : campo = j['campo'] as String,
        etichetta = j['etichetta'] as String,
        tipo = j['tipo'] as String,
        solaLettura = j['sola_lettura'] == true,
        obbligatoria = j['obbligatoria'] == true,
        sistema = j['sistema'] == true,
        aiuto = j['aiuto'] as String?,
        opzioni = [for (final o in (j['opzioni'] as List? ?? const [])) o.toString()],
        rif = j['rif'] as String?,
        elenco = j['elenco'] as String?;

  final String campo;
  final String etichetta;

  /// testo, testo_lungo, intero, numero, booleano, data, dataora, scelta, rif, json
  final String tipo;
  final bool solaLettura;
  final bool obbligatoria;

  /// Colonna di sistema (uuid, valido_dal, creato_il, bitrix_id...): sola lettura.
  final bool sistema;

  /// Commento della colonna nel database (es. «NXXX. Il primo carattere è il numero dell'ambito»).
  final String? aiuto;
  final List<String> opzioni;
  final String? rif;

  /// «utenti» o «persone»: si sceglie da una tendina che si apre subito, in ordine di cognome.
  final String? elenco;
}

/// Una schermata della pagina remota delle visure: [numero] crescente (`X-Schermo-N`) e i byte JPEG.
class SchermataVisure {
  const SchermataVisure(this.numero, this.byte);

  final int numero;
  final Uint8List byte;
}

class Voce {
  const Voce(this.id, this.etichetta);

  final int id;
  final String etichetta;
}

/// Chiamate all'API del Patrimonio, con la descrizione delle tabelle tenuta in memoria.
class ApiPatrimonio {
  ApiPatrimonio(this.api);

  final ApiClient api;
  static Map<String, List<ColonnaPatrimonio>>? _colonne;

  Future<List<ColonnaPatrimonio>> colonne(String tabella) async {
    _colonne ??= {
      for (final e in ((await api.get('$percorsoPatrimonio/tabelle')) as Map<String, dynamic>).entries)
        e.key: [
          for (final c in ((e.value as Map<String, dynamic>)['colonne'] as List)) ColonnaPatrimonio.daJson(c as Map<String, dynamic>)
        ],
    };
    return _colonne![tabella] ?? const [];
  }

  static Map<String, String> query(Map<String, String> filtri, {String? q}) => {
        for (final e in filtri.entries)
          if (e.value.isNotEmpty) 'f.${e.key}': e.value,
        if (q != null && q.isNotEmpty) 'q': q,
      };

  /// Tutte le righe (a pagine da 1000), con i nomi dei riferimenti.
  Future<({List<Map<String, dynamic>> righe, Map<String, Map<String, String>> etichette})> tutte(
      String tabella, Map<String, String> filtri, {String? q}) async {
    final righe = <Map<String, dynamic>>[];
    final etichette = <String, Map<String, String>>{};
    var pagina = 1;
    while (true) {
      final r = await api.get('$percorsoPatrimonio/$tabella',
          query: {...query(filtri, q: q), 'pagina': '$pagina', 'per_pagina': '1000'}) as Map<String, dynamic>;
      righe.addAll([for (final x in r['righe'] as List) x as Map<String, dynamic>]);
      for (final e in (r['etichette'] as Map<String, dynamic>).entries) {
        etichette.putIfAbsent(e.key, () => {}).addAll({
          for (final x in (e.value as Map<String, dynamic>).entries) x.key: x.value.toString(),
        });
      }
      if (righe.length >= (r['totale'] as int) || pagina >= 50) break;
      pagina++;
    }
    return (righe: righe, etichette: etichette);
  }

  Future<List<Voce>> voci(String tabella, {Map<String, String> filtri = const {}, String? q, int limite = 500}) async {
    final r = await api.get('$percorsoPatrimonio/$tabella/voci',
        query: {...query(filtri, q: q), 'limite': '$limite'}) as Map<String, dynamic>;
    return [
      for (final v in r['voci'] as List) Voce((v as Map<String, dynamic>)['id'] as int, v['etichetta'].toString()),
    ];
  }

  /// Voci di una colonna di riferimento. Senza il permesso di leggere quella tabella (es. gli impianti senza le
  /// officine) la pagina si apre lo stesso: i nomi arrivano con le righe, la casella non propone altre voci.
  Future<List<Voce>> vociRiferimento(String tabella) async {
    try {
      return await voci(tabella);
    } on ApiException catch (e) {
      if (e.status == 403) return const [];
      rethrow;
    }
  }

  final _nomi = <String, String>{};

  /// Come si mostra una voce proposta: «Rossi Maria (m.rossi)» per il nome utente.
  String nomeSuggerito(String voce) => _nomi[voce] ?? voce;

  /// Nomi che AURA conosce per una colonna di testo (utenti, operatori, comuni...) e quelli già scritti nella colonna.
  Future<List<String>> suggerimenti(String tabella, String campo, String q) async {
    final r = await api.get('$percorsoPatrimonio/$tabella/suggerimenti/$campo', query: {'q': q}) as Map<String, dynamic>;
    (r['etichette'] as Map?)?.forEach((k, v) => _nomi['$k'] = '$v');
    return [for (final v in r['voci'] as List? ?? const []) '$v'];
  }

  Future<Map<String, dynamic>> scheda(String tabella, int id) async =>
      await api.get('$percorsoPatrimonio/$tabella/$id') as Map<String, dynamic>;

  Future<Map<String, dynamic>> crea(String tabella, Map<String, dynamic> campi) async =>
      await api.post('$percorsoPatrimonio/$tabella', campi) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modifica(String tabella, int id, Map<String, dynamic> campi) async {
    // PUT con i soli campi cambiati: l'API lo tratta come PATCH
    final r = await api.put('$percorsoPatrimonio/$tabella/$id', campi);
    return r as Map<String, dynamic>;
  }

  Future<void> elimina(String tabella, int id) => api.delete('$percorsoPatrimonio/$tabella/$id');

  /// Modifiche della griglia, tutte o nessuna.
  Future<Map<String, dynamic>> blocco(String tabella,
          {List<Map<String, dynamic>> modifiche = const [],
          List<Map<String, dynamic>> nuove = const [],
          List<int> elimina = const []}) async =>
      await api.post('$percorsoPatrimonio/$tabella/blocco', {'modifiche': modifiche, 'nuove': nuove, 'elimina': elimina})
          as Map<String, dynamic>;

  // --- Visure da SISTER e dalla Consultazione personale (progettazione/aura_visure_sister.md, sezione 4)

  /// Salute del servizio delle visure, cartella `visure` e se è scrivibile.
  Future<Map<String, dynamic>> visureServizio() async =>
      await api.get('$percorsoPatrimonio/visure/servizio') as Map<String, dynamic>;

  /// La sessione dell'utente corrente nel servizio (null: nessuna).
  Future<Map<String, dynamic>?> visureAccesso() async =>
      _sessione(await api.get('$percorsoPatrimonio/visure/accesso'));

  /// Apre la sessione sul [canale] (`sister` o `personale`) e la restituisce.
  Future<Map<String, dynamic>?> apriAccessoVisure(String canale) async =>
      _sessione(await api.post('$percorsoPatrimonio/visure/accesso', {'canale': canale}));

  /// L'API risponde `{"sessione": {...} | null}` o direttamente lo stato della sessione.
  static Map<String, dynamic>? _sessione(Object? r) {
    if (r is! Map<String, dynamic>) return null;
    if (r.containsKey('sessione')) return r['sessione'] as Map<String, dynamic>?;
    return r.containsKey('stato') ? r : null;
  }

  /// La schermata della pagina remota più nuova di [dopo] (null: nessuna novità, 204).
  Future<SchermataVisure?> schermoVisure({int dopo = 0}) async {
    final r = await api.getRisposta('$percorsoPatrimonio/visure/accesso/schermo', query: {'dopo': '$dopo'});
    if (r.stato == 204 || r.byte.isEmpty) return null;
    final n = int.tryParse(r.intestazioni['x-schermo-n'] ?? r.intestazioni['X-Schermo-N'] ?? '') ?? dopo + 1;
    return SchermataVisure(n, r.byte);
  }

  /// Un clic, un tasto, un testo... verso la pagina remota. Il corpo non si registra da nessuna parte.
  Future<void> inputVisure(Map<String, Object?> evento) async =>
      await api.post('$percorsoPatrimonio/visure/accesso/input', evento);

  /// Esce dall'Agenzia e chiude la sessione.
  Future<Map<String, dynamic>?> esciVisure() async {
    final r = await api.post('$percorsoPatrimonio/visure/accesso/esci');
    return r is Map<String, dynamic> ? r : null;
  }

  /// Sedi da visurare (filtri: ambito_id, comune_id, dismessa), con ambito, righe del catasto e
  /// ultimi documenti per tipo.
  Future<List<Map<String, dynamic>>> visureSedi(Map<String, String> filtri) async {
    final r = await api.get('$percorsoPatrimonio/visure/sedi', query: query(filtri)) as Map<String, dynamic>;
    return (r['sedi'] as List).cast<Map<String, dynamic>>();
  }

  /// Avvia lo scarico dei [documenti] delle sedi scelte; [catasto] '' (entrambi), 'F' o 'T'.
  Future<Map<String, dynamic>> avviaLavoroVisure(
          {required List<int> sedeIds, required List<String> documenti, String catasto = ''}) async =>
      await api.post('$percorsoPatrimonio/visure/lavori', {'sede_ids': sedeIds, 'documenti': documenti, 'catasto': catasto})
          as Map<String, dynamic>;

  /// Canale personale: tutti gli immobili dell'utente (cartella `_prove`).
  Future<Map<String, dynamic>> avviaLavoroPersonale(List<String> documenti) async =>
      await api.post('$percorsoPatrimonio/visure/lavori/personale', {'documenti': documenti}) as Map<String, dynamic>;

  /// 21/12/2026: elenco di tutti gli immobili dell'ente (accesso come incaricato dell'ente), senza documenti.
  Future<Map<String, dynamic>> avviaElencoEnte({bool popola = false}) async =>
      await api.post('$percorsoPatrimonio/visure/lavori/elenco_ente', {if (popola) 'popola': true}) as Map<String, dynamic>;

  /// L'ultimo confronto dell'elenco dell'ente con il Catasto di AURA (null se non c'è).
  Future<Map<String, dynamic>?> elencoEnte() async {
    final r = await api.get('$percorsoPatrimonio/visure/elenco_ente') as Map<String, dynamic>;
    return r['elenco'] as Map<String, dynamic>?;
  }

  /// Ultimi lavori dell'ente.
  Future<List<Map<String, dynamic>>> lavoriVisure() async {
    final r = await api.get('$percorsoPatrimonio/visure/lavori');
    final elenco = r is Map<String, dynamic> ? r['lavori'] : r;
    return [for (final l in (elenco as List? ?? const [])) l as Map<String, dynamic>];
  }

  /// Avanzamento di un lavoro (l'API intanto archivia i file pronti).
  Future<Map<String, dynamic>> lavoroVisure(Object id) async =>
      await api.get('$percorsoPatrimonio/visure/lavori/$id') as Map<String, dynamic>;

  Future<void> fermaLavoroVisure(Object id) => api.delete('$percorsoPatrimonio/visure/lavori/$id');

  /// File della cartella della sede (aggiornata, storica, mappe).
  /// [sedeId] = [ArchivioVisure.prove] (-1) per la cartella `_prove` dell'utente corrente (canale personale).
  Future<Map<String, dynamic>> archivioVisure(int sedeId) async => await api.get('$percorsoPatrimonio/visure/archivio',
      query: sedeId < 0 ? {'prove': '1'} : {'sede_id': '$sedeId'}) as Map<String, dynamic>;

  /// I byte di un file dell'archivio ([percorso] relativo alla cartella `visure`).
  Future<Uint8List> fileArchivioVisure(String percorso) =>
      api.getBytes('$percorsoPatrimonio/visure/archivio/file', query: {'percorso': percorso});

  // ------------------------------------------------------------------ Identifica e catasto dell'ente (22/12/2026)

  Future<Map<String, dynamic>> identificaDati() async =>
      await api.get('$percorsoPatrimonio/identifica/dati') as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> identificaForme() async {
    final r = await api.get('$percorsoPatrimonio/identifica/forme') as Map<String, dynamic>;
    return (r['features'] as List).cast<Map<String, dynamic>>();
  }

  Future<Map<String, dynamic>> identificaControlli() async =>
      await api.get('$percorsoPatrimonio/identifica/controlli') as Map<String, dynamic>;

  Future<Map<String, dynamic>> associa(List<int> catastoIds, int sedeId) async =>
      await api.post('$percorsoPatrimonio/identifica/associa', {'catasto_ids': catastoIds, 'sede_id': sedeId})
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> dissocia(List<int> catastoIds) async =>
      await api.post('$percorsoPatrimonio/identifica/dissocia', {'catasto_ids': catastoIds}) as Map<String, dynamic>;

  Future<Map<String, dynamic>> propostaNuovaSede(List<int> catastoIds) async =>
      await api.get('$percorsoPatrimonio/identifica/nuova_sede', query: {'catasto_ids': catastoIds.join(',')})
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> nuovaSede(Map<String, dynamic> campi) async =>
      await api.post('$percorsoPatrimonio/identifica/nuova_sede', campi) as Map<String, dynamic>;

  /// PDF della planimetria o della mappa dell'unità dall'archivio (ApiException 404 se non c'è).
  Future<Uint8List> documentoCatasto(int catastoId, String tipo) =>
      api.getBytes('$percorsoPatrimonio/identifica/documento/$catastoId', query: {'tipo': tipo});

  /// Chiede al portale la planimetria o la mappa (sessione Visure aperta per conto dell'ente): il lavoro.
  Future<Map<String, dynamic>> chiediDocumentoCatasto(int catastoId, String tipo) async {
    final r = await api.post('$percorsoPatrimonio/identifica/documento/$catastoId', {'tipo': tipo}) as Map<String, dynamic>;
    return r['lavoro'] as Map<String, dynamic>;
  }

  Future<Map<String, dynamic>> popolaCatasto() async =>
      await api.post('$percorsoPatrimonio/catasto/popola', const <String, dynamic>{}) as Map<String, dynamic>;

  Future<Map<String, dynamic>> ricercheCatasto() async =>
      await api.get('$percorsoPatrimonio/catasto/ricerca') as Map<String, dynamic>;

  Future<Map<String, dynamic>> avviaRicercaCatasto(String belfiore) async =>
      await api.post('$percorsoPatrimonio/catasto/ricerca', {'belfiore': belfiore}) as Map<String, dynamic>;

  Future<Map<String, dynamic>> scaricoCatastoEnte({List<String> documenti = const ['planimetria', 'mappa']}) async =>
      await api.post('$percorsoPatrimonio/visure/lavori/catasto_ente', {'documenti': documenti, 'solo_mancanti': true})
          as Map<String, dynamic>;

  Future<Map<String, dynamic>> importa(String tabella, String nome, Uint8List bytes, {required bool conferma}) async =>
      await api.postMultipart('$percorsoPatrimonio/$tabella/importa',
          campi: {'conferma': conferma ? '1' : '0'}, campoFile: 'file', bytes: bytes, nomeFile: nome) as Map<String, dynamic>;
}
