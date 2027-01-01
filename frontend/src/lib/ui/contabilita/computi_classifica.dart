import 'package:flutter/material.dart';

import '../../api/api_client.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart' hide numero;
import 'comune.dart';
import 'lavori_comune.dart';
import 'prezzari_comune.dart';

/// Le voci di un computo con la loro classificazione (TOL o categoria SOA): AURA propone, l'utente conferma una voce, un gruppo o tutte.
/// Uguale per le due finestre, che mettono sopra il loro prospetto ([testa]).
class ElencoClassificazione extends StatefulWidget {
  const ElencoClassificazione({
    super.key,
    required this.api,
    required this.percorso,
    required this.modello,
    required this.dati,
    required this.aggiorna,
    required this.testa,
    required this.nome,
    this.perCategoria = false,
  });

  final ApiClient api;

  /// GET e PUT delle scelte; [modello] chiede le proposte al modello interno.
  final String percorso, modello;
  final Dati dati;

  /// Riceve la risposta dopo un salvataggio.
  final ValueChanged<Dati> aggiorna;
  final List<Widget> testa;

  /// «TOL» o «categoria».
  final String nome;

  /// Raggruppa subito per categoria del computo e non per capitolo del prezzario.
  final bool perCategoria;

  @override
  State<ElencoClassificazione> createState() => _ElencoClassificazioneState();
}

class _ElencoClassificazioneState extends State<ElencoClassificazione> {
  late bool _perCategoria = widget.perCategoria;
  String _filtro = 'tutte';
  bool _lavoro = false;

  /// Proposte del modello, finché la finestra è aperta.
  final Map<String, Dati> _modello = {};

  List<Dati> get _articoli => elencoDi(widget.dati['articoli']);

  Dati? _proposta(Dati a) => a['valore'] != null ? null : (a['proposta'] as Dati?) ?? _modello['${a['chiave']}'];

  bool _mostra(Dati a) => switch (_filtro) {
        'confermare' => _proposta(a) != null,
        'scegliere' => a['valore'] == null && _proposta(a) == null && a['sicurezza'] != true,
        _ => true,
      };

  Dati _scelta(Dati a, String? valore, String origine) => {'ambito': 'articolo', 'chiave': a['chiave'], 'valore': valore, 'versione': a['versione'], 'origine': origine};

  Future<void> _salva(List<Dati> righe) async {
    if (righe.isEmpty) return;
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.put(widget.percorso, {'righe': righe}) as Dati;
      if (mounted) widget.aggiorna(r);
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  Future<void> _conferma(Iterable<Dati> articoli) => _salva([
        for (final a in articoli)
          if (_proposta(a) case final p?) _scelta(a, '${p['valore']}', '${p['origine']}'),
      ]);

  Future<void> _scegli(String titolo, String? attuale, Future<void> Function(String? valore) fai) async {
    final v = await showDialog<String>(
      context: context,
      builder: (_) => _FinestraValore(titolo: titolo, valori: (widget.dati['valori'] as Map).cast<String, String>(), attuale: attuale),
    );
    if (v != null && mounted) await fai(v.isEmpty ? null : v);
  }

  Future<void> _chiediModello() async {
    setState(() => _lavoro = true);
    try {
      final r = await widget.api.post(widget.modello, const <String, dynamic>{}) as Dati;
      if (!mounted) return;
      final p = (r['proposte'] as Map).cast<String, dynamic>();
      setState(() => _modello.addAll({for (final x in p.entries) x.key: x.value as Dati}));
      mostraMessaggio(
          context,
          r['chieste'] == 0
              ? 'Non ci sono voci senza proposta'
              : [
                  'Il modello propone ${p.length} voci su ${r['chieste']}: controllale e confermale',
                  if ((r['rimaste'] as int? ?? 0) > 0) 'ne restano ${r['rimaste']}, chiedi di nuovo',
                  if (r['avviso'] != null) '${r['avviso']}',
                ].join('. '));
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    } finally {
      if (mounted) setState(() => _lavoro = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final tutti = _articoli, daConfermare = [for (final a in tutti) if (_proposta(a) != null) a];
    final senza = [for (final a in tutti) if (a['valore'] == null && _proposta(a) == null && a['sicurezza'] != true) a];
    final gruppi = <String, List<Dati>>{};
    for (final a in tutti.where(_mostra)) {
      for (final g in _perCategoria ? (a['categorie'] as List).cast<String>() : ['${a['capitolo']}']) {
        (gruppi[g] ??= []).add(a);
      }
    }
    final nomi = [...gruppi.keys];
    return CustomScrollView(slivers: [
      SliverPadding(
        padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
        sliver: SliverList.list(children: [
          ...widget.testa,
          const SizedBox(height: 16),
          Text('Voci del computo', style: Theme.of(context).textTheme.titleMedium),
          const SizedBox(height: 8),
          Wrap(spacing: 8, runSpacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            AzioneModifica(
              child: FilledButton.icon(
                key: const ValueKey('conferma-tutte'),
                onPressed: _lavoro || daConfermare.isEmpty ? null : () => _conferma(daConfermare),
                icon: const Icon(Icons.done_all),
                label: Text('Conferma le proposte (${daConfermare.length})'),
              ),
            ),
            AzioneModifica(
              child: OutlinedButton.icon(
                key: const ValueKey('chiedi-modello'),
                onPressed: _lavoro || senza.isEmpty ? null : _chiediModello,
                icon: const Icon(Icons.auto_awesome_outlined),
                label: Text('Chiedi al modello per ${senza.length} voci'),
              ),
            ),
            for (final (k, t) in [('tutte', 'Tutte'), ('confermare', 'Da confermare'), ('scegliere', 'Senza proposta')])
              ChoiceChip(label: Text(t), selected: _filtro == k, onSelected: (_) => setState(() => _filtro = k)),
            FilterChip(
              key: const ValueKey('per-categoria'),
              label: const Text('Per categoria del computo'),
              selected: _perCategoria,
              onSelected: (v) => setState(() => _perCategoria = v),
            ),
            ScaricaTabella.mappe(titolo: 'Voci con ${widget.nome}', elenco: tutti, colonne: {
              'Codice': 'codice', 'Descrizione': 'descrizione', 'Capitolo': 'capitolo', 'Categorie': 'categorie', 'Importo €': (a) => num.tryParse('${a['importo']}'), //
              'Confermata': 'valore', 'Proposta': (a) => _proposta(a as Dati)?['valore'], 'Perché': (a) => _proposta(a as Dati)?['motivo'], 'Confermata da': 'confermata_da',
            }),
          ]),
          if (_lavoro) const Padding(padding: EdgeInsets.only(top: 8), child: LinearProgressIndicator()),
          if (nomi.isEmpty) Padding(padding: const EdgeInsets.only(top: 12), child: Text(_filtro == 'tutte' ? 'Il computo non ha voci.' : 'Nessuna voce con questo filtro.')),
        ]),
      ),
      SliverPadding(
        padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
        sliver: SliverList.builder(itemCount: nomi.length, itemBuilder: (_, i) => _gruppo(nomi[i], gruppi[nomi[i]]!, aperto: nomi.length == 1)),
      ),
    ]);
  }

  Widget _gruppo(String nome, List<Dati> voci, {required bool aperto}) {
    final proposte = [for (final a in voci) if (_proposta(a) != null) a];
    final categoria = _perCategoria ? elencoDi(widget.dati['categorie']).where((c) => c['nome'] == nome).firstOrNull : null;
    final importo = voci.fold<num>(0, (t, a) => t + (num.tryParse('${a['importo']}') ?? 0));
    final manca = voci.where((a) => a['valore'] == null && a['sicurezza'] != true).length;
    final titolo = nome.isEmpty ? (_perCategoria ? 'Senza categoria' : 'Senza capitolo') : nome;
    return ExpansionTile(
      key: PageStorageKey('gruppo-$_perCategoria-$nome'),
      initiallyExpanded: aperto,
      tilePadding: EdgeInsets.zero,
      title: Text(titolo),
      subtitle: Text([
        '${voci.length} articoli',
        // un articolo in più categorie conta qui per intero: l'importo del gruppo si dice solo per capitolo
        if (!_perCategoria) '${euro(importo)} €',
        manca == 0 ? 'completo' : '$manca da confermare',
        if (categoria?['valore'] != null) 'tutta la categoria: ${categoria!['valore']}',
      ].join(' · ')),
      children: [
        Align(
          alignment: Alignment.centerLeft,
          child: Wrap(spacing: 8, runSpacing: 4, children: [
            AzioneModifica(
              child: TextButton.icon(
                key: ValueKey('conferma-gruppo-$nome'),
                onPressed: _lavoro || proposte.isEmpty ? null : () => _conferma(proposte),
                icon: const Icon(Icons.done),
                label: Text('Conferma ${proposte.length} proposte'),
              ),
            ),
            AzioneModifica(
              child: TextButton.icon(
                key: ValueKey('assegna-gruppo-$nome'),
                onPressed: _lavoro
                    ? null
                    : () => _scegli(titolo, categoria?['valore'] as String?, (v) {
                          if (categoria != null) {
                            return _salva([{'ambito': 'categoria', 'chiave': categoria['chiave'], 'valore': v, 'versione': categoria['versione'], 'origine': 'manuale'}]);
                          }
                          return _salva([for (final a in voci) if (a['sicurezza'] != true) _scelta(a, v, 'manuale')]);
                        }),
                icon: const Icon(Icons.edit_outlined),
                label: Text(categoria != null ? 'Assegna alla categoria' : 'Assegna a tutte'),
              ),
            ),
          ]),
        ),
        for (final a in voci) _voce(a),
      ],
    );
  }

  Widget _voce(Dati a) {
    final p = _proposta(a), valore = a['valore'] as String?, sola = soloConsultazione(context);
    final valori = (widget.dati['valori'] as Map).cast<String, String>();
    return ListTile(
      key: ValueKey('voce-${a['chiave']}'),
      dense: true,
      contentPadding: const EdgeInsets.only(left: 8),
      leading: Icon(valore != null ? Icons.check_circle_outlined : p != null ? Icons.help_outline : Icons.radio_button_unchecked,
          color: valore != null ? Colors.green.shade700 : Theme.of(context).colorScheme.outline,
          semanticLabel: valore != null ? 'Confermata' : p != null ? 'Proposta' : 'Da scegliere'),
      title: Text('${'${a['codice']}'.isEmpty ? '' : '${a['codice']} – '}${a['descrizione']}', maxLines: 2, overflow: TextOverflow.ellipsis),
      subtitle: Text([
        if (valore != null)
          valori[valore] ?? valore
        else if (p != null)
          'proposta ${valori[p['valore']] ?? p['valore']}: ${p['motivo']}'
        else if (a['sicurezza'] == true)
          'costo della sicurezza: non serve scegliere'
        else
          'da scegliere',
        '${euro(a['importo'])} €',
        if (a['confermata_da'] != null && valore != null) 'confermata da ${a['confermata_da']}',
      ].join(' · ')),
      trailing: p == null || sola ? null : IconButton(tooltip: 'Conferma', icon: const Icon(Icons.done), onPressed: _lavoro ? null : () => _conferma([a])),
      onTap: sola || _lavoro ? null : () => _scegli('${a['descrizione']}', a['proprio'] as String?, (v) => _salva([_scelta(a, v, 'manuale')])),
    );
  }
}

/// Scelta di un valore da un elenco breve, con la ricerca. Restituisce il codice, vuoto per togliere.
class _FinestraValore extends StatefulWidget {
  const _FinestraValore({required this.titolo, required this.valori, this.attuale});

  final String titolo;
  final Map<String, String> valori;
  final String? attuale;

  @override
  State<_FinestraValore> createState() => _FinestraValoreState();
}

class _FinestraValoreState extends State<_FinestraValore> {
  String _q = '';

  @override
  Widget build(BuildContext context) => AlertDialog(
        insetPadding: const EdgeInsets.all(12),
        title: Text(widget.titolo, maxLines: 3, overflow: TextOverflow.ellipsis),
        content: SizedBox(
          width: 520,
          height: 420,
          child: Column(children: [
            TextField(decoration: const InputDecoration(labelText: 'Cerca', prefixIcon: Icon(Icons.search), isDense: true), onChanged: (v) => setState(() => _q = v.trim().toLowerCase())),
            Expanded(
              child: ListView(children: [
                for (final v in widget.valori.entries)
                  if (v.value.toLowerCase().contains(_q))
                    ListTile(key: ValueKey('valore-${v.key}'), dense: true, title: Text(v.value), selected: v.key == widget.attuale, onTap: () => Navigator.pop(context, v.key)),
              ]),
            ),
          ]),
        ),
        actions: [
          if (widget.attuale != null) TextButton(onPressed: () => Navigator.pop(context, ''), child: const Text('Togli la scelta')),
          TextButton(onPressed: () => Navigator.pop(context), child: const Text('Annulla')),
        ],
      );
}
