import 'package:flutter/material.dart';

import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import 'contratti_api.dart';

/// Etichette delle famiglie dei tipi di contratto (common/contratti MACRO_TIPI).
const etichetteFamiglie = {
  'affidamento': 'Affidamento',
  'accordo_quadro': 'Accordo quadro',
  'contratto_applicativo': 'Contratto applicativo',
  'incarico_professionale': 'Incarico professionale',
};

/// Una tabella di riferimento dell'area contratti (tipi di contratto, codici degli appalti,
/// tipi di ruolo, classificazioni, categorie): elenco modificabile in griglia, scheda, nuova
/// voce, eliminazione (solo se non usata: altrimenti si disattiva).
class TabellaRiferimento extends StatefulWidget {
  const TabellaRiferimento({super.key, required this.tabella, required this.titolo, this.solaLettura = false, this.descrizione});

  /// tipi, codici, tipi-ruolo, classificazioni, categorie (percorso dell'API).
  final String tabella;
  final String titolo;
  final bool solaLettura;
  final String? descrizione;

  @override
  State<TabellaRiferimento> createState() => _TabellaRiferimentoState();
}

class _TabellaRiferimentoState extends State<TabellaRiferimento> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<List<Map<String, dynamic>>> _voci;
  Map<String, dynamic>? _selezionata;

  bool get _codici => widget.tabella == 'codici';

  @override
  void initState() {
    super.initState();
    _voci = _api.voci(widget.tabella);
  }

  void _ricarica() => setState(() {
        _selezionata = null;
        _voci = _api.voci(widget.tabella);
      });

  List<ColonnaTabella> get _colonne {
    final m = !widget.solaLettura;
    if (_codici) {
      return [
        ColonnaTabella('ccnn', 'CCNN', larghezza: 90, modificabile: m),
        ColonnaTabella('denominazione', 'Denominazione', larghezza: 380, modificabile: m),
        ColonnaTabella('riferimento_normativo', 'Riferimento normativo', larghezza: 380, modificabile: m),
        ColonnaTabella('vigenza_inizio', 'Vigente dal', tipo: TipoColonna.data, larghezza: 120, modificabile: m),
        ColonnaTabella('vigenza_fine', 'Vigente fino al', tipo: TipoColonna.data, larghezza: 130, modificabile: m),
        ColonnaTabella('urn_normattiva', 'URN Normattiva', larghezza: 300, modificabile: m),
        ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 400, modificabile: m),
      ];
    }
    return [
      ColonnaTabella('codice', 'Codice', larghezza: 130, modificabile: m),
      ColonnaTabella('nome', 'Nome', larghezza: 320, modificabile: m),
      if (widget.tabella == 'tipi')
        ColonnaTabella('macro', 'Famiglia',
            tipo: TipoColonna.scelta,
            larghezza: 200,
            modificabile: m,
            scelte: [for (final e in etichetteFamiglie.entries) (e.key, e.value)]),
      ColonnaTabella('descrizione', 'Descrizione', tipo: TipoColonna.testoLungo, larghezza: 360, modificabile: m),
      ColonnaTabella('ordine', 'Ordine', tipo: TipoColonna.intero, larghezza: 90, modificabile: m),
      ColonnaTabella('attivo', 'Attivo', tipo: TipoColonna.booleano, larghezza: 80, modificabile: m),
    ];
  }

  Future<void> _nuova() async {
    final primo = TextEditingController(), secondo = TextEditingController();
    var macro = 'affidamento';
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [primo, secondo],
        child: StatefulBuilder(
          builder: (c, aggiorna) => AlertDialog(
            title: Text('Nuova voce: ${widget.titolo.toLowerCase()}'),
            content: SizedBox(
              width: 440,
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                TextField(
                  controller: primo,
                  autofocus: true,
                  decoration: InputDecoration(labelText: _codici ? 'CCNN * (es. CC07)' : 'Nome *'),
                ),
                TextField(
                  controller: secondo,
                  decoration: InputDecoration(labelText: _codici ? 'Denominazione *' : 'Codice'),
                ),
                if (widget.tabella == 'tipi')
                  DropdownButtonFormField<String>(
                    initialValue: macro,
                    decoration: const InputDecoration(labelText: 'Famiglia *'),
                    items: [
                      for (final e in etichetteFamiglie.entries) DropdownMenuItem(value: e.key, child: Text(e.value)),
                    ],
                    onChanged: (v) => aggiorna(() => macro = v ?? macro),
                  ),
              ]),
            ),
            actions: [
              TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
              FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Crea')),
            ],
          ),
        ),
      ),
    );
    if (ok != true) return;
    final a = primo.text.trim(), b = secondo.text.trim();
    final dati = _codici
        ? {'ccnn': a, 'denominazione': b}
        : {'nome': a, if (b.isNotEmpty) 'codice': b, if (widget.tabella == 'tipi') 'macro': macro};
    try {
      await _api.nuovaVoce(widget.tabella, dati);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Map<String, dynamic> voce) async {
    final nome = voce['nome'] ?? voce['ccnn'];
    if (!await conferma(context, 'Eliminare la voce?', '«$nome» sarà eliminata. Una voce in uso non si elimina: si disattiva.')) {
      return;
    }
    try {
      await _api.eliminaVoce(widget.tabella, voce['id'] as Object);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  @override
  Widget build(BuildContext context) => Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (widget.descrizione != null)
          Padding(padding: const EdgeInsets.fromLTRB(16, 12, 16, 0), child: Text(widget.descrizione!)),
        Expanded(
          child: Caricamento<List<Map<String, dynamic>>>(
            future: _voci,
            riprova: _ricarica,
            builder: (context, voci) => TabellaScheda(
              colonne: _colonne,
              righe: voci,
              titoloScheda: (r) => _codici ? '${r['ccnn']} – ${r['denominazione']}' : '${r['nome']}',
              onSelezione: (r) => setState(() => _selezionata = r),
              onSalvaCampo: widget.solaLettura
                  ? null
                  : (riga, campo, valore) => _api.modificaVoce(widget.tabella, riga['id'] as Object, {campo: valore}),
              azioni: [
                if (!widget.solaLettura) ...[
                  FilledButton.tonalIcon(onPressed: _nuova, icon: const Icon(Icons.add), label: const Text('Nuova voce')),
                  IconButton(
                    tooltip: 'Elimina la voce selezionata',
                    onPressed: _selezionata == null ? null : () => _elimina(_selezionata!),
                    icon: IconaElimina(attiva: _selezionata != null),
                  ),
                ],
              ],
            ),
          ),
        ),
      ]);
}
