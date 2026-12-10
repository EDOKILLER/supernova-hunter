#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Supernove 1.0 - controllo: che cosa vede Pan-STARRS nel punto di SN 2012aw
e che cosa sono i 2 candidati ZTF attorno a SN 2023ixf.
Uso (nella cartella nas):  python3 controllo_sn2012aw.py
Scrive controllo_risultato.txt.      © 2026 Edoardo Battistel
"""
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import motore_sn as S

out = []
def p(s=""):
    print(s); out.append(s)

SN_RA, SN_DEC = 160.97400, 11.67164
righe = S.rilevazioni_ps1(SN_RA, SN_DEC, 60)
p(f"Rilevazioni PS1 nel cono di 60\": {len(righe)}")
vicine = [r for r in righe if S.distanza_arcsec(S.num(r['ra']), S.num(r['dec']), SN_RA, SN_DEC) < 3]
p(f"Rilevazioni entro 3\" da SN 2012aw: {len(vicine)}")
per_oggetto = {}
for r in vicine:
    per_oggetto.setdefault(r["objID"], []).append(r)
for oid, rr in per_oggetto.items():
    rr.sort(key=lambda r: S.num(r["obsTime"]))
    p(f"\nobjID {oid}: {len(rr)} rilevazioni")
    p("  MJD          data        filtro   mag     S/N    qf")
    for r in rr:
        f, e, t = S.num(r["psfFlux"]), S.num(r["psfFluxErr"]), S.num(r["obsTime"])
        m = -2.5 * math.log10(f / 3631) if f > 0 else float("nan")
        sn = f / e if e > 0 else float("nan")
        p(f"  {t:11.4f}  {S.mjd_data(t, False)}  {S.FILTRI_PS1.get(int(S.num(r['filterID'], 0)), '?'):>3}   "
          f"{m:6.2f}  {sn:7.1f}  {S.num(r['psfQfPerfect'], -1):.2f}")
notti = {}
for r in righe:
    b = S.FILTRI_PS1.get(int(S.num(r["filterID"], 0)), "?")
    notti.setdefault(b, set()).add(math.floor(S.num(r["obsTime"])))
p("\nNotti osservate nel cono, per filtro:")
for b, n in sorted(notti.items()):
    n = sorted(n)
    p(f"  {b}: {len(n)} notti, " + ", ".join(S.mjd_data(x, False) for x in n))

# --- ZTF attorno a SN 2023ixf ---
X_RA, X_DEC = 210.91067, 54.31165
m101 = {"pgc": "50063", "nome": "M101", "ra": 210.8023, "dec": 54.3490, "v": 241.0, "mod": 29.1, "raggio": 864.0}
z = S.curve_ztf(X_RA, X_DEC, 15)
c = S.cerca_ztf(m101, z)
p(f"\nZTF: {len(z)} punti; candidati {len(c)}")
for x in c:
    p(f"  oid {x['id_fonte']}  a {S.distanza_arcsec(x['ra'], x['dec'], X_RA, X_DEC):.1f}\" da SN 2023ixf · "
      f"{S.mjd_data(x['prima_ril'], False)} -> {S.mjd_data(x['ultima_ril'], False)} · picco {x['picco_filtro']}={x['picco_mag']:.2f} · "
      f"base {x['base_mag']:.2f} · {x['notti']} notti")
oids = {}
for r in z:
    oids.setdefault(r["oid"], []).append(r)
p("\nOggetti ZTF entro 15\" (distanza, filtro, punti, mag mediana, mag minima e data):")
for oid, rr in oids.items():
    ms = sorted(S.num(r["mag"]) for r in rr)
    br = min(rr, key=lambda r: S.num(r["mag"]))
    p(f"  {oid}  {S.distanza_arcsec(S.num(rr[0]['ra']), S.num(rr[0]['dec']), X_RA, X_DEC):5.1f}\"  {rr[0]['filtercode']}  "
      f"{len(rr):5d}  {ms[len(ms)//2]:6.2f}  {ms[0]:6.2f} ({S.mjd_data(S.num(br['mjd']), False)})")
Path(__file__).with_name("controllo_risultato.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
print("\nSalvato in controllo_risultato.txt")
