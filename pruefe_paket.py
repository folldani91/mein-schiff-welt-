#!/usr/bin/env python3
"""Prüft ein Regionspaket (.dat): Kopf, alle Datenblöcke, Wertebereiche."""
import gzip, json, struct, sys
import numpy as np


def pruefe(path):
    with open(path, 'rb') as f:
        if f.read(4) != b'MSFW':
            sys.exit('Keine MSFW-Datei')
        ver, hl = struct.unpack('<II', f.read(8))
        head = json.loads(f.read(hl).decode('utf-8'))
        base = 12 + hl
        data = f.read()
    print('Region', head['region'], '-', head['name'], '| Version', ver, '| Kacheln', len(head['tiles']))
    fehler = 0; hmin, hmax, nb = 1e9, -1e9, 0
    for t in head['tiles']:
        o, l = t['h']
        h = np.frombuffer(gzip.decompress(data[o:o + l]), dtype='<i2')
        if h.size != t['n'] * t['n']:
            print('FEHLER Größe', t['id']); fehler += 1; continue
        hmin = min(hmin, h.min() / 10); hmax = max(hmax, h.max() / 10)
        if t['coast'][1]:
            c = gzip.decompress(data[t['coast'][0]:t['coast'][0] + t['coast'][1]])
            nr = struct.unpack('<i', c[:4])[0]
            lens = struct.unpack('<%di' % nr, c[4:4 + 4 * nr]) if nr else []
            if len(c) != 4 + 4 * nr + 8 * sum(lens):
                print('FEHLER Küste', t['id']); fehler += 1
        if t['bld'][1]:
            b = np.frombuffer(gzip.decompress(data[t['bld'][0]:t['bld'][0] + t['bld'][1]]), dtype='<f4')
            if b.size != t['nb'] * 7:
                print('FEHLER Gebäude', t['id']); fehler += 1
            nb += t['nb']
    s = json.loads(gzip.decompress(data[head['seamarks'][0]:head['seamarks'][0] + head['seamarks'][1]]))
    print('Höhen %.1f m bis %.1f m | Gebäude %d | Seezeichen %d' % (hmin, hmax, nb, len(s)))
    print('OK' if not fehler else '%d Fehler' % fehler)
    return fehler


if __name__ == '__main__':
    sys.exit(1 if pruefe(sys.argv[1]) else 0)
