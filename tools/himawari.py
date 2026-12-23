"""Himawari-9 cloud check for the pink dawn log (owner, 9 Dec 2026: "Yes, build it").

Reads NOAA's Himawari-9 cloud products (public AWS bucket noaa-himawari9, AHI-L2-FLDK-Clouds: cloud type from the
CPHS file, cloud-top height from the CHGT file) for the full-disk scan that starts in the 10 minutes before
"sunrise - 20 min", the hour the dawn score is for. Only the Sydney window is read, a few 200x200-pixel tiles by
HTTP range requests (about 1-2 MB a morning, never the 86-800 MB files). The scan reaches the bucket about 15 min
after it starts, so the 06:07 check has the same morning's.

usage: python -I himawari.py YYYY-MM-DD           print one morning (Sydney date of the dawn)
       python -I himawari.py --log [--since YYYY-MM-DD]
              append every missing morning of the last 6 (or since that date) to pink-dawn-himawari.csv and save
              pink-dawn-checks/<date>/himawari.json (per-zone cloud-type counts); one JSON line per morning
       add --debug to print cloud type against cloud-top height for the whole window
       python -I himawari.py --dusk YYYY-MM-DD              print one evening (Sydney date of the sunset)
       python -I himawari.py --dusk --log [--since YYYY-MM-DD]
              the same for the dusk log: every missing evening of the last 6, up to the last sunset, to
              pink-dusk-himawari.csv and pink-dusk-checks/<date>/himawari.json (see DUSK below)

Zones: over = within 15 km of Manly; e100, e200, e300, e400 = 0-100, 100-200, 200-300, 300-400 km out along the
sunrise azimuth (same formula as score.mjs), in a corridor 15 km either side. Per zone: cloud = % of pixels with any
cloud; low / mid / high = % of pixels whose cloud TOP is under 2 km / 2-6 km / above 6 km. The satellite sees tops,
so low cloud under higher cloud is hidden: low is a lower bound. A cloudy pixel with no height retrieved takes its
layer from its type: fog and water low, supercooled and mixed mid, the ice types high. thin = % of pixels with thin
cirrus (type 6), the one cloud the dawn light passes under: along the ray, cloud minus thin is what can block it
(9 Dec 2026, rated 2: 200-400 km out was ~99% thin cirrus; 29 Nov, rated 0: 100-400 km out was 100% opaque ice).
obs_v3 / obs_v5 = the score.mjs v3 / v5 formulas fed with these OBSERVED covers instead of the model's (no rain term):
cover = mid + high share, local low = over low, east cover = e100 mid + high, ray mid = mean of e300 and e400 mid.
If obs_v5 ranks the dawns well while the forecast v5 does not, the inputs were wrong, not the formula.
sat_v6 = the satellite formula v6 on this scan (see v6() below; owner, 9 Dec 2026, "log both"): 100 x max(mid + high
over, e100, e200) x (1 - over low) x (1 - thick), thick = mean of (cloud - thin) over e200, e300, e400 (100-400 km).
pre_v6 = the same on the scan 50 min earlier (about sunrise - 70 min, in the archive about 15 min after it starts):
what a forecast issued about 40 min before the colour could have said, holding the cloud where it was. The printed
line (and the JSON, not the CSV) also has label_v6 / pre_label_v6: Likely >= 55, Possible >= 30, else Faint glow when
that scan's over_low < 30, else Unlikely. Two scans cost about 1 MB and 10 s a morning.
The two scans can differ for a real reason: on 9 Dec 2026 the cirrus over Manly at 17:20 UTC had gone by 18:10, its
edge then 100 km east; the 05:40 balloon had 137 km/h from 250 deg at cirrus height.
Cloud type codes (NOAA enterprise cloud type, valid range 0-8): 0 clear, 1 fog, 2 water, 3 supercooled water,
4 mixed, 5 opaque ice, 6 cirrus, 7 overlapping (thin ice over lower cloud), 8 overshooting top.

DUSK (owner, 10 Dec 2026: "Yes, build it"): the beach view at sunset. The camera looks east, so the cloud it sees is
lit by the setting sun from behind the camera. Scan: the one that starts in the 10 minutes before sunset + 20 min (so about
sunset + 11-20 min, the mirror of the dawn's sunrise - 20), when the satellite already uses its night (infrared) cloud
test, as at dawn. From about 40 min before sunset to sunset its daylight test reads clear sky as low water cloud: on
6, 8 and 9 Dec 2026, clear evenings with the airport reporting no cloud, it gave 79-84% "low cloud" over Manly at
-35..-5 min, against 0-6% at -65 min and 3-24% after sunset. pre = the scan that starts in the 10 minutes before
sunset - 70 min, clear of that window: what a nowcast about an hour ahead could have said.
Zones: over; e100, e200 = 0-100 and 100-200 km out to sea along the sunrise line (the sky the camera sees, as at dawn);
w100, w200, w300, w400 = each 100 km WEST along the sunset line, inland, where the light passes low after sunset.
Dusk sat_v6 = 100 x max(mid + high over, e100, e200) x (1 - over low) x (1 - thick), thick = mean of (cloud - thin)
over w200, w300, w400 (100-400 km west); obs_v3 = (mid + high over) x (1 - over low). Nothing is tuned for dusk.
"""
import datetime as dt, io, json, math, os, re, sys, time
import h5py, numpy as np, requests

LAT, LON, R_EARTH = -33.7989, 151.2899, 6371.0
D = './'
CSV = D + 'pink-dawn-himawari.csv'
BUCKET = 'https://noaa-himawari9.s3.amazonaws.com'
ZONES = ['over', 'e100', 'e200', 'e300', 'e400']
HEAD = ','.join(['date', 'scan_utc'] + [f'{z}_{k}' for z in ZONES for k in ('cloud', 'low', 'mid', 'high', 'thin')]
                + ['obs_v3', 'obs_v5', 'sat_v6', 'pre_scan_utc', 'pre_v6'])
TYPES = ['clear', 'fog', 'water', 'supercooled', 'mixed', 'opaque_ice', 'cirrus', 'overlap', 'overshoot']
DUSK_CSV = D + 'pink-dusk-himawari.csv'
DUSK_ZONES = ['over', 'e100', 'e200', 'w100', 'w200', 'w300', 'w400']
DUSK_HEAD = ','.join(['date', 'scan_utc'] + [f'{z}_{k}' for z in DUSK_ZONES for k in ('cloud', 'low', 'mid', 'high', 'thin')]
                     + ['obs_v3', 'sat_v6', 'pre_scan_utc', 'pre_v6'])


class RangeFile(io.RawIOBase):
    """Read-only file over HTTP Range requests: one keep-alive connection, 64 KB cached blocks for the small
    metadata reads, exact ranges for big reads (compressed tiles)."""
    def __init__(self, sess, url, block=1 << 16):
        self.s, self.url, self.block, self.pos, self.cache, self.fetched = sess, url, block, 0, {}, 0
        r = self.s.head(url, timeout=60); r.raise_for_status(); self.size = int(r.headers['Content-Length'])
    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos
    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else self.pos + off if whence == 1 else self.size + off
        return self.pos
    def _get(self, a, b):
        for k in range(3):
            try:
                r = self.s.get(self.url, headers={'Range': f'bytes={a}-{b - 1}'}, timeout=120); r.raise_for_status()
                self.fetched += len(r.content); return r.content
            except requests.RequestException:
                if k == 2: raise
                time.sleep(5)
    def readinto(self, buf):
        n = min(len(buf), self.size - self.pos)
        if n <= 0: return 0
        if n >= self.block:
            data = self._get(self.pos, self.pos + n)
        else:
            out, p, end = bytearray(), self.pos, self.pos + n
            while p < end:
                i = p // self.block
                if i not in self.cache: self.cache[i] = self._get(i * self.block, min(self.size, (i + 1) * self.block))
                o = p - i * self.block; take = self.cache[i][o:o + end - p]; out += take; p += len(take)
            data = bytes(out)
        buf[:n] = data; self.pos += n
        return n


def pix(lat, lon, sub=140.7, cfac=20466275, off=2750.5):
    """CGMS normalized geostationary projection -> 0-based (row, col) in the Himawari 2 km full disk.
    Checked 9 Dec 2026 against the file's Latitude/Longitude: Manly lands within 1 km of the nearest pixel centre."""
    la, dl = math.radians(lat), math.radians(lon - sub)
    c_lat = math.atan(0.993305616 * math.tan(la))
    rl = 6356.7523 / math.sqrt(1 - 0.00669438444 * math.cos(c_lat) ** 2)
    r1 = 42164 - rl * math.cos(c_lat) * math.cos(dl); r2 = -rl * math.cos(c_lat) * math.sin(dl); r3 = rl * math.sin(c_lat)
    rn = math.sqrt(r1 * r1 + r2 * r2 + r3 * r3)
    x = math.degrees(math.atan(-r2 / r1)); y = math.degrees(math.asin(-r3 / rn))
    return int(round(off + y * cfac / 2 ** 16 - 1)), int(round(off + x * cfac / 2 ** 16 - 1))


def dest(lat, lon, brg, km):
    p1, l1, b, d = math.radians(lat), math.radians(lon), math.radians(brg), km / R_EARTH
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), math.degrees(l2)


def sunrise_azimuth(day):   # same approximation as score.mjs
    doy = day.timetuple().tm_yday
    dec = math.radians(-23.44 * math.cos(2 * math.pi * (doy + 10) / 365))
    return math.degrees(math.acos(math.sin(dec) / math.cos(math.radians(LAT))))


def sunrise_utc(day):
    """NOAA solar equations: sunrise at Manly for the Sydney date `day`, as a UTC datetime (about +-1 min)."""
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1 + (6 - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
           - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(LAT)
    ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(dec)) - math.tan(la) * math.tan(dec)))
    minutes = 720 - 4 * (LON + ha) - eqt                     # from 00 UTC of `day`; negative = the UTC day before
    return dt.datetime(day.year, day.month, day.day) + dt.timedelta(minutes=minutes)


def sunset_utc(day):
    """As sunrise_utc, for sunset at Manly on the Sydney date `day` (the dusk check, 10 Dec 2026)."""
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - 1 + (9 - 12) / 24)
    eqt = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g) - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    dec = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
           - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    la = math.radians(LAT)
    ha = math.degrees(math.acos(math.cos(math.radians(90.833)) / (math.cos(la) * math.cos(dec)) - math.tan(la) * math.tan(dec)))
    minutes = 720 - 4 * (LON - ha) - eqt                     # from 00 UTC of `day`
    return dt.datetime(day.year, day.month, day.day) + dt.timedelta(minutes=minutes)


def zone_pixels(az):
    """Pixel sets per zone: sample every 2 km, a 15 km disk over Manly and 15 km either side of the sunrise line."""
    zones = {z: set() for z in ZONES}
    for a in range(-15, 16, 2):
        for b in range(-15, 16, 2):
            if a * a + b * b <= 225:
                la, lo = dest(LAT, LON, 0, a); la, lo = dest(la, lo, 90, b); zones['over'].add(pix(la, lo))
    for s in range(0, 401, 2):
        z = ZONES[1 + min(3, s // 100)] if s < 400 else 'e400'
        la0, lo0 = dest(LAT, LON, az, s)
        for t in range(-15, 16, 2):
            la, lo = dest(la0, lo0, az + 90, t); zones[z].add(pix(la, lo))
    return zones


def dusk_zone_pixels(az_rise, az_set):
    """Dusk zones: the same 15 km disk over Manly; e100, e200 out to sea along the SUNRISE line (the sky the camera
    sees); w100-w400 along the SUNSET line, inland. Every 2 km, 15 km either side of each line, as zone_pixels."""
    zones = {z: set() for z in DUSK_ZONES}
    for a in range(-15, 16, 2):
        for b in range(-15, 16, 2):
            if a * a + b * b <= 225:
                la, lo = dest(LAT, LON, 0, a); la, lo = dest(la, lo, 90, b); zones['over'].add(pix(la, lo))
    for az, names, far in ((az_rise, ['e100', 'e200'], 200), (az_set, ['w100', 'w200', 'w300', 'w400'], 400)):
        for s in range(0, far + 1, 2):
            z = names[min(len(names) - 1, s // 100)]
            la0, lo0 = dest(LAT, LON, az, s)
            for t in range(-15, 16, 2):
                la, lo = dest(la0, lo0, az + 90, t); zones[z].add(pix(la, lo))
    return zones


def files_for(scan, sess):
    prefix = f'AHI-L2-FLDK-Clouds/{scan:%Y/%m/%d/%H%M}/'
    x = sess.get(f'{BUCKET}/?list-type=2&prefix={prefix}', timeout=60).text
    keys = re.findall(r'<Key>([^<]+)</Key>', x)
    pick = lambda tag: next((k for k in keys if f'/AHI-{tag}_' in k), None)
    return pick('CPHS'), pick('CHGT')


def scan_start(t):
    return t.replace(minute=t.minute // 10 * 10, second=0, microsecond=0)


def v6(v):
    """v6, the satellite formula (owner, 9 Dec 2026: "log both"): something to light within view (mid/high tops over
    Manly or out to 200 km east, where high cloud is still above the horizon) x clear low sky over Manly x (1 - thick
    cloud 100-400 km out, i.e. any cloud but thin cirrus, where the light that colours the cloud passes low).
    Shaped on 9 Dec and 29 Nov 2026 (backfill 23 Nov-9 Dec: +0.77 vs the ratings), so only 10 Dec on is its test."""
    if any(v.get(f'{z}_cloud', '') == '' for z in ZONES): return ''
    screen = max((v[f'{z}_mid'] + v[f'{z}_high']) / 100 for z in ('over', 'e100', 'e200'))
    thick = sum(v[f'{z}_cloud'] - v[f'{z}_thin'] for z in ('e200', 'e300', 'e400')) / 300
    return round(100 * screen * (1 - v['over_low'] / 100) * (1 - thick))


def read_scan(scan, zones, sess, debug=False):
    """Per-zone cloud for one full-disk scan: (values, detail), or (None, None) if its files are not in the archive."""
    cphs, chgt = files_for(scan, sess)
    if not (cphs and chgt):
        return None, None
    allpx = set().union(*zones.values())
    r0, r1 = min(p[0] for p in allpx), max(p[0] for p in allpx) + 1
    c0, c1 = min(p[1] for p in allpx), max(p[1] for p in allpx) + 1
    f1 = RangeFile(sess, f'{BUCKET}/{cphs}'); f2 = RangeFile(sess, f'{BUCKET}/{chgt}')
    with h5py.File(f1, 'r') as h1, h5py.File(f2, 'r') as h2:
        ctype = h1['CloudType'][r0:r1, c0:c1].astype(int)
        hgt = h2['CldTopHght'][r0:r1, c0:c1].astype(float)
    hgt[hgt <= -999] = np.nan
    m = re.search(r'_s(\d{12})', cphs)
    out = {'scan_utc': f'{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:8]} {m.group(1)[8:10]}:{m.group(1)[10:12]}'}
    detail = {'files': [cphs, chgt], 'bytes_read': f1.fetched + f2.fetched, 'window': [r0, r1, c0, c1], 'zones': {}}
    for z in zones:
        t = np.array([ctype[r - r0, c - c0] for r, c in zones[z]]); h = np.array([hgt[r - r0, c - c0] for r, c in zones[z]])
        ok = t >= 0
        t, h = t[ok], h[ok]; n = len(t)
        cloud, nh = t > 0, np.isnan(h)
        low = cloud & ((h < 2000) | (nh & np.isin(t, (1, 2))))
        mid = cloud & (((h >= 2000) & (h < 6000)) | (nh & np.isin(t, (3, 4))))
        high = cloud & ((h >= 6000) | (nh & np.isin(t, (5, 6, 7, 8))))
        pct = lambda a: int(round(100 * a.sum() / n)) if n else ''
        out.update({f'{z}_cloud': pct(cloud), f'{z}_low': pct(low), f'{z}_mid': pct(mid), f'{z}_high': pct(high), f'{z}_thin': pct(t == 6)})
        detail['zones'][z] = {'pixels': n, 'types': {TYPES[k]: int((t == k).sum()) for k in range(9) if (t == k).any()},
                              'no_height_cloudy': int((cloud & np.isnan(h)).sum()),
                              'median_top_km': round(float(np.nanmedian(h[cloud])) / 1000, 1) if (cloud & ~np.isnan(h)).any() else None}
    if debug:
        cl = np.where(np.isnan(hgt), -1, np.where(hgt < 2000, 0, np.where(hgt < 6000, 1, 2)))
        print(f'{out["scan_utc"]} UTC: cloud type x top height class (no height / <2 km / 2-6 km / >6 km), whole window:', file=sys.stderr)
        for k in range(9):
            row = [int(((ctype == k) & (cl == j)).sum()) for j in (-1, 0, 1, 2)]
            if sum(row): print(f'  {k} {TYPES[k]:12s} {row}', file=sys.stderr)
        print(f'  read {detail["bytes_read"] / 1e6:.2f} MB, window rows {r0}-{r1} cols {c0}-{c1}', file=sys.stderr)
    return out, detail


def morning(date_str, debug=False):
    day = dt.date.fromisoformat(date_str)
    target = sunrise_utc(day) - dt.timedelta(minutes=20)
    sess = requests.Session()
    zones = zone_pixels(sunrise_azimuth(day))
    vals, detail = read_scan(scan_start(target), zones, sess, debug)
    if vals is None:
        return {'date': date_str, 'error': f'no Himawari cloud files for the {scan_start(target):%H:%M} UTC scan (yet)'}
    out = {'date': date_str, **vals}
    if all(out[f'{z}_cloud'] != '' for z in ZONES):
        c = (out['over_mid'] + out['over_high']) / 100; east = (out['e100_mid'] + out['e100_high']) / 100
        lo = out['over_low'] / 100; ray_mid = (out['e300_mid'] + out['e400_mid']) / 200
        out['obs_v3'] = round(100 * c * (1 - lo)); out['obs_v5'] = round(100 * max(c, east) * (1 - lo) * (1 - ray_mid))
    else:
        out['obs_v3'] = out['obs_v5'] = ''
    out['sat_v6'] = v6(out)
    # pre-dawn: the same formula on the scan 50 min earlier (about sunrise - 70 min; in the archive about 15 min later),
    # i.e. what a forecast issued about 40 min before the colour could have said. Cloud is not moved on: persistence.
    try:
        pv, pd = read_scan(scan_start(target - dt.timedelta(minutes=50)), zones, sess, debug)
    except Exception as e:
        pv, pd = None, {'error': f'{type(e).__name__}: {str(e)[:150]}'}
    out['pre_scan_utc'] = pv['scan_utc'] if pv else ''
    out['pre_v6'] = v6(pv) if pv else ''
    # labels as score.mjs gives v3's, with the satellite's low cloud over Manly; printed and in the JSON, not the CSV
    lab = lambda s, v: '' if s == '' else 'Likely' if s >= 55 else 'Possible' if s >= 30 else 'Faint glow' if v['over_low'] < 30 else 'Unlikely'
    out['label_v6'] = lab(out['sat_v6'], out)
    out['pre_label_v6'] = lab(out['pre_v6'], pv) if pv else ''
    detail['pre'] = {**pd, 'values': pv} if pv else (pd or {'error': 'pre-dawn scan not in the archive'})
    out['_detail'] = detail
    return out


def log(since):
    today = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=10)).date()   # Sydney date (AEST; at 06:07 AEDT it is the same)
    if not os.path.exists(CSV):
        open(CSV, 'wb').write((HEAD + '\r\n').encode())
    have = {l.split(',')[0] for l in open(CSV, encoding='utf8').read().splitlines()[1:]}
    d = since or today - dt.timedelta(days=5)
    while d <= today:
        ds = d.isoformat()
        if ds not in have:
            try:
                o = morning(ds)
            except Exception as e:
                o = {'date': ds, 'error': f'{type(e).__name__}: {str(e)[:150]}'}
            detail = o.pop('_detail', None)
            if 'error' not in o:
                row = [str(o[k]) for k in HEAD.split(',')]
                with open(CSV, 'ab') as fh: fh.write((','.join(row) + '\r\n').encode())
                folder = D + f'pink-dawn-checks/{ds}'
                os.makedirs(folder, exist_ok=True)
                json.dump({**o, **detail}, open(folder + '/himawari.json', 'w'), indent=1)
            print(json.dumps({**o, 'logged': 'error' not in o}))
        d += dt.timedelta(days=1)


def v6_dusk(v):
    """Dusk v6: the dawn v6 with the light path flipped (see DUSK in the docstring)."""
    if any(v.get(f'{z}_cloud', '') == '' for z in DUSK_ZONES): return ''
    screen = max((v[f'{z}_mid'] + v[f'{z}_high']) / 100 for z in ('over', 'e100', 'e200'))
    thick = sum(v[f'{z}_cloud'] - v[f'{z}_thin'] for z in ('w200', 'w300', 'w400')) / 300
    return round(100 * screen * (1 - v['over_low'] / 100) * (1 - thick))


def evening(date_str, debug=False):
    """One evening (Sydney date of the sunset): the scan that starts in the 10 min before sunset + 20 min, and the one
    before sunset - 70 min (see DUSK in the docstring for why none nearer sunset)."""
    day = dt.date.fromisoformat(date_str)
    ss = sunset_utc(day)
    target = ss + dt.timedelta(minutes=20)
    sess = requests.Session()
    az = sunrise_azimuth(day)
    zones = dusk_zone_pixels(az, 360 - az)
    vals, detail = read_scan(scan_start(target), zones, sess, debug)
    if vals is None:
        return {'date': date_str, 'error': f'no Himawari cloud files for the {scan_start(target):%H:%M} UTC scan (yet)'}
    out = {'date': date_str, **vals}
    out['obs_v3'] = round((out['over_mid'] + out['over_high']) * (1 - out['over_low'] / 100)) if out['over_cloud'] != '' else ''
    out['sat_v6'] = v6_dusk(out)
    try:
        pv, pd = read_scan(scan_start(ss - dt.timedelta(minutes=70)), zones, sess, debug)
    except Exception as e:
        pv, pd = None, {'error': f'{type(e).__name__}: {str(e)[:150]}'}
    out['pre_scan_utc'] = pv['scan_utc'] if pv else ''
    out['pre_v6'] = v6_dusk(pv) if pv else ''
    lab = lambda s, v: '' if s == '' else 'Likely' if s >= 55 else 'Possible' if s >= 30 else 'Faint glow' if v['over_low'] < 30 else 'Unlikely'
    out['label_v6'] = lab(out['sat_v6'], out)
    out['pre_label_v6'] = lab(out['pre_v6'], pv) if pv else ''
    detail['pre'] = {**pd, 'values': pv} if pv else (pd or {'error': 'earlier scan not in the archive'})
    out['_detail'] = detail
    return out


def log_dusk(since):
    """Append every missing evening of the last 6, up to the last sunset (+45 min, so its scan is in), to pink-dusk-himawari.csv."""
    from zoneinfo import ZoneInfo
    now = dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(ZoneInfo('Australia/Sydney')).date()
    last = today if now.replace(tzinfo=None) > sunset_utc(today) + dt.timedelta(minutes=45) else today - dt.timedelta(days=1)
    if not os.path.exists(DUSK_CSV):
        open(DUSK_CSV, 'wb').write((DUSK_HEAD + '\r\n').encode())
    have = {l.split(',')[0] for l in open(DUSK_CSV, encoding='utf8').read().splitlines()[1:]}
    d = since or last - dt.timedelta(days=5)
    while d <= last:
        ds = d.isoformat()
        if ds not in have:
            try:
                o = evening(ds)
            except Exception as e:
                o = {'date': ds, 'error': f'{type(e).__name__}: {str(e)[:150]}'}
            detail = o.pop('_detail', None)
            if 'error' not in o:
                row = [str(o[k]) for k in DUSK_HEAD.split(',')]
                with open(DUSK_CSV, 'ab') as fh: fh.write((','.join(row) + '\r\n').encode())
                folder = D + f'pink-dusk-checks/{ds}'
                os.makedirs(folder, exist_ok=True)
                json.dump({**o, **detail}, open(folder + '/himawari.json', 'w'), indent=1)
            print(json.dumps({**o, 'logged': 'error' not in o}))
        d += dt.timedelta(days=1)


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--dusk' in a:
        a = [x for x in a if x != '--dusk']
        if a and a[0] == '--log':
            log_dusk(dt.date.fromisoformat(a[a.index('--since') + 1]) if '--since' in a else None)
        elif a and re.fullmatch(r'\d{4}-\d\d-\d\d', a[0]):
            o = evening(a[0], debug='--debug' in a); o.pop('_detail', None); print(json.dumps(o))
        else:
            print(__doc__); sys.exit(1)
        sys.exit(0)
    if a and a[0] == '--log':
        since = dt.date.fromisoformat(a[a.index('--since') + 1]) if '--since' in a else None
        log(since)
    elif a and re.fullmatch(r'\d{4}-\d\d-\d\d', a[0]):
        o = morning(a[0], debug='--debug' in a); o.pop('_detail', None); print(json.dumps(o))
    else:
        print(__doc__); sys.exit(1)
