"""
Prüft die fertigen Weltdaten-Pakete aus den Releases und schneidet handliche Stichproben heraus.

  python pruefe_weltdaten.py            -> out/pruefung/…  und  out/weltdaten_pruefung.zip

Für jedes Paket wird das neueste Release „weltdaten-<paket>-…“ geladen.
Große Blockpakete (Küste, Tiefen, Höhen, Verkehr, Tageswetter) werden auf die Gebiete rund um 30 Testhäfen gekürzt,
kleine Dateien werden vollständig übernommen. Dazu kommt ein Prüfbericht (pruefbericht.txt).
"""
import gzip, json, math, os, struct, subprocess, sys, time, zipfile
import numpy as np

OUT = 'out/pruefung'
IN = 'in'
MAX_GANZ = 20 * 1048576  # kleinere Dateien vollständig übernehmen

# Testhäfen quer über die Welt (Name, Breite, Länge)
TEST = [('Hamburg', 53.54, 9.97), ('Kiel', 54.32, 10.14), ('Bergen', 60.40, 5.32), ('Honningsvåg', 70.98, 25.97), ('Longyearbyen', 78.23, 15.60),
        ('Reykjavík', 64.15, -21.94), ('Southampton', 50.89, -1.40), ('Lissabon', 38.71, -9.13), ('Palma', 39.55, 2.63), ('Piräus', 37.94, 23.63),
        ('Istanbul', 41.03, 28.98), ('Dubai', 25.27, 55.28), ('Mumbai', 18.94, 72.84), ('Singapur', 1.26, 103.82), ('Hongkong', 22.30, 114.17),
        ('Yokohama', 35.45, 139.65), ('Sydney', -33.86, 151.21), ('Auckland', -36.84, 174.77), ('Papeete', -17.54, -149.57), ('Honolulu', 21.31, -157.87),
        ('Juneau', 58.30, -134.41), ('Vancouver', 49.29, -123.11), ('Los Angeles', 33.74, -118.27), ('Miami', 25.77, -80.17), ('Nassau', 25.08, -77.35),
        ('Bridgetown', 13.10, -59.63), ('Rio de Janeiro', -22.89, -43.18), ('Ushuaia', -54.81, -68.30), ('Kapstadt', -33.91, 18.43), ('Nuuk', 64.18, -51.72)]

PAKETE = {'grundkarte': 'welt_kueste.dat', 'tiefen': 'tiefen_welt.dat', 'hoehen': 'hoehen_welt.dat', 'verkehr': 'verkehr_welt.dat',
          'haefen': 'welthaefen.json', 'seezeichen': 'seezeichen_welt.json.gz', 'hindernisse': 'hindernisse_welt.json.gz', 'landmarken': 'landmarken.json.gz',
          'klima': 'klima_welt.dat', 'wetter_tage': 'wetter_tage.dat', 'zeitzonen': 'zeitzonen.dat', 'feiertage': 'feiertage.json',
          'landbedeckung': 'landbedeckung.dat', 'gebaeude': 'gebaeude.dat', 'nachtlichter': 'nachtlichter.dat', 'gezeiten': 'gezeiten.dat',
          'meereis': 'meereis.dat', 'umweltzonen': 'umweltzonen.dat', 'wale': 'wale.json.gz', 'seegebiete': 'seegebiete.json',
          'wasserfarbe': 'wasserfarbe.dat', 'offshore': 'offshore.json.gz', 'ortsnamen': 'ortsnamen.json.gz', 'stuerme': 'stuerme.json.gz', 'himmel': 'himmel.dat',
          'kabel': 'kabel.json.gz', 'schiffstypen': 'schiffstypen.dat', 'magnetfeld': 'magnetfeld.json.gz', 'krankenhaeuser': 'krankenhaeuser.json.gz',
          'flughaefen': 'flughaefen.json.gz', 'lng_bunker': 'lng_bunker.json'}
EIN_GRAD = ('MSFL', 'MSFE', 'MSFC', 'MSFB')
LC_NAMEN = {1: 'Wald', 2: 'Gebüsch', 3: 'Gras', 4: 'Acker', 5: 'Siedlung', 6: 'kahl', 7: 'Eis', 8: 'Wasser', 9: 'Feucht', 10: 'Mangrove', 11: 'Moos'}

BERICHT = []


def b(*a):
    z = ' '.join(str(x) for x in a)
    print(z, flush=True)
    BERICHT.append(z)


def holen(paket, datei):
    try:
        tags = json.loads(subprocess.run(['gh', 'release', 'list', '--limit', '300', '--json', 'tagName,createdAt'], capture_output=True, text=True, check=True).stdout)
    except Exception as e:
        b('  Release-Liste nicht lesbar:', e)
        return None
    t = sorted([x for x in tags if x['tagName'].startswith('weltdaten-%s-' % paket)], key=lambda x: x['createdAt'])
    if not t:
        return None
    tag = t[-1]['tagName']
    os.makedirs(IN, exist_ok=True)
    r = subprocess.run(['gh', 'release', 'download', tag, '-p', datei, '-D', IN, '--clobber'], capture_output=True, text=True)
    p = os.path.join(IN, datei)
    if r.returncode != 0 or not os.path.exists(p):
        b('  Download fehlgeschlagen:', r.stderr.strip()[:200])
        return None
    b('  Release', tag, '–', round(os.path.getsize(p) / 1048576, 1), 'MB')
    return p


def lies_paket(p):
    with open(p, 'rb') as f:
        k = f.read(12)
        mag = k[:4].decode('latin-1')
        L = struct.unpack('<I', k[8:12])[0]
        H = json.loads(f.read(L))
    return mag, H, 12 + L


def blob(p, base, e):
    with open(p, 'rb') as f:
        f.seek(base + e[0])
        return f.read(e[1])


def schreibe(p, mag, H, blobs):
    kb = json.dumps(H, separators=(',', ':'), ensure_ascii=False).encode()
    with open(p, 'wb') as f:
        f.write(mag.encode() + struct.pack('<II', 1, len(kb)) + kb + b''.join(blobs))


def schluessel(H, mag, la, lo, rand):
    """Blockschlüssel rund um einen Punkt."""
    out = set()
    if mag in EIN_GRAD:  # 1°-Blöcke, Schlüssel (Breite+90)_(Länge+180)
        for a in range(-rand, rand + 1):
            for c in range(-rand, rand + 1):
                out.add('%d_%d' % (math.floor(la) + a + 90, (math.floor(lo) + c + 180) % 360))
    else:  # 5°-Blöcke r_c
        B = H.get('block', 5)
        out.add('%d_%d' % (math.floor((la + 90) / B), math.floor((lo + 180) / B) % (360 // B)))
    return out


def stichprobe(paket, p, mag, H, base):
    keys = set()
    for _, la, lo in TEST:
        keys |= schluessel(H, mag, la, lo, 1 if mag in EIN_GRAD else 0)
    H2 = dict(H)
    blocks, blobs, pos = {}, [], 0
    for k in sorted(keys):
        e = H['blocks'].get(k)
        if not e:
            continue
        g = blob(p, base, e)
        blocks[k] = [pos, len(g)]
        blobs.append(g)
        pos += len(g)
    H2['blocks'] = blocks
    if 'land' in H:
        H2['land'] = [k for k in H['land'] if k in keys]
    H2['stichprobe'] = [t[0] for t in TEST]
    schreibe(os.path.join(OUT, os.path.basename(p)), mag, H2, blobs)
    b('  Stichprobe:', len(blocks), 'Blöcke rund um die Testhäfen,', round(pos / 1048576, 1), 'MB')


def pruefe_blockpaket(paket, p):
    mag, H, base = lies_paket(p)
    n = len(H.get('blocks', {}))
    b('  Kennung', mag, '·', n, 'Blöcke', '·', len(H.get('land', [])), 'reine Landblöcke' if 'land' in H else '', '· gebaut', H.get('built'))
    # Inhalt einiger Blöcke prüfen
    werte = []
    for _, la, lo in TEST:
        for k in schluessel(H, mag, la, lo, 0):
            e = H['blocks'].get(k)
            if not e:
                continue
            u = gzip.decompress(blob(p, base, e))
            if mag == 'MSFL':
                a = np.unpackbits(np.frombuffer(u, np.uint8), bitorder='little')
                werte.append(a.mean())
            elif mag in ('MSFV', 'MSFN'):
                werte.append(np.frombuffer(u, np.uint8).max())
            elif mag == 'MSFC':
                a = np.bincount(np.frombuffer(u, np.uint8), minlength=12)[1:]
                a[7] = 0
                werte.append(LC_NAMEN.get(int(a.argmax()) + 1, '?') if a.any() else 'Wasser')
            elif mag == 'MSFB':
                Z = H['zellen_pro_grad']
                a = np.frombuffer(u, np.uint8).reshape(3, Z, Z)
                werte.append('%d %% bebaut, bis %d m' % (round(a[0].max() / 2.5), a[2].max()))
            elif mag == 'MSFY':
                nt = len(H.get('typen', []))
                a = np.frombuffer(u, np.uint8).reshape(nt, -1)
                werte.append('/'.join(str(int(x)) for x in a.max(axis=1)))
            elif mag == 'MSFG':
                a = np.frombuffer(u, '<u2')[:1600]
                v = a[a < 65535]
                werte.append(round(float(v.max()) / 1000, 2) if v.size else 0)
            else:
                a = np.frombuffer(u, '<i2').astype(np.int64)
                Z = int(math.isqrt(a.size))
                a = np.cumsum(a.reshape(Z, Z), axis=1)
                werte.append(a.max())
    if werte:
        txt = {'MSFL': 'Landanteil je Testblock', 'MSFD': 'größte Tiefe (m) je Testblock', 'MSFE': 'größte Höhe (m) je Testblock', 'MSFV': 'stärkster Verkehr (0–255) je Testblock'}.get(mag, 'Werte')
        txt = {'MSFC': 'vorherrschende Landbedeckung je Testblock', 'MSFB': 'Bebauung je Testblock', 'MSFN': 'hellstes Licht (0–255) je Testblock',
               'MSFG': 'größte M2-Amplitude (m) je Testblock', 'MSFY': 'stärkster Verkehr je Typ (%s) je Testblock' % '/'.join(H.get('typen', []))}.get(mag, txt)
        b('  ' + txt + ':', ', '.join(str(round(float(w), 2)) if not isinstance(w, str) else w for w in werte[:30]))
    erwart = {'MSFL': (5000, 80000), 'MSFD': (1500, 2600), 'MSFE': (2000, 40000), 'MSFV': (500, 2600), 'MSFC': (3000, 8000), 'MSFB': (1500, 8000),
              'MSFN': (300, 2000), 'MSFG': (1500, 2600), 'MSFY': (500, 2600)}.get(mag)
    if erwart and not (erwart[0] <= n <= erwart[1]):
        b('  ⚠ Blockanzahl ungewöhnlich (erwartet etwa %d–%d)' % erwart)
    if os.path.getsize(p) > MAX_GANZ:
        stichprobe(paket, p, mag, H, base)
    else:
        os.replace(p, os.path.join(OUT, os.path.basename(p)))
        b('  vollständig übernommen')


def pruefe_klima(p):
    mag, H, base = lies_paket(p)
    for k, e in H['felder'].items():
        a = np.frombuffer(gzip.decompress(blob(p, base, e)), '<i2').astype(np.float64)
        a = a[a != -32768] / e[2]
        b('  %-8s Min %.1f · Mittel %.1f · Max %.1f %s' % (k, a.min(), a.mean(), a.max(), H.get('einheiten', {}).get(k, '')))
    os.replace(p, os.path.join(OUT, os.path.basename(p)))


def pruefe_wetter(p):
    mag, H, base = lies_paket(p)
    J = H['jahre']
    b('  Jahre:', ', '.join(J.keys()))
    y = sorted(J.keys())[-1]
    H2 = dict(H)
    blobs, pos, neu = [], 0, {}
    for nm, e in J[y].items():
        g = blob(p, base, e)
        a = np.frombuffer(gzip.decompress(g), '<i2').astype(np.float64) / 10
        b('  %s %s: %d Tage, Min %.1f, Max %.1f' % (y, nm, e[2], a[a > -3000].min(), a.max()))
        neu[nm] = [pos, len(g), e[2]]
        blobs.append(g)
        pos += len(g)
    if os.path.getsize(p) > MAX_GANZ:
        H2['jahre'] = {y: neu}
        H2['stichprobe'] = 'nur Jahr ' + y
        schreibe(os.path.join(OUT, os.path.basename(p)), mag, H2, blobs)
        b('  Stichprobe: nur Jahr', y)
    else:
        os.replace(p, os.path.join(OUT, os.path.basename(p)))


def pruefe_zeitzonen(p):
    mag, H, base = lies_paket(p)
    g = np.frombuffer(gzip.decompress(blob(p, base, H['raster'])), '<u2')
    Z = H['zellen_pro_grad']
    g = g.reshape(180 * Z, 360 * Z)
    b('  %d Zonen, Release %s' % (len(H['namen']) - 1, H.get('release')))
    for n, la, lo in TEST:
        i = g[int((la + 90) * Z), int((lo + 180) * Z) % (360 * Z)]
        b('    %-14s %s' % (n, H['namen'][i] if i else '– (keine Zone)'))
    os.replace(p, os.path.join(OUT, os.path.basename(p)))


def pruefe_meereis(p):
    mag, H, base = lies_paket(p)
    W, Hh, Z = H['breite'], H['hoehe'], H['zellen_pro_grad']
    for m in (2, 8):
        a = np.frombuffer(gzip.decompress(blob(p, base, H['monate'][m])), np.uint8).reshape(Hh, W)
        nord = a[Hh // 2:]
        sued = a[:Hh // 2]
        b('  %s: Eis (≥15 %%) Nordhalbkugel %d Zellen, Südhalbkugel %d Zellen' % (['', '', 'März', '', '', '', '', '', 'September'][m], int(((nord >= 15) & (nord <= 100)).sum()), int(((sued >= 15) & (sued <= 100)).sum())))
    for n, la, lo in TEST:
        if abs(la) > 55:
            y, x = int((la + 90) * Z), int((lo + 180) * Z) % W
            a3 = np.frombuffer(gzip.decompress(blob(p, base, H['monate'][2])), np.uint8).reshape(Hh, W)
            b('    %-14s März: %s' % (n, 'Land' if a3[y, x] == 255 else '%d %% Eis' % a3[y, x]))
    b('  %d Eisberggebiete' % len(H.get('eisberge', [])))
    os.replace(p, os.path.join(OUT, os.path.basename(p)))


def pruefe_umweltzonen(p):
    mag, H, base = lies_paket(p)
    W, Hh, Z = H['breite'], H['hoehe'], H['zellen_pro_grad']
    e = np.frombuffer(gzip.decompress(blob(p, base, H['ebenen']['eca'])), np.uint8).reshape(Hh, W)
    m = np.frombuffer(gzip.decompress(blob(p, base, H['ebenen']['mpa'])), np.uint8).reshape(Hh, W)
    for z in H['eca']:
        b('  %s: %d Zellen' % (z[1], int((e == z[0]).sum())))
    b('  Meeresschutzgebiete: %d Zellen' % int(m.sum()))
    namen = {z[0]: z[1] for z in H['eca']}
    for n, la, lo in [('Kieler Bucht', 54.5, 10.3), ('Nordsee', 55.0, 4.0), ('Ärmelkanal', 50.2, -1.0), ('Biskaya', 45.5, -5.0), ('Mittelmeer', 38.0, 5.0),
                      ('Miami vor der Küste', 25.7, -79.9), ('Bahamas', 25.0, -77.4), ('Puerto Rico', 18.6, -66.1), ('Hawaii', 21.0, -158.2), ('Juneau', 58.2, -134.6), ('Rotes Meer', 22.0, 38.0)]:
        y, x = int((la + 90) * Z), int((lo + 180) * Z)
        b('    %-20s %s%s' % (n, namen.get(int(e[y, x]), 'keine ECA'), ', Schutzgebiet' if m[y, x] else ''))
    b('  %d Walschutzgebiete, %d PSSA' % (len(H['walschutz']), len(H['pssa'])))
    os.replace(p, os.path.join(OUT, os.path.basename(p)))


def pruefe_monatsraster(p, paket):
    mag, H, base = lies_paket(p)
    if paket == 'wasserfarbe':
        W, Hh, Z = H['breite'], H['hoehe'], H['zellen_pro_grad']
        for m in (0, 6):
            a = np.frombuffer(gzip.decompress(blob(p, base, H['monate'][m])), np.uint8).reshape(Hh, W)
            v = a[a < 255]
            b('  %s: %d Meereszellen mit Daten, Chlorophyll Median %.2f mg/m³' % (['Januar', '', '', '', '', '', 'Juli'][m], v.size, 10 ** (np.median(v) / 250 * 3.5 - 2) if v.size else 0))
        a = np.frombuffer(gzip.decompress(blob(p, base, H['monate'][6])), np.uint8).reshape(Hh, W)
        for n, la, lo in [('Ostsee', 55.5, 16.0), ('Nordsee', 55.0, 3.0), ('Karibik', 15.0, -70.0), ('Mittelmeer', 35.0, 18.0), ('Sargassosee', 28.0, -60.0), ('Rotes Meer', 22.0, 38.0)]:
            q = a[int((la + 90) * Z), int((lo + 180) * Z)]
            b('    %-12s Juli: %s' % (n, 'keine Daten' if q == 255 else '%.2f mg/m³' % (10 ** (q / 250 * 3.5 - 2))))
    else:
        for k, e in H['felder'].items():
            a = np.frombuffer(gzip.decompress(blob(p, base, e)), np.uint8).reshape(12, 180, 360)
            v = a[a < 255]
            b('  %-9s Min %d · Mittel %.1f · Max %d' % (k, v.min(), v.mean(), v.max()))
        for n, la, lo in [('Neufundland', 46.5, -50.0), ('Ärmelkanal', 50.0, -2.0), ('Karibik', 15.0, -70.0), ('Singapur', 1.2, 103.8)]:
            i, k = int(la + 90), int(lo + 180)
            z = {kk: np.frombuffer(gzip.decompress(blob(p, base, e)), np.uint8).reshape(12, 180, 360)[6, i, k] for kk, e in H['felder'].items()}
            b('    %-12s Juli: %s' % (n, ', '.join('%s %d' % kv for kv in z.items())))
    os.replace(p, os.path.join(OUT, os.path.basename(p)))


def lies_json(p):
    raw = open(p, 'rb').read()
    if raw[:2] == b'\x1f\x8b':
        raw = gzip.decompress(raw)
    return json.loads(raw)


def nahe(la, lo, pla, plo, r=1.0):
    return abs(la - pla) <= r and abs(lo - plo) <= r / max(0.2, math.cos(math.radians(pla)))


def pruefe_json(paket, p):
    J = lies_json(p)
    if paket == 'haefen':
        L = J['haefen']
        b('  %d Häfen' % len(L))
        for n, la, lo in TEST:
            best = min(L, key=lambda h: (h['la'] - la) ** 2 + ((h['lo'] - lo) * math.cos(math.radians(la))) ** 2)
            d = math.hypot(best['la'] - la, (best['lo'] - lo) * math.cos(math.radians(la))) * 60
            b('    %-14s → %s (%s), %.1f sm%s' % (n, best.get('n'), best.get('c'), d, '' if d < 15 else '  ⚠ weit entfernt'))
    elif paket == 'feiertage':
        b('  %d Hafenpunkte, %d Länder' % (len(J['haefen']), len(J['feiertage'])))
        for cc in ('DE', 'NO', 'ES', 'US', 'JP', 'AU'):
            f = J['feiertage'].get(cc, {})
            b('    %s: %d Feiertage, z. B. %s' % (cc, len(f), ', '.join('%s %s' % kv for kv in list(f.items())[:2])))
    elif paket == 'seezeichen':
        b('  %d Leuchtfeuer, %d Linien, %d Flächen' % (len(J['feuer']), len(J['linien']), len(J['flaechen'])))
        for n, la, lo in TEST[:12]:
            b('    %-14s %d Feuer im Umkreis' % (n, sum(1 for f in J['feuer'] if nahe(f[0], f[1], la, lo))))
    elif paket == 'hindernisse':
        b('  %d Wracks/Felsen/Hindernisse, %d Riffe, %d Lotsenpunkte' % (len(J['punkte']), len(J['riffe']), len(J['lotsen'])))
    elif paket == 'wale':
        for art, a in J['arten'].items():
            z = a['z']
            top = sorted(z.items(), key=lambda kv: -sum(kv[1]))[:2]
            b('    %-16s %6d Sichtungen in %4d Feldern, meist bei %s' % (art, sum(sum(v) for v in z.values()), len(z),
                                                                         ' / '.join('%d°%s %d°%s' % (abs(int(k.split('_')[0]) - 90), 'N' if int(k.split('_')[0]) >= 90 else 'S',
                                                                                                     abs(int(k.split('_')[1]) - 180), 'O' if int(k.split('_')[1]) >= 180 else 'W') for k, _ in top)))
    elif paket == 'offshore':
        L = J['bauwerke']
        b('  %d Bauwerke: %d Windparks, %d Plattformen (EMODnet %d, Wikidata %d)' % (len(L), sum(1 for x in L if x[2] == 'wind'), sum(1 for x in L if x[2] != 'wind'),
                                                                                sum(1 for x in L if x[6] == 'emodnet'), sum(1 for x in L if x[6] == 'wd')))
        b('    Nordsee/Ostsee z. B.: ' + ', '.join(x[3] for x in L if 50 < x[0] < 58 and 0 < x[1] < 15 and x[2] == 'wind')[:300])
    elif paket == 'ortsnamen':
        L = J['orte']
        b('  %d Orte' % len(L))
        for n, la, lo in TEST[:10]:
            best = min(L, key=lambda o: (o[0] - la) ** 2 + ((o[1] - lo) * math.cos(math.radians(la))) ** 2)
            b('    %-14s → %s (%d Einw.)' % (n, best[2], best[3]))
    elif paket == 'stuerme':
        L = J['stuerme']
        from collections import Counter
        b('  %d Stürme seit 1980, Becken: %s' % (len(L), dict(Counter(x[1] for x in L))))
        b('    2017 z. B.: ' + ', '.join('%s (%d kn)' % (x[0], x[4]) for x in L if x[2] == 2017 and x[4] >= 100)[:300])
    elif paket == 'kabel':
        from collections import Counter
        b('  %d Linien: %s' % (len(J['linien']), dict(Counter(x[0] for x in J['linien']))))
    elif paket == 'magnetfeld':
        D = J['missweisung_zehntelgrad']
        M = J['magn_breite_zehntelgrad']
        b('  Epoche %s, Pol %s' % (J['epoche'], J['pol']))
        for n, la, lo, soll in [('Kiel', 54.3, 10.1, '+4,5'), ('New York', 40.7, -74.0, '−12,8'), ('Kapstadt', -33.9, 18.4, '−25,8'), ('Tromsø', 69.6, 19.0, '+10,9'),
                                ('Sydney', -33.9, 151.2, '+12,8'), ('Reykjavík', 64.1, -21.9, '−11,5'), ('Singapur', 1.3, 103.8, '+0,1')]:
            i = int(la + 90) * 360 + int(lo + 180)
            b('    %-10s Missweisung %+.1f° (Richtwert 2025 ca. %s°), magn. Breite %.1f°' % (n, D[i] / 10, soll, M[i] / 10))
    elif paket == 'krankenhaeuser':
        L = J['krankenhaeuser']
        b('  %d Krankenhäuser' % len(L))
        for n, la, lo in TEST[:10]:
            K = [k for k in L if nahe(k[0], k[1], la, lo, 0.3)]
            b('    %-14s %d, z. B. %s' % (n, len(K), ', '.join(k[2] for k in K[:2])))
    elif paket == 'flughaefen':
        L = J['flughaefen']
        b('  %d Einträge (%d groß, %d mittel, %d Klinik-Landeplätze)' % (len(L), sum(1 for x in L if x[4] == 'G'), sum(1 for x in L if x[4] == 'M'), sum(1 for x in L if x[4] == 'H')))
        for n, la, lo in TEST[:8]:
            best = min((x for x in L if x[4] != 'H'), key=lambda o: (o[0] - la) ** 2 + ((o[1] - lo) * math.cos(math.radians(la))) ** 2)
            b('    %-14s → %s %s' % (n, best[2], best[3]))
    elif paket == 'lng_bunker':
        b('  %d LNG-Bunkerhäfen' % len(J['haefen']))
    elif paket == 'seegebiete':
        b('  %d NAVAREA-Felder, %d Seenotleitstellen, %d Gefahrengebiete' % (len(J['navareas']), len(J['mrcc']), len(J['gefahren'])))
    elif paket == 'landmarken':
        b('  %d Landmarken' % len(J['landmarken']))
        for n, la, lo in TEST[:12]:
            L = [l for l in J['landmarken'] if nahe(l[0], l[1], la, lo, 0.3)]
            b('    %-14s %d, z. B. %s' % (n, len(L), ', '.join(l[3] for l in L[:3] if l[3])))
    if os.path.getsize(p) > MAX_GANZ and paket in ('seezeichen', 'hindernisse', 'landmarken'):
        def filt(lst, ll=lambda x: (x[0], x[1])):
            return [x for x in lst if any(nahe(*ll(x), la, lo) for _, la, lo in TEST)]
        if paket == 'seezeichen':
            J['feuer'] = filt(J['feuer'])
            J['linien'] = [x for x in J['linien'] if any(nahe(x[2][0][0], x[2][0][1], la, lo) for _, la, lo in TEST)]
            J['flaechen'] = [x for x in J['flaechen'] if any(nahe(x[2][0][0], x[2][0][1], la, lo) for _, la, lo in TEST)]
        elif paket == 'hindernisse':
            J['punkte'] = filt(J['punkte'])
            J['lotsen'] = filt(J['lotsen'])
            J['riffe'] = [g for g in J['riffe'] if any(nahe(g[0][0], g[0][1], la, lo) for _, la, lo in TEST)]
        else:
            J['landmarken'] = filt(J['landmarken'])
        J['stichprobe'] = True
        with gzip.open(os.path.join(OUT, os.path.basename(p)), 'wt', encoding='utf-8') as f:
            json.dump(J, f, ensure_ascii=False, separators=(',', ':'))
        b('  Stichprobe rund um die Testhäfen gespeichert')
    else:
        os.replace(p, os.path.join(OUT, os.path.basename(p)))


def main():
    os.makedirs(OUT, exist_ok=True)
    b('Prüfbericht Weltdaten –', time.strftime('%d.%m.%Y %H:%M UTC', time.gmtime()))
    for paket, datei in PAKETE.items():
        b('')
        b('■', paket, '(' + datei + ')')
        p = holen(paket, datei)
        if not p:
            b('  – noch nicht gebaut')
            continue
        try:
            if paket in ('grundkarte', 'tiefen', 'hoehen', 'verkehr', 'landbedeckung', 'gebaeude', 'nachtlichter', 'gezeiten', 'schiffstypen'):
                pruefe_blockpaket(paket, p)
            elif paket == 'klima':
                pruefe_klima(p)
            elif paket == 'wetter_tage':
                pruefe_wetter(p)
            elif paket in ('wasserfarbe', 'himmel'):
                pruefe_monatsraster(p, paket)
            elif paket == 'meereis':
                pruefe_meereis(p)
            elif paket == 'umweltzonen':
                pruefe_umweltzonen(p)
            elif paket == 'zeitzonen':
                pruefe_zeitzonen(p)
            else:
                pruefe_json(paket, p)
        except Exception as e:
            b('  ⚠ Fehler beim Prüfen:', repr(e)[:300])
    open(os.path.join(OUT, 'pruefbericht.txt'), 'w', encoding='utf-8-sig').write('\n'.join(BERICHT) + '\n')
    with zipfile.ZipFile('out/weltdaten_pruefung.zip', 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(OUT)):
            z.write(os.path.join(OUT, f), f)
    b('')
    b('Fertig: weltdaten_pruefung.zip', round(os.path.getsize('out/weltdaten_pruefung.zip') / 1048576, 1), 'MB')


if __name__ == '__main__':
    main()
