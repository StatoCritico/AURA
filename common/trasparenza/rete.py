"""Compatibilità: la protezione SSRF delle richieste in uscita è passata in `common/rete.py`
(06/12/2026), usata anche dal Monitor convenzioni e da Archivi → Popola.

Il modulo si sostituisce con `common.rete` in sys.modules: `from common.trasparenza.rete import ...`
e `from common.trasparenza import rete` danno lo stesso oggetto, quindi anche i `mock.patch` sui
suoi attributi (es. `_host_pubblico` nei test) valgono per tutti.
"""

import sys

from common import rete as _rete

sys.modules[__name__] = _rete
