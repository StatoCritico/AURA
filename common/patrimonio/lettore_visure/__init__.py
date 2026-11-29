"""Lettore delle visure catastali in PDF, portato da EuGEnio Visure (fase 11).

Origine: EuGEnio © 2026 Paolo Bianco – Stato Critico – https://eugenio.statocritico.it
(AGPL-3.0, `fase11-visure/visure/`: lettore.py, piani.py, regole.py, regole.toml, testo.py),
copiato senza modifiche salvo il nome del pacchetto in regole.py. Le espressioni regolari
stanno in regole.toml: si adattano lì alle visure vere, senza toccare il codice; quando il
lettore di EuGEnio cambia, si ricopia (vedi progettazione/aura_patrimonio.md).

Uso nel Patrimonio: common/patrimonio/allinea.py (pagina Visure → Allinea dati).
"""
