# Example result: AT 2011kr

The first new transient found by Supernova Hunter and reported to the IAU Transient Name Server.

**TNS page:** https://www.wis-tns.org/object/2011kr
Reported on 2026-12-07 by Edoardo Battistel (no reporting group); discovery data source: Pan-STARRS.

![Light curve and present-day image](light_curve.png)

## The object

| | |
|---|---|
| TNS name | AT 2011kr (type reported: PSN, possible supernova) |
| Internal name | SNC J045256.6-053232 |
| Position (J2000) | RA 04:52:56.61, Dec −05:32:32.8 (73.235895, −5.542456), error 0.3″ |
| Host galaxy | PGC 16241 (LEDA 16241), z = 0.01029 (v = 3085 km/s, HyperLEDA), offset 29.1″ |
| Pan-STARRS1 DR2 objID | 101340732358939435 |
| First detection | 2011-09-14 14:51:21 UT, y = 18.85 ± 0.09 (AB) |
| Last non-detection | 2010-12-30 08:37:17 UT, g (both g exposures of that night; limit ~22.0 = typical PS1 3π single-epoch depth, not measured) |
| Peak absolute magnitude | M ≈ −14.3 (y), at the HyperLEDA distance modulus 33.13 |

## Light curve

Pan-STARRS1 3π single-epoch detections (`photometry.csv`, AB magnitudes):

* y ≈ 18.8–18.9 roughly flat for ~30 days (2011-09-14 → 2011-10-13), z 18.87 on 2011-09-30
* r 19.63 / i 19.86 on 2011-12-02
* g 20.76 on 2012-01-07, g 21.83 on 2012-12-09
* not detected on 4 earlier and 19 later nights when the field was observed

A plateau followed by a steady decline is what a Type II supernova does; the low luminosity would make it a faint one. **No spectrum exists**, so the type is not certain, and the explosion date is only known to fall between January and September 2011.

## How it was found and checked

1. **Automatic search** (version 1.5, run on a NAS from 2026-11-07 to 2026-11-23): 8,267 nearby galaxies, 2,550 candidates. The same run rediscovered **185 known supernovae** in the right year, which is how the false-alarm rate was measured.
2. **Selection by number of nights.** Among Pan-STARRS candidates, the fraction that are known supernovae grows with the number of nights of detection: 7 % with ≥2 nights, 41 % with ≥4, 67 % with ≥5, 86 % with ≥6. AT 2011kr has 7 nights.
3. **Duplicates:** nothing within 10″ in TNS, in the CBAT/PSN pages or in the *Bright Supernovae* lists 2008–2015. The only transient known in the host, SN 2024qiw, lies ~40″ away and exploded 13 years later.
4. **Point source, not an artefact** (Pan-STARRS1 DR2 `Detection` table at MAST): `extNSigma` between −3.8 and +1.8 in all 13 detections (an extended blob or an optical ghost gives larger values), Kron/PSF flux ratio ~0.8–1.1, positions consistent within ~0.1″, pairs of exposures on the same night agree within 0.05 mag.
5. **Nothing underneath:** the Pan-STARRS stack at this position contains only the diluted transient itself (r 23.2, i 23.1, g 21.6, y 20.3); no source in Legacy Survey DR10 today and no Gaia DR3 source within 1.5″.

Not done: visual inspection of the individual Pan-STARRS warp images (the cutout server was not responding on the day of the report).

## Files

* `light_curve.png` — light curve made by the program, with the Legacy Survey DR10 image of the position today
* `photometry.csv` — the 12 Pan-STARRS1 detections used (MJD, filter, AB mag, error)
* `tns_report_draft.txt` — the draft report written by the program. The report actually sent to TNS also has the exact time of the last non-detection and the checks of points 4–5 in its remarks.

## Credits

Pan-STARRS1 Surveys (PS1) data from the Mikulski Archive for Space Telescopes (MAST); image from the DESI Legacy Imaging Surveys; distances from HyperLEDA; Gaia DR3 (ESA); Transient Name Server; *Bright Supernovae* lists by D. W. Bishop.
