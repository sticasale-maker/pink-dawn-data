"""Sunset frames from WebcamSydney 1, the Sydney Harbour live cam (owner, 23 Dec 2026: "Yes, add WebcamSydney 1").

The Manly cams never see the sunset sky: the east cam looks away from it and the Overview wall only reflects it.
WebcamSydney 1 (YouTube live 5uZa3-RMFos) sits on the north shore looking south-west over the Opera House, the
city and the Bridge, so the western sky where the sun sets (az ~242 deg in December) is in or near frame. The cloud
that makes a Manly sunset is 6-12 km up and spans hundreds of km, so a cam 10 km away sees the same sky.

  python -I harbour_cam.py            wait for tonight's sunset, capture at sunset, +10 and +20 min (Windows task 16:30)
  python -I harbour_cam.py --now      one capture now (test)

Each capture: headless browser on the embed page, muted, a screenshot of the playing video only (no download of the
stream). Saved to Drive pink-harbour/YYYY-MM-DD/HHMM_<rel>.jpg (never to the public data repo). Measured over the
top SKY_FRAC of the frame (above the skyline):
  soft_pink = as dawn_frames.py's dusk soft pink (hue 260-360 or 0-10, sat >= 0.05, value >= 0.18), x100 / sky px
  warm      = same with hue 290-360 or 0-45 and sat >= 0.20 (dawn_frames' pinkness: catches orange too)
  sky_rgb   = mean colour of the sky band
One row per capture to Drive pink-harbour-checks.csv:
  date,sunset,time,min_rel,soft_pink,warm,sky_rgb,file,status
Never rewrite rows. Report only: nothing here feeds the score.
"""
import colorsys, datetime as dt, os, sys, time, traceback
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import himawari as H
from PIL import Image

SYD = ZoneInfo("Australia/Sydney")
VIDEO = "5uZa3-RMFos"
EMBED = f"https://www.youtube.com/watch?v={VIDEO}"   # the bare embed refuses to play (Error 153)
SKY_FRAC = 0.30
OFFSETS = (0, 10, 20)            # minutes from sunset
OUT = os.environ.get("HARBOUR_OUT", H.D + "pink-harbour/")
CSV = os.environ.get("HARBOUR_CSV", H.D + "pink-harbour-checks.csv")
LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "harbour_cam.log")


def log(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(dt.datetime.now(SYD).strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")


def measure(path):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    sky = im.crop((0, 0, w, int(h * SKY_FRAC))).resize((240, max(1, int(240 * h * SKY_FRAC / w))))
    px = list(getattr(sky, "get_flattened_data", sky.getdata)())
    soft = warm = 0.0
    sr = sg = sb = 0
    for r, g, b in px:
        sr += r; sg += g; sb += b
        hh, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        deg = hh * 360
        if v >= 0.18:
            if s >= 0.05 and (deg >= 260 or deg <= 10):
                soft += s
            if s >= 0.20 and (deg >= 290 or deg <= 45):
                warm += s
    n = len(px)
    return round(100 * soft / n, 2), round(100 * warm / n, 2), "#%02x%02x%02x" % (sr // n, sg // n, sb // n)


def capture(path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel=os.environ.get("HARBOUR_BROWSER", "msedge"), headless=True)   # Edge plays YouTube's codecs
        except Exception:
            b = p.chromium.launch(headless=True)
        try:
            page = b.new_page(viewport={"width": 1280, "height": 720})
            page.goto(EMBED, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector("video", timeout=30000)
            page.evaluate("(()=>{const v=document.querySelector('video');v.muted=true;v.play().catch(()=>{})})()")
            ok = False
            for _ in range(60):
                st = page.evaluate("(()=>{const v=document.querySelector('video');return v?[v.readyState,v.currentTime,v.paused,v.videoWidth]:null})()")
                if st and st[0] >= 3 and st[1] > 3 and not st[2] and st[3] > 0:
                    ok = True
                    break
                if st and st[2]:
                    page.evaluate("document.querySelector('video').play().catch(()=>{})")
                time.sleep(1)
            if not ok:
                txt = page.inner_text("body")[:160].replace("\n", " / ")
                return f"not playing {st} page: {txt}"
            page.mouse.move(5, 715)
            time.sleep(4)                                   # let the title bar and controls fade
            page.add_style_tag(content=".ytp-chrome-top,.ytp-chrome-bottom,.ytp-gradient-top,.ytp-gradient-bottom,.ytp-pause-overlay,.ytp-watermark{display:none!important}")
            page.locator("video").screenshot(path=path, type="jpeg", quality=88)
            return "ok"
        finally:
            b.close()


def one(sunset, target, rel):
    os.makedirs(OUT + target.strftime("%Y-%m-%d"), exist_ok=True)
    name = target.strftime("%Y-%m-%d/%H%M") + f"_{rel:+d}.jpg"
    path = OUT + name
    try:
        status = capture(path)
    except Exception as e:
        status = "error " + str(e).splitlines()[0][:120]
        log(traceback.format_exc())
    sp = wm = rgb = ""
    if status == "ok":
        sp, wm, rgb = measure(path)
    status = status.replace(",", ";")
    new = not os.path.exists(CSV)
    with open(CSV, "a", newline="") as f:
        if new:
            f.write("date,sunset,time,min_rel,soft_pink,warm,sky_rgb,file,status\r\n")
        now = dt.datetime.now(SYD)
        f.write(f"{target:%Y-%m-%d},{sunset:%H:%M},{now:%H:%M:%S},{rel},{sp},{wm},{rgb},{name if status == 'ok' else ''},{status}\r\n")
    log(f"{name} {status} soft_pink={sp} warm={wm} sky={rgb}")


def main():
    if "--now" in sys.argv:
        now = dt.datetime.now(SYD)
        ss = H.sunset_utc(now.date()).replace(tzinfo=dt.timezone.utc).astimezone(SYD)
        one(ss, now, round((now - ss).total_seconds() / 60))
        return
    today = dt.datetime.now(SYD).date()
    ss = H.sunset_utc(today).replace(tzinfo=dt.timezone.utc).astimezone(SYD)
    log(f"start; sunset {ss:%H:%M}")
    for rel in OFFSETS:
        t = ss + dt.timedelta(minutes=rel)
        wait = (t - dt.datetime.now(SYD)).total_seconds() - 40   # the browser takes ~40 s to start playing
        if wait < -300:
            log(f"skip {rel:+d}: already past"); continue
        if wait > 0:
            time.sleep(wait)
        one(ss, t, rel)


if __name__ == "__main__":
    main()
