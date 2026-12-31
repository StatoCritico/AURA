"""Scadenzario unico (31/12/2026, progettazione/aura_scadenzario.md): e-mail del lunedì, dalle 7.

Due interruttori dell'amministratore (AURA-Home → Scadenzario → Impostazioni), spenti finché non li accende:
- **e-mail unica**: una sola e-mail per persona, al posto di quelle di Prev. incendi, Affitti e Trasparenza. Dentro: le scadenze di cui è
  responsabile o sostituto (passate o entro 30 giorni), quelle senza responsabile per i destinatari scelti, e **lo stesso testo** che i tre
  moduli mandavano ai loro destinatari, così passando a questa nessuno perde un avviso. I moduli guardano lo stesso interruttore
  (common/scadenzario/modelli.email_unica): spento, tutto resta com'era;
- **solleciti**: al responsabile della struttura, per le scadenze di peso alto già passate e non rinviate.

Ognuno legge solo le scadenze che può vedere; il testo di un modulo va ai destinatari che l'amministratore ha scelto per quel modulo.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import func, select

from common import collegamenti, posta
from common import destinatari_email as DE
from common.models import Ente, NotificaEmail, Struttura, User
from common.scadenzario import raccolta as R
from common.scadenzario import vista as V
from common.scadenzario.modelli import Impostazioni

log = logging.getLogger("atti_worker.scadenzario")
ORIGINE, ORIGINE_SOLLECITI = "scadenzario", "scadenzario_solleciti"
TIPO = "scadenze_da_assegnare"
GIORNI = 30
MASSIMO = 60  # righe per gruppo: le altre in AURA


def _riga(r: dict[str, Any], indirizzo: str | None, *, di_chi: bool = False) -> str:
    g = r["giorni"]
    quando = f"PASSATA da {-g} giorni" if g < -1 else "PASSATA da ieri" if g == -1 else "oggi" if g == 0 else f"tra {g} giorni"
    parti = [r["titolo"], r["oggetto"], r["dettaglio"], f"responsabile {r['responsabile']}" if di_chi and r["responsabile"] else ""]
    testo = f"- {r['data']:%d/%m/%Y} ({quando}): {' – '.join(x for x in parti if x)}"
    if r["rinvio"] and r["rinvio"]["attivo"]:
        testo += f" [rinviata al {r['rinvio']['al']:%d/%m/%Y}: {r['rinvio']['motivo']}]"
    return testo + (f"\n  {indirizzo.rstrip('/')}{r['percorso']}" if indirizzo and r["percorso"] else "")


def _gruppo(titolo: str, righe: list[dict[str, Any]], indirizzo: str | None, **altro: Any) -> list[str]:
    if not righe:
        return []
    resto = [f"… e altre {len(righe) - MASSIMO}"] if len(righe) > MASSIMO else []
    return [titolo, "", *(_riga(r, indirizzo, **altro) for r in righe[:MASSIMO]), *resto, ""]


def testo_unico(mie: list[dict[str, Any]], libere: list[dict[str, Any]], sezioni: list[tuple[str, str]], indirizzo: str | None,
                mancanti: list[dict[str, str]]) -> tuple[str, str]:  # fmt: skip
    """[libere]: senza responsabile; [sezioni]: (oggetto, testo) delle e-mail dei moduli."""
    passate = sum(r["giorni"] < 0 for r in mie)
    corpo = _gruppo("LE TUE SCADENZE (responsabile o sostituto)", mie, indirizzo) + _gruppo("SENZA RESPONSABILE", libere, indirizzo)
    for oggetto, testo in sezioni:
        corpo += [oggetto.removeprefix("AURA – ").upper(), "", testo.strip(), ""]
    if mancanti:
        corpo += [f"Non letti questa volta: {', '.join(m['nome'] for m in mancanti)}.", ""]
    corpo.append(f"Scadenzario: {collegamenti.pagina(indirizzo, 'home', 'Scadenzario')}" if indirizzo else "Tutte in AURA: AURA-Home → Scadenzario.")
    if mie:
        oggetto = f"AURA – le tue scadenze: {passate} passate, {len(mie) - passate} entro {GIORNI} giorni"
    else:
        oggetto = "AURA – scadenze della settimana"
    return oggetto, "\n".join(corpo)


def testo_sollecito(righe: list[dict[str, Any]], indirizzo: str | None) -> tuple[str, str]:
    corpo = ["Queste scadenze importanti sono passate e risultano ancora aperte. Riguardano persone della tua struttura:", "",
             *_gruppo("", righe, indirizzo, di_chi=True)[1:],
             "Una scadenza si chiude da sola quando il dato è aggiornato nella sua pagina; se serve altro tempo si rinvia dallo scadenzario, con il motivo."]  # fmt: skip
    return f"AURA – sollecito: {len(righe)} scadenze importanti passate", "\n".join(corpo)


class LavoriScadenzario:
    def __init__(self, sessionmaker, settings, sessionmaker_dati=None, moduli=()):
        self.sessionmaker = sessionmaker
        self.sessionmaker_dati = sessionmaker_dati or sessionmaker
        self.settings = settings
        self.prevenzione, self.affitti, self.trasparenza = moduli or (None, None, None)
        self._ultima: date | None = None

    async def controlla(self, adesso: datetime | None = None) -> int:
        """Il lunedì dalle 7, una volta per ente (anche dopo un riavvio); restituisce le e-mail accodate."""
        adesso = adesso or datetime.now()
        if adesso.weekday() != 0 or adesso.hour < 7 or self._ultima == adesso.date():
            return 0
        inviate = 0
        codice = (getattr(self.settings, "ente_dati", "") or "").strip()
        async with self.sessionmaker() as db:
            enti = [(e, i) for e in (await db.scalars(select(Ente).where(Ente.attivo.is_(True)))).all()
                    if (i := await db.get(Impostazioni, e.id)) is not None and (i.email_unica or i.solleciti)]  # fmt: skip
            for ente, i in enti:
                con_dati = not codice or ente.codice == codice
                unica = i.email_unica and not await self._gia(db, ente.id, ORIGINE, adesso)
                solleciti = i.solleciti and not await self._gia(db, ente.id, ORIGINE_SOLLECITI, adesso)
                if unica or solleciti:
                    inviate += await self._ente(db, ente, adesso, con_dati, unica, solleciti)
            await db.commit()
        self._ultima = adesso.date()
        if inviate:
            log.info("Scadenzario: %d e-mail", inviate)
        return inviate

    async def _gia(self, db, ente_id: str, origine: str, adesso: datetime) -> bool:
        return bool(await db.scalar(select(func.count()).select_from(NotificaEmail).where(
            NotificaEmail.ente_id == ente_id, NotificaEmail.origine == origine,
            NotificaEmail.created_at >= datetime.combine(adesso.date(), time.min))))  # fmt: skip

    async def _dei_moduli(self, db, ente: Ente, adesso: datetime, con_dati: bool) -> dict[str, list[tuple[str, str]]]:
        """{e-mail: [(oggetto, testo)]} di ciò che i tre moduli avrebbero mandato. Se uno non riesce gli altri valgono lo stesso."""
        out: dict[str, list[tuple[str, str]]] = {}
        for m in (self.prevenzione, self.affitti, self.trasparenza):
            if m is None or (m is not self.trasparenza and not con_dati) or not getattr(m, "email", True):
                continue
            altro = {"contratti": con_dati} if m is self.trasparenza else {}
            try:
                messaggi = await m.messaggi(db, ente, adesso, **altro)
            except Exception:
                log.exception("Scadenzario: testo di %s non preparato", type(m).__name__)
                continue
            for emails, oggetto, testo in messaggi:
                for e in {V.norm(e): e for e in emails if e}.values():
                    out.setdefault(V.norm(e), []).append((oggetto, testo))
        return out

    async def _ente(self, db, ente: Ente, adesso: datetime, con_dati: bool, unica: bool, solleciti: bool) -> int:
        indirizzo = await posta.indirizzo_app(db, ente)
        raccolta = await R.raccogli(self.sessionmaker, ente.id, sessioni_dati=self.sessionmaker_dati, entro=GIORNI, con_dati=con_dati)
        contorno = await V.carica(db, ente.id)
        utenti: list[User] = [u for u in contorno.persone.values() if u.attivo and posta.indirizzo_valido(u.email)]
        righe = {u.id: V.componi(raccolta.righe, contorno, await V.chi(db, u), adesso.date()) for u in utenti}
        inviate = 0
        if unica:
            moduli = await self._dei_moduli(db, ente, adesso, con_dati)
            senza = {u.id for u in await DE.destinatari(db, ente.id, TIPO)}
            for u in utenti:
                vicine = [r for r in righe[u.id] if r["giorni"] <= GIORNI]
                mie = [r for r in vicine if r["mia"]]
                libere = [r for r in vicine if not r["responsabile"]] if u.id in senza else []
                sezioni = moduli.pop(V.norm(u.email), [])
                if mie or libere or sezioni:
                    inviate += posta.accoda(db, ente, [u.email], *testo_unico(mie, libere, sezioni, indirizzo, raccolta.mancanti), origine=ORIGINE)
            for email, sezioni in moduli.items():  # indirizzi scritti in un modulo, senza un utente di AURA
                inviate += posta.accoda(db, ente, [email], *testo_unico([], [], sezioni, indirizzo, []), origine=ORIGINE)
        if solleciti:
            strutture = {s.id: s for s in await db.scalars(select(Struttura).where(Struttura.ente_id == ente.id))}
            for capo in utenti:
                passate = [r for r in righe[capo.id] if r["giorni"] < 0 and r["peso"] == "alto" and not (r["rinvio"] and r["rinvio"]["attivo"])
                           and (x := V.capo(contorno.persone.get(r["responsabile_id"]), strutture, utenti)) is not None and x.id == capo.id]  # fmt: skip
                if passate:
                    inviate += posta.accoda(db, ente, [capo.email], *testo_sollecito(passate, indirizzo), origine=ORIGINE_SOLLECITI)
        return inviate
