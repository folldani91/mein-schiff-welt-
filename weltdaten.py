"""
Weltdaten für TUI Cruises Kapitän – baut weltweite Zusatzpakete für den Ordner regionen/.

  python weltdaten.py grundkarte   -> out/welt_kueste.dat      Landmaske der ganzen Welt (1/512°, ≈ 200 m)
  python weltdaten.py haefen       -> out/welthaefen.json      World Port Index (NGA Pub. 150)
  python weltdaten.py verkehr      -> out/verkehr_welt.dat     Schiffsverkehrsdichte (IMF/Weltbank, AIS 2015–2021)
  python weltdaten.py seezeichen   -> out/seezeichen_welt.json.gz  Leuchtfeuer, Verkehrstrennungsgebiete, Anker- und Sperrgebiete (OpenStreetMap)
  python weltdaten.py klima        -> out/klima_welt.dat       Monatsklima: Wind, Lufttemperatur, Wassertemperatur, Strömung, Seegang
  python weltdaten.py hindernisse  -> out/hindernisse_welt.json.gz  Wracks, Felsen, Unterwasserhindernisse, Riffe, Lotsenversetzpunkte (OpenStreetMap)
  python weltdaten.py wetter_tage  -> out/wetter_tage.dat      Tageswetter 2016–2025 (Wind, Lufttemperatur)
  python weltdaten.py landmarken   -> out/landmarken.json.gz   Landmarken rund um alle Häfen (OpenStreetMap)
  python weltdaten.py zeitzonen    -> out/zeitzonen.dat        Zeitzonen an Land und auf See
  python weltdaten.py feiertage    -> out/feiertage.json       Feiertage 2026–2035 der Hafenländer
  python weltdaten.py tiefen       -> out/tiefen_welt.dat      Wassertiefen weltweit (ETOPO 2022 / GEBCO, 1 Bogenminute)
  python weltdaten.py hoehen       -> out/hoehen_welt.dat      Küstenhöhen zwischen den Regionen (Copernicus DEM GLO-90, ≈ 460 m)
  python weltdaten.py landbedeckung -> out/landbedeckung.dat   Wald, Wiese, Acker, Siedlung, Fels, Schnee … an allen Küsten (ESA WorldCover)
  python weltdaten.py gebaeude     -> out/gebaeude.dat         Bebauungsdichte und Gebäudehöhen an den Küsten (GHSL)
  python weltdaten.py nachtlichter -> out/nachtlichter.dat     Lichter der Städte und Häfen bei Nacht (NASA Black Marble)
  python weltdaten.py gezeiten     -> out/gezeiten.dat         Ebbe und Flut weltweit, 8 Partialtiden (EOT20)
  python weltdaten.py meereis      -> out/meereis.dat          Meereis je Monat und Eisberggebiete (NOAA OISST)
  python weltdaten.py umweltzonen  -> out/umweltzonen.dat      ECA-Zonen, Meeresschutzgebiete, Walschutzgebiete, PSSA
  python weltdaten.py wale         -> out/wale.json.gz         Walsichtungen je Art, Gebiet und Monat (OBIS)
  python weltdaten.py seegebiete   -> out/seegebiete.json      NAVAREA, Seenotleitstellen, GMDSS-Seegebiete, Gefahrengebiete
  python weltdaten.py wasserfarbe  -> out/wasserfarbe.dat      Chlorophyll je Monat für die Wasserfarbe (NOAA CoastWatch)
  python weltdaten.py offshore     -> out/offshore.json.gz     Offshore-Windparks und Plattformen (Wikidata, EMODnet)
  python weltdaten.py ortsnamen    -> out/ortsnamen.json.gz    Orte ab 1000 Einwohnern (GeoNames)
  python weltdaten.py stuerme      -> out/stuerme.json.gz      Tropische Wirbelstürme seit 1980 (IBTrACS)
  python weltdaten.py himmel       -> out/himmel.dat           Bewölkung, Sonne, Gewitter, Nebel je Monat (NOAA PSL)
  python weltdaten.py kabel        -> out/kabel.json.gz        Seekabel (TeleGeography) und Pipelines (EMODnet)
  python weltdaten.py schiffstypen -> out/schiffstypen.dat     Verkehr nach Fracht, Tanker, Passagier, Fischerei, Freizeit (Weltbank)
  python weltdaten.py magnetfeld   -> out/magnetfeld.json.gz   Missweisung und magnetische Breite (IGRF)
  python weltdaten.py krankenhaeuser -> out/krankenhaeuser.json.gz  Krankenhäuser in Hafennähe (Wikidata)
  python weltdaten.py flughaefen   -> out/flughaefen.json.gz   Flughäfen und Klinik-Landeplätze (OurAirports)
  python weltdaten.py lng_bunker   -> out/lng_bunker.json      Häfen mit LNG-Bunkerung

Gemeinsames Paketformat (.dat):  4 Zeichen Kennung | uint32 Version | uint32 Kopflänge | JSON-Kopf | gzip-Blöcke
"""
import csv, gzip, io, json, math, os, re, struct, sys, time, urllib.error, urllib.parse, urllib.request, zipfile
import numpy as np

OUT = 'out'
CACHE = 'cache'
T0 = time.time()


def log(*a):
    print('%6.0fs' % (time.time() - T0), *a, flush=True)


def lade(url, ziel, versuche=4, min_bytes=1000, kopf=None):
    if os.path.exists(ziel) and os.path.getsize(ziel) >= min_bytes:
        return ziel
    os.makedirs(os.path.dirname(ziel) or '.', exist_ok=True)
    for v in range(versuche):
        try:
            log('Lade', url)
            req = urllib.request.Request(url, headers=kopf or {'User-Agent': 'mein-schiff-welt/1.0 (GitHub Actions)'})
            with urllib.request.urlopen(req, timeout=600) as r, open(ziel + '.teil', 'wb') as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
            if os.path.getsize(ziel + '.teil') < min_bytes:
                raise IOError('Datei zu klein')
            os.replace(ziel + '.teil', ziel)
            log('  ok,', round(os.path.getsize(ziel) / 1048576, 1), 'MB')
            return ziel
        except Exception as e:
            log('  Fehler:', e)
            time.sleep(15 * (v + 1))
    return None


def schreibe_paket(pfad, kennung, kopf, blobs):
    kb = json.dumps(kopf, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    with open(pfad, 'wb') as f:
        f.write(kennung.encode() + struct.pack('<II', 1, len(kb)) + kb)
        for b in blobs:
            f.write(b)
    log('Fertig:', pfad, round(os.path.getsize(pfad) / 1048576, 1), 'MB')


# ---------------------------------------------------------------- 1 · Grundkarte
def grundkarte():
    import shapely
    from pyogrio.raw import read as ogr_read
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    Z = 512
    z = lade('https://osmdata.openstreetmap.de/download/land-polygons-split-4326.zip', os.path.join(CACHE, 'land-polygons-split-4326.zip'), min_bytes=100_000_000)
    if not z:
        sys.exit('Land-Polygone nicht ladbar')
    with zipfile.ZipFile(z) as zf:
        shp = [n for n in zf.namelist() if n.endswith('.shp')][0]
    log('Lese Land-Polygone …')
    res = ogr_read('/vsizip/' + z + '/' + shp, read_geometry=True)
    geoms = shapely.from_wkb(res[2])
    tree = shapely.STRtree(geoms)
    log(len(geoms), 'Polygonteile')
    index, voll, blobs, pos = {}, [], [], 0
    for la in range(-90, 90):
        for lo in range(-180, 180):
            box = shapely.box(lo, la, lo + 1, la + 1)
            ids = tree.query(box, predicate='intersects')
            if len(ids) == 0:
                continue
            m = rasterize([(geoms[i], 1) for i in ids], out_shape=(Z, Z), transform=from_bounds(lo, la, lo + 1, la + 1, Z, Z), fill=0, dtype='uint8', all_touched=False)
            m = m[::-1, :]  # Süd -> Nord
            key = '%d_%d' % (la + 90, lo + 180)
            if m.all():
                voll.append(key)
                continue
            if not m.any():
                continue
            gz = gzip.compress(np.packbits(m, axis=1, bitorder='little').tobytes(), 9)
            index[key] = [pos, len(gz)]
            blobs.append(gz)
            pos += len(gz)
        if la % 10 == 0:
            log('Breite', la, '–', len(index), 'Küstenblöcke,', len(voll), 'Landblöcke,', round(pos / 1048576, 1), 'MB')
    schreibe_paket(os.path.join(OUT, 'welt_kueste.dat'), 'MSFL',
                   {'format': 'MSFL', 'name': 'Weltweite Küstenlinie', 'zellen_pro_grad': Z, 'blocks': index, 'land': voll,
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': ['OpenStreetMap-Mitwirkende (ODbL), osmdata.openstreetmap.de']}, blobs)


# ---------------------------------------------------------------- World Port Index laden (mehrere Wege)
BROWSER = {'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15',
           'Accept': 'text/csv,application/octet-stream,*/*;q=0.8', 'Accept-Language': 'de-DE,de;q=0.9,en;q=0.8', 'Referer': 'https://msi.nga.mil/Publications/WPI'}


def wpi_rows():
    """Liefert die Zeilen des World Port Index als Liste von Dicts (Spaltennamen wie in der NGA-CSV)."""
    def aus_csv(pfad):
        raw = open(pfad, 'rb').read()
        if raw[:200].lstrip().lower().startswith((b'<!doctype', b'<html')):
            return None
        try:
            txt = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            txt = raw.decode('latin-1')
        rows = list(csv.DictReader(io.StringIO(txt)))
        return rows if len(rows) > 1000 else None
    # 1. selbst hochgeladene Datei im Repo (falls der Download gesperrt ist)
    hier = os.path.dirname(os.path.abspath(__file__))
    for nm in ('UpdatedPub150.csv', 'updatedpub150.csv', 'wpi.csv'):
        for d in (hier, CACHE):
            pf = os.path.join(d, nm)
            if os.path.exists(pf):
                r = aus_csv(pf)
                if r:
                    log('World Port Index aus Datei', pf)
                    return r
    # 2. NGA direkt (mit Browser-Kennung) und Spiegel
    for i, u in enumerate(['https://msi.nga.mil/api/publications/download?key=16694622/SFH00000/UpdatedPub150.csv&type=download',
                           'https://msi.nga.mil/api/publications/download?type=view&key=16694622/SFH00000/UpdatedPub150.csv',
                           'https://ckan.rdas.live/dataset/ef461b79-7a50-4ffc-8327-31d71a690c6b/resource/23538e38-830f-4df1-b69d-4469fa6ee7af/download/updatedpub150.csv']):
        pf = lade(u, os.path.join(CACHE, 'wpi_%d.csv' % i), versuche=2, min_bytes=500_000, kopf=BROWSER)
        if pf:
            r = aus_csv(pf)
            if r:
                return r
    # 3. ArcGIS-Dienste mit dem World Port Index (Feldnamen über die Aliasse)
    for base in ['https://arcgis.netl.doe.gov/server/rest/services/Hosted/CCS_EJ_SJ_Data/FeatureServer/17',
                 'https://services2.arcgis.com/jUpNdisbWqRpMo35/ArcGIS/rest/services/WPI_Ports2017/FeatureServer/0']:
        try:
            rows, off = [], 0
            while True:
                q = base + '/query?' + urllib.parse.urlencode({'where': '1=1', 'outFields': '*', 'returnGeometry': 'true', 'outSR': '4326', 'f': 'json',
                                                             'resultOffset': off, 'resultRecordCount': 1000})
                j = json.loads(urllib.request.urlopen(urllib.request.Request(q, headers=BROWSER), timeout=120).read())
                al = j.get('fieldAliases') or {f['name']: f.get('alias') or f['name'] for f in j.get('fields', [])}
                fs = j.get('features', [])
                for f in fs:
                    a = f.get('attributes', {})
                    r = {(al.get(k) or k): ('' if v is None else str(v)) for k, v in a.items()}
                    g = f.get('geometry') or {}
                    if 'y' in g:
                        r.setdefault('Latitude', str(g['y']))
                        r.setdefault('Longitude', str(g['x']))
                    rows.append(r)
                if len(fs) < 1000 and not j.get('exceededTransferLimit'):
                    break
                off += len(fs)
            if len(rows) > 1000:
                log('World Port Index über ArcGIS:', base, len(rows), 'Einträge')
                return rows
        except Exception as e:
            log('  ArcGIS', base, 'Fehler:', e)
    sys.exit('World Port Index nicht ladbar – bitte UpdatedPub150.csv von https://msi.nga.mil/Publications/WPI im iPad-Browser laden und in den Hauptordner des Repos hochladen')


# ---------------------------------------------------------------- 2 · Welthäfen
KURZ = {'yes': 'Y', 'no': 'N', 'large': 'L', 'medium': 'M', 'small': 'S', 'very small': 'V', 'excellent': 'E', 'good': 'G', 'fair': 'F', 'poor': 'P', 'none': 'N'}


def haefen():
    rows = wpi_rows()
    log(len(rows), 'Einträge, Spalten:', list(rows[0].keys())[:12], '…')
    cols = list(rows[0].keys())

    def col(*teile):
        for c in cols:
            cl = c.lower().replace('_', ' ')
            if all(t in cl for t in teile):
                return c
        for c in cols:  # ArcGIS-Feldnamen ohne Leerzeichen
            cl = c.lower().replace('_', '').replace(' ', '')
            if all(t.replace(' ', '').replace('-', '') in cl for t in teile):
                return c
        return None

    def num(r, c):
        if not c:
            return None
        try:
            v = float(str(r.get(c, '')).strip().replace(',', '.'))
            return v if not math.isnan(v) else None
        except ValueError:
            return None

    def txt_(r, c):
        v = (r.get(c) or '').strip() if c else ''
        return v if v and v not in ('-', 'Unknown', 'U') else None

    C = {'name': col('main port name'), 'land': col('country'), 'lat': col('latitude'), 'lon': col('longitude'),
         'groesse': col('harbor size'), 'typ': col('harbor type'), 'kanal': col('channel depth'), 'anker': col('anchorage depth'),
         'pier': col('cargo pier depth'), 'laenge': col('maximum vessel length'), 'tiefgang': col('maximum vessel draft'),
         'tide': col('tidal range'), 'lotse': col('pilotage - compulsory'), 'schlepp': col('tugs - assistance'),
         'unlocode': col('un/locode'), 'wpi': col('world port index number'), 'gewaesser': col('world water body'),
         'schutz': col('shelter afforded'), 'quarantaene': col('quarantine - other')}
    log('Spaltenzuordnung:', C)
    out = []
    for r in rows:
        la, lo = num(r, C['lat']), num(r, C['lon'])
        if la is None or lo is None:
            continue
        e = {'n': txt_(r, C['name']), 'c': txt_(r, C['land']), 'la': round(la, 5), 'lo': round(lo, 5)}
        for k in ('groesse', 'typ', 'lotse', 'schlepp', 'unlocode', 'gewaesser', 'schutz'):
            v = txt_(r, C[k])
            if v:
                e[k] = KURZ.get(v.strip().lower(), v)
        for k in ('kanal', 'anker', 'pier', 'laenge', 'tiefgang', 'tide', 'wpi'):
            v = num(r, C[k])
            if v is not None and v > 0:
                e[k] = round(v, 1)
        out.append(e)
    os.makedirs(OUT, exist_ok=True)
    json.dump({'format': 'WPI', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'quelle': 'NGA World Port Index (Pub. 150), gemeinfrei',
               'haefen': out}, open(os.path.join(OUT, 'welthaefen.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(out), 'Häfen')


# ---------------------------------------------------------------- 3 · Verkehrsdichte
def verkehr():
    import rasterio
    from rasterio.windows import from_bounds
    from rasterio.enums import Resampling
    url = None
    try:
        api = 'https://datacatalogapi.worldbank.org/ddhxext/DatasetView?dataset_unique_id=0037580'
        j = json.loads(urllib.request.urlopen(urllib.request.Request(api, headers={'User-Agent': 'mein-schiff-welt/1.0'}), timeout=120).read())

        def such(o):
            if isinstance(o, dict):
                for v in o.values():
                    r = such(v)
                    if r:
                        return r
            elif isinstance(o, list):
                for v in o:
                    r = such(v)
                    if r:
                        return r
            elif isinstance(o, str) and o.startswith('http') and 'shipdensity_global' in o.lower() and o.lower().endswith('.zip'):
                return o
            return None
        url = such(j)
    except Exception as e:
        log('Weltbank-Katalog nicht lesbar:', e)
    kand = [u for u in [url, 'https://datacatalogfiles.worldbank.org/ddh-published/0037580/DR0045406/shipdensity_global.zip'] if u]
    z = None
    for u in kand:
        z = lade(u, os.path.join(CACHE, 'shipdensity_global.zip'), min_bytes=100_000_000)
        if z:
            break
    if not z:
        sys.exit('Verkehrsdichte nicht ladbar')
    # Raster einmal entpacken und in 5°-Streifen lesen (viel schneller als Fenster für Fenster aus der ZIP)
    with zipfile.ZipFile(z) as zf:
        name = [n for n in zf.namelist() if n.lower().endswith('.tif')][0]
        tif = os.path.join(CACHE, 'shipdensity.tif')
        if not os.path.exists(tif) or os.path.getsize(tif) < 1000:
            log('Entpacke', name)
            with zf.open(name) as q, open(tif + '.teil', 'wb') as f:
                while True:
                    b = q.read(1 << 24)
                    if not b:
                        break
                    f.write(b)
            os.replace(tif + '.teil', tif)
    Z, B = 40, 5  # 0,025° Zellen, 5°-Blöcke
    N = Z * B
    index, blobs, pos = {}, [], 0
    with rasterio.open(tif) as ds:
        log('Raster', ds.width, 'x', ds.height, ds.bounds, ds.res)
        for r in range(180 // B):
            s = -90 + r * B
            band_p = os.path.join(CACHE, 'vk_band_%02d.npz' % r)
            if os.path.exists(band_p):
                band = np.load(band_p)['q']
            else:
                if time.time() - T0 > 5.1 * 3600:
                    sys.exit('Zeitlimit erreicht – Zwischenstand gesichert, bitte „verkehr“ erneut starten (es geht dort weiter)')
                win = from_bounds(-180, s, 180, s + B, ds.transform)
                a = ds.read(1, window=win, out_shape=(N, 360 * Z), resampling=Resampling.average, boundless=True, fill_value=0).astype(np.float32)[::-1, :]
                a[~np.isfinite(a)] = 0
                a[a < 0] = 0
                band = np.clip(np.round(np.log10(1 + a) * 32), 0, 255).astype(np.uint8)  # logarithmisch, 0–255
                np.savez_compressed(band_p, q=band)
            for c in range(360 // B):
                q = band[:, c * N:(c + 1) * N]
                if not q.any():
                    continue
                gz = gzip.compress(np.ascontiguousarray(q).tobytes(), 9)
                index['%d_%d' % (r, c)] = [pos, len(gz)]
                blobs.append(gz)
                pos += len(gz)
            log('Breite', s, '–', len(index), 'Blöcke,', round(pos / 1048576, 1), 'MB')
    schreibe_paket(os.path.join(OUT, 'verkehr_welt.dat'), 'MSFV',
                   {'format': 'MSFV', 'name': 'Schiffsverkehrsdichte weltweit', 'zellen_pro_grad': Z, 'block': B, 'skala': 'Wert = 32*log10(1+AIS-Positionen)',
                    'blocks': index, 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                    'sources': ['IMF World Seaborne Trade Monitoring System / Weltbank: Global Shipping Traffic Density (CC BY 4.0)']}, blobs)


# ---------------------------------------------------------------- 4 · Seezeichen weltweit
OVERPASS = ['https://overpass-api.de/api/interpreter', 'https://overpass.kumi.systems/api/interpreter', 'https://maps.mail.ru/osm/tools/overpass/api/interpreter']


def overpass(q, name):
    ziel = os.path.join(CACHE, 'op_' + name + '.json')
    if os.path.exists(ziel):
        return json.load(open(ziel))
    for v in range(8):
        ep = OVERPASS[v % len(OVERPASS)]
        try:
            data = urllib.parse.urlencode({'data': q}).encode()
            req = urllib.request.Request(ep, data=data, headers={'User-Agent': 'mein-schiff-welt/1.0 (GitHub Actions)'})
            j = json.loads(urllib.request.urlopen(req, timeout=900).read())
            os.makedirs(CACHE, exist_ok=True)
            json.dump(j, open(ziel, 'w'))
            return j
        except Exception as e:
            log('  Overpass', ep, 'Fehler:', e)
            time.sleep(30 + 30 * v)
    log('  Feld', name, 'übersprungen')
    return {'elements': []}


def seezeichen():
    lights, linien, flaechen = [], [], []
    seen = set()
    FL = 'separation_zone|separation_boundary|separation_line|separation_lane|separation_roundabout|inshore_traffic_zone|anchorage|anchor_berth|restricted_area|precautionary_area|fairway|pilot_boarding'
    for la in range(-80, 90, 20):
        for lo in range(-180, 180, 30):
            bb = '%d,%d,%d,%d' % (la, lo, min(90, la + 20), lo + 30)
            q = ('[out:json][timeout:800];('
                 'node["seamark:type"="light_major"](%s);'
                 'node["seamark:type"~"^(lighthouse|light_vessel)$"](%s);'
                 'way["seamark:type"~"^(%s)$"](%s);'
                 'relation["seamark:type"~"^(%s)$"](%s);'
                 ');out tags geom qt;') % (bb, bb, FL, bb, FL, bb)
            j = overpass(q, '%d_%d' % (la, lo))
            for e in j.get('elements', []):
                k = (e['type'], e['id'])
                if k in seen:
                    continue
                seen.add(k)
                t = e.get('tags', {})
                st = t.get('seamark:type', '')
                if e['type'] == 'node':
                    ch = t.get('seamark:light:character') or t.get('seamark:light:1:character') or ''
                    per = t.get('seamark:light:period') or t.get('seamark:light:1:period') or ''
                    grp = t.get('seamark:light:group') or t.get('seamark:light:1:group') or ''
                    col = t.get('seamark:light:colour') or t.get('seamark:light:1:colour') or 'white'
                    rng = t.get('seamark:light:range') or t.get('seamark:light:1:range') or ''
                    kenn = (ch + ('(' + grp + ')' if grp else '') + (' ' + col[:1].upper() if col else '') + (' ' + per + 's' if per else '')).strip()
                    lights.append([round(e['lat'], 5), round(e['lon'], 5), kenn, col.split(';')[0], rng, (t.get('seamark:name') or t.get('name') or '')[:40]])
                else:
                    geo = []
                    if 'geometry' in e:
                        geo = [[round(p['lat'], 5), round(p['lon'], 5)] for p in e['geometry'] if p]
                    elif 'members' in e:
                        for m in e['members']:
                            if m.get('role') in ('outer', '') and 'geometry' in m:
                                geo += [[round(p['lat'], 5), round(p['lon'], 5)] for p in m['geometry'] if p]
                    if len(geo) < 2:
                        continue
                    nm = (t.get('seamark:name') or t.get('name') or '')[:40]
                    zu = geo[0] == geo[-1] and len(geo) > 3
                    (flaechen if zu or st in ('separation_zone', 'anchorage', 'restricted_area', 'precautionary_area', 'inshore_traffic_zone') else linien).append([st, nm, geo])
            log('Feld', bb, '–', len(lights), 'Feuer,', len(linien), 'Linien,', len(flaechen), 'Flächen')
            time.sleep(5)
    os.makedirs(OUT, exist_ok=True)
    d = {'format': 'MSFS', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'quelle': 'OpenStreetMap-Mitwirkende (ODbL)',
         'feuer': lights, 'linien': linien, 'flaechen': flaechen}
    with gzip.open(os.path.join(OUT, 'seezeichen_welt.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(lights), 'Feuer,', len(linien), 'Linien,', len(flaechen), 'Flächen')


# ---------------------------------------------------------------- 5 · Klima je Monat
PSL = 'https://downloads.psl.noaa.gov/Datasets/'


def nc_lesen(url, var, name):
    import netCDF4
    p = lade(url, os.path.join(CACHE, name), min_bytes=10_000)
    if not p:
        return None
    ds = netCDF4.Dataset(p)
    v = ds.variables[var]
    a = np.ma.filled(v[:].astype(np.float64), np.nan)
    lat = np.array(ds.variables['lat'][:], dtype=np.float64)
    lon = np.array(ds.variables['lon'][:], dtype=np.float64)
    ds.close()
    if a.ndim == 4:
        a = a[:, 0]  # oberste Schicht
    return a, lat, lon


def auf_raster(a, lat, lon):
    """12 x ny x nx (beliebiges Gitter, Längen 0..360) -> 12 x 180 x 360 (1°, Zellmitten, Süd -> Nord, -180..180)."""
    from scipy.interpolate import RegularGridInterpolator
    lon2 = np.where(lon > 180, lon - 360, lon)
    o = np.argsort(lon2)
    lon2 = lon2[o]
    a = a[:, :, o]
    lon2 = np.concatenate([[lon2[-1] - 360], lon2, [lon2[0] + 360]])
    a = np.concatenate([a[:, :, -1:], a, a[:, :, :1]], axis=2)
    if lat[0] > lat[-1]:
        lat = lat[::-1]
        a = a[:, ::-1, :]
    gy = np.arange(-89.5, 90, 1.0)
    gx = np.arange(-179.5, 180, 1.0)
    Y, X = np.meshgrid(gy, gx, indexing='ij')
    out = np.empty((12, 180, 360))
    for m in range(12):
        f = RegularGridInterpolator((lat, lon2), a[m], bounds_error=False, fill_value=np.nan)
        out[m] = f(np.stack([Y, X], -1))
    return out


def klima():
    felder = {}
    u = nc_lesen(PSL + 'ncep.reanalysis.derived/surface/uwnd.sig995.mon.ltm.1991-2020.nc', 'uwnd', 'uwnd.nc')
    v = nc_lesen(PSL + 'ncep.reanalysis.derived/surface/vwnd.sig995.mon.ltm.1991-2020.nc', 'vwnd', 'vwnd.nc')
    t = nc_lesen(PSL + 'ncep.reanalysis.derived/surface/air.sig995.mon.ltm.1991-2020.nc', 'air', 'air.nc')
    w = nc_lesen(PSL + 'ncep.reanalysis.derived/surface/wspd.sig995.mon.ltm.1991-2020.nc', 'wspd', 'wspd.nc')
    cu = nc_lesen(PSL + 'godas/Derived/ucur.mon.ltm.1991-2020.nc', 'ucur', 'ucur.nc')
    cv = nc_lesen(PSL + 'godas/Derived/vcur.mon.ltm.1991-2020.nc', 'vcur', 'vcur.nc')
    sst = nc_lesen(PSL + 'godas/Derived/pottmp.mon.ltm.1991-2020.nc', 'pottmp', 'pottmp.nc')
    if not (u and v and t and cu and cv and sst):
        sys.exit('Klimadaten unvollständig')
    U, V, T = auf_raster(*u), auf_raster(*v), auf_raster(*t)
    if T[np.isfinite(T)].mean() > 100:
        T = T - 273.15
    SP = auf_raster(*w) if w else np.sqrt(U * U + V * V) * 1.35
    CU, CV, S = auf_raster(*cu), auf_raster(*cv), auf_raster(*sst)
    if S[np.isfinite(S)].mean() > 100:
        S = S - 273.15
    HS = 0.21 * (SP * 1.08) ** 2 / 9.81 * 0.75  # mittlere signifikante Wellenhöhe aus mittlerem Wind (Schätzung)
    felder = {'wind_u': (U, 10), 'wind_v': (V, 10), 'wind': (SP, 10), 'luft': (T, 10), 'wasser': (S, 10),
              'strom_u': (CU, 1000), 'strom_v': (CV, 1000), 'seegang': (HS, 10)}
    index, blobs, pos = {}, [], 0
    for k, (a, f) in felder.items():
        q = np.where(np.isfinite(a), np.round(a * f), -32768).clip(-32768, 32767).astype('<i2')
        gz = gzip.compress(q.tobytes(), 9)
        index[k] = [pos, len(gz), f]
        blobs.append(gz)
        pos += len(gz)
        log(k, 'ok')
    schreibe_paket(os.path.join(OUT, 'klima_welt.dat'), 'MSFK',
                   {'format': 'MSFK', 'name': 'Monatsklima weltweit', 'gitter': '12 Monate x 180 Breiten (Süd->Nord) x 360 Längen (-180..180), 1°',
                    'felder': index, 'einheiten': {'wind_u': 'm/s', 'wind_v': 'm/s', 'wind': 'm/s', 'luft': '°C', 'wasser': '°C', 'strom_u': 'm/s', 'strom_v': 'm/s', 'seegang': 'm (geschätzt)'},
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                    'sources': ['NOAA PSL NCEP/NCAR Reanalyse, Monatsmittel 1991–2020', 'NOAA NCEP GODAS, Monatsmittel 1991–2020']}, blobs)


# ---------------------------------------------------------------- 7 + 10 · Wracks, Hindernisse, Lotsenpunkte
def hindernisse():
    pkt, riffe, lotsen = [], [], []
    seen = set()
    for la in range(-80, 90, 20):
        for lo in range(-180, 180, 30):
            bb = '%d,%d,%d,%d' % (la, lo, min(90, la + 20), lo + 30)
            q = ('[out:json][timeout:800];('
                 'node["seamark:type"~"^(wreck|rock|obstruction|pilot_boarding)$"](%s);'
                 'way["natural"="reef"](%s);'
                 ');out tags geom qt;') % (bb, bb)
            j = overpass(q, 'hz_%d_%d' % (la, lo))
            for e in j.get('elements', []):
                k = (e['type'], e['id'])
                if k in seen:
                    continue
                seen.add(k)
                t = e.get('tags', {})
                st = t.get('seamark:type', '')
                if e['type'] == 'node':
                    if st == 'pilot_boarding':
                        lotsen.append([round(e['lat'], 5), round(e['lon'], 5), (t.get('seamark:name') or t.get('name') or '')[:40]])
                        continue
                    tiefe = t.get('seamark:%s:value_of_sounding' % st) or t.get('depth') or ''
                    try:
                        tiefe = round(float(str(tiefe).split(';')[0]), 1)
                    except ValueError:
                        tiefe = None
                    kat = t.get('seamark:%s:category' % st) or t.get('seamark:%s:water_level' % st) or ''
                    pkt.append([round(e['lat'], 5), round(e['lon'], 5), st[0], tiefe, kat[:20], (t.get('seamark:name') or t.get('name') or '')[:40]])
                elif 'geometry' in e:
                    g = [[round(p['lat'], 5), round(p['lon'], 5)] for p in e['geometry'] if p]
                    if len(g) > 2:
                        riffe.append(g[::max(1, len(g) // 200)])
            log('Feld', bb, '–', len(pkt), 'Hindernisse,', len(riffe), 'Riffe,', len(lotsen), 'Lotsenpunkte')
            time.sleep(5)
    d = {'format': 'MSFH', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'quelle': 'OpenStreetMap-Mitwirkende (ODbL)',
         'punkte': pkt, 'riffe': riffe, 'lotsen': lotsen}
    with gzip.open(os.path.join(OUT, 'hindernisse_welt.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(pkt), 'Wracks/Felsen/Hindernisse,', len(riffe), 'Riffe,', len(lotsen), 'Lotsenversetzpunkte')


# ---------------------------------------------------------------- 8 · Wetter nach Datum (Tageswerte 2016–2025)
def wetter_tage():
    import netCDF4
    jahre = list(range(2016, 2026))
    blobs, index, pos = [], {}, 0
    base = PSL + 'ncep.reanalysis.dailyavgs/surface/'
    for y in jahre:
        felder = {}
        for var, nm in (('uwnd', 'u'), ('vwnd', 'v'), ('air', 't')):
            p = lade(base + '%s.sig995.%d.nc' % (var, y), os.path.join(CACHE, '%s_%d.nc' % (var, y)), min_bytes=100_000)
            if not p:
                log('  Jahr', y, var, 'fehlt – übersprungen')
                felder = None
                break
            ds = netCDF4.Dataset(p)
            a = np.ma.filled(ds.variables[var][:].astype(np.float64), np.nan)
            lat = np.array(ds.variables['lat'][:])
            ds.close()
            if lat[0] > lat[-1]:
                a = a[:, ::-1, :]
            if var == 'air' and np.nanmean(a) > 100:
                a = a - 273.15
            felder[nm] = a  # Tage x 73 x 144 (2,5°, Süd->Nord, Länge 0..357,5)
        if not felder:
            continue
        index[str(y)] = {}
        for nm, a in felder.items():
            q = np.where(np.isfinite(a), np.round(a * 10), -32768).clip(-32768, 32767).astype('<i2')
            gz = gzip.compress(q.tobytes(), 9)
            index[str(y)][nm] = [pos, len(gz), int(a.shape[0])]
            blobs.append(gz)
            pos += len(gz)
        log('Jahr', y, 'fertig,', round(pos / 1048576, 1), 'MB')
    schreibe_paket(os.path.join(OUT, 'wetter_tage.dat'), 'MSFT',
                   {'format': 'MSFT', 'name': 'Tageswetter 2016–2025', 'gitter': 'Tage x 73 Breiten (-90..90, Süd->Nord) x 144 Längen (0..357,5), 2,5°', 'skala': 10,
                    'jahre': index, 'einheiten': {'u': 'm/s', 'v': 'm/s', 't': '°C'}, 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                    'sources': ['NOAA PSL NCEP/NCAR Reanalyse, Tagesmittel']}, blobs)


# ---------------------------------------------------------------- 9 · Landmarken an den Revieren
WD_KLASSEN = {  # Wikidata-Klasse -> Spieltyp, Mindestzahl Wikipedia-Sprachversionen
    'Q39715': ('lighthouse', 1), 'Q2977': ('cathedral', 2), 'Q56242215': ('cathedral', 2), 'Q163687': ('basilica', 2),
    'Q16970': ('church', 8), 'Q32815': ('mosque', 3), 'Q44539': ('temple', 3), 'Q842402': ('temple', 3), 'Q5393308': ('temple', 3),
    'Q23413': ('castle', 2), 'Q57821': ('fort', 2), 'Q1785071': ('fort', 2),
    'Q12280': ('bridge', 3), 'Q12570': ('bridge', 2), 'Q158218': ('bridge', 3),
    'Q12518': ('tower', 3), 'Q11166728': ('tower', 2), 'Q11303': ('tower', 4), 'Q18142': ('tower', 4),
    'Q4989906': ('monument', 3), 'Q179700': ('monument', 3), 'Q170980': ('obelisk', 2), 'Q82117': ('city_gate', 3),
    'Q8502': ('mountain', 4), 'Q8072': ('volcano', 2), 'Q570116': ('attraction', 6),
}


def wd_sparql(q, name):
    ziel = os.path.join(CACHE, 'wd_' + name + '.json')
    if os.path.exists(ziel):
        return json.load(open(ziel))
    url = 'https://query.wikidata.org/sparql?' + urllib.parse.urlencode({'query': q, 'format': 'json'})
    kopf = {'User-Agent': 'mein-schiff-welt/1.0 (https://github.com/folldani91/mein-schiff-welt-; GitHub Actions) Python-urllib',
            'Accept': 'application/sparql-results+json'}
    for v in range(5):
        try:
            j = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=kopf), timeout=90).read())
            os.makedirs(CACHE, exist_ok=True)
            json.dump(j, open(ziel, 'w'))
            return j
        except urllib.error.HTTPError as e:
            warte = int(e.headers.get('Retry-After') or 0) or 10 * (v + 1)
            log('  Wikidata', name, 'HTTP', e.code, '– warte', warte, 's')
            time.sleep(min(warte, 120))
        except Exception as e:
            log('  Wikidata', name, 'Fehler:', e)
            time.sleep(10 * (v + 1))
    log('  Feld', name, 'übersprungen')
    return None


def landmarken():
    """Landmarken rund um alle Häfen aus Wikidata (deutsche Namen, sonst englisch).
    Overpass wird nicht mehr benutzt – die öffentlichen Server lehnen GitHub-Abfragen oft ab."""
    import urllib.error  # noqa: F401
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from auszug import HAEFEN
    felder = {}
    for a, b in HAEFEN:
        felder.setdefault((math.floor(a), math.floor(b)), []).append((a, b))
    pkt = sorted(felder.items())
    werte = ' '.join('wd:' + k for k in WD_KLASSEN)
    out, seen, fehl = [], set(), 0
    for i, (_, ps) in enumerate(pkt):
        if time.time() - T0 > 5.1 * 3600:
            sys.exit('Zeitlimit erreicht – Zwischenstand gesichert, bitte „landmarken“ erneut starten')
        la0, la1 = min(p[0] for p in ps) - 0.3, max(p[0] for p in ps) + 0.3
        dl = 0.3 / max(0.3, math.cos(math.radians((la0 + la1) / 2)))
        lo0, lo1 = min(p[1] for p in ps) - dl, max(p[1] for p in ps) + dl
        q = ('SELECT ?i ?iLabel ?c ?k ?sl ?h ?el WHERE {'
             ' SERVICE wikibase:box { ?i wdt:P625 ?c .'
             ' bd:serviceParam wikibase:cornerSouthWest "Point(%.3f %.3f)"^^geo:wktLiteral .'
             ' bd:serviceParam wikibase:cornerNorthEast "Point(%.3f %.3f)"^^geo:wktLiteral . }'
             ' VALUES ?k { %s } ?i wdt:P31 ?k . ?i wikibase:sitelinks ?sl . FILTER(?sl >= 1)'
             ' OPTIONAL { ?i wdt:P2048 ?h } OPTIONAL { ?i wdt:P2044 ?el }'
             ' SERVICE wikibase:label { bd:serviceParam wikibase:language "de,en,mul". } }') % (lo0, la0, lo1, la1, werte)
        j = wd_sparql(q, 'lm_%d_%d' % (math.floor(ps[0][0]), math.floor(ps[0][1])))
        if j is None:
            fehl += 1
            continue
        for r in j['results']['bindings']:
            qid = r['i']['value'].rsplit('/', 1)[-1]
            typ, mind = WD_KLASSEN.get(r['k']['value'].rsplit('/', 1)[-1], ('attraction', 9))
            sl = int(r['sl']['value'])
            name = r.get('iLabel', {}).get('value', '')
            if qid in seen or sl < mind or not name or name == qid:
                continue
            m = r['c']['value'].replace('Point(', '').replace(')', '').split()
            try:
                lon, lat = float(m[0]), float(m[1])
            except (ValueError, IndexError):
                continue
            seen.add(qid)
            h = None
            for f in ('h', 'el') if typ not in ('mountain', 'volcano') else ('el', 'h'):
                try:
                    h = round(float(r[f]['value']))
                    break
                except (KeyError, ValueError):
                    pass
            if h is not None and not (1 <= h <= 9000):
                h = None
            out.append([round(lat, 5), round(lon, 5), typ, name[:50], h, 1])
        if i % 20 == 0:
            log('Feld', i, '/', len(pkt), '–', len(out), 'Landmarken')
        time.sleep(1.2)
    if fehl > len(pkt) // 4:
        sys.exit('Zu viele Felder ohne Antwort von Wikidata (%d von %d) – bitte später erneut starten, bisherige Felder bleiben gespeichert' % (fehl, len(pkt)))
    with gzip.open(os.path.join(OUT, 'landmarken.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFM', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                   'quelle': 'Wikidata (CC0)', 'landmarken': out}, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(out), 'Landmarken,', fehl, 'Felder ohne Antwort')


# ---------------------------------------------------------------- 11 · Zeitzonen und Feiertage
def zeitzonen():
    import shapely
    from pyogrio.raw import read as ogr_read
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    rel = json.loads(urllib.request.urlopen(urllib.request.Request('https://api.github.com/repos/evansiroky/timezone-boundary-builder/releases/latest',
                                                                    headers={'User-Agent': 'mein-schiff-welt/1.0'}), timeout=120).read())
    url = [a['browser_download_url'] for a in rel['assets'] if a['name'] == 'timezones-with-oceans.shapefile.zip'][0]
    z = lade(url, os.path.join(CACHE, 'tz.zip'), min_bytes=10_000_000)
    with zipfile.ZipFile(z) as zf:
        shp = [n for n in zf.namelist() if n.endswith('.shp')][0]
    res = ogr_read('/vsizip/' + z + '/' + shp, read_geometry=True)
    geoms = shapely.from_wkb(res[2])
    felder = list(res[0]['fields'])
    names = [str(x) for x in res[3][felder.index('tzid')]]
    log(len(geoms), 'Zeitzonen, Release', rel.get('tag_name'))
    Z = 20  # 0,05°
    grid = rasterize([(g, i + 1) for i, g in enumerate(geoms)], out_shape=(180 * Z, 360 * Z), transform=from_bounds(-180, -90, 180, 90, 360 * Z, 180 * Z), fill=0, dtype='uint16')[::-1, :]
    gz = gzip.compress(grid.astype('<u2').tobytes(), 9)
    schreibe_paket(os.path.join(OUT, 'zeitzonen.dat'), 'MSFZ', {'format': 'MSFZ', 'zellen_pro_grad': Z, 'namen': [''] + names, 'raster': [0, len(gz)],
                                                               'release': rel.get('tag_name'), 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                                                               'sources': ['timezone-boundary-builder (ODbL), OpenStreetMap']}, [gz])


def feiertage():
    import holidays
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from auszug import HAEFEN
    # Länder der Häfen über den World Port Index (UN/LOCODE) bestimmen
    rows = wpi_rows()
    cols = list(rows[0].keys())
    c_la = [c for c in cols if 'latitude' in c.lower()][0]
    c_lo = [c for c in cols if 'longitude' in c.lower()][0]
    c_un = [c for c in cols if 'locode' in c.lower() or 'unlo' in c.lower()][0]
    W = []
    for r in rows:
        try:
            un = (r[c_un] or '').strip()
            if len(un) >= 2 and un[:2].isalpha():
                W.append((float(r[c_la]), float(r[c_lo]), un[:2].upper()))
        except ValueError:
            pass
    W = np.array([(a, b) for a, b, _ in W]), [c for _, _, c in W]
    hp = []
    for la, lo in sorted(set(HAEFEN)):
        d = (W[0][:, 0] - la) ** 2 + ((W[0][:, 1] - lo) * math.cos(math.radians(la))) ** 2
        i = int(np.argmin(d))
        if d[i] < 0.5 ** 2:
            hp.append([la, lo, W[1][i]])
    laender = sorted(set(c for _, _, c in hp))
    jahre = list(range(2026, 2036))
    fe = {}
    for cc in laender:
        try:
            h = None
            for sprache in ('de', 'en_US', 'en'):  # deutsch, sonst englisch statt Landesschrift
                try:
                    h = holidays.country_holidays(cc, years=jahre, language=sprache)
                    if h is not None and len(h) and sprache in (getattr(h, 'supported_languages', ()) or (sprache,)):
                        break
                except Exception:
                    h = None
            if h is None:
                h = holidays.country_holidays(cc, years=jahre)
            fe[cc] = {d.isoformat(): n for d, n in sorted(h.items())}
        except Exception as e:
            log('  keine Feiertage für', cc, e)
    json.dump({'format': 'MSFF', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'quelle': 'Python-Paket holidays; Länder über NGA World Port Index',
               'haefen': hp, 'feiertage': fe}, open(os.path.join(OUT, 'feiertage.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(hp), 'Hafenpunkte,', len(fe), 'Länder')


# ---------------------------------------------------------------- Tiefen · weltweite Wassertiefen (wie tiefen_welt.py)
def tiefen():
    import rasterio
    from rasterio.windows import from_bounds
    from rasterio.enums import Resampling
    tif = None
    for u in ['https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_surface_elev_gtif/ETOPO_2022_v1_60s_N90W180_surface.tif',
              'https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_bed_elev_gtif/ETOPO_2022_v1_60s_N90W180_bed.tif']:
        tif = lade(u, os.path.join(CACHE, 'etopo_60s.tif'), min_bytes=100_000_000)
        if tif:
            break
    if not tif:
        sys.exit('ETOPO-Daten nicht ladbar')
    B, N = 5, 300
    blobs, index, pos = [], {}, 0
    with rasterio.open(tif) as ds:
        for r in range(180 // B):
            s0 = -90 + r * B
            for c in range(360 // B):
                w = -180 + c * B
                z = ds.read(1, window=from_bounds(w, s0, w + B, s0 + B, ds.transform), out_shape=(N, N), resampling=Resampling.bilinear, boundless=True, fill_value=1).astype(np.float32)[::-1, :]
                d = np.clip(-z, 0, 11000)
                d[z >= 0] = 0
                if not (d > 0).any():
                    continue
                d = np.round(d).astype(np.int32)
                dd = np.empty_like(d)
                dd[:, 0] = d[:, 0]
                dd[:, 1:] = d[:, 1:] - d[:, :-1]
                gz = gzip.compress(dd.astype('<i2').tobytes(), 9)
                index['%d_%d' % (r, c)] = [pos, len(gz)]
                blobs.append(gz)
                pos += len(gz)
            log('Breitenband', s0, '–', len(index), 'Blöcke,', round(pos / 1048576, 1), 'MB')
    schreibe_paket(os.path.join(OUT, 'tiefen_welt.dat'), 'MSFD',
                   {'format': 'MSFD', 'version': 1, 'name': 'Weltweite Wassertiefen', 'zellen_pro_grad': 60, 'block': B, 'blocks': index,
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': ['NOAA NCEI ETOPO 2022 (60 Bogensekunden), enthält GEBCO 2022']}, blobs)


# ---------------------------------------------------------------- 5 · Höhenmodell der Küsten zwischen den Regionen
def hoehen():
    import shapely
    import rasterio
    from pyogrio.raw import read as ogr_read
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    from rasterio.enums import Resampling
    from concurrent.futures import ThreadPoolExecutor
    os.environ.setdefault('GDAL_DISABLE_READDIR_ON_OPEN', 'EMPTY_DIR')
    os.environ.setdefault('CPL_VSIL_CURL_ALLOWED_EXTENSIONS', '.tif')
    os.environ.setdefault('GDAL_HTTP_MAX_RETRY', '4')
    os.environ.setdefault('GDAL_HTTP_RETRY_DELAY', '2')
    Z = 240  # ≈ 460 m
    # Gebiete der Regionspakete auslassen (dort gibt es schon genauere Höhen)
    hier = os.path.dirname(os.path.abspath(__file__))
    regs = []
    for f in sorted(os.listdir(hier)):
        if f.startswith('regionen') and f.endswith('.json'):
            try:
                regs += [v['bbox'] for v in json.load(open(os.path.join(hier, f), encoding='utf-8')).values()]
            except Exception:
                pass
    drin = lambda la, lo: any(b[0] <= lo and lo + 1 <= b[2] and b[1] <= la and la + 1 <= b[3] for b in regs)
    z = lade('https://osmdata.openstreetmap.de/download/land-polygons-split-4326.zip', os.path.join(CACHE, 'land-polygons-split-4326.zip'), min_bytes=100_000_000)
    with zipfile.ZipFile(z) as zf:
        shp = [n for n in zf.namelist() if n.endswith('.shp')][0]
    log('Lese Land-Polygone …')
    geoms = shapely.from_wkb(ogr_read('/vsizip/' + z + '/' + shp, read_geometry=True)[2])
    tree = shapely.STRtree(geoms)
    kueste = []
    for la in range(-60, 84):
        for lo in range(-180, 180):
            if drin(la, lo):
                continue
            ids = tree.query(shapely.box(lo, la, lo + 1, la + 1), predicate='intersects')
            if len(ids) == 0:
                continue
            m = rasterize([(geoms[i], 1) for i in ids], out_shape=(32, 32), transform=from_bounds(lo, la, lo + 1, la + 1, 32, 32), fill=0, dtype='uint8')
            if 0 < m.sum() < 1024:
                kueste.append((la, lo))
    log(len(kueste), 'Küstenkacheln außerhalb der Regionen (Regionen:', len(regs), ')')
    del geoms, tree

    def name(la, lo):
        return 'Copernicus_DSM_COG_30_%s%02d_00_%s%03d_00_DEM' % ('N' if la >= 0 else 'S', abs(la), 'E' if lo >= 0 else 'W', abs(lo))

    def eine(t):
        la, lo = t
        n = name(la, lo)
        url = '/vsicurl/https://copernicus-dem-90m.s3.amazonaws.com/%s/%s.tif' % (n, n)
        for v in range(3):
            try:
                with rasterio.open(url) as ds:
                    a = ds.read(1, out_shape=(Z, Z), resampling=Resampling.average).astype(np.float32)[::-1, :]
                a[~np.isfinite(a)] = 0
                a = np.clip(np.round(a), -100, 9000).astype(np.int32)
                if a.max() <= 2:
                    return t, None
                d = np.empty_like(a)
                d[:, 0] = a[:, 0]
                d[:, 1:] = a[:, 1:] - a[:, :-1]
                return t, gzip.compress(d.astype('<i2').tobytes(), 9)
            except Exception as e:
                if 'not recognized' in str(e) or '404' in str(e) or 'does not exist' in str(e):
                    return t, None
                time.sleep(3 * (v + 1))
        return t, None
    index, blobs, pos = {}, [], 0
    with ThreadPoolExecutor(12) as ex:
        for k, (t, gz) in enumerate(ex.map(eine, kueste)):
            if gz:
                index['%d_%d' % (t[0] + 90, t[1] + 180)] = [pos, len(gz)]
                blobs.append(gz)
                pos += len(gz)
            if k % 250 == 0:
                log(k, '/', len(kueste), 'Kacheln –', len(index), 'mit Höhen,', round(pos / 1048576, 1), 'MB')
            if time.time() - T0 > 5.4 * 3600:
                log('Zeitlimit – Paket wird mit den bisherigen Kacheln geschrieben')
                break
    schreibe_paket(os.path.join(OUT, 'hoehen_welt.dat'), 'MSFE',
                   {'format': 'MSFE', 'name': 'Küstenhöhen zwischen den Regionen', 'zellen_pro_grad': Z, 'blocks': index, 'skala': 'Meter, zeilenweise differenzkodiert, Süd->Nord',
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': ['Copernicus DEM GLO-90 (ESA / Copernicus-Programm)']}, blobs)


# ================================================================ 13–20 · Weitere Weltpakete
def kuesten_bloecke():
    """Alle 1°-Blöcke, die eine Küstenlinie enthalten (aus den OSM-Landpolygonen, Ergebnis wird gespeichert)."""
    ziel = os.path.join(CACHE, 'kuesten_bloecke.json')
    if os.path.exists(ziel):
        return [tuple(x) for x in json.load(open(ziel))]
    import shapely
    from pyogrio.raw import read as ogr_read
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    z = lade('https://osmdata.openstreetmap.de/download/land-polygons-split-4326.zip', os.path.join(CACHE, 'land-polygons-split-4326.zip'), min_bytes=100_000_000)
    if not z:
        sys.exit('Land-Polygone nicht ladbar')
    with zipfile.ZipFile(z) as zf:
        shp = [n for n in zf.namelist() if n.endswith('.shp')][0]
    log('Lese Land-Polygone …')
    geoms = shapely.from_wkb(ogr_read('/vsizip/' + z + '/' + shp, read_geometry=True)[2])
    tree = shapely.STRtree(geoms)
    out = []
    for la in range(-60, 84):
        for lo in range(-180, 180):
            ids = tree.query(shapely.box(lo, la, lo + 1, la + 1), predicate='intersects')
            if len(ids) == 0:
                continue
            m = rasterize([(geoms[i], 1) for i in ids], out_shape=(32, 32), transform=from_bounds(lo, la, lo + 1, la + 1, 32, 32), fill=0, dtype='uint8')
            if 0 < m.sum() < 1024:
                out.append((la, lo))
    json.dump(out, open(ziel, 'w'))
    log(len(out), 'Küstenblöcke')
    return out


def gdal_netz():
    os.environ.setdefault('GDAL_DISABLE_READDIR_ON_OPEN', 'EMPTY_DIR')
    os.environ.setdefault('CPL_VSIL_CURL_ALLOWED_EXTENSIONS', '.tif,.zip')
    os.environ.setdefault('GDAL_HTTP_MAX_RETRY', '4')
    os.environ.setdefault('GDAL_HTTP_RETRY_DELAY', '2')
    os.environ.setdefault('VSI_CACHE', 'TRUE')


def bk(la, lo):
    return '%d_%d' % (la + 90, lo + 180)


# ---------------------------------------------------------------- 13 · Landbedeckung (ESA WorldCover)
LC_KLASSEN = {10: 1, 20: 2, 30: 3, 40: 4, 50: 5, 60: 6, 70: 7, 80: 8, 90: 9, 95: 10, 100: 11}


def lc_umkodieren(a):
    lut = np.zeros(256, np.uint8)
    for k, v in LC_KLASSEN.items():
        lut[k] = v
    return lut[a]


def landbedeckung():
    import rasterio
    from rasterio.enums import Resampling
    from rasterio.windows import from_bounds as win_bounds
    from concurrent.futures import ThreadPoolExecutor
    gdal_netz()
    Z = 240  # ≈ 460 m, passend zu den Küstenhöhen
    bl = kuesten_bloecke()
    kach = {}
    for la, lo in bl:
        kach.setdefault((la // 3 * 3, lo // 3 * 3), []).append((la, lo))
    zw = os.path.join(CACHE, 'lc')
    os.makedirs(zw, exist_ok=True)
    log(len(bl), 'Küstenblöcke in', len(kach), 'WorldCover-Kacheln')

    def url(la, lo, v):
        n = '%s%02d%s%03d' % ('N' if la >= 0 else 'S', abs(la), 'E' if lo >= 0 else 'W', abs(lo))
        if v == 0:
            return '/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_%s_Map.tif' % n
        return '/vsicurl/https://esa-worldcover.s3.eu-central-1.amazonaws.com/v100/2020/map/ESA_WorldCover_10m_2020_v100_%s_Map.tif' % n

    def eine(item):
        (tla, tlo), bloecke = item
        fehlt = [b for b in bloecke if not os.path.exists(os.path.join(zw, bk(*b) + '.bin'))]
        if not fehlt:
            return 0
        for v in (0, 1):
            for versuch in range(3):
                try:
                    with rasterio.open(url(tla, tlo, v)) as ds:
                        for la, lo in fehlt:
                            a = ds.read(1, window=win_bounds(lo, la, lo + 1, la + 1, ds.transform), out_shape=(Z, Z), resampling=Resampling.mode)
                            q = lc_umkodieren(a)[::-1, :]  # Süd -> Nord
                            open(os.path.join(zw, bk(la, lo) + '.bin'), 'wb').write(np.ascontiguousarray(q).tobytes())
                    return len(fehlt)
                except Exception as e:
                    s = str(e)
                    if '404' in s or 'not recognized' in s or 'does not exist' in s or 'No such file' in s:
                        break
                    time.sleep(3 * (versuch + 1))
        for la, lo in fehlt:  # keine Kachel (offenes Meer / außerhalb der Abdeckung)
            open(os.path.join(zw, bk(la, lo) + '.bin'), 'wb').write(b'')
        return 0
    with ThreadPoolExecutor(12) as ex:
        for k, n in enumerate(ex.map(eine, sorted(kach.items()))):
            if k % 100 == 0:
                log(k, '/', len(kach), 'Kacheln')
            if time.time() - T0 > 5.1 * 3600:
                sys.exit('Zeitlimit erreicht – Zwischenstand gesichert, bitte „landbedeckung“ erneut starten')
    index, blobs, pos = {}, [], 0
    for la, lo in sorted(bl):
        p = os.path.join(zw, bk(la, lo) + '.bin')
        u = open(p, 'rb').read() if os.path.exists(p) else b''
        if len(u) != Z * Z:
            continue
        a = np.frombuffer(u, np.uint8)
        if not a.any() or (a == 8).all():
            continue
        gz = gzip.compress(u, 9)
        index[bk(la, lo)] = [pos, len(gz)]
        blobs.append(gz)
        pos += len(gz)
    schreibe_paket(os.path.join(OUT, 'landbedeckung.dat'), 'MSFC',
                   {'format': 'MSFC', 'name': 'Landbedeckung an den Küsten', 'zellen_pro_grad': Z, 'blocks': index,
                    'klassen': {'1': 'Wald', '2': 'Gebüsch', '3': 'Grasland', '4': 'Acker', '5': 'Siedlung', '6': 'Fels/Sand/kahl', '7': 'Schnee/Eis',
                                '8': 'Wasser', '9': 'Feuchtgebiet', '10': 'Mangroven', '11': 'Moos/Flechten'},
                    'skala': 'uint8 Klasse je Zelle, Zeilen Süd->Nord', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                    'sources': ['ESA WorldCover 10 m 2021 v200 (© ESA WorldCover project, CC BY 4.0)']}, blobs)


# ---------------------------------------------------------------- 14 · Gebäudehöhen (GHSL)
GHSL = 'https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL/'


def ghsl_datei(art, res):
    if art == 'S':
        n = 'GHS_BUILT_S_E2020_GLOBE_R2023A_4326_%s_V1_0' % res
        u = GHSL + 'GHS_BUILT_S_GLOBE_R2023A/GHS_BUILT_S_E2020_GLOBE_R2023A_4326_%s/V1-0/%s.zip' % (res, n)
    else:
        n = 'GHS_BUILT_H_AGBH_E2018_GLOBE_R2023A_4326_%s_V1_0' % res
        u = GHSL + 'GHS_BUILT_H_GLOBE_R2023A/GHS_BUILT_H_AGBH_E2018_GLOBE_R2023A_4326_%s/V1-0/%s.zip' % (res, n)
    if os.path.exists(os.path.join(CACHE, n + '.tif')):
        return os.path.join(CACHE, n + '.tif')
    z = lade(u, os.path.join(CACHE, n + '.zip'), min_bytes=1_000_000)
    if not z:
        return None
    ziel = os.path.join(CACHE, n + '.tif')
    if not os.path.exists(ziel):
        with zipfile.ZipFile(z) as zf:
            tif = [x for x in zf.namelist() if x.lower().endswith('.tif')][0]
            log('Entpacke', tif)
            with zf.open(tif) as s, open(ziel + '.teil', 'wb') as d:
                while True:
                    b = s.read(1 << 24)
                    if not b:
                        break
                    d.write(b)
        os.replace(ziel + '.teil', ziel)
        os.remove(z)  # Platz sparen
    return ziel


def gebaeude_aggregat(S, H, f, flaeche):
    """S: bebaute Fläche m² je Feinzelle, H: mittlere Gebäudehöhe m je Feinzelle, f: Faktor fein->grob, flaeche: Zellfläche m² (Vektor je Zeile)."""
    S = np.nan_to_num(np.maximum(S, 0))
    H = np.nan_to_num(np.maximum(H, 0))
    n = S.shape[0] // f
    Sb = S.reshape(n, f, -1, f)
    Hb = H.reshape(n, f, -1, f)
    sS = Sb.sum(axis=(1, 3))
    fl = flaeche.reshape(n, f).sum(axis=1)[:, None] * f
    anteil = np.clip(sS / np.maximum(fl, 1), 0, 1)
    hm = (Sb * Hb).sum(axis=(1, 3)) / np.maximum(sS, 1e-6)
    hx = np.where(Sb > 0, Hb, 0).max(axis=(1, 3))
    return (np.round(anteil * 250).astype(np.uint8), np.clip(np.round(hm * 2), 0, 255).astype(np.uint8), np.clip(np.round(hx), 0, 255).astype(np.uint8))


def gebaeude():
    import rasterio
    from rasterio.windows import from_bounds as win_bounds
    Z = 120  # ≈ 900 m
    bl = kuesten_bloecke()
    res = '3ss'
    pS, pH = ghsl_datei('S', res), ghsl_datei('H', res)
    if not (pS and pH):
        res = '30ss'
        pS, pH = ghsl_datei('S', res), ghsl_datei('H', res)
    if not (pS and pH):
        sys.exit('GHSL-Daten nicht ladbar')
    F = 1200 if res == '3ss' else 120
    f = F // Z
    zw = os.path.join(CACHE, 'geb')
    os.makedirs(zw, exist_ok=True)
    log('GHSL', res, '–', len(bl), 'Küstenblöcke')
    with rasterio.open(pS) as dS, rasterio.open(pH) as dH:
        hs = None
        for k, (la, lo) in enumerate(sorted(bl)):
            p = os.path.join(zw, bk(la, lo) + '.bin')
            if os.path.exists(p):
                continue
            if time.time() - T0 > 5.1 * 3600:
                sys.exit('Zeitlimit erreicht – Zwischenstand gesichert, bitte „gebaeude“ erneut starten')
            S = dS.read(1, window=win_bounds(lo, la, lo + 1, la + 1, dS.transform), out_shape=(F, F), boundless=True, fill_value=0).astype(np.float64)[::-1, :]
            if not (S > 0).any():
                open(p, 'wb').write(b'')
                continue
            H = dH.read(1, window=win_bounds(lo, la, lo + 1, la + 1, dH.transform), out_shape=(F, F), boundless=True, fill_value=0).astype(np.float64)[::-1, :]
            if hs is None:  # Einheit prüfen (m oder dm)
                v = H[H > 0]
                hs = 0.1 if v.size and np.percentile(v, 99) > 300 else 1.0
                log('Höhen-Einheit:', 'Dezimeter' if hs == 0.1 else 'Meter')
            lat = la + (np.arange(F) + 0.5) / F
            fl = (111320.0 / F) ** 2 * np.cos(np.radians(lat))
            a, hm, hx = gebaeude_aggregat(S, H * hs, f, fl)
            open(p, 'wb').write(a.tobytes() + hm.tobytes() + hx.tobytes())
            if k % 200 == 0:
                log(k, '/', len(bl), 'Blöcke')
    index, blobs, pos = {}, [], 0
    for la, lo in sorted(bl):
        p = os.path.join(zw, bk(la, lo) + '.bin')
        u = open(p, 'rb').read() if os.path.exists(p) else b''
        if len(u) != 3 * Z * Z or not any(u[:Z * Z]):
            continue
        gz = gzip.compress(u, 9)
        index[bk(la, lo)] = [pos, len(gz)]
        blobs.append(gz)
        pos += len(gz)
    schreibe_paket(os.path.join(OUT, 'gebaeude.dat'), 'MSFB',
                   {'format': 'MSFB', 'name': 'Bebauung und Gebäudehöhen an den Küsten', 'zellen_pro_grad': Z, 'blocks': index, 'aufloesung_quelle': res,
                    'skala': '3 Ebenen uint8 je Zelle (Zeilen Süd->Nord): Bebauungsanteil (250 = 100 %), mittlere Höhe (0,5 m), größte Höhe (1 m)',
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                    'sources': ['GHSL – Global Human Settlement Layer R2023A, GHS-BUILT-S und GHS-BUILT-H (© Europäische Union, JRC, CC BY 4.0)']}, blobs)


# ---------------------------------------------------------------- 15 · Nachtlichter (NASA Black Marble)
NACHT_URLS = ['https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/144000/144897/BlackMarble_2016_3km_gray_geo.tif',
              'https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/144000/144897/BlackMarble_2016_3km_geo.tif',
              'https://assets.science.nasa.gov/content/dam/science/esd/eo/images/imagerecords/79000/79765/dnb_land_ocean_ice.2012.13500x6750_geo.tif',
              'https://eoimages.gsfc.nasa.gov/images/imagerecords/144000/144897/BlackMarble_2016_3km_gray_geo.tif',
              'https://eoimages.gsfc.nasa.gov/images/imagerecords/144000/144897/BlackMarble_2016_3km_geo.tif',
              'https://eoimages.gsfc.nasa.gov/images/imagerecords/79000/79765/dnb_land_ocean_ice.2012.13500x6750_geo.tif']


def nacht_bloecke(a, Z, B):
    """a: (180*Z) x (360*Z) uint8, Zeilen Süd->Nord -> {r_c: bytes}"""
    N = B * Z
    out = {}
    for r in range(180 // B):
        for c in range(360 // B):
            q = a[r * N:(r + 1) * N, c * N:(c + 1) * N]
            if q.max() >= 6:
                out['%d_%d' % (r, c)] = np.ascontiguousarray(q).tobytes()
    return out


def nur_ipv4():
    """Manche Server sind von GitHub aus nur über IPv4 erreichbar ("Network is unreachable" bei IPv6)."""
    import socket
    if getattr(socket, '_nur_v4', False):
        return
    orig = socket.getaddrinfo

    def v4(*a, **k):
        r = orig(*a, **k)
        return [x for x in r if x[0] == socket.AF_INET] or r
    socket.getaddrinfo = v4
    socket._nur_v4 = True


def nachtlichter():
    nur_ipv4()
    import rasterio
    from rasterio.enums import Resampling
    Z, B = 40, 5
    a = None
    for u in NACHT_URLS:
        p = lade(u, os.path.join(CACHE, os.path.basename(u)), versuche=2, min_bytes=5_000_000, kopf=BROWSER)
        if not p:
            continue
        try:
            with rasterio.open(p) as ds:
                if ds.count == 1:
                    g = ds.read(1, out_shape=(180 * Z, 360 * Z), resampling=Resampling.bilinear).astype(np.float32)
                else:
                    g = np.zeros((180 * Z, 360 * Z), np.float32)
                    for i, w in ((1, 0.3), (2, 0.59), (3, 0.11)):
                        g += w * ds.read(i, out_shape=(180 * Z, 360 * Z), resampling=Resampling.bilinear).astype(np.float32)
            a = g[::-1, :]
            log('Quelle:', os.path.basename(u))
            break
        except Exception as e:
            log('  nicht lesbar:', e)
    if a is None:
        sys.exit('Nachtlichter nicht ladbar')
    # dunklen Grund (Land/Meer im Bild) abziehen, nur echtes Licht behalten
    grund = np.percentile(a, 60)
    a = np.clip((a - grund - 4) * 1.15, 0, 255).astype(np.uint8)
    bl = nacht_bloecke(a, Z, B)
    index, blobs, pos = {}, [], 0
    for k in sorted(bl):
        gz = gzip.compress(bl[k], 9)
        index[k] = [pos, len(gz)]
        blobs.append(gz)
        pos += len(gz)
    schreibe_paket(os.path.join(OUT, 'nachtlichter.dat'), 'MSFN',
                   {'format': 'MSFN', 'name': 'Nachtlichter weltweit', 'zellen_pro_grad': Z, 'block': B, 'blocks': index, 'skala': 'Helligkeit 0–255, Zeilen Süd->Nord',
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': ['NASA Earth Observatory – Black Marble (VIIRS Day/Night Band)']}, blobs)


# ---------------------------------------------------------------- 16 · Gezeiten (EOT20)
GEZ_KONST = ['M2', 'S2', 'N2', 'K2', 'K1', 'O1', 'P1', 'Q1']
EOT20_URLS = ['https://www.seanoe.org/data/00683/79489/data/85762.zip']


def eot20_zip():
    for u in EOT20_URLS:
        z = lade(u, os.path.join(CACHE, 'eot20.zip'), min_bytes=50_000_000, kopf=BROWSER)
        if z:
            return z
    # Fallback: Datenseite nach Zip-Links durchsuchen
    try:
        html = urllib.request.urlopen(urllib.request.Request('https://www.seanoe.org/data/00683/79489/', headers=BROWSER), timeout=120).read().decode('utf-8', 'replace')
        import re
        for l in sorted(set(re.findall(r'https?://www\.seanoe\.org/data/00683/79489/data/\d+\.zip', html))):
            z = lade(l, os.path.join(CACHE, 'eot20_' + l.rsplit('/', 1)[-1]), min_bytes=50_000_000, kopf=BROWSER)
            if z:
                with zipfile.ZipFile(z) as zf:
                    if any('ocean' in n.lower() and n.lower().endswith('.nc') for n in zf.namelist()):
                        return z
    except Exception as e:
        log('  SEANOE-Seite:', e)
    return None


def gez_raster(amp, pha, lat, lon, Z):
    """EOT-Gitter (Amplitude cm, Phase °) -> Knoten (180*Z+1) x (360*Z+1), Süd->Nord, -180..180, Amplitude mm uint16 (65535 = Land), Phase uint16."""
    lon2 = np.where(lon >= 180, lon - 360, lon)
    o = np.argsort(lon2, kind='stable')
    lon2, amp, pha = lon2[o], amp[:, o], pha[:, o]
    if lat[0] > lat[-1]:
        lat, amp, pha = lat[::-1], amp[::-1], pha[::-1]
    gy = -90 + np.arange(180 * Z + 1) / Z
    gx = -180 + np.arange(360 * Z + 1) / Z
    iy = np.clip(np.searchsorted(lat, gy - 1e-9), 0, len(lat) - 1)
    iy2 = np.clip(iy - 1, 0, len(lat) - 1)
    iy = np.where(np.abs(lat[iy2] - gy) < np.abs(lat[iy] - gy), iy2, iy)
    gxw = ((gx + 180) % 360) - 180
    ix = np.clip(np.searchsorted(lon2, gxw - 1e-9), 0, len(lon2) - 1)
    ix2 = np.clip(ix - 1, 0, len(lon2) - 1)
    ix = np.where(np.abs(lon2[ix2] - gxw) < np.abs(lon2[ix] - gxw), ix2, ix)
    A = amp[np.ix_(iy, ix)]
    P = pha[np.ix_(iy, ix)]
    ok = np.isfinite(A) & np.isfinite(P)
    Am = np.where(ok, np.clip(np.round(A * 10), 0, 65000), 65535).astype(np.uint16)
    Pm = np.where(ok, np.round((P % 360) / 360 * 65536) % 65536, 0).astype(np.uint16)
    return Am, Pm


def gezeiten():
    import netCDF4
    Z, B = 8, 5  # 0,125° = Originalauflösung EOT20
    z = eot20_zip()
    if not z:
        sys.exit('EOT20-Gezeitenmodell nicht ladbar (SEANOE)')
    import re
    # alle .nc-Dateien finden – auch in Zip-Archiven innerhalb des Archivs
    nc = {}

    def durchsuchen(pfad, tiefe=0):
        with zipfile.ZipFile(pfad) as zf:
            namen = zf.namelist()
            if tiefe == 0:
                log('Archiv enthält', len(namen), 'Einträge, z. B.:', ', '.join(namen[:12]))
            for n in namen:
                nl = n.lower()
                if nl.endswith('.zip') and tiefe < 2:
                    ziel = os.path.join(CACHE, 'eot_innen_' + os.path.basename(n))
                    if not os.path.exists(ziel):
                        with zf.open(n) as q, open(ziel + '.teil', 'wb') as d:
                            while True:
                                bb = q.read(1 << 24)
                                if not bb:
                                    break
                                d.write(bb)
                        os.replace(ziel + '.teil', ziel)
                    durchsuchen(ziel, tiefe + 1)
                elif nl.endswith('.nc') and 'load' not in nl:
                    base = os.path.basename(nl)
                    for k in GEZ_KONST:
                        kl = k.lower()
                        if re.match(r'^%s([_.\-]|$)' % kl, base) or re.search(r'[_\-]%s[_.\-]' % kl, base):
                            gut = 2 if 'ocean' in nl else 1
                            if k not in nc or gut > nc[k][2]:
                                nc[k] = (pfad, n, gut)
    durchsuchen(z)
    log('Gefundene Konstanten:', ', '.join('%s=%s' % (k, os.path.basename(v[1])) for k, v in sorted(nc.items())))
    F = {}
    for k in GEZ_KONST:
        if k not in nc:
            sys.exit('Gezeitenkonstante %s fehlt im EOT20-Archiv' % k)
        ziel = os.path.join(CACHE, 'eot_' + k + '.nc')
        if not os.path.exists(ziel):
            with zipfile.ZipFile(nc[k][0]) as zf, zf.open(nc[k][1]) as q, open(ziel, 'wb') as d:
                while True:
                    bb = q.read(1 << 22)
                    if not bb:
                        break
                    d.write(bb)
        F[k] = ziel
    gitter = {}
    for k in GEZ_KONST:
        ds = netCDF4.Dataset(F[k])
        V = ds.variables
        va = [n for n in V if 'amp' in n.lower() and V[n].ndim == 2][0]
        vp = [n for n in V if 'pha' in n.lower() and V[n].ndim == 2][0]
        vla = [n for n in V if n.lower() in ('lat', 'latitude', 'y')][0]
        vlo = [n for n in V if n.lower() in ('lon', 'longitude', 'x')][0]
        amp = np.ma.filled(V[va][:].astype(np.float64), np.nan)
        pha = np.ma.filled(V[vp][:].astype(np.float64), np.nan)
        lat = np.array(V[vla][:], np.float64)
        lon = np.array(V[vlo][:], np.float64)
        einheit = (getattr(V[va], 'units', '') or '').lower()
        ds.close()
        if amp.shape != (len(lat), len(lon)):
            amp, pha = amp.T, pha.T
        if einheit.startswith('m') and not einheit.startswith('mm'):
            amp = amp * 100
        elif einheit.startswith('mm'):
            amp = amp / 10
        amp[amp > 1e5] = np.nan
        gitter[k] = gez_raster(amp, pha, lat, lon, Z)
        log(k, 'größte Amplitude', round(float(np.nanmax(amp)), 1), 'cm')
    N = B * Z
    index, blobs, pos = {}, [], 0
    for r in range(180 // B):
        for c in range(360 // B):
            A0 = gitter['M2'][0][r * N:r * N + N, c * N:c * N + N]
            if (A0 == 65535).all():
                continue
            teile = []
            for k in GEZ_KONST:
                A, P = gitter[k]
                teile.append(np.ascontiguousarray(A[r * N:r * N + N, c * N:c * N + N]).astype('<u2').tobytes())
                teile.append(np.ascontiguousarray(P[r * N:r * N + N, c * N:c * N + N]).astype('<u2').tobytes())
            gz = gzip.compress(b''.join(teile), 9)
            index['%d_%d' % (r, c)] = [pos, len(gz)]
            blobs.append(gz)
            pos += len(gz)
    schreibe_paket(os.path.join(OUT, 'gezeiten.dat'), 'MSFG',
                   {'format': 'MSFG', 'name': 'Gezeiten weltweit (harmonische Konstanten)', 'zellen_pro_grad': Z, 'block': B, 'blocks': index, 'konstanten': GEZ_KONST,
                    'skala': 'je Konstante 2 Ebenen uint16 (40x40 Knoten, Süd->Nord): Amplitude mm (65535 = Land), Greenwich-Phase (65536 = 360°)',
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': ['EOT20 – Empirisches Ozeangezeitenmodell (DGFI-TUM, SEANOE, CC BY 4.0)']}, blobs)


# ---------------------------------------------------------------- 17 · Meereis (NOAA OISST)
EISBERGE = [  # Gebiete mit Eisbergen: Name, Süd, West, Nord, Ost, Monate
    ['Grand Banks / Iceberg Alley', 41.0, -54.0, 52.5, -46.0, [3, 4, 5, 6, 7]],
    ['Labradorküste', 52.5, -61.0, 60.0, -52.0, [3, 4, 5, 6, 7, 8]],
    ['Diskobucht / Ilulissat', 68.5, -55.5, 70.5, -50.0, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12]],
    ['Westgrönland / Davisstraße', 60.0, -60.0, 68.5, -48.0, [4, 5, 6, 7, 8, 9]],
    ['Südgrönland / Kap Farvel', 59.0, -48.0, 61.5, -42.0, [3, 4, 5, 6, 7, 8]],
    ['Scoresbysund / Ostgrönland', 68.0, -28.0, 72.0, -20.0, [6, 7, 8, 9]],
    ['Spitzbergen Gletscherfronten', 76.5, 10.0, 80.5, 28.0, [6, 7, 8, 9]],
    ['Antarktische Halbinsel', -66.5, -66.0, -61.0, -54.0, [11, 12, 1, 2, 3]],
    ['Südgeorgien', -56.0, -40.0, -53.0, -34.0, [10, 11, 12, 1, 2, 3, 4]],
    ['Alaska – Gletscherbuchten (Glacier Bay, Hubbard)', 58.3, -140.0, 60.3, -135.5, [5, 6, 7, 8, 9]],
]


def meereis():
    import netCDF4
    url_ltm = PSL + 'noaa.oisst.v2.highres/icec.mon.ltm.1991-2020.nc'
    url_mon = PSL + 'noaa.oisst.v2.highres/icec.mon.mean.nc'
    p = lade(url_ltm, os.path.join(CACHE, 'icec_ltm.nc'), min_bytes=100_000)
    quelle = 'NOAA OISST v2.1 Meereiskonzentration, Monatsmittel 1991–2020'
    ds = None
    if p:
        ds = netCDF4.Dataset(p)
        a = np.ma.filled(ds.variables['icec'][:].astype(np.float32), np.nan)
    else:
        p = lade(url_mon, os.path.join(CACHE, 'icec_mon.nc'), min_bytes=1_000_000)
        if not p:
            sys.exit('Meereisdaten nicht ladbar')
        ds = netCDF4.Dataset(p)
        v = ds.variables['icec']
        n = v.shape[0]
        a = np.zeros((12,) + v.shape[1:], np.float32)
        cnt = np.zeros(12)
        for i in range(max(0, n - 120), n):  # letzte 10 Jahre
            s = np.ma.filled(v[i].astype(np.float32), np.nan)
            a[i % 12] += np.nan_to_num(s)
            cnt[i % 12] += 1
        a /= np.maximum(cnt, 1)[:, None, None]
        land = ~np.isfinite(np.ma.filled(v[n - 1].astype(np.float32), np.nan))
        a[:, land] = np.nan
        quelle = 'NOAA OISST v2.1 Meereiskonzentration, Mittel der letzten 10 Jahre'
    lat = np.array(ds.variables['lat'][:], np.float64)
    lon = np.array(ds.variables['lon'][:], np.float64)
    ds.close()
    if np.nanmax(a) > 1.5:
        a = a / 100.0
    if lat[0] > lat[-1]:
        a = a[:, ::-1]
    lon2 = np.where(lon >= 180, lon - 360, lon)
    a = a[:, :, np.argsort(lon2)]
    blobs, monate, pos = [], [], 0
    for m in range(12):
        q = np.where(np.isfinite(a[m]), np.clip(np.round(a[m] * 100), 0, 100), 255).astype(np.uint8)
        gz = gzip.compress(q.tobytes(), 9)
        monate.append([pos, len(gz)])
        blobs.append(gz)
        pos += len(gz)
        log('Monat', m + 1, '– Eisflächen-Zellen:', int(((q > 15) & (q <= 100)).sum()))
    schreibe_paket(os.path.join(OUT, 'meereis.dat'), 'MSFI',
                   {'format': 'MSFI', 'name': 'Meereis nach Monat', 'zellen_pro_grad': 4, 'breite': a.shape[2], 'hoehe': a.shape[1], 'monate': monate,
                    'skala': 'uint8 Eisbedeckung % (255 = Land), Zeilen Süd->Nord, Längen -180..180', 'eisberge': EISBERGE,
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': [quelle, 'Eisberggebiete: Internationale Eispatrouille / Seehandbücher (vereinfacht)']}, blobs)


# ---------------------------------------------------------------- 18 · Umweltzonen (ECA, Meeresschutzgebiete, Walschutz)
ECA_ZONEN = [  # id, Name, seit, NOx-Tier-III ab Baujahr
    [1, 'ECA Nord- und Ostsee', '2015-01-01', 2021],
    [2, 'ECA Nordamerika (200 sm)', '2012-08-01', 2016],
    [3, 'ECA US-Karibik', '2014-01-01', 2016],
    [4, 'ECA Mittelmeer', '2025-05-01', None],
    [5, 'ECA Norwegische See', '2027-03-01', None],
]
ECA_NORD_OSTSEE = [(62.0, -4.0), (58.6, -4.0), (57.0, -3.4), (56.3, -3.9), (55.6, -3.5), (55.0, -2.4), (53.5, -1.8), (51.5, -2.3), (50.6, -3.4), (50.0, -5.0), (48.5, -5.0), (48.5, -3.0),
                   (49.0, 0.5), (50.5, 2.4), (51.1, 4.5), (52.5, 6.8), (53.2, 9.6), (53.6, 10.6), (53.6, 14.2), (53.6, 19.2), (55.2, 22.0), (56.6, 24.6), (58.0, 25.2),
                   (59.0, 28.0), (59.6, 31.0), (60.9, 30.0), (60.6, 25.5), (60.7, 22.8), (61.6, 21.9), (63.2, 22.3), (64.6, 24.9), (65.2, 25.9), (66.2, 25.8),
                   (66.2, 21.2), (64.0, 19.4), (62.0, 16.4), (60.0, 17.0), (59.6, 17.3), (58.3, 15.6), (56.6, 15.8), (55.9, 14.2), (55.7, 13.4), (56.7, 13.2),
                   (57.7, 12.4), (58.8, 11.9), (59.9, 11.1), (60.1, 10.0), (59.5, 8.8), (59.3, 7.6), (61.0, 7.6), (62.0, 7.6)]
ECA_MITTELMEER = [(35.8, -5.6), (36.2, -5.6), (36.9, -5.0), (37.6, -2.0), (38.9, -0.9), (40.4, -0.6), (41.6, 1.2), (42.7, 2.2), (43.6, 3.0), (44.0, 4.6),
                  (43.9, 6.5), (44.6, 8.0), (45.0, 9.6), (45.7, 12.0), (45.9, 13.6), (45.6, 14.8), (44.4, 16.0), (43.2, 17.8), (42.4, 19.4), (41.3, 20.0),
                  (41.0, 21.5), (41.2, 23.5), (41.0, 26.2), (41.0, 29.5), (40.0, 29.5), (38.6, 28.0), (37.3, 28.6), (37.1, 30.6), (36.9, 34.0), (37.0, 36.0),
                  (36.0, 36.7), (34.5, 36.3), (33.2, 35.7), (32.0, 35.1), (31.0, 34.4), (30.9, 32.6), (30.6, 29.0), (30.4, 25.0), (30.2, 20.0), (31.6, 15.5),
                  (32.6, 12.0), (33.3, 10.5), (35.0, 10.2), (36.6, 9.3), (36.4, 5.0), (36.2, 2.5), (35.4, -0.8), (35.0, -2.5), (35.3, -4.5), (35.7, -5.3)]
ECA_NORWEGEN = [(62.0, 1.0), (64.0, 3.0), (67.0, 6.0), (70.0, 12.0), (72.0, 20.0), (72.0, 31.0), (69.6, 31.0), (69.0, 20.0), (66.0, 14.0), (63.0, 10.0), (62.0, 7.6)]
WALSCHUTZ = [  # Name, Süd, West, Nord, Ost, Monate, Höchstfahrt kn (0 = nur Vorsicht), Art
    ['Cape Cod Bay (Nordkaper)', 41.75, -70.6, 42.1, -70.0, [1, 2, 3, 4, 5], 10, 'Pflicht'],
    ['Off Race Point (Nordkaper)', 41.7, -70.5, 42.5, -69.2, [3, 4], 10, 'Pflicht'],
    ['Great South Channel (Nordkaper)', 41.0, -69.6, 42.1, -68.6, [4, 5, 6, 7], 10, 'Pflicht'],
    ['Block Island Sound (Nordkaper)', 40.9, -72.0, 41.4, -71.0, [11, 12, 1, 2, 3, 4], 10, 'Pflicht'],
    ['Einfahrt New York / New Jersey (Nordkaper)', 40.15, -74.1, 40.75, -73.3, [11, 12, 1, 2, 3, 4], 10, 'Pflicht'],
    ['Delaware Bay (Nordkaper)', 38.5, -75.2, 39.2, -74.6, [11, 12, 1, 2, 3, 4], 10, 'Pflicht'],
    ['Chesapeake-Einfahrt (Nordkaper)', 36.6, -76.2, 37.3, -75.6, [11, 12, 1, 2, 3, 4], 10, 'Pflicht'],
    ['Morehead City / Beaufort (Nordkaper)', 34.3, -77.1, 34.8, -76.3, [11, 12, 1, 2, 3, 4], 10, 'Pflicht'],
    ['Wilmington (Nordkaper)', 33.5, -78.3, 34.0, -77.6, [11, 12, 1, 2, 3, 4], 10, 'Pflicht'],
    ['Charleston / Savannah (Nordkaper)', 31.8, -80.9, 32.9, -79.4, [11, 12, 1, 2, 3, 4], 10, 'Pflicht'],
    ['Südost-USA Kalbungsgebiet (Nordkaper)', 29.75, -81.5, 31.45, -80.86, [11, 12, 1, 2, 3, 4], 10, 'Pflicht'],
    ['Sankt-Lorenz-Golf (Nordkaper)', 47.0, -65.5, 49.2, -61.5, [4, 5, 6, 7, 8, 9, 10, 11], 10, 'Pflicht'],
    ['Glacier Bay (Buckelwale)', 58.4, -136.9, 59.0, -135.8, [5, 6, 7, 8, 9], 13, 'Pflicht'],
    ['Hawaii Buckelwal-Schutzgebiet', 20.2, -157.3, 21.4, -155.9, [12, 1, 2, 3, 4], 12, 'freiwillig'],
    ['Hauraki Gulf (Brydewale)', -36.9, 174.8, -36.2, 175.6, list(range(1, 13)), 10, 'freiwillig'],
    ['Südküste Sri Lanka (Blauwale)', 5.6, 80.0, 6.0, 81.5, [12, 1, 2, 3, 4], 0, 'Vorsicht'],
    ['Pelagos-Schutzgebiet (Ligurisches Meer)', 42.6, 7.0, 44.4, 10.0, list(range(1, 13)), 13, 'freiwillig'],
    ['Straße von Gibraltar (Pottwale)', 35.85, -5.8, 36.1, -5.25, [4, 5, 6, 7, 8], 13, 'freiwillig'],
    ['Kanaren – Teneriffa/La Gomera (Grindwale)', 27.9, -17.0, 28.6, -16.1, list(range(1, 13)), 13, 'freiwillig'],
    ['Hellenischer Graben (Pottwale)', 34.5, 20.5, 37.5, 26.0, list(range(1, 13)), 0, 'Vorsicht'],
    ['Skjálfandi / Húsavík (Buckelwale)', 65.9, -17.8, 66.3, -17.2, [5, 6, 7, 8, 9], 0, 'Vorsicht'],
]
PSSA = [  # Name, Süd, West, Nord, Ost, Hinweis
    ['Great Barrier Reef / Torres-Straße', -24.5, 142.0, -9.5, 154.0, 'Lotsenpflicht in Inner Route und Torres-Straße, REEFREP-Meldung'],
    ['Galápagos', -1.8, -92.2, 1.7, -89.0, 'Area to be avoided – nur mit Genehmigung'],
    ['Wattenmeer', 52.9, 4.6, 55.6, 9.0, 'Besonders empfindliches Meeresgebiet – Ölverschmutzung vermeiden'],
    ['Kanarische Inseln', 27.5, -18.5, 29.5, -13.2, 'Verkehrstrennungsgebiete und Meidungsgebiete zwischen den Inseln'],
    ['Florida Keys', 24.3, -82.2, 25.4, -80.1, 'Area to be avoided an den Riffen'],
    ['Papahānaumokuākea (Nordwest-Hawaii)', 22.5, -180.0, 29.0, -160.5, 'Meldepflicht CORAL SHIPREP'],
    ['Westeuropäische Gewässer', 43.0, -12.0, 59.0, -3.0, 'Tankermeldung 48 h vor Einfahrt'],
    ['Malpelo-Insel', 3.8, -81.8, 4.2, -81.3, 'Area to be avoided'],
]


def zonen_raster(Z=10):
    """Grundraster 0,1° (Zeilen Süd->Nord, Längen -180..180), Zellmitten."""
    gy = -90 + (np.arange(180 * Z) + 0.5) / Z
    gx = -180 + (np.arange(360 * Z) + 0.5) / Z
    return gy, gx


def polygon_raster(poly, gy, gx):
    """Punkt-in-Polygon (lat, lon) auf dem Raster, gerade-ungerade-Regel."""
    Y, X = np.meshgrid(gy, gx, indexing='ij')
    inn = np.zeros(Y.shape, bool)
    n = len(poly)
    for i in range(n):
        y1, x1 = poly[i]
        y2, x2 = poly[(i + 1) % n]
        if y1 == y2:
            continue
        c = ((y1 > Y) != (y2 > Y)) & (X < (x2 - x1) * (Y - y1) / (y2 - y1) + x1)
        inn ^= c
    return inn


def naechstes_land(land_id, gy, Z, kmmax):
    """Abstand (km) zum nächsten Land und dessen Kennung, bandweise mit breitenrichtiger Längenskala."""
    from scipy.ndimage import distance_transform_edt
    H, W = land_id.shape
    dist = np.full((H, W), np.inf, np.float32)
    wer = np.zeros((H, W), land_id.dtype)
    rand = int(math.ceil(kmmax / 111.0 * Z)) + 2
    for y0 in range(0, H, 5 * Z):
        y1 = min(H, y0 + 5 * Z)
        a0, a1 = max(0, y0 - rand), min(H, y1 + rand)
        cl = max(0.05, math.cos(math.radians(gy[(y0 + y1) // 2])))
        sub = land_id[a0:a1]
        if not (sub > 0).any():
            continue
        sub3 = np.concatenate([sub[:, -rand * 3:], sub, sub[:, :rand * 3]], axis=1)  # Datumsgrenze
        d, idx = distance_transform_edt(sub3 == 0, sampling=(111.0 / Z, 111.0 * cl / Z), return_indices=True)
        d = d[:, rand * 3:rand * 3 + W]
        iy, ix = idx[0][:, rand * 3:rand * 3 + W], idx[1][:, rand * 3:rand * 3 + W]
        dist[y0:y1] = d[y0 - a0:y1 - a0]
        wer[y0:y1] = sub3[iy, ix][y0 - a0:y1 - a0]
    return dist, wer


def wdpa_marin():
    """Meeresschutzgebiete aus der WDPA (Protected Planet). Gibt Liste von Geometrien zurück oder None."""
    import shapely
    from pyogrio.raw import read as ogr_read
    mon = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    t = time.gmtime()
    kand = []
    for k in range(0, 4):
        m = (t.tm_mon - 1 - k) % 12
        y = t.tm_year - (1 if t.tm_mon - 1 - k < 0 else 0)
        for muster in ('WDPA_WDOECM_%s%d_Public_marine_shp.zip', 'WDPA_%s%d_Public_shp.zip'):
            kand.append('https://d1gam3xoknrgr2.cloudfront.net/current/' + muster % (mon[m], y))
    z = None
    for u in kand:
        z = lade(u, os.path.join(CACHE, 'wdpa_' + u.rsplit('/', 1)[-1]), versuche=1, min_bytes=10_000_000, kopf=BROWSER)
        if z:
            break
    if not z:
        return None
    geoms = []
    with zipfile.ZipFile(z) as zf:
        innen = [n for n in zf.namelist() if n.lower().endswith('.zip')]
        quellen = []
        if innen:
            for n in innen:
                ziel = os.path.join(CACHE, 'wdpa_teil_' + os.path.basename(n))
                if not os.path.exists(ziel):
                    with zf.open(n) as s, open(ziel, 'wb') as d:
                        d.write(s.read())
                with zipfile.ZipFile(ziel) as z2:
                    quellen += ['/vsizip/' + ziel + '/' + x for x in z2.namelist() if x.endswith('.shp') and 'polygon' in x.lower()]
        else:
            quellen = ['/vsizip/' + z + '/' + x for x in zf.namelist() if x.endswith('.shp') and 'polygon' in x.lower()]
    for q in quellen:
        try:
            r = ogr_read(q, read_geometry=True)
            felder = list(r[0]['fields'])
            g = shapely.from_wkb(r[2])
            if 'MARINE' in felder:
                mar = np.array([str(x) for x in r[3][felder.index('MARINE')]])
                g = g[(mar == '1') | (mar == '2')]
            geoms += list(g)
        except Exception as e:
            log('  WDPA-Teil nicht lesbar:', e)
    return geoms


def umweltzonen():
    import shapely
    from pyogrio.raw import read as ogr_read
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    Z = 10
    gy, gx = zonen_raster(Z)
    H, W = len(gy), len(gx)
    eca = np.zeros((H, W), np.uint8)
    # Nordamerika: 200 sm vor US-/kanadischer Küste, näher an USA/Kanada als an anderen Ländern, südlich 60,5° N
    z = lade('https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip', os.path.join(CACHE, 'ne_50m_admin_0_countries.zip'), min_bytes=100_000)
    if not z:
        sys.exit('Natural-Earth-Länder nicht ladbar')
    with zipfile.ZipFile(z) as zf:
        shp = [n for n in zf.namelist() if n.endswith('.shp')][0]
    r = ogr_read('/vsizip/' + z + '/' + shp, read_geometry=True)
    felder = list(r[0]['fields'])
    iso = [str(x) for x in r[3][felder.index('ADM0_A3') if 'ADM0_A3' in felder else felder.index('ISO_A3')]]
    geoms = shapely.from_wkb(r[2])
    kenn = {'USA': 1, 'CAN': 1, 'PRI': 3, 'VIR': 3}
    werte = [(g, kenn.get(c, 2)) for g, c in zip(geoms, iso) if g is not None]
    land = rasterize(werte, out_shape=(H, W), transform=from_bounds(-180, -90, 180, 90, W, H), fill=0, dtype='uint8')[::-1, :]
    dist, wer = naechstes_land(land, gy, Z, 380)
    Y = gy[:, None] + np.zeros((1, W))
    na = (land == 0) & (wer == 1) & (dist <= 370.4) & (Y < 60.5)
    karibik = (land == 0) & (wer == 3) & (dist <= 92.6)  # Puerto Rico und Amerikanische Jungferninseln, ≈ 50 sm
    X = gx[None, :] + np.zeros((H, 1))
    eca[na] = 2
    eca[karibik] = 3
    eca[(polygon_raster(ECA_NORD_OSTSEE, gy, gx)) & (land == 0)] = 1
    eca[polygon_raster(ECA_MITTELMEER, gy, gx) & (land == 0)] = 4
    eca[(polygon_raster(ECA_NORWEGEN, gy, gx)) & (land == 0) & (eca == 0)] = 5
    # Enge Fahrwasser (Inside Passage, Fjorde, Kanäle) sind im 0,1°-Raster oft „Land“ – Zonen 3 Zellen weit ins Küstenland fortsetzen
    from scipy.ndimage import grey_dilation
    rand_eca = grey_dilation(eca, size=(7, 7))
    eca[(land > 0) & (eca == 0)] = rand_eca[(land > 0) & (eca == 0)]
    for i, n, *_ in ECA_ZONEN:
        log(n, int((eca == i).sum()), 'Zellen')
    # Meeresschutzgebiete
    mpa = np.zeros((H, W), np.uint8)
    g = None
    try:
        g = wdpa_marin()
    except Exception as e:
        log('  WDPA:', e)
    mpa_quelle = None
    if g:
        mpa = rasterize([(x, 1) for x in g if x is not None and not x.is_empty], out_shape=(H, W), transform=from_bounds(-180, -90, 180, 90, W, H), fill=0, dtype='uint8', all_touched=True)[::-1, :]
        mpa[land > 0] = 0
        mpa_quelle = 'UNEP-WCMC & IUCN, Protected Planet – World Database on Protected Areas (nur nichtkommerzielle Nutzung)'
        log('Meeresschutzgebiete:', len(g), 'Flächen,', int(mpa.sum()), 'Zellen')
    else:
        log('⚠ Meeresschutzgebiete (WDPA) nicht ladbar – Paket ohne diese Ebene')
    blobs = [gzip.compress(eca.tobytes(), 9), gzip.compress(mpa.tobytes(), 9)]
    schreibe_paket(os.path.join(OUT, 'umweltzonen.dat'), 'MSFU',
                   {'format': 'MSFU', 'name': 'Umweltzonen auf See', 'zellen_pro_grad': Z, 'breite': W, 'hoehe': H,
                    'ebenen': {'eca': [0, len(blobs[0])], 'mpa': [len(blobs[0]), len(blobs[1])]}, 'eca': ECA_ZONEN, 'walschutz': WALSCHUTZ, 'pssa': PSSA,
                    'skala': 'uint8 je 0,1°-Zelle, Zeilen Süd->Nord: eca = Zonen-Id, mpa = 1 Meeresschutzgebiet',
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                    'sources': [x for x in ['MARPOL Anlage VI (ECA-Grenzen, vereinfacht)', 'Natural Earth (Ländergrenzen)', mpa_quelle,
                                            'NOAA Fisheries / Transport Canada / Nationalparks (Walschutz, vereinfacht)', 'IMO PSSA (vereinfacht)'] if x]}, blobs)


# ---------------------------------------------------------------- 19 · Walsichtungen (OBIS)
WALARTEN = [  # Spielname, wissenschaftlich, WoRMS-AphiaID
    ('Buckelwal', 'Megaptera novaeangliae', 137092), ('Blauwal', 'Balaenoptera musculus', 137090), ('Finnwal', 'Balaenoptera physalus', 137091),
    ('Zwergwal', 'Balaenoptera acutorostrata', 137087), ('Pottwal', 'Physeter macrocephalus', 137119), ('Orca', 'Orcinus orca', 137102),
    ('Grauwal', 'Eschrichtius robustus', 137112), ('Nordkaper', 'Eubalaena glacialis', 159023), ('Südkaper', 'Eubalaena australis', 220222),
    ('Grindwal', 'Globicephala melas', 137097), ('Großer Tümmler', 'Tursiops truncatus', 137111), ('Gemeiner Delfin', 'Delphinus delphis', 137094),
]


def wale():
    api = 'https://api.obis.org/v3/occurrence'
    arten = {}
    for name, wiss, aid in WALARTEN:
        # Taxon-Nummer immer über den wissenschaftlichen Namen bei OBIS nachschlagen (feste Nummern waren teils falsch)
        try:
            tj = json.loads(urllib.request.urlopen(urllib.request.Request('https://api.obis.org/v3/taxon/' + urllib.parse.quote(wiss), headers={'User-Agent': 'mein-schiff-welt/1.0'}), timeout=120).read())
            treffer = [t for t in tj.get('results', []) if t.get('scientificName') == wiss and t.get('taxonID')]
            if treffer:
                aid = int(treffer[0]['taxonID'])
        except Exception as e:
            log('  OBIS-Taxon', wiss, 'nicht abfragbar:', e, '– nutze', aid)
        log(name, wiss, '-> Taxon', aid)
        ziel = os.path.join(CACHE, 'obis2_%s.json' % wiss.replace(' ', '_'))
        if os.path.exists(ziel):
            arten[name] = json.load(open(ziel))
            log(name, '(gespeichert)', len(arten[name]['z']), 'Felder')
            continue
        z = {}
        after, n = None, 0
        while n < 400_000:
            if time.time() - T0 > 5.1 * 3600:
                sys.exit('Zeitlimit erreicht – Zwischenstand gesichert, bitte „wale“ erneut starten')
            par = {'taxonid': aid, 'size': 10000, 'fields': 'id,decimalLatitude,decimalLongitude,date_mid'}
            if after:
                par['after'] = after
            j = None
            for v in range(5):
                try:
                    j = json.loads(urllib.request.urlopen(urllib.request.Request(api + '?' + urllib.parse.urlencode(par), headers={'User-Agent': 'mein-schiff-welt/1.0'}), timeout=180).read())
                    break
                except Exception as e:
                    log('  OBIS', name, 'Fehler:', e)
                    time.sleep(15 * (v + 1))
            if j is None:
                break
            R = j.get('results', [])
            if not R:
                break
            for o in R:
                try:
                    la, lo = float(o['decimalLatitude']), float(o['decimalLongitude'])
                except (KeyError, TypeError, ValueError):
                    continue
                m = 0
                if o.get('date_mid'):
                    m = time.gmtime(o['date_mid'] / 1000).tm_mon
                k = '%d_%d' % (math.floor(la) + 90, (math.floor(lo) + 180) % 360)
                e = z.setdefault(k, [0] * 13)
                e[m] += 1
            n += len(R)
            neu = R[-1].get('id')
            if len(R) < 10000 or not neu or neu == after:
                break
            after = neu
            time.sleep(0.5)
        arten[name] = {'w': wiss, 'taxon': aid, 'z': z, 'n': n}
        json.dump(arten[name], open(ziel, 'w'))
        log(name, n, 'Sichtungen,', len(z), 'Felder')
    if sum(a['n'] for a in arten.values() if 'n' in a) == 0 and not any(a['z'] for a in arten.values()):
        sys.exit('Keine Walsichtungen von OBIS erhalten')
    with gzip.open(os.path.join(OUT, 'wale.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFW2', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                   'gitter': '1°-Felder (Breite+90)_(Länge+180); je Feld 13 Zahlen: [ohne Datum, Jan … Dez]',
                   'quelle': 'OBIS – Ocean Biodiversity Information System (Sichtungen, Lizenzen je Datensatz CC0/CC BY)', 'arten': arten}, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(arten), 'Arten')


# ---------------------------------------------------------------- 20 · Funk- und Seegebiete
NAVAREAS = [  # Nummer, Koordinator, Süd, West, Nord, Ost (vereinfachte Rechtecke, erste Übereinstimmung gilt)
    ['XIX', 'Norwegen', 71.0, -5.0, 90.0, 35.0], ['XX', 'Russland', 66.0, 35.0, 90.0, 125.0], ['XXI', 'Russland', 66.0, 125.0, 90.0, 180.0],
    ['XVII', 'Kanada', 67.0, -180.0, 90.0, -120.0], ['XVIII', 'Kanada', 67.0, -120.0, 90.0, -5.0],
    ['III', 'Spanien', 30.0, -5.6, 47.0, 42.0], ['I', 'Vereinigtes Königreich', 48.45, -35.0, 71.0, 35.0],
    ['II', 'Frankreich', -6.0, -35.0, 48.45, 15.0], ['IV', 'USA', 7.0, -100.0, 67.0, -35.0], ['XII', 'USA', 3.4, -180.0, 67.0, -100.0],
    ['XVI', 'Peru', -18.35, -120.0, 3.4, -70.0], ['XV', 'Chile', -90.0, -120.0, -18.35, -67.0], ['VI', 'Argentinien', -90.0, -67.0, -35.83, -20.0],
    ['V', 'Brasilien', -35.83, -67.0, 7.0, -20.0], ['IX', 'Pakistan', 12.0, 32.0, 32.0, 68.0], ['VIII', 'Indien', -30.0, 55.0, 30.0, 95.0],
    ['VII', 'Südafrika', -90.0, -20.0, -6.0, 55.0], ['VII', 'Südafrika', -6.0, 15.0, 12.0, 55.0], ['X', 'Australien', -90.0, 95.0, -6.0, 170.0],
    ['XI', 'Japan', -6.0, 95.0, 49.0, 180.0], ['XIII', 'Russland', 49.0, 127.0, 67.0, 180.0], ['XIV', 'Neuseeland', -90.0, 170.0, -6.0, 180.0],
    ['XIV', 'Neuseeland', -90.0, -180.0, -6.0, -120.0], ['XII', 'USA', -6.0, -180.0, 3.4, -120.0],
]
MRCC = [  # Name, Breite, Länge, Rufname / Funk
    ['MRCC Bremen', 53.08, 8.80, 'Bremen Rescue, DSC 002111240'], ['JRCC Süd-Norwegen (Stavanger)', 58.93, 5.60, 'Stavanger Rescue'],
    ['JRCC Nord-Norwegen (Bodø)', 67.28, 14.40, 'Bodø Rescue'], ['JRCC Dänemark (Aarhus)', 56.15, 10.20, 'Lyngby Radio'],
    ['JRCC Schweden (Göteborg)', 57.70, 11.96, 'Sweden Rescue'], ['MRCC Turku', 60.45, 22.27, 'Turku Radio'], ['MRCC Tallinn', 59.44, 24.75, 'Tallinn Rescue'],
    ['MRCC Gdynia', 54.52, 18.55, 'Gdynia Rescue'], ['JRCC Island (Reykjavík)', 64.15, -21.94, 'Reykjavík Radio'], ['JRCC Grönland (Nuuk)', 64.18, -51.72, 'Aasiaat Radio'],
    ['MRCC Falmouth', 50.15, -5.06, 'Falmouth Coastguard'], ['MRCC Dover', 51.13, 1.34, 'Dover Coastguard'], ['MRCC Shetland', 60.15, -1.14, 'Shetland Coastguard'],
    ['MRCC Den Helder', 52.96, 4.76, 'Den Helder Rescue'], ['MRCC Gris-Nez', 50.87, 1.58, 'Gris-Nez Traffic'], ['MRCC Étel', 47.66, -3.20, 'Étel MRCC'],
    ['MRCC Madrid / Finisterre', 42.88, -9.27, 'Finisterre Tráfico'], ['MRCC Lissabon', 38.70, -9.42, 'Lisboa MRCC'], ['MRCC Ponta Delgada (Azoren)', 37.74, -25.67, 'Delgada MRCC'],
    ['MRCC Las Palmas', 28.14, -15.42, 'Las Palmas Salvamento'], ['MRCC Palma', 39.56, 2.63, 'Palma Salvamento'], ['MRCC La Garde (Toulon)', 43.10, 5.98, 'CROSS Med'],
    ['MRCC Rom', 41.83, 12.48, 'Italian MRCC Roma'], ['MRCC Piräus', 37.94, 23.63, 'Olympia Radio / JRCC Piraeus'], ['MRCC Ankara', 39.93, 32.86, 'Türk Radyo'],
    ['MRCC Malta', 35.90, 14.51, 'Malta Rescue'], ['MRCC Kairo', 30.05, 31.24, 'Egyptian MRCC'], ['MRCC Dschidda', 21.49, 39.18, 'Jeddah MRCC'],
    ['MRCC Abu Dhabi', 24.45, 54.38, 'UAE MRCC'], ['MRCC Mumbai', 18.94, 72.84, 'MRCC Mumbai'], ['MRCC Colombo', 6.93, 79.85, 'Colombo MRCC'],
    ['MRCC Singapur', 1.26, 103.82, 'Singapore Port Operations Control'], ['MRCC Hongkong', 22.30, 114.17, 'Hong Kong MRCC'], ['JCG Yokohama', 35.45, 139.65, 'Japan Coast Guard'],
    ['JRCC Australien (Canberra)', -35.28, 149.13, 'JRCC Australia'], ['RCC Neuseeland (Wellington)', -41.29, 174.78, 'Maritime Radio NZ'],
    ['JRCC Honolulu', 21.31, -157.87, 'Coast Guard Honolulu'], ['RCC Juneau', 58.30, -134.41, 'Coast Guard Juneau'], ['JRCC Victoria (Kanada)', 48.43, -123.37, 'Victoria Coast Guard'],
    ['RCC Alameda', 37.77, -122.27, 'Coast Guard Pacific'], ['RCC Miami', 25.77, -80.17, 'Coast Guard Miami'], ['RCC Norfolk', 36.85, -76.29, 'Coast Guard Atlantic'],
    ['RCC Boston', 42.36, -71.05, 'Coast Guard Boston'], ['JRCC Halifax', 44.65, -63.57, 'Halifax Coast Guard'], ['MRCC Fort-de-France', 14.60, -61.07, 'CROSS Antilles-Guyane'],
    ['MRCC Rio de Janeiro', -22.89, -43.18, 'Salvamar Sueste'], ['MRCC Buenos Aires', -34.60, -58.37, 'Prefectura Naval'], ['MRCC Valparaíso', -33.04, -71.63, 'Valparaíso Playa Ancha Radio'],
    ['MRCC Kapstadt', -33.91, 18.43, 'MRCC Cape Town'], ['MRCC Mombasa', -4.06, 39.67, 'RMRCC Mombasa'], ['MRCC Papeete', -17.54, -149.57, 'JRCC Tahiti'],
]
GEFAHRENGEBIETE = [  # Name, Süd, West, Nord, Ost, Art, Hinweis
    ['Golf von Aden / Somalisches Becken', -5.0, 42.0, 16.0, 65.0, 'Piraterie', 'Best Management Practices (BMP), UKMTO-Meldung, Zitadelle vorbereiten'],
    ['Südliches Rotes Meer / Bab el-Mandeb', 12.0, 41.0, 18.5, 44.5, 'Angriffe auf Schiffe', 'Reederei-Freigabe und Sicherheitslage prüfen, UKMTO-Meldung'],
    ['Golf von Guinea', -4.0, -3.0, 7.0, 10.0, 'Piraterie', 'BMP West Africa, MDAT-GoG-Meldung, Sicherheitsstufe ISPS 2'],
    ['Sulu- und Celebessee', 4.0, 118.0, 8.0, 126.0, 'Entführungen', 'ReCAAP-Hinweise beachten, verstärkte Brückenwache'],
    ['Straße von Singapur / Malakka', 1.0, 103.0, 1.6, 104.6, 'bewaffneter Raub', 'ReCAAP-Meldungen, Zugänge sichern'],
    ['Nördliches Schwarzes Meer', 44.0, 29.5, 47.0, 40.0, 'Kriegsgebiet', 'Nicht befahren – Minengefahr'],
]
GMDSS = {'A1': 'UKW-DSC-Küstenfunkstelle in Reichweite (≈ 20–30 sm)', 'A2': 'GW-DSC-Küstenfunkstelle in Reichweite (≈ 100–150 sm)',
         'A3': 'Inmarsat-/Iridium-Satellitenabdeckung (70° S – 70° N)', 'A4': 'Polargebiete außerhalb A1–A3'}


def seegebiete():
    json.dump({'format': 'MSFS', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'navareas': NAVAREAS, 'mrcc': MRCC,
               'gefahren': GEFAHRENGEBIETE, 'gmdss': GMDSS,
               'hinweis': 'Vereinfachte Spieldaten nach IMO/IHO-Weltnavigationswarndienst, IAMSAR und Joint War Committee – keine aktuelle Lagebeurteilung',
               'quelle': 'IMO WWNWS (NAVAREA), IAMSAR, IMB Piracy Reporting Centre / ReCAAP / JWC (vereinfacht)'},
              open(os.path.join(OUT, 'seegebiete.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    log('Fertig: seegebiete.json')


# ================================================================ 21–31 · Dritte Paketgruppe
def wd_box_abfrage(q_kern, name, ps, rand=0.3):
    """Wikidata-Abfrage in einem Rechteck um eine Hafengruppe."""
    la0, la1 = min(p[0] for p in ps) - rand, max(p[0] for p in ps) + rand
    dl = rand / max(0.3, math.cos(math.radians((la0 + la1) / 2)))
    lo0, lo1 = min(p[1] for p in ps) - dl, max(p[1] for p in ps) + dl
    q = ('SELECT ?i ?iLabel ?c %s WHERE { SERVICE wikibase:box { ?i wdt:P625 ?c .'
         ' bd:serviceParam wikibase:cornerSouthWest "Point(%.3f %.3f)"^^geo:wktLiteral .'
         ' bd:serviceParam wikibase:cornerNorthEast "Point(%.3f %.3f)"^^geo:wktLiteral . } %s'
         ' SERVICE wikibase:label { bd:serviceParam wikibase:language "de,en,mul". } }') % (q_kern[0], lo0, la0, lo1, la1, q_kern[1])
    return wd_sparql(q, name)


def wd_punkt(r):
    m = r['c']['value'].replace('Point(', '').replace(')', '').split()
    return float(m[1]), float(m[0])


def hafen_felder():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from auszug import HAEFEN
    felder = {}
    for a, b in HAEFEN:
        felder.setdefault((math.floor(a), math.floor(b)), []).append((a, b))
    return sorted(felder.items())


def worldbank_zips(stichworte):
    """Download-Links aus dem Weltbank-Katalog der Verkehrsdichte (Datensatz 0037580).
    Der Katalog drosselt (HTTP 429) – daher Wartezeiten, mehrere Zugänge, Zwischenspeicher und als letzte Stufe direkte Dateiadressen."""
    links = set()
    cache = os.path.join(CACHE, 'wb_0037580_links.json')
    if os.path.exists(cache):
        links = set(json.load(open(cache)))
        log('Weltbank-Links aus Zwischenspeicher:', len(links))

    def such(o):
        if isinstance(o, dict):
            for v in o.values():
                such(v)
        elif isinstance(o, list):
            for v in o:
                such(v)
        elif isinstance(o, str):
            for m in re.findall(r'https?://[^\s"\'<>]+?\.zip', o, re.I):
                links.add(m)

    zugaenge = ['https://datacatalogapi.worldbank.org/ddhxext/DatasetView?dataset_unique_id=0037580',
                'https://ddh-openapi.worldbank.org/dataset/view?dataset_unique_id=0037580',
                'https://datacatalog.worldbank.org/search/dataset/0037580']
    if not any('passenger' in l.lower() for l in links):
        for runde in range(4):
            for api in zugaenge:
                try:
                    roh = urllib.request.urlopen(urllib.request.Request(api, headers=BROWSER), timeout=120).read().decode('utf-8', 'replace')
                    try:
                        such(json.loads(roh))
                    except ValueError:
                        such(roh)
                    log('Weltbank-Katalog gelesen:', api, '->', len(links), 'ZIP-Links')
                except Exception as e:
                    log('Weltbank-Katalog nicht lesbar:', api, e)
                if any('passenger' in l.lower() for l in links):
                    break
                time.sleep(20)
            if any('passenger' in l.lower() for l in links):
                break
            warte = 90 * (runde + 1)
            log('Katalog gedrosselt – warte', warte, 's')
            time.sleep(warte)
    # letzte Stufe: Dateiadressen direkt ausprobieren (Datensatz liegt unter DR00454xx)
    if not any('passenger' in l.lower() for l in links):
        log('Probiere direkte Dateiadressen der Weltbank …')
        namen = ['ShipDensity_Commercial1.zip', 'ShipDensity_Fishing1.zip', 'ShipDensity_OilGas1.zip', 'ShipDensity_Oil_Gas1.zip',
                 'ShipDensity_Passenger1.zip', 'ShipDensity_Leisure1.zip', 'shipdensity_commercial.zip', 'shipdensity_fishing.zip',
                 'shipdensity_oilgas.zip', 'shipdensity_passenger.zip', 'shipdensity_leisure.zip']
        for dr in range(45395, 45420):
            for n in namen:
                u = 'https://datacatalogfiles.worldbank.org/ddh-published/0037580/DR%07d/%s' % (dr, n)
                try:
                    r = urllib.request.urlopen(urllib.request.Request(u, method='HEAD', headers=BROWSER), timeout=30)
                    if r.status == 200 and int(r.headers.get('Content-Length') or 0) > 5_000_000:
                        log('  gefunden:', u)
                        links.add(u)
                except Exception:
                    pass
    if links:
        json.dump(sorted(links), open(cache, 'w'))
    out = {}
    for k, worte in stichworte.items():
        for l in sorted(links):
            n = l.lower().rsplit('/', 1)[-1]
            if any(w in n for w in worte) and 'global' not in n:
                out[k] = l
                break
    log('Gefundene Schiffstyp-Dateien:', out)
    return out


# ---------------------------------------------------------------- 21 · Wasserfarbe (Chlorophyll, NOAA CoastWatch)
ERDDAP_CHL = [('https://coastwatch.pfeg.noaa.gov/erddap/griddap/', 'erdMH1chlamday_R2022SQ', 'chlorophyll'),
              ('https://coastwatch.pfeg.noaa.gov/erddap/griddap/', 'erdMH1chlamday', 'chlorophyll'),
              ('https://oceanwatch.pifsc.noaa.gov/erddap/griddap/', 'esa-cci-chla-monthly-v6-0', 'chlor_a'),
              ('https://oceanwatch.pifsc.noaa.gov/erddap/griddap/', 'aqua_chla_monthly_2018_0', 'chlor_a'),
              ('https://coastwatch.noaa.gov/erddap/griddap/', 'noaacwNPPVIIRSSQchlaMonthly', 'chlor_a'),
              ('https://coastwatch.pfeg.noaa.gov/erddap/griddap/', 'nesdisVHNSQchlaMonthly', 'chlor_a')]


def erddap_info(server, ds):
    """Achsen (Name, Schrittweite) und Zeitspanne eines ERDDAP-Datensatzes."""
    info = json.loads(urllib.request.urlopen(urllib.request.Request(server.replace('griddap/', 'info/') + ds + '/index.json', headers=BROWSER), timeout=120).read())
    spalten = info['table']['columnNames']
    iT, iV, iA, iW = spalten.index('Row Type'), spalten.index('Variable Name'), spalten.index('Attribute Name'), spalten.index('Value')
    achsen, zeit, variablen, bereich = [], None, set(), {}
    for r in info['table']['rows']:
        if r[iT] == 'dimension':
            m = re.search(r'averageSpacing=([-0-9.eE+]+)', r[iW] or '')
            achsen.append((r[iV], float(m.group(1)) if m else None))
        elif r[iT] == 'variable':
            variablen.add(r[iV])
        elif r[iT] == 'attribute' and r[iA] == 'actual_range':
            try:
                bereich[r[iV]] = [float(x) for x in str(r[iW]).split(',')]
            except ValueError:
                pass
    zeit = bereich.get('time')
    achsen = [(n, sp, bereich.get(n)) for n, sp in achsen]
    return achsen, zeit, variablen


def wasserfarbe():
    import netCDF4
    nur_ipv4()  # GitHub-Runner haben kein IPv6 – sonst „Network is unreachable“
    Z = 4  # 0,25°
    felder = None
    quelle = None
    jahr = None
    for server, ds, var in ERDDAP_CHL:
        try:
            achsen, zeit, variablen = erddap_info(server, ds)
            log('Quelle', ds, 'Achsen', achsen, 'Zeit', zeit)
            if var not in variablen:
                var = next((v for v in ('chlor_a', 'chlorophyll', 'chla') if v in variablen), var)
            # letztes vollständiges Jahr im Datensatz
            ende = time.gmtime(zeit[1]) if zeit else time.gmtime()
            jahr = ende.tm_year - 1 if ende.tm_mon < 12 else ende.tm_year
            if zeit and time.gmtime(zeit[0]).tm_year > jahr:
                raise IOError('Datensatz hat kein ganzes Jahr')
            sel_achsen = []
            for name, sp, rng in achsen:
                n = name.lower()
                if n == 'time':
                    sel_achsen.append(None)
                elif n.startswith('lat'):
                    st = max(1, int(round(0.25 / abs(sp)))) if sp else 1
                    lo, hi = (max(rng[0], -89.9), min(rng[1], 89.9)) if rng else (-89.9, 89.9)
                    sel_achsen.append('[(%.4f):%d:(%.4f)]' % ((hi, st, lo) if (sp or -1) < 0 else (lo, st, hi)))
                elif n.startswith('lon'):
                    # manche Datensätze laufen 0…360 statt −180…180 – Abfrage immer im echten Bereich
                    st = max(1, int(round(0.25 / abs(sp)))) if sp else 1
                    lo, hi = (rng[0] + 0.01, rng[1] - 0.01) if rng else (-179.9, 179.9)
                    sel_achsen.append('[(%.4f):%d:(%.4f)]' % ((hi, st, lo) if (sp or 1) < 0 else (lo, st, hi)))
                else:  # altitude / zlev / depth
                    sel_achsen.append('[0]')
            monate = []
            for m in range(1, 13):
                ziel = os.path.join(CACHE, 'chl_%s_%d_%02d.nc' % (ds, jahr, m))
                if not os.path.exists(ziel):
                    zt = '[(%d-%02d-15T00:00:00Z)]' % (jahr, m)
                    sel = ''.join(zt if a is None else a for a in sel_achsen)
                    # ERDDAP verlangt eine vollständig prozentkodierte Abfrage (eckige Klammern sonst Fehler 404/400)
                    urls = [server + ds + '.nc?' + urllib.parse.quote(var + sel, safe=''),
                            server + ds + '.nc?' + var + urllib.parse.quote(sel, safe='():,.-TZ'),
                            server + ds + '.nc?' + var + sel]
                    if not any(lade(u, ziel, versuche=2, min_bytes=100_000, kopf=BROWSER) for u in urls):
                        raise IOError('Monat %d nicht ladbar' % m)
                d = netCDF4.Dataset(ziel)
                a = np.ma.filled(d.variables[var][:].astype(np.float32), np.nan).squeeze()
                lat = np.array(d.variables['latitude'][:])
                lon = np.array(d.variables['longitude'][:])
                d.close()
                if lon.max() > 180.5:  # 0…360 -> -180…180
                    k = np.argsort(((lon + 180) % 360) - 180)
                    lon = (((lon + 180) % 360) - 180)[k]
                    a = a[:, k]
                monate.append((a, lat, lon))
            felder = monate
            quelle = ds
            quelle_server = urllib.parse.urlparse(server).netloc
            break
        except Exception as e:
            log('  ', ds, 'nicht nutzbar:', e)
    if not felder:
        sys.exit('Chlorophyll-Daten nicht ladbar (NOAA CoastWatch)')
    gy = -90 + (np.arange(180 * Z) + 0.5) / Z
    gx = -180 + (np.arange(360 * Z) + 0.5) / Z
    blobs, mon, pos = [], [], 0
    for a, lat, lon in felder:
        iy = np.clip(np.searchsorted(lat[::-1] if lat[0] > lat[-1] else lat, gy), 0, len(lat) - 1)
        if lat[0] > lat[-1]:
            a = a[::-1]
        ix = np.clip(np.searchsorted(lon, gx), 0, len(lon) - 1)
        g = a[np.ix_(iy, ix)]
        # logarithmisch: 0,01 … 30 mg/m³ -> 0 … 250, 255 = keine Daten (Land, Wolken, Polarnacht)
        q = np.where(np.isfinite(g) & (g > 0), np.clip(np.round((np.log10(np.maximum(g, 0.01)) + 2) / 3.5 * 250), 0, 250), 255).astype(np.uint8)
        gz = gzip.compress(q.tobytes(), 9)
        mon.append([pos, len(gz)])
        blobs.append(gz)
        pos += len(gz)
    schreibe_paket(os.path.join(OUT, 'wasserfarbe.dat'), 'MSFA',
                   {'format': 'MSFA', 'name': 'Wasserfarbe (Chlorophyll) je Monat', 'zellen_pro_grad': Z, 'breite': 360 * Z, 'hoehe': 180 * Z, 'monate': mon, 'jahr': jahr,
                    'skala': 'uint8 = (log10(Chlorophyll mg/m³)+2)/3,5*250, 255 = keine Daten, Zeilen Süd->Nord',
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': ['NOAA ERDDAP (' + quelle_server + ') – ' + quelle]}, blobs)


# ---------------------------------------------------------------- 22 · Offshore-Bauwerke (Windparks, Plattformen)
def offshore():
    out = []
    # 1) Wikidata weltweit: Windparks und Bohr-/Förderplattformen
    for art, klassen in (('wind', ['offshore wind farm', 'wind farm']), ('plattform', ['oil platform', 'offshore platform', 'drilling rig', 'oil production platform'])):
        werte = ' '.join('"%s"@en' % k for k in klassen)
        for la in range(-60, 80, 10):
            for lo in range(-180, 180, 20):
                q = ('SELECT ?i ?iLabel ?c ?cap ?n WHERE { VALUES ?kl { %s } ?k rdfs:label ?kl . ?i wdt:P31 ?k .'
                     ' SERVICE wikibase:box { ?i wdt:P625 ?c . bd:serviceParam wikibase:cornerSouthWest "Point(%d %d)"^^geo:wktLiteral .'
                     ' bd:serviceParam wikibase:cornerNorthEast "Point(%d %d)"^^geo:wktLiteral . }'
                     ' OPTIONAL { ?i wdt:P2109 ?cap }'
                     ' SERVICE wikibase:label { bd:serviceParam wikibase:language "de,en,mul". } }') % (werte, lo, la, lo + 20, la + 10)
                j = wd_sparql(q, 'off_%s_%d_%d' % (art, la, lo))
                if not j:
                    continue
                for r in j['results']['bindings']:
                    try:
                        a, b = wd_punkt(r)
                    except Exception:
                        continue
                    name = r.get('iLabel', {}).get('value', '')
                    cap = None
                    try:
                        cap = float(r['cap']['value'])
                        if cap > 50000:  # Watt statt Megawatt
                            cap /= 1e6
                    except (KeyError, ValueError):
                        pass
                    n = None
                    try:
                        n = int(float(r['n']['value']))
                    except (KeyError, ValueError):
                        pass
                    out.append([round(a, 4), round(b, 4), art, name[:60], n, round(cap) if cap else None, 'wd'])
                time.sleep(0.6)
        log(art, len(out), 'Einträge')
    # 2) EMODnet (Europa): Windparks mit Turbinenzahl und Plattformen
    for typ, art in (('windfarmspoly', 'wind'), ('platforms', 'plattform')):
        try:
            url = ('https://ows.emodnet-humanactivities.eu/wfs?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=emodnet:%s'
                   '&OUTPUTFORMAT=application/json&SRSNAME=EPSG:4326') % typ
            p = lade(url, os.path.join(CACHE, 'emodnet_%s.json' % typ), versuche=2, min_bytes=1000, kopf=BROWSER)
            if not p:
                continue
            J = json.load(open(p, encoding='utf-8'))
            k = 0
            for f in J.get('features', []):
                g, pr = f.get('geometry') or {}, f.get('properties') or {}
                c = g.get('coordinates')
                if not c:
                    continue
                while isinstance(c[0], list):
                    c = c[0] if not isinstance(c[0][0], (int, float)) else [sum(x[0] for x in c) / len(c), sum(x[1] for x in c) / len(c)]
                lo_, la_ = float(c[0]), float(c[1])
                if abs(la_) > 90:  # Achsen vertauscht
                    la_, lo_ = lo_, la_
                name = str(pr.get('NAME') or pr.get('name') or pr.get('NAME_EN') or '')[:60]
                n = None
                for key in ('N_TURBINES', 'n_turbines', 'NUM_TURB', 'TURBINES'):
                    try:
                        n = int(float(pr[key]))
                        break
                    except (KeyError, TypeError, ValueError):
                        pass
                cap = None
                for key in ('POWER_MW', 'power_mw', 'CAPACITY'):
                    try:
                        cap = round(float(pr[key]))
                        break
                    except (KeyError, TypeError, ValueError):
                        pass
                status = str(pr.get('STATUS') or pr.get('status') or '').lower()
                if art == 'wind' and status and not any(w in status for w in ('production', 'operation', 'construction', 'betrieb')):
                    continue
                out.append([round(la_, 4), round(lo_, 4), art, name, n, cap, 'emodnet'])
                k += 1
            log('EMODnet', typ, k)
        except Exception as e:
            log('  EMODnet', typ, 'nicht nutzbar:', e)
    if not out:
        sys.exit('Keine Offshore-Bauwerke gefunden')
    # Doppelte (gleicher Ort aus zwei Quellen) zusammenführen, EMODnet bevorzugen
    out.sort(key=lambda x: 0 if x[6] == 'emodnet' else 1)
    fertig = []
    for o in out:
        if any(abs(o[0] - f[0]) < 0.05 and abs(o[1] - f[1]) < 0.08 and o[2] == f[2] for f in fertig):
            continue
        fertig.append(o)
    with gzip.open(os.path.join(OUT, 'offshore.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFO', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'felder': ['lat', 'lon', 'art', 'name', 'turbinen', 'mw', 'quelle'],
                   'quelle': 'Wikidata (CC0); EMODnet Human Activities (CC BY 4.0)', 'bauwerke': fertig}, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(fertig), 'Offshore-Bauwerke')


# ---------------------------------------------------------------- 23 · Ortsnamen (GeoNames)
def ortsnamen():
    z = lade('https://download.geonames.org/export/dump/cities1000.zip', os.path.join(CACHE, 'cities1000.zip'), min_bytes=1_000_000)
    if not z:
        sys.exit('GeoNames nicht ladbar')
    out = []
    with zipfile.ZipFile(z) as zf:
        with zf.open('cities1000.txt') as f:
            for zeile in io.TextIOWrapper(f, encoding='utf-8'):
                t = zeile.rstrip('\n').split('\t')
                if len(t) < 15 or t[6] != 'P':
                    continue
                try:
                    out.append([round(float(t[4]), 4), round(float(t[5]), 4), t[1][:40], int(t[14] or 0), t[8]])
                except ValueError:
                    pass
    out.sort(key=lambda x: -x[3])
    with gzip.open(os.path.join(OUT, 'ortsnamen.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFN2', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'felder': ['lat', 'lon', 'name', 'einwohner', 'land'],
                   'quelle': 'GeoNames (CC BY 4.0), Orte ab 1000 Einwohnern', 'orte': out}, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(out), 'Orte')


# ---------------------------------------------------------------- 24 · Tropische Wirbelstürme (IBTrACS)
def stuerme():
    import csv as _csv
    url = None
    for v in ('v04r01', 'v04r00'):
        u = 'https://www.ncei.noaa.gov/data/international-best-track-archive-for-climate-stewardship-ibtracs/%s/access/csv/ibtracs.since1980.list.%s.csv' % (v, v)
        p = lade(u, os.path.join(CACHE, 'ibtracs_%s.csv' % v), versuche=3, min_bytes=10_000_000)
        if p:
            url = p
            break
    if not url:
        sys.exit('IBTrACS nicht ladbar')
    st = {}
    with open(url, encoding='utf-8', errors='replace') as f:
        r = _csv.reader(f)
        kopf = next(r)
        next(r)  # Einheitenzeile
        ix = {k: kopf.index(k) for k in ('SID', 'SEASON', 'BASIN', 'NAME', 'ISO_TIME', 'LAT', 'LON', 'WMO_WIND', 'USA_WIND')}
        for t in r:
            iso = t[ix['ISO_TIME']]
            if not iso or iso[11:13] not in ('00', '06', '12', '18'):
                continue
            w = None
            for k in ('USA_WIND', 'WMO_WIND'):
                try:
                    w = int(float(t[ix[k]]))
                    break
                except ValueError:
                    pass
            try:
                la, lo = float(t[ix['LAT']]), float(t[ix['LON']])
            except ValueError:
                continue
            import calendar
            h = int((calendar.timegm(time.strptime(iso[:13], '%Y-%m-%d %H')) - 315532800) // 3600)
            s = st.setdefault(t[ix['SID']], {'n': t[ix['NAME']].title(), 'b': t[ix['BASIN']], 'y': int(t[ix['SEASON']] or 0), 'p': []})
            s['p'].append([h, round(la, 1), round(((lo + 180) % 360) - 180, 1), w if w is not None else -1])
    aus = []
    for sid, s in st.items():
        p = sorted(s['p'])
        winde = [q[3] for q in p if q[3] >= 0]
        if not winde or max(winde) < 34 or len(p) < 3:
            continue
        # fehlende Windwerte auffüllen
        letzter = winde[0]
        for q in p:
            if q[3] < 0:
                q[3] = letzter
            letzter = q[3]
        t0 = p[0][0]
        aus.append([s['n'] if s['n'] not in ('Not_Named', 'Unnamed', '') else 'ohne Namen', s['b'], s['y'], t0, max(winde),
                    [[(q[0] - t0) // 6, q[1], q[2], q[3]] for q in p]])
    with gzip.open(os.path.join(OUT, 'stuerme.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFS2', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                   'felder': ['name', 'becken', 'saison', 'start (Stunden seit 1980-01-01 UTC)', 'max. Wind kn', 'Punkte [6-h-Schritt, Breite, Länge, Wind kn]'],
                   'quelle': 'NOAA NCEI IBTrACS v04 (Knapp et al.), ab 1980', 'stuerme': aus}, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(aus), 'Stürme')


# ---------------------------------------------------------------- 25 · Himmel: Bewölkung, Sonne, Gewitter, Nebel (NOAA PSL)
def nc_lesen_alt(pfade, var, name):
    for p in pfade:
        r = nc_lesen(PSL + p, var, name)
        if r:
            return r
    return None


def himmel():
    tc = nc_lesen_alt(['ncep.reanalysis.derived/other_gauss/tcdc.eatm.mon.ltm.1991-2020.nc', 'ncep.reanalysis.derived/other_gauss/tcdc.eatm.mon.ltm.nc'], 'tcdc', 'tcdc.nc')
    cp = nc_lesen_alt(['ncep.reanalysis.derived/surface_gauss/cprat.sfc.mon.ltm.1991-2020.nc', 'ncep.reanalysis.derived/surface_gauss/cprat.sfc.mon.ltm.nc'], 'cprat', 'cprat.nc')
    rh = nc_lesen_alt(['ncep.reanalysis.derived/surface/rhum.sig995.mon.ltm.1991-2020.nc', 'ncep.reanalysis.derived/surface/rhum.sig995.mon.ltm.nc'], 'rhum', 'rhum.nc')
    t = nc_lesen_alt(['ncep.reanalysis.derived/surface/air.sig995.mon.ltm.1991-2020.nc'], 'air', 'air.nc')
    ss = nc_lesen_alt(['godas/Derived/pottmp.mon.ltm.1991-2020.nc'], 'pottmp', 'pottmp.nc')
    if not (tc and cp and rh and t and ss):
        sys.exit('Himmelsdaten unvollständig')
    TC, CP, RH, T, SST = auf_raster(*tc), auf_raster(*cp), auf_raster(*rh), auf_raster(*t), auf_raster(*ss)
    if np.nanmean(T) > 100:
        T = T - 273.15
    if np.nanmean(SST[np.isfinite(SST)]) > 100:
        SST = SST - 273.15
    CPd = CP * 86400.0  # mm/Tag
    gewitter = np.clip(CPd / 6.0, 0, 1) * 100
    warm_ueber_kalt = np.clip((T - np.where(np.isfinite(SST), SST, T) + 1.0) / 3.0, 0, 1)
    nebel = np.clip((RH - 80) / 18.0, 0, 1) * warm_ueber_kalt * 100
    nebel = np.where(np.isfinite(SST), nebel, np.clip((RH - 85) / 15.0, 0, 1) * 30)
    sonne = np.clip(100 - TC * 0.9, 5, 100)
    felder = {'wolken': TC, 'sonne': sonne, 'gewitter': gewitter, 'nebel': nebel}
    index, blobs, pos = {}, [], 0
    for k, a in felder.items():
        q = np.where(np.isfinite(a), np.clip(np.round(a), 0, 100), 255).astype(np.uint8)
        gz = gzip.compress(q.tobytes(), 9)
        index[k] = [pos, len(gz)]
        blobs.append(gz)
        pos += len(gz)
        log(k, 'Mittel', round(float(np.nanmean(a)), 1))
    schreibe_paket(os.path.join(OUT, 'himmel.dat'), 'MSFH',
                   {'format': 'MSFH', 'name': 'Bewölkung, Sonne, Gewitter und Nebel je Monat', 'gitter': '12 Monate x 180 x 360 (1°, Süd->Nord, -180..180)', 'felder': index,
                    'einheiten': {'wolken': '% Bedeckung', 'sonne': '% der möglichen Sonnenstunden (geschätzt)', 'gewitter': 'Index 0–100 aus konvektivem Niederschlag',
                                  'nebel': 'Index 0–100 aus Luftfeuchte und warmer Luft über kaltem Wasser'},
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': ['NOAA PSL NCEP/NCAR Reanalyse, Monatsmittel 1991–2020', 'NOAA NCEP GODAS']}, blobs)


# ---------------------------------------------------------------- 26 · Seekabel und Pipelines
def kabel():
    linien = []
    J = None
    for u in ('https://www.submarinecablemap.com/api/v3/cable/cable-geo.json',
              'https://raw.githubusercontent.com/telegeography/www.submarinecablemap.com/master/web/public/api/v3/cable/cable-geo.json',
              'https://raw.githubusercontent.com/telegeography/www.submarinecablemap.com/master/public/api/v3/cable/cable-geo.json'):
        p = lade(u, os.path.join(CACHE, 'cable-geo.json'), versuche=2, min_bytes=100_000, kopf=BROWSER)
        if p:
            J = json.load(open(p, encoding='utf-8'))
            break
    if not J:
        sys.exit('Seekabelkarte nicht ladbar')
    for f in J.get('features', []):
        g = f.get('geometry') or {}
        name = str((f.get('properties') or {}).get('name') or '')[:60]
        teile = g.get('coordinates') or []
        if g.get('type') == 'LineString':
            teile = [teile]
        for t in teile:
            pts = [[round(c[1], 3), round(c[0], 3)] for c in t]
            if len(pts) >= 2:
                linien.append(['kabel', name, pts])
    log(len(linien), 'Kabelabschnitte')
    try:
        url = ('https://ows.emodnet-humanactivities.eu/wfs?SERVICE=WFS&VERSION=2.0.0&REQUEST=GetFeature&TYPENAMES=emodnet:pipelines'
               '&OUTPUTFORMAT=application/json&SRSNAME=EPSG:4326')
        p = lade(url, os.path.join(CACHE, 'emodnet_pipelines.json'), versuche=2, min_bytes=1000, kopf=BROWSER)
        if p:
            k = 0
            for f in json.load(open(p, encoding='utf-8')).get('features', []):
                g = f.get('geometry') or {}
                teile = g.get('coordinates') or []
                if g.get('type') == 'LineString':
                    teile = [teile]
                for t in teile:
                    pts = [[round(c[1], 3), round(c[0], 3)] for c in t if len(c) >= 2]
                    if pts and abs(pts[0][0]) > 90:
                        pts = [[b, a] for a, b in pts]
                    if len(pts) >= 2:
                        linien.append(['pipeline', str((f.get('properties') or {}).get('name') or '')[:60], pts])
                        k += 1
            log(k, 'Pipelineabschnitte (EMODnet)')
    except Exception as e:
        log('  Pipelines nicht nutzbar:', e)
    with gzip.open(os.path.join(OUT, 'kabel.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFK2', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'felder': ['art', 'name', 'punkte [Breite, Länge]'],
                   'quelle': 'TeleGeography Submarine Cable Map (CC BY-SA 4.0); EMODnet Human Activities (CC BY 4.0)', 'linien': linien}, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(linien), 'Linien')


# ---------------------------------------------------------------- 27 · Schiffstypen nach Gebiet (Weltbank, AIS 2015–2021)
SCHIFFSTYPEN = {'fracht': ['commercial', 'cargo'], 'tanker': ['oil', 'gas'], 'passagier': ['passenger'], 'fischerei': ['fishing'], 'freizeit': ['leisure']}


def _typ_band(args):
    tif, r, B, Z, ziel = args
    import rasterio
    from rasterio.windows import from_bounds
    from rasterio.enums import Resampling
    if os.path.exists(ziel):
        return r
    s = -90 + r * B
    with rasterio.open(tif) as ds:
        win = from_bounds(-180, s, 180, s + B, ds.transform)
        a = ds.read(1, window=win, out_shape=(B * Z, 360 * Z), resampling=Resampling.average, boundless=True, fill_value=0).astype(np.float32)[::-1, :]
    a[~np.isfinite(a)] = 0
    a[a < 0] = 0
    np.savez_compressed(ziel, q=np.clip(np.round(np.log10(1 + a) * 40), 0, 255).astype(np.uint8))
    return r


def schiffstypen():
    from concurrent.futures import ProcessPoolExecutor
    Z, B = 10, 5
    links = worldbank_zips(SCHIFFSTYPEN)
    if not links:
        sys.exit('Keine Schiffstyp-Dateien im Weltbank-Katalog gefunden')
    for typ, url in links.items():
        fertig = all(os.path.exists(os.path.join(CACHE, 'st_%s_%02d.npz' % (typ, r))) for r in range(180 // B))
        if fertig:
            log(typ, 'bereits fertig (gespeichert)')
            continue
        if time.time() - T0 > 4.6 * 3600:
            sys.exit('Zeitlimit erreicht – Zwischenstand gesichert, bitte „schiffstypen“ erneut starten')
        z = lade(url, os.path.join(CACHE, 'st_%s.zip' % typ), min_bytes=10_000_000)
        if not z:
            log('  ', typ, 'nicht ladbar – übersprungen')
            continue
        tif = os.path.join(CACHE, 'st_%s.tif' % typ)
        with zipfile.ZipFile(z) as zf:
            name = [n for n in zf.namelist() if n.lower().endswith('.tif')][0]
            log('Entpacke', typ, name)
            with zf.open(name) as q, open(tif, 'wb') as f:
                while True:
                    b = q.read(1 << 24)
                    if not b:
                        break
                    f.write(b)
        os.remove(z)
        auftraege = [(tif, r, B, Z, os.path.join(CACHE, 'st_%s_%02d.npz' % (typ, r))) for r in range(180 // B)]
        with ProcessPoolExecutor(max(1, min(4, os.cpu_count() or 2))) as ex:
            for r in ex.map(_typ_band, auftraege):
                if time.time() - T0 > 5.2 * 3600:
                    sys.exit('Zeitlimit erreicht – Zwischenstand gesichert, bitte „schiffstypen“ erneut starten')
        os.remove(tif)
        log(typ, 'fertig')
    typen = list(SCHIFFSTYPEN)
    N = B * Z
    index, blobs, pos = {}, [], 0
    for r in range(180 // B):
        baender = []
        for typ in typen:
            p = os.path.join(CACHE, 'st_%s_%02d.npz' % (typ, r))
            baender.append(np.load(p)['q'] if os.path.exists(p) else np.zeros((N, 360 * Z), np.uint8))
        for c in range(360 // B):
            teile = [np.ascontiguousarray(b[:, c * N:(c + 1) * N]) for b in baender]
            if not any(t.any() for t in teile):
                continue
            gz = gzip.compress(b''.join(t.tobytes() for t in teile), 9)
            index['%d_%d' % (r, c)] = [pos, len(gz)]
            blobs.append(gz)
            pos += len(gz)
    schreibe_paket(os.path.join(OUT, 'schiffstypen.dat'), 'MSFY',
                   {'format': 'MSFY', 'name': 'Schiffsverkehr nach Schiffstyp', 'zellen_pro_grad': Z, 'block': B, 'blocks': index, 'typen': typen,
                    'vorhanden': [t for t in typen if t in links], 'skala': 'je Typ eine Ebene uint8 = 40*log10(1+AIS-Positionen), Zeilen Süd->Nord',
                    'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'sources': ['Weltbank / IMF – Global Shipping Traffic Density (AIS 2015–2021)']}, blobs)


# ---------------------------------------------------------------- 28 · Erdmagnetfeld: Missweisung und magnetische Breite (IGRF)
def igrf_koeffizienten():
    for u in ('https://www.ngdc.noaa.gov/IAGA/vmod/coeffs/igrf14coeffs.txt', 'https://www.ncei.noaa.gov/IAGA/vmod/coeffs/igrf14coeffs.txt',
              'https://www.ngdc.noaa.gov/IAGA/vmod/coeffs/igrf13coeffs.txt'):
        p = lade(u, os.path.join(CACHE, u.rsplit('/', 1)[-1]), versuche=2, min_bytes=10_000, kopf=BROWSER)
        if p:
            return p
    return None


def igrf_lesen(p, jahr):
    g, h = {}, {}
    epochen = None
    for z in open(p, encoding='utf-8', errors='replace'):
        t = z.split()
        if not t:
            continue
        if t[0] in ('g/h', 'c/s') and epochen is None and len(t) > 5:
            continue
        if t[0] == 'g/h' and 'n' in t:
            continue
        if t[0] in ('c/s',):
            epochen = t
            continue
        if t[0] in ('g', 'h'):
            n, m = int(t[1]), int(t[2])
            werte = [float(x) for x in t[3:]]
            basis, sv = werte[-2], werte[-1]  # letzte Epoche und jährliche Änderung
            letzte = 2025.0 if 'igrf14' in p else 2020.0
            v = basis + sv * (jahr - letzte)
            (g if t[0] == 'g' else h)[(n, m)] = v
    return g, h


def igrf_feld(g, h, lat, lon):
    """Nord-, Ost-Komponente (nT) auf der Erdoberfläche (Kugelnäherung) für Gitter lat, lon (Grad)."""
    nmax = max(n for n, m in g)
    th = np.radians(90.0 - lat)
    ph = np.radians(lon)
    ct, st = np.cos(th), np.maximum(np.sin(th), 1e-6)
    P = {(0, 0): np.ones_like(th)}
    dP = {(0, 0): np.zeros_like(th)}
    for n in range(1, nmax + 1):
        for m in range(0, n + 1):
            if n == m:
                if n == 1:
                    P[(1, 1)] = st
                    dP[(1, 1)] = ct
                else:
                    k = math.sqrt((2 * n - 1) / (2 * n))
                    P[(n, n)] = k * st * P[(n - 1, n - 1)]
                    dP[(n, n)] = k * (ct * P[(n - 1, n - 1)] + st * dP[(n - 1, n - 1)])
            else:
                a = (2 * n - 1) / math.sqrt(n * n - m * m)
                b = math.sqrt(((n - 1) ** 2 - m * m) / (n * n - m * m)) if n - 2 >= m else 0.0
                P[(n, m)] = a * ct * P[(n - 1, m)] - (b * P[(n - 2, m)] if b else 0)
                dP[(n, m)] = a * (ct * dP[(n - 1, m)] - st * P[(n - 1, m)]) - (b * dP[(n - 2, m)] if b else 0)
    X = np.zeros_like(th)
    Y = np.zeros_like(th)
    for (n, m), gv in g.items():
        hv = h.get((n, m), 0.0)
        cm, sm = np.cos(m * ph), np.sin(m * ph)
        X += (gv * cm + hv * sm) * dP[(n, m)]
        Y += m * (gv * sm - hv * cm) * P[(n, m)] / st
    return X, Y  # X = -B_theta (Norden), Y = B_phi (Osten)


def magnetfeld():
    p = igrf_koeffizienten()
    if not p:
        sys.exit('IGRF-Koeffizienten nicht ladbar')
    jahr = float(time.gmtime().tm_year + 1)
    g, h = igrf_lesen(p, jahr)
    g2, h2 = igrf_lesen(p, jahr + 1)
    lat = np.arange(-89.5, 90, 1.0)
    lon = np.arange(-179.5, 180, 1.0)
    LA, LO = np.meshgrid(lat, lon, indexing='ij')
    X, Y = igrf_feld(g, h, LA, LO)
    X2, Y2 = igrf_feld(g2, h2, LA, LO)
    D = np.degrees(np.arctan2(Y, X))
    D2 = np.degrees(np.arctan2(Y2, X2))
    dD = ((D2 - D + 180) % 360) - 180
    # magnetische (geomagnetische) Breite aus dem Dipolanteil
    g10, g11, h11 = g[(1, 0)], g[(1, 1)], h[(1, 1)]
    B0 = math.sqrt(g10 ** 2 + g11 ** 2 + h11 ** 2)
    pol_la = 90 - math.degrees(math.acos(-g10 / B0))
    pol_lo = math.degrees(math.atan2(-h11, -g11))
    r = np.radians
    mlat = np.degrees(np.arcsin(np.sin(r(LA)) * math.sin(r(pol_la)) + np.cos(r(LA)) * math.cos(r(pol_la)) * np.cos(r(LO - pol_lo))))
    for n, a, b in [('Kiel', 54.3, 10.1), ('New York', 40.7, -74.0), ('Kapstadt', -33.9, 18.4), ('Tromsø', 69.6, 19.0), ('Sydney', -33.9, 151.2)]:
        i, k = int(a + 90), int(b + 180)
        log('Missweisung %-9s %+.1f°  magn. Breite %.1f°' % (n, D[i, k], mlat[i, k]))
    with gzip.open(os.path.join(OUT, 'magnetfeld.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFM2', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'epoche': jahr,
                   'gitter': '180 Breiten (Süd->Nord, Zellmitten) x 360 Längen (-180..180), 1°',
                   'missweisung_zehntelgrad': np.round(D * 10).astype(int).ravel().tolist(), 'aenderung_hundertstelgrad_pro_jahr': np.round(dD * 100).astype(int).ravel().tolist(),
                   'magn_breite_zehntelgrad': np.round(mlat * 10).astype(int).ravel().tolist(), 'pol': [round(pol_la, 2), round(pol_lo, 2)],
                   'quelle': 'IAGA International Geomagnetic Reference Field (IGRF), Kugelnäherung'}, f, separators=(',', ':'))
    log('Fertig: magnetfeld.json.gz')


# ---------------------------------------------------------------- 29 · Krankenhäuser in Hafennähe (Wikidata)
def krankenhaeuser():
    out, seen, fehl = [], set(), 0
    kern = ('?beds', '?i wdt:P31/wdt:P279* wd:Q16917 . OPTIONAL { ?i wdt:P6801 ?beds }')
    for i, (k, ps) in enumerate(hafen_felder()):
        if time.time() - T0 > 5.1 * 3600:
            sys.exit('Zeitlimit erreicht – bitte „krankenhaeuser“ erneut starten')
        j = wd_box_abfrage(kern, 'kh_%d_%d' % k, ps, 0.35)
        if j is None:
            fehl += 1
            continue
        for r in j['results']['bindings']:
            qid = r['i']['value'].rsplit('/', 1)[-1]
            name = r.get('iLabel', {}).get('value', '')
            if qid in seen or not name or name == qid:
                continue
            seen.add(qid)
            try:
                a, b = wd_punkt(r)
            except Exception:
                continue
            beds = None
            try:
                beds = int(float(r['beds']['value']))
            except (KeyError, ValueError):
                pass
            out.append([round(a, 5), round(b, 5), name[:70], beds])
        if i % 40 == 0:
            log('Feld', i, '–', len(out), 'Krankenhäuser')
        time.sleep(1.0)
    with gzip.open(os.path.join(OUT, 'krankenhaeuser.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFK3', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'felder': ['lat', 'lon', 'name', 'betten'],
                   'quelle': 'Wikidata (CC0)', 'krankenhaeuser': out}, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(out), 'Krankenhäuser,', fehl, 'Felder ohne Antwort')


# ---------------------------------------------------------------- 30 · Flughäfen (OurAirports)
def flughaefen():
    p = lade('https://davidmegginson.github.io/ourairports-data/airports.csv', os.path.join(CACHE, 'airports.csv'), min_bytes=1_000_000)
    if not p:
        p = lade('https://ourairports.com/data/airports.csv', os.path.join(CACHE, 'airports.csv'), min_bytes=1_000_000, kopf=BROWSER)
    if not p:
        sys.exit('OurAirports nicht ladbar')
    out = []
    with open(p, encoding='utf-8', errors='replace') as f:
        for r in csv.DictReader(f):
            typ = r.get('type', '')
            if typ not in ('large_airport', 'medium_airport', 'heliport') or (typ == 'heliport' and 'hospital' not in (r.get('name', '') + r.get('keywords', '')).lower()):
                continue
            try:
                out.append([round(float(r['latitude_deg']), 4), round(float(r['longitude_deg']), 4), r['name'][:60], (r.get('iata_code') or '')[:3],
                            {'large_airport': 'G', 'medium_airport': 'M', 'heliport': 'H'}[typ], r.get('municipality', '')[:30], r.get('iso_country', ''),
                            1 if r.get('scheduled_service') == 'yes' else 0])
            except (KeyError, ValueError):
                pass
    with gzip.open(os.path.join(OUT, 'flughaefen.json.gz'), 'wt', encoding='utf-8') as f:
        json.dump({'format': 'MSFF2', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
                   'felder': ['lat', 'lon', 'name', 'iata', 'typ (G groß, M mittel, H Klinik-Hubschrauberlandeplatz)', 'ort', 'land', 'linienflug'],
                   'quelle': 'OurAirports (gemeinfrei)', 'flughaefen': out}, f, ensure_ascii=False, separators=(',', ':'))
    log('Fertig:', len(out), 'Flughäfen und Klinik-Landeplätze')


# ---------------------------------------------------------------- 31 · LNG-Bunkerhäfen
LNG_HAEFEN = [  # Name, Breite, Länge, Art (STS = Bunkerschiff, LKW, Terminal), Hinweis
    ['Rotterdam', 51.90, 4.30, 'STS, LKW, Terminal', 'größter LNG-Bunkerhafen Europas'], ['Zeebrugge', 51.34, 3.20, 'STS, Terminal', ''],
    ['Antwerpen', 51.27, 4.33, 'STS', ''], ['Amsterdam', 52.38, 4.90, 'STS, LKW', ''], ['Hamburg', 53.54, 9.95, 'LKW, STS', ''],
    ['Bremerhaven', 53.55, 8.58, 'STS', ''], ['Wilhelmshaven', 53.52, 8.15, 'STS', ''], ['Brunsbüttel', 53.89, 9.14, 'STS', ''],
    ['Rostock', 54.15, 12.10, 'STS', ''], ['Kiel', 54.32, 10.14, 'LKW', 'nur kleinere Mengen'], ['Göteborg', 57.70, 11.95, 'STS', ''],
    ['Stockholm', 59.33, 18.10, 'STS', ''], ['Nynäshamn', 58.90, 17.96, 'STS, Terminal', ''], ['Helsinki', 60.15, 24.95, 'STS', ''],
    ['Tallinn', 59.45, 24.76, 'STS', ''], ['Oslo', 59.90, 10.73, 'LKW', ''], ['Bergen', 60.40, 5.32, 'LKW, STS', ''],
    ['Southampton', 50.90, -1.40, 'LKW, STS', ''], ['Barcelona', 41.35, 2.17, 'STS, LKW', ''], ['Valencia', 39.45, -0.32, 'LKW', ''],
    ['Palma de Mallorca', 39.55, 2.63, 'LKW', ''], ['Málaga', 36.71, -4.42, 'LKW', ''], ['Gibraltar', 36.13, -5.35, 'STS, Terminal', ''],
    ['Sines', 37.95, -8.87, 'LKW', ''], ['Las Palmas', 28.14, -15.42, 'LKW, STS', ''], ['Santa Cruz de Tenerife', 28.47, -16.24, 'LKW', ''],
    ['Marseille', 43.33, 5.35, 'STS, LKW', ''], ['La Spezia', 44.10, 9.83, 'STS, LKW', ''], ['Genua', 44.41, 8.91, 'STS', 'seit 2025'],
    ['Civitavecchia', 42.09, 11.79, 'STS', ''], ['Neapel', 40.84, 14.26, 'STS', 'seit 2026'], ['Port Canaveral', 28.41, -80.62, 'STS', ''],
    ['Jacksonville', 30.40, -81.55, 'STS, LKW', ''], ['Port Everglades', 26.09, -80.12, 'STS, Land', ''], ['Miami', 25.77, -80.17, 'STS', ''],
    ['Galveston', 29.31, -94.79, 'STS', ''], ['Vancouver', 49.29, -123.11, 'STS', 'seit 2024'], ['Roatán', 16.32, -86.53, 'STS', 'seit 2026'],
    ['Singapur', 1.26, 103.82, 'STS, Terminal', 'größter LNG-Bunkerhafen weltweit'], ['Shanghai', 31.23, 121.49, 'STS', ''],
    ['Yokohama', 35.45, 139.65, 'STS', ''], ['Busan', 35.10, 129.04, 'STS', ''], ['Abu Dhabi (Khalifa)', 24.80, 54.65, 'STS', ''],
    ['Zhoushan', 30.00, 122.10, 'STS', ''], ['Ulsan', 35.50, 129.38, 'STS', ''],
]


def lng_bunker():
    json.dump({'format': 'MSFL2', 'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'felder': ['name', 'lat', 'lon', 'art', 'hinweis'],
               'hinweis': 'Vereinfachte Spieldaten, Stand Ende 2026 – nach Hafen- und Branchenmeldungen (SEA-LNG, Hafenbehörden); keine Garantie für Verfügbarkeit',
               'haefen': LNG_HAEFEN}, open(os.path.join(OUT, 'lng_bunker.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    log('Fertig: lng_bunker.json mit', len(LNG_HAEFEN), 'Häfen')


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    was = sys.argv[1] if len(sys.argv) > 1 else ''
    {'grundkarte': grundkarte, 'haefen': haefen, 'verkehr': verkehr, 'seezeichen': seezeichen, 'klima': klima,
     'hindernisse': hindernisse, 'wetter_tage': wetter_tage, 'landmarken': landmarken, 'zeitzonen': zeitzonen, 'feiertage': feiertage, 'tiefen': tiefen, 'hoehen': hoehen,
     'landbedeckung': landbedeckung, 'gebaeude': gebaeude, 'nachtlichter': nachtlichter, 'gezeiten': gezeiten, 'meereis': meereis,
     'umweltzonen': umweltzonen, 'wale': wale, 'seegebiete': seegebiete,
     'wasserfarbe': wasserfarbe, 'offshore': offshore, 'ortsnamen': ortsnamen, 'stuerme': stuerme, 'himmel': himmel, 'kabel': kabel,
     'schiffstypen': schiffstypen, 'magnetfeld': magnetfeld, 'krankenhaeuser': krankenhaeuser, 'flughaefen': flughaefen, 'lng_bunker': lng_bunker}[was]()
