"""Evening satellite check for tonight's sunset (owner, 23 Dec 2026: "Yes, build it").

Reads the Himawari-9 scan that starts in the 10 min before sunset - 70 min (the dusk "pre" scan of himawari.py; never
one nearer sunset, because from about 40 min before sunset the satellite's daylight test reads clear sky as low cloud)
and scores it with the dusk satellite formulas:
  sat_v6 = 100 x max(mid + high over Manly, e100, e200) x (1 - low over Manly) x (1 - thick), thick = MEAN of
           (cloud - thin cirrus) over w200, w300, w400 (100-400 km west, inland);
  sat_v7 = the same with the MAX of the three in place of the mean (test since 18 Dec 2026: one bank anywhere on the
           light path cuts the late light).
Labels as the dusk card: Likely >= 55, Possible >= 30, else Faint glow when low over Manly < 30%, else Unlikely.
The cloud is held where it was about 70 min before sunset; nothing moves it on.

Writes nowcast.json to the public repo . (sky numbers only), commits and pushes it,
and appends a row to ./pink-dusk-nowcast.csv (never rewrites rows).

usage: python -I dusk_nowcast.py [YYYY-MM-DD] [--dry]     one check on the sunset - 70 min scan; --dry = print only
       pythonw -I dusk_nowcast.py --auto
              REPEATING (owner, 23 Dec 2026: "confirm the forecast as soon as possible and all the way to the event"):
              run every 10 min by the Windows task "Pink dusk satellite check". Between sunset - 3 h and sunset it takes
              the newest scan in the archive that starts no later than sunset - 50 min (so it ends before the -40 min
              window), and publishes it only when it is a scan nowcast.json does not have yet. nowcast.json keeps
              every check of the evening in "checks", so the card shows the trend. Output goes to nowcast.log here.
"""
import datetime as dt, json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import himawari as H, requests
from zoneinfo import ZoneInfo

SYD = ZoneInfo('Australia/Sydney')
REPO = os.environ.get('NOWCAST_REPO', '.')
CSV = os.environ.get('NOWCAST_CSV', H.D + 'pink-dusk-nowcast.csv')
NO_GIT = '--no-git' in sys.argv          # the GitHub Actions copy: the workflow commits
HEAD = 'date,made,sunset,scan_utc,scan_local,over_low,screen,thick,thick_max,sat_v6,label_v6,sat_v7,label_v7'


def label(s, low):
    return 'Likely' if s >= 55 else 'Possible' if s >= 30 else 'Faint glow' if low < 30 else 'Unlikely'


def current():
    try:
        return json.load(open(REPO + '/nowcast.json', encoding='utf-8'))
    except Exception:
        return {}


def main():
    a = sys.argv[1:]
    dry, auto = '--dry' in a, '--auto' in a
    ds = next((x for x in a if len(x) == 10 and x[4] == '-'), None) or dt.datetime.now(SYD).date().isoformat()
    day = dt.date.fromisoformat(ds)
    ss = H.sunset_utc(day)                                     # naive UTC
    az = H.sunrise_azimuth(day)
    zones = H.dusk_zone_pixels(az, 360 - az)
    sess = requests.Session()
    if auto:
        now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        if not (ss - dt.timedelta(hours=3) <= now <= ss):
            return                                             # outside the window: quiet
        last = H.scan_start(min(ss - dt.timedelta(minutes=50), now - dt.timedelta(minutes=12)))
        have = current()
        done = {c['scan_utc'] for c in have.get('checks', [])} if have.get('date') == ds else set()
        v = None
        for k in range(3):                                     # newest first; the archive lags 15-20 min
            scan = last - dt.timedelta(minutes=10 * k)
            if f'{scan:%Y-%m-%d %H:%M}' in done:
                print(f'{ds}: no newer scan than {scan:%H:%M} UTC'); return
            v, _ = H.read_scan(scan, zones, sess)
            if v is not None: break
    else:
        scan = H.scan_start(ss - dt.timedelta(minutes=70))
        v, _ = H.read_scan(scan, zones, sess)
    if v is None:
        print(json.dumps({'date': ds, 'error': f'the {scan:%H:%M} UTC scan is not in the archive yet (about 15-20 min after it starts)'}))
        sys.exit(2)
    if any(v.get(f'{z}_cloud', '') == '' for z in H.DUSK_ZONES):
        print(json.dumps({'date': ds, 'error': 'a zone has no pixels on this scan'})); sys.exit(2)
    screen = max((v[f'{z}_mid'] + v[f'{z}_high']) / 100 for z in ('over', 'e100', 'e200'))
    t = [(v[f'{z}_cloud'] - v[f'{z}_thin']) / 100 for z in ('w200', 'w300', 'w400')]
    mean, mx = sum(t) / 3, max(0.0, *t)
    base = min(1.0, screen) * (1 - v['over_low'] / 100)
    s6, s7 = round(100 * base * (1 - mean)), round(100 * base * (1 - mx))
    utc = lambda x: x.replace(tzinfo=dt.timezone.utc).astimezone(SYD)
    made = dt.datetime.now(SYD)
    sc = dt.datetime.strptime(v['scan_utc'], '%Y-%m-%d %H:%M')
    out = {'date': ds, 'made': made.strftime('%Y-%m-%d %H:%M'), 'sunset': utc(ss).strftime('%H:%M'),
           'scan_utc': v['scan_utc'], 'scan_local': utc(sc).strftime('%H:%M'),
           'over_low': v['over_low'], 'over_cover': v['over_mid'] + v['over_high'],
           'e100_cover': v['e100_mid'] + v['e100_high'], 'e200_cover': v['e200_mid'] + v['e200_high'],
           'screen': round(100 * min(1.0, screen)), 'thick': round(100 * mean), 'thick_max': round(100 * mx),
           'west': {z: {k: v[f'{z}_{k}'] for k in ('cloud', 'low', 'mid', 'high', 'thin')} for z in ('w100', 'w200', 'w300', 'w400')},
           'sat_v6': s6, 'label_v6': label(s6, v['over_low']), 'sat_v7': s7, 'label_v7': label(s7, v['over_low'])}
    have = current()
    prev = have.get('checks', []) if have.get('date') == ds else []
    out['checks'] = sorted([c for c in prev if c['scan_utc'] != out['scan_utc']]
                           + [{k: out[k] for k in ('scan_utc', 'scan_local', 'made', 'sat_v6', 'label_v6', 'sat_v7', 'label_v7', 'thick_max', 'over_low')}],
                           key=lambda c: c['scan_utc'])
    print(json.dumps(out))
    if dry:
        return
    if not os.path.exists(CSV):
        open(CSV, 'wb').write((HEAD + '\r\n').encode())
    row = [str(out[k]) for k in HEAD.split(',')]
    with open(CSV, 'ab') as fh:
        fh.write((','.join(row) + '\r\n').encode())
    g = lambda *c: subprocess.run(['git', '-C', REPO, *c], capture_output=True, text=True)
    if not NO_GIT:
        p = g('pull', '-q', '--ff-only')
        if p.returncode: print('git pull failed:', p.stderr.strip()); sys.exit(3)
    with open(REPO + '/nowcast.json', 'w', encoding='utf-8', newline='\n') as fh:
        json.dump(out, fh, indent=1); fh.write('\n')
    if NO_GIT:
        print('written'); return
    g('add', 'nowcast.json')
    if g('diff', '--cached', '--quiet').returncode == 0:
        print('unchanged'); return
    c = g('commit', '-q', '-m', f'Sunset satellite check {ds} ({out["scan_local"]} scan): v7 {s7} {out["label_v7"]}, v6 {s6}')
    if c.returncode: print('git commit failed:', c.stderr.strip()); sys.exit(3)
    p = g('push', '-q')
    print('pushed' if p.returncode == 0 else 'git push failed: ' + p.stderr.strip())
    if p.returncode: sys.exit(3)


if __name__ == '__main__':
    if '--auto' in sys.argv and not os.environ.get('GITHUB_ACTIONS'):   # pythonw has no console: log to a file
        logf = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'nowcast.log')
        sys.stdout = sys.stderr = open(logf, 'a', encoding='utf-8')
        print(dt.datetime.now(SYD).strftime('%Y-%m-%d %H:%M'), end=' ')
        try:
            main()
        except SystemExit:
            pass
        except Exception as e:
            print('error:', type(e).__name__, str(e)[:200])
        print(flush=True)
    else:
        main()
# (GitHub Actions runs --auto --no-git with stdout as its log)
