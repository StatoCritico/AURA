import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../../util/download.dart';
import '../../util/scelta_file.dart';
import '../comune/tabella_lettura.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'disciplinare.dart' show SceltaComputo;
import 'lavori_comune.dart';
import 'offerta_spiegazioni.dart';
import 'prezzari_comune.dart';

const baseOfferte = '$baseContabilita/offerte';

/// Le offerte del contratto da confrontare con il progetto.
class FinestraOfferte extends StatefulWidget {
  const FinestraOfferte({super.key, required this.api, required this.ambito, this.scegli = scegliFile});

  final ApiClient api;
  final Map<String, String> ambito;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  State<FinestraOfferte> createState() => _FinestraOfferteState();
}

class _FinestraOfferteState extends State<FinestraOfferte> {
  List<Dati>? _offerte;
  Object? _errore;

  @override
  void initState() {
    super.initState();
    _leggi();
  }

  Future<void> _leggi() async {
    try {
      final r = await widget.api.get(baseOfferte, query: {'contratto_id': ?widget.ambito['contratto_id']}) as Dati;
      if (mounted) {
        setState(() {
          _offerte = elencoDi(r['offerte']);
          _errore = null;
        });
      }
    } catch (e) {
      if (mounted) setState(() => _errore = e);
    }
  }

  Future<void> _apri(Dati o) async {
    await showDialog<void>(context: context, builder: (_) => FinestraOfferta(api: widget.api, offerta: o, scegli: widget.scegli));
    if (mounted) await _leggi();
  }

  Future<void> _nuova() async {
    final o = await showDialog<Dati>(context: context, builder: (_) => _NuovaOfferta(api: widget.api, ambito: widget.ambito));
    if (o != null && mounted) await _apri(o);
  }

  Future<void> _tocca(Dati o) async {
    try {
      final intera = await widget.api.get('$baseOfferte/${o['id']}') as Dati;
      if (mounted) await _apri(intera);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Dati o) async {
    if (!await conferma(context, 'Elimina il confronto', 'Togliere «${o['titolo']}» da AURA?') || !mounted) return;
    try {
      await widget.api.delete('$baseOfferte/${o['id']}');
      if (mounted) await _leggi();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) {
    final offerte = _offerte ?? const <Dati>[];
    return FinestraLavori(
      titolo: 'Congruità dell\'offerta',
      corpo: ListView(padding: const EdgeInsets.all(16), children: [
        const Text('I numeri del progetto accanto a quelli dichiarati dall\'operatore, il conto economico dell\'offerta e le spiegazioni da chiedere. AURA confronta: la valutazione è del RUP.'),
        const SizedBox(height: 12),
        Wrap(spacing: 12, runSpacing: 8, children: [
          AzioneModifica(child: FilledButton.icon(key: const ValueKey('offerta-nuova'), onPressed: _nuova, icon: const Icon(Icons.add), label: const Text('Nuovo confronto'))),
          AzioneModifica(
            child: OutlinedButton.icon(
                onPressed: () => salvaFile(widget.api, '$baseOfferte/modello', 'giustificazioni.xlsx'), icon: const Icon(Icons.download_outlined), label: const Text('Modello Excel vuoto')),
          ),
          ScaricaTabella.mappe(titolo: 'Offerte confrontate', elenco: offerte, colonne: {
            'Titolo': 'titolo', 'Operatore': 'operatore', 'Ribasso %': (o) => num.tryParse('${o['ribasso']}'), 'Manodopera €': (o) => num.tryParse('${o['manodopera']}'),
            'Modificato il': 'modificato_il', 'Creato da': 'creato_da',
          }),
        ]),
        if (_errore != null) Text('$_errore', style: TextStyle(color: Theme.of(context).colorScheme.error)),
        if (_offerte == null && _errore == null) const Padding(padding: EdgeInsets.only(top: 12), child: LinearProgressIndicator()),
        const SizedBox(height: 8),
        if (_offerte?.isEmpty ?? false) const Text('Nessun confronto. Creane uno: AURA prende dal contratto e dal computo ciò che sa, tu aggiungi i dati dell\'offerta.'),
        for (final o in offerte)
          Card(
            child: ListTile(
              leading: const Icon(Icons.balance_outlined),
              title: Text('${o['titolo']}'),
              subtitle: Text([
                if ('${o['operatore'] ?? ''}'.isNotEmpty) '${o['operatore']}',
                if (o['ribasso'] != null) 'ribasso ${numero(o['ribasso'])}%',
                'modificato il ${giorno(o['modificato_il'])}',
              ].join(' · ')),
              onTap: () => _tocca(o),
              trailing: AzioneModifica(child: IconButton(tooltip: 'Elimina', icon: const Icon(Icons.delete_outline), onPressed: () => _elimina(o))),
            ),
          ),
      ]),
    );
  }
}

/// Titolo, operatore e il computo da cui leggere importo, manodopera e voci del progetto.
class _NuovaOfferta extends StatefulWidget {
  const _NuovaOfferta({required this.api, required this.ambito});

  final ApiClient api;
  final Map<String, String> ambito;

  @override
  State<_NuovaOfferta> createState() => _NuovaOffertaState();
}

class _NuovaOffertaState extends State<_NuovaOfferta> {
  final _titolo = TextEditingController(text: 'Offerta'), _operatore = TextEditingController();
  String? _computo;
  bool _lavoro = false, _voci = false;

  @override
  void dispose() {
    _titolo.dispose();
    _operatore.dispose();
    super.dispose();
  }

  Future<void> _crea() async {
    setState(() => _lavoro = true);
    try {
      final contratto = widget.ambito['contratto_id'];
      final [tipo, id] = _computo?.split('/') ?? const ['', ''];
      final p = await widget.api.get('$baseOfferte/progetto', query: {'contratto_id': ?contratto, 'computo_tipo': tipo, 'computo_id': id}) as Dati;
      final note = [for (final n in (p['note'] as List? ?? const [])) '$n'];
      final r = await widget.api.post(baseOfferte, {
        'titolo': _titolo.text.trim(), 'operatore': vuoto(_operatore.text) ?? p['operatore'], if (contratto != null) 'contratto_id': int.parse(contratto), //
        'dati': {'natura': p['natura'] ?? 'lavori', 'progetto': p['valori'], 'voci': _voci ? p['voci'] : const []},
      }) as Dati;
      if (!mounted) return;
      if (note.isNotEmpty) mostraMessaggio(context, note.join('. '));
      Navigator.pop(context, {...r, 'fonti': p['fonti']});
    } catch (e) {
      if (!mounted) return;
      setState(() => _lavoro = false);
      mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: const Text('Nuovo confronto'),
        content: SizedBox(
          width: 460,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              TextField(controller: _titolo, onChanged: (_) => setState(() {}), decoration: const InputDecoration(labelText: 'Titolo', helperText: 'Va nell\'oggetto della lettera: per esempio l\'oggetto della gara')),
              const SizedBox(height: 12),
              TextField(controller: _operatore, decoration: const InputDecoration(labelText: 'Operatore economico', helperText: 'Vuoto: quello del contratto')),
              const SizedBox(height: 12),
              SceltaComputo(api: widget.api, ambito: widget.ambito, valore: _computo, vuoto: 'Nessuno: solo i dati del contratto', cambia: (v, _) => setState(() => _computo = v)),
              if (_computo != null)
                CheckboxListTile(
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  title: const Text('Prendi anche le voci, per le giustificazioni'),
                  value: _voci,
                  onChanged: (v) => setState(() => _voci = v ?? false),
                ),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(key: const ValueKey('offerta-crea'), onPressed: _lavoro || _titolo.text.trim().isEmpty ? null : _crea, child: const Text('Crea')),
        ],
      );
}

const _progetto = {
  'importo': ('Importo con la manodopera, senza la sicurezza', '€'), 'manodopera': ('di cui manodopera', '€'), 'sicurezza': ('Costi della sicurezza (PSC o DUVRI)', '€'), //
  'spese_generali': ('Spese generali', '%'), 'utile': ('Utile', '%'), //
};
const _offerta = {
  'ribasso': ('Ribasso offerto', '%'), 'importo': ('Importo offerto, senza la sicurezza', '€'), 'manodopera': ('Costi della manodopera', '€'), 'oneri_sicurezza': ('Oneri aziendali della sicurezza', '€'), //
  'materiali': ('Materiali', '€'), 'noli': ('Noli e attrezzature', '€'), 'subappalti': ('Subappalti', '€'), 'altri_costi': ('Altri costi diretti', '€'), //
  'spese_generali': ('Spese generali dichiarate', '€'), 'utile': ('Utile dichiarato', '€'), //
};
const _squadra = {'qualifica': 'Qualifica e livello', 'ore': 'Ore', 'costo': 'Costo orario €', 'riferimento': 'Riferimento €', 'fonte': 'Fonte del riferimento'};

/// Un confronto: dati del progetto e dell'offerta, conto economico, segnalazioni, spiegazioni da chiedere.
class FinestraOfferta extends StatefulWidget {
  const FinestraOfferta({super.key, required this.api, required this.offerta, this.scegli = scegliFile});

  final ApiClient api;
  final Dati offerta;
  final Future<FileScelto?> Function(List<String> estensioni) scegli;

  @override
  State<FinestraOfferta> createState() => _FinestraOffertaState();
}

class _FinestraOffertaState extends State<FinestraOfferta> {
  late Dati _o = widget.offerta;
  final _titolo = TextEditingController(), _operatore = TextEditingController(), _ccnl = TextEditingController(), _ccnlProgetto = TextEditingController();
  final Map<String, TextEditingController> _p = {for (final k in _progetto.keys) k: TextEditingController()}, _of = {for (final k in _offerta.keys) k: TextEditingController()};
  final List<Map<String, TextEditingController>> _righe = [];
  List<Dati> _voci = const [];
  String _natura = 'lavori', _base = 'con_manodopera';
  Dati _lettera = const {};
  bool _modificato = false, _lavoro = false;

  String get _url => '$baseOfferte/${_o['id']}';
  Dati get _calcolo => (_o['calcolo'] as Map).cast<String, dynamic>();

  @override
  void initState() {
    super.initState();
    _titolo.text = '${_o['titolo']}';
    _operatore.text = '${_o['operatore'] ?? ''}';
    _riempi((_o['dati'] as Map).cast<String, dynamic>());
  }

  void _riempi(Dati d) {
    final p = (d['progetto'] as Map?) ?? const {}, o = (d['offerta'] as Map?) ?? const {};
    for (final e in _p.entries) {
      e.value.text = perCasella(p[e.key]);
    }
    for (final e in _of.entries) {
      e.value.text = perCasella(o[e.key]);
    }
    _ccnl.text = '${o['ccnl'] ?? ''}';
    _ccnlProgetto.text = '${o['ccnl_progetto'] ?? ''}';
    _base = '${o['base_ribasso'] ?? 'con_manodopera'}';
    _natura = '${d['natura'] ?? 'lavori'}';
    _voci = elencoDi(d['voci']);
    _lettera = ((d['lettera'] as Map?) ?? const {}).cast<String, dynamic>();
    _togliRighe();
    for (final r in elencoDi(d['squadra'])) {
      _righe.add(_riga(r));
    }
  }

  static Map<String, TextEditingController> _riga(Dati r) =>
      {for (final k in _squadra.keys) k: TextEditingController(text: k == 'qualifica' || k == 'fonte' ? '${r[k] ?? ''}' : perCasella(r[k]))};

  void _togliRighe() {
    for (final r in _righe) {
      for (final c in r.values) {
        c.dispose();
      }
    }
    _righe.clear();
  }

  @override
  void dispose() {
    for (final c in [_titolo, _operatore, _ccnl, _ccnlProgetto, ..._p.values, ..._of.values]) {
      c.dispose();
    }
    _togliRighe();
    super.dispose();
  }

  void _cambia([String? _]) => setState(() => _modificato = true);

  Dati _dati() => {
        'natura': _natura, 'voci': _voci, if (_lettera.isNotEmpty) 'lettera': _lettera, //
        'progetto': {for (final e in _p.entries) e.key: numeroONull(e.value)},
        'offerta': {for (final e in _of.entries) e.key: numeroONull(e.value), 'base_ribasso': _base, 'ccnl': vuoto(_ccnl.text), 'ccnl_progetto': vuoto(_ccnlProgetto.text)},
        'squadra': [
          for (final r in _righe)
            if (r.values.any((c) => c.text.trim().isNotEmpty)) {for (final e in r.entries) e.key: e.key == 'qualifica' || e.key == 'fonte' ? vuoto(e.value.text) : numeroONull(e.value)},
        ],
      };

  Future<bool> _salva() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.put(_url, {'versione': _o['versione'], 'titolo': _titolo.text.trim(), 'operatore': vuoto(_operatore.text), 'note': _o['note'], 'dati': _dati()}) as Dati;
      if (!mounted) return false;
      setState(() {
        _o = {...r, 'fonti': _o['fonti']};
        _riempi((r['dati'] as Map).cast<String, dynamic>());
        _modificato = false;
      });
      return true;
    } catch (e) {
      if (mounted) mostraErrore(context, e);
      return false;
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _importa() async {
    if (_modificato && !await _salva()) return;
    final f = await widget.scegli(['xlsx', 'xlsm']);
    if (f == null || !mounted) return;
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.postMultipart('$_url/importa', campi: const {}, campoFile: 'file', bytes: f.bytes, nomeFile: f.name) as Dati;
      if (!mounted) return;
      setState(() {
        _riempi((r['dati'] as Map).cast<String, dynamic>());
        if (_operatore.text.trim().isEmpty) _operatore.text = '${r['operatore'] ?? ''}';
        _o = {..._o, 'calcolo': r['calcolo']};
        _modificato = true;
      });
      final avvisi = [for (final a in (r['avvisi'] as List)) '$a'];
      mostraMessaggio(context, ['Letto «${f.name}»: controlla i dati e salva', ...avvisi].join('. '));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _scarica(String cosa, [String? formato]) async {
    if (_modificato && !await _salva()) return;
    await salvaFile(widget.api, '$_url/$cosa', '$cosa.${formato ?? 'xlsx'}', query: {'formato': ?formato});
  }

  Future<void> _spiegazioni() async {
    if (_modificato && !await _salva()) return;
    if (!mounted) return;
    final r = await showDialog<Dati>(context: context, builder: (_) => FinestraSpiegazioni(spiegazioni: elencoDi(_calcolo['spiegazioni']), scelte: _lettera));
    if (r == null || !mounted) return;
    setState(() => _lettera = r);
    if (await _salva() && mounted) await _scarica('lettera', 'docx');
  }

  Future<void> _chiudi() async {
    if (_modificato && !await conferma(context, 'Modifiche non salvate', 'Chiudere senza salvare il confronto?')) return;
    if (mounted) Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final sola = soloConsultazione(context);
    final testi = Theme.of(context).textTheme;
    final fonti = ((_o['fonti'] as Map?) ?? const {}).cast<String, dynamic>();
    Widget numeroDi(Map<String, TextEditingController> campi, Map<String, (String, String)> nomi, String k, {double larga = 230}) => SizedBox(
          width: larga,
          child: TextField(
            key: ValueKey('${identical(campi, _p) ? 'p' : 'o'}-$k'), controller: campi[k], readOnly: sola, onChanged: _cambia, textAlign: TextAlign.right, //
            keyboardType: const TextInputType.numberWithOptions(decimal: true),
            decoration: InputDecoration(labelText: nomi[k]!.$1, suffixText: nomi[k]!.$2, isDense: true, helperText: identical(campi, _p) ? fonti[k] as String? : null, helperMaxLines: 2),
          ),
        );
    return PopScope(
      canPop: !_modificato,
      onPopInvokedWithResult: (fatto, _) => fatto ? null : _chiudi(),
      child: FinestraLavori(
        titolo: '${_o['titolo']}',
        larghezza: 1150,
        corpo: ListView(padding: const EdgeInsets.all(16), children: [
          if (_lavoro) const LinearProgressIndicator(),
          Wrap(spacing: 12, runSpacing: 12, children: [
            SizedBox(width: 360, child: TextField(controller: _titolo, readOnly: sola, onChanged: _cambia, decoration: const InputDecoration(labelText: 'Titolo', isDense: true))),
            SizedBox(width: 300, child: TextField(controller: _operatore, readOnly: sola, onChanged: _cambia, decoration: const InputDecoration(labelText: 'Operatore economico', isDense: true))),
            IgnorePointer(
              ignoring: sola,
              child: Tendina<String>('Tipo di prestazione', _natura, ((_o['nature'] as Map?) ?? const {}).cast<String, String>(), (v) {
                _natura = v ?? _natura;
                _cambia();
              }, larghezza: 260),
            ),
          ]),
          const SizedBox(height: 16),
          Text('Progetto', style: testi.titleMedium),
          const SizedBox(height: 8),
          Wrap(spacing: 12, runSpacing: 12, children: [for (final k in _progetto.keys) numeroDi(_p, _progetto, k, larga: k == 'spese_generali' || k == 'utile' ? 140 : 260)]),
          const SizedBox(height: 16),
          Text('Offerta', style: testi.titleMedium),
          const SizedBox(height: 8),
          Wrap(spacing: 12, runSpacing: 12, children: [
            for (final k in const ['ribasso', 'importo']) numeroDi(_of, _offerta, k),
            IgnorePointer(
              ignoring: sola,
              child: Tendina<String>('Il ribasso si applica', _base, ((_o['basi'] as Map?) ?? const {}).cast<String, String>(), (v) {
                _base = v ?? _base;
                _cambia();
              }, larghezza: 420),
            ),
            for (final k in _offerta.keys.skip(2)) numeroDi(_of, _offerta, k),
            for (final (c, nome, k) in [(_ccnl, 'CCNL applicato', 'ccnl'), (_ccnlProgetto, 'CCNL dei documenti di gara', 'ccnl_progetto')])
              SizedBox(
                width: 260,
                child: TextField(
                    controller: c, readOnly: sola, onChanged: _cambia,
                    decoration: InputDecoration(labelText: nome, hintText: 'Codice CNEL', isDense: true, helperText: ((_o['ccnl'] as Map?) ?? const {})[k] as String?, helperMaxLines: 3)),
              ),
          ]),
          const SizedBox(height: 16),
          _manodopera(sola, testi),
          const SizedBox(height: 16),
          if (_modificato) const Text('Dati cambiati: premi «Salva e calcola» per rifare i conti.', key: ValueKey('offerta-da-salvare')) else ..._risultati(testi),
          if (_voci.isNotEmpty) ...[const SizedBox(height: 16), _tabellaVoci(testi)],
        ]),
        azioni: [
          if (!sola) ...[
            MenuAnchor(
              builder: (_, c, _) => OutlinedButton.icon(
                  key: const ValueKey('offerta-excel'), onPressed: _lavoro ? null : () => c.isOpen ? c.close() : c.open(), icon: const Icon(Icons.table_view_outlined), label: const Text('Excel')),
              menuChildren: [
                MenuItemButton(onPressed: () => _scarica('modello'), child: const Text('Scarica il foglio per l\'operatore')),
                MenuItemButton(key: const ValueKey('offerta-importa'), onPressed: _importa, child: const Text('Leggi il foglio compilato')),
                for (final (f, t) in const [('pdf', 'PDF'), ('xlsx', 'Excel')]) MenuItemButton(onPressed: () => _scarica('prospetto', f), child: Text('Prospetto del confronto ($t)')),
              ],
            ),
            OutlinedButton(key: const ValueKey('offerta-lettera'), onPressed: _lavoro ? null : _spiegazioni, child: const Text('Richiesta di spiegazioni')),
            FilledButton(key: const ValueKey('offerta-salva'), onPressed: _modificato && !_lavoro && _titolo.text.trim().isNotEmpty ? _salva : null, child: const Text('Salva e calcola')),
          ],
        ],
      ),
    );
  }

  Widget _manodopera(bool sola, TextTheme testi) => Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Text('Ore e costo orario', style: testi.titleMedium),
        const Text('Il riferimento è il costo orario delle tabelle ministeriali per il CCNL e il livello: AURA non ha le tabelle, lo scrivi tu con la fonte.'),
        for (final (i, r) in _righe.indexed)
          Padding(
            padding: const EdgeInsets.only(top: 10),
            child: Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
              for (final e in _squadra.entries)
                SizedBox(
                  width: switch (e.key) { 'qualifica' => 230, 'fonte' => 260, _ => 120 },
                  child: TextField(key: ValueKey('squadra-$i-${e.key}'), controller: r[e.key], readOnly: sola, onChanged: _cambia, decoration: InputDecoration(labelText: e.value, isDense: true)),
                ),
              if (!sola)
                IconButton(
                    icon: const Icon(Icons.delete_outline),
                    tooltip: 'Togli la riga',
                    onPressed: () {
                      final tolta = _righe.removeAt(i);
                      WidgetsBinding.instance.addPostFrameCallback((_) {
                        for (final c in tolta.values) {
                          c.dispose();
                        }
                      });
                      _cambia();
                    }),
            ]),
          ),
        if (!sola)
          TextButton.icon(
              key: const ValueKey('squadra-aggiungi'), onPressed: () => setState(() => _righe.add(_riga(const {}))), icon: const Icon(Icons.add), label: const Text('Aggiungi una qualifica')),
      ]);

  List<Widget> _risultati(TextTheme testi) {
    final conto = (_calcolo['conto'] as Map).cast<String, dynamic>();
    final righe = elencoDi(_calcolo['righe']), avvisi = elencoDi(_calcolo['avvisi']);
    final mancano = (conto['mancano'] as List).map((x) => '$x').join(', ').toLowerCase();
    String perc(Object? v) => v == null ? '–' : '${euro(v)}%';
    return [
      Row(children: [
        Expanded(child: Text('Progetto e offerta', style: testi.titleMedium)),
        ScaricaTabella.mappe(titolo: 'Progetto e offerta', compatto: true, elenco: righe, colonne: {
          'Voce': 'voce', 'Progetto €': (r) => num.tryParse('${r['progetto']}'), 'Offerta €': (r) => num.tryParse('${r['offerta']}'), 'Differenza €': (r) => num.tryParse('${r['differenza']}'),
          'Scostamento %': (r) => num.tryParse('${r['scostamento']}'),
        }),
      ]),
      SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: TabellaLettura(DataTable(
          columns: const [DataColumn(label: Text('Voce')), DataColumn(label: Text('Progetto €'), numeric: true), DataColumn(label: Text('Offerta €'), numeric: true), DataColumn(label: Text('Differenza €'), numeric: true), DataColumn(label: Text('%'), numeric: true)],
          rows: [
            for (final r in righe)
              DataRow(cells: [DataCell(Text('${r['voce']}')), for (final k in const ['progetto', 'offerta', 'differenza']) DataCell(Text(euro(r[k]))), DataCell(Text(perc(r['scostamento'])))]),
          ],
        )),
      ),
      const SizedBox(height: 16),
      Text('Conto economico dell\'offerta', style: testi.titleMedium),
      RigheImporti([
        (nome: 'Importo offerto', come: 'Senza la sicurezza; ribasso effettivo ${perc(_calcolo['ribasso_effettivo'])}', valore: euro(conto['ricavo']), forte: false),
        (nome: 'Costi dichiarati', come: mancano.isEmpty ? 'Tutte le voci di costo' : 'Non dichiarati: $mancano', valore: euro(conto['costi']), forte: false),
        (nome: mancano.isEmpty ? 'Resta per spese generali e utile' : 'Resta, prima dei costi non dichiarati', come: '${perc(conto['residuo_sui_costi'])} dei costi; nel progetto ${perc((conto['progetto'] as Map)['residuo_sui_costi'])}', valore: euro(conto['residuo']), forte: true),
        if (conto['utile'] != null) (nome: 'Utile che risulta', come: 'Tolte le spese generali dichiarate: ${perc(conto['utile_percentuale'])} dell\'importo offerto', valore: euro(conto['utile']), forte: true),
      ]),
      const SizedBox(height: 16),
      Text('Che cosa si nota', style: testi.titleMedium),
      if (avvisi.isEmpty) const Text('Nessuna differenza da segnalare sui dati inseriti.'),
      for (final a in avvisi)
        Padding(
          padding: const EdgeInsets.symmetric(vertical: 3),
          child: Row(crossAxisAlignment: CrossAxisAlignment.start, children: [const Icon(Icons.info_outline, size: 18), const SizedBox(width: 8), Expanded(child: Text('${a['messaggio']}'))]),
        ),
      const SizedBox(height: 8),
      Text('${_calcolo['avvertenza']}', style: testi.bodySmall),
    ];
  }

  Widget _tabellaVoci(TextTheme testi) {
    final conti = _modificato ? const <Dati>[] : elencoDi((_calcolo['voci'] as Map)['righe']);
    final righe = [for (final (i, v) in _voci.indexed) {...v, ...?(i < conti.length ? conti[i] : null)}];
    return ExpansionTile(
      key: const ValueKey('offerta-voci'),
      title: Text('Voci giustificate (${_voci.length})', style: testi.titleMedium),
      subtitle: const Text('Si compilano nel foglio Excel dell\'operatore'),
      tilePadding: EdgeInsets.zero,
      children: [
        Align(
          alignment: Alignment.centerRight,
          child: ScaricaTabella.mappe(titolo: 'Voci giustificate', compatto: true, elenco: righe, colonne: {
            'Codice': 'codice', 'Descrizione': 'descrizione', 'U.M.': 'um',
            for (final (t, k) in const [('Quantità', 'quantita'), ('Prezzo di progetto', 'prezzo_progetto'), ('Prezzo offerto', 'prezzo_offerto'), ('Ribasso %', 'ribasso'), ('Manodopera', 'manodopera'), ('Materiali', 'materiali'), ('Noli', 'noli'), ('Sicurezza', 'sicurezza'), ('Spese generali', 'spese_generali'), ('Utile', 'utile'), ('Differenza dalle parti', 'differenza')])
              t: (Map r) => num.tryParse('${r[k]}'),
            'Giustificazione': 'giustificazione',
          }),
        ),
        SingleChildScrollView(
          scrollDirection: Axis.horizontal,
          child: TabellaLettura(DataTable(
            columns: [
              for (final (t, n) in const [('Codice', false), ('Descrizione', false), ('Quantità', true), ('Progetto €', true), ('Offerto €', true), ('Ribasso %', true), ('Differenza dalle parti €', true)]) DataColumn(label: Text(t), numeric: n),
            ],
            rows: [
              for (final r in righe.take(200))
                DataRow(cells: [
                  DataCell(Text('${r['codice'] ?? ''}')),
                  DataCell(SizedBox(width: 280, child: Text('${r['descrizione'] ?? ''}', maxLines: 2, overflow: TextOverflow.ellipsis))),
                  DataCell(Text(numero(r['quantita']))),
                  for (final k in const ['prezzo_progetto', 'prezzo_offerto']) DataCell(Text(prezzo(r[k]))),
                  DataCell(Text(euro(r['ribasso']))),
                  DataCell(Text(euro(r['differenza']))),
                ]),
            ],
          )),
        ),
        if (righe.length > 200) const Text('Si vedono le prime 200: scarica la tabella per averle tutte.'),
      ],
    );
  }
}
