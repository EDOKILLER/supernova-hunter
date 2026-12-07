# Supernova Hunter

*Look for never-reported supernovae in Pan-STARRS1 and ZTF archives around nearby galaxies* — original Italian name: «Supernove»

A low-priority Docker service that goes through nearby galaxies (up to ~85 Mpc) one by one and looks for transients nobody has reported: sources seen for weeks or months in Pan-STARRS1 (2010–2014) and absent on the other nights, and single temporary brightenings in ZTF (since 2018). Candidates are checked for supernova-like luminosity at the galaxy's distance, Milky Way stars (Gaia), nuclear position, and duplicates on TNS and in the historical *Bright Supernovae* lists.

## Features

* Resumes from the last galaxy after a restart; waits and retries when the network is down
* Optional TNS bot/user credentials in the local config file (never in the code)
* Candidate folders with light curve, photometry CSV and a draft TNS report
* `servizio_sn.py --diagnosi` checks a known supernova end-to-end

## Tested on real data

* Version 1.4 rediscovered 26 known supernovae on its own (SN 2012aw, 2013dy, 2013df, 2011by, 2014G…).
* The full 1.5 run (8,267 galaxies up to ~85 Mpc, finished 2026-11-23) produced 2,550 candidates and rediscovered **185 known supernovae** in the right year. Most of the other candidates are artefacts; the share of real supernovae rises sharply with the number of nights of detection (7 % with ≥2 nights, 67 % with ≥5, 86 % with ≥6).

### Example: AT 2011kr

The first new transient found with this program: **[AT 2011kr](https://www.wis-tns.org/object/2011kr)** in PGC 16241, seen by Pan-STARRS1 on 7 nights in 2011–2012 (plateau then decline, M ≈ −14.3), reported to the Transient Name Server on 2026-12-07. Light curve, photometry and all the checks are in [`examples/AT2011kr`](examples/AT2011kr/).

> **Language note.** The interface is in **Italian** (large, adjustable text); plots, PDF/PNG cards and scientific output are in **English**. Code comments are in Italian. The original Italian guide is [`LEGGIMI.txt`](LEGGIMI.txt).

**Version:** 1.5 (2026-11-13). **Status:** **Experimental**: the 1.5 run is complete and found one new transient (AT 2011kr); candidates still need human checking before any report.

## Quick start

Requirements: Python 3.10+ (tested with Python 3.14 on Ubuntu) and Docker for the server part.

```bash
git clone https://github.com/EDOKILLER/supernova-hunter.git
cd supernova-hunter
python3 -m pip install -r requirements.txt

cd nas
python3 servizio_sn.py --prova      # offline self-test
python3 servizio_sn.py --diagnosi    # end-to-end check on a known supernova
# then deploy nas/docker-compose.yml
```

### Server / NAS part

The `nas/` folder runs in a `python:3.12` Docker container (tested on a UGREEN NAS with UGOS Docker, any Linux box works). Copy the files into the shared folder, edit the volume path in `nas/docker-compose.yml`, and deploy it; the container installs its libraries on first start and runs at the lowest CPU and disk priority. Step-by-step Italian instructions: `nas/LEGGIMI_NAS.txt`.

## Data sources and acknowledgements

Data are downloaded at run time from public services. If you publish results, please follow their acknowledgement policies:

* [Pan-STARRS1 surveys (via MAST)](https://outerspace.stsci.edu/display/PANSTARRS/)
* [Zwicky Transient Facility (via IRSA)](https://irsa.ipac.caltech.edu/Missions/ztf.html)
* [ESA Gaia archive](https://gea.esac.esa.int/archive/)
* [DESI Legacy Imaging Surveys](https://www.legacysurvey.org/) (images of the position today)
* [HyperLEDA](http://atlas.obs-hp.fr/hyperleda/) (galaxy list and distances)
* [NASA/IPAC Extragalactic Database](https://ned.ipac.caltech.edu/)
* [Transient Name Server](https://www.wis-tns.org/)
* [Bright Supernovae lists (D. W. Bishop)](https://www.rochesterastronomy.org/supernova.html)

This project is independent and not endorsed by any of these institutions.

## License

Code: [BSD 3-Clause](LICENSE) © 2026 Edoardo Battistel. You can use, modify and redistribute it, also commercially, as long as you keep the copyright notice; the author's name may not be used to promote derived works without permission. If you use it in research, see [`CITATION.cff`](CITATION.cff).

---
Part of a series of astronomy programs by Edoardo Battistel — see also [X-rays from Black Holes](https://github.com/EDOKILLER/x-rays-from-black-holes) and the other repositories on [this profile](https://github.com/EDOKILLER?tab=repositories).
