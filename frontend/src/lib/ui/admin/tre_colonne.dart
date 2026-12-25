import '../scarica_tabella.dart';
import 'package:flutter/material.dart';

/// AURA: elementi comuni delle pagine a tre colonne (Utenti e Strutture): a sinistra gli
/// utenti da assegnare, al centro l'elenco (gruppi o strutture) con sopra le frecce, a destra
/// l'elemento selezionato con i suoi utenti. In ogni elenco si seleziona un solo record,
/// che appare evidenziato.

/// Una riga di un elenco selezionabile.
class VoceElenco {
  const VoceElenco({
    required this.id,
    required this.titolo,
    this.sottotitolo,
    this.icona,
    this.livello = 0,
    this.disattivata = false,
    this.azioni = const [],
  });

  final String id;
  final String titolo;
  final String? sottotitolo;
  final IconData? icona;
  final int livello; // rientro (albero delle strutture)
  final bool disattivata;
  final List<Widget> azioni; // pulsanti a destra della riga
}

/// Riquadro con titolo e un elenco a selezione singola.
class ElencoSelezionabile extends StatelessWidget {
  const ElencoSelezionabile({
    super.key,
    required this.titolo,
    required this.voci,
    required this.selezionato,
    required this.onSeleziona,
    this.vuoto = 'Nessun elemento',
    this.intestazione,
    this.scarica,
  });

  final String titolo;
  final List<VoceElenco> voci;
  final String? selezionato;
  final ValueChanged<String> onSeleziona;
  final String vuoto;

  /// Contenuto sopra l'elenco (es. le frecce o i dati del gruppo selezionato).
  final Widget? intestazione;

  /// Lo scaricamento con le colonne vere (es. gli utenti); null: nome e dettagli come a video.
  final Widget? scarica;

  @override
  Widget build(BuildContext context) {
    final tema = Theme.of(context);
    final colori = tema.colorScheme;
    return Card(
      margin: const EdgeInsets.all(4),
      clipBehavior: Clip.antiAlias,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Container(
          color: colori.surfaceContainerHighest,
          padding: const EdgeInsets.only(left: 12),
          child: Row(children: [
            Expanded(
              child: Semantics(
                header: true,
                child: Text('$titolo (${voci.length})', style: tema.textTheme.titleSmall),
              ),
            ),
            scarica ??
                ScaricaTabella(
                  titolo: titolo,
                  compatto: true,
                  attivo: voci.isNotEmpty,
                  intestazioni: const ['Nome', 'Dettagli'],
                  righe: () => [for (final v in voci) [v.titolo, v.sottotitolo]],
                ),
          ]),
        ),
        if (intestazione != null) intestazione!,
        Expanded(
          child: voci.isEmpty
              ? Center(
                  child: Padding(
                    padding: const EdgeInsets.all(16),
                    child: Text(vuoto, textAlign: TextAlign.center, style: TextStyle(color: colori.onSurfaceVariant)),
                  ),
                )
              : ListView.builder(
                  itemCount: voci.length,
                  itemBuilder: (context, i) {
                    final v = voci[i];
                    final scelto = v.id == selezionato;
                    return Padding(
                      padding: EdgeInsets.only(left: 16.0 * v.livello),
                      child: ListTile(
                        dense: true,
                        selected: scelto,
                        selectedColor: colori.onPrimaryContainer,
                        selectedTileColor: colori.primaryContainer,
                        leading: v.icona == null ? null : Icon(v.icona, size: 20),
                        title: Text(
                          v.titolo,
                          overflow: TextOverflow.ellipsis,
                          style: v.disattivata ? TextStyle(color: tema.disabledColor) : null,
                        ),
                        subtitle: v.sottotitolo == null
                            ? null
                            : Text(v.sottotitolo!, overflow: TextOverflow.ellipsis, maxLines: 2),
                        trailing: v.azioni.isEmpty ? null : Row(mainAxisSize: MainAxisSize.min, children: v.azioni),
                        onTap: () => onSeleziona(v.id),
                      ),
                    );
                  },
                ),
        ),
      ]),
    );
  }
}

/// Le due frecce sopra l'elenco centrale: verso destra assegna l'utente selezionato a
/// sinistra all'elemento selezionato al centro; verso sinistra lo toglie e lo riporta a sinistra.
class FrecceSpostamento extends StatelessWidget {
  const FrecceSpostamento({
    super.key,
    required this.aggiungi,
    required this.togli,
    required this.aiutoAggiungi,
    required this.aiutoTogli,
  });

  final VoidCallback? aggiungi;
  final VoidCallback? togli;
  final String aiutoAggiungi;
  final String aiutoTogli;

  @override
  Widget build(BuildContext context) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 6),
      child: Row(mainAxisAlignment: MainAxisAlignment.center, children: [
        Tooltip(
          message: aiutoTogli,
          child: IconButton.filledTonal(
            onPressed: togli,
            icon: Icon(Icons.arrow_back, semanticLabel: aiutoTogli),
          ),
        ),
        const SizedBox(width: 16),
        Tooltip(
          message: aiutoAggiungi,
          child: IconButton.filledTonal(
            onPressed: aggiungi,
            icon: Icon(Icons.arrow_forward, semanticLabel: aiutoAggiungi),
          ),
        ),
      ]),
    );
  }
}

/// Tre colonne affiancate; su schermi stretti una sotto l'altra, con altezza fissa.
class TreColonne extends StatelessWidget {
  const TreColonne({super.key, required this.sinistra, required this.centro, required this.destra});

  final Widget sinistra;
  final Widget centro;
  final Widget destra;

  @override
  Widget build(BuildContext context) {
    return LayoutBuilder(builder: (context, vincoli) {
      if (vincoli.maxWidth >= 900) {
        return Row(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          Expanded(child: sinistra),
          Expanded(child: centro),
          Expanded(child: destra),
        ]);
      }
      return ListView(children: [
        for (final c in [sinistra, centro, destra]) SizedBox(height: 380, child: c),
      ]);
    });
  }
}

/// «Scarica» di un elenco di utenti (mai password né codici del secondo fattore).
Widget scaricaUtenti(String titolo, List<Map<String, dynamic>> utenti) => ScaricaTabella.mappe(
      titolo: titolo,
      compatto: true,
      persone: true,
      elenco: utenti,
      colonne: {
        'Nome': 'nome_completo',
        'Utente': 'username',
        'E-mail': 'email',
        'Ufficio': 'ufficio',
        'Accesso': (u) => switch (u['origine']) { 'LOCALE' => 'utente dell\'app', 'OIDC' => 'Keycloak', _ => 'Active Directory' },
        'Attivo': (u) => u['attivo'] != false,
      },
    );

/// Nome da mostrare per un utente: nome e cognome (o nome utente) e, sotto, nome utente ed email.
VoceElenco voceUtente(Map<String, dynamic> u, {List<Widget> azioni = const []}) {
  final nome = (u['nome_completo'] as String?)?.trim();
  final email = (u['email'] as String?)?.trim();
  final origine = switch (u['origine']) {
    'LOCALE' => 'utente dell\'app',
    'OIDC' => 'Keycloak',
    _ => 'Active Directory',
  };
  return VoceElenco(
    id: u['id'] as String,
    titolo: (nome == null || nome.isEmpty) ? u['username'] as String : nome,
    sottotitolo: [
      u['username'],
      if (email != null && email.isNotEmpty) email,
      origine,
      if (u['attivo'] == false) 'disattivato',
    ].join(' · '),
    icona: u['origine'] == 'LOCALE' ? Icons.person : Icons.badge_outlined,
    disattivata: u['attivo'] == false,
    azioni: azioni,
  );
}
