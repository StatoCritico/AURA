import 'package:flutter/material.dart';
import 'package:pointer_interceptor/pointer_interceptor.dart';

import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import 'comune_manutenzione.dart';

/// Registri con le pratiche INAIL (31/12/2026; common/manutenzione/inail_impianti.py), con la voce del menu di ciascuno.
const registriInail = {
  'mt_inail_pratiche': 'manutenzione.inail',
  'mt_criter_impianti': 'manutenzione.criter',
  'mt_ped': 'manutenzione.ped',
  'mt_sollevamento': 'manutenzione.sollevamento',
  'mt_terra': 'manutenzione.terra',
  'mt_fulmini_impianti': 'manutenzione.scariche_atm',
  'mt_atex': 'manutenzione.atex',
};

/// Nella scheda di una pratica: i suoi impianti. Nella scheda di un impianto: le sue pratiche, vecchie e nuove.
/// Senza il permesso su INAIL la sezione non compare.
class PraticheInail extends StatefulWidget {
  const PraticheInail({super.key, required this.tabella, required this.rigaId, this.onModificata});

  final String tabella;
  final int rigaId;
  final VoidCallback? onModificata;

  @override
  State<PraticheInail> createState() => _PraticheInailState();
}

class _PraticheInailState extends State<PraticheInail> {
  Map<String, dynamic>? _dati;
  bool _lavoro = false;

  bool get _diPratica => widget.tabella == 'mt_inail_pratiche';
  List<Map<String, dynamic>> get _voci => ((_dati?['voci'] as List?) ?? const []).cast<Map<String, dynamic>>();

  @override
  void initState() {
    super.initState();
    _carica();
  }

  @override
  void didUpdateWidget(PraticheInail vecchio) {
    super.didUpdateWidget(vecchio);
    if (vecchio.tabella != widget.tabella || vecchio.rigaId != widget.rigaId) {
      _dati = null;
      _carica();
    }
  }

  Future<void> _carica() async {
    final riga = widget.rigaId;
    try {
      final r = await apiDi(context).get('$percorsoManutenzione/inail/legami', query: {'tabella': widget.tabella, 'riga_id': '$riga'});
      if (mounted && riga == widget.rigaId) setState(() => _dati = r as Map<String, dynamic>);
    } catch (_) {
      // senza permesso su INAIL (o senza la migrazione 0235) la sezione resta nascosta
    }
  }

  Future<void> _scegli() async {
    await _carica(); // «Riguarda» o la sede possono essere cambiati nella scheda
    if (!mounted || _dati == null) return;
    final prima = {for (final v in _voci) if (v['collegata'] == true) v['id'] as int};
    final dopo = await showDialog<Set<int>>(
      context: context,
      builder: (_) => PointerInterceptor(child: _Scelta(voci: _voci, scelte: prima, diPratica: _diPratica, registro: _dati!['registro'] as String?)),
    );
    if (dopo == null || !mounted) return;
    final collega = dopo.difference(prima).toList(), scollega = prima.difference(dopo).toList();
    if (collega.isEmpty && scollega.isEmpty) return;
    setState(() => _lavoro = true);
    try {
      final r = await apiDi(context).put('$percorsoManutenzione/inail/legami',
          {'tabella': widget.tabella, 'riga_id': widget.rigaId, 'collega': collega, 'scollega': scollega}) as Map<String, dynamic>;
      if (!mounted) return;
      setState(() => _dati = r);
      widget.onModificata?.call();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    if (_dati == null) return const SizedBox.shrink();
    final tema = Theme.of(context), collegate = _voci.where((v) => v['collegata'] == true).toList();
    final titolo = _diPratica ? 'Impianti della pratica' : 'Pratiche INAIL';
    return Padding(
      padding: const EdgeInsets.only(bottom: 20),
      child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
        Row(children: [
          Expanded(child: Semantics(header: true, child: Text('$titolo (${collegate.length})', style: tema.textTheme.titleSmall))),
          if (collegate.isNotEmpty)
            ScaricaTabella.mappe(titolo: titolo, compatto: true, elenco: collegate, colonne: const {'Voce': 'etichetta', 'Stato': 'stato', 'Dettaglio': 'dettaglio'}),
        ]),
        if (_lavoro) const LinearProgressIndicator(semanticsLabel: 'Operazione in corso'),
        if (collegate.isEmpty) Text(_diPratica ? 'Nessun impianto collegato.' : 'Nessuna pratica collegata.'),
        for (final v in collegate)
          ListTile(
            key: ValueKey('inail-${v['tabella']}-${v['id']}'),
            dense: true,
            contentPadding: EdgeInsets.zero,
            leading: Icon(_diPratica ? Icons.precision_manufacturing_outlined : Icons.assignment_outlined),
            title: Text('${v['etichetta']}'),
            subtitle: Text([v['stato'], if (v['dettaglio'] != null) v['dettaglio']].join(' · ')),
            trailing: IconButton(
              tooltip: 'Vai a scheda',
              icon: const Icon(Icons.open_in_new),
              onPressed: () => apriRigaRegistro(context,
                  tabella: '${v['tabella']}', id: v['id'] as int, titolo: '${v['etichetta']}', scheda: registriInail[v['tabella']]),
            ),
          ),
        const SizedBox(height: 8),
        AzioneModifica(
          child: OutlinedButton.icon(
            key: const ValueKey('inail-scegli'),
            onPressed: _lavoro ? null : _scegli,
            icon: const Icon(Icons.checklist),
            label: Text(_diPratica ? 'Scegli gli impianti…' : 'Scegli le pratiche…'),
          ),
        ),
      ]),
    );
  }
}

class _Scelta extends StatefulWidget {
  const _Scelta({required this.voci, required this.scelte, required this.diPratica, this.registro});

  final List<Map<String, dynamic>> voci;
  final Set<int> scelte;
  final bool diPratica;
  final String? registro;

  @override
  State<_Scelta> createState() => _SceltaState();
}

class _SceltaState extends State<_Scelta> {
  late final Set<int> _scelte = {...widget.scelte};

  String get _vuoto => !widget.diPratica
      ? 'In questa sede non ci sono pratiche INAIL aperte o accolte per questo tipo di impianto. Si registrano in Impianti meccanici → INAIL.'
      : widget.registro == null
          ? 'Per «altro» AURA non ha un registro di impianti: per sceglierli cambia «Riguarda».'
          : 'In questa sede non ci sono righe in «${widget.registro}»: aggiungi prima l\'impianto.';

  @override
  Widget build(BuildContext context) => AlertDialog(
        title: Text(widget.diPratica ? 'Impianti della pratica' : 'Pratiche INAIL dell\'impianto'),
        content: SizedBox(
          width: 560,
          child: SingleChildScrollView(
            child: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(widget.voci.isEmpty
                  ? _vuoto
                  : widget.diPratica
                      ? 'Impianti della stessa sede e tipologia. Un impianto può stare anche in altre pratiche.'
                      : 'Un impianto può avere più pratiche, per esempio quella scaduta e quella nuova.'),
              for (final v in widget.voci)
                CheckboxListTile(
                  key: ValueKey('scelta-${v['id']}'),
                  dense: true,
                  contentPadding: EdgeInsets.zero,
                  controlAffinity: ListTileControlAffinity.leading,
                  value: _scelte.contains(v['id']),
                  title: Text('${v['etichetta']}'),
                  subtitle: Text([v['stato'], if (v['dettaglio'] != null) v['dettaglio']].join(' · ')),
                  onChanged: (s) => setState(() => s == true ? _scelte.add(v['id'] as int) : _scelte.remove(v['id'])),
                ),
            ]),
          ),
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
          FilledButton(onPressed: widget.voci.isEmpty ? null : () => Navigator.pop(context, _scelte), child: const Text('Salva')),
        ],
      );
}
