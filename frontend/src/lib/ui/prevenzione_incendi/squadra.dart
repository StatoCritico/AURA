import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../energia/sottoschede.dart' show dataItaliana;
import '../patrimonio/api_patrimonio.dart';
import '../scarica_tabella.dart';
import 'comuni_pi.dart';

/// Squadra antincendio di una sede: dati della sede, classi della RTV V.11, calcolo dei componenti aggiuntivi
/// (A + B + C) × D del D.M. 19/3/2015 (Titolo V), attività soggette con lo storico, posti letto proposti da SISEPS
/// e scadenze del piano di adeguamento.
class SquadraAntincendio extends StatefulWidget {
  const SquadraAntincendio({super.key});

  @override
  State<SquadraAntincendio> createState() => _SquadraAntincendioState();
}

class _SquadraAntincendioState extends State<SquadraAntincendio> {
  List<Voce> _sedi = const [];
  String? _erroreSedi;
  int? _sede;
  Future<Map<String, dynamic>>? _dati;
  Future<List<dynamic>>? _fasi;
  Future<List<Map<String, dynamic>>>? _squadre;

  @override
  void initState() {
    super.initState();
    final api = context.read<ApiClient>();
    ApiPatrimonio(api).voci('sedi', filtri: const {'tipo': 'edificio', 'dismessa': '0'}).then((v) {
      if (mounted) setState(() => _sedi = v);
    }, onError: (Object e) {
      if (mounted) setState(() => _erroreSedi = 'Elenco delle sedi non disponibile: $e');
    });
    _fasi = api.get('$percorsoPrevenzione/fasi-2015').then((r) => (r as Map<String, dynamic>)['fasi'] as List);
  }

  void _scegli(int? id) {
    setState(() {
      _squadre = id == null
          ? null
          : ApiPatrimonio(context.read<ApiClient>()).tutte('pi_sgsa', {'sede_id': '$id'}).then((r) => r.righe);
      _sede = id;
      _dati = id == null
          ? null
          : context.read<ApiClient>().get('$percorsoPrevenzione/sedi/$id').then((r) => r as Map<String, dynamic>);
    });
  }

  @override
  Widget build(BuildContext context) {
    return ListView(padding: const EdgeInsets.all(16), children: [
      Row(children: [
        const Text('Sede: '),
        const SizedBox(width: 8),
        Expanded(
          child: DropdownButton<int>(
            isExpanded: true,
            value: _sede,
            hint: const Text('Scegli una sede'),
            items: [for (final v in _sedi) DropdownMenuItem(value: v.id, child: Text(v.etichetta))],
            onChanged: _scegli,
          ),
        ),
      ]),
      if (_erroreSedi != null) Text(_erroreSedi!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
      const SizedBox(height: 12),
      if (_dati != null)
        FutureBuilder<Map<String, dynamic>>(
          future: _dati,
          builder: (context, s) {
            if (s.hasError) return Text('Riepilogo non disponibile: ${s.error}');
            if (!s.hasData) return const Center(child: CircularProgressIndicator());
            final componenti = (s.data!['squadra'] as Map<String, dynamic>)['componenti'] as num?;
            return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              _Riepilogo(dati: s.data!),
              FutureBuilder<List<Map<String, dynamic>>>(
                future: _squadre,
                builder: (context, r) => _Confronto(componenti: componenti, righe: r.data, errore: r.error),
              ),
            ]);
          },
        ),
      const SizedBox(height: 16),
      FutureBuilder<List<dynamic>>(
        future: _fasi,
        builder: (context, s) {
          final fasi = s.data ?? const [];
          if (fasi.isEmpty) return const SizedBox.shrink();
          return Card(
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
                Row(children: [
                  Expanded(child: Text('Piano di adeguamento (D.M. 19/3/2015)', style: Theme.of(context).textTheme.titleSmall)),
                  ScaricaTabella.mappe(titolo: 'Piano di adeguamento', compatto: true, elenco: fasi.cast<Map<String, dynamic>>(), colonne: const {
                    'Articolo': 'articolo', 'Fase': 'fase', 'Scadenza': 'scadenza', 'Descrizione': 'descrizione', 'Norma': 'norma',
                  }),
                ]),
                for (final f in fasi.cast<Map<String, dynamic>>())
                  Text('${f['articolo']} fase ${f['fase']}: ${dataItaliana(f['scadenza'])} – ${f['descrizione']}'
                      '${f['norma'] != null ? ' (${f['norma']})' : ''}'),
              ]),
            ),
          );
        },
      ),
    ]);
  }
}

/// Il calcolo accanto agli addetti scritti in Squadre e CGE per la stessa sede.
class _Confronto extends StatelessWidget {
  const _Confronto({required this.componenti, required this.righe, required this.errore});

  final num? componenti;
  final List<Map<String, dynamic>>? righe;
  final Object? errore;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final r = righe ?? const <Map<String, dynamic>>[];
    final conNumero = r.where((x) => x['addetti_squadra'] != null);
    final addetti = conNumero.fold<num>(0, (a, x) => a + (x['addetti_squadra'] as num));
    String esito() {
      if (errore != null) return 'Confronto non disponibile: $errore';
      if (righe == null) return 'Lettura in corso…';
      if (r.isEmpty) return 'La sede non è in Squadre e CGE.';
      if (conNumero.isEmpty) return 'In Squadre e CGE manca il numero degli addetti.';
      if (componenti == null) return 'Il calcolo non è completo: mancano dei dati della sede.';
      final d = addetti - componenti!;
      if (d == 0) return 'Coincide con il calcolo.';
      return '${d.abs()} in ${d > 0 ? 'più' : 'meno'} del calcolo ($componenti).';
    }

    final diverso = componenti != null && conNumero.isNotEmpty && addetti != componenti;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text('Confronto con Squadre e CGE', style: tema.textTheme.titleSmall),
          for (final x in conNumero) Text('${x['denominazione']}: ${x['addetti_squadra']} addetti di squadra'),
          Text(esito(), style: diverso && errore == null ? TextStyle(color: coloreAvviso(context)) : null),
        ]),
      ),
    );
  }
}

class _Riepilogo extends StatelessWidget {
  const _Riepilogo({required this.dati});

  final Map<String, dynamic> dati;

  static const _nomi = {
    'max_comparto': 'compartimento più grande (m²)',
    'altezza_ai': 'altezza antincendio (m)',
    'scale_protette': 'scale protette (sì/no)',
    'posti_letto': 'posti letto',
    'irai_full': 'rivelazione incendi in tutti i locali (sì/no)',
  };

  String _num(Object? v) => v == null ? '–' : '$v'.replaceAll('.', ',');

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final d = dati['dati'] as Map<String, dynamic>;
    final sq = dati['squadra'] as Map<String, dynamic>;
    final rtv = dati['rtv_v11'] as Map<String, dynamic>;
    final siseps = dati['siseps'] as Map<String, dynamic>?;
    final mancanti = (sq['mancanti'] as List).cast<String>();
    final attivita = (dati['attivita'] as List).cast<Map<String, dynamic>>();
    String siNo(Object? v) => v == null ? '–' : (v == true ? 'sì' : 'no');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Dati antincendio della sede', style: tema.textTheme.titleSmall),
            Text('Altezza antincendio ${_num(d['altezza_ai'])} m · compartimento più grande ${_num(d['max_comparto'])} m² · '
                'scale protette ${siNo(d['scale_protette'])} · rivelazione in tutti i locali ${siNo(d['irai_full'])} · '
                'posti letto ${_num(d['posti_letto'])}'),
            Text('${dati['comando_vvf'] ?? 'Comando VVF: comune senza provincia'} · n. di posizione ${d['num_pos'] ?? '–'} · '
                'regola tecnica ${d['pi_regola_tecnica'] ?? '–'}'),
            if (siseps != null)
              Text('SISEPS ${siseps['anno']}: ${siseps['posti_letto']} posti letto (${(siseps['strutture'] as List).join(', ')})'
                  '${d['posti_letto'] == null ? ' – proposta: scrivili nella sede' : ''}'),
            const SizedBox(height: 4),
            Text('I dati si correggono in Patrimonio → Sedi (o nella scheda della sede).',
                style: tema.textTheme.bodySmall),
          ]),
        ),
      ),
      Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Text('Squadra antincendio (D.M. 19/3/2015, Titolo V): (A + B + C) × D', style: tema.textTheme.titleSmall),
            Text('A ${_num(sq['a'])} · B ${_num(sq['b'])} · C ${_num(sq['c'])} · D ${_num(sq['d'])}'),
            if (sq['componenti'] != null)
              Text('Componenti aggiuntivi della squadra: ${sq['componenti']}',
                  style: tema.textTheme.titleMedium?.copyWith(fontWeight: FontWeight.bold))
            else
              Text('Mancano: ${mancanti.map((m) => _nomi[m] ?? m).join(', ')}', style: TextStyle(color: tema.colorScheme.error)),
            for (final n in (sq['note'] as List).cast<String>()) Text(n, style: tema.textTheme.bodySmall),
            const SizedBox(height: 6),
            Text('RTV V.11 (D.M. 29/3/2021): classe di quota ${rtv['quota'] ?? '–'}, classe per posti letto ${rtv['posti_letto'] ?? '–'}'
                '${dati['struttura_sanitaria'] == true ? '' : ' (la sede non ha un\'attività 68 registrata)'}'),
          ]),
        ),
      ),
      Card(
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
            Row(children: [
              Expanded(child: Text('Attività soggette', style: tema.textTheme.titleSmall)),
              ScaricaTabella.mappe(titolo: 'Attività soggette della sede', compatto: true, elenco: attivita, colonne: {
                'Codice': 'codice', 'Padiglione': 'padiglione', 'Stato': 'stato', 'Permesso': 'tipo_permesso', 'Data SCIA': 'data_scia',
                'Ultimo rinnovo': 'data_rinnovo', 'Prossimo rinnovo': 'prossimo_rinnovo', 'Ogni (anni)': 'rinnovo_anni',
                'Pratiche': (a) => (a['pratiche'] as List).length,
              }),
            ]),
            if (attivita.isEmpty) const Text('Nessuna attività registrata (Prev. incendi → Attività soggette)'),
            for (final a in attivita)
              Padding(
                padding: const EdgeInsets.only(top: 6),
                child: Text(
                  '${a['codice']}${a['padiglione'] != null ? ' (padiglione ${a['padiglione']})' : ''} – ${a['stato']} · '
                  '${a['tipo_permesso'] ?? 'permesso –'} del ${dataItaliana(a['data_scia'])} · ultimo rinnovo ${dataItaliana(a['data_rinnovo'])} · '
                  'prossimo ${dataItaliana(a['prossimo_rinnovo'])} (ogni ${a['rinnovo_anni']} anni) · ${(a['pratiche'] as List).length} pratiche',
                ),
              ),
          ]),
        ),
      ),
    ]);
  }
}
