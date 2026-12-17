#!/usr/bin/env python3
"""
Baut ein Regionspaket (.dat) für das Spiel "TUI Cruises Kapitän".

Zwischenstände (cache/osm_*.npz, cache/kacheln_<region>/) erlauben das Weitermachen nach einem Abbruch.

Quellen (werden beim Lauf geladen):
  - Küsten/Land:   OpenStreetMap Land-Polygone (osmdata.openstreetmap.de), Lizenz ODbL
  - Gelände:       Copernicus DEM GLO-30 (AWS Open Data), © DLR/Airbus, ESA
  - Wassertiefen:  GMRT GridServer (enthält GEBCO), Lamont-Doherty Earth Observatory
  - Gebäude, Seezeichen: OpenStreetMap über Geofabrik-Auszüge, Lizenz ODbL

Paketformat (Version 1):
  'MSFW' | uint32 Version | uint32 Länge Kopf | Kopf (JSON, UTF-8) | Datenblöcke (jeweils gzip)
  Kopf.tiles[i]: id, bbox, kind, n, h=[off,len], coast=[off,len], bld=[off,len], nb
  - h:     n*n int16, Höhe in Dezimetern (Wasser negativ), Zeilen von Nord nach Süd
  - coast: int32 Ringanzahl, int32 Punktzahl je Ring, float32 Länge/Breite je Punkt
  - bld:   float32 je Gebäude: Länge, Breite, Seite a (m), Seite b (m), Winkel (Grad), Höhe (m), Typ
  Kopf.seamarks = [off,len] -> gzip JSON-Liste der Seezeichen
"""
import argparse, gzip, hashlib, io, json, math, os, shutil, struct, subprocess, sys, time, urllib.request, urllib.error, zipfile
import numpy as np

TILE = 0.25
N_KUESTE, N_LAND, N_WASSER = 257, 129, 33
FORMAT_VERSION = 1
LAND_ZIP_URL = 'https://osmdata.openstreetmap.de/download/land-polygons-split-4326.zip'
DEM_URL = 'https://copernicus-dem-30m.s3.amazonaws.com/{n}/{n}.tif'
GMRT_URL = 'https://www.gmrt.org/services/GridServer?north={n}&west={w}&east={e}&south={s}&layer=topo&format=geotiff&resolution={res}'
GEOFABRIK_URL = 'https://download.geofabrik.de/{p}-latest.osm.pbf'

T0 = time.time()
OSM_STAND = {'ok': []}

# Nur IPv4 verwenden: GitHub-Rechner haben kein IPv6, manche Server liefern zuerst eine IPv6-Adresse
# ("Network is unreachable"). Gibt es keine IPv4-Adresse, bleibt alles wie gehabt.
import socket
_gai = socket.getaddrinfo
def _gai4(host, *a, **k):
    r = _gai(host, *a, **k)
    v4 = [x for x in r if x[0] == socket.AF_INET]
    return v4 or r
socket.getaddrinfo = _gai4
def log(*a):
    print('[%6.0fs]' % (time.time() - T0), *a, flush=True)


def download(url, path, tries=6):
    if os.path.exists(path) and os.path.getsize(path) > 0:
        return path
    for k in range(tries):
        try:
            log('Lade', url)
            req = urllib.request.Request(url, headers={'User-Agent': 'mein-schiff-welt/1.0 (Spiel-Datenaufbereitung)'})
            with urllib.request.urlopen(req, timeout=900) as r, open(path + '.part', 'wb') as f:
                shutil.copyfileobj(r, f, 1 << 20)
            os.replace(path + '.part', path)
            return path
        except urllib.error.HTTPError as e:
            if e.code == 404:
                log('  nicht vorhanden (HTTP 404)')
                return None
            log('  Fehler', e, '- neuer Versuch (Server drosselt evtl. wegen vieler gleichzeitiger Läufe)')
            if e.code in (403, 429):
                time.sleep(60 * (k + 1))
        except Exception as e:
            log('  Fehler', e, '- neuer Versuch')
        try:
            os.remove(path + '.part')
        except OSError:
            pass
        time.sleep(min(120, 15 * (k + 1)))
    return None


def speicher():
    """Belegter Arbeitsspeicher in MB (für das Protokoll)."""
    try:
        with open('/proc/self/status') as f:
            for z in f:
                if z.startswith('VmRSS'):
                    return int(z.split()[1]) // 1024
    except Exception:
        pass
    return -1


# ---------------------------------------------------------------- Land-Polygone
def load_land(cache, bbox):
    import shapely
    from pyogrio.raw import read as ogr_read
    z = download(LAND_ZIP_URL, os.path.join(cache, 'land-polygons-split-4326.zip'))
    if not z:
        sys.exit('Land-Polygone konnten nicht geladen werden.')
    with zipfile.ZipFile(z) as zf:
        shp = [n for n in zf.namelist() if n.endswith('.shp')][0]
    path = '/vsizip/' + z + '/' + shp
    log('Lese Land-Polygone im Gebiet', bbox)
    res = ogr_read(path, bbox=tuple(bbox), read_geometry=True)
    geoms = shapely.from_wkb(res[2])
    log('  %d Land-Polygonteile' % len(geoms))
    return geoms, shapely.STRtree(geoms)


def land_in_box(geoms, tree, box, mit_piers=True):
    import shapely
    idx = tree.query(box)
    parts = [shapely.intersection(geoms[i], box) for i in idx] if len(idx) else []
    parts = [p for p in parts if not p.is_empty]
    if not parts:
        if not mit_piers or PIERS['tree'] is None or not len(PIERS['tree'].query(box)):
            return None
        u = shapely.Polygon()
    else:
        u = shapely.union_all(parts)
    if WASSER['tree'] is not None and not u.is_empty:
        wi = WASSER['tree'].query(box)
        if len(wi):
            wp = [shapely.intersection(WASSER['geoms'][i], box) for i in wi]
            wp = [x for x in wp if not x.is_empty]
            if wp:
                try:
                    u = shapely.difference(u, shapely.union_all(wp))
                except Exception:
                    pass
    if mit_piers and PIERS['tree'] is not None:
        pi = PIERS['tree'].query(box)
        if len(pi):
            pp = [shapely.intersection(PIERS['geoms'][i], box) for i in pi]
            pp = [x for x in pp if not x.is_empty]
            if pp:
                try:
                    u = shapely.union_all([u] + pp) if not u.is_empty else shapely.union_all(pp)
                except Exception:
                    pass
    return None if u.is_empty else u


WASSER = {'geoms': None, 'tree': None}
PIERS = {'geoms': None, 'tree': None}


# ---------------------------------------------------------------- Kachelplan
def plan_tiles(bbox, geoms, tree, plan_path=None):
    import shapely
    w0, s0, e0, n0 = bbox
    cols = int(math.ceil((e0 - w0) / TILE)); rows = int(math.ceil((n0 - s0) / TILE))
    frac = {}
    # Zwischenstand des Kachelplans: ein Folgelauf rechnet nur die noch fehlenden Kacheln
    if plan_path and os.path.exists(plan_path):
        try:
            frac = {tuple(int(x) for x in k.split('_')): v for k, v in json.load(open(plan_path)).items()}
            log('Kachelplan: %d von %d Kacheln aus Zwischenstand' % (len(frac), rows * cols))
        except Exception:
            frac = {}
    def sichern():
        if plan_path:
            json.dump({'%d_%d' % k: v for k, v in frac.items()}, open(plan_path + '.tmp', 'w'))
            os.replace(plan_path + '.tmp', plan_path)
    n = 0
    for r in range(rows):
        for c in range(cols):
            if (r, c) in frac:
                continue
            w, s = w0 + c * TILE, s0 + r * TILE
            box = shapely.box(w, s, w + TILE, s + TILE)
            land = land_in_box(geoms, tree, box, mit_piers=False)
            frac[(r, c)] = 0.0 if land is None else land.area / box.area
            n += 1
            if n % 200 == 0:
                sichern()
                if zeit_um():
                    log('  Zeitlimit beim Kachelplan – Zwischenstand gesichert (%d/%d)' % (len(frac), rows * cols))
                    raise ZeitUm()
    sichern()
    kinds = {}
    coastal = {k for k, f in frac.items() if 0.0005 < f < 0.9995}
    for (r, c), f in frac.items():
        near = any((r + dr, c + dc) in coastal for dr in (-1, 0, 1) for dc in (-1, 0, 1))
        if (r, c) in coastal:
            kinds[(r, c)] = 'kueste'
        elif near and f >= 0.9995:
            kinds[(r, c)] = 'land'
        elif near:
            kinds[(r, c)] = 'wasser'
    log('Kacheln: %d Küste, %d Land, %d Wasser (von %d)' % (
        sum(1 for v in kinds.values() if v == 'kueste'), sum(1 for v in kinds.values() if v == 'land'),
        sum(1 for v in kinds.values() if v == 'wasser'), rows * cols))
    return kinds, cols, rows


# ---------------------------------------------------------------- Raster lesen
class RasterQuelle:
    def __init__(self, cache):
        self.cache = cache
        self.dem = {}
        self.gmrt = {}

    def _dem_name(self, lat, lon):
        ns = 'N' if lat >= 0 else 'S'; ew = 'E' if lon >= 0 else 'W'
        return 'Copernicus_DSM_COG_10_%s%02d_00_%s%03d_00_DEM' % (ns, abs(lat), ew, abs(lon))

    def dem_ds(self, lat, lon):
        import rasterio
        key = (lat, lon)
        if key not in self.dem:
            url = '/vsicurl/' + DEM_URL.format(n=self._dem_name(lat, lon))
            try:
                self.dem[key] = rasterio.open(url)
            except Exception:
                self.dem[key] = None
        return self.dem[key]

    def gmrt_ds(self, lat, lon):
        import rasterio
        key = (lat, lon)
        if key not in self.gmrt:
            path = os.path.join(self.cache, 'gmrt_%d_%d.tif' % (lat, lon))
            ok = None
            for res in ('high', 'med'):
                url = GMRT_URL.format(n=lat + 1, s=lat, w=lon, e=lon + 1, res=res)
                ok = download(url, path, tries=2)
                if ok:
                    break
            ds = None
            if ok:
                try:
                    ds = rasterio.open(path)
                except Exception as e:
                    log('  GMRT-Datei unlesbar', e)
            self.gmrt[key] = ds
        return self.gmrt[key]

    def sample(self, which, w, s, e, n, N):
        """Füllt ein N*N-Raster (Zellmitten) aus allen 1°-Quellkacheln, NaN wo keine Daten."""
        import rasterio
        from rasterio.warp import reproject, Resampling
        from rasterio.transform import from_bounds
        out = np.full((N, N), np.nan, dtype=np.float32)
        dst_t = from_bounds(w, s, e, n, N, N)
        for lat in range(int(math.floor(s)), int(math.ceil(n))):
            for lon in range(int(math.floor(w)), int(math.ceil(e))):
                ds = self.dem_ds(lat, lon) if which == 'dem' else self.gmrt_ds(lat, lon)
                if ds is None:
                    continue
                tmp = np.full((N, N), np.nan, dtype=np.float32)
                try:
                    reproject(source=rasterio.band(ds, 1), destination=tmp, src_transform=ds.transform, src_crs=ds.crs,
                              dst_transform=dst_t, dst_crs='EPSG:4326', resampling=Resampling.bilinear,
                              src_nodata=ds.nodata, dst_nodata=np.nan)
                except Exception as ex:
                    log('  Lesefehler', which, lat, lon, ex)
                    continue
                m = ~np.isnan(tmp)
                out[m] = tmp[m]
        return out


def rasterize_land(land, w, s, e, n, N):
    if land is None:
        return np.zeros((N, N), dtype=bool)
    from rasterio.features import rasterize
    from rasterio.transform import from_bounds
    return rasterize([(land, 1)], out_shape=(N, N), transform=from_bounds(w, s, e, n, N, N), fill=0, dtype='uint8').astype(bool)


def heights(kind, land_mask, dem, bathy, N, lat_mid):
    from scipy.ndimage import distance_transform_edt
    cell_m = TILE / N * 111320.0 * max(math.cos(math.radians(lat_mid)), 0.2)
    h = np.zeros((N, N), dtype=np.float32)
    # Land: Gelände, mindestens 0,5 m
    land_val = np.where(np.isnan(dem), np.where(np.isnan(bathy), 2.0, np.maximum(bathy, 2.0)), dem)
    h[land_mask] = np.maximum(land_val[land_mask], 0.5)
    # Wasser: Tiefe; wo Daten fehlen oder zu flach, Schätzung aus Uferabstand
    water = ~land_mask
    if water.any():
        dist = distance_transform_edt(water) * cell_m if land_mask.any() else np.full((N, N), 5000.0)
        guess = -np.minimum(1.0 + dist * 0.05, 40.0)
        b = np.where(np.isnan(bathy), guess, bathy)
        b = np.minimum(b, -0.5)
        # grobe Tiefendaten in Ufernähe mit Schätzung mischen
        wgt = np.clip(dist / 400.0, 0, 1)
        b = b * wgt + np.minimum(guess, b) * (1 - wgt)
        h[water] = b[water]
    return h


# ---------------------------------------------------------------- Vektoren
def encode_coast(land):
    import shapely
    if land is None:
        return b''
    land = shapely.simplify(land, 0.00003, preserve_topology=True)
    rings = []
    polys = list(land.geoms) if hasattr(land, 'geoms') else [land]
    for p in polys:
        if p.geom_type != 'Polygon' or p.is_empty:
            continue
        rings.append(np.asarray(p.exterior.coords, dtype=np.float32))
        for r in p.interiors:
            rings.append(np.asarray(r.coords, dtype=np.float32))
    head = struct.pack('<i', len(rings)) + b''.join(struct.pack('<i', len(r)) for r in rings)
    return head + b''.join(r.tobytes() for r in rings)


WASSER_ARTEN = ('river', 'canal', 'harbour', 'basin', 'lock', 'tidal', 'dock', 'estuary', 'fairway', 'moat', 'stream', 'lagoon')
BTYP = {'house': 1, 'detached': 1, 'residential': 2, 'apartments': 2, 'terrace': 1, 'commercial': 3, 'retail': 3, 'office': 3,
        'industrial': 4, 'warehouse': 4, 'church': 5, 'cathedral': 5, 'chapel': 5, 'lighthouse': 6, 'hotel': 3, 'school': 3}
BHOEHE = {1: 7, 2: 13, 3: 12, 4: 10, 5: 22, 6: 25, 0: 9}


def parse_h(v):
    try:
        return float(str(v).replace('m', '').replace(',', '.').strip().split(' ')[0])
    except Exception:
        return None


def _rm(*xs):
    for x in xs:
        try:
            os.remove(x)
        except OSError:
            pass


START = time.time()
ZEITLIMIT = [320 * 60]


class ZeitUm(Exception):
    pass


def zeit_um():
    return time.time() - START > ZEITLIMIT[0]


OSMFR_URL = 'https://download.openstreetmap.fr/extracts/{p}-latest.osm.pbf'


def osm_quellen(p):
    """Geofabrik zuerst; sperrt der Server (z. B. „Connection refused“), der Spiegel von OpenStreetMap France."""
    out = [(GEOFABRIK_URL.format(p=p), 3)]
    for q in dict.fromkeys([p, p.replace('-', '_')]):
        out.append((OSMFR_URL.format(p=q), 3))
    teile = p.split('/')
    if len(teile) == 3 and '/'.join(teile[:2]) in ('south-america/brazil', 'asia/indonesia', 'south-america/chile', 'south-america/argentina'):
        out.append((OSMFR_URL.format(p='/'.join(teile[:2])), 3))   # ganzes Land, wird danach zugeschnitten
        out.append((GEOFABRIK_URL.format(p='/'.join(teile[:2])), 2))
    return out


def osm_land(p, bbox, cache, keep_tile):
    """Ein Geofabrik-Auszug -> kompakte Zwischendatei cache/osm_<land>.npz (wird bei neuem Lauf wiederverwendet)."""
    from array import array
    name = p.replace('/', '_')
    fertig = os.path.join(cache, 'osm4_%s.npz' % name)
    if os.path.exists(fertig):
        z = np.load(fertig, allow_pickle=False)
        log('  %s: aus Zwischenstand (%d Gebäude, %d Seezeichen)' % (p, len(z['b']) // 9, len(json.loads(str(z['s'])))))
        return fertig
    w, s, e, n = bbox
    src = os.path.join(cache, name + '.osm.pbf')
    ok = False
    for url, versuche in osm_quellen(p):
        if download(url, src, tries=versuche):
            ok = True
            break
        log('  nächste Quelle …')
    if not ok:
        log('  %s konnte nicht geladen werden – wird übersprungen' % p)
        return None
    cut = os.path.join(cache, 'cut.osm.pbf'); flt = os.path.join(cache, 'filt.osm.pbf'); gj = os.path.join(cache, 'f.geojsonseq')
    try:
        # erst filtern (macht die Datei ~10x kleiner), dann zuschneiden – deutlich schneller als umgekehrt
        subprocess.run(['osmium', 'tags-filter', src, 'wr/building', 'nwr/seamark:type', 'wr/natural=water', 'wr/waterway=riverbank,dock', 'wr/man_made=pier,breakwater,groyne,quay', '-o', flt, '--overwrite'], check=True)
        _rm(src)                       # große Download-Datei sofort löschen (Plattenplatz)
        subprocess.run(['osmium', 'extract', '-b', '%f,%f,%f,%f' % (w, s, e, n), flt, '-o', cut, '--overwrite', '-s', 'smart'], check=True)
        _rm(flt)
        subprocess.run(['osmium', 'export', cut, '-f', 'geojsonseq', '-o', gj, '--overwrite', '--geometry-types=point,linestring,polygon'], check=True)
        _rm(cut)
    except subprocess.CalledProcessError as ex:
        log('  osmium-Fehler bei', p, ex)
        _rm(src, cut, flt, gj)
        return None
    # je Gebäude 9 Zahlen (Kachelzeile, Kachelspalte, Länge, Breite, a, b, Winkel, Höhe, Typ) – 36 Byte statt ~300 Byte als Python-Objekte
    B = array('f'); sea = []; W = []; PI = []
    nb = ns = zl = nw = 0
    with open(gj, 'r', encoding='utf-8') as f:
        for line in f:
            zl += 1
            if zl % 2000000 == 0:
                log('    %s: %d Mio. Objekte gelesen, %d Gebäude, Speicher %d MB' % (p, zl // 1000000, nb, speicher()))
            line = line.strip().lstrip('\x1e')
            if not line:
                continue
            try:
                ft = json.loads(line)
            except Exception:
                continue
            tags = ft.get('properties') or {}
            geo = ft.get('geometry') or {}
            gt = geo.get('type'); co = geo.get('coordinates')
            if (tags.get('natural') == 'water' and tags.get('water') in WASSER_ARTEN) or tags.get('waterway') in ('riverbank', 'dock'):
                if gt in ('Polygon', 'MultiPolygon'):
                    try:
                        import shapely
                        from shapely.geometry import shape
                        g = shapely.simplify(shape(geo), 0.00002)
                        if not g.is_valid:
                            g = shapely.make_valid(g)
                        if not g.is_empty and g.area > 1e-6:
                            W.append(shapely.to_wkb(g)); nw += 1
                    except Exception:
                        pass
                continue
            mm = tags.get('man_made')
            if mm in ('pier', 'breakwater', 'groyne', 'quay'):
                # Piers, Molen und Kaimauern: als Land ergänzen (in den Küstenpolygonen fehlen sie oft, v. a. als Linie gezeichnet)
                try:
                    import shapely
                    import shapely.affinity
                    from shapely.geometry import shape
                    g = shape(geo)
                    if gt in ('LineString', 'MultiLineString'):
                        try:
                            wm = float(str(tags.get('width', '')).replace(',', '.').split()[0])
                        except Exception:
                            wm = {'pier': 14.0, 'breakwater': 12.0, 'groyne': 6.0, 'quay': 8.0}[mm]
                        wm = max(4.0, min(wm, 60.0))
                        lat0 = g.centroid.y
                        k = math.cos(math.radians(lat0))
                        g2 = shapely.affinity.scale(g, xfact=k, yfact=1.0, origin=(0, lat0))
                        g2 = g2.buffer(wm / 2 / 111320.0, cap_style=2, join_style=2)
                        g = shapely.affinity.scale(g2, xfact=1.0 / k, yfact=1.0, origin=(0, lat0))
                    if g.geom_type in ('Polygon', 'MultiPolygon'):
                        g = shapely.simplify(g, 0.000005)
                        if not g.is_valid:
                            g = shapely.make_valid(g)
                        if not g.is_empty:
                            PI.append(shapely.to_wkb(g))
                except Exception:
                    pass
                if 'seamark:type' not in tags:
                    continue
            if 'seamark:type' in tags:
                try:
                    if gt == 'Point':
                        px, py = co[0], co[1]
                    else:
                        ring = co[0] if gt == 'Polygon' else (co[0][0] if gt == 'MultiPolygon' else co)
                        px = sum(q[0] for q in ring) / len(ring); py = sum(q[1] for q in ring) / len(ring)
                except Exception:
                    continue
                rec = {k: v for k, v in tags.items() if k.startswith('seamark') or k == 'name'}
                rec['lon'] = round(px, 6); rec['lat'] = round(py, 6)
                sea.append(rec); ns += 1
                continue
            if 'building' not in tags or gt not in ('Polygon', 'MultiPolygon'):
                continue
            ring = co[0] if gt == 'Polygon' else co[0][0]
            nr = len(ring) - 1
            if nr < 3:
                continue
            cx = 0.0; cy = 0.0
            for q in ring[:nr]:
                cx += q[0]; cy += q[1]
            cx /= nr; cy /= nr
            key = (int((cy - s) // TILE), int((cx - w) // TILE))
            if not keep_tile(key):
                continue
            # Ausrichtung = längste Kante, Maße = Ausdehnung in diesem Achsensystem (schnell, ohne shapely)
            kx = 111320.0 * math.cos(math.radians(cy)); ky = 110540.0
            best = -1.0; ux = 1.0; uy = 0.0
            for k in range(nr):
                ax = (ring[k + 1][0] - ring[k][0]) * kx; ay = (ring[k + 1][1] - ring[k][1]) * ky
                L = ax * ax + ay * ay
                if L > best:
                    best = L; ux = ax; uy = ay
            L = math.sqrt(best) or 1.0
            ux /= L; uy /= L
            mn1 = mn2 = 1e18; mx1 = mx2 = -1e18
            for q in ring[:nr]:
                dx = (q[0] - cx) * kx; dy = (q[1] - cy) * ky
                p1 = dx * ux + dy * uy; p2 = -dx * uy + dy * ux
                if p1 < mn1: mn1 = p1
                if p1 > mx1: mx1 = p1
                if p2 < mn2: mn2 = p2
                if p2 > mx2: mx2 = p2
            d1 = mx1 - mn1; d2 = mx2 - mn2
            ang = math.degrees(math.atan2(uy, ux))
            cx += ((mn1 + mx1) / 2 * ux - (mn2 + mx2) / 2 * uy) / kx
            cy += ((mn1 + mx1) / 2 * uy + (mn2 + mx2) / 2 * ux) / ky
            typ = BTYP.get(tags.get('building'), 0)
            hgt = parse_h(tags.get('height')) or parse_h(tags.get('building:height'))
            if hgt is None:
                lv = parse_h(tags.get('building:levels'))
                hgt = lv * 3.0 + 1.0 if lv else BHOEHE[typ]
            B.extend((key[0], key[1], cx, cy, d1, d2, ang, min(hgt, 400.0), typ)); nb += 1
            if zl % 200000 == 0 and zeit_um():
                log('  Zeitlimit erreicht beim Lesen von %s – Teilstand wird verworfen, nächster Lauf macht hier weiter' % p)
                _rm(gj)
                raise ZeitUm()
    _rm(gj)
    wo = np.cumsum([0] + [len(x) for x in W]).astype(np.int64)
    po = np.cumsum([0] + [len(x) for x in PI]).astype(np.int64)
    np.savez(fertig + '.tmp.npz', b=np.frombuffer(B, dtype=np.float32), s=np.array(json.dumps(sea, ensure_ascii=False)),
             w=np.frombuffer(b''.join(W), dtype=np.uint8) if W else np.zeros(0, np.uint8), wo=wo,
             p=np.frombuffer(b''.join(PI), dtype=np.uint8) if PI else np.zeros(0, np.uint8), po=po)
    os.replace(fertig + '.tmp.npz', fertig)
    log('  %s: %d Gebäude, %d Seezeichen, %d Fluss-/Hafenwasserflächen, %d Piers/Molen (Speicher %d MB)' % (p, nb, ns, nw, len(PI), speicher()))
    del B, sea
    return fertig


def osm_features(paths, bbox, cache, keep_tile):
    """Gebäude und Seezeichen aus Geofabrik-Auszügen (osmium-tool), Land für Land mit Zwischenstand."""
    bld, sea = {}, []
    if not shutil.which('osmium'):
        log('WARNUNG: osmium-tool fehlt, Gebäude und Seezeichen werden übersprungen')
        return bld, sea, []
    teile = []
    fehlt = []
    for p in paths:
        if zeit_um():
            raise ZeitUm()
        f = osm_land(p, bbox, cache, keep_tile)
        if f:
            teile.append(f)
        else:
            fehlt.append(p)
    OSM_STAND['ok'] = sorted(set(paths) - set(fehlt))
    if fehlt:
        log('WARNUNG: OpenStreetMap-Daten fehlen für:', ', '.join(fehlt))
    if paths and not teile:
        sys.exit('FEHLER: keine OpenStreetMap-Daten ladbar (Geofabrik) – ohne sie fehlen Häfen, Flüsse, Piers und Gebäude. Bitte den Lauf später erneut starten.')
    if not teile:
        return bld, sea, []
    import shapely
    water = []
    for f in teile:
        z = np.load(f)
        if 'wo' in z.files and len(z['wo']) > 1:
            wb = z['w'].tobytes(); wo = z['wo']
            water.extend(shapely.from_wkb([wb[wo[i]:wo[i + 1]] for i in range(len(wo) - 1)]))
    piers = []
    for f in teile:
        z = np.load(f)
        if 'po' in z.files and len(z['po']) > 1:
            pb = z['p'].tobytes(); po = z['po']
            piers.extend(shapely.from_wkb([pb[po[i]:po[i + 1]] for i in range(len(po) - 1)]))
    if piers:
        PIERS['geoms'] = piers
        PIERS['tree'] = shapely.STRtree(piers)
    log('Fluss- und Hafenwasserflächen: %d' % len(water))
    log('Piers, Molen und Kaimauern: %d' % len(piers))
    # zusammenführen; doppelte Objekte aus überlappenden Auszügen (Grenzgebiete) entfernen
    A = np.concatenate([np.load(f)['b'] for f in teile]).reshape(-1, 9)
    k = np.round(A[:, 2:5].astype(np.float64) * [1e6, 1e6, 10]).astype(np.int64)
    _, idx = np.unique(k, axis=0, return_index=True)
    A = A[np.sort(idx)]
    gesehen = set()
    for f in teile:
        for r in json.loads(str(np.load(f)['s'])):
            sk = (r.get('lat'), r.get('lon'), r.get('seamark:type'))
            if sk not in gesehen:
                gesehen.add(sk); sea.append(r)
    order = np.lexsort((A[:, 1], A[:, 0]))
    A = A[order]
    rc = A[:, :2].astype(np.int32)
    grenzen = np.flatnonzero(np.any(np.diff(rc, axis=0) != 0, axis=1)) + 1
    for teil in np.split(A, grenzen):
        if len(teil):
            bld[(int(teil[0, 0]), int(teil[0, 1]))] = np.ascontiguousarray(teil[:, 2:], dtype='<f4')
    log('Gebäude gesamt: %d (nach Entfernen doppelter), Seezeichen: %d, Speicher %d MB' % (len(A), len(sea), speicher()))
    return bld, sea, water


# ---------------------------------------------------------------- Hauptablauf
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--region', required=True)
    ap.add_argument('--out', default='out')
    ap.add_argument('--cache', default='cache')
    ap.add_argument('--max-tiles', type=int, default=0, help='nur zum Testen')
    ap.add_argument('--ohne-osm', action='store_true', help='Gebäude und Seezeichen auslassen')
    ap.add_argument('--zeitlimit', type=int, default=320, help='Minuten; danach sauber anhalten und Zwischenstand sichern')
    a = ap.parse_args()
    ZEITLIMIT[0] = a.zeitlimit * 60
    import shapely
    _d = os.path.dirname(os.path.abspath(__file__))
    regions = json.load(open(os.path.join(_d, 'regionen.json'), encoding='utf-8'))
    # Zusätzliche Regionsdateien (z. B. regionen-neu.json) werden ergänzt; bestehende Regionen bleiben unverändert
    for _f in sorted(os.listdir(_d)):
        if _f.startswith('regionen') and _f.endswith('.json') and _f != 'regionen.json':
            for _k, _v in json.load(open(os.path.join(_d, _f), encoding='utf-8')).items():
                regions.setdefault(_k, _v)
    if a.region not in regions:
        sys.exit('Unbekannte Region: %s' % a.region)
    R = regions[a.region]
    bbox = R['bbox']
    os.makedirs(a.out, exist_ok=True); os.makedirs(a.cache, exist_ok=True)
    log('Region', a.region, '-', R['name'], bbox)

    geoms, tree = load_land(a.cache, bbox)
    # erst OSM (Gebäude, Seezeichen, Fluss-/Hafenwasser), damit Flüsse wie Elbe, Weser, Trave oder Göta älv
    # aus den Landflächen ausgeschnitten werden, bevor die Kacheln geplant werden
    bld, sea, water = ({}, [], []) if a.ohne_osm else osm_features(R.get('geofabrik', []), bbox, a.cache, lambda k: True)
    if water:
        WASSER['geoms'] = water
        WASSER['tree'] = shapely.STRtree(water)
    kdir = os.path.join(a.cache, 'kacheln3_' + a.region)
    os.makedirs(kdir, exist_ok=True)
    stand_p = os.path.join(kdir, 'osm_stand.json')
    alt = json.load(open(stand_p)) if os.path.exists(stand_p) else None
    if not a.ohne_osm and (alt is None or set(OSM_STAND['ok']) - set(alt)):
        alte = [f for f in os.listdir(kdir) if f.endswith('.npz') or f == 'plan.json']
        if alte and (alt is None or set(OSM_STAND['ok']) - set(alt)):
            log('Zwischenstand ohne vollständige OpenStreetMap-Daten gefunden – %d Kacheln werden neu berechnet' % len(alte))
            for f in alte:
                os.remove(os.path.join(kdir, f))
    if not a.ohne_osm:
        json.dump(OSM_STAND['ok'], open(stand_p, 'w'))
    kinds, cols, rows = plan_tiles(bbox, geoms, tree, os.path.join(kdir, 'plan.json'))
    bld = {k: v for k, v in bld.items() if k in kinds}
    keys = sorted(kinds.keys())
    if a.max_tiles:
        keys = [k for k in keys if kinds[k] == 'kueste'][:a.max_tiles]

    src = RasterQuelle(a.cache)
    kdir = os.path.join(a.cache, 'kacheln3_' + a.region)
    os.makedirs(kdir, exist_ok=True)
    data_path = os.path.join(a.cache, 'daten.bin')
    tiles = []
    off = 0
    with open(data_path, 'wb') as df:
        def put(b):
            nonlocal off
            z = gzip.compress(b, 6)
            df.write(z); o = off; off += len(z)
            return [o, len(z)]
        for i, (r, c) in enumerate(keys):
            kind = kinds[(r, c)]
            w, s = bbox[0] + c * TILE, bbox[1] + r * TILE
            e, n = w + TILE, s + TILE
            N = {'kueste': N_KUESTE, 'land': N_LAND, 'wasser': N_WASSER}[kind]
            kp = os.path.join(kdir, '%d_%d.npz' % (r, c))
            if os.path.exists(kp):
                z = np.load(kp)
                hd = z['h']; cb = z['c'].tobytes()
                h = hd.astype(np.float32) / 10
            else:
                if zeit_um():
                    raise ZeitUm()
                box = shapely.box(w, s, e, n)
                land = land_in_box(geoms, tree, box)
                mask = rasterize_land(land, w, s, e, n, N)
                dem = src.sample('dem', w, s, e, n, N) if kind != 'wasser' else np.full((N, N), np.nan, np.float32)
                bat = src.sample('gmrt', w, s, e, n, N) if kind != 'land' else np.full((N, N), np.nan, np.float32)
                h = heights(kind, mask, dem, bat, N, (s + n) / 2)
                hd = np.clip(np.round(h * 10), -32767, 32767).astype('<i2')
                cb = encode_coast(land) if kind == 'kueste' else b''
                np.savez(kp + '.tmp.npz', h=hd, c=np.frombuffer(cb, dtype=np.uint8))
                os.replace(kp + '.tmp.npz', kp)
            b = bld.get((r, c))
            nbk = 0 if b is None else len(b)
            t = {'id': '%d_%d' % (r, c), 'bbox': [round(w, 4), round(s, 4), round(e, 4), round(n, 4)], 'kind': kind, 'n': N,
                 'h': put(hd.tobytes()), 'coast': put(cb) if kind == 'kueste' else [0, 0],
                 'bld': put(np.asarray(b, dtype='<f4').tobytes()) if nbk else [0, 0], 'nb': nbk}
            tiles.append(t)
            if i % 20 == 0:
                log('Kachel %d/%d (%s) min %.1f m max %.1f m, %d Gebäude, Speicher %d MB' % (i + 1, len(keys), kind, float(h.min()), float(h.max()), nbk, speicher()))
        seamarks = put(json.dumps(sea, ensure_ascii=False).encode('utf-8'))

    head = {'format': 'MSFW', 'version': FORMAT_VERSION, 'region': a.region, 'name': R['name'], 'bbox': bbox, 'tile': TILE,
            'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'tiles': tiles, 'seamarks': seamarks, 'nSeamarks': len(sea),
            'sources': ['OpenStreetMap-Mitwirkende (ODbL)', 'Copernicus DEM GLO-30 (ESA)', 'GMRT / GEBCO']}
    hb = json.dumps(head, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    out = os.path.join(a.out, a.region + '.dat')
    with open(out, 'wb') as f, open(data_path, 'rb') as df:
        f.write(b'MSFW'); f.write(struct.pack('<II', FORMAT_VERSION, len(hb))); f.write(hb)
        shutil.copyfileobj(df, f, 1 << 20)
    sha = hashlib.sha256()
    with open(out, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            sha.update(chunk)
    info = {'datei': 'regionen/' + a.region + '.dat', 'region': a.region, 'name': R['name'], 'version': head['built'],
            'groesse': os.path.getsize(out), 'sha256': sha.hexdigest(), 'kacheln': len(tiles),
            'gebaeude': sum(t['nb'] for t in tiles), 'seezeichen': len(sea)}
    json.dump(info, open(os.path.join(a.out, a.region + '.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    log('Fertig:', out, '%.1f MB' % (info['groesse'] / 1e6), info)


def ausgabe(k, v):
    f = os.environ.get('GITHUB_OUTPUT')
    if f:
        with open(f, 'a') as o:
            o.write('%s=%s\n' % (k, v))


if __name__ == '__main__':
    try:
        main()
        ausgabe('fertig', 'true')
    except ZeitUm:
        log('ZEITLIMIT: Lauf wird sauber beendet. Der Zwischenstand wird gesichert – der nächste Lauf macht dort weiter.')
        ausgabe('fertig', 'false')
        sys.exit(0)