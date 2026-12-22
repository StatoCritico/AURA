"""Contesto dell'assistente specialistico per una domanda: passaggi delle fonti ufficiali
dell'argomento (sempre, se c'è un argomento), del RAG esterno (se `fonti.rag`) e del web (se
`fonti.internet`), entro un budget di caratteri ripartito (ASSISTENTE_CARATTERI_PASSAGGI):

    solo fonti ufficiali              tutto il budget
    con RAG o web                     SPECIALISTICA_QUOTA_UFFICIALI (0,6) alle fonti ufficiali,
                                      il resto a RAG e web (metà ciascuno se ci sono entrambi)

La quota non usata da una parte passa alle altre. Ogni passaggio entra tra i delimitatori <<< e >>>
con un'etichetta ([N1] norma, [D1] documento, [R1] RAG, [W1] web) e gli estremi da citare; le fonti
usate tornano all'app (`fonti_usate`: tipo, estremi, titolo, riferimento, url).

Normativa regionale (11/12/2026): con una `regione` le fonti ufficiali sono quelle nazionali e UE
dell'argomento più quelle della regione (marcate «norma regionale – <regione>» nell'intestazione);
i bandi entrano solo se aperti per gli enti pubblici e non scaduti (con la scadenza). Se la regione
non ha elenchi per l'argomento lo dicono `avvisi` e il prompt; la ricerca web mette in testa i
domini dei siti ufficiali della regione.

Server MCP (18/12/2026): i passaggi delle fonti ufficiali arrivano dal server MCP dell'assistente
specialistico (`cerca_fonti`, e `bandi_aperti` se la domanda parla di bandi), configurato in Archivi →
Server MCP; se è disattivato o non risponde, dal recupero interno con un avviso (common/specialistica/
sorgente.py). Budget, etichette e `fonti_usate` non cambiano.

RAG degli archivi (19/12/2026, progettazione/aura_rag_mcp.md): con `fonti.rag` ai documenti della
sessione si aggiungono i passaggi degli archivi permanenti dell'ente, dai server MCP del RAG di Archivi →
Server MCP (codice «rag» o «rag-…», common/rag_archivi/sorgente.py, `passaggi_rag_topic`). Stessa quota
e stessa etichetta [R], prima i documenti della sessione; un RAG che non risponde dà un avviso.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from datetime import date

from common.llm import neutralizza_delimitatori
from common.specialistica import modelli as M
from common.specialistica import recupero
from common.specialistica import regioni as RG
from common.specialistica import sottoargomenti as SA
from common.specialistica import ricerca_web as W
from common.specialistica import sorgente as S
from common.rag_archivi import sorgente as RA

log = logging.getLogger("common.specialistica")

MIN_RESTO = 300  # sotto questi caratteri non si aggiunge un altro passaggio


@dataclass
class Fonti:
    ufficiali: bool = True
    rag: bool = False
    internet: bool = False


@dataclass
class Contesto:
    argomento: M.SpecArgomento
    blocchi: list[str] = field(default_factory=list)
    fonti_usate: list[dict] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)  # es. ricerca web non riuscita (si dice nella risposta)
    domanda_web: str | None = None
    regione: str | None = None  # codice della regione scelta
    regione_nome: str | None = None
    regione_con_elenchi: bool = True  # la regione ha l'elenco (o fonti regionali) dell'argomento
    sottoargomento: dict | None = None  # {codice, nome}; None = tutto l'argomento
    via: str = "locale"  # da dove vengono le fonti ufficiali: "mcp" (server MCP) o "locale" (recupero interno)

    def nota_argomento(self) -> str:
        """Nome dell'argomento per il prompt, con il sottoargomento scelto."""
        nome = self.argomento.nome.lower()
        return f"{nome}, in particolare {self.sottoargomento['nome']}" if self.sottoargomento else nome

    def nota_regione(self) -> str:
        """Frase per il prompt dell'esperto sulla regione in cui si opera."""
        if not self.regione:
            return "Non è indicata una regione: usa solo le fonti nazionali ed europee."
        testo = (f"L'ente opera nella regione {self.regione_nome}: oltre alle norme nazionali ed europee valgono le "
                 f"norme della regione {self.regione_nome}. Quando citi una norma regionale dillo esplicitamente.")  # fmt: skip
        if not self.regione_con_elenchi:
            testo += (f" Per questo argomento non sono ancora disponibili le fonti della regione {self.regione_nome}: "
                      "dichiaralo all'inizio della risposta e rispondi solo con le fonti nazionali ed europee (più gli "
                      "eventuali risultati web), segnalando che la normativa regionale va verificata.")  # fmt: skip
        return testo

    @property
    def testo(self) -> str:
        return "\n\n".join(self.blocchi)

    def aggiungi_fonte(self, voce: dict) -> None:
        chiave = (voce["tipo"], voce.get("estremi"), voce.get("riferimento"), voce.get("url"))
        if not any((f["tipo"], f.get("estremi"), f.get("riferimento"), f.get("url")) == chiave for f in self.fonti_usate):
            self.fonti_usate.append(voce)


def quote(budget: int, fonti: Fonti, quota_ufficiali: float) -> dict[str, int]:
    altri = [k for k, v in (("rag", fonti.rag), ("web", fonti.internet)) if v]
    if not altri:
        return {"ufficiali": budget, "rag": 0, "web": 0}
    uff = int(budget * max(0.2, min(0.9, quota_ufficiali)))
    resto = budget - uff
    return {"ufficiali": uff, "rag": resto // len(altri) if fonti.rag else 0, "web": resto // len(altri) if fonti.internet else 0}


def _blocco(etichetta: str, intestazione: str, testo: str) -> str:
    return (f"<<< [{etichetta}] {neutralizza_delimitatori(intestazione)} >>>\n"
            f"{neutralizza_delimitatori(testo.strip())}\n<<< fine >>>")  # fmt: skip


def _taglia(testo: str, resto: int) -> str:
    return testo if len(testo) <= resto else testo[:resto] + " […]"


def _data(valore) -> date | None:
    if isinstance(valore, date):
        return valore
    try:
        return date.fromisoformat(str(valore)[:10]) if valore else None
    except ValueError:
        return None


def ufficiali(c: Contesto, trovati: list[dict | recupero.Trovato], budget: int) -> int:
    """Passaggi delle fonti ufficiali nel contesto: i dizionari di `cerca_fonti` (server MCP o recupero
    interno, common/specialistica/strumenti.py) o i `recupero.Trovato`."""
    usati, n, d = 0, 0, 0
    for t in trovati:
        p = t.come_dict() if isinstance(t, recupero.Trovato) else t
        resto = budget - usati
        if resto < MIN_RESTO:
            break
        norma = p.get("categoria") == M.NORMA
        if norma:
            n += 1
            etichetta = f"N{n}"
        else:
            d += 1
            etichetta = f"D{d}"
        rif = p.get("riferimento") or ""
        rif = rif if rif != "scheda" else ""
        stato = " (ABROGATA)" if p.get("stato") == M.ABROGATO else ""
        regione = p.get("regione") or None
        if p.get("ambito") == M.REGIONALE:
            stato += f" (norma regionale – {c.regione_nome or regione})" if norma else f" (regionale – {c.regione_nome or regione})"
        scadenza = _data(p.get("scadenza"))
        if p.get("categoria") == M.DOCUMENTO and p.get("tipo") == M.BANDO:
            stato += f" (bando {p.get('stato_bando') or ''}, scadenza {scadenza.strftime('%d/%m/%Y') if scadenza else 'non indicata'})"
        estremi = str(p.get("estremi") or "")
        intestazione = f"{estremi}{', ' + rif if rif else ''}{stato}"
        testo = _taglia(str(p.get("testo") or ""), resto)
        c.blocchi.append(_blocco(etichetta, intestazione, testo))
        usati += len(testo)
        c.aggiungi_fonte({"tipo": "norma" if norma else "documento", "estremi": estremi, "titolo": p.get("titolo"),
                          "riferimento": rif or None, "url": p.get("url"), "ambito": p.get("ambito"),
                          "regione": regione, "scadenza": scadenza.isoformat() if scadenza else None})  # fmt: skip
    return usati


def scheda_bando(b: dict) -> dict:
    """Un bando di `bandi_aperti` come passaggio di `cerca_fonti` (la sua scheda)."""
    parti = [b.get("titolo") or b.get("estremi") or ""]
    if b.get("programma"):
        parti.append(f"Programma: {b['programma']}.")
    if b.get("dotazione"):
        parti.append(f"Dotazione: {b['dotazione']}.")
    if b.get("apertura"):
        parti.append(f"Apertura: {b['apertura']}.")
    if b.get("destinatari"):
        parti.append(f"Destinatari: {', '.join(b['destinatari'])}.")
    return {**b, "categoria": M.DOCUMENTO, "tipo": M.BANDO, "riferimento": "scheda", "testo": " ".join(p for p in parti if p)}


def rag(c: Contesto, passaggi: list[dict], budget: int) -> int:
    usati = 0
    for i, p in enumerate(passaggi, 1):
        resto = budget - usati
        if resto < MIN_RESTO:
            break
        parte = int(p.get("parent_index", 0)) + 1
        testo = _taglia(str(p.get("content") or ""), resto)
        nome = str(p.get("file_name") or "documento")
        if p.get("origine") == RA.ORIGINE:  # archivio permanente dell'ente (server MCP del RAG)
            dove = f"archivio «{p['archivio']}» del RAG dell'ente" if p.get("archivio") else "archivio del RAG dell'ente"
        else:
            dove = "RAG dell'ente"
        c.blocchi.append(_blocco(f"R{i}", f"{nome}, parte {parte} ({dove})", testo))
        usati += len(testo)
        c.aggiungi_fonte({"tipo": "rag", "estremi": nome, "titolo": None, "riferimento": f"parte {parte}",
                          "url": p.get("url"), "ambito": p.get("archivio"), "regione": None, "scadenza": None})  # fmt: skip
    return usati


def web(c: Contesto, risultati: list[W.Risultato], budget: int) -> int:
    usati = 0
    for i, r in enumerate(risultati, 1):
        resto = budget - usati
        if resto < MIN_RESTO:
            break
        testo = _taglia(r.estratto or r.titolo, resto)
        c.blocchi.append(_blocco(f"W{i}", f"{r.titolo} — {r.url} (risultato web, non fonte ufficiale)", testo))
        usati += len(testo)
        c.aggiungi_fonte({"tipo": "web", "estremi": r.titolo, "titolo": r.titolo, "riferimento": None, "url": r.url,
                          "ambito": None, "regione": None, "scadenza": None})  # fmt: skip
    return usati


async def costruisci(db, *, ente_id: str, argomento: str, domanda: str, fonti: Fonti, budget: int, settings,
                     embedding=None, passaggi_rag: list[dict] | None = None, http=None, utente: str | None = None,
                     etichette: list[str] | None = None, regione: str | None = None,
                     oggi: date | None = None, http_mcp=None, sottoargomento: str | None = None) -> Contesto | None:  # fmt: skip
    """Il contesto per la domanda; None se l'argomento non c'è (o è disattivato). `regione`: codice
    della regione in cui si opera (None: solo fonti nazionali e UE)."""
    a = await recupero.argomento(db, ente_id, argomento)
    if a is None:
        return None
    c = Contesto(a)
    if sotto := SA.trova(a, sottoargomento):
        c.sottoargomento = {"codice": sotto["codice"], "nome": sotto["nome"]}
    codice_sotto = c.sottoargomento["codice"] if c.sottoargomento else None
    if regione:
        c.regione, c.regione_nome = regione, await RG.nome(db, ente_id, regione)
        c.regione_con_elenchi = await RG.ha_elenchi(db, a.id, regione)
        if not c.regione_con_elenchi:
            c.avvisi.append(f"Per l'argomento {a.nome} non ci sono ancora le fonti della regione {c.regione_nome}: "
                            "la risposta usa solo le fonti nazionali ed europee.")  # fmt: skip
    q = quote(budget, fonti, getattr(settings, "specialistica_quota_ufficiali", 0.6))
    # web prima (la sua quota non usata passa alle fonti ufficiali)
    risultati_web: list[W.Risultato] = []
    if fonti.internet:
        imp = await M.impostazioni(db, ente_id)
        conf = W.configurazione(imp, settings)
        if regione:  # i siti ufficiali della regione in testa ai domini preferiti
            extra = [d for d in await RG.domini(db, ente_id, regione) if d not in conf.domini]
            conf = replace(conf, domini=extra + list(conf.domini))
        if not conf.disponibile:
            c.avvisi.append("La ricerca su internet non è configurata (Archivi → Ricerca web).")
        elif http is not None:
            try:
                esito = await W.cerca(http, conf, domanda, ente_id=ente_id, utente=utente)
                risultati_web, c.domanda_web = esito.risultati, esito.domanda_inviata
            except W.RicercaWebErrore as e:
                c.avvisi.append(f"Ricerca su internet non eseguita: {e}")
    # fonti ufficiali: dal server MCP dell'assistente specialistico o, se non risponde, dal recupero interno
    r = await S.recupera(db, ente_id=ente_id, argomento=argomento, domanda=domanda, regione=regione,
                         quanti=getattr(settings, "specialistica_passaggi", 10), settings=settings, embedding=embedding,
                         etichette=etichette, oggi=oggi, http=http_mcp, sottoargomento=codice_sotto)  # fmt: skip
    c.avvisi += r.avvisi
    c.via = r.via
    trovati = list(r.passaggi)
    gia = {(p.get("estremi"), p.get("url")) for p in trovati}
    trovati += [scheda_bando(b) for b in r.bandi if (b.get("estremi"), b.get("url")) not in gia]
    usati_rag = 0
    blocchi_rag: list[str] = []
    if fonti.rag:
        # documenti dell'ente nella cartella NORMATIVA dell'argomento (cartella.py), dopo quelli della conversazione,
        # poi gli archivi dell'ente dai server MCP del RAG (common/rag_archivi)
        passaggi_rag = list(passaggi_rag or []) + await passaggi_archivio(
            db, ente_id, argomento, domanda, quanti=getattr(settings, "specialistica_passaggi_archivio", 6),
            embedding=embedding)  # fmt: skip
        passaggi_rag += await passaggi_rag_topic(db, ente_id=ente_id, domanda=domanda, settings=settings, utente=utente,
                                                 avvisi=c.avvisi)  # fmt: skip
    if fonti.rag and passaggi_rag:
        tmp = Contesto(a, regione=c.regione, regione_nome=c.regione_nome)
        usati_rag = rag(tmp, passaggi_rag, q["rag"])
        blocchi_rag, fonti_rag = tmp.blocchi, tmp.fonti_usate
    else:
        fonti_rag = []
    tmp_web = Contesto(a, regione=c.regione, regione_nome=c.regione_nome)
    usati_web = web(tmp_web, risultati_web, q["web"]) if risultati_web else 0
    avanzo = (q["rag"] - usati_rag) + (q["web"] - usati_web)
    ufficiali(c, trovati, q["ufficiali"] + max(0, avanzo))
    c.blocchi += blocchi_rag + tmp_web.blocchi
    for f in fonti_rag + tmp_web.fonti_usate:
        c.aggiungi_fonte(f)
    return c


async def passaggi_archivio(db, ente_id: str, argomento: str, domanda: str, *, quanti: int = 6,
                            embedding=None) -> list[dict]:  # fmt: skip
    """Passaggi dei documenti dell'ente nella cartella NORMATIVA dell'argomento (origine `cartella`), nel
    formato dei passaggi del RAG (content, file_name, parent_index) per `rag()`."""
    if quanti <= 0:
        return []
    try:
        trovati = await recupero.cerca(db, ente_id, argomento, domanda, quanti=quanti, embedding=embedding,
                                       solo_vigenti=False, cartella=True)  # fmt: skip
    except Exception:  # noqa: BLE001 - senza i documenti dell'ente la risposta resta possibile
        log.warning("Documenti della cartella dell'argomento %s non cercati", argomento, exc_info=True)
        return []
    uscita = []
    for t in trovati:
        percorso = (t.fonte.dettagli or {}).get("cartella", {}).get("percorso") or t.fonte.titolo or t.fonte.estremi
        try:
            parte = max(0, int(str(t.riferimento).split()[-1]) - 1)
        except (ValueError, IndexError):
            parte = 0
        uscita.append({"content": t.testo, "file_name": f"archivio NORMATIVA: {percorso}", "parent_index": parte,
                       "origine": "cartella"})  # fmt: skip
    return uscita


async def passaggi_rag_topic(db, *, ente_id: str, domanda: str, settings, utente: str | None = None, http=None,
                            avvisi: list[str] | None = None) -> list[dict]:  # fmt: skip
    """Passaggi degli archivi dell'ente dai server MCP del RAG (forma dei passaggi della sessione, con
    `origine` «archivio»); gli avvisi dei server che non rispondono vanno in `avvisi`."""
    esito = await RA.cerca(db, ente_id=ente_id, domanda=domanda, quanti=getattr(settings, "rag_mcp_passaggi", 8),
                           settings=settings, utente=utente, http=http or RA._HTTP)  # fmt: skip
    if avvisi is not None:
        avvisi += esito.avvisi
    return [RA.forma_sessione(p) for p in esito.passaggi]
