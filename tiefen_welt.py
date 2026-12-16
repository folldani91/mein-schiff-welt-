"""
Baut das weltweite Tiefenpaket tiefen_welt.dat für TUI Cruises Kapitän.

Quelle: NOAA NCEI ETOPO 2022, 60 Bogensekunden (≈ 1,85 km), enthält GEBCO 2022.
Format:  'MSFD' | uint32 Version | uint32 Kopflänge | JSON-Kopf | gzip-Blöcke
  Kopf.blocks["r_c"] = [Offset, Länge]   (r = (Breite+90)/5, c = (Länge+180)/5)
  Block: 300 x 300 Zellen (5° x 5°), Zeilen von Süd nach Nord, Spalten von West nach Ost,
         Wert = Tiefe in Metern (0 = Land), je Zeile differenzkodiert (int16, little endian).
Blöcke, die ganz an Land liegen, fehlen.
"""
import gzip, json, os, struct, sys, time, urllib.request
import numpy as np

URLS = [
    'https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_surface_elev_gtif/ETOPO_2022_v1_60s_N90W180_surface.tif',
    'https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_bed_elev_gtif/ETOPO_2022_v1_60s_N90W180_bed.tif',
]
BLOCK = 5
N = 60 * BLOCK


def log(*a):
    print(time.strftime('%H:%M:%S'), *a, flush=True)


def lade(ziel):
    if os.path.exists(ziel) and os.path.getsize(ziel) > 100_000_000:
        return ziel
    for u in URLS:
        for versuch in range(4):
            try:
                log('Lade', u)
                urllib.request.urlretrieve(u, ziel + '.teil')
                os.replace(ziel + '.teil', ziel)
                log('Geladen:', round(os.path.getsize(ziel) / 1048576), 'MB')
                return ziel
            except Exception as e:
                log('  Fehler:', e)
                time.sleep(10)
    sys.exit('Download der ETOPO-Daten fehlgeschlagen')


def main():
    import rasterio
    from rasterio.windows import from_bounds
    from rasterio.enums import Resampling
    ausgabe = sys.argv[1] if len(sys.argv) > 1 else 'out/tiefen_welt.dat'
    os.makedirs(os.path.dirname(ausgabe) or '.', exist_ok=True)
    tif = lade('etopo_60s.tif')
    blobs, index, pos = [], {}, 0
    with rasterio.open(tif) as ds:
        log('Raster', ds.width, 'x', ds.height, ds.bounds)
        for r in range(180 // BLOCK):
            s = -90 + r * BLOCK
            for c in range(360 // BLOCK):
                w = -180 + c * BLOCK
                win = from_bounds(w, s, w + BLOCK, s + BLOCK, ds.transform)
                z = ds.read(1, window=win, out_shape=(N, N), resampling=Resampling.bilinear, boundless=True, fill_value=1).astype(np.float32)
                z = z[::-1, :]  # Süd -> Nord
                d = np.clip(-z, 0, 11000)
                d[z >= 0] = 0
                if not (d > 0).any():
                    continue
                d = np.round(d).astype(np.int32)
                dd = np.empty_like(d)
                dd[:, 0] = d[:, 0]
                dd[:, 1:] = d[:, 1:] - d[:, :-1]
                raw = dd.astype('<i2').tobytes()
                gz = gzip.compress(raw, 9)
                index['%d_%d' % (r, c)] = [pos, len(gz)]
                blobs.append(gz)
                pos += len(gz)
            log('Breitenband', s, 'bis', s + BLOCK, '-', len(index), 'Blöcke,', round(pos / 1048576, 1), 'MB')
    kopf = {'format': 'MSFD', 'version': 1, 'name': 'Weltweite Wassertiefen', 'zellen_pro_grad': 60, 'block': BLOCK,
            'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'blocks': index,
            'sources': ['NOAA NCEI ETOPO 2022 (60 Bogensekunden), enthält GEBCO 2022']}
    kb = json.dumps(kopf, separators=(',', ':')).encode('utf-8')
    with open(ausgabe, 'wb') as f:
        f.write(b'MSFD' + struct.pack('<II', 1, len(kb)) + kb)
        for b in blobs:
            f.write(b)
    log('Fertig:', ausgabe, round(os.path.getsize(ausgabe) / 1048576, 1), 'MB,', len(index), 'Blöcke')


if __name__ == '__main__':
    main()
