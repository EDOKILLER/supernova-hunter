#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SUPERNOVE 1.5 - motore di ricerca
=================================
© 2026 Edoardo Battistel

Cerca supernove "dimenticate" negli archivi pubblici, attorno alle galassie vicine:
  1. elenco delle galassie da HyperLEDA (velocità, diametro, modulo di distanza);
  2. Pan-STARRS1 DR2 (2010-2014, MAST): tutte le rilevazioni singole nel cono della
     galassia; un candidato è una sorgente vista in almeno 2 notti, in un intervallo
     di al massimo 1200 giorni, e NON vista in altre notti in cui la zona era osservata
     ed era abbastanza luminosa da essere vista;
  3. ZTF DR (dal 2018, IRSA): curve di luce delle sorgenti nel cono; un candidato è
     un unico aumento di luce temporaneo (10-700 giorni) su una curva altrimenti piatta;
  4. controlli: magnitudine assoluta da supernova (-13,5 ... -22,5), stelle della
     Via Lattea scartate con Gaia DR3 (parallasse o moto proprio), posizione nucleare
     segnalata (possibile nucleo attivo);
  5. TNS: già segnalata? (con il bot o con l'utente TNS, se configurati);
  6. scheda in inglese pronta per il modulo di TNS, grafico, pagina risultati.html.

Solo numpy (e matplotlib per i grafici): niente astropy.
"""

import csv
import io
import json
import math
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

NOME_PROGRAMMA = "Supernove"
VERSIONE = "1.5"
COPYRIGHT = "© 2026 Edoardo Battistel"
UA = "Supernove/1.5 (amateur astronomy software)"

FILE_GALASSIE = "galassie.csv"
FILE_FATTE = "galassie_fatte.txt"
FILE_RIASSUNTO = "riassunto_galassie.csv"
FILE_CANDIDATI = "candidati.csv"
FILE_PAGINA = "risultati.html"
FILE_SERVIZIO = "servizio_attivo.json"
FILE_REGISTRO = "registro.txt"

URL_LEDA = "http://atlas.obs-hp.fr/hyperleda/fG.cgi"
URL_PS1 = "https://catalogs.mast.stsci.edu/api/v0.1/panstarrs/dr2/{tab}.csv"
URL_ZTF = "https://irsa.ipac.caltech.edu/cgi-bin/ZTF/nph_light_curves"
URL_GAIA = "https://gea.esac.esa.int/tap-server/tap/sync"
URL_TNS_API = "https://www.wis-tns.org/api/get/search"
URL_TNS_WEB = "https://www.wis-tns.org/search"
URL_LEGACY_JPG = "https://www.legacysurvey.org/viewer/cutout.jpg"

FILTRI_PS1 = {1: "g", 2: "r", 3: "i", 4: "z", 5: "y"}
# Limite tipico di una singola posa Pan-STARRS 3π (5 sigma, AB): serve per decidere se una
# notte "senza rilevazione" è significativa e come limite indicativo per TNS.
LIMITE_PS1 = {"g": 22.0, "r": 21.8, "i": 21.5, "z": 20.9, "y": 19.7}
MAG_MIN_PS1 = 12.0       # più brillante di così Pan-STARRS satura: misura scartata
MJD_UNIX = 40587.0
C_KMS = 299792.458
H0 = 70.0
M_ASS_MIN, M_ASS_MAX = -22.5, -13.5      # magnitudini assolute accettate per una supernova


class ReteAssente(Exception):
    """Internet assente o servizio irraggiungibile: la galassia va riprovata più tardi."""


# =============================================================================
# RETE
# =============================================================================
def errore_di_rete(e):
    if isinstance(e, urllib.error.HTTPError):
        return e.code in (429, 500, 502, 503, 504)
    return isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError, OSError))


def scarica(url, timeout=90, dati=None, intestazioni=None, tentativi=3, pausa=30):
    """Scarica un URL; dopo 'tentativi' errori di rete solleva ReteAssente."""
    testa = {"User-Agent": UA}
    testa.update(intestazioni or {})
    ultimo = None
    for k in range(tentativi):
        req = urllib.request.Request(url, data=dati, headers=testa, method="POST" if dati else "GET")
        if dati:
            req.add_header("Content-Type", "application/x-www-form-urlencoded")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:                       # noqa: BLE001
            if not errore_di_rete(e):
                raise
            ultimo = e
            if k + 1 < tentativi:
                time.sleep(pausa * (k + 1))
    raise ReteAssente(f"{urllib.parse.urlsplit(url).netloc}: {ultimo}")


def leggi_csv(testo, sep=",", colonne=None):
    """Righe come dizionari; con 'colonne' tiene solo quelle (1.4: meno memoria con i coni ZTF enormi)."""
    righe = (r for r in testo.splitlines() if r.strip() and not r.lstrip().startswith("#"))
    lettore = csv.reader(righe, delimiter=sep)
    try:
        campi = [c.strip() for c in next(lettore)]
    except StopIteration:
        return []
    if colonne:
        idx = [(c, campi.index(c)) for c in colonne if c in campi]
        return [{c: r[i].strip() for c, i in idx} for r in lettore if len(r) >= len(campi)]
    return [dict(zip(campi, [v.strip() for v in r])) for r in lettore if r]


def num(x, base=float("nan")):
    try:
        v = float(x)
        return v if math.isfinite(v) else base
    except (TypeError, ValueError):
        return base


# =============================================================================
# GALASSIE (HyperLEDA)
# =============================================================================
CAMPI_LEDA = "pgc,objname,al2000,de2000,logd25,v,modbest"


def interroga_leda(sql, campi=CAMPI_LEDA):
    par = {"n": "meandata", "c": "o", "of": "1,leda,simbad", "nra": "l", "nakd": "1",
           "d": campi, "sql": sql, "ob": "", "a": "csv[|]"}
    dati = scarica(URL_LEDA + "?" + urllib.parse.urlencode(par), 180)
    testo = dati.decode("utf-8", "replace")
    if "<html" in testo[:500].lower():
        raise ValueError("HyperLEDA ha risposto con una pagina HTML (query rifiutata?)")
    return leggi_csv(testo, "|")


def galassia_da_riga(r):
    ra_h, dec = num(r.get("al2000")), num(r.get("de2000"))
    v, logd = num(r.get("v")), num(r.get("logd25"))
    if not (math.isfinite(ra_h) and math.isfinite(dec) and math.isfinite(v)):
        return None
    mod = num(r.get("modbest"))
    if not math.isfinite(mod) or mod < 25:
        mod = 5 * math.log10(max(v, 300) / H0 * 1e6) - 5
    d25 = 10 ** logd / 10 if math.isfinite(logd) else 1.0        # arcmin
    return {"pgc": str(r.get("pgc", "")).strip(), "nome": (r.get("objname") or "").strip(),
            "ra": ra_h * 15.0, "dec": dec, "v": v, "mod": round(mod, 2),
            "raggio": round(d25 * 30.0, 1)}                         # raggio in arcsec


def elenco_galassie(cartella, cfg, log=print):
    """Legge galassie.csv; se manca lo costruisce da HyperLEDA, un'ora di AR alla volta."""
    p = Path(cartella) / FILE_GALASSIE
    if p.exists():
        with open(p, encoding="utf-8") as f:
            gal = [dict(r) for r in csv.DictReader(f)]
        for g in gal:
            for k in ("ra", "dec", "v", "mod", "raggio"):
                g[k] = float(g[k])
        if gal:
            return gal
    log("Costruisco l'elenco delle galassie da HyperLEDA (24 richieste, una per ora di ascensione retta)…")
    gal, visti = [], set()
    for h in range(24):
        sql = (f"objtype='G' and v>{cfg['vel_min']:g} and v<{cfg['vel_max']:g} and de2000>{cfg['dec_min']:g} "
               f"and logd25>{cfg['logd25_min']:g} and al2000>={h} and al2000<{h + 1}")
        righe = interroga_leda(sql)
        n0 = len(gal)
        for r in righe:
            g = galassia_da_riga(r)
            if g and g["pgc"] not in visti:
                visti.add(g["pgc"])
                gal.append(g)
        log(f"  AR {h:02d}h: {len(gal) - n0} galassie")
        time.sleep(2)
    if not gal:
        raise ValueError("HyperLEDA non ha restituito galassie")
    gal.sort(key=lambda g: g["mod"])
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["pgc", "nome", "ra", "dec", "v", "mod", "raggio"])
        w.writeheader()
        w.writerows(gal)
    os.replace(tmp, p)
    log(f"Elenco pronto: {len(gal)} galassie (dalla più vicina)")
    return gal


# =============================================================================
# GEOMETRIA E TEMPO
# =============================================================================
def distanza_arcsec(ra1, dec1, ra2, dec2):
    r1, d1, r2, d2 = map(math.radians, (ra1, dec1, ra2, dec2))
    c = math.sin(d1) * math.sin(d2) + math.cos(d1) * math.cos(d2) * math.cos(r1 - r2)
    return math.degrees(math.acos(max(-1.0, min(1.0, c)))) * 3600.0


def mjd_data(mjd, ore=True):
    dt = datetime.fromtimestamp((mjd - MJD_UNIX) * 86400.0, tz=timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M:%S" if ore else "%Y-%m-%d")


def ra_hms(ra):
    h = ra / 15.0
    hh = int(h); mm = int((h - hh) * 60); ss = ((h - hh) * 60 - mm) * 60
    if ss >= 59.995:
        ss = 0; mm += 1
    if mm == 60:
        mm = 0; hh = (hh + 1) % 24
    return f"{hh:02d}:{mm:02d}:{ss:05.2f}"


def dec_dms(dec):
    s = "-" if dec < 0 else "+"
    d = abs(dec); dd = int(d); mm = int((d - dd) * 60); ss = ((d - dd) * 60 - mm) * 60
    if ss >= 59.95:
        ss = 0; mm += 1
    if mm == 60:
        mm = 0; dd += 1
    return f"{s}{dd:02d}:{mm:02d}:{ss:04.1f}"


def nome_candidato(ra, dec):
    return "SNC J" + ra_hms(ra).replace(":", "")[:8] + dec_dms(dec).replace(":", "")[:7]


# =============================================================================
# PAN-STARRS1 DR2
# =============================================================================
COLONNE_PS1 = ["objID", "detectID", "filterID", "obsTime", "ra", "dec", "psfFlux", "psfFluxErr", "psfQfPerfect"]


def rilevazioni_ps1(ra, dec, raggio_arcsec):
    """Tutte le rilevazioni singole PS1 DR2 nel cono (lista di dizionari)."""
    base = {"ra": f"{ra:.6f}", "dec": f"{dec:.6f}", "radius": f"{raggio_arcsec / 3600.0:.6f}", "pagesize": "200000"}
    url = URL_PS1.format(tab="detection")
    for colonne in (True, False):                     # se le colonne scelte non vanno, uso quelle di base
        par = dict(base)
        if colonne:
            par["columns"] = "[" + ",".join(COLONNE_PS1) + "]"
        try:
            dati = scarica(url + "?" + urllib.parse.urlencode(par), 180)
        except urllib.error.HTTPError as e:
            if colonne and e.code in (400, 422):
                continue
            raise
        righe = leggi_csv(dati.decode("utf-8", "replace"), colonne=COLONNE_PS1)
        del dati
        if righe and "obsTime" not in righe[0] and colonne:
            continue
        return righe
    return []


def forma_da_supernova(punti):
    """(True, '') oppure (False, motivo). Regole ricavate dai 50 falsi candidati del NAS (7-9/11/2026):
    pezzi di galassie luminose misurati in modo diverso a ogni posa."""
    for i, a in enumerate(punti):
        for b in punti[i + 1:]:
            if b[1] == a[1] and abs(b[0] - a[0]) < 0.05 and abs(b[2] - a[2]) > 0.3 + 3 * math.hypot(a[3], b[3]):
                return False, f"pose della stessa ora discordi ({a[2]:.2f} e {b[2]:.2f})"
    for i, a in enumerate(punti):
        for b in punti[i + 1:]:
            if b[0] - a[0] > 150 and b[2] < a[2] + 0.8:
                return False, f"non si spegne ({a[2]:.2f} e {b[2]:.2f} dopo {b[0] - a[0]:.0f} giorni)"
            if b[1] == a[1] and b[0] - a[0] > 60 and b[2] < a[2] - 0.5:
                return False, f"si riaccende ({a[2]:.2f} -> {b[2]:.2f})"
    return True, ""


def cerca_ps1(gal, righe, log=None):
    """Candidati Pan-STARRS: sorgenti che compaiono e poi spariscono."""
    oggetti, notti_campo, notti_qualsiasi = {}, {}, {}
    for r in righe:
        flux, ef, qf = num(r.get("psfFlux")), num(r.get("psfFluxErr")), num(r.get("psfQfPerfect"), 0)
        t, fid = num(r.get("obsTime")), int(num(r.get("filterID"), 0))
        if not math.isfinite(t) or fid not in FILTRI_PS1:
            continue
        b = FILTRI_PS1[fid]
        notte = math.floor(t)
        notti_campo.setdefault(b, set()).add(notte)     # la zona è stata osservata quella notte in quel filtro
        notti_qualsiasi.setdefault(r.get("objID", ""), set()).add(notte)   # anche misure difettose (es. saturate)
        if not (flux > 0 and ef > 0 and flux / ef > 5 and qf >= 0.85):
            continue
        m = -2.5 * math.log10(flux / 3631.0)
        if m < MAG_MIN_PS1:                             # misura corrotta o satura (1.3: trovata una "5,8 mag" tra due 21)
            continue
        oggetti.setdefault(r.get("objID", ""), []).append(
            (t, b, m, 1.0857 * ef / flux, num(r.get("ra")), num(r.get("dec"))))
    cand = []
    for oid, ril in oggetti.items():
        # misura incoerente: un'altra misura della stessa sorgente nella stessa ora è più debole di oltre 3 mag
        ril = [x for x in ril if not any(abs(y[0] - x[0]) < 0.05 and y[2] - x[2] > 3.0 for y in ril)]
        if len(ril) < 3:
            continue
        ril.sort()
        # deve essere vista in almeno 2 notti ben sopra il limite: il rumore al limite non basta
        notti_forti = {math.floor(x[0]) for x in ril if x[2] <= LIMITE_PS1[x[1]] - 1.0}
        if len(notti_forti) < 2:
            continue
        tt = np.array([x[0] for x in ril])
        notti = sorted({math.floor(x) for x in tt})
        if len(notti) < 2 or tt[-1] - tt[0] > 1200:     # le supernove vicine restano visibili fino a 2-3 anni
            continue
        # notti senza rilevazione in cui la sorgente sarebbe stata vista
        senza = []
        for b in {x[1] for x in ril}:
            picco_b = min(x[2] for x in ril if x[1] == b)
            if picco_b > LIMITE_PS1[b] - 1.0:          # troppo debole: una notte "vuota" non dice niente
                continue
            viste_b = {math.floor(x[0]) for x in ril if x[1] == b} | notti_qualsiasi.get(oid, set())
            for n in notti_campo.get(b, ()):
                if n not in viste_b and (n < tt[0] - 1 or n > tt[-1] + 1):
                    senza.append((n, b))
        if len(senza) < 3:
            continue
        prima = [n for n, _ in senza if n < tt[0]]
        dopo = [n for n, _ in senza if n > tt[-1]]
        # deve spegnersi: ultime rilevazioni almeno 1 mag sotto il picco, oppure notti vuote dopo
        picco = min(x[2] for x in ril)
        if not (ril[-1][2] - picco >= 1.0 or len(dopo) >= 2):
            continue
        ra_c = float(np.median([x[4] for x in ril])); dec_c = float(np.median([x[5] for x in ril]))
        i_p = int(np.argmin([x[2] for x in ril]))
        ultima_nd = max(prima) if prima else None
        b_nd = next((b for n, b in senza if n == ultima_nd), None) if prima else None
        cand.append({
            "fonte": "PS1", "id_fonte": str(oid), "ra": ra_c, "dec": dec_c,
            "punti": [(x[0], x[1], x[2], x[3]) for x in ril],
            "notti": len(notti), "n_ril": len(ril), "nd_prima": len(prima), "nd_dopo": len(dopo),
            "prima_ril": tt[0], "ultima_ril": tt[-1], "picco_mag": ril[i_p][2], "picco_filtro": ril[i_p][1],
            "picco_t": ril[i_p][0], "scoperta_mag": ril[0][2], "scoperta_filtro": ril[0][1],
            "ultima_nd": ultima_nd, "ultima_nd_filtro": b_nd,
            "ultima_nd_lim": LIMITE_PS1.get(b_nd) if b_nd else None,
            "nd_punti": sorted(senza),
            "strumento": "PS1 - GPC1", "gruppo_dati": "Pan-STARRS",
        })
    # stessa posa difettosa: 3 o più sorgenti della galassia compaiono la stessa notte
    prime = {}
    for c in cand:
        prime[math.floor(c["prima_ril"])] = prime.get(math.floor(c["prima_ril"]), 0) + 1
    buoni = []
    for c in cand:
        if prime[math.floor(c["prima_ril"])] >= 3:
            continue
        # sorgenti vicine (20") comparse insieme (entro 5 giorni): struttura della galassia
        if any(o is not c and abs(o["prima_ril"] - c["prima_ril"]) < 5
               and distanza_arcsec(o["ra"], o["dec"], c["ra"], c["dec"]) < 20 for o in cand):
            continue
        ok, _ = forma_da_supernova(c["punti"])
        if ok:
            buoni.append(c)
    return buoni


# =============================================================================
# ZTF (curve di luce d'archivio, IRSA)
# =============================================================================
def curve_ztf(ra, dec, raggio_arcsec):
    par = {"POS": f"CIRCLE {ra:.6f} {dec:.6f} {raggio_arcsec / 3600.0:.6f}", "BANDNAME": "g,r",
           "BAD_CATFLAGS_MASK": "32768", "FORMAT": "csv"}
    dati = scarica(URL_ZTF + "?" + urllib.parse.urlencode(par, quote_via=urllib.parse.quote), 180, tentativi=2)
    testo = dati.decode("utf-8", "replace")
    del dati
    if testo.lstrip().startswith("<"):
        raise ValueError("IRSA ZTF: risposta non in CSV")
    return leggi_csv(testo, colonne=COLONNE_ZTF)


COLONNE_ZTF = ["oid", "mjd", "mag", "magerr", "catflags", "filtercode", "ra", "dec"]


def raggruppa(t, gap=30.0):
    gruppi, cur = [], [0]
    for i in range(1, len(t)):
        if t[i] - t[i - 1] > gap:
            gruppi.append(cur); cur = []
        cur.append(i)
    gruppi.append(cur)
    return gruppi


def cerca_ztf(gal, righe, log=None):
    """Candidati ZTF: un solo aumento di luce temporaneo sopra una curva piatta."""
    per_oid = {}
    for r in righe:
        if num(r.get("catflags"), 1) != 0:
            continue
        m, e, t = num(r.get("mag")), num(r.get("magerr")), num(r.get("mjd"))
        if not (math.isfinite(m) and math.isfinite(t) and 0 < e < 0.3):
            continue
        per_oid.setdefault(r.get("oid", ""), []).append((t, m, e, (r.get("filtercode") or "z?")[-1],
                                                        num(r.get("ra")), num(r.get("dec"))))
    cand = []
    tutte = {}                                            # oid -> (filtro, t, z): per i periodi difettosi
    for oid, p in per_oid.items():
        if len(p) < 30:
            continue
        p.sort()
        t = np.array([x[0] for x in p]); m = np.array([x[1] for x in p]); e = np.array([x[2] for x in p])
        F = 10 ** (-0.4 * (m - 23.9))                     # microJansky
        sF = 0.921 * F * e
        base = float(np.median(F))
        mad = 1.4826 * float(np.median(np.abs(F - base)))
        rum = np.sqrt(np.maximum(mad, 1e-9) ** 2 + sF ** 2)
        z = (F - base) / rum
        tutte[oid] = (p[0][3], t, z)
        alti = np.where(z > 5)[0]
        if len(alti) < 5 or np.mean(z < -5) > 0.02:
            continue
        gruppi = [g for g in raggruppa(t[alti]) if len(g) >= 3]
        if len(gruppi) != 1:
            continue
        idx = alti[gruppi[0]]
        if len(idx) < 5 or len({math.floor(x) for x in t[idx]}) < 3:
            continue
        durata = t[idx[-1]] - t[idx[0]]
        if not (10 <= durata <= 700):
            continue
        fuori = np.ones(len(t), bool)
        fuori[(t >= t[idx[0]] - 5) & (t <= t[idx[-1]] + 5)] = False
        if fuori.sum() < 20 or np.mean(z[fuori] > 4) > 0.02:
            continue
        prima = np.where(fuori & (t < t[idx[0]]) & (t > t[idx[0]] - 100))[0]
        dopo = np.where(fuori & (t > t[idx[-1]]) & (t < t[idx[-1]] + 150))[0]
        if len(prima) + len(dopo) < 3:
            continue
        dF = F[idx] - base
        ms = 23.9 - 2.5 * np.log10(np.maximum(dF, 1e-6))
        es = 1.0857 * rum[idx] / np.maximum(dF, 1e-6)
        i_p = int(np.argmin(ms))
        filtro = p[0][3]
        ultima_nd = float(t[prima[-1]]) if len(prima) else None
        lim = float(23.9 - 2.5 * math.log10(3 * rum[prima[-1]])) if len(prima) else None
        cand.append({
            "fonte": "ZTF", "id_fonte": str(oid),
            "ra": float(np.median([x[4] for x in p])), "dec": float(np.median([x[5] for x in p])),
            "punti": [(float(t[i]), filtro, float(ms[k]), float(es[k])) for k, i in enumerate(idx)],
            "notti": len({math.floor(x) for x in t[idx]}), "n_ril": len(idx),
            "nd_prima": len(prima), "nd_dopo": len(dopo),
            "prima_ril": float(t[idx[0]]), "ultima_ril": float(t[idx[-1]]),
            "picco_mag": float(ms[i_p]), "picco_filtro": filtro, "picco_t": float(t[idx[i_p]]),
            "scoperta_mag": float(ms[0]), "scoperta_filtro": filtro,
            "ultima_nd": ultima_nd, "ultima_nd_filtro": filtro if ultima_nd else None, "ultima_nd_lim": lim,
            "nd_punti": [(float(t[i]), filtro) for i in np.concatenate([prima, dopo])],
            "base_mag": float(23.9 - 2.5 * math.log10(max(base, 1e-6))),
            "strumento": "P48 - ZTF-Cam", "gruppo_dati": "ZTF",
        })
    # 1.5: 42 dei 61 candidati ZTF del NAS cadevano a dic 2019, gen 2020, dic 2020: periodi con dati difettosi.
    buoni = []
    for c in cand:
        a, b = c["prima_ril"], c["ultima_ril"]
        altre = 0
        for oid, (f, t, z) in tutte.items():
            if oid == c["id_fonte"] or f != c["picco_filtro"]:
                continue
            dentro = (t >= a) & (t <= b)
            if dentro.sum() >= 5 and float(np.median(z[dentro])) > 2.5:
                altre += 1
        if altre < 2:
            buoni.append(c)
    return contemporanei(unisci(buoni))


def contemporanei(cand, raggio=20.0):
    """Più sorgenti vicine che si illuminano nello stesso periodo: un solo evento (la più luminosa),
    segnalato come 'posizione incerta' (di solito è la luce di un transiente molto luminoso lì accanto)."""
    tenuti = []
    for c in sorted(cand, key=lambda c: c["picco_mag"]):
        for u in tenuti:
            if (u["fonte"] == c["fonte"] and distanza_arcsec(u["ra"], u["dec"], c["ra"], c["dec"]) < raggio
                    and c["prima_ril"] <= u["ultima_ril"] and u["prima_ril"] <= c["ultima_ril"]):
                u["contemporanei"] = u.get("contemporanei", 0) + 1
                break
        else:
            tenuti.append(c)
    return tenuti


def unisci(cand, raggio=2.0):
    """Stesso transiente in più filtri (o più oggetti): un solo candidato."""
    fuori = []
    for c in sorted(cand, key=lambda c: c["picco_mag"]):
        for u in fuori:
            if (u["fonte"] == c["fonte"] and distanza_arcsec(u["ra"], u["dec"], c["ra"], c["dec"]) < raggio
                    and c["prima_ril"] <= u["ultima_ril"] + 60 and u["prima_ril"] <= c["ultima_ril"] + 60):
                u["punti"] = sorted(u["punti"] + c["punti"])
                u["notti"] = len({math.floor(x[0]) for x in u["punti"]})
                u["n_ril"] = len(u["punti"])
                u["nd_punti"] = sorted(set(u["nd_punti"]) | set(c["nd_punti"]))
                if c["prima_ril"] < u["prima_ril"]:
                    u.update(prima_ril=c["prima_ril"], scoperta_mag=c["scoperta_mag"],
                             scoperta_filtro=c["scoperta_filtro"])
                if c.get("ultima_nd") and c["ultima_nd"] < u["prima_ril"] and (not u.get("ultima_nd") or c["ultima_nd"] > u["ultima_nd"]):
                    u.update(ultima_nd=c["ultima_nd"], ultima_nd_filtro=c["ultima_nd_filtro"], ultima_nd_lim=c["ultima_nd_lim"])
                u["ultima_ril"] = max(u["ultima_ril"], c["ultima_ril"])
                break
        else:
            fuori.append(c)
    return fuori


# =============================================================================
# CONTROLLI: luminosità, posizione, Gaia
# =============================================================================
def controlla(c, gal):
    """Aggiunge magnitudine assoluta, distanza dal centro, note; False se da scartare."""
    c["m_ass"] = round(c["picco_mag"] - gal["mod"], 2)
    c["offset"] = round(distanza_arcsec(c["ra"], c["dec"], gal["ra"], gal["dec"]), 1)
    c["nucleare"] = c["offset"] < 1.5
    if not (M_ASS_MIN <= c["m_ass"] <= M_ASS_MAX):
        return False, f"magnitudine assoluta {c['m_ass']:.1f}: non da supernova"
    if c["offset"] > 1.5 * gal["raggio"] + 5:
        return False, "troppo lontana dalla galassia"
    return True, ""


def gaia_vicino(ra, dec, raggio=1.5):
    q = ("SELECT source_id, ra, dec, phot_g_mean_mag, parallax, parallax_over_error, pmra, pmdec, "
         "pmra_error, pmdec_error FROM gaiadr3.gaia_source WHERE 1=CONTAINS(POINT('ICRS',ra,dec),"
         f"CIRCLE('ICRS',{ra:.6f},{dec:.6f},{raggio / 3600.0:.6f}))")
    par = {"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": q}
    dati = scarica(URL_GAIA + "?" + urllib.parse.urlencode(par), 60)
    return leggi_csv(dati.decode("utf-8", "replace"))


def giudica_gaia(righe):
    """('stella', testo) se c'è una stella della Via Lattea; ('persistente', testo); ('', '')."""
    for r in righe:
        poe = num(r.get("parallax_over_error"), 0)
        pmra, pmdec = num(r.get("pmra"), 0), num(r.get("pmdec"), 0)
        epa, epd = num(r.get("pmra_error"), 1e9), num(r.get("pmdec_error"), 1e9)
        pm_sig = math.hypot(pmra / epa if epa > 0 else 0, pmdec / epd if epd > 0 else 0)
        if poe > 5 or pm_sig > 5:
            return "stella", f"Gaia DR3 {r.get('source_id')}: stella (parallasse/moto proprio)"
    if righe:
        g = num(righe[0].get("phot_g_mean_mag"))
        return "persistente", f"sorgente persistente in Gaia DR3 (G={g:.1f}): regione HII, ammasso o variabile?"
    return "", ""


# =============================================================================
# TNS
# =============================================================================
def marcatore_tns(cfg):
    if cfg.get("tns_bot_id") and cfg.get("tns_bot_name") and cfg.get("tns_api_key"):
        return "bot", 'tns_marker{"tns_id":%d,"type":"bot","name":"%s"}' % (int(cfg["tns_bot_id"]), cfg["tns_bot_name"])
    if cfg.get("tns_user_id") and cfg.get("tns_user_name"):
        return "user", 'tns_marker{"tns_id":%d,"type":"user","name":"%s"}' % (int(cfg["tns_user_id"]), cfg["tns_user_name"])
    if cfg.get("tns_senza_account", True):
        return "anonimo", UA                       # la ricerca pubblica funziona anche così (provato il 7/11)
    return "", ""


def _nomi_json(x, out):
    if isinstance(x, dict):
        for k, v in x.items():
            if k == "objname" and isinstance(v, str):
                out.append(v)
            else:
                _nomi_json(v, out)
    elif isinstance(x, list):
        for v in x:
            _nomi_json(v, out)


_ultimo_tns = [0.0]
PAUSA_TNS = 8.0          # secondi tra due richieste a TNS (1.1: "429 Too Many Requests" con 3 richieste in 1 s)


def cerca_tns(ra, dec, cfg, raggio=5):
    """Lista dei nomi TNS entro 'raggio' arcsec, oppure None se non è possibile controllare."""
    tipo, marcatore = marcatore_tns(cfg)
    if not tipo:
        return None
    attesa = _ultimo_tns[0] + PAUSA_TNS - time.time()
    if attesa > 0:
        time.sleep(attesa)
    try:
        return _cerca_tns(ra, dec, cfg, raggio, tipo, marcatore)
    finally:
        _ultimo_tns[0] = time.time()


def _cerca_tns(ra, dec, cfg, raggio, tipo, marcatore):
    if tipo == "bot":
        dati = {"api_key": cfg["tns_api_key"],
                "data": json.dumps({"ra": f"{ra:.6f}", "dec": f"{dec:.6f}", "radius": str(raggio), "units": "arcsec"})}
        r = scarica(URL_TNS_API, 60, urllib.parse.urlencode(dati).encode(), {"User-Agent": marcatore})
        nomi = []
        _nomi_json(json.loads(r.decode("utf-8", "replace")), nomi)
        return sorted(set(nomi))
    par = {"ra": f"{ra:.6f}", "decl": f"{dec:.6f}", "radius": str(raggio), "coords_unit": "arcsec", "format": "csv"}
    r = scarica(URL_TNS_WEB + "?" + urllib.parse.urlencode(par), 60, intestazioni={"User-Agent": marcatore})
    if r.lstrip()[:1] == b"<":
        raise ValueError("TNS ha risposto con una pagina HTML invece del CSV")
    righe = leggi_csv(r.decode("utf-8-sig", "replace"))
    return sorted({(x.get("Name") or x.get("name") or "").strip() for x in righe} - {""})


def link_tns(ra, dec):
    return URL_TNS_WEB + "?" + urllib.parse.urlencode(
        {"ra": f"{ra:.6f}", "decl": f"{dec:.6f}", "radius": "15", "coords_unit": "arcsec"})


def link_legacy(ra, dec):
    return f"https://www.legacysurvey.org/viewer?ra={ra:.5f}&dec={dec:.5f}&layer=ls-dr10&zoom=16&mark={ra:.5f},{dec:.5f}"


def link_ps1(ra, dec):
    return f"https://ps1images.stsci.edu/cgi-bin/ps1cutouts?pos={ra:.5f}+{dec:+.5f}&filter=color&filter=g&filter=r&filter=i&filetypes=stack&filetypes=warp&size=240"


# =============================================================================
# ELENCHI STORICI "BRIGHT SUPERNOVAE" (supernove e PSN 2008-2015, spesso assenti da TNS)
# =============================================================================
URL_STORICHE = ["https://rochesterastronomy.org/sn{anno}/snlocations.html",
                "https://www.physics.purdue.edu/brightsupernovae/sn{anno}/snlocations.html"]
ANNI_STORICI = range(2008, 2016)
FILE_STORICHE = "storiche.csv"
_RIGA_STORICA = re.compile(r"(\d\d:\d\d:\d\d(?:\.\d+)?)\s+([+-]\d\d:\d\d:\d\d(?:\.\d+)?)\s+(\d{1,2}\.\d+)\s+"
                           r"([+-]?\d{1,2}\.\d+)\s+(\d{4}/\d\d/\d\d(?:\.\d*)?)(.*)")


def leggi_storiche(testo):
    """Righe dell'elenco 'Bright Supernovae' -> [(ra_gradi, dec, nome, data)].
    1.5: i 3 migliori candidati del NAS erano PSN del 2011-2013 note qui ma non in TNS."""
    out = []
    # formato vero (pagina salvata il 13/11/2026): tabella HTML, una riga <tr> con celle <td>
    for riga in re.findall(r"<tr[^>]*>(.*?)</tr>", testo, re.S | re.I):
        celle = [re.sub(r"<[^>]+>", "", c).strip() for c in re.findall(r"<td[^>]*>(.*?)</td>", riga, re.S | re.I)]
        if len(celle) < 10 or not re.fullmatch(r"\d{1,2}\.\d+", celle[2]) or not re.fullmatch(r"[+-]?\d{1,2}\.\d+", celle[3]):
            continue
        nome = celle[9] or "?"
        if re.fullmatch(r"\d{4}[a-z]{1,3}", nome):
            nome = "SN " + nome
        out.append((float(celle[2]) * 15.0, float(celle[3]), nome, celle[4][:10]))
    if out:
        return out
    for riga in re.sub(r"<br\s*/?>", "\n", testo).splitlines():
        m = _RIGA_STORICA.search(riga)
        if not m:
            continue
        resto = m.group(6)
        nome = re.search(r">\s*([^<>]+?)\s*</a>", resto) or re.search(r"\[([^\]]+)\]", resto)
        nome = nome.group(1).strip() if nome else "?"
        if re.fullmatch(r"\d{4}[a-z]{1,3}", nome):
            nome = "SN " + nome
        out.append((float(m.group(3)) * 15.0, float(m.group(4)), nome, m.group(5)[:10]))
    return out


def elenco_storico(cartella, log=print):
    """Scarica (una volta) gli elenchi 2008-2015 e li tiene in storiche.csv. Restituisce (elenco, anni_mancanti)."""
    p = Path(cartella) / FILE_STORICHE
    elenco, anni = [], set()
    if p.exists():
        with open(p, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                elenco.append((float(r["ra"]), float(r["dec"]), r["nome"], r["data"]))
                anni.add(int(r["anno"]))
    mancanti = [a for a in ANNI_STORICI if a not in anni]
    nuovi = []
    for a in mancanti:
        for modello in URL_STORICHE:
            try:
                righe = leggi_storiche(scarica(modello.format(anno=a), 120, tentativi=1).decode("utf-8", "replace"))
            except Exception:                        # noqa: BLE001
                continue
            if len(righe) > 50:
                nuovi += [(x, a) for x in righe]
                log(f"Elenco Bright Supernovae {a}: {len(righe)} oggetti")
                break
        time.sleep(2)
    if nuovi:
        nuovo_file = not p.exists()
        with open(p, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if nuovo_file:
                w.writerow(["ra", "dec", "nome", "data", "anno"])
            for (ra, dec, nome, data), a in nuovi:
                w.writerow([f"{ra:.6f}", f"{dec:.6f}", nome, data, a])
        elenco += [x for x, _ in nuovi]
        anni |= {a for _, a in nuovi}
    return elenco, [a for a in ANNI_STORICI if a not in anni]


def cerca_storiche(ra, dec, elenco, raggio=10.0):
    cd = math.cos(math.radians(dec))
    out = []
    for r2, d2, nome, data in elenco:
        if abs(d2 - dec) * 3600 < raggio and abs(r2 - ra) * cd * 3600 < raggio and distanza_arcsec(ra, dec, r2, d2) < raggio:
            out.append(f"{nome} ({data[:4]})")
    return out


# =============================================================================
# QUALITÀ, SCHEDA PER TNS (in inglese), GRAFICO
# =============================================================================
def qualita(c):
    q = 40 + min(24, 4 * c["notti"])
    if c["nd_prima"] and c["nd_dopo"]:
        q += 12
    if -20.5 <= c["m_ass"] <= -15.5:
        q += 10
    if len({x[1] for x in c["punti"]}) > 1:
        q += 6
    if c["nucleare"]:
        q -= 25
    if c.get("gaia") == "persistente":
        q -= 15
    if c.get("contemporanei"):
        q -= 30
    if c.get("tns_nomi") or c.get("storiche"):
        q -= 30
    return int(max(0, min(100, q)))


def scheda_tns(c, gal):
    z = gal["v"] / C_KMS
    fonte = ("public Pan-STARRS1 3pi DR2 single-epoch detections (MAST)" if c["fonte"] == "PS1"
             else "public ZTF data release light curves (IRSA)")
    nd = (f"{mjd_data(c['ultima_nd'], False)} (MJD {c['ultima_nd']:.3f}), filter {c['ultima_nd_filtro']}, "
          f"limit ~{c['ultima_nd_lim']:.1f} mag" + (" (typical PS1 single-epoch depth)" if c["fonte"] == "PS1" else " (3 sigma)")
          if c.get("ultima_nd") and c.get("ultima_nd_lim") else "not available - use archival placeholder")
    note = [f"Archival transient found in {fonte} by an automated search around nearby galaxies."]
    note.append(f"Detected on {c['notti']} nights ({c['n_ril']} detections) between {mjd_data(c['prima_ril'], False)} "
                f"and {mjd_data(c['ultima_ril'], False)}; not detected on {c['nd_prima']} earlier and {c['nd_dopo']} later "
                f"observed nights.")
    note.append(f"Peak {c['picco_filtro']} = {c['picco_mag']:.2f} mag on {mjd_data(c['picco_t'], False)}; "
                f"absolute mag ~{c['m_ass']:.1f} at the host distance modulus {gal['mod']:.2f} (HyperLEDA).")
    note.append(f"Offset {c['offset']:.1f}\" from the host centre" + (" (nuclear: AGN/TDE not excluded)." if c["nucleare"] else "."))
    if c.get("gaia_testo"):
        note.append("Gaia DR3: " + ("persistent source at this position." if c.get("gaia") == "persistente" else c["gaia_testo"]))
    if c["fonte"] == "ZTF":
        note.append(f"Flux above the quiescent baseline of ZTF object {c['id_fonte']} (baseline {c.get('base_mag', 0):.2f} mag).")
    else:
        note.append(f"PS1 DR2 objID {c['id_fonte']}.")
    if c.get("contemporanei"):
        note.append(f"WARNING: {c['contemporanei']} nearby source(s) brightened at the same time: the position may be "
                    "that of a neighbour contaminated by a brighter transient.")
    note.append("No spectrum available.")
    righe = [
        "TNS AT REPORT - fields for the web form (https://www.wis-tns.org -> Report AT)",
        "=" * 72,
        f"Internal name ............ {c['nome']}",
        f"RA (J2000) ............... {ra_hms(c['ra'])}   ({c['ra']:.6f} deg)",
        f"Dec (J2000) .............. {dec_dms(c['dec'])}   ({c['dec']:.6f} deg)",
        f"Position error ........... {'0.3' if c['fonte'] == 'PS1' else '0.5'} arcsec",
        "AT type .................. PSN (possible supernova)",
        f"Host name ................ {gal['nome']} (PGC {gal['pgc']})",
        f"Host redshift ............ {z:.5f} (v = {gal['v']:.0f} km/s, HyperLEDA)",
        f"Discovery date (UT) ...... {mjd_data(c['prima_ril'])}  (MJD {c['prima_ril']:.5f})",
        f"Discovery magnitude ...... {c['scoperta_mag']:.2f} AB, filter {c['scoperta_filtro']}",
        f"Instrument ............... {c['strumento']}",
        f"Discovery data source .... {c['gruppo_dati']}",
        f"Last non-detection ....... {nd}",
        f"Proprietary period ....... none",
        "Remarks:",
    ] + ["  " + x for x in note] + [
        "",
        "Photometry (MJD, filter, AB mag, error):",
    ] + [f"  {t:.5f}  {b}  {m:.3f}  {e:.3f}" for t, b, m, e in c["punti"]] + [
        "",
        f"Generated by {NOME_PROGRAMMA} {VERSIONE} - {COPYRIGHT}",
    ]
    return "\n".join(righe)


COLORI = {"g": "#2a9d4b", "r": "#d1342f", "i": "#8a3fb8", "z": "#555555", "y": "#a0702a"}


def immagine_legacy(ra, dec):
    for strato in ("ls-dr10", "ls-dr9"):
        try:
            par = {"ra": f"{ra:.5f}", "dec": f"{dec:.5f}", "layer": strato, "pixscale": "0.5", "size": "160"}
            d = scarica(URL_LEGACY_JPG + "?" + urllib.parse.urlencode(par), 60, tentativi=1)
            if d[:2] == b"\xff\xd8" and len(d) > 3000:
                return d
        except Exception:                            # noqa: BLE001
            pass
    return None


def grafico(c, gal, cartella, jpg=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig = plt.figure(figsize=(11, 4.6), dpi=100)
    ax = fig.add_axes([0.07, 0.13, 0.58, 0.75])
    for b in sorted({x[1] for x in c["punti"]}):
        pp = [x for x in c["punti"] if x[1] == b]
        ax.errorbar([x[0] for x in pp], [x[2] for x in pp], yerr=[x[3] for x in pp], fmt="o", ms=6,
                    color=COLORI.get(b, "k"), label=f"{c['fonte']} {b}")
    t0, t1 = c["prima_ril"] - 120, c["ultima_ril"] + 200
    nd = [x for x in c["nd_punti"] if t0 <= x[0] <= t1]
    if nd:
        y = max(x[2] for x in c["punti"]) + 0.6
        ax.plot([x[0] for x in nd], [y] * len(nd), "v", color="#888", ms=7, label="observed, not detected")
    ax.set_xlim(t0, t1)
    ax.invert_yaxis()
    ax.set_xlabel("MJD", fontsize=12); ax.set_ylabel("AB mag", fontsize=12)
    ax.set_title(f"{c['nome']}  -  host {gal['nome']}  -  M ~ {c['m_ass']:.1f}", fontsize=13)
    ax.legend(fontsize=10, loc="best"); ax.grid(alpha=0.3)
    if jpg:
        try:
            import matplotlib.image as mpimg
            img = mpimg.imread(io.BytesIO(jpg), format="jpg")
            ai = fig.add_axes([0.69, 0.13, 0.29, 0.75])
            ai.imshow(img, origin="upper")
            h, w = img.shape[:2]
            ai.plot([w / 2], [h / 2], marker="o", ms=22, mfc="none", mec="#00e5ff", mew=2)
            ai.set_xticks([]); ai.set_yticks([])
            ai.set_title("Legacy Survey (today), 80\"", fontsize=11)
        except Exception:                            # noqa: BLE001
            pass
    fig.text(0.99, 0.01, COPYRIGHT, ha="right", va="bottom", fontsize=9, color="#999")
    cartella.mkdir(parents=True, exist_ok=True)
    fig.savefig(cartella / "curva.png")
    plt.close(fig)


def salva_candidato(c, gal, cartella_dati, con_immagine=True):
    cart = Path(cartella_dati) / "candidati" / re.sub(r"[^A-Za-z0-9+_-]", "_", c["nome"])
    cart.mkdir(parents=True, exist_ok=True)
    (cart / "tns_report.txt").write_text(scheda_tns(c, gal), encoding="utf-8")
    with open(cart / "fotometria.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["mjd", "filter", "mag_ab", "err"])
        w.writerows([[f"{t:.5f}", b, f"{m:.3f}", f"{e:.3f}"] for t, b, m, e in c["punti"]])
    try:
        grafico(c, gal, cart, immagine_legacy(c["ra"], c["dec"]) if con_immagine else None)
    except ImportError:
        pass
    return cart


# =============================================================================
# UNA GALASSIA
# =============================================================================
def analizza_galassia(gal, cfg, log=print):
    """Restituisce (candidati, riassunto). Solleva ReteAssente se manca la rete."""
    ris = {"pgc": gal["pgc"], "nome": gal["nome"], "ps1_ril": 0, "ztf_righe": 0, "grezzi": 0, "candidati": 0, "note": ""}
    grezzi, note = [], []
    if cfg.get("ps1", True) and gal["dec"] > -31:
        r_ps1 = min(gal["raggio"] * 1.2 + 10, cfg.get("raggio_max_ps1", 180))
        righe = rilevazioni_ps1(gal["ra"], gal["dec"], r_ps1)
        ris["ps1_ril"] = len(righe)
        grezzi += cerca_ps1(gal, righe)
        time.sleep(cfg.get("pausa", 2))
    if cfg.get("ztf", True) and gal["dec"] > -31:
        r_ztf = min(gal["raggio"] * 1.2 + 5, cfg.get("raggio_max_ztf", 90))
        try:
            righe = curve_ztf(gal["ra"], gal["dec"], r_ztf)
            ris["ztf_righe"] = len(righe)
            grezzi += cerca_ztf(gal, righe)
            del righe
        except (ValueError, ReteAssente, urllib.error.HTTPError) as e:
            # 1.4: Pan-STARRS ha risposto, quindi la rete c'è: IRSA non risponde solo per questa galassia
            note.append(f"ZTF saltato: {e}"[:120])
            ris["ztf_saltato"] = True
        time.sleep(cfg.get("pausa", 2))
    ris["grezzi"] = len(grezzi)
    buoni = []
    for c in grezzi:
        ok, perche = controlla(c, gal)
        if not ok:
            continue
        g = gaia_vicino(c["ra"], c["dec"])
        c["gaia"], c["gaia_testo"] = giudica_gaia(g)
        if c["gaia"] == "stella":
            note.append(f"scartata (stella Gaia) {c['ra']:.5f} {c['dec']:+.5f}")
            continue
        c["nome"] = nome_candidato(c["ra"], c["dec"])
        try:
            c["tns_nomi"] = cerca_tns(c["ra"], c["dec"], cfg, 15 if c["fonte"] == "ZTF" or c.get("contemporanei") else 10)
        except Exception as e:                       # noqa: BLE001
            if isinstance(e, ReteAssente):
                raise
            c["tns_nomi"] = None
            note.append(f"TNS non controllato: {e}")
        c["storiche"] = cerca_storiche(c["ra"], c["dec"], cfg.get("_storiche") or [])
        c["qualita"] = qualita(c)
        buoni.append(c)
        time.sleep(1)
    ris["candidati"] = len(buoni)
    ris["note"] = "; ".join(note)[:300]
    return buoni, ris


# =============================================================================
# FILE CSV E PAGINA
# =============================================================================
CAMPI_CANDIDATI = ["nome", "qualita", "fonte", "galassia", "pgc", "ra", "dec", "scoperta", "picco_mag", "picco_filtro",
                   "m_ass", "notti", "nd_prima", "nd_dopo", "offset", "nucleare", "gaia", "contemporanei", "tns", "cartella", "trovato"]


def stato_tns(c):
    if c.get("storiche"):
        return "GIÀ NOTA: " + ", ".join((c.get("tns_nomi") or []) + c["storiche"])
    if c.get("tns_nomi") is None:
        return "da controllare"
    return ("GIÀ IN TNS: " + ", ".join(c["tns_nomi"])) if c["tns_nomi"] else "non in TNS"


def riga_candidato(c, gal, cartella_rel):
    return {"nome": c["nome"], "qualita": c["qualita"], "fonte": c["fonte"], "galassia": gal["nome"], "pgc": gal["pgc"],
            "ra": f"{c['ra']:.6f}", "dec": f"{c['dec']:.6f}", "scoperta": mjd_data(c["prima_ril"], False),
            "picco_mag": f"{c['picco_mag']:.2f}", "picco_filtro": c["picco_filtro"], "m_ass": f"{c['m_ass']:.1f}",
            "notti": c["notti"], "nd_prima": c["nd_prima"], "nd_dopo": c["nd_dopo"], "offset": c["offset"],
            "nucleare": "sì" if c["nucleare"] else "no", "gaia": c.get("gaia") or "-",
            "contemporanei": c.get("contemporanei", 0), "tns": stato_tns(c),
            "cartella": cartella_rel, "trovato": datetime.now().strftime("%Y-%m-%d %H:%M")}


def aggiungi_csv(p, riga, campi):
    nuovo = not Path(p).exists()
    with open(p, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=campi, extrasaction="ignore")
        if nuovo:
            w.writeheader()
        w.writerow(riga)


def leggi_candidati(cartella):
    p = Path(cartella) / FILE_CANDIDATI
    if not p.exists():
        return []
    with open(p, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def scrivi_candidati(cartella, righe):
    p = Path(cartella) / FILE_CANDIDATI
    tmp = p.with_suffix(".tmp")
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=CAMPI_CANDIDATI, extrasaction="ignore")
        w.writeheader()
        w.writerows(righe)
    os.replace(tmp, p)


def segna_periodi_ztf(cand, giorni=10, soglia=4):
    """Candidati ZTF di settimane 'affollate' (altri >=4 candidati ZTF in tutto il cielo entro 10 giorni)."""
    def g(r):
        try:
            return datetime.strptime(r["scoperta"], "%Y-%m-%d").toordinal()
        except (ValueError, KeyError):
            return None
    z = [(r, g(r)) for r in cand if r.get("fonte") == "ZTF"]
    for r, d in z:
        if d is None:
            continue
        vicini = sum(1 for o, d2 in z if o is not r and d2 is not None and abs(d2 - d) <= giorni)
        r["_sospetto"] = vicini >= soglia


def _e(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def scrivi_pagina(cartella, stato=None):
    cartella = Path(cartella)
    cand = leggi_candidati(cartella)
    segna_periodi_ztf(cand)
    cand.sort(key=lambda r: (r["tns"].startswith("GIÀ") or r.get("_sospetto", False), -int(num(r["qualita"], 0))))
    fatte = 0
    pf = cartella / FILE_FATTE
    if pf.exists():
        fatte = sum(1 for _ in open(pf, encoding="utf-8"))
    tot = 0
    pg = cartella / FILE_GALASSIE
    if pg.exists():
        tot = max(0, sum(1 for _ in open(pg, encoding="utf-8")) - 1)
    nuovi = sum(1 for r in cand if not r["tns"].startswith("GIÀ"))
    blocchi = []
    for r in cand:
        ra, dec = float(r["ra"]), float(r["dec"])
        gia = r["tns"].startswith("GIÀ") or r.get("_sospetto", False)
        colore = "#7a7a7a" if gia else ("#1b7f3b" if r["tns"] == "non in TNS" else "#b36b00")
        blocchi.append(f"""
<div class="c{' gia' if gia else ''}">
 <h2>{_e(r['nome'])} <span class="q">qualità {_e(r['qualita'])}</span> <span class="t" style="background:{colore}">{_e(r['tns'])}</span></h2>
 <p><b>{_e(r['fonte'])}</b> · galassia <b>{_e(r['galassia'])}</b> (PGC {_e(r['pgc'])}) · prima rilevazione {_e(r['scoperta'])} ·
 picco {_e(r['picco_filtro'])} = {_e(r['picco_mag'])} (M ≈ {_e(r['m_ass'])}) · {_e(r['notti'])} notti ·
 non vista {_e(r['nd_prima'])} notti prima e {_e(r['nd_dopo'])} dopo · a {_e(r['offset'])}″ dal centro
 {'· <b>NUCLEARE</b> (forse nucleo attivo)' if r['nucleare'] == 'sì' else ''} {'· Gaia: sorgente persistente' if r['gaia'] == 'persistente' else ''}
 {'· <b>POSIZIONE INCERTA</b> (altre sorgenti vicine accese insieme)' if r.get('contemporanei') not in (None, '', '0') else ''}
 {'· <b>PERIODO ZTF SOSPETTO</b> (molti candidati ZTF nelle stesse settimane)' if r.get('_sospetto') else ''}</p>
 <img src="{_e(r['cartella'])}/curva.png" alt="curva di luce">
 <p class="l"><a href="{_e(r['cartella'])}/tns_report.txt">Scheda per TNS (inglese)</a> ·
 <a href="{_e(link_tns(ra, dec))}">Cerca su TNS</a> · <a href="{_e(link_legacy(ra, dec))}">Legacy Survey</a> ·
 <a href="{_e(link_ps1(ra, dec))}">Immagini Pan-STARRS</a> · <a href="{_e(r['cartella'])}/fotometria.csv">fotometria</a></p>
</div>""")
    st = ""
    if stato:
        st = f"<p class='s'>Stato: <b>{_e(stato.get('stato', ''))}</b> · ultima galassia: {_e(stato.get('ultima', '-'))} · aggiornato {_e(stato.get('ora', ''))}</p>"
    html = f"""<!DOCTYPE html><html lang="it"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="600"><title>Supernove – risultati</title>
<style>
body{{font-family:system-ui,sans-serif;font-size:19px;margin:24px;background:#f6f6f3;color:#222}}
h1{{font-size:32px;margin:0 0 6px}} .s{{color:#555}}
.c{{background:#fff;border-radius:10px;padding:14px 18px;margin:18px 0;box-shadow:0 1px 4px #0002}}
.c.gia{{opacity:.55}} h2{{font-size:23px;margin:4px 0}} img{{max-width:100%;border:1px solid #ddd}}
.q{{font-size:17px;color:#555;margin-left:10px}} .t{{font-size:16px;color:#fff;padding:3px 9px;border-radius:6px;margin-left:8px}}
a{{color:#0b5cad}} .l{{font-size:18px}} footer{{margin-top:30px;color:#999;font-size:15px}}
.box{{background:#fff8e1;border-left:5px solid #e0a800;padding:10px 14px;border-radius:6px}}
</style></head><body>
<h1>Supernove – candidati negli archivi</h1>
<p class="s">Galassie esaminate: <b>{fatte}</b> su {tot} · candidati: <b>{len(cand)}</b> ({nuovi} non ancora in TNS o da controllare)</p>
{st}
<div class="box">Prima di segnalare: apri «Cerca su TNS» (nessun oggetto entro 10-15″), guarda le immagini Pan-STARRS delle singole notti
(la sorgente deve esserci nelle notti della curva e mancare nelle altre) e Legacy Survey (oggi non deve esserci una stella).
Le candidate in grigio sono già note (TNS o elenchi Bright Supernovae 2008-2015) o di periodi ZTF sospetti. Una segnalazione al giorno, partendo dalla qualità più alta.</div>
{''.join(blocchi) if blocchi else '<p>Ancora nessun candidato.</p>'}
<footer>{NOME_PROGRAMMA} {VERSIONE} · {COPYRIGHT}</footer>
</body></html>"""
    tmp = cartella / (FILE_PAGINA + ".tmp")
    tmp.write_text(html, encoding="utf-8")
    os.replace(tmp, cartella / FILE_PAGINA)
