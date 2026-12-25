import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'api_patrimonio.dart';
import 'visure_sessione.dart';

/// Visure → Scarica → «Elenco degli immobili dell'ente» (21/12/2026). Chi entra nell'area riservata come incaricato
/// dell'ente («Stai operando per conto di …», scelto con «Cambia utenza») vede nella Consultazione personale gli
/// immobili dell'ente: AURA ne legge l'elenco (nessun documento) e lo confronta con il Catasto di AURA. Qui: il pulsante
/// per leggerlo, l'ultimo confronto (abbinati, da abbinare con la sede proposta, solo in AURA), se la visura c'è anche
/// in XML e il CSV per gli operatori. Primo passo per popolare e collegare il Catasto alle sedi.
class ElencoEnteVisure extends StatefulWidget {
  const ElencoEnteVisure({super.key});

  @override
  State<ElencoEnteVisure> createState() => _ElencoEnteVisureState();
}

class _ElencoEnteVisureState extends State<ElencoEnteVisure> {
  late final SessioneVisure _sessione = context.read<SessioneVisure>();
  Map<String, dynamic>? _elenco;
  bool _caricato = false;
  bool _avvio = false;
  bool _popola = true; // 22/12/2026: a fine lettura tutte le unità nella tabella catasto
  Object? _lavoroVisto;

  @override
  void initState() {
    super.initState();
    _carica();
    _sessione.addListener(_dopoLavoro);
  }

  @override
  void dispose() {
    _sessione.removeListener(_dopoLavoro);
    super.dispose();
  }

  /// A lavoro «solo elenco» concluso e salvato, si rilegge il confronto.
  void _dopoLavoro() {
    final l = _sessione.lavoro;
    if (l != null && l['solo_elenco'] == true && l['file_elenco'] != null && _lavoroVisto != _sessione.idLavoro) {
      _lavoroVisto = _sessione.idLavoro;
      _carica();
    }
  }

  Future<void> _carica() async {
    try {
      final e = await _sessione.ap.elencoEnte();
      if (mounted) {
        setState(() {
          _elenco = e;
          _caricato = true;
        });
      }
    } catch (_) {
      if (mounted) setState(() => _caricato = true);
    }
  }

  Future<void> _avvia() async {
    setState(() => _avvio = true);
    try {
      await _sessione.segui(await _sessione.ap.avviaElencoEnte(popola: _popola));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _avvio = false);
    }
  }


  /// 22/12/2026: tutte le unità dell'ultimo elenco nella tabella catasto (le nuove sulla sede di ambito NXXX).
  Future<void> _popolaCatasto() async {
    try {
      final r = await _sessione.ap.popolaCatasto();
      if (mounted) {
        mostraMessaggio(context, 'Catasto: ${r['nuove']} unità nuove (sulle sedi di ambito, da associare in Identifica), '
            '${r['aggiornate']} aggiornate${(r['fuori_ente'] ?? 0) > 0 ? ', ${r['fuori_ente']} fuori dall\'area dell\'ente' : ''}');
      }
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// 22/12/2026: planimetrie dei fabbricati e mappe dei terreni che mancano in archivio, per tutte le unità del catasto.
  Future<void> _scaricaPlanimetrie() async {
    setState(() => _avvio = true);
    try {
      await _sessione.segui(await _sessione.ap.scaricoCatastoEnte());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _avvio = false);
    }
  }

  Future<void> _scaricaFile(String campo) async {
    final percorso = _elenco?[campo] as String?;
    if (percorso == null) return;
    try {
      final byte = await _sessione.ap.fileArchivioVisure(percorso);
      scaricaBytes(byte, percorso.split('/').last);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  String? _motivo() {
    if (!_sessione.puoUsare) return null;
    if (_sessione.lavoroInCorso) return 'C\'è già uno scarico in corso.';
    if (!_sessione.pronta) return 'Prima entra nell\'area riservata dalla scheda Accedi.';
    if (!_sessione.personale) return 'Serve l\'accesso con il canale «Consultazione personale».';
    if (!_sessione.perContoDellEnte) {
      return 'Nell\'area riservata scegli «Cambia utenza» e l\'utenza di lavoro dell\'ente, poi torna alla pagina iniziale: '
          'AURA deve leggere «Stai operando per conto di …» con il codice fiscale dell\'ente (Amministrazione → '
          'Profilo dell\'ente).';
    }
    return null;
  }

  static String _immobile(Map x) => [
        if (x['comune'] != null || x['belfiore'] != null) '${x['comune'] ?? x['belfiore']}',
        if (x['catasto'] != null) '${x['catasto']}',
        if ('${x['sezione'] ?? ''}'.isNotEmpty) 'sez ${x['sezione']}',
        'fg ${x['foglio']} part ${x['particella']}',
        if ('${x['subalterno'] ?? ''}'.isNotEmpty) 'sub ${x['subalterno']}',
      ].join(' ');

  Widget _riepilogo(ThemeData tema, Map<String, dynamic> e) {
    final r = (e['riepilogo'] as Map?) ?? const {};
    final ric = (e['ricognizione'] as Map?) ?? const {};
    final xml = ric['xml'];
    final da = [for (final x in (e['da_abbinare'] as List? ?? const [])) x as Map];
    final solo = [for (final x in (e['solo_aura'] as List? ?? const [])) x as Map];
    final differenze = [for (final x in (e['differenze'] as List? ?? const [])) x as Map];
    final visure = [for (final x in (e['visure_per_soggetto'] as List? ?? const [])) x as Map];
    final errori = [for (final x in (e['errori_visure'] as List? ?? const [])) x as Map];
    final abbinati = (r['abbinati'] ?? 0) as int;
    final totale = abbinati + da.length;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Ultimo elenco: ${formatData(e['creato_il'])}${e['per_conto_di'] != null ? ' · per conto di ${e['per_conto_di']}' : ''}'
          '${e['utente'] != null ? ' · letto da ${e['utente']}' : ''}'),
      const SizedBox(height: 4),
      Text('$totale immobili dell\'Agenzia: $abbinati già nel Catasto di AURA, ${da.length} da abbinare '
          '(${r['con_proposta'] ?? 0} con una sede proposta); ${solo.length} unità solo in AURA'
          '${differenze.isNotEmpty ? '; ${differenze.length} differenze da validare' : ''}',
          key: const ValueKey('riepilogo-elenco-ente'), style: tema.textTheme.titleSmall),
      Text(xml == true
          ? 'Con questo accesso la visura c\'è anche in XML.'
          : xml == false
              ? 'Con questo accesso la visura è solo in PDF: i dati strutturati si leggono dai PDF (Allinea dati).'
              : 'Non è stato possibile verificare se la visura c\'è anche in XML.',
          style: tema.textTheme.bodySmall),
      for (final n in (e['note'] as List? ?? const [])) Text('$n', style: TextStyle(color: Colors.orange.shade800)),
      if (visure.isNotEmpty)
        Text('Visure per soggetto lette: ${visure.length} (${visure.fold<int>(0, (s, v) => s + ((v['unita'] as int?) ?? 0))} unità)'
            '${visure.any((v) => (v['avvisi'] as List? ?? const []).isNotEmpty) ? ' – alcune con avvisi sui totali' : ''}',
            key: const ValueKey('visure-per-soggetto')),
      for (final x in errori)
        Text('Visura per soggetto non ottenuta: ${x['soggetto'] ?? ''} – ${x['provincia'] ?? ''}: ${x['messaggio'] ?? ''}',
            style: TextStyle(color: tema.colorScheme.error)),
      const SizedBox(height: 6),
      Wrap(spacing: 8, children: [
        Row(mainAxisSize: MainAxisSize.min, children: [
          const Text('Il confronto completo:'),
          ScaricaTabella.server(
            key: const ValueKey('scarica-csv-elenco'),
            titolo: 'Confronto del catasto',
            percorso: '$percorsoPatrimonio/visure/archivio/file',
            query: () => {'percorso': '${e['file_csv']}'},
            attivo: e['file_csv'] != null,
          ),
        ]),
        if (e['file_pdf'] != null)
          OutlinedButton.icon(
            key: const ValueKey('scarica-pdf-visure'),
            onPressed: () => _scaricaFile('file_pdf'),
            icon: const Icon(Icons.picture_as_pdf_outlined),
            label: const Text('Scarica tutte le visure (PDF unico)'),
          ),
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('popola-ora'),
            onPressed: _popolaCatasto,
            icon: const Icon(Icons.playlist_add),
            label: const Text('Popola il Catasto da questo elenco'),
          ),
        ),
      ]),
      if (differenze.isNotEmpty)
        ExpansionTile(
          key: const ValueKey('differenze'),
          tilePadding: EdgeInsets.zero,
          title: Text('Differenze da validare (${differenze.length})'),
          subtitle: const Text('Unità già nel Catasto di AURA con dati diversi da quelli della visura'),
          children: [
            for (final x in differenze.take(300))
              ListTile(
                dense: true,
                title: Text('${x['sede']} — ${_immobile(x)}'),
                subtitle: Text('${x['campo'] == 'superficie_catastale' ? 'superficie catastale m²' : x['campo']}: '
                    'AURA ${x['aura'] ?? '—'} · Agenzia ${x['agenzia']}'),
              ),
          ],
        ),
      if (da.isNotEmpty)
        ExpansionTile(
          key: const ValueKey('da-abbinare'),
          tilePadding: EdgeInsets.zero,
          title: Text('Da abbinare (${da.length})'),
          children: [
            for (final x in da.take(300))
              ListTile(
                dense: true,
                leading: Icon(x['proposta'] != null ? Icons.lightbulb_outline : Icons.help_outline,
                    color: x['proposta'] != null ? Colors.orange.shade800 : tema.colorScheme.onSurfaceVariant),
                title: Text('${_immobile(x)}${'${x['indirizzo'] ?? ''}'.isNotEmpty ? ' — ${x['indirizzo']}' : ''}'),
                subtitle: Text(x['proposta'] != null
                    ? 'Proposta: ${(x['proposta'] as Map)['sede']} (${(x['proposta'] as Map)['motivo']})'
                    : 'Nessuna proposta: va abbinato a mano'),
              ),
            if (da.length > 300) const ListTile(dense: true, title: Text('… gli altri nel file del confronto')),
          ],
        ),
      if (solo.isNotEmpty)
        ExpansionTile(
          key: const ValueKey('solo-aura'),
          tilePadding: EdgeInsets.zero,
          title: Text('Solo nel Catasto di AURA (${solo.length})'),
          subtitle: const Text('Non intestate all\'ente, soppresse o con i subalterni cambiati: da verificare'),
          children: [
            for (final x in solo.take(300)) ListTile(dense: true, title: Text('${x['sede']} — ${_immobile(x)}')),
            if (solo.length > 300) const ListTile(dense: true, title: Text('… le altre nel file del confronto')),
          ],
        ),
    ]);
  }

  @override
  Widget build(BuildContext context) {
    context.watch<SessioneVisure>();
    final tema = Theme.of(context);
    final motivo = _motivo();
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      Text('Elenco degli immobili dell\'ente', style: tema.textTheme.titleMedium),
      const SizedBox(height: 4),
      Text('Con l\'accesso come incaricato dell\'ente, AURA legge dalla Consultazione personale l\'elenco di tutti gli '
          'immobili intestati all\'ente (senza scaricare documenti) e lo confronta con il Catasto di AURA: quelli già '
          'presenti, quelli da abbinare a una sede (con una proposta da foglio e particella o dall\'indirizzo) e quelli '
          'che AURA ha ma l\'Agenzia no.',
          style: tema.textTheme.bodySmall),
      const SizedBox(height: 8),
      Wrap(spacing: 12, runSpacing: 4, crossAxisAlignment: WrapCrossAlignment.center, children: [
        AzioneModifica(
          child: FilledButton.tonalIcon(
            key: const ValueKey('avvia-elenco-ente'),
            onPressed: motivo == null && !_avvio ? _avvia : null,
            icon: const Icon(Icons.format_list_numbered),
            label: const Text('Leggi l\'elenco degli immobili dell\'ente'),
          ),
        ),
        Row(mainAxisSize: MainAxisSize.min, children: [
          Checkbox(key: const ValueKey('popola-catasto'), value: _popola, onChanged: (v) => setState(() => _popola = v ?? false)),
          const Text('e popola il Catasto con tutte le unità'),
        ]),
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('scarica-planimetrie'),
            onPressed: motivo == null && !_avvio ? _scaricaPlanimetrie : null,
            icon: const Icon(Icons.architecture),
            label: const Text('Scarica planimetrie e mappe che mancano'),
          ),
        ),
      ]),
      if (motivo != null) ...[
        const SizedBox(height: 4),
        Text(motivo, style: tema.textTheme.bodySmall),
      ],
      const SizedBox(height: 8),
      if (!_caricato)
        const LinearProgressIndicator()
      else if (_elenco == null)
        Text('Nessun elenco letto finora.', style: tema.textTheme.bodySmall)
      else
        _riepilogo(tema, _elenco!),
    ]);
  }
}
