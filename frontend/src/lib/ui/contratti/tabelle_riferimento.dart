import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../stato/auth_state.dart';

import '../permessi.dart';
import '../comune/tabella_scheda.dart';
import '../comuni.dart';
import 'contratti_api.dart';
import 'tipi_ruolo_importa.dart';

/// Etichette delle famiglie dei contratti (common/contratti MACRO_TIPI), con la sottovoce di
/// Contratti in cui compaiono: affidamenti e servizi professionali stanno in «Diretti».
const etichetteFamiglie = {
  'affidamento': 'Diretti',
  'servizio_professionale': 'Diretti (servizi professionali)',
  'accordo_quadro': 'Accordi quadro',
  'contratto_applicativo': 'Contratti applicativi',
  'gara': 'Gare',
  'global': 'Global',
};

/// Un campo del dialogo «Nuova voce» ([chiediNuovaRiga]): chiave inviata all'API, etichetta, se è
/// obbligatorio, scelte facoltative (valore, etichetta) e suggerimento.
typedef CampoNuovo = ({String campo, String etichetta, bool obbligatorio, List<(Object?, String)>? scelte, String? aiuto});

CampoNuovo campoNuovo(String campo, String etichetta,
        {bool obbligatorio = false, List<(Object?, String)>? scelte, String? aiuto}) =>
    (campo: campo, etichetta: etichetta, obbligatorio: obbligatorio, scelte: scelte, aiuto: aiuto);

/// Dialogo «Nuova voce» con i [campi]: restituisce i valori scritti (testi vuoti esclusi) o null se
/// annullato. I campi obbligatori hanno l'asterisco; il controllo vero lo fa l'API.
Future<Map<String, dynamic>?> chiediNuovaRiga(BuildContext context, String titolo, List<CampoNuovo> campi) async {
  final testi = [for (final _ in campi) TextEditingController()];
  final scelte = <String, Object?>{};
  final ok = await showDialog<bool>(
    context: context,
    builder: (c) => LiberaAllaFine(
      testi,
      child: StatefulBuilder(
        builder: (c, aggiorna) => AlertDialog(
          title: Text(titolo),
          content: SizedBox(
            width: 460,
            child: SingleChildScrollView(
              child: Column(mainAxisSize: MainAxisSize.min, children: [
                for (final (i, f) in campi.indexed)
                  if (f.scelte != null)
                    DropdownButtonFormField<Object?>(
                      initialValue: scelte[f.campo],
                      isExpanded: true,
                      decoration: InputDecoration(labelText: '${f.etichetta}${f.obbligatorio ? ' *' : ''}', helperText: f.aiuto),
                      items: [for (final s in f.scelte!) DropdownMenuItem(value: s.$1, child: Text(s.$2, overflow: TextOverflow.ellipsis))],
                      onChanged: (v) => aggiorna(() => scelte[f.campo] = v),
                    )
                  else
                    TextField(
                      controller: testi[i],
                      autofocus: i == 0,
                      decoration: InputDecoration(labelText: '${f.etichetta}${f.obbligatorio ? ' *' : ''}', helperText: f.aiuto),
                    ),
              ]),
            ),
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(c, false), child: const Text('Annulla')),
            FilledButton(onPressed: () => Navigator.pop(c, true), child: const Text('Crea')),
          ],
        ),
      ),
    ),
  );
  if (ok != true) return null;
  return {
    for (final (i, f) in campi.indexed)
      if (f.scelte != null && scelte[f.campo] != null)
        f.campo: scelte[f.campo]
      else if (f.scelte == null && testi[i].text.trim().isNotEmpty)
        f.campo: testi[i].text.trim(),
  };
}

/// Una tabella di riferimento dell'area contratti. Dal 18/12/2026 (decisioni dell'utente: NocoBase
/// fuori, AURA autonoma da Bitrix24) tipi di contratto, codici degli appalti, classificazioni e tipi
/// di ruolo si modificano in AURA (griglia e scheda, «Nuova voce», «Elimina»: i tipi e le
/// classificazioni si chiudono, i codici e i tipi di ruolo si cancellano solo se non usati). Le
/// categorie (lettera del codice AAXNN) restano fisse: sono il vincolo del database.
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

/// Tabelle di riferimento che si modificano in AURA (tutte tranne le categorie).
const tabelleModificabili = {'tipi', 'codici', 'tipi-ruolo', 'classificazioni'};

/// Sigle dei tipi di contratto usate dai trigger del codice e dalle sottovoci: fisse.
const sigleDiSistema = {'AQ', 'CA', 'GS', 'BG'};

class _TabellaRiferimentoState extends State<TabellaRiferimento> {
  late final ContrattiApi _api = ContrattiApi(apiDi(context));
  late Future<List<Map<String, dynamic>>> _voci;
  Map<String, dynamic>? _selezionata;

  bool get _codici => widget.tabella == 'codici';

  bool get _tipiRuolo => widget.tabella == 'tipi-ruolo';

  bool get _amministratore {
    try {
      return context.read<AuthState>().utente?.isAdmin ?? false;
    } on ProviderNotFoundException {
      return false;
    }
  }

  /// «Importa i tipi di ruolo» (amministratore): anteprima, scelta e conferma.
  Future<void> _importaTipiRuolo() async {
    final fatto = await showDialog<bool>(
      context: context,
      barrierDismissible: false,
      builder: (_) => ImportaTipiRuoloDialog(api: _api),
    );
    if (fatto == true) _ricarica();
  }

  /// Le categorie non si modificano mai; le altre tabelle con «Usa» sulla scheda.
  bool get _fissa => !tabelleModificabili.contains(widget.tabella);

  bool get _solaLettura => widget.solaLettura || _fissa;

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
          ColonnaTabella('sigla', 'Sigla', larghezza: 90, modificabile: m),
          ColonnaTabella('denominazione', 'Denominazione', larghezza: 320, modificabile: m),
          // calcolata dalla sigla (common/contratti): non si scrive
          ColonnaTabella('macro', 'Sottovoce di Contratti',
              tipo: TipoColonna.scelta, larghezza: 220, scelte: [for (final e in etichetteFamiglie.entries) (e.key, e.value)]),
          ColonnaTabella('attivo', 'Valido', tipo: TipoColonna.booleano, larghezza: 80, modificabile: m),
          ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 320, modificabile: m),
        ],
      'classificazioni' => [
          ColonnaTabella('sigla', 'Sigla', larghezza: 90, modificabile: m),
          ColonnaTabella('denominazione', 'Denominazione', larghezza: 260, modificabile: m),
          ColonnaTabella('criterio', 'Criterio', tipo: TipoColonna.testoLungo, larghezza: 420, modificabile: m),
          ColonnaTabella('ordine', 'Ordine', tipo: TipoColonna.intero, larghezza: 80, modificabile: m),
          ColonnaTabella('attivo', 'Valida', tipo: TipoColonna.booleano, larghezza: 80, modificabile: m),
          ColonnaTabella('note', 'Note', tipo: TipoColonna.testoLungo, larghezza: 300, modificabile: m),
          // id tecnico dell'elemento in Bitrix24: visibile, non si scrive
          const ColonnaTabella('bitrix_id', 'ID Bitrix24', tipo: TipoColonna.intero, larghezza: 100),
        ],
      'categorie' => const [
          ColonnaTabella('codice', 'Lettera', larghezza: 90),
          ColonnaTabella('nome', 'Categoria', larghezza: 320),
        ],
      // tabella tipi_ruolo dell'archivio + tipi usati nei ruoli + elenco di riferimento: si modificano
      // le voci della tabella (le altre si aggiungono con «Nuova voce» o «Importa»)
      _ => [
          ColonnaTabella('codice', 'Codice', larghezza: 90, modificabile: m),
          ColonnaTabella('nome', 'Tipo di ruolo', larghezza: 340, modificabile: m),
          ColonnaTabella('nomi_bitrix', 'Nomi in Bitrix24', larghezza: 280, modificabile: m),
          const ColonnaTabella('ruoli', 'Ruoli', tipo: TipoColonna.intero, larghezza: 80),
          const ColonnaTabella('stato', 'Dove', larghezza: 260),
          ColonnaTabella('fonte', 'Fonte', larghezza: 380, modificabile: m),
        ],
    };
  }

  /// Campi del dialogo «Nuova voce» di ogni tabella.
  List<CampoNuovo> get _campiNuovi => switch (widget.tabella) {
        'codici' => [
            campoNuovo('ccnn', 'Codice', obbligatorio: true, aiuto: 'es. D36C'),
            campoNuovo('denominazione', 'Denominazione'),
            campoNuovo('vigenza_inizio', 'Vigente dal', aiuto: 'gg/mm/aaaa'),
            campoNuovo('riferimento_normativo', 'Riferimento normativo'),
          ],
        'tipi' => [
            campoNuovo('sigla', 'Sigla', obbligatorio: true, aiuto: 'maiuscole e cifre, al massimo 10 (AQ, CA, GS, BG sono riservate)'),
            campoNuovo('denominazione', 'Denominazione', obbligatorio: true),
          ],
        'classificazioni' => [
            campoNuovo('sigla', 'Sigla', obbligatorio: true, aiuto: 'maiuscole e cifre, al massimo 10'),
            campoNuovo('denominazione', 'Denominazione', obbligatorio: true),
            campoNuovo('criterio', 'Criterio'),
            campoNuovo('ordine', 'Ordine'),
          ],
        _ => [
            campoNuovo('nome', 'Tipo di ruolo', obbligatorio: true),
            campoNuovo('codice', 'Codice', aiuto: 'vuoto: le iniziali del nome'),
            campoNuovo('nomi_bitrix', 'Nomi in Bitrix24', aiuto: 'separati da virgole'),
          ],
      };

  Future<void> _nuova() async {
    final dati = await chiediNuovaRiga(context, 'Nuova voce: ${widget.titolo.toLowerCase()}', _campiNuovi);
    if (dati == null) return;
    try {
      await _api.nuovaVoce(widget.tabella, dati);
      _ricarica();
    } catch (e) {
      if (mounted) mostraErrore(context, e);
    }
  }

  /// Le voci dei tipi di ruolo che non sono nella tabella (dai ruoli o dall'elenco di riferimento) non
  /// si modificano: prima si aggiungono.
  Future<Map<String, dynamic>?> _salva(Map<String, dynamic> riga, String campo, Object? valore) async {
    if (_tipiRuolo && riga['in_archivio'] != true) {
      throw Exception('Voce non ancora nella tabella: aggiungila con «Nuova voce» o «Importa i tipi di ruolo…»');
    }
    final nuova = await _api.modificaVoce(widget.tabella, riga['id'] as Object, {campo: valore});
    return nuova;
  }

  Future<void> _elimina(Map<String, dynamic> voce) async {
    final nome = voce['denominazione'] ?? voce['nome'] ?? voce['ccnn'];
    final (titolo, testo) = switch (widget.tabella) {
      'tipi' || 'classificazioni' => ('Chiudere la voce?',
          '«$nome» non sarà più proposta nei menu; resta sui contratti che la usano (si riapre con «Valido»).'),
      'codici' => ('Eliminare il codice?', '«$nome» sarà eliminato. Un codice assegnato a dei contratti non si elimina.'),
      _ => ('Eliminare il tipo di ruolo?', '«$nome» sarà eliminato (o chiuso). Un tipo usato nei ruoli non si elimina.'),
    };
    if (!await conferma(context, titolo, testo)) return;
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
          nuovo: _fissa
              ? null
              : AzioneModifica(
                  consultazione: _solaLettura,
                  child: FilledButton.tonalIcon(onPressed: _nuova, icon: const Icon(Icons.add), label: const Text('Nuova voce')),
                ),
          titolo: widget.titolo,
          solaConsultazione: widget.solaLettura ? true : null,
          caricamento: snap.connectionState != ConnectionState.done,
          errore: snap.error,
          riprova: _ricarica,
          guida: widget.descrizione == null ? null : Guida(widget.titolo, [widget.descrizione!]),
          colonne: _colonne,
          righe: snap.data ?? const [],
          titoloScheda: (r) => _codici ? '${r['ccnn']} – ${r['denominazione']}' : '${r['denominazione'] ?? r['nome']}',
          onSelezione: (r) => setState(() => _selezionata = r),
          onSalvaCampo: _solaLettura ? null : _salva,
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
            if (_fissa)
              const Tooltip(
                message: 'Le categorie sono la lettera del codice AAXNN: le fissano il vincolo e i trigger del database',
                waitDuration: ritardoSuggerimento,
                child: Text.rich(TextSpan(children: [
                  WidgetSpan(child: Icon(Icons.lock_outline, size: 16)),
                  TextSpan(text: ' Valori fissi del database'),
                ])),
              ),
            if (_tipiRuolo && _amministratore && !widget.solaLettura)
              Tooltip(
                message: 'Aggiunge alla tabella dell\'archivio i tipi di ruolo che mancano (usati nei ruoli o '
                    'dell\'elenco di riferimento), dopo un\'anteprima. Solo l\'amministratore.',
                waitDuration: ritardoSuggerimento,
                child: FilledButton.tonalIcon(
                  onPressed: _importaTipiRuolo,
                  icon: const Icon(Icons.playlist_add),
                  label: const Text('Importa i tipi di ruolo…'),
                ),
              ),
            // con «Mostra» (sola consultazione) i pulsanti restano visibili ma disattivati
            if (!_fissa) ...[
              AzioneModifica(
                consultazione: _solaLettura,
                child: IconButton(
                  tooltip: widget.tabella == 'tipi' || widget.tabella == 'classificazioni'
                      ? 'Chiude la voce selezionata (non si cancella)'
                      : 'Elimina la voce selezionata',
                  onPressed: _selezionata == null || (_tipiRuolo && _selezionata!['in_archivio'] != true)
                      ? null
                      : () => _elimina(_selezionata!),
                  icon: IconaElimina(attiva: _selezionata != null),
                ),
              ),
            ],
          ],
        ),
      );
}
