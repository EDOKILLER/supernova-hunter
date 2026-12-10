#!/usr/bin/env python3
# Supernove 1.5 - salva com'è la pagina "Bright Supernovae 2013" per correggere la lettura.
# Uso (nella cartella nas):  python3 salva_pagina_storiche.py      © 2026 Edoardo Battistel
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import motore_sn as S

dati = S.scarica(S.URL_STORICHE[0].format(anno=2013), 120, tentativi=1)
p = Path(__file__).with_name("pagina_storiche_2013.html")
p.write_bytes(dati)
testo = dati.decode("utf-8", "replace")
i = testo.find("ESO 440")
print(f"Salvati {len(dati)} byte in {p}")
print("Intorno a 'ESO 440':\n" + (testo[max(0, i - 600):i + 400] if i >= 0 else "(non trovato)"))
