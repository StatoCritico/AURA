"""Documenti dell'ente nella cartella dell'archivio della normativa, per il RAG (20/12/2026).

Richiesta dell'utente del 20/12/2026: collegare l'archivio NORMATIVA al RAG. Oltre ai file che AURA
scrive (archivio.py), chi lavora nell'ufficio può mettere nelle cartelle degli argomenti
(NORMATIVA\\NN_Argomento\\..., anche in sottocartelle proprie) documenti suoi: norme tecniche di cui
l'ente ha la licenza, guide, manuali, raccolte come TecnoDB. Ogni giro, dopo l'archivio, AURA li
legge e ne indicizza il testo (stesso indice locale delle fonti, spec_passaggi: parole e, se c'è il
modello, vettori) come fonti di origine `cartella` dell'argomento:

- **non** sono fonti ufficiali: l'assistente non le usa per le «fonti normative ufficiali vigenti»
  (recupero.fonti_ammesse le esclude) ma solo con **«Integra con il RAG»** (contesto.passaggi_archivio),
  etichettate come documenti dell'ente, con il percorso del file;
- si leggono PDF con testo (non le scansioni), DOCX, ODT, TXT, MD, HTML; al più MAX_BYTE per file e
  MAX_PER_GIRO file nuovi o cambiati a giro (gli altri ai giri seguenti);
- un file cambiato (dimensione o data di modifica) si rilegge; un file tolto o spostato toglie la
  fonte (valido_al); i file scritti da AURA (quelli delle schede, INDICE.csv, LEGGIMI.txt, `_storico`,
  `_abrogate`, file nascosti e temporanei) si saltano.

Lo stato di ogni documento è in spec_fonti.dettagli["cartella"] (percorso relativo alla cartella
dell'archivio, dimensione, data di modifica). Nessuna migrazione.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from common.specialistica import modelli as M
from common.specialistica import testo as T

log = logging.getLogger("common.specialistica.cartella")

ESTENSIONI = (".pdf", ".docx", ".odt", ".txt", ".md", ".html", ".htm")
MAX_BYTE = 30 * 1024 * 1024
MAX_PER_GIRO = 200
SALTATE = {"_storico", "_abrogate"}
FILE_DI_AURA = {"INDICE.csv", "LEGGIMI.txt"}
TIPO = "documento_ente"
FONTE = "archivio"


def chiave(percorso_relativo: str) -> str:
    return "cart-" + hashlib.sha256(percorso_relativo.encode("utf-8")).hexdigest()[:32]


async def estrai_testo(contenuto: bytes, estensione: str) -> str:
    """Testo del documento con gli strumenti di AURA (nessun servizio esterno)."""
    from common import versioni

    if estensione in (".docx", ".odt", ".pdf"):
        try:
            return await versioni.testo_documento(contenuto, estensione[1:])
        except versioni.ConfrontoNonDisponibile as e:
            raise ValueError(str(e)) from e
    testo = contenuto.decode("utf-8", errors="replace")
    if estensione in (".html", ".htm"):
        return T.da_html(testo)
    return testo


@dataclass
class EsitoCartella:
    letti: int = 0
    invariati: int = 0
    tolti: int = 0
    senza_testo: int = 0
    rimandati: int = 0
    errori: list[str] = field(default_factory=list)

    def come_dict(self) -> dict:
        return {"letti": self.letti, "invariati": self.invariati, "tolti": self.tolti,
                "senza_testo": self.senza_testo, "rimandati": self.rimandati, "errori": len(self.errori)}  # fmt: skip


def file_documenti(cartella_argomento: Path, di_aura: set[str], radice: Path) -> list[Path]:
    """File dell'utente nella cartella dell'argomento (ricorsivo), esclusi quelli scritti da AURA."""
    uscita: list[Path] = []
    if not cartella_argomento.is_dir():
        return uscita
    pila = [cartella_argomento]
    while pila:
        cartella = pila.pop()
        try:
            voci = sorted(cartella.iterdir(), key=lambda p: p.name.lower())
        except OSError as e:
            log.warning("Cartella %s non leggibile: %s", cartella, e)
            continue
        for p in voci:
            if p.name.startswith((".", "~$")):
                continue  # nascosti, temporanei di Office, file .tmp delle scritture atomiche
            if p.is_dir():
                if p.name not in SALTATE:
                    pila.append(p)
                continue
            rel = p.relative_to(radice).as_posix()
            if p.name in FILE_DI_AURA or rel in di_aura or p.suffix.lower() not in ESTENSIONI:
                continue
            uscita.append(p)
    return uscita


async def aggiorna(db: AsyncSession, ente_id: str, radice: Path, cartelle: dict[str, Path], indicizzatore,
                   fase=None) -> dict:  # fmt: skip
    """Allinea le fonti `cartella` di ogni argomento (id → cartella) ai file dell'utente. Salva documento per documento:
    nessuna transazione resta aperta mentre si legge un file o si aspettano i vettori (indicizza.libera)."""
    fase = fase or (lambda _t: None)
    esito = EsitoCartella()
    # file scritti da AURA per le schede dell'archivio (anche quelli di altre fonti)
    di_aura: set[str] = set()
    for d in (await db.scalars(select(M.SpecFonte.dettagli).where(M.SpecFonte.ente_id == ente_id))).all():
        a = (d or {}).get("archivio") or {}
        if a.get("cartella"):
            di_aura |= {f"{a['cartella']}/{n}" for n in a.get("file") or []}
    da_leggere = 0
    for argomento_id, cartella in cartelle.items():
        esistenti = {f.chiave: f for f in (await db.scalars(select(M.SpecFonte).where(
            M.SpecFonte.argomento_id == argomento_id, M.SpecFonte.origine == M.CARTELLA))).all()}  # fmt: skip
        visti: set[str] = set()
        file = file_documenti(cartella, di_aura, radice)
        for i, p in enumerate(file, 1):
            rel = p.relative_to(radice).as_posix()
            k = chiave(rel)
            visti.add(k)
            try:
                st = p.stat()
            except OSError as e:
                esito.errori.append(f"{rel}: {e}")
                continue
            stato = {"percorso": rel, "byte": st.st_size, "modificato": int(st.st_mtime)}
            f = esistenti.get(k)
            if f is not None and f.valido_al is None and (f.dettagli or {}).get("cartella") == stato:
                esito.invariati += 1
                continue
            if st.st_size > MAX_BYTE:
                esito.errori.append(f"{rel}: più di {MAX_BYTE // 1048576} MB, non letto")
                continue
            if da_leggere >= MAX_PER_GIRO:
                esito.rimandati += 1
                continue
            da_leggere += 1
            fase(f"documenti della cartella: {cartella.name} {i}/{len(file)}")
            await db.commit()
            try:
                testo = await estrai_testo(p.read_bytes(), p.suffix.lower())
            except (OSError, ValueError) as e:
                esito.errori.append(f"{rel}: {e}")
                continue
            passaggi = T.passaggi_testo(testo, prefisso="parte") if testo.strip() else []
            if f is None:
                f = M.SpecFonte(ente_id=ente_id, argomento_id=argomento_id, categoria=M.DOCUMENTO, chiave=k, tipo=TIPO,
                                origine=M.CARTELLA, confermata=True, stato=M.VIGENTE, fonte=FONTE,
                                regione=M.NESSUNA_REGIONE, ambito=M.NAZIONALE, creato_da="giro notturno")  # fmt: skip
                db.add(f)
            f.valido_al = None
            f.estremi = p.stem[:500]
            f.titolo = rel
            f.breve = p.name[:300]
            f.data = datetime.fromtimestamp(st.st_mtime).date().isoformat()
            f.dettagli = {**(f.dettagli or {}), "cartella": stato}
            f.modificato_da = "giro notturno"
            await db.flush()
            if not passaggi:
                esito.senza_testo += 1  # es. PDF scansionato: in elenco, senza passaggi
            await indicizzatore.salva(db, f, passaggi)
            f.impronta_testo = T.impronta(passaggi)
            f.testo_aggiornato_il = M.adesso()
            f.errore = None if passaggi else "nessun testo estratto (scansione senza OCR?)"
            await db.commit()
            esito.letti += 1
        # file tolti, spostati o rinominati
        for k, f in esistenti.items():
            if k not in visti and f.valido_al is None:
                f.valido_al = M.adesso()
                f.modificato_da = "giro notturno"
                esito.tolti += 1
    return {**esito.come_dict(), "errori_dettaglio": esito.errori[:20]}
