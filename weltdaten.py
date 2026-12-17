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

Gemeinsames Paketformat (.dat):  4 Zeichen Kennung | uint32 Version | uint32 Kopflänge | JSON-Kopf | gzip-Blöcke
"""
import csv, gzip, io, json, math, os, struct, sys, time, urllib.error, urllib.parse, urllib.request, zipfile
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


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    was = sys.argv[1] if len(sys.argv) > 1 else ''
    {'grundkarte': grundkarte, 'haefen': haefen, 'verkehr': verkehr, 'seezeichen': seezeichen, 'klima': klima,
     'hindernisse': hindernisse, 'wetter_tage': wetter_tage, 'landmarken': landmarken, 'zeitzonen': zeitzonen, 'feiertage': feiertage, 'tiefen': tiefen, 'hoehen': hoehen}[was]()
