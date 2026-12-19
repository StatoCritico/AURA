# Pubblicare il sito di AURA (aura.statocritico.it)

Il sito è una cartella di file statici (`sito/`): HTML, CSS, poco JavaScript, nessuna risorsa
esterna. È pubblicato con **Cloudflare Pages** collegato al repository `StatoCritico/AURA`, ramo `v1`,
come Pseudomania. Dopo la configurazione iniziale ogni `git push` sul ramo `v1` ripubblica il sito.

## 1. Una tantum (passi umani)

Da fare una sola volta, nel pannello Cloudflare dell'account che gestisce `statocritico.it`.

1. **Progetto Pages.** *Workers & Pages → Create → Pages → Connect to Git*, autorizzare l'app
   Cloudflare sull'organizzazione GitHub `StatoCritico` (se non è già autorizzata) e scegliere il
   repository `AURA`. Impostazioni:

   | Campo | Valore |
   |---|---|
   | Project name | `aura` |
   | Production branch | `v1` |
   | Framework preset | None |
   | Build command | `sh sito/_build/pubblica.sh` |
   | Build output directory | `dist` |
   | Root directory | *(vuota: radice del repository)* |

   Facoltativo: in *Settings → Builds & deployments* limitare le build ai percorsi `sito/**`
   (*Build watch paths*), così le modifiche al solo codice di AURA non ripubblicano il sito.
2. **Dominio.** Nel progetto: *Custom domains → Set up a custom domain* → `aura.statocritico.it`.
   Cloudflare crea da solo il record CNAME e il certificato.
3. **Alias di posta per i contatti.** *statocritico.it → Email → Email Routing → Routing rules →
   Create address* (indirizzo personalizzato): `aura@statocritico.it` → *Send to an email* → la casella
   del titolare (già verificata come destinazione). Se Email Routing non è attivo sul dominio, attivarlo
   prima (aggiunge i record MX e SPF). Controllare che esista anche `privacy@statocritico.it`
   (indirizzo per i diritti sui dati, citato in Contatti e Privacy).
4. **Verifica** dopo la prima pubblicazione: aprire `https://aura.statocritico.it/`,
   `/guida/index.html`, `/contatti.html` e un indirizzo inesistente (deve comparire la pagina 404);
   negli strumenti per sviluppatori (scheda Rete) controllare le intestazioni (CSP) e che non ci siano
   richieste verso altri domini. Inviare un messaggio di prova dal modulo dei contatti.

## 2. A ogni modifica

```bash
python3 sito/_build/genera.py        # rigenera le pagine e controlla link, ancore e immagini
git add sito && git commit -m "Sito: …" && git push
```

Cloudflare **non esegue Python**: le pagine HTML generate vanno incluse nel commit. Il comando di build
(`sito/_build/pubblica.sh`) copia soltanto in `dist/` i file pubblicabili:

```
sito/*.html, sito/cerca.json, sito/_headers     pagine singole, indice di ricerca, intestazioni HTTP
sito/manuale/ sito/per/ sito/guida/             sezioni
sito/assets/                                    stile, script, font, icone, immagini
```

Non vengono pubblicati: `sito/_build/` (generatore, corpi delle pagine, dati, mockup, scene),
i file `.md`.

`genera.py` senza `--bozza` termina con errore se manca un link, un'ancora o un'immagine: usarlo così
prima di ogni pubblicazione. Con `--bozza` (lavoro in corso) le immagini mancanti diventano riquadri
tratteggiati «Immagine da generare», da non pubblicare.

## 3. Intestazioni di sicurezza

Sono nel file `sito/_headers`, letto da Cloudflare Pages. Il sito non usa script né stili in linea, quindi
regge una CSP restrittiva (`default-src 'self'`, nessuna risorsa esterna, `form-action 'none'`: il modulo
dei contatti non invia nulla al sito, apre il programma di posta). Se si aggiunge una risorsa esterna o
uno script in linea la CSP la blocca: è voluto.

## 4. Privacy

Il sito non usa cookie, statistiche o tracciamento e non carica risorse di terzi: non serve il banner dei
cookie. Cloudflare, come ogni hosting, tratta gli indirizzi IP delle richieste: è scritto nella pagina
`privacy.html`. Se in futuro si aggiungono statistiche, aggiornare quella pagina.
