import 'dart:typed_data';

import '../../api/api_client.dart';

/// Chiamate all'API dell'area contratti (`/api/v1/contratti`, api/src/routers/contratti.py): i
/// contratti, gli operatori e i vocabolari sono le tabelle dell'archivio (id interi), tutte modificabili
/// in AURA dal 18/12/2026.
class ContrattiApi {
  ContrattiApi(this.api);

  final ApiClient api;

  static const base = '/api/v1/contratti';

  List<Map<String, dynamic>> _lista(dynamic v, String chiave) =>
      ((v as Map<String, dynamic>)[chiave] as List).cast<Map<String, dynamic>>();

  // --- Tabelle di riferimento ---

  /// tipi, classificazioni, categorie, fasi, tipi_ruolo, codici, rup, famiglie.
  Future<Map<String, dynamic>> riferimenti() async => await api.get('$base/riferimenti') as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> voci(String tabella) async => _lista(await api.get('$base/tabelle/$tabella'), 'voci');

  Future<Map<String, dynamic>> nuovaVoce(String tabella, Map<String, dynamic> dati) async =>
      await api.post('$base/tabelle/$tabella', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaVoce(String tabella, Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/tabelle/$tabella/$id', dati) as Map<String, dynamic>;

  Future<void> eliminaVoce(String tabella, Object id) => api.delete('$base/tabelle/$tabella/$id');

  /// «Importa i tipi di ruolo» (amministratore). Senza [conferma] l'anteprima: {importabile, motivo,
  /// colonne, voci, gia_presenti}; con [conferma] aggiunge le voci [nomi] (null: tutte): {aggiunti, nomi}.
  Future<Map<String, dynamic>> importaTipiRuolo({bool conferma = false, List<String>? nomi}) async =>
      await api.post('$base/tabelle/tipi-ruolo/importa', {'conferma': conferma, 'nomi': ?nomi}) as Map<String, dynamic>;

  // --- Operatori ---

  Future<List<Map<String, dynamic>>> operatori({String q = '', String tipo = ''}) async =>
      _lista(await api.get('$base/operatori', query: {'q': q, 'tipo': tipo, 'limit': '5000'}), 'operatori');

  /// Operatori e quanti per tipo (`per_tipo`: impresa, professionista, ente, "" senza tipo).
  Future<Map<String, dynamic>> operatoriConConteggi({String q = '', String tipo = ''}) async =>
      (await api.get('$base/operatori', query: {'q': q, 'tipo': tipo, 'limit': '5000'})) as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> autocompletaOperatori(String q) async =>
      _lista(await api.get('$base/operatori/autocompleta', query: {'q': q}), 'operatori');

  Future<Map<String, dynamic>> nuovoOperatore(Map<String, dynamic> dati) async =>
      await api.post('$base/operatori', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaOperatore(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/operatori/$id', dati) as Map<String, dynamic>;

  /// L'operatore non si cancella: si chiude la validità (valido_al).
  Future<void> eliminaOperatore(Object id) => api.delete('$base/operatori/$id');

  /// {creati, aggiornati, scartati: [{riga, motivo}]}
  Future<Map<String, dynamic>> importaOperatori(String nome, Uint8List bytes) async =>
      await api.postMultipart('$base/operatori/importa', campi: const {}, campoFile: 'file', bytes: bytes, nomeFile: nome)
          as Map<String, dynamic>;

  /// Percorso del CSV (per salvaFile); [modello]: solo le intestazioni.
  String percorsoCsvOperatori() => '$base/operatori/csv';

  // --- RUP (anagrafica e importazione da Word) ---

  /// {rup: [...], riservati_visibili, segnaposto}; codice fiscale e data di nascita solo con «Usa».
  Future<Map<String, dynamic>> rup() async => await api.get('$base/rup') as Map<String, dynamic>;

  /// Modifica a mano di un RUP (non l'e-mail, che usano i contratti): restituisce la riga aggiornata.
  Future<Map<String, dynamic>> modificaRup(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/rup/$id', dati) as Map<String, dynamic>;

  /// Le due righe da unire, con i contratti di ciascuna (solo amministratore):
  /// {tieni, doppione, campi: [{campo, etichetta}]}
  Future<Map<String, dynamic>> anteprimaUnioneRup(Object tieni, Object doppione) async =>
      await api.get('$base/rup/unione?tieni=$tieni&doppione=$doppione') as Map<String, dynamic>;

  /// Unisce [doppione] in [tieni]; [scelte]: campo -> «tieni» o «doppione»; con [eliminaDoppione]
  /// il doppione (rimasto senza contratti) si elimina. {contratti_spostati, doppione_eliminato}
  Future<Map<String, dynamic>> unisciRup(Object tieni, Object doppione, Map<String, String> scelte,
          {bool eliminaDoppione = false}) async =>
      await api.post('$base/rup/$tieni/unisci',
          {'doppione_id': doppione, 'scelte': scelte, 'elimina_doppione': eliminaDoppione}) as Map<String, dynamic>;

  /// Cosa comporta eliminare un RUP (solo amministratore): {id, nome_rup, email, contratti,
  /// contratti_chiusi, da_riversare, altri_riferimenti}
  Future<Map<String, dynamic>> anteprimaEliminazioneRup(Object id) async =>
      await api.get('$base/rup/$id/eliminazione') as Map<String, dynamic>;

  /// Elimina un RUP; se ha contratti passano a [riversaA] (id di un altro RUP), obbligatorio.
  Future<void> eliminaRup(Object id, {Object? riversaA}) =>
      api.delete('$base/rup/$id${riversaA == null ? '' : '?riversa_a=$riversaA'}');

  /// {modello, nomi, cognomi, separatore, parole_multiple, segnaposto, ad_configurato}
  Future<Map<String, dynamic>> impostazioniImportRup() async =>
      await api.get('$base/rup/import/impostazioni') as Map<String, dynamic>;

  Future<Map<String, dynamic>> salvaImpostazioniImportRup(Map<String, dynamic> dati) async =>
      await api.put('$base/rup/import/impostazioni', dati) as Map<String, dynamic>;

  /// Primo tempo: l'elenco in Word, Excel, LibreOffice o CSV (non si salva), la `modalita` e, se ci sono, le credenziali di Active Directory (non
  /// si salvano). {file, righe, conteggi, ad, regole, campi}
  Future<Map<String, dynamic>> anteprimaImportRup(String nome, Uint8List bytes, Map<String, String> campi) async =>
      await api.postMultipart('$base/rup/import/anteprima', campi: campi, campoFile: 'file', bytes: bytes, nomeFile: nome)
          as Map<String, dynamic>;

  /// Secondo tempo: scrive le righe confermate. {nuovi, aggiornati, invariati, righe}
  /// [modalita]: «importazione» o «aggiornamento». {nuovi, aggiornati, invariati, email_cambiate,
  /// contratti_aggiornati, righe}
  Future<Map<String, dynamic>> confermaImportRup(String file, List<Map<String, dynamic>> righe,
          {String modalita = 'importazione'}) async =>
      await api.post('$base/rup/import/conferma', {'file': file, 'righe': righe, 'modalita': modalita})
          as Map<String, dynamic>;

  /// Ricontrolla le righe dell'anteprima corrette a mano (non scrive nulla):
  /// [{indice, rup_id, dati, data_scritta}] -> {righe: [{indice, dati, avvisi, bloccanti, errori, testi}]}
  Future<List<Map<String, dynamic>>> ricontrollaImportRup(List<Map<String, dynamic>> righe) async =>
      (((await api.post('$base/rup/import/ricontrolla', {'righe': righe})) as Map)['righe'] as List)
          .cast<Map<String, dynamic>>();

  /// Strutture dell'ente (Amministrazione → Strutture), per scegliere l'unità operativa.
  Future<List<Map<String, dynamic>>> strutture() async =>
      ((await api.get('/api/v1/ente/strutture')) as List).cast<Map<String, dynamic>>();

  // --- Contratti ---

  /// Filtri: anno, classificazione_id, categoria (lettere, anche "I|E"), operatore_id, macro,
  /// tipo_contratto_id, padre_id, stato, rup_email, q.
  Future<List<Map<String, dynamic>>> contratti(Map<String, String> filtri) async =>
      _lista(await api.get('$base/contratti', query: {...filtri, 'limit': '5000'}), 'contratti');

  Future<List<int>> anni() async =>
      ((await api.get('$base/contratti/anni') as Map<String, dynamic>)['anni'] as List).cast<int>();

  Future<Map<String, dynamic>> contratto(Object id) async => await api.get('$base/contratti/$id') as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaContratto(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/contratti/$id', dati) as Map<String, dynamic>;

  Future<List<Map<String, dynamic>>> applicativi(Object id) async =>
      _lista(await api.get('$base/contratti/$id/applicativi'), 'contratti');

  /// Interventi collegati al contratto (dal 18/12/2026 si scrivono in AURA).
  Future<List<Map<String, dynamic>>> interventi(Object id) async =>
      _lista(await api.get('$base/contratti/$id/interventi'), 'interventi');

  Future<Map<String, dynamic>> nuovoIntervento(Object contrattoId, Map<String, dynamic> dati) async =>
      await api.post('$base/contratti/$contrattoId/interventi', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaIntervento(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/interventi/$id', dati) as Map<String, dynamic>;

  /// Chiude l'intervento (valido_al): non si cancella.
  Future<void> eliminaIntervento(Object id) => api.delete('$base/interventi/$id');

  /// Storico delle modifiche (trigger del database).
  Future<List<Map<String, dynamic>>> storico(Object id) async => _lista(await api.get('$base/contratti/$id/storico'), 'storico');

  // --- Cronologia (calcolata al volo) ---

  /// {eventi, lacune, tipi, riepilogo, soglia_lacune, cartella, avvisi, avvertenza}
  Future<Map<String, dynamic>> cronologia(Object id, {int sogliaLacune = 90}) async =>
      await api.get('$base/contratti/$id/cronologia', query: {'soglia_lacune': '$sogliaLacune'}) as Map<String, dynamic>;

  /// Percorso dell'esportazione (per salvaFile, con `formato` = csv o docx).
  String percorsoCronologia(Object id) => '$base/contratti/$id/cronologia';

  /// Percorso del documento di una fonte (per salvaFile, con `percorso` relativo alla cartella).
  String percorsoFileCronologia(Object id) => '$base/contratti/$id/cronologia/file';

  // --- Ordini di lavoro ---

  Future<Map<String, dynamic>> ordini(Object contrattoId) async =>
      await api.get('$base/contratti/$contrattoId/ordini') as Map<String, dynamic>;

  Future<Map<String, dynamic>> nuovoOrdine(Object contrattoId, Map<String, dynamic> dati) async =>
      await api.post('$base/contratti/$contrattoId/ordini', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaOrdine(String id, Map<String, dynamic> dati) async =>
      await api.put('$base/ordini/$id', dati) as Map<String, dynamic>;

  Future<void> eliminaOrdine(String id) => api.delete('$base/ordini/$id');

  // --- Ruoli (dal 18/12/2026 modificabili in AURA) ---

  /// {ruoli (chi serve il contratto, dalla v8), ruoli_mappati (servizi professionali), v8, avviso}
  Future<Map<String, dynamic>> ruoli(Object contrattoId) async =>
      await api.get('$base/contratti/$contrattoId/ruoli') as Map<String, dynamic>;

  /// Nuovo ruolo che serve il contratto; con [mappato] il ruolo coperto dal professionista di questo
  /// servizio professionale (indicare il `contratto_servito_id`).
  Future<Map<String, dynamic>> nuovoRuolo(Object contrattoId, Map<String, dynamic> dati, {bool mappato = false}) async =>
      await api.post('$base/contratti/$contrattoId/ruoli${mappato ? '?mappato=1' : ''}', dati) as Map<String, dynamic>;

  Future<Map<String, dynamic>> modificaRuolo(Object id, Map<String, dynamic> dati) async =>
      await api.put('$base/ruoli/$id', dati) as Map<String, dynamic>;

  /// Chiude il ruolo (valido_al): non si cancella.
  Future<void> eliminaRuolo(Object id) => api.delete('$base/ruoli/$id');
}
