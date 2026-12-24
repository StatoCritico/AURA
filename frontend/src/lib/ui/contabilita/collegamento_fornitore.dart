import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../comuni.dart';

/// Che cosa chiedere al fornitore del gestionale per attivare il web service: stesso contenuto della richiesta tecnica
/// completa, in breve.
const richiestaFornitore = '''
Oggetto: accesso in sola lettura ai web service del gestionale contabile

Per collegare l'applicazione dell'ufficio tecnico al gestionale contabile chiediamo:

1. WSDL e schemi XSD dei web service attivi, con la versione installata presso di noi e il manuale delle operazioni.
2. Indirizzi dell'ambiente di prova e di quello di produzione (preferibilmente https), porte e indirizzi IP da abilitare.
3. Tipo di accesso (utente e password, WS-Security, certificato, sessione), durata della sessione e un'utenza tecnica di sola lettura.
4. Operazioni di lettura disponibili, con i campi restituiti, per:
   - elenco delle fatture passive per CIG, partita IVA e periodo;
   - file originale della fattura (XML o p7m) e identificativo SdI;
   - stato della fattura: registrazione, liquidazione, mandato con numero, data e importo;
   - pagamenti; ordini; autorizzazioni di spesa o budget (autorizzato, utilizzato, residuo).
5. Se esiste, l'operazione per registrare la liquidazione di una fattura e come si riconosce che è andata a buon fine.
6. Formato di date e importi, codici di stato ed errore, paginazione, limiti di chiamate e di dimensione, orari di fermo.
7. Una richiesta e una risposta di esempio per ogni operazione, con dati inventati.
8. Moduli o licenze necessari, costi e tempi.

Se qualche dato non è disponibile via web service, indicate un'alternativa (esportazione periodica dei file XML in una cartella).
''';

Future<void> mostraRichiestaFornitore(BuildContext context) => showDialog<void>(
      context: context,
      builder: (c) => AlertDialog(
        title: const Text('Che cosa chiedere al fornitore'),
        content: const SizedBox(width: 640, child: SingleChildScrollView(child: SelectableText(richiestaFornitore))),
        actions: [
          TextButton.icon(
            icon: const Icon(Icons.copy_outlined),
            label: const Text('Copia'),
            onPressed: () async {
              await Clipboard.setData(const ClipboardData(text: richiestaFornitore));
              if (c.mounted) mostraMessaggio(c, 'Testo copiato');
            },
          ),
          TextButton(onPressed: () => Navigator.pop(c), child: const Text('Chiudi')),
        ],
      ),
    );
