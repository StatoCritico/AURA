import 'dart:async';

import 'package:flutter/material.dart';

import '../comuni.dart';
import '../scarica_tabella.dart';
import '../permessi.dart';
import 'procedimento_api.dart';

/// Procedimento → Collegamenti: per un contratto di lavori i ruoli professionali e gli incarichi che li coprono; per un
/// incarico o un servizio, i lavori che serve.
class CollegamentiProcedimento extends StatefulWidget {
  const CollegamentiProcedimento({super.key, required this.contrattoId, required this.apri});

  final String contrattoId;
  final ValueChanged<String> apri;

  @override
  State<CollegamentiProcedimento> createState() => _CollegamentiProcedimentoState();
}

class _CollegamentiProcedimentoState extends State<CollegamentiProcedimento> {
  late Future<Map<String, dynamic>> _dati = _leggi();
  final Set<String> _scelti = {}; // ruoli da mostrare; vuoto = tutti

  Future<Map<String, dynamic>> _leggi() => ProcedimentoApi(apiDi(context)).leggi(widget.contrattoId, 'collegamenti');

  void _ricarica() => setState(() {
              _dati = _leggi();
            });

  Future<void> _collega(List<String> tipi, String? ruolo) async {
    final fatto = await showDialog<bool>(context: context, builder: (_) => CollegaRuolo(contrattoId: widget.contrattoId, tipi: tipi, ruolo: ruolo));
    if (fatto == true && mounted) _ricarica();
  }

  Future<void> _scollega(Map<String, dynamic> i) async {
    if (!await conferma(context, 'Togli il collegamento', '${i['tipo_ruolo']}: ${i['nome']}. L\'incarico resta; il ruolo passa nello storico.')) return;
    if (!mounted) return;
    try {
      await apiDi(context).delete('${ProcedimentoApi.base}/${widget.contrattoId}/collegamenti/${i['id']}');
      if (mounted) _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Caricamento<Map<String, dynamic>>(
        future: _dati,
        riprova: _ricarica,
        builder: (context, d) => d['lavori'] == true ? _lavori(d) : _incarico(d),
      );

  Widget _incarico(Map<String, dynamic> d) {
    final serviti = (d['serviti'] as List).cast<Map<String, dynamic>>();
    return ListView(padding: const EdgeInsets.all(12), children: [
      Sezione(
        titolo: 'Lavori collegati a questo incarico',
        azioni: [ScaricaTabella.mappe(titolo: 'Lavori collegati', elenco: serviti, colonne: const {'Contratto': 'contratto', 'Oggetto': 'oggetto', 'Ruolo': 'tipo_ruolo'})],
        child: serviti.isEmpty
            ? const Text('Questo contratto non è di lavori e non è collegato a un lavoro. Il collegamento si fa dal contratto dei lavori, in questa stessa scheda.')
            : Column(children: [
                for (final s in serviti)
                  ListTile(
                    contentPadding: EdgeInsets.zero,
                    leading: const Icon(Icons.construction),
                    title: Text('${s['contratto']} – ${s['oggetto'] ?? ''}'),
                    subtitle: Text('Ruolo: ${s['tipo_ruolo'] ?? '—'}'),
                    trailing: const Icon(Icons.chevron_right),
                    onTap: () => widget.apri('${s['contratto_id']}'),
                  ),
              ]),
      ),
    ]);
  }

  Widget _lavori(Map<String, dynamic> d) {
    final tema = Theme.of(context);
    final ruoli = (d['ruoli'] as List).cast<Map<String, dynamic>>();
    final tipi = (d['tipi'] as List).cast<String>();
    final modificabile = d['modificabile'] == true;
    final visti = [for (final r in ruoli) if (_scelti.isEmpty || _scelti.contains(r['nome'])) r];
    return ListView(padding: const EdgeInsets.all(12), children: [
      Text('Scegli i ruoli da vedere', style: tema.textTheme.titleSmall),
      const SizedBox(height: 8),
      Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
        for (final r in ruoli)
          FilterChip(
            label: Text('${r['nome']} (${(r['incarichi'] as List).length})'),
            selected: _scelti.contains(r['nome']),
            onSelected: (v) => setState(() => v ? _scelti.add('${r['nome']}') : _scelti.remove(r['nome'])),
          ),
        ScaricaTabella(
          titolo: 'Ruoli e incarichi',
          intestazioni: const ['Ruolo', 'Serve', 'Motivo', 'Scritto nel contratto', 'Incaricato', 'Contratto', 'Compenso', 'Dal', 'Al'],
          righe: () => [
            for (final r in visti)
              for (final i in (r['incarichi'] as List).isEmpty ? const [<String, dynamic>{}] : (r['incarichi'] as List).cast<Map>())
                [r['nome'], (r['regola'] as Map)['esito'], (r['regola'] as Map)['motivo'], r['nel_contratto'], i['nome'], i['contratto'], i['compenso'],
                  i['data_inizio'], i['data_fine']],
          ],
        ),
        if (_scelti.isNotEmpty) TextButton(onPressed: () => setState(_scelti.clear), child: const Text('Tutti')),
        if (modificabile)
          AzioneModifica(
            child: FilledButton.icon(onPressed: () => _collega(tipi, null), icon: const Icon(Icons.add_link), label: const Text('Collega un incarico')),
          ),
      ]),
      const SizedBox(height: 8),
      for (final r in visti) _ruolo(r, tipi, modificabile, tema),
    ]);
  }

  Widget _ruolo(Map<String, dynamic> r, List<String> tipi, bool modificabile, ThemeData tema) {
    final incarichi = (r['incarichi'] as List).cast<Map<String, dynamic>>();
    final regola = r['regola'] as Map<String, dynamic>;
    final serve = regola['esito'] == 'NECESSARIA';
    final coperto = incarichi.isNotEmpty || r['nel_contratto'] != null;
    final (stato, colore) = coperto
        ? ('Coperto', tema.colorScheme.primary)
        : serve
            ? ('Manca', tema.colorScheme.error)
            : (regola['esito'] == 'NON_NECESSARIA' ? 'Non necessario' : 'Secondo i casi', tema.colorScheme.outline);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
          Row(children: [
            Expanded(child: Text('${r['nome']}', style: tema.textTheme.titleSmall)),
            Icon(coperto ? Icons.check_circle : serve ? Icons.error_outline : Icons.help_outline, size: 18, color: colore),
            const SizedBox(width: 4),
            Text(stato, style: TextStyle(color: colore)),
            if (modificabile)
              AzioneModifica(
                child: IconButton(
                  onPressed: () => _collega(tipi, '${r['nome']}'),
                  icon: const Icon(Icons.add_link),
                  tooltip: 'Collega: ${r['nome']}',
                ),
              ),
          ]),
          if ('${regola['motivo']}'.isNotEmpty) Text('${regola['motivo']}', style: tema.textTheme.bodySmall),
          if ('${regola['riferimento']}'.isNotEmpty) Text('${regola['riferimento']}', style: tema.textTheme.bodySmall),
          if (r['nel_contratto'] != null) Text('Scritto nel contratto: ${r['nel_contratto']}'),
          for (final i in incarichi)
            ListTile(
              dense: true,
              contentPadding: EdgeInsets.zero,
              leading: Icon(i['interno'] == true ? Icons.badge_outlined : Icons.assignment_ind_outlined),
              title: Text('${i['nome'] ?? '—'}'),
              subtitle: Text([
                if (i['interno'] == true) 'dipendente',
                if (i['contratto'] != null) '${i['contratto']}${i['oggetto'] == null ? '' : ' – ${i['oggetto']}'}',
                if (i['compenso'] != null) euro(i['compenso']),
                if (i['data_inizio'] != null) 'dal ${formatData(i['data_inizio'])}',
                if (i['data_fine'] != null) 'al ${formatData(i['data_fine'])}',
              ].join(' · ')),
              onTap: i['contratto_id'] == null ? null : () => widget.apri('${i['contratto_id']}'),
              trailing: modificabile
                  ? AzioneModifica(child: IconButton(onPressed: () => _scollega(i), icon: const Icon(Icons.link_off), tooltip: 'Togli il collegamento'))
                  : null,
            ),
        ]),
      ),
    );
  }
}

/// Collega un incarico esistente, oppure un dipendente, a un ruolo del lavoro.
class CollegaRuolo extends StatefulWidget {
  const CollegaRuolo({super.key, required this.contrattoId, required this.tipi, this.ruolo});

  final String contrattoId;
  final List<String> tipi;
  final String? ruolo;

  @override
  State<CollegaRuolo> createState() => _CollegaRuoloState();
}

class _CollegaRuoloState extends State<CollegaRuolo> {
  late String? _tipo = widget.tipi.contains(widget.ruolo) ? widget.ruolo : null;
  late final List<String> _tipi = widget.tipi;
  bool _interno = false, _occupato = false;
  List<Map<String, dynamic>>? _candidati;
  String? _incarico;
  final _nome = TextEditingController();
  Timer? _attesa;
  int _lettura = 0;

  @override
  void initState() {
    super.initState();
    _cerca('');
  }

  @override
  void dispose() {
    _attesa?.cancel();
    _nome.dispose();
    super.dispose();
  }

  Future<void> _cerca(String testo) async {
    final n = ++_lettura;
    try {
      final r = await apiDi(context).get('${ProcedimentoApi.base}/${widget.contrattoId}/collegamenti/candidati', query: {'q': testo}) as List;
      if (mounted && n == _lettura) setState(() => _candidati = r.cast<Map<String, dynamic>>());
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _salva() async {
    setState(() => _occupato = true);
    try {
      await apiDi(context).post('${ProcedimentoApi.base}/${widget.contrattoId}/collegamenti', {
        'tipo_ruolo': _tipo,
        if (_interno) 'collega': _nome.text.trim() else 'contratto_id': int.parse(_incarico!),
      });
      if (mounted) Navigator.pop(context, true);
    } catch (e) {
      if (mounted) {
        setState(() => _occupato = false);
        mostraErrore(context, e);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final pronto = _tipo != null && (_interno ? _nome.text.trim().isNotEmpty : _incarico != null);
    return AlertDialog(
      title: const Text('Collega un incarico al lavoro'),
      content: SizedBox(
        width: 640,
        height: 520,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          DropdownButtonFormField<String>(
            initialValue: _tipo,
            isExpanded: true,
            decoration: const InputDecoration(labelText: 'Ruolo'),
            items: [for (final t in _tipi) DropdownMenuItem(value: t, child: Text(t, overflow: TextOverflow.ellipsis))],
            onChanged: (v) => setState(() => _tipo = v),
          ),
          const SizedBox(height: 8),
          SegmentedButton<bool>(
            segments: const [ButtonSegment(value: false, label: Text('Incarico o servizio')), ButtonSegment(value: true, label: Text('Dipendente'))],
            selected: {_interno},
            onSelectionChanged: (s) => setState(() => _interno = s.first),
          ),
          if (_interno)
            TextField(
              controller: _nome,
              maxLength: 100,
              decoration: const InputDecoration(labelText: 'Nome e cognome'),
              onChanged: (_) => setState(() {}),
            )
          else ...[
            TextField(
              decoration: const InputDecoration(labelText: 'Cerca codice, oggetto, professionista, CIG', prefixIcon: Icon(Icons.search)),
              onChanged: (t) {
                _attesa?.cancel();
                _attesa = Timer(const Duration(milliseconds: 400), () => _cerca(t.trim()));
              },
            ),
            Expanded(
              child: _candidati == null
                  ? const Center(child: CircularProgressIndicator())
                  : _candidati!.isEmpty
                      ? const Center(child: Text('Nessun incarico trovato'))
                      : ListView(children: [
                          for (final c in _candidati!)
                            ListTile(
                              dense: true,
                              selected: _incarico == c['id'],
                              leading: Icon(_incarico == c['id'] ? Icons.radio_button_checked : Icons.radio_button_unchecked),
                              title: Text('${c['codice']} – ${c['operatore'] ?? 'senza operatore'}'),
                              subtitle: Text([
                                if (c['stesso_cup'] == true) 'stesso CUP',
                                '${c['oggetto'] ?? ''}',
                                if (c['importo'] != null) euro(c['importo']),
                              ].join(' · ')),
                              onTap: () => setState(() => _incarico = '${c['id']}'),
                            ),
                        ]),
            ),
          ],
        ]),
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        FilledButton(onPressed: !pronto || _occupato ? null : _salva, child: const Text('Collega')),
      ],
    );
  }
}
