"""Bündelt die neuesten Pakete aus den Releases zu ZIP-Dateien (je höchstens 1,9 GB) und lädt sie als ein Release hoch.

  python buendeln.py neu|alle|welt|weltdaten|<region> <tag>
    neu       = die Regionen aus regionen-neu.json
    alle      = alle gebauten Regionen (welt-<region>-<lauf>)
    weltdaten = alle Weltdaten-Pakete (weltdaten-<paket>-<lauf>)
    welt      = alle Regionen und alle Weltdaten-Pakete
"""
import json, os, re, subprocess, sys, zipfile

GRENZE = 1900 * 1048576
ARBEIT = '/mnt/buendel' if os.access('/mnt', os.W_OK) else 'buendel'


def gh(*a, ok=True):
    r = subprocess.run(['gh', *a], capture_output=True, text=True)
    if ok and r.returncode != 0:
        print('gh', *a, 'Fehler:', r.stderr.strip()[:300], flush=True)
    return r


def main():
    was, tag = sys.argv[1].strip().lower(), sys.argv[2]  # iPad schreibt den ersten Buchstaben oft groß
    rel = json.loads(gh('release', 'list', '--limit', '500', '--json', 'tagName,createdAt').stdout or '[]')
    neueste = {}
    for r in sorted(rel, key=lambda x: x['createdAt']):
        m = re.match(r'^(welt|weltdaten)-(.+)-(\d+)$', r['tagName'])
        if m:
            neueste[(m.group(1), m.group(2))] = r['tagName']
    if was == 'neu':
        wahl = [('welt', k) for k in json.load(open('regionen-neu.json'))]
    elif was == 'alle':
        wahl = [k for k in neueste if k[0] == 'welt']
    elif was == 'weltdaten':
        wahl = [k for k in neueste if k[0] == 'weltdaten']
    elif was == 'welt':
        wahl = list(neueste)
    else:  # ein Name oder mehrere, durch Komma oder Leerzeichen getrennt
        wahl = [('weltdaten' if ('weltdaten', x) in neueste and ('welt', x) not in neueste else 'welt', x) for x in re.split(r'[,\s]+', was) if x]
    os.makedirs(ARBEIT, exist_ok=True)
    gh('release', 'create', tag, '--title', 'Paket-Bündel %s' % was,
       '--notes', 'Alle gewählten Pakete in ZIP-Dateien. Auf dem iPad in der Dateien-App antippen – sie entpacken sich – und die .dat/.json-Dateien in den Ordner regionen/ legen.')
    teil, z, groesse, inhalt, bericht = 0, None, 0, [], []

    def abschliessen():
        nonlocal z, teil, groesse
        if z is None:
            return
        z.close()
        name = z.filename
        print('Lade hoch:', os.path.basename(name), round(os.path.getsize(name) / 1048576), 'MB', flush=True)
        gh('release', 'upload', tag, name, '--clobber')
        os.remove(name)
        z, groesse = None, 0

    for art, name in sorted(wahl):
        t = neueste.get((art, name))
        if not t:
            bericht.append('– %s: noch nicht gebaut' % name)
            continue
        d = os.path.join(ARBEIT, 'dl')
        os.makedirs(d, exist_ok=True)
        r = gh('release', 'download', t, '-D', d, '--clobber', '-p', '*.dat', '-p', '*.json', '-p', '*.json.gz')
        dateien = [f for f in os.listdir(d)]
        if not dateien:
            bericht.append('– %s: Download fehlgeschlagen' % name)
            continue
        for f in sorted(dateien):
            p = os.path.join(d, f)
            if f.endswith('.json') and art == 'welt':
                os.remove(p)  # Begleitdatei der Region nicht nötig
                continue
            s = os.path.getsize(p)
            if z is not None and groesse + s > GRENZE:
                abschliessen()
            if z is None:
                teil += 1
                z = zipfile.ZipFile(os.path.join(ARBEIT, 'pakete_%s_teil%d.zip' % (re.sub(r'[^a-z0-9_]+', '_', was.lower())[:40] or 'auswahl', teil)), 'w', zipfile.ZIP_STORED, allowZip64=True)
            z.write(p, f)
            groesse += s
            bericht.append('✔ %s (%s): %s, %d MB → Teil %d' % (name, t, f, s // 1048576, teil))
            print(bericht[-1], flush=True)
            os.remove(p)
    abschliessen()
    open('buendel_inhalt.txt', 'w', encoding='utf-8-sig').write('\n'.join(bericht) + '\n')
    gh('release', 'upload', tag, 'buendel_inhalt.txt', '--clobber')
    print('\n'.join(bericht))


if __name__ == '__main__':
    main()
