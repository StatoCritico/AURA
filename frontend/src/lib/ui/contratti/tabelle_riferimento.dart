import 'package:flutter/material.dart';

import '../permessi.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import 'contratti_api.dart';

/// Etichette delle famiglie dei contratti (common/contratti MACRO_TIPI): le sottovoci di Contratti.
const etichetteFamiglie = {
  'affidamento': 'Affidamenti',
  'accordo_quadro': 'Accordi quadro',
  'contratto_applicativo': 'Contratti applicativi',
  'servizio_professionale': 'Servizi professionali',
};

/// Una tabella di riferimento dell'area contratti. I tipi di contratto, le classificazioni, le
/// categorie (lettera del codice AAXNN) e i tipi di ruolo sono vocabolari di NocoBase e di
/// Bitrix24: qui si vedono soltanto. I codici degli appalti (CCNN) sono di AURA: elenco
/// modificabile in griglia, scheda, nuova voce, eliminazione (solo se non assegnata a contratti).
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

  /// Solo i codici degli appalti si modificano da AURA.
  bool get _solaLettura => widget.solaLettura || !_codici;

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
    final m = !_solaLettura;
    if (_codici) {
      return [
        ColonnaTabella('ccnn', 'Codice', larghezza: 90, modificabile: m),
        ColonnaTabella('denominazione', 'Denominazione', larghezza: 380, modificabile: m),
        ColonnaTabella('riferimento_normativo', 'Riferimento normativo', larghezza: 380, modificabile: m),
        ColonnaTabella('vigenza_inizio', 'Vigente dal', tipo: TipoColonna.data, larghezza: 120, modificabile: m),
        ColonnaTabella('vigenza_fine', 'Vigente fino al', tipo: TipoColonna.data, larghezza: 130, modificabile: m),
        ColonnaTabella('urn_normattiva', 'URN Normattiva', larghezza: 300, modificabile: m),
        ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 400, modificabile: m),
      ];
    }
    return switch (widget.tabella) {
      'tipi' => [
          const ColonnaTabella('sigla', 'Sigla', larghezza: 90),
          const ColonnaTabella('denominazione', 'Denominazione', larghezza: 320),
          ColonnaTabella('macro', 'Sottovoce di Contratti',
              tipo: TipoColonna.scelta, larghezza: 220, scelte: [for (final e in etichetteFamiglie.entries) (e.key, e.value)]),
          const ColonnaTabella('attivo', 'Valido', tipo: TipoColonna.booleano, larghezza: 80),
        ],
      'classificazioni' => const [
          ColonnaTabella('sigla', 'Sigla', larghezza: 90),
          ColonnaTabella('denominazione', 'Denominazione', larghezza: 260),
          ColonnaTabella('criterio', 'Criterio', tipo: TipoColonna.testoLungo, larghezza: 420),
          ColonnaTabella('ordine', 'Ordine', tipo: TipoColonna.intero, larghezza: 80),
          ColonnaTabella('attivo', 'Valida', tipo: TipoColonna.booleano, larghezza: 80),
        ],
      'categorie' => const [
          ColonnaTabella('codice', 'Lettera', larghezza: 90),
          ColonnaTabella('nome', 'Categoria', larghezza: 320),
        ],
      _ => const [ColonnaTabella('nome', 'Tipo di ruolo (dai ruoli di Bitrix24)', larghezza: 420)],
    };
  }

  Future<void> _nuova() async {
    final primo = TextEditingController(), secondo = TextEditingController();
    final ok = await showDialog<bool>(
      context: context,
      builder: (c) => LiberaAllaFine(
        [primo, secondo],
        child: Builder(
          builder: (c) => AlertDialog(
            title: Text('Nuova voce: ${widget.titolo.toLowerCase()}'),
            content: SizedBox(
              width: 440,
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                TextField(
                  controller: primo,
                  autofocus: true,
                  decoration: const InputDecoration(labelText: 'Codice * (es. D36C)'),
                ),
                TextField(
                  controller: secondo,
                  decoration: const InputDecoration(labelText: 'Denominazione *'),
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
    final dati = {'ccnn': a, 'denominazione': b};
    try {
      await _api.nuovaVoce(widget.tabella, dati);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  Future<void> _elimina(Map<String, dynamic> voce) async {
    final nome = voce['nome'] ?? voce['ccnn'];
    if (!await conferma(context, 'Eliminare la voce?', '«$nome» sarà eliminata. Un codice già assegnato a dei contratti non si elimina.')) {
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
  Widget build(BuildContext context) => FutureBuilder<List<Map<String, dynamic>>>(
        future: _voci,
        builder: (context, snap) => TabellaScheda(
          caricamento: snap.connectionState != ConnectionState.done,
          errore: snap.error,
          riprova: _ricarica,
          guida: widget.descrizione == null ? null : Guida(widget.titolo, [widget.descrizione!]),
          colonne: _colonne,
          righe: snap.data ?? const [],
          titoloScheda: (r) => _codici ? '${r['ccnn']} – ${r['denominazione']}' : '${r['denominazione'] ?? r['nome']}',
          onSelezione: (r) => setState(() => _selezionata = r),
          onSalvaCampo: _solaLettura
              ? null
              : (riga, campo, valore) => _api.modificaVoce(widget.tabella, riga['id'] as Object, {campo: valore}),
          // la descrizione nella riga in alto, ridotta: tutta al passaggio del mouse e nella guida
          filtri: [
            if (widget.descrizione != null)
              ConstrainedBox(
                constraints: const BoxConstraints(maxWidth: 520),
                child: Tooltip(
                  message: widget.descrizione!,
                  waitDuration: ritardoSuggerimento,
                  child: Row(mainAxisSize: MainAxisSize.min, children: [
                    const Icon(Icons.info_outline, size: 18),
                    const SizedBox(width: 6),
                    Flexible(child: Text(widget.descrizione!, maxLines: 2, overflow: TextOverflow.ellipsis)),
                  ]),
                ),
              ),
          ],
          azioni: [
            if (!_codici)
              const Text.rich(TextSpan(children: [
                WidgetSpan(child: Icon(Icons.lock_outline, size: 16)),
                TextSpan(text: ' Vocabolario in archivio: sola lettura'),
              ])),
            // AURA: i vocabolari in archivio non si modificano mai; con «Mostra» (sola consultazione)
            // i pulsanti restano visibili ma disattivati
            if (_codici) ...[
              AzioneModifica(
                consultazione: _solaLettura,
                child: FilledButton.tonalIcon(onPressed: _nuova, icon: const Icon(Icons.add), label: const Text('Nuova voce')),
              ),
              AzioneModifica(
                consultazione: _solaLettura,
                child: IconButton(
                  tooltip: 'Elimina la voce selezionata',
                  onPressed: _selezionata == null ? null : () => _elimina(_selezionata!),
                  icon: IconaElimina(attiva: _selezionata != null),
                ),
              ),
            ],
          ],
        ),
      );
}
