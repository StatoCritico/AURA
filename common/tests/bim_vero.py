"""Il servizio `bim` vero (cartella bim/, Node) per le prove che devono scrivere e convertire un IFC davvero. Serve `npm ci` in bim/;
senza, `disponibile` è falso e le prove si saltano dicendolo."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path

from common.bim.cliente import ClienteBim

CARTELLA = Path(__file__).resolve().parents[2] / "bim"
CHIAVE = "chiave-di-prova"
disponibile = bool(shutil.which("node")) and (CARTELLA / "node_modules" / "web-ifc").exists()
PERCHE = "manca il servizio bim: node e `npm ci` in bim/"


class ServizioVero:
    def __enter__(self) -> ServizioVero:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.porta = s.getsockname()[1]
        self.p = subprocess.Popen(["node", "src/server/index.js"], cwd=CARTELLA, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env={"PATH": os.environ["PATH"], "BIM_API_KEY": CHIAVE, "BIM_PORTA": str(self.porta)})  # fmt: skip
        for _ in range(100):
            try:
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{self.porta}/healthz", timeout=2).close()
                return self
            except OSError:
                time.sleep(0.2)
        self.__exit__()
        raise RuntimeError("il servizio bim non parte")

    def __exit__(self, *_) -> None:
        self.p.kill()
        self.p.wait()

    def cliente(self) -> ClienteBim:
        return ClienteBim(f"http://127.0.0.1:{self.porta}", CHIAVE)
