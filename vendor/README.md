# Componenti di terzi inclusi nel repository

| Cartella | Progetto | Versione | Licenza | Uso in AURA |
|---|---|---|---|---|
| `visura-api/` | [zornade/visura-api](https://github.com/zornade/visura-api) | commit `945ef3ae7086ecb1db17ec0b45a95e15f8cfbec6` (17/11/2026) | AGPL-3.0-only (`visura-api/LICENSE`, `visura-api/NOTICE`) | servizio `visura` del compose (profilo `visure`), chiamato da `common/visure.py` |

Regole:

- il codice è copiato **senza modifiche** (`git archive` del commit indicato); `LICENSE`, `NOTICE` e le intestazioni
  dei file vanno conservati (AGPL §4–5 e NOTICE di zornade);
- AGPL §13: finché il servizio gira non modificato non c'è obbligo aggiuntivo; se lo si modifica, il sorgente
  completo della versione modificata va offerto a chi lo usa in rete (AURA è a sua volta AGPL e pubblica il sorgente);
- aggiornamento: sostituire la cartella con `git archive <commit>` del nuovo commit upstream (o, da un clone completo
  non *shallow*, `git subtree pull --prefix vendor/visura-api https://github.com/zornade/visura-api main --squash`),
  aggiornare il commit in questa tabella e rieseguire `common/tests/test_visure.py`;
- le credenziali SISTER/SPID non stanno mai qui: `deploy/visura/visura.env` (escluso da git) o Secret Kubernetes.
