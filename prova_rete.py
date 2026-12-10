#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Supernove 0.1 - prova di rete
Controlla quali archivi e servizi rispondono dalla rete di casa,
prima di costruire il programma vero (strada 2: supernove dimenticate negli archivi).

Uso:   python3 prova_rete.py
Solo libreria standard di Python: niente da installare.
Scrive anche il risultato in prova_rete_risultato.txt, accanto al programma.

© 2026 Edoardo Battistel
"""
import os
import sys
import time
import json
import urllib.request
import urllib.error

UA = "SupernoveProva/0.1 (programma amatoriale)"
TIMEOUT = 25

# Coordinate di prova: M101 (galassia ospite di SN 2011fe e SN 2023ixf)
RA, DEC = 210.802, 54.349

PROVE = [
    # (nome, a cosa serve, url, metodo, dati POST)
    ("IRSA - curve di luce ZTF",
     "curve di luce d'archivio ZTF (dal 2018)",
     f"https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves?POS=CIRCLE%20{RA}%20{DEC}%200.003&BANDNAME=r&FORMAT=csv",
     "GET", None),
    ("MAST - Pan-STARRS DR2 (oggetti)",
     "catalogo Pan-STARRS e singole rilevazioni 2010-2014",
     f"https://catalogs.mast.stsci.edu/api/v0.1/panstarrs/dr2/mean.csv?ra={RA}&dec={DEC}&radius=0.005&pagesize=5",
     "GET", None),
    ("MAST - TESScut",
     "ritagli delle immagini TESS attorno alle galassie",
     f"https://mast.stsci.edu/tesscut/api/v0.1/sector?ra={RA}&dec={DEC}&radius=0m",
     "GET", None),
    ("NED - ricerca oggetto",
     "elenco e distanze delle galassie",
     "https://ned.ipac.caltech.edu/srs/ObjectLookup",
     "POST", b'json={"name":{"v":"M101"}}'),
    ("SkyView - DSS",
     "lastre fotografiche DSS (anni '50-'90)",
     f"https://skyview.gsfc.nasa.gov/current/cgi/runquery.pl?Position={RA},{DEC}&Survey=DSS2%20Red&Pixels=50&Return=FITS",
     "GET", None),
    ("TNS - sito ufficiale",
     "controllo doppioni e segnalazione",
     "https://www.wis-tns.org/",
     "GET", None),
    ("TNS - sito di prova (sandbox)",
     "collaudo delle segnalazioni",
     "https://sandbox.wis-tns.org/",
     "GET", None),
    ("ALeRCE - API ZTF",
     "classificazioni e curve ZTF gia' elaborate",
     f"https://api.alerce.online/ztf/v1/objects?ra={RA}&dec={DEC}&radius=30&page_size=1",
     "GET", None),
    ("Legacy Survey",
     "immagini profonde DESI 2014-2019",
     f"https://www.legacysurvey.org/viewer/cutout.fits?ra={RA}&dec={DEC}&layer=ls-dr10&pixscale=1&size=20",
     "GET", None),
    ("HyperLEDA (Lione)",
     "catalogo galassie (alternativa a NED)",
     "http://atlas.obs-hp.fr/hyperleda/fG.cgi?n=a000&c=o&o=M101&a=csv",
     "GET", None),
    ("Gaia - archivio ESA",
     "posizioni stelle per scartare le variabili",
     "https://gea.esac.esa.int/tap-server/tap/availability",
     "GET", None),
]


def prova(nome, url, metodo, dati):
    req = urllib.request.Request(url, data=dati, method=metodo,
                                 headers={"User-Agent": UA})
    if dati:
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            corpo = r.read(200000)
            dt = time.time() - t0
            return True, f"OK  (codice {r.status}, {len(corpo)} byte, {dt:.1f} s)"
    except urllib.error.HTTPError as e:
        dt = time.time() - t0
        # Il server risponde, anche se con un errore: la rete arriva.
        return True, f"RISPONDE con errore {e.code} ({dt:.1f} s) - raggiungibile"
    except Exception as e:
        dt = time.time() - t0
        return False, f"NON RAGGIUNGIBILE ({type(e).__name__}: {str(e)[:80]}, {dt:.1f} s)"


def main():
    righe = []
    def scrivi(s=""):
        print(s)
        righe.append(s)

    scrivi("=" * 70)
    scrivi("  SUPERNOVE 0.1 - prova di rete      © 2026 Edoardo Battistel")
    scrivi("  " + time.strftime("%d/%m/%Y %H:%M"))
    scrivi("=" * 70)
    if "--prova" in sys.argv:
        scrivi("Modalita' prova senza rete: elenco dei servizi da controllare.")
        for nome, scopo, url, *_ in PROVE:
            scrivi(f"- {nome}: {scopo}")
        return
    ok_tot = 0
    for nome, scopo, url, metodo, dati in PROVE:
        print(f"... {nome}", end="\r", flush=True)
        ok, msg = prova(nome, url, metodo, dati)
        ok_tot += ok
        segno = "[SI]" if ok else "[NO]"
        scrivi(f"{segno} {nome:<34} {msg}")
        scrivi(f"      serve per: {scopo}")
    scrivi("-" * 70)
    scrivi(f"Raggiungibili: {ok_tot} su {len(PROVE)}")
    scrivi("Copia questo risultato nella chat Supernove.")

    try:
        dove = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "prova_rete_risultato.txt")
        with open(dove, "w", encoding="utf-8") as f:
            f.write("\n".join(righe) + "\n")
        print(f"\nSalvato anche in: {dove}")
    except OSError:
        pass


if __name__ == "__main__":
    main()
