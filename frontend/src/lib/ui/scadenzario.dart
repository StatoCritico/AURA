import 'package:flutter/material.dart';

import '../stato/percorso.dart';
import 'comuni.dart';
import 'scadenzario_finestre.dart';
import 'scarica_tabella.dart';

const percorsoScadenzario = '/api/v1/scadenzario';

/// AURA-Home → Scadenzario (31/12/2026, progettazione/aura_scadenzario.md): le scadenze di tutte le pagine che l'utente vede e quelle scritte a mano,
/// in un elenco o in un calendario mensile. AURA-Home è di tutti e in sola lettura: che cosa si può cambiare lo dice ogni riga (`modificabile`).
class ScadenzarioPagina extends StatefulWidget {
  const ScadenzarioPagina({super.key});

  @override
  State<ScadenzarioPagina> createState() => _ScadenzarioPaginaState();
}

class _ScadenzarioPaginaState extends State<ScadenzarioPagina> {
  static const _viste = [('scadute', 'Scadute'), ('7', '7 giorni'), ('30', '30 giorni'), ('90', '90 giorni'), ('180', '180 giorni')];
  static const _mesi = ['Gennaio', 'Febbraio', 'Marzo', 'Aprile', 'Maggio', 'Giugno', 'Luglio', 'Agosto', 'Settembre', 'Ottobre', 'Novembre', 'Dicembre'];

  String _vista = '30';
  bool _mie = false, _calendario = false, _chiuse = false, _senzaRinviate = false;
  String? _area;
  final _cerca = TextEditingController();
  late DateTime _mese = DateTime(DateTime.now().year, DateTime.now().month);
  int? _giorno;
  late Future<Map<String, dynamic>> _dati = _leggi();

  @override
  void dispose() {
    _cerca.dispose();
    super.dispose();
  }

  Map<String, String> _query() => {
        if (_chiuse) 'chiuse': '1' else if (_calendario) 'mese': isoData(_mese).substring(0, 7) else 'vista': _vista,
        if (_mie) 'mie': '1',
        if (_senzaRinviate) 'senza_rinviate': '1',
        'area': ?_area,
        if (_cerca.text.trim().isNotEmpty) 'q': _cerca.text.trim(),
      };

  Future<Map<String, dynamic>> _leggi({bool aggiorna = false}) =>
      apiDi(context).get(percorsoScadenzario, query: {..._query(), if (aggiorna) 'aggiorna': '1'}).then((r) => r as Map<String, dynamic>);

  void _ricarica({bool aggiorna = false}) => setState(() {
        _dati = _leggi(aggiorna: aggiorna);
      });

  void _cambia(VoidCallback cosa) {
    cosa();
    _ricarica();
  }

  Future<void> _finestra(Widget w) async {
    if (await showDialog<bool>(context: context, builder: (_) => w) == true && mounted) _ricarica();
  }

  Future<void> _riapri(Map<String, dynamic> r) async {
    try {
      await apiDi(context).post('$percorsoScadenzario/libere/${r['chiave']}/riapri', const {});
      if (mounted) _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) {
          final righe = (d['scadenze'] as List).cast<Map<String, dynamic>>();
          final nonLetti = (d['non_letti'] as List? ?? const []).join(', ');
          return ListView(padding: const EdgeInsets.all(12), children: [
            _comandi(d, righe),
            if (nonLetti.isNotEmpty)
              Padding(
                padding: const EdgeInsets.only(top: 8),
                child: Text('Non lette questa volta: $nonLetti. Le altre ci sono tutte.', style: TextStyle(color: Theme.of(context).colorScheme.error)),
              ),
            const SizedBox(height: 8),
            if (_calendario && !_chiuse) _griglia(righe),
            ..._elenco(_calendario && !_chiuse && _giorno != null ? [for (final r in righe) if ('${r['data']}'.endsWith('-${'$_giorno'.padLeft(2, '0')}')) r] : righe),
            if ((d['totale'] as int) > righe.length)
              Padding(padding: const EdgeInsets.all(12), child: Text('Le prime ${righe.length} di ${d['totale']}: restringi i filtri o scaricale tutte.')),
          ]);
        },
      );

  // ------------------------------------------------------------------------- comandi

  Widget _comandi(Map<String, dynamic> d, List<Map<String, dynamic>> righe) {
    final conti = d['conti'] as Map<String, dynamic>;
    final aree = (d['aree'] as List).cast<String>();
    final rosso = Theme.of(context).colorScheme.error;
    return Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
      if (!_calendario && !_chiuse)
        Wrap(spacing: 8, runSpacing: 4, children: [
          for (final (v, nome) in _viste)
            ChoiceChip(
              key: ValueKey('vista-$v'),
              label: Text('$nome (${conti[v] ?? 0})', style: v == 'scadute' && (conti[v] as int? ?? 0) > 0 ? TextStyle(color: rosso, fontWeight: FontWeight.w600) : null),
              selected: _vista == v,
              onSelected: (_) => _cambia(() => _vista = v),
            ),
        ]),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        SegmentedButton<bool>(
          key: const ValueKey('elenco-calendario'),
          showSelectedIcon: false,
          segments: const [
            ButtonSegment(value: false, icon: Icon(Icons.list), label: Text('Elenco')),
            ButtonSegment(value: true, icon: Icon(Icons.calendar_month_outlined), label: Text('Calendario')),
          ],
          selected: {_calendario},
          onSelectionChanged: (v) => _cambia(() {
            _calendario = v.first;
            _chiuse = false;
            _giorno = null;
          }),
        ),
        FilterChip(key: const ValueKey('solo-mie'), label: const Text('Solo le mie'), selected: _mie, onSelected: (v) => _cambia(() => _mie = v)),
        FilterChip(label: const Text('Senza le rinviate'), selected: _senzaRinviate, onSelected: (v) => _cambia(() => _senzaRinviate = v)),
        FilterChip(label: const Text('Chiuse a mano'), selected: _chiuse, onSelected: (v) => _cambia(() => _chiuse = v)),
        DropdownButton<String?>(
          key: const ValueKey('area'),
          value: aree.contains(_area) ? _area : null,
          hint: const Text('Tutte le aree'),
          items: [
            const DropdownMenuItem(value: null, child: Text('Tutte le aree')),
            for (final a in aree) DropdownMenuItem(value: a, child: Text(a)),
          ],
          onChanged: (v) => _cambia(() => _area = v),
        ),
        SizedBox(
          width: 220,
          child: TextField(
            controller: _cerca,
            decoration: InputDecoration(
              isDense: true,
              hintText: 'Cerca',
              prefixIcon: const Icon(Icons.search, size: 20),
              suffixIcon: _cerca.text.isEmpty
                  ? null
                  : IconButton(tooltip: 'Togli la ricerca', icon: const Icon(Icons.clear, size: 18), onPressed: () => _cambia(_cerca.clear)),
            ),
            onSubmitted: (_) => _ricarica(),
          ),
        ),
        if (d['puo_scrivere'] == true)
          FilledButton.icon(
            key: const ValueKey('nuova-scadenza'),
            icon: const Icon(Icons.add),
            label: const Text('Nuova'),
            onPressed: () => _finestra(const FinestraLibera()),
          ),
        ScaricaTabella.server(
          titolo: 'Scadenzario',
          percorso: '$percorsoScadenzario/esporta',
          query: _query,
          voce: 'home',
          consultazione: !righe.any((r) => r['modificabile'] == true),
        ),
        IconButton(tooltip: 'Rileggi adesso', icon: const Icon(Icons.refresh), onPressed: () => _ricarica(aggiorna: true)),
        if (d['amministratore'] == true)
          IconButton(
            key: const ValueKey('impostazioni-scadenzario'),
            tooltip: 'E-mail del lunedì e solleciti',
            icon: const Icon(Icons.settings_outlined),
            onPressed: () => showDialog<void>(context: context, builder: (_) => const FinestraEmail()),
          ),
      ]),
    ]);
  }

  // ------------------------------------------------------------------------- calendario

  Widget _griglia(List<Map<String, dynamic>> righe) {
    final c = Theme.of(context).colorScheme;
    final per = <int, List<Map<String, dynamic>>>{};
    for (final r in righe) {
      (per[int.parse('${r['data']}'.substring(8, 10))] ??= []).add(r);
    }
    final vuoti = _mese.weekday - 1, giorni = DateTime(_mese.year, _mese.month + 1, 0).day;
    final oggi = DateTime.now();
    void mese(int di) => _cambia(() {
          _mese = DateTime(_mese.year, _mese.month + di);
          _giorno = null;
        });
    Widget cella(int g) {
      final sue = per[g] ?? const [];
      final eOggi = oggi.year == _mese.year && oggi.month == _mese.month && oggi.day == g;
      final passate = sue.any((r) => (r['giorni'] as int) < 0);
      return Semantics(
        button: sue.isNotEmpty,
        label: '$g: ${sue.length} scadenze',
        child: InkWell(
          key: ValueKey('giorno-$g'),
          onTap: sue.isEmpty ? null : () => setState(() => _giorno = _giorno == g ? null : g),
          child: Container(
            padding: const EdgeInsets.all(4),
            decoration: BoxDecoration(
              border: Border.all(color: _giorno == g ? c.primary : c.outlineVariant, width: _giorno == g ? 2 : 0.5),
              color: eOggi ? c.primaryContainer.withValues(alpha: 0.4) : null,
            ),
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text('$g', style: TextStyle(fontWeight: eOggi ? FontWeight.bold : null, fontSize: 12)),
              const Spacer(),
              if (sue.isNotEmpty)
                Text('${sue.length}', style: TextStyle(fontSize: 16, fontWeight: FontWeight.w600, color: passate ? c.error : c.primary)),
            ]),
          ),
        ),
      );
    }

    return ConstrainedBox(
      constraints: const BoxConstraints(maxWidth: 900),
      child: Column(children: [
        Row(mainAxisAlignment: MainAxisAlignment.center, children: [
          IconButton(tooltip: 'Mese prima', icon: const Icon(Icons.chevron_left), onPressed: () => mese(-1)),
          Text('${_mesi[_mese.month - 1]} ${_mese.year}', style: Theme.of(context).textTheme.titleMedium),
          IconButton(tooltip: 'Mese dopo', icon: const Icon(Icons.chevron_right), onPressed: () => mese(1)),
        ]),
        Row(children: [for (final g in const ['L', 'M', 'M', 'G', 'V', 'S', 'D']) Expanded(child: Center(child: Text(g, style: Theme.of(context).textTheme.bodySmall)))]),
        for (var riga = 0; riga * 7 < vuoti + giorni; riga++)
          SizedBox(
            height: 56,
            child: Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
              for (var i = riga * 7; i < riga * 7 + 7; i++) Expanded(child: i < vuoti || i >= vuoti + giorni ? const SizedBox() : cella(i - vuoti + 1)),
            ]),
          ),
        const SizedBox(height: 8),
      ]),
    );
  }

  // ------------------------------------------------------------------------- elenco

  List<Widget> _elenco(List<Map<String, dynamic>> righe) => righe.isEmpty
      ? [Padding(padding: const EdgeInsets.all(24), child: Text(_mie ? 'Nessuna scadenza affidata a te con questi filtri.' : 'Nessuna scadenza con questi filtri.', textAlign: TextAlign.center))]
      : [for (final r in righe) _riga(r)];

  static String quando(int giorni) => switch (giorni) {
        < -1 => 'passata da ${-giorni} giorni',
        -1 => 'passata da ieri',
        0 => 'oggi',
        1 => 'domani',
        _ => 'tra $giorni giorni',
      };

  Widget _riga(Map<String, dynamic> r) {
    final tema = Theme.of(context);
    final giorni = r['giorni'] as int, alta = r['peso'] == 'alto', chiusa = r['chiusa_il'] != null, libera = r['libera'] == true;
    final rinvio = r['rinvio'] as Map<String, dynamic>?;
    final colore = chiusa ? null : giorni < 0 ? tema.colorScheme.error : giorni <= 7 ? Colors.orange.shade800 : null;
    final puo = r['modificabile'] == true;
    void apri() => PercorsoAura.istanza.vai(Arrivo.leggi('${r['percorso']}')!);
    return Card(
      margin: const EdgeInsets.only(bottom: 6),
      child: ListTile(
        key: ValueKey('scadenza-${r['fonte']}-${r['chiave']}'),
        leading: Icon(chiusa ? Icons.task_alt : alta ? Icons.priority_high : Icons.event_outlined,
            color: colore, semanticLabel: chiusa ? 'Chiusa' : alta ? 'Importante' : null),
        title: Text([r['titolo'], if ('${r['oggetto']}'.isNotEmpty) r['oggetto']].join(' – ')),
        subtitle: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(chiusa ? '${formatData(r['data'])}, chiusa da ${r['chiusa_da']}${r['chiusura_nota'] == null ? '' : ': ${r['chiusura_nota']}'}' : '${formatData(r['data'])}, ${quando(giorni)}',
              style: TextStyle(color: colore, fontWeight: FontWeight.w600)),
          if ('${r['dettaglio']}'.isNotEmpty) Text('${r['dettaglio']}', maxLines: 2, overflow: TextOverflow.ellipsis),
          Text([
            r['responsabile'] == null ? 'Senza responsabile' : 'Responsabile ${r['responsabile']}',
            if (r['sostituto'] != null) 'sostituto ${r['sostituto']}',
            '${r['dove']}',
          ].join(' · ')),
          if (rinvio != null) Text('${rinvio['attivo'] == true ? 'Rinviata' : 'Era rinviata'} al ${formatData(rinvio['al'])}: ${rinvio['motivo']}', style: const TextStyle(fontStyle: FontStyle.italic)),
        ]),
        onTap: r['percorso'] == null ? null : apri,
        trailing: !puo && r['percorso'] == null
            ? null
            : PopupMenuButton<VoidCallback>(
                key: ValueKey('azioni-${r['chiave']}'),
                tooltip: 'Azioni',
                onSelected: (f) => f(),
                itemBuilder: (_) => [
                  if (r['percorso'] != null) PopupMenuItem(value: apri, child: const Text('Apri la pagina')),
                  if (puo && chiusa) PopupMenuItem(value: () => _riapri(r), child: const Text('Riapri')),
                  if (puo && !chiusa) ...[
                    if (libera)
                      PopupMenuItem(value: () => _finestra(FinestraLibera(riga: r)), child: const Text('Modifica'))
                    else
                      PopupMenuItem(value: () => _finestra(FinestraPersone(riga: r)), child: const Text('Responsabile e sostituto')),
                    PopupMenuItem(value: () => _finestra(FinestraRinvio(riga: r)), child: const Text('Rinvia')),
                    if (libera) PopupMenuItem(value: () => _finestra(FinestraChiudi(riga: r)), child: const Text('Chiudi')),
                  ],
                ],
              ),
      ),
    );
  }
}
