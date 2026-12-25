import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../../api/api_client.dart';
import '../../util/scelta_file.dart';
import '../comuni.dart';
import '../permessi.dart';
import '../scarica_tabella.dart';
import '../trasparenza/browser.dart' show scaricaBytes;
import 'prezzari_albero.dart';
import 'prezzari_analisi.dart';
import 'prezzari_comune.dart';
import 'prezzari_confronto.dart';
import 'prezzari_elenco.dart';
import 'prezzari_fonti.dart';
import 'prezzari_ricerca.dart';
import 'prezzari_xpwe.dart';

/// Contabilità → Prezzari: prezzari regionali ed elenchi prezzi, albero delle categorie, ricerca delle voci, confronto fra edizioni, verifica e
/// aggiornamento di un XPWE, analisi dei nuovi prezzi.
class PrezzariPagina extends StatefulWidget {
  const PrezzariPagina({super.key, this.scegli = scegliFile, this.scarica = scaricaBytes});

  final ScegliFile scegli;
  final Scarica scarica;

  @override
  State<PrezzariPagina> createState() => _PrezzariPaginaState();
}

class _PrezzariPaginaState extends State<PrezzariPagina> with SingleTickerProviderStateMixin {
  static const _schede = [
    Scheda(Icon(Icons.library_books_outlined), 'Elenco', suggerimento: 'I prezzari importati: importa, aggiorna, esporta per PriMus'),
    Scheda(Icon(Icons.account_tree_outlined), 'Categorie', suggerimento: 'I prezzari per Regione, edizione e categoria, anche quelli superati'),
    Scheda(Icon(Icons.cloud_sync_outlined), 'Aggiornamenti', suggerimento: 'I siti ufficiali delle Regioni: controllo settimanale ed edizioni nuove'),
    Scheda(Icon(Icons.search), 'Cerca voci', suggerimento: 'Cerca per codice o parole e scegli le voci da esportare'),
    Scheda(Icon(Icons.compare_arrows), 'Confronta', suggerimento: 'Due edizioni a confronto: prezzi, voci nuove e tolte'),
    Scheda(Icon(Icons.fact_check_outlined), 'Verifica XPWE', suggerimento: 'I prezzi di un computo contro un prezzario, e un XPWE aggiornato'),
    Scheda(Icon(Icons.functions), 'Nuovi prezzi', suggerimento: 'Analisi dei prezzi che non sono nel prezzario'),
  ];
  late final TabController _controllo;
  late final StatoPrezzari _stato;

  @override
  void initState() {
    super.initState();
    _controllo = TabController(length: _schede.length, vsync: this, animationDuration: Duration.zero);
    _stato = StatoPrezzari(context.read<ApiClient>(), scegli: widget.scegli, scarica: widget.scarica)..carica();
  }

  @override
  void dispose() {
    _controllo.dispose();
    _stato.dispose();
    super.dispose();
  }

  void _cercaIn(String id) {
    _stato.cercaIn = id;
    _stato.avvisa();
    _controllo.animateTo(3);
  }

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: _stato,
        builder: (context, _) => Column(children: [
          BarraSchede(controller: _controllo, schede: _schede, aiuto: false),
          if (_stato.errore != null)
            Padding(
              padding: const EdgeInsets.all(12),
              child: Row(children: [
                Expanded(child: Text('Prezzari non disponibili: ${_stato.errore}', style: TextStyle(color: Theme.of(context).colorScheme.error))),
                TextButton(onPressed: _stato.carica, child: const Text('Riprova')),
              ]),
            )
          else if (_stato.prezzari == null)
            const LinearProgressIndicator(),
          Expanded(
            child: TabBarView(controller: _controllo, physics: const NeverScrollableScrollPhysics(), children: [
              ElencoPrezzari(stato: _stato, apri: _cercaIn),
              AlberoPrezzariPagina(stato: _stato),
              FontiPrezzari(stato: _stato, apri: _cercaIn),
              RicercaVoci(stato: _stato),
              ConfrontoPrezzari(stato: _stato),
              VerificaXpwe(stato: _stato),
              NuoviPrezzi(stato: _stato),
            ]),
          ),
          if (_stato.scelte.isNotEmpty) BarraScelte(stato: _stato),
        ]),
      );
}

/// Le voci scelte, in fondo a tutte le sezioni: si vedono, si tolgono, si esportano.
class BarraScelte extends StatelessWidget {
  const BarraScelte({super.key, required this.stato});

  final StatoPrezzari stato;

  @override
  Widget build(BuildContext context) => Material(
        color: Theme.of(context).colorScheme.secondaryContainer,
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          child: Wrap(spacing: 8, crossAxisAlignment: WrapCrossAlignment.center, children: [
            TextButton.icon(
              key: const ValueKey('voci-scelte'),
              icon: const Icon(Icons.checklist),
              label: Text(stato.scelte.length == 1 ? '1 voce scelta' : '${stato.scelte.length} voci scelte'),
              onPressed: () => showDialog<void>(context: context, builder: (_) => _Scelte(stato: stato)),
            ),
            AzioneModifica(
              child: PopupMenuButton<String>(
                key: const ValueKey('esporta-scelte'),
                onSelected: (f) => esportaVoci(context, stato, stato.scelte.keys.toList(), f),
                itemBuilder: (_) => [for (final f in formatiUscita.entries) PopupMenuItem(value: f.key, child: Text(f.value))],
                child: const Padding(
                  padding: EdgeInsets.all(8),
                  child: Row(mainAxisSize: MainAxisSize.min, children: [Icon(Icons.download_outlined, size: 20), SizedBox(width: 6), Text('Esporta')]),
                ),
              ),
            ),
            TextButton(
              onPressed: () {
                stato.scelte.clear();
                stato.avvisa();
              },
              child: const Text('Svuota'),
            ),
          ]),
        ),
      );
}

class _Scelte extends StatelessWidget {
  const _Scelte({required this.stato});

  final StatoPrezzari stato;

  @override
  Widget build(BuildContext context) => ListenableBuilder(
        listenable: stato,
        builder: (context, _) => FinestraLarga(
          titolo: 'Voci scelte (${stato.scelte.length})',
          larghezza: 700,
          azioni: [
            ScaricaTabella.mappe(titolo: 'Voci scelte', elenco: stato.scelte.values, colonne: colonneVoci),
            TextButton(onPressed: () => Navigator.pop(context), child: const Text('Chiudi')),
          ],
          child: Column(children: [
            for (final v in stato.scelte.values)
              ListTile(
                dense: true,
                contentPadding: EdgeInsets.zero,
                title: Text('${v['codice']} · ${prezzo(v['prezzo'])} €/${v['um'] ?? '–'}'),
                subtitle: Text('${v['descrizione_ridotta'] ?? v['descrizione']}\n${v['prezzario'] ?? ''}', maxLines: 3, overflow: TextOverflow.ellipsis),
                trailing: IconButton(icon: const Icon(Icons.close), tooltip: 'Togli', onPressed: () => stato.scambia(v)),
              ),
          ]),
        ),
      );
}
