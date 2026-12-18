"""Pareri del Servizio supporto giuridico del MIT (contratti pubblici), best effort.

I pareri sono pubblicati su serviziocontrattipubblici con un numero progressivo e un indirizzo
stabile, citato da ANCE e dalle riviste di settore:

    https://www.serviziocontrattipubblici.com/Supportogiuridico/Home/QuestionDetail/<numero>

Non c'è un elenco delle novità leggibile senza browser: il raccoglitore parte dall'ultimo numero
visto (stato `ultimo`; la prima volta il più alto tra i pareri MIT già negli elenchi, o
SPECIALISTICA_MIT_PARERE_INIZIALE) e prova i numeri successivi finché ne mancano MANCANTI di fila
(al più MAX_PROVE per notte). Un parere diventa una novità se il suo testo contiene una parola
chiave dell'argomento. Limiti: se il sito cambia indirizzi o numerazione il raccoglitore non trova
nulla e lo segnala; nell'esame del 10/12/2026 il certificato TLS del sito risultava scaduto
(errore registrato, il giro prosegue).
"""

from __future__ import annotations

import re

from common.specialistica.raccoglitori import Contesto, Novita, RaccoglitoreSaltato, prima_data, scarica
from common.specialistica.testo import da_html

BASE = "https://www.serviziocontrattipubblici.com/Supportogiuridico/Home/QuestionDetail/"
NUMERO = re.compile(r"(?:serviziocontrattipubblici\.[a-z]+/Supportogiuridico/Home/QuestionDetail/)(\d+)", re.I)
MANCANTI = 3
MAX_PROVE = 40
MIN_TESTO = 200


def numero_da_url(url: str) -> int | None:
    m = NUMERO.search(url or "")
    return int(m.group(1)) if m else None


def _titolo(html: str, numero: int) -> str:
    m = re.search(r"<h[12][^>]*>(.*?)</h[12]>", html, re.S | re.I) or re.search(r"<title>(.*?)</title>", html, re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", m.group(1)) if m else ""
    t = " ".join(t.split())
    return t if t and "supporto" not in t.lower()[:20] else f"Parere n. {numero}"


async def raccogli(ctx: Contesto) -> list[Novita]:
    ultimo = ctx.stato.get("ultimo")
    if not ultimo:
        noti = [n for u in ctx.url_noti if (n := numero_da_url(u))]
        iniziale = int(getattr(ctx.impostazioni, "specialistica_mit_parere_iniziale", 0) or 0)
        ultimo = max(noti) if noti else iniziale
    if not ultimo:
        raise RaccoglitoreSaltato("nessun parere MIT di partenza: aggiungine uno a un elenco o imposta "
                                  "SPECIALISTICA_MIT_PARERE_INIZIALE")  # fmt: skip
    novita: list[Novita] = []
    mancanti = 0
    n = int(ultimo)
    for _ in range(MAX_PROVE):
        n += 1
        r = await scarica(ctx, f"{BASE}{n}")
        if r.stato == 404:
            mancanti += 1
        elif r.stato >= 400:
            raise ValueError(f"il sito ha risposto con l'errore HTTP {r.stato} (parere {n})")
        else:
            html = r.testo()
            testo = da_html(html)
            if len(testo) < MIN_TESTO or f"{n}" not in testo + html[:5000]:
                mancanti += 1
            else:
                mancanti = 0
                ultimo = n
                url = f"{BASE}{n}"
                parole = ctx.corrisponde(testo)
                if parole and url not in ctx.url_noti:
                    data = prima_data(testo)
                    novita.append(Novita("mit_pareri", "parere_mit", f"Parere MIT n. {n}"
                                         + (f" del {data[8:10]}/{data[5:7]}/{data[:4]}" if data else ""), url,
                                         _titolo(html, n), data, parole))  # fmt: skip
        if mancanti >= MANCANTI or len(novita) >= ctx.max_novita:
            break
    ctx.stato["ultimo"] = ultimo
    return novita
