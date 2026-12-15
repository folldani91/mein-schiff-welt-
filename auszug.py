#!/usr/bin/env python3
"""Schneidet aus einem Regionspaket (.dat) nur die Gebiete um die Kreuzfahrthäfen heraus.
Ergebnis: gleiches Dateiformat, aber viel kleiner – zum Prüfen der Liegeplätze."""
import argparse, gzip, json, struct

HAEFEN = {  # Name: (Breite, Länge)
    'Hamburg': (53.54, 9.95), 'Bremerhaven': (53.56, 8.56), 'Cuxhaven': (53.87, 8.70), 'Helgoland': (54.18, 7.89),
    'Emden': (53.35, 7.19), 'Amsterdam': (52.38, 4.90), 'IJmuiden': (52.46, 4.60), 'Rotterdam': (51.905, 4.48),
    'Vlissingen': (51.44, 3.59), 'Zeebrugge': (51.33, 3.20), 'Antwerpen': (51.23, 4.40), 'Dünkirchen': (51.05, 2.36),
    'Esbjerg': (55.47, 8.45), 'Dover': (51.12, 1.33), 'Southampton': (50.90, -1.40), 'Portsmouth': (50.80, -1.10),
    'London (Tilbury)': (51.46, 0.36), 'Harwich': (51.95, 1.28), 'Newcastle': (55.01, -1.44), 'Edinburgh (Leith)': (55.98, -3.17),
    'Aberdeen': (57.145, -2.08), 'Invergordon': (57.69, -4.17), 'Greenock (Glasgow)': (55.95, -4.76), 'Liverpool': (53.41, -3.00),
    'Holyhead': (53.31, -4.63), 'Falmouth': (50.15, -5.06), 'Portland': (50.57, -2.44), 'Belfast': (54.62, -5.90),
    'Dublin': (53.35, -6.22), 'Cobh (Cork)': (51.85, -8.30), 'Galway': (53.27, -9.05), 'Le Havre': (49.48, 0.11),
    'Honfleur': (49.42, 0.23), 'Cherbourg': (49.65, -1.62), 'St. Peter Port (Guernsey)': (49.46, -2.53), 'Saint-Malo': (48.65, -2.02),
    'Kirkwall (Orkney)': (58.98, -2.96), 'Lerwick (Shetland)': (60.15, -1.14), 'Stornoway': (58.21, -6.38),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('quelle'); ap.add_argument('ziel')
    ap.add_argument('--rand', type=float, default=0.16, help='Grad Breite um jeden Hafen (Länge wird angepasst)')
    a = ap.parse_args()
    import math
    with open(a.quelle, 'rb') as f:
        if f.read(4) != b'MSFW':
            raise SystemExit('Keine MSFW-Datei')
        ver, L = struct.unpack('<II', f.read(8))
        H = json.loads(f.read(L))
        base = 12 + L

        def box_ok(b):
            for la, lo in HAEFEN.values():
                rl = a.rand / max(math.cos(math.radians(la)), 0.2)
                if b[0] <= lo + rl and b[2] >= lo - rl and b[1] <= la + a.rand and b[3] >= la - a.rand:
                    return True
            return False

        tiles = [t for t in H['tiles'] if box_ok(t['bbox'])]
        out = bytearray(); neu = []
        for t in tiles:
            t2 = dict(t)
            for k in ('h', 'coast', 'bld'):
                o, n = t[k]
                if n:
                    f.seek(base + o); blob = f.read(n)
                    t2[k] = [len(out), n]; out += blob
                else:
                    t2[k] = [0, 0]
            neu.append(t2)
        o, n = H['seamarks']
        f.seek(base + o); sm = json.loads(gzip.decompress(f.read(n)))
    def sm_ok(r):
        try:
            la, lo = float(r['lat']), float(r['lon'])
        except Exception:
            return False
        return any(abs(la - pla) <= a.rand and abs(lo - plo) <= a.rand / max(math.cos(math.radians(pla)), 0.2) for pla, plo in HAEFEN.values())
    sm = [r for r in sm if sm_ok(r)]
    smb = gzip.compress(json.dumps(sm, ensure_ascii=False, separators=(',', ':')).encode('utf-8'), 9)
    H2 = dict(H); H2['tiles'] = neu; H2['seamarks'] = [len(out), len(smb)]; H2['nSeamarks'] = len(sm)
    H2['name'] = H['name'] + ' (Hafen-Auszug)'; H2['auszug'] = True
    out += smb
    hb = json.dumps(H2, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    with open(a.ziel, 'wb') as g:
        g.write(b'MSFW'); g.write(struct.pack('<II', ver, len(hb))); g.write(hb); g.write(out)
    print('Auszug: %d von %d Kacheln, %d Gebäude, %d Seezeichen, %.1f MB' % (
        len(neu), len(H['tiles']), sum(t['nb'] for t in neu), len(sm), (12 + len(hb) + len(out)) / 1048576))


if __name__ == '__main__':
    main()
