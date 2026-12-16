"""
Weltdaten für TUI Cruises Kapitän – baut weltweite Zusatzpakete für den Ordner regionen/.

  python weltdaten.py grundkarte   -> out/welt_kueste.dat      Landmaske der ganzen Welt (1/512°, ≈ 200 m)
  python weltdaten.py haefen       -> out/welthaefen.json      World Port Index (NGA Pub. 150)
  python weltdaten.py verkehr      -> out/verkehr_welt.dat     Schiffsverkehrsdichte (IMF/Weltbank, AIS 2015–2021)
  python weltdaten.py seezeichen   -> out/seezeichen_welt.json.gz  Leuchtfeuer, Verkehrstrennungsgebiete, Anker- und Sperrgebiete (OpenStreetMap)
  python weltdaten.py klima        -> out/klima_welt.dat       Monatsklima: Wind, Lufttemperatur, Wassertemperatur, Strömung, Seegang

Gemeinsames Paketformat (.dat):  4 Zeichen Kennung | uint32 Version | uint32 Kopflänge | JSON-Kopf | gzip-Blöcke
"""
import csv, gzip, io, json, math, os, struct, sys, time, urllib.parse, urllib.request, zipfile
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


# ---------------------------------------------------------------- 2 · Welthäfen
def haefen():
    urls = ['https://msi.nga.mil/api/publications/download?key=16694622/SFH00000/UpdatedPub150.csv&type=download',
            'https://ckan.rdas.live/dataset/ef461b79-7a50-4ffc-8327-31d71a690c6b/resource/23538e38-830f-4df1-b69d-4469fa6ee7af/download/updatedpub150.csv']
    p = None
    for u in urls:
        p = lade(u, os.path.join(CACHE, 'wpi.csv'), min_bytes=500_000)
        if p:
            break
    if not p:
        sys.exit('World Port Index nicht ladbar')
    raw = open(p, 'rb').read()
    try:
        txt = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        txt = raw.decode('latin-1')
    rows = list(csv.DictReader(io.StringIO(txt)))
    log(len(rows), 'Einträge, Spalten:', list(rows[0].keys())[:12], '…')
    cols = list(rows[0].keys())

    def col(*teile):
        for c in cols:
            cl = c.lower()
            if all(t in cl for t in teile):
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
                e[k] = v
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
    with zipfile.ZipFile(z) as zf:
        tif = [n for n in zf.namelist() if n.lower().endswith('.tif')][0]
    Z, B = 40, 5  # 0,025° Zellen, 5°-Blöcke
    N = Z * B
    index, blobs, pos = {}, [], 0
    with rasterio.open('/vsizip/' + z + '/' + tif) as ds:
        log('Raster', ds.width, 'x', ds.height, ds.bounds)
        for r in range(180 // B):
            s = -90 + r * B
            for c in range(360 // B):
                w = -180 + c * B
                win = from_bounds(w, s, w + B, s + B, ds.transform)
                a = ds.read(1, window=win, out_shape=(N, N), resampling=Resampling.average, boundless=True, fill_value=0).astype(np.float64)[::-1, :]
                a[~np.isfinite(a)] = 0
                a[a < 0] = 0
                if a.max() < 1:
                    continue
                q = np.clip(np.round(np.log10(1 + a) * 32), 0, 255).astype(np.uint8)  # logarithmisch, 0–255
                if not q.any():
                    continue
                gz = gzip.compress(q.tobytes(), 9)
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


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    was = sys.argv[1] if len(sys.argv) > 1 else ''
    {'grundkarte': grundkarte, 'haefen': haefen, 'verkehr': verkehr, 'seezeichen': seezeichen, 'klima': klima}[was]()
