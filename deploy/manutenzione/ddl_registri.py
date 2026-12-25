"""Stampa le CREATE TABLE MySQL dei registri della manutenzione dai modelli ORM (common/manutenzione), nello stile delle
altre migrazioni: base da rivedere per la migrazione, mai eseguita da sola.

    python deploy/manutenzione/ddl_registri.py mt_autorizzazioni [altre tabelle]
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from sqlalchemy import Boolean  # noqa: E402
from sqlalchemy.dialects import mysql  # noqa: E402

from common.manutenzione.registri import REGISTRI  # noqa: E402

SISTEMA = {
    "uuid": "CHAR(36) NOT NULL DEFAULT (UUID())", "valido_dal": "DATE NOT NULL DEFAULT (CURRENT_DATE)",
    "valido_al": "DATE NULL COMMENT 'Vuoto se ancora valido. Non si cancella mai una riga'",
    "origine": "VARCHAR(30) NOT NULL DEFAULT 'manuale'", "creato_il": "DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP",
    "creato_da": "VARCHAR(60) NULL", "modificato_il": "DATETIME NULL ON UPDATE CURRENT_TIMESTAMP",
    "modificato_da": "VARCHAR(60) NULL", "note": "TEXT NULL",
}  # fmt: skip


def ddl(nome: str) -> str:
    t = REGISTRI[nome]
    righe, chiavi = [], ["PRIMARY KEY (id)"]
    colonne = list(t.modello.__table__.columns)
    colonne.sort(key=lambda c: (c.name in SISTEMA, c.name != "id"))
    for c in colonne:
        if c.name in SISTEMA:
            righe.append(f"{c.name} {SISTEMA[c.name]}")
            continue
        tipo = "TINYINT(1)" if isinstance(c.type, Boolean) else c.type.compile(dialect=mysql.dialect())
        if c.name == "id":
            righe.append("id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT")
            continue
        r = f"{c.name} {tipo} {'NULL' if c.nullable else 'NOT NULL'}"
        if c.default is not None and c.default.is_scalar:
            v = c.default.arg
            r += f" DEFAULT {int(v) if isinstance(v, bool) else repr(v)}"
        aiuto = (c.info or {}).get("aiuto") or (c.info or {}).get("etichetta")
        if aiuto:
            r += " COMMENT '" + str(aiuto).replace("'", "''")[:250] + "'"
        righe.append(r)
        for f in c.foreign_keys:
            chiavi.append(f"KEY ix_{nome}_{c.name} ({c.name})")
            chiavi.append(f"CONSTRAINT fk_{nome}_{c.name} FOREIGN KEY ({c.name}) REFERENCES {f.target_fullname.replace('.', ' (')})")
    for v in t.modello.__table__.constraints:
        if v.__class__.__name__ == "UniqueConstraint":
            chiavi.append(f"UNIQUE KEY {v.name} ({', '.join(c.name for c in v.columns)})")
    if t.scadenza:
        chiavi.append(f"KEY ix_{nome}_{t.scadenza} ({t.scadenza})")
    return (f"CREATE TABLE IF NOT EXISTS {nome} (\n  " + ",\n  ".join(righe + chiavi)
            + f"\n) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='{t.titolo} [AURA manutenzione]';")  # fmt: skip


if __name__ == "__main__":
    for n in sys.argv[1:] or REGISTRI:
        print(ddl(n) + "\n")
