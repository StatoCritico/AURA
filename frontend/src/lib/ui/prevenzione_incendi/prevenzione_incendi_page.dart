import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../manutenzione/documenti_cartella.dart';
import '../patrimonio/api_patrimonio.dart';
import '../patrimonio/edifici_mappa_page.dart';
import '../patrimonio/navigazione.dart';
import '../patrimonio/pagina_tabella.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';

const percorsoPrevenzione = '/api/v1/prevenzione-incendi';

/// Voce «Prev. incendi» del menu (21/12/2026), fra Manutenzione ed Energia: Sedi (elenco degli edifici con la
/// mappa 2D/3D, come Manutenzione), Attività soggette delle sedi e storico delle pratiche, Scadenze dei rinnovi
/// periodici, Squadra antincendio (D.M. 19/3/2015, Titolo V, e classi della RTV V.11) ed Elenco DPR 151
/// (Allegato I, con le attività in evidenza).
class PrevenzioneIncendiPage extends StatefulWidget {
  const PrevenzioneIncendiPage({super.key});

  static const voci = <(IconData, String)>[
    (Icons.apartment_outlined, 'Sedi'),
    (Icons.local_fire_department_outlined, 'Attività soggette'),
    (Icons.event_outlined, 'Scadenze'),
    (Icons.folder_outlined, 'Documenti VVF'),
    (Icons.groups_outlined, 'Squadra antincendio'),
    (Icons.list_alt_outlined, 'Elenco DPR 151'),
  ];

  @override
  State<PrevenzioneIncendiPage> createState() => _PrevenzioneIncendiPageState();
}

class _PrevenzioneIncendiPageState extends State<PrevenzioneIncendiPage> with SingleTickerProviderStateMixin {
  final _navigatore = NavigatorePatrimonio();
  late final List<int> _visibili = [
    for (final (i, v) in PrevenzioneIncendiPage.voci.indexed)
      if (vedeScheda(context, 'prevenzione_incendi', v.$2)) i,
  ];
  late final TabController _schede = TabController(length: _visibili.length, vsync: this);

  static const _pagine = <Widget>[
    EdificiMappaPage(titolo: 'Prev. incendi'),
    AttivitaSoggette(),
    ScadenzeAntincendio(),
    DocumentiCartella(materia: 'antincendio'),
    SquadraAntincendio(),
    PaginaTabella(tabella: 'pi_attivita'),
  ];

  @override
  void dispose() {
    _schede.dispose();
    _navigatore.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return ChangeNotifierProvider<NavigatorePatrimonio>.value(
      value: _navigatore,
      child: Column(children: [
        BarraSchede(controller: _schede, schede: [
          for (final i in _visibili)
            Scheda(Icon(PrevenzioneIncendiPage.voci[i].$1), PrevenzioneIncendiPage.voci[i].$2),
        ]),
        Expanded(
          child: TabBarView(controller: _schede, physics: const NeverScrollableScrollPhysics(), children: [
            for (final i in _visibili)
              PermessoScheda.di(context, 'prevenzione_incendi', PrevenzioneIncendiPage.voci[i].$2, child: _pagine[i]),
          ]),
        ),
      ]),
    );
  }
}

/// Attività soggette: le attività delle sedi (una per tipo, padiglione facoltativo, SCIA/DIA/CPI, riferimenti,
/// date e prossimo rinnovo) e lo storico delle pratiche, con le caselle della sede in alto.
class AttivitaSoggette extends StatefulWidget {
  const AttivitaSoggette({super.key});

  @override
  State<AttivitaSoggette> createState() => _AttivitaSoggetteState();
}

class _AttivitaSoggetteState extends State<AttivitaSoggette> with SingleTickerProviderStateMixin {
  late final TabController _sotto = TabController(length: 2, vsync: this, animationDuration: Duration.zero);

  @override
  void dispose() {
    _sotto.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final schede = [
      const Scheda.testo('Attività delle sedi'),
      const Scheda.testo('Pratiche', suggerimento: 'Storico: SCIA, rinnovi, varianti, con la sottoclasse di allora'),
    ];
    return TabBarView(controller: _sotto, physics: const NeverScrollableScrollPhysics(), children: [
      PaginaTabella(
        tabella: 'sedi_attivita_pi',
        schede: schede,
        controllerSchede: _sotto,
        filtriSuperiori: const [FiltroSuperiore('sede_id', 'sedi', 'Sede')],
      ),
      PaginaTabella(
        tabella: 'pi_pratiche',
        schede: schede,
        controllerSchede: _sotto,
        filtriSuperiori: const [FiltroSuperiore('sede_attivita_id', 'sedi_attivita_pi', 'Attività della sede')],
      ),
    ]);
  }
}

String _data(Object? iso) {
  final s = '${iso ?? ''}';
  return s.length >= 10 ? '${s.substring(8, 10)}/${s.substring(5, 7)}/${s.substring(0, 4)}' : s;
}

/// Scadenze dei rinnovi periodici (D.P.R. 151/2011, art. 5): scadute in rosso, entro 6 mesi in arancio.
class ScadenzeAntincendio extends StatefulWidget {
  const ScadenzeAntincendio({super.key});

  @override
  State<ScadenzeAntincendio> createState() => _ScadenzeAntincendioState();
}

class _ScadenzeAntincendioState extends State<ScadenzeAntincendio> {
  int _entro = 365;
  Future<List<Map<String, dynamic>>>? _dati;

  @override
  void initState() {
    super.initState();
    _carica();
  }

  void _carica() {
    final api = context.read<ApiClient>();
    _dati = api.get('$percorsoPrevenzione/scadenze', query: {'entro': '$_entro'}).then(
        (r) => [for (final x in (r as Map<String, dynamic>)['scadenze'] as List) x as Map<String, dynamic>]);
  }

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      Padding(
        padding: const EdgeInsets.all(12),
        child: Wrap(crossAxisAlignment: WrapCrossAlignment.center, children: [
          const Text('Rinnovi scaduti e in scadenza entro '),
          DropdownButton<int>(
            value: _entro,
            items: const [
              DropdownMenuItem(value: 90, child: Text('3 mesi')),
              DropdownMenuItem(value: 180, child: Text('6 mesi')),
              DropdownMenuItem(value: 365, child: Text('1 anno')),
              DropdownMenuItem(value: 730, child: Text('2 anni')),
              DropdownMenuItem(value: 0, child: Text('tutti')),
            ],
            onChanged: (v) => setState(() {
              _entro = v ?? 365;
              _carica();
            }),
          ),
          ScaricaTabella(
            titolo: 'Scadenze antincendio',
            intestazioni: const ['Sede', 'Attività', 'Descrizione', 'Permesso', 'Riferimenti', 'Posizione VVF', 'Comando', 'Prossimo rinnovo', 'Giorni'],
            righe: () async => [
              for (final r in await _dati ?? const <Map<String, dynamic>>[])
                [r['sede'], r['codice'], r['descrizione'], r['tipo_permesso'], r['riferimenti'], r['num_pos'], r['comando'],
                  r['prossimo_rinnovo'], r['giorni']],
            ],
          ),
        ]),
      ),
      const Divider(height: 1),
      Expanded(
        child: FutureBuilder<List<Map<String, dynamic>>>(
          future: _dati,
          builder: (context, s) {
            if (s.hasError) return Center(child: Text('Scadenze non disponibili: ${s.error}'));
            if (!s.hasData) return const Center(child: CircularProgressIndicator());
            final righe = s.data!;
            if (righe.isEmpty) return const Center(child: Text('Nessun rinnovo in scadenza nel periodo scelto'));
            return ListView.separated(
              itemCount: righe.length,
              separatorBuilder: (_, _) => const Divider(height: 1),
              itemBuilder: (context, i) {
                final r = righe[i];
                final giorni = r['giorni'] as int;
                final colore = giorni < 0
                    ? tema.colorScheme.error
                    : giorni <= 180
                        ? Colors.orange.shade800
                        : tema.colorScheme.onSurfaceVariant;
                return ListTile(
                  leading: Icon(giorni < 0 ? Icons.error_outline : Icons.event_outlined, color: colore),
                  title: Text('${r['sede']} – attività ${r['codice']}'),
                  subtitle: Text([
                    if ((r['descrizione'] ?? '').toString().isNotEmpty) r['descrizione'],
                    if (r['tipo_permesso'] != null) r['tipo_permesso'],
                    if (r['riferimenti'] != null) r['riferimenti'],
                    if (r['num_pos'] != null) 'pos. VVF ${r['num_pos']}',
                    if (r['comando'] != null) r['comando'],
                  ].join(' · ')),
                  trailing: Text(
                    '${_data(r['prossimo_rinnovo'])}\n${giorni < 0 ? 'scaduto da ${-giorni} gg' : 'tra $giorni gg'}',
                    textAlign: TextAlign.right,
                    style: TextStyle(color: colore),
                  ),
                );
              },
            );
          },
        ),
      ),
    ]);
  }
}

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
            return _Riepilogo(dati: s.data!);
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
                  Text('${f['articolo']} fase ${f['fase']}: ${_data(f['scadenza'])} – ${f['descrizione']}'
                      '${f['norma'] != null ? ' (${f['norma']})' : ''}'),
              ]),
            ),
          );
        },
      ),
    ]);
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
                  '${a['tipo_permesso'] ?? 'permesso –'} del ${_data(a['data_scia'])} · ultimo rinnovo ${_data(a['data_rinnovo'])} · '
                  'prossimo ${_data(a['prossimo_rinnovo'])} (ogni ${a['rinnovo_anni']} anni) · ${(a['pratiche'] as List).length} pratiche',
                ),
              ),
          ]),
        ),
      ),
    ]);
  }
}
