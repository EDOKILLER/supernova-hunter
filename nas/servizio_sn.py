#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SUPERNOVE 1.5 - SERVIZIO PER IL NAS (senza finestra)
====================================================
© 2026 Edoardo Battistel

Gira di continuo dentro Docker sul NAS, a priorità minima, e cerca supernove mai
segnalate negli archivi Pan-STARRS1 (2010-2014) e ZTF (dal 2018), galassia per galassia:
  - opzioni in sn_config.json (cartella dei dati, creato al primo avvio);
  - se manca Internet aspetta e riprova la stessa galassia;
  - ogni galassia finita va in galassie_fatte.txt: dopo un riavvio riparte da dove era;
  - scrive servizio_attivo.json ogni minuto e aggiorna risultati.html.

Uso:  python servizio_sn.py [cartella_dati]     (di base /dati)
      python servizio_sn.py --prova              prova senza rete (dati simulati)
      python servizio_sn.py --diagnosi           prova CON la rete su supernove note (da lanciare sul PC)
"""

import json
import os
import signal
import sys
import threading
import time
import traceback
from datetime import datetime
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import motore_sn as S  # noqa: E402

CONFIG_PREDEFINITA = {
    "_nota": "Opzioni di Supernove sul NAS. Dopo una modifica riavvia il container.",
    "vel_min": 400, "vel_max": 6000,
    "_vel": "velocità delle galassie in km/s (6000 km/s = circa 85 Mpc)",
    "dec_min": -30, "logd25_min": 1.0,
    "_logd25": "1.0 = galassie di almeno 1 primo d'arco",
    "ps1": True, "ztf": True,
    "raggio_max_ps1": 180, "raggio_max_ztf": 90, "pausa": 2,
    "tns_user_id": "", "tns_user_name": "",
    "tns_bot_id": "", "tns_bot_name": "", "tns_api_key": "",
    "tns_senza_account": True,
    "_tns": "Doppioni: senza dati usa la ricerca pubblica di TNS; con ID e nome utente (profilo TNS) o con il bot è più corretto.",
    "ore_di_pausa_a_fine_giro": 168,
}


def carica_config(cartella):
    p = Path(cartella) / "sn_config.json"
    cfg = dict(CONFIG_PREDEFINITA)
    try:
        cfg.update(json.loads(p.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        p.write_text(json.dumps(CONFIG_PREDEFINITA, indent=1, ensure_ascii=False), encoding="utf-8")
    return cfg


class Stato:
    def __init__(self, cartella):
        self.cartella = Path(cartella)
        self.p = self.cartella / S.FILE_SERVIZIO
        self.d = {"stato": "avvio", "rete": True, "avvio": datetime.now().strftime("%Y-%m-%d %H:%M"),
                  "galassie_sessione": 0, "candidati_sessione": 0}
        self.lock = threading.Lock()

    def log(self, testo):
        riga = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {testo}"
        print(riga, flush=True)
        try:
            with open(self.cartella / S.FILE_REGISTRO, "a", encoding="utf-8") as f:
                f.write(riga + "\n")
        except OSError:
            pass

    def aggiorna(self, pagina=False, **k):
        with self.lock:
            self.d.update(k)
            self.d["ora"] = datetime.now().strftime("%Y-%m-%d %H:%M")
            try:
                tmp = self.p.with_suffix(".tmp")
                tmp.write_text(json.dumps(self.d, indent=1, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, self.p)
                if pagina:
                    S.scrivi_pagina(self.cartella, self.d)
            except OSError:
                pass


def abbassa_priorita():
    try:
        os.nice(19 - os.nice(0))
    except OSError:
        pass


def ricontrolla_tns(cartella, cfg, st):
    """Candidati 'da controllare': se ora TNS è configurato, li controllo."""
    if not S.marcatore_tns(cfg)[0]:
        return
    righe = S.leggi_candidati(cartella)
    cambiate = 0
    for r in righe:
        if r.get("tns") != "da controllare":
            continue
        try:
            nomi = S.cerca_tns(float(r["ra"]), float(r["dec"]), cfg)
        except Exception as e:                       # noqa: BLE001
            st.log(f"TNS non raggiungibile per il ricontrollo: {e}")
            return
        r["tns"] = ("GIÀ IN TNS: " + ", ".join(nomi)) if nomi else "non in TNS"
        cambiate += 1
        time.sleep(2)
    if cambiate:
        S.scrivi_candidati(cartella, righe)
        st.log(f"Ricontrollati su TNS {cambiate} candidati")


def ricontrolla_storiche(cartella, elenco, st):
    """1.5: i candidati già trovati vengono confrontati con gli elenchi Bright Supernovae 2008-2015."""
    if not elenco:
        return
    righe = S.leggi_candidati(cartella)
    cambiate = 0
    for r in righe:
        if r.get("tns", "").startswith("GIÀ"):
            continue
        nomi = S.cerca_storiche(float(r["ra"]), float(r["dec"]), elenco)
        if nomi:
            r["tns"] = "GIÀ NOTA: " + ", ".join(nomi)
            cambiate += 1
    if cambiate:
        S.scrivi_candidati(cartella, righe)
    st.log(f"Ricontrollo con gli elenchi Bright Supernovae: {cambiate} candidati già trovati risultano già noti")


def main(cartella):
    cartella = Path(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    abbassa_priorita()
    cfg = carica_config(cartella)
    ferma = threading.Event()

    def stop(*_):
        print("Arresto richiesto: finisco la galassia in corso…", flush=True)
        ferma.set()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    st = Stato(cartella)
    st.log(f"{S.NOME_PROGRAMMA} {S.VERSIONE} (servizio NAS) — {S.COPYRIGHT}")
    st.log(f"Cartella: {cartella} · fonti: {'Pan-STARRS ' if cfg['ps1'] else ''}{'ZTF' if cfg['ztf'] else ''} · "
           f"TNS: {S.marcatore_tns(cfg)[0] or 'non configurato (i candidati restano «da controllare»)'}")

    def pulsa():
        while not ferma.wait(60):
            st.aggiorna()
    threading.Thread(target=pulsa, daemon=True).start()

    while not ferma.is_set():
        try:
            st.aggiorna(stato="elenco delle galassie")
            galassie = S.elenco_galassie(cartella, cfg, st.log)
            ricontrolla_tns(cartella, cfg, st)
            if not cfg.get("_storiche"):
                elenco, mancanti = S.elenco_storico(cartella, st.log)
                cfg["_storiche"] = elenco
                st.log(f"Elenchi Bright Supernovae: {len(elenco)} oggetti" +
                       (f" (anni non scaricati: {mancanti}, riprovo al prossimo avvio)" if mancanti else ""))
                ricontrolla_storiche(cartella, elenco, st)
        except S.ReteAssente as e:
            st.aggiorna(stato="in attesa della rete", rete=False)
            st.log(f"Rete assente ({e}): riprovo tra 10 minuti")
            ferma.wait(600)
            continue
        except Exception:                            # noqa: BLE001
            st.log("ERRORE nell'elenco delle galassie:\n" + traceback.format_exc())
            ferma.wait(1800)
            continue
        pf = cartella / S.FILE_FATTE
        fatte = set(pf.read_text(encoding="utf-8").split()) if pf.exists() else set()
        da_fare = [g for g in galassie if g["pgc"] not in fatte]
        st.log(f"Galassie: {len(galassie)} · già fatte {len(fatte)} · da fare {len(da_fare)}")
        st.aggiorna(pagina=True, stato="ricerca", totale=len(galassie), fatte=len(fatte))
        t_avvio, n_sess = time.time(), 0
        for g in da_fare:
            if ferma.is_set():
                break
            # 1.4: se il container è stato chiuso 3 volte su questa galassia (memoria), la salto
            pc = cartella / "in_corso.txt"
            try:
                vecchio = pc.read_text(encoding="utf-8").split()
            except OSError:
                vecchio = []
            tentativi = int(vecchio[1]) + 1 if len(vecchio) == 2 and vecchio[0] == g["pgc"] else 1
            pc.write_text(f"{g['pgc']} {tentativi}", encoding="utf-8")
            if tentativi > 3:
                st.log(f"SALTO {g['nome']}: il servizio si è interrotto 3 volte su questa galassia (troppi dati?)")
                cand, ris = [], {"pgc": g["pgc"], "nome": g["nome"], "note": "saltata: interruzioni ripetute"}
            while tentativi <= 3 and not ferma.is_set():
                try:
                    cand, ris = S.analizza_galassia(g, cfg, st.log)
                    break
                except S.ReteAssente as e:
                    st.aggiorna(stato="in attesa della rete", rete=False)
                    st.log(f"Rete assente ({e}): riprovo {g['nome']} tra 10 minuti")
                    ferma.wait(600)
                except Exception as e:               # noqa: BLE001
                    st.log(f"ERRORE su {g['nome']}: {e}\n" + traceback.format_exc(limit=3))
                    cand, ris = [], {"pgc": g["pgc"], "nome": g["nome"], "note": f"errore: {e}"[:300]}
                    break
            if ferma.is_set():
                break
            for c in cand:
                cart = S.salva_candidato(c, g, cartella)
                S.aggiungi_csv(cartella / S.FILE_CANDIDATI, S.riga_candidato(c, g, cart.relative_to(cartella).as_posix()),
                               S.CAMPI_CANDIDATI)
                st.log(f"CANDIDATO {c['nome']} in {g['nome']} ({c['fonte']}, qualità {c['qualita']}, TNS: {S.stato_tns(c)})")
                st.d["candidati_sessione"] += 1
            S.aggiungi_csv(cartella / S.FILE_RIASSUNTO, dict(ris, data=datetime.now().strftime("%Y-%m-%d %H:%M")),
                           ["pgc", "nome", "ps1_ril", "ztf_righe", "grezzi", "candidati", "note", "data"])
            with open(pf, "a", encoding="utf-8") as f:
                f.write(g["pgc"] + "\n")
            if ris.get("ztf_saltato"):
                with open(cartella / "ztf_saltate.txt", "a", encoding="utf-8") as f:
                    f.write(g["pgc"] + "\n")
            try:
                (cartella / "in_corso.txt").unlink()
            except OSError:
                pass
            fatte.add(g["pgc"])
            n_sess += 1
            ora = n_sess / max(1e-6, (time.time() - t_avvio) / 3600)
            st.aggiorna(pagina=bool(cand) or n_sess % 10 == 0, stato="ricerca", rete=True, fatte=len(fatte),
                        ultima=g["nome"], galassie_ora=round(ora, 1), galassie_sessione=n_sess,
                        giorni_alla_fine=round((len(galassie) - len(fatte)) / max(ora, 0.01) / 24, 1))
        if ferma.is_set():
            break
        st.aggiorna(pagina=True, stato="giro completo")
        ore = float(cfg.get("ore_di_pausa_a_fine_giro", 168))
        st.log(f"Tutte le galassie esaminate. Pausa di {ore:g} ore (per estendere la ricerca aumenta vel_max "
               f"in sn_config.json, cancella galassie.csv e riavvia).")
        ferma.wait(ore * 3600)
    st.aggiorna(pagina=True, stato="fermo")
    try:
        st.p.unlink()
    except OSError:
        pass
    print("Servizio fermato.", flush=True)


# =============================================================================
# PROVA SENZA RETE
# =============================================================================
def prova():
    import tempfile
    import numpy as np
    d = Path(tempfile.mkdtemp(prefix="sn_prova_"))
    ok = True

    def v(c, testo):
        nonlocal ok
        print(("[ok] " if c else "[ERRORE] ") + testo)
        ok &= bool(c)

    rng = np.random.default_rng(1)
    gal = {"pgc": "99999", "nome": "NGC 9999", "ra": 150.0, "dec": 20.0, "v": 3000.0, "mod": 33.4, "raggio": 60.0}
    # --- Pan-STARRS simulato: notti osservate 2010-2014 in r e i ---
    notti = sorted(rng.choice(np.arange(55300, 56900), 40, replace=False))
    righe = []
    def det(oid, t, fid, m, ra, dec):
        fl = 3631 * 10 ** (-0.4 * m)
        righe.append({"objID": oid, "obsTime": str(t), "filterID": str(fid), "psfFlux": str(fl),
                      "psfFluxErr": str(fl * 0.03), "psfQfPerfect": "0.99", "ra": str(ra), "dec": str(dec)})
    for n in notti:
        for fid in (2, 3):
            det("STAR1", n + 0.3, fid, 18.0 + rng.normal(0, 0.02), 150.01, 20.005)   # stella sempre presente
    sn_t = [x for x in notti if 56000 <= x <= 56090]
    for k, n in enumerate(sn_t):
        for fid in (2, 3):
            det("SN1", n + 0.31, fid, 18.6 + 0.02 * (n - sn_t[0]), 150.004, 20.003)  # supernova
    det("NOISE", notti[3] + 0.3, 2, 21.9, 150.02, 20.01)                              # rumore isolato
    v(len(sn_t) >= 2, f"simulazione: la supernova cade in {len(sn_t)} notti osservate")
    c_ps1 = S.cerca_ps1(gal, righe)
    v(len(c_ps1) == 1 and c_ps1[0]["id_fonte"] == "SN1", "Pan-STARRS: trova la supernova e scarta stella e rumore")
    # --- ZTF simulato: galassia con supernova sopra ---
    t = np.sort(rng.uniform(58300, 60300, 600))
    base = 10 ** (-0.4 * (17.5 - 23.9))
    sn = np.where(t > 59000, 4 * base * np.exp(-(t - 59000) / 40.0) * (1 - np.exp(-(t - 59000) / 5.0)), 0)
    F = base + sn + rng.normal(0, 0.01 * base, t.size)
    zr = [{"oid": "777", "mjd": str(x), "mag": str(23.9 - 2.5 * np.log10(f)), "magerr": "0.01", "catflags": "0",
           "filtercode": "zr", "ra": "150.0001", "dec": "20.0001"} for x, f in zip(t, F)]
    tv = np.sort(rng.uniform(58300, 60300, 600))       # variabile periodica: deve essere scartata
    Fv = base * (1 + 0.5 * np.sin(2 * np.pi * tv / 37.0)) + rng.normal(0, 0.01 * base, tv.size)
    zr += [{"oid": "888", "mjd": str(x), "mag": str(23.9 - 2.5 * np.log10(f)), "magerr": "0.01", "catflags": "0",
            "filtercode": "zr", "ra": "150.01", "dec": "20.01"} for x, f in zip(tv, Fv)]
    c_ztf = S.cerca_ztf(gal, zr)
    v(len(c_ztf) == 1 and c_ztf[0]["id_fonte"] == "777", "ZTF: trova l'aumento di luce e scarta la variabile periodica")
    # --- controlli, schede, pagina ---
    cand = c_ps1 + c_ztf
    for c in cand:
        okc, _ = S.controlla(c, gal)
        v(okc, f"{c['fonte']}: magnitudine assoluta {c['m_ass']:.1f} accettata")
        c["gaia"], c["gaia_testo"] = S.giudica_gaia([])
        c["nome"] = S.nome_candidato(c["ra"], c["dec"])
        c["tns_nomi"] = None
        c["qualita"] = S.qualita(c)
    v(S.giudica_gaia([{"parallax_over_error": "12", "source_id": "1"}])[0] == "stella", "Gaia: riconosce una stella")
    c_finto = dict(c_ps1[0]); c_finto["picco_mag"] = 9.0
    v(not S.controlla(c_finto, gal)[0], "scarta una sorgente troppo luminosa per una supernova")
    for c in cand:
        cart = S.salva_candidato(c, gal, d, con_immagine=False)
        S.aggiungi_csv(d / S.FILE_CANDIDATI, S.riga_candidato(c, gal, cart.relative_to(d).as_posix()), S.CAMPI_CANDIDATI)
        testo = (cart / "tns_report.txt").read_text(encoding="utf-8")
        v("Discovery date (UT)" in testo and "Last non-detection" in testo and "NGC 9999" in testo,
          f"scheda TNS in inglese ({c['fonte']})")
        try:
            import matplotlib  # noqa: F401
            v((cart / "curva.png").exists(), "grafico della curva di luce")
        except ImportError:
            print("[--] matplotlib assente: grafico non provato")
    # --- dati VERI di SN 2012aw in M95 (Pan-STARRS DR2, scaricati il 7/11/2026) ---
    v(prova_2012aw(), "Pan-STARRS: ritrova SN 2012aw dai dati veri (722 giorni di rilevazioni)")
    # --- ZTF: due sorgenti vicine accese insieme = un solo evento, posizione incerta ---
    zr2 = []
    for oid, dra, amp in (("A", 0.0, 6.0), ("B", 0.0025, 2.0)):
        Fc = base + amp * base * np.exp(-np.maximum(t - 59000, 0) / 40.0) * (t > 59000) + rng.normal(0, 0.01 * base, t.size)
        zr2 += [{"oid": oid, "mjd": str(x), "mag": str(23.9 - 2.5 * np.log10(f)), "magerr": "0.01", "catflags": "0",
                 "filtercode": "zg", "ra": str(150.0 + dra), "dec": "20.0"} for x, f in zip(t, Fc)]
    c2 = S.cerca_ztf(gal, zr2)
    v(len(c2) == 1 and c2[0].get("contemporanei") == 1, "ZTF: due sorgenti vicine accese insieme diventano un evento «posizione incerta»")
    v(S.marcatore_tns({})[0] == "anonimo", "TNS: ricerca pubblica senza account")
    v(prova_ngc3109(), "Pan-STARRS: scarta i 2 falsi allarmi veri di NGC 3109 (misura corrotta + rumore al limite)")
    # falsi candidati veri del NAS (7-9/11): pezzi di galassie luminose
    falsi = {"Sombrero, pose discordi": [(56057.27445, "i", 13.926, .001), (56057.28740, "i", 14.867, .002), (56356.51598, "r", 17.625, .013)],
             "Sombrero, non si spegne": [(55251.548, "i", 17.328, .019), (55289.465, "i", 15.899, .004), (55654.493, "g", 17.897, .01), (56002.539, "i", 17.109, .006)],
             "NGC4631, nodo fisso": [(56029.0, "g", 15.681, .005), (56033.0, "g", 15.683, .005), (56388.0, "g", 15.650, .005)],
             "NGC5195, nucleo": [(55677.0, "g", 13.116, .002), (55677.01, "g", 12.989, .002), (56388.0, "g", 12.813, .002)]}
    v(all(not S.forma_da_supernova(sorted(pp))[0] for pp in falsi.values()), "scarta 4 tipi di falsi candidati veri (Sombrero, NGC4631, NGC5195)")
    pp = sorted((t, b, m, 0.01) for t, b, m, qf in SN2012AW if qf >= 0.85)
    v(S.forma_da_supernova(pp)[0], "SN 2012aw ha la forma di una supernova")
    v(len(S.leggi_csv("a,b,c\n1,2,3\n", colonne=["a", "c"])[0]) == 2, "lettura CSV con le sole colonne utili")
    # 1.5: elenco Bright Supernovae (riga vera del 2013) e confronto con il candidato vero di ESO440-011
    riga = ('11:48:45.78 -28:17:31.2 11.8127165 -28.292000 2013/11/27.320 ESO 440-G11 2.0W 5.0N Ic 16.2 '
            '<a href="J11484578-2817312.html">PSN J11484578-2817312</a>\n'
            '01:20:31.94 +12:03:12.2 01.3422055 +12.053389 2013/09/24.620 Anonymous 1.0E 5.0S Ia 17.9 [2013fo](x.html)\n')
    el = S.leggi_storiche(riga)
    v(len(el) == 2 and el[0][2] == "PSN J11484578-2817312" and el[1][2] == "SN 2013fo", "lettura dell'elenco Bright Supernovae")
    v(S.cerca_storiche(177.190702, -28.292049, el) == ["PSN J11484578-2817312 (2013)"], "ESO440-011: riconosciuta come PSN già nota")
    html = ('<tr><td>11:48:45.78</td><td>-28:17:31.2</td><td>11.8127165</td><td>-28.292000</td><td>2013/11/27.320</td>'
            '<td>ESO 440-G11</td><td align="center">2.0W 5.0N</td><td>Ic</td><td>16.2</td><td><a href="../sn2013/index.html'
            '#PSNJ11484578-2817312" target="_self">PSN J11484578-2817312</a></td><td></td></tr>\n')
    v(S.leggi_storiche(html) == [(11.8127165 * 15, -28.292, "PSN J11484578-2817312", "2013/11/27")],
      "lettura della tabella HTML vera di rochesterastronomy.org")
    # 1.5: periodo ZTF difettoso: tre sorgenti del cono si accendono insieme -> nessun candidato
    zr3 = []
    for oid, dra in (("C", 0.0), ("D", 0.01), ("E", -0.01)):
        Fc = base + 3 * base * np.exp(-np.maximum(t - 59190, 0) / 30.0) * (t > 59190) + rng.normal(0, 0.01 * base, t.size)
        zr3 += [{"oid": oid, "mjd": str(x), "mag": str(23.9 - 2.5 * np.log10(f)), "magerr": "0.01", "catflags": "0",
                 "filtercode": "zr", "ra": str(150.0 + dra), "dec": "20.0"} for x, f in zip(t, Fc)]
    v(S.cerca_ztf(gal, zr3) == [], "ZTF: scarta i periodi in cui si accendono anche le altre sorgenti del campo")
    righe_p = [{"fonte": "ZTF", "scoperta": f"2020-12-{10 + k:02d}"} for k in range(5)] + [{"fonte": "ZTF", "scoperta": "2021-06-01"}]
    S.segna_periodi_ztf(righe_p)
    v(all(r["_sospetto"] for r in righe_p[:5]) and not righe_p[5]["_sospetto"], "pagina: periodi ZTF affollati segnati come sospetti")
    S.scrivi_pagina(d, {"stato": "prova", "ora": "adesso"})
    v((d / S.FILE_PAGINA).exists() and "SNC J" in (d / S.FILE_PAGINA).read_text(encoding="utf-8"), "pagina risultati.html")
    v(S.nome_candidato(150.0, 20.0) == "SNC J100000.0+200000", "nome del candidato dalle coordinate")
    print(("PROVA SUPERATA: " if ok else "PROVA FALLITA: ") + str(d))
    return ok


# Rilevazioni Pan-STARRS DR2 vere nel punto di SN 2012aw (MJD, filtro, mag, qf) e notti osservate nel cono di 60".
SN2012AW = [(56014.3134, "i", 14.58, .50), (56014.3250, "i", 14.68, .59), (56016.4260, "g", 13.30, 1), (56016.4378, "g", 13.31, .99),
            (56083.2441, "y", 13.17, 1), (56083.2564, "y", 13.18, 1), (56270.6063, "z", 15.82, .87), (56270.6185, "z", 15.83, .98),
            (56288.5658, "z", 16.04, 1), (56288.5766, "z", 16.05, 1), (56354.4723, "r", 17.29, .98), (56354.4743, "r", 17.21, .92),
            (56354.4839, "r", 17.28, .99), (56354.4859, "r", 17.25, .96), (56354.4964, "i", 17.29, .94), (56354.4986, "i", 17.26, .99),
            (56354.5089, "i", 17.28, .97), (56354.5110, "i", 17.25, .99), (56357.3403, "g", 18.19, 1), (56357.3422, "g", 18.19, .69),
            (56357.3519, "g", 18.14, 1), (56357.3538, "g", 18.17, 1), (56407.3087, "y", 18.32, 1), (56407.3093, "y", 18.50, 1),
            (56407.3211, "y", 18.28, 1), (56407.3217, "y", 18.42, 1), (56439.2835, "z", 17.98, .84), (56630.6322, "z", 20.52, 1),
            (56736.4721, "r", 21.18, 1)]
NOTTI_M95 = {"g": "2010-02-14 2011-02-03 2011-02-04 2012-03-13 2012-03-30 2013-03-06",
             "i": "2010-02-23 2011-02-14 2012-03-28 2013-03-03 2014-02-10 2014-03-06 2015-02-01",
             "r": "2010-02-19 2011-02-03 2011-02-04 2011-02-05 2012-03-13 2013-03-03 2014-03-20",
             "y": "2010-12-31 2011-04-22 2012-01-02 2012-06-05 2012-12-23 2013-04-25 2013-05-24 2013-12-17",
             "z": "2011-01-02 2011-04-22 2012-01-02 2012-12-09 2012-12-27 2013-05-27 2013-12-04 2013-12-15 2015-01-13 2015-01-14 2015-01-15"}


def prova_2012aw():
    from datetime import date
    fid = {v: k for k, v in S.FILTRI_PS1.items()}
    righe = []
    for t, b, m, qf in SN2012AW:
        fl = 3631 * 10 ** (-0.4 * m)
        righe.append({"objID": "SN", "obsTime": str(t), "filterID": str(fid[b]), "psfFlux": str(fl), "psfFluxErr": str(fl / 100),
                      "psfQfPerfect": str(qf), "ra": "160.97400", "dec": "11.67164"})
    for b, testo in NOTTI_M95.items():                  # una stella del campo, vista in tutte le notti
        for g in testo.split():
            mjd = (date.fromisoformat(g) - date(1858, 11, 17)).days + 0.4
            fl = 3631 * 10 ** (-0.4 * 19.0)
            righe.append({"objID": "STELLA", "obsTime": str(mjd), "filterID": str(fid[b]), "psfFlux": str(fl),
                          "psfFluxErr": str(fl / 50), "psfQfPerfect": "1", "ra": "160.98", "dec": "11.68"})
    m95 = {"pgc": "32007", "nome": "M95", "ra": 160.9906, "dec": 11.7038, "v": 778.0, "mod": 30.0, "raggio": 222.0}
    c = S.cerca_ps1(m95, righe)
    sn = [x for x in c if x["id_fonte"] == "SN"]
    if not sn or len(c) != 1:
        return False
    x = sn[0]
    ok, _ = S.controlla(x, m95)
    print(f"     SN 2012aw: {x['notti']} notti, picco {x['picco_filtro']}={x['picco_mag']:.2f} (M={x['m_ass']:.1f}), "
          f"ultima non rilevazione {S.mjd_data(x['ultima_nd'], False)} (scoperta ufficiale 2012-03-16)")
    return ok and S.mjd_data(x["ultima_nd"], False) == "2012-03-13"


def prova_ngc3109():
    """I due falsi candidati trovati dal NAS il 7/11 in NGC 3109 (dati veri): devono essere scartati."""
    fid = {v: k for k, v in S.FILTRI_PS1.items()}
    righe = []
    for oid, misure in (("A", [(55957.44924, "i", 21.294), (55957.46194, "i", 5.791), (56641.61158, "z", 21.183),
                               (57051.46981, "i", 21.629), (57053.47946, "i", 21.871)]),
                        ("B", [(55957.44924, "i", 21.532), (55957.46194, "i", 5.441), (57053.50071, "i", 21.635)])):
        for t, b, m in misure:
            fl = 3631 * 10 ** (-0.4 * m)
            righe.append({"objID": oid, "obsTime": str(t), "filterID": str(fid[b]), "psfFlux": str(fl), "psfFluxErr": str(fl / 7),
                          "psfQfPerfect": "1", "ra": "150.7577", "dec": "-26.1303"})
    for n in (55300, 55600, 55955, 56300, 56641, 57051, 57053):       # notti osservate nel campo
        for b in ("i", "z"):
            fl = 3631 * 10 ** (-0.4 * 18.0)
            righe.append({"objID": "STELLA", "obsTime": str(n + 0.45), "filterID": str(fid[b]), "psfFlux": str(fl),
                          "psfFluxErr": str(fl / 50), "psfQfPerfect": "1", "ra": "150.76", "dec": "-26.12"})
    gal = {"pgc": "29128", "nome": "NGC3109", "ra": 150.781, "dec": -26.160, "v": 403.0, "mod": 25.56, "raggio": 600.0}
    return S.cerca_ps1(gal, righe) == []


# =============================================================================
# DIAGNOSI CON LA RETE (supernove note)
# =============================================================================
def diagnosi(cartella):
    cartella = Path(cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    cfg = carica_config(cartella) if (cartella / "sn_config.json").exists() else dict(CONFIG_PREDEFINITA)
    out = []

    def scrivi(s=""):
        print(s, flush=True)
        out.append(s)

    def passo(nome, f):
        t0 = time.time()
        try:
            r = f()
            scrivi(f"[SI] {nome} ({time.time() - t0:.1f} s): {r}")
            return True
        except Exception as e:                       # noqa: BLE001
            scrivi(f"[NO] {nome} ({time.time() - t0:.1f} s): {type(e).__name__}: {str(e)[:300]}")
            return False

    scrivi("=" * 72)
    scrivi(f"  SUPERNOVE {S.VERSIONE} - diagnosi con la rete      {S.COPYRIGHT}")
    scrivi("  " + datetime.now().strftime("%d/%m/%Y %H:%M"))
    scrivi("=" * 72)

    def leda():
        r = S.interroga_leda("objtype='G' and v>500 and v<1500 and de2000>-30 and logd25>1.5 "
                             "and al2000>=10.6 and al2000<10.9")
        g = [S.galassia_da_riga(x) for x in r]
        g = [x for x in g if x]
        colonne = list(r[0].keys()) if r else []
        return f"{len(g)} galassie (atteso: M95, M96, M105...): " + ", ".join(x["nome"] for x in g[:6]) + f" · colonne {colonne}"
    passo("HyperLEDA: galassie attorno a M95", leda)

    # SN 2012aw in M95 (tipo II, marzo 2012): vista da Pan-STARRS 3pi
    m95 = {"pgc": "32007", "nome": "NGC 3351 (M95)", "ra": 160.9906, "dec": 11.7038, "v": 778.0, "mod": 30.0, "raggio": 222.0}
    sn_ra, sn_dec = 160.97400, 11.67164
    trovati = {}

    def ps1():
        r = S.rilevazioni_ps1(sn_ra, sn_dec, 60)
        colonne = list(r[0].keys()) if r else []
        c = S.cerca_ps1(m95, r)
        vicini = [x for x in c if S.distanza_arcsec(x["ra"], x["dec"], sn_ra, sn_dec) < 3]
        trovati["ps1"] = vicini
        esito = "SN 2012aw RITROVATA" if vicini else "SN 2012aw NON ritrovata (PROBLEMA)"
        dett = ""
        if vicini:
            x = vicini[0]
            S.controlla(x, m95)
            dett = (f" (picco {x['picco_filtro']}={x['picco_mag']:.1f}, M={x['m_ass']:.1f}, {x['notti']} notti, non vista {x['nd_prima']}+{x['nd_dopo']} notti, "
                    f"ultima notte senza: {S.mjd_data(x['ultima_nd'], False) if x.get('ultima_nd') else '-'}, attesa 2012-03-13)")
        return f"{len(r)} rilevazioni, {len(c)} candidati nel cono · {esito}{dett} · colonne {colonne}"
    passo("Pan-STARRS DR2: rilevazioni attorno a SN 2012aw (M95)", ps1)

    # SN 2023ixf in M101 (tipo II, maggio 2023): ZTF
    m101 = {"pgc": "50063", "nome": "NGC 5457 (M101)", "ra": 210.8023, "dec": 54.3490, "v": 241.0, "mod": 29.1, "raggio": 864.0}
    x_ra, x_dec = 210.91067, 54.31165

    def ztf():
        r = S.curve_ztf(x_ra, x_dec, 15)
        colonne = list(r[0].keys())[:12] if r else []
        oid = {x.get("oid") for x in r}
        c = S.cerca_ztf(m101, r)
        vicini = [x for x in c if S.distanza_arcsec(x["ra"], x["dec"], x_ra, x_dec) < 3]
        trovati["ztf"] = vicini
        tns = []
        for x in c:
            try:
                tns.append(f"{S.distanza_arcsec(x['ra'], x['dec'], x_ra, x_dec):.0f}\" -> TNS {S.cerca_tns(x['ra'], x['dec'], cfg, 15)}"
                           f"{' (posizione incerta)' if x.get('contemporanei') else ''}")
            except Exception as e:               # noqa: BLE001
                tns.append(f"TNS non controllato: {e}")
        return (f"{len(r)} punti, {len(oid)} oggetti, {len(c)} candidati {tns} (atteso: 1 candidato, già in TNS come 2023ixf) · "
                f"colonne {colonne}")
    passo("ZTF DR (IRSA): curve di luce attorno a SN 2023ixf (M101)", ztf)

    def gaia():
        r = S.gaia_vicino(sn_ra, sn_dec, 2.0)
        return f"{len(r)} sorgenti entro 2\" · giudizio: {S.giudica_gaia(r)[0] or 'nessuna stella'}"
    passo("Gaia DR3: posizione di SN 2012aw", gaia)

    tipo = S.marcatore_tns(cfg)[0]
    if tipo:
        passo(f"TNS ({tipo}): SN 2012aw", lambda: f"nomi trovati: {S.cerca_tns(sn_ra, sn_dec, cfg)} (atteso 2012aw)")
    else:
        scrivi("[--] TNS: non configurato (manca ID e nome utente o bot in sn_config.json) - controllo saltato")

    def storiche():
        el = S.leggi_storiche(S.scarica(S.URL_STORICHE[0].format(anno=2013), 120, tentativi=1).decode("utf-8", "replace"))
        return f"{len(el)} oggetti nel 2013 · ESO440-011: {S.cerca_storiche(177.190702, -28.292049, el)} (atteso PSN J11484578-2817312)"
    passo("Elenco Bright Supernovae (rochesterastronomy.org)", storiche)

    def legacy():
        j = S.immagine_legacy(sn_ra, sn_dec)
        return f"immagine {len(j)} byte" if j else "nessuna immagine"
    passo("Legacy Survey: immagine della galassia", legacy)

    for k, gal in (("ps1", m95), ("ztf", m101)):
        for c in trovati.get(k, [])[:1]:
            S.controlla(c, gal)
            c["gaia"], c["gaia_testo"] = "", ""
            c["nome"] = S.nome_candidato(c["ra"], c["dec"])
            c["tns_nomi"] = None
            c["qualita"] = S.qualita(c)
            cart = S.salva_candidato(c, gal, cartella / "diagnosi")
            scrivi(f"     scheda di prova: {cart}")
    scrivi("-" * 72)
    scrivi("Copia questo risultato nella chat Supernove (o scrivi «fatto»).")
    try:
        (cartella / "diagnosi_risultato.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
        print(f"\nSalvato in: {cartella / 'diagnosi_risultato.txt'}")
    except OSError:
        pass


if __name__ == "__main__":
    if "--prova" in sys.argv:
        sys.exit(0 if prova() else 1)
    argomenti = [a for a in sys.argv[1:] if not a.startswith("-")]
    if "--diagnosi" in sys.argv:
        diagnosi(argomenti[0] if argomenti else Path(__file__).resolve().parent)
    else:
        main(argomenti[0] if argomenti else os.environ.get("SN_DATI", "/dati"))
