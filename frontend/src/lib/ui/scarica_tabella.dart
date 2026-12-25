import 'dart:async';

import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import 'comuni.dart';
import 'permessi.dart';
import 'trasparenza/browser.dart' show scaricaBytes;

/// Formati del menu «Scarica» (valore dell'API, testo).
const formatiTabella = [('xlsx', 'Excel (.xlsx)'), ('ods', 'LibreOffice / OpenOffice (.ods)'), ('csv', 'CSV')];

/// Voci con elenchi di persone: chi ha «Usa» li vede e li modifica, ma li scarica solo l'amministratore (23/12/2026).
const vociSoloAdmin = {'amministrazione.rup', 'amministrazione.utenti', 'amministrazione.gruppi'};

/// Il numero di un importo o di un conteggio che l'API manda come testo («1234.50»); null se non è un numero.
num? numero(Object? v) => v is num ? v : num.tryParse('${v ?? ''}');

/// AURA – «Scarica» di una tabella in Excel, LibreOffice/OpenOffice o CSV.
///
/// Regola dell'utente del 23/12/2026: ogni finestra che mostra una tabella (o un elenco che di fatto lo è)
/// permette di scaricarla a chi ha il permesso «Usa»; con «Mostra» il pulsante resta visibile ma disattivato
/// ([AzioneModifica]) e l'API rifiuta (403). La controlla test/scarica_tabella_test.dart: una tabella nuova senza
/// questo componente (o senza un motivo scritto) fa fallire i test. Vedi CONTRIBUTING.md.
///
/// ```dart
/// ScaricaTabella(titolo: 'Scadenze', intestazioni: const ['Data', 'Oggetto'], righe: () => [for (final s in scadenze) [s['data'], s['oggetto']]])
/// ```
/// Si scaricano TUTTE le righe che corrispondono ai filtri, non solo quelle a video: [righe] può essere asincrona
/// (es. legge le altre pagine); per gli elenchi impaginati dal server c'è [ScaricaTabella.server]. Le celle: numeri come
/// numeri, date in ISO come arrivano dall'API (il server ne fa date vere), codici come testo. Mai token o password.
///
/// Elenchi che a video si fermano alle ultime N righe (utente, 25/12/2026): con [visibili] e [tutte] si chiede se scaricare le righe
/// a video o tutte; la domanda non compare se a video ci sono già tutte.
///
/// TabellaScheda e GrigliaPatrimonio lo contengono già.
class ScaricaTabella extends StatelessWidget {
  const ScaricaTabella({
    super.key,
    required this.titolo,
    required List<String> this.intestazioni,
    required FutureOr<List<List<Object?>>> Function() this.righe,
    this.voce,
    this.consultazione,
    this.compatto,
    this.attivo = true,
    this.persone = false,
    this.visibili,
    this.tutte,
  })  : percorso = null,
        query = null,
        altreVoci = const [],
        suAltra = null;

  /// Da un elenco di oggetti dell'API: [colonne] = titolo → campo, o funzione dell'oggetto (`(r) => ...`).
  /// Disattivato se l'elenco è vuoto.
  ScaricaTabella.mappe({
    super.key,
    required this.titolo,
    required Iterable<Map> elenco,
    required Map<String, Object> colonne,
    this.voce,
    this.consultazione,
    this.compatto,
    this.persone = false,
    int? limite,
    int? totale,
    Future<Iterable<Map>> Function()? tutte,
  })  : intestazioni = [...colonne.keys],
        righe = (() => _daMappe(elenco, colonne)),
        visibili = tutte != null && (totale != null ? totale > elenco.length : limite != null && elenco.length >= limite) ? elenco.length : null,
        tutte = tutte == null ? null : (() async => _daMappe(await tutte(), colonne)),
        attivo = elenco.isNotEmpty,
        percorso = null,
        query = null,
        altreVoci = const [],
        suAltra = null;

  /// Il file lo prepara il server: GET [percorso] con [query] e `formato`.
  const ScaricaTabella.server({
    super.key,
    required this.titolo,
    required String this.percorso,
    this.query,
    this.voce,
    this.consultazione,
    this.compatto,
    this.attivo = true,
    this.altreVoci = const [],
    this.suAltra,
  })  : visibili = null,
        tutte = null,
        intestazioni = null,
        persone = false,
        righe = null;

  /// Nome della tabella: del foglio e, ripulito, del file.
  final String titolo;
  final List<String>? intestazioni;
  final FutureOr<List<List<Object?>>> Function()? righe;

  /// Quante voci si vedono, se l'elenco a video è tagliato (null: ci sono tutte), e da dove si leggono tutte.
  final int? visibili;
  final Future<List<List<Object?>>> Function()? tutte;

  static List<List<Object?>> _daMappe(Iterable<Map> elenco, Map<String, Object> colonne) => [
        for (final r in elenco) [for (final c in colonne.values) c is String ? r[c] : (c as Object? Function(Map))(r)],
      ];

  /// Tutte le voci di un elenco impaginato: [pagina] riceve quante ne sono già state lette. Oltre [massimo] conviene restringere.
  static Future<List<Map>> tutteLePagine(int totale, Future<List> Function(int lette) pagina, {int massimo = 10000}) async {
    if (totale > massimo) throw 'Sono $totale voci: restringi i filtri (al massimo $massimo alla volta)';
    final voci = <Map>[];
    while (voci.length < totale) {
      final altre = await pagina(voci.length);
      if (altre.isEmpty) break;
      voci.addAll(altre.cast<Map>());
    }
    return voci;
  }

  /// Le righe a video o tutte? null: annullato.
  Future<bool?> _chiediTutte(BuildContext context) => showDialog<bool>(
        context: context,
        builder: (c) => PointerInterceptor(
          child: AlertDialog(
            title: const Text('Quali righe?'),
            content: Text('A video ci sono solo $visibili voci: ce ne sono altre.'),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c), child: const Text('Annulla')),
              OutlinedButton(onPressed: () => Navigator.pop(c, false), child: Text('Solo le $visibili a video')),
              FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Tutte')),
            ],
          ),
        ),
      );
  final String? percorso;
  final Map<String, String> Function()? query;

  /// Voce del menu (common/gruppi.py); null: quella della scheda aperta ([voceCorrente]).
  final String? voce;

  /// Sola consultazione decisa da chi chiama (null: quella della voce o della scheda aperta).
  final bool? consultazione;

  /// Solo l'icona; null: solo sugli schermi piccoli.
  final bool? compatto;
  final bool attivo;

  /// Elenco di persone: lo scarica solo l'amministratore (come le voci di [vociSoloAdmin]).
  final bool persone;

  /// Voci in più del menu (valore, testo), dopo i formati: es. «Reimporta».
  final List<(String, String)> altreVoci;
  final ValueChanged<String>? suAltra;

  Future<void> _scarica(BuildContext context, String formato) async {
    var leggi = righe;
    if (visibili != null && tutte != null) {
      final scelta = await _chiediTutte(context);
      if (scelta == null || !context.mounted) return;
      if (scelta) leggi = tutte;
    }
    final api = apiDi(context);
    final chiave = voce ?? voceCorrente(context) ?? 'home';
    final nome = titolo.toLowerCase().replaceAll(RegExp(r'[^a-z0-9àèéìòù]+'), '_').replaceAll(RegExp(r'^_|_$'), '');
    try {
      final byte = percorso != null
          ? await api.getBytes(percorso!, query: {...?query?.call(), 'formato': formato})
          : await api.postBytes('/api/v1/tabelle/scarica', {
              'voce': chiave,
              'titolo': titolo,
              'formato': formato,
              'intestazioni': intestazioni,
              if (persone) 'persone': true,
              'righe': [for (final r in await leggi!()) [for (final v in r) _cella(v)]],
            });
      scaricaBytes(byte, '$nome.$formato');
    } catch (e) {
      if (context.mounted) mostraErrore(context, e);
    }
  }

  static Object? _cella(Object? v) => switch (v) {
        null || num() || bool() || String() => v,
        DateTime() => v.toIso8601String(),
        Iterable() => v.where((x) => x != null).join(', '),
        _ => '$v',
      };

  /// PointerInterceptor: il menu può aprirsi sopra la mappa o un PDF (iframe), che riceverebbero i clic.
  static PopupMenuItem<String> _voceMenu(String valore, String testo) => PopupMenuItem(
        value: valore,
        padding: EdgeInsets.zero,
        child: PointerInterceptor(
          child: Container(
            constraints: const BoxConstraints(minHeight: 48),
            padding: const EdgeInsets.symmetric(horizontal: 16),
            alignment: Alignment.centerLeft,
            child: Text(testo),
          ),
        ),
      );

  @override
  Widget build(BuildContext context) {
    final soloIcona = compatto ?? schermoPiccolo(context);
    final riservato = (persone || vociSoloAdmin.contains(voce ?? voceCorrente(context))) && !(utenteDi(context)?.isAdmin ?? true);
    return AzioneModifica(
      consultazione: consultazione ?? (voce == null ? null : solaLetturaVoce(context, voce!)),
      child: PopupMenuButton<String>(
        tooltip: riservato ? 'Lo scarica solo l\'amministratore' : 'Scarica la tabella',
        enabled: attivo && !riservato,
        icon: soloIcona ? const Icon(Icons.download_outlined) : null,
        onSelected: (v) => formatiTabella.any((f) => f.$1 == v) ? _scarica(context, v) : suAltra?.call(v),
        itemBuilder: (_) => [
          for (final (formato, testo) in formatiTabella) _voceMenu(formato, testo),
          if (altreVoci.isNotEmpty) const PopupMenuDivider(),
          for (final (valore, testo) in altreVoci) _voceMenu(valore, testo),
        ],
        child: soloIcona
            ? null
            : const Padding(
                padding: EdgeInsets.all(8),
                child: Row(mainAxisSize: MainAxisSize.min, children: [
                  Icon(Icons.download_outlined, size: 20),
                  SizedBox(width: 6),
                  Text('Scarica'),
                  Icon(Icons.arrow_drop_down, size: 20),
                ]),
              ),
      ),
    );
  }
}
