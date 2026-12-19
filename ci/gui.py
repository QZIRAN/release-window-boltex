"""Short, unattended Release Window integration test on a fresh job-local display."""
from hashlib import sha256
import os
from pathlib import Path
import re
import signal
import json
import shutil
import urllib.request
from inspect_feed import inspect
from folder import checked_folder
from match import near, norm, row_point, check_visible, pixel_format, validate_probe
import secrets
import subprocess as sp
from time import monotonic, sleep

ROOT = Path.cwd()
OUT = Path("/evidence")
assert ROOT == Path("/tmp/window") and os.environ["CI"] == "1"
assert os.environ["DISPLAY"].startswith(":") and Path.home() == ROOT / "home"
assert Path(os.environ["XAUTHORITY"]).is_relative_to(ROOT)


def empty_session_keyring():
    # The test has a private D-Bus and a brand-new tmpfs home. Never connect
    # to an existing keyring. No password is read, persisted or passed in argv.
    if (ROOT != Path("/tmp/window") or os.getuid() != 1000 or
            not Path("/.dockerenv").exists() or not os.environ.get("DBUS_SESSION_BUS_ADDRESS") or
            (Path.home() / ".local/share/keyrings").exists()):
        raise RuntimeError("A clean container and fresh session are required")
    sp.run(["gnome-keyring-daemon", "--daemonize", "--components=secrets", "--unlock"],
           input=secrets.token_hex(32).encode("ascii"), stdout=sp.DEVNULL,
           check=True, timeout=8)
    # Check only that our isolated session owns the standard Secret Service name.
    reply = sp.check_output(["dbus-send", "--session", "--print-reply", "--dest=org.freedesktop.DBus",
                             "/org/freedesktop/DBus", "org.freedesktop.DBus.NameHasOwner",
                             "string:org.freedesktop.secrets"], timeout=5)
    if b"boolean true" not in reply:
        raise RuntimeError("No empty session keyring provider")


def x(*args, optional=False):
    return sp.run(["xdotool", *map(str, args)], check=not optional,
                  text=True, stdout=sp.PIPE, stderr=sp.DEVNULL if optional else None,
                  timeout=5).stdout.strip()


def visible_windows():
    # Only windows of the signed application launched in our process group.
    found = []
    for wid in x("search", "--onlyvisible", "--name", ".*", optional=True).split():
        pid = x("getwindowpid", wid, optional=True)
        if not pid.isdigit():
            continue
        try:
            if os.getpgid(int(pid)) != app.pid:
                continue
        except ProcessLookupError:
            continue
        info = x("getwindowgeometry", "--shell", wid, optional=True)
        geo = dict(re.findall(r"(\w+)=(\d+)", info))
        w, h = int(geo.get("WIDTH", 0)), int(geo.get("HEIGHT", 0))
        if w >= 300 and h >= 48:
            found.append((w*h, wid, w, h))
    return found


def window():
    found = visible_windows()
    if not found:
        return None
    active = x("getactivewindow", optional=True)
    return active if any(wid == active for _, wid, _, _ in found) else max(found)[1]


def focus_existing_launcher(current, windows):
    # An already visible first-run launcher can be behind the welcome
    # carousel. Never dismiss the latter or send input to login controls.
    candidates = [wid for _, wid, w, h in windows
                  if wid != current and (w, h) == (892, 720)]
    if len(candidates) != 1:
        return False
    x("windowactivate", candidates[0])
    sleep(0.7)
    return window() == candidates[0]


def wait_window(seconds):
    limit = monotonic() + seconds
    while monotonic() < limit:
        wid = window()
        if wid:
            return wid
        sleep(0.7)
    raise RuntimeError("No visible Boltex window")


def visible_size(wid, still=False):
    # XGetImage requires the entire requested area to fit on the display.
    # The full-size settings view may retain the smaller launcher's origin.
    sw, sh = map(int, x("getdisplaygeometry").split())
    for attempt in range(3):
        if window() != wid:
            raise RuntimeError("Unexpected application window")
        pos = dict(re.findall(r"(\w+)=(-?\d+)", x("getwindowgeometry", "--shell", wid)))
        px, py, w, h = (int(pos[k]) for k in ("X", "Y", "WIDTH", "HEIGHT"))
        print("App rectangle", px, py, w, h, "on", sw, sh)
        if w > sw or h > sh or min(w, h) < 1:
            raise RuntimeError("Application larger than the isolated display")
        if 0 <= px <= sw-w and 0 <= py <= sh-h:
            return w, h
        # Allow only the measured two-pixel Openbox border in an OCR
        # still. The test video must use the complete window.
        if still and (w, h) == (sw, sh) and (px, py) == (2, 2):
            return w-2, h-2
        if attempt == 0:
            x("windowmove", wid, 0, 0)
        sleep(0.6)
    raise RuntimeError("Application outside the isolated display")


def observe(label, wid=None):
    wid = wid or wait_window(5)
    if window() != wid:
        raise RuntimeError("Unexpected focus change")
    # Boltex resizes the same X11 window from a compact bar to a full panel.
    # Open a fresh capture for this XID. A cached GTK foreign surface
    # can keep the old bounds (892 x 720) after expanding the settings.
    width, height = visible_size(wid, still=True)
    image = ROOT / "frame.png"
    sp.run(["ffmpeg", "-v", "error", "-nostdin", "-f", "x11grab", "-framerate", "10",
            "-window_id", wid, "-video_size", f"{width}x{height}", "-i", os.environ["DISPLAY"],
            "-frames:v", "1", "-threads", "1", "-y", str(image)], check=True, timeout=6)
    if not image.is_file() or image.stat().st_size == 0:
        raise RuntimeError("No frame received for the application window")
    # Read the PNG directly with libavcodec. The extracted GTK packages
    # have no post-install loader cache. Only the OCR input is enlarged.
    raw = sp.check_output(["ffmpeg", "-v", "error", "-nostdin", "-i", str(image),
                           "-s", f"{width*2}x{height*2}", "-threads", "1",
                           "-c:v", "png", "-f", "image2pipe", "-"], timeout=6)
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise RuntimeError("No PNG data for text recognition")
    tsv = sp.check_output(["tesseract", "stdin", "stdout", "--psm", "11", "tsv"],
                          input=raw, timeout=10, stderr=sp.DEVNULL).decode()
    words = []
    for line in tsv.splitlines()[1:]:
        fields = line.split("\t")
        if len(fields) == 12 and fields[11].strip():
            a, b, w, h = map(int, fields[6:10])
            words.append((fields[11].strip().lower(), (2*a+w)//4, (2*b+h)//4))
    if re.search(r"sign in with|unlock vault|enter password|verification code|enter your email", text(words)):
        raise RuntimeError("Identity prompt")
    if label in ("personal-apps", "reloaded", "filtered", "app-detail", "reviewed", "dashboard", "support", "compare", "verify"):
        shutil.copyfile(image, ROOT / "last.png")
    print(label, width, height, len(words), "visible words")
    return wid, words


def text(words):
    return " ".join(w[0] for w in words)


def click(state, labels):
    wid, words = state
    if wid != window():
        return False
    for match in labels:
        for word, px, py in reversed(words):
            if word.strip(".,:!()") == match:
                x("mousemove", "--window", wid, px, py, "click", 1)
                sleep(1.3)
                return True
    return False


def key(*keys):
    if not window():
        raise RuntimeError("No application window for input")
    if window() != x("getactivewindow", optional=True):
        raise RuntimeError("Foreign focus")
    x("key", "--clearmodifiers", *keys)


def content_ready(words):
    # A visible GTK menu does not imply the launcher web view has painted.
    menu = {"boltex", "bolt", "edit", "view", "file", "help", "window"}
    return any(len(word) >= 3 and word not in menu for word, _, _ in words)


def launcher_ready(words, width):
    # The large welcome carousel can appear transiently before the
    # local desktop is ready. It has no launcher controls.
    label = text(words)
    if width > 1080 or "sign in" in label or "keychain" in label:
        return False
    return bool(re.search("search|reaching|ctrl alt|anywhere|customize|quick note|page capture", label))


def startup():
    sleep(8)
    restored = False
    summoned = False
    reloaded = False
    for attempt in range(10):
        sleep(3)
        if not window():
            # A global toggle can hide the splash instead of opening the launcher.
            # Never send the shortcut again while a visible window is transitioning.
            if restored:
                wait_window(6)
            else:
                restored = True
                x("key", "ctrl+alt+space")
                sleep(1.5)
                wait_window(8)
        state = observe("startup-" + str(attempt))
        geometry = x("getwindowgeometry", "--shell", state[0])
        width = int(re.search(r"WIDTH=(\d+)", geometry).group(1))
        if content_ready(state[1]) and launcher_ready(state[1], width):
            return state
        # Reload only on the explicit first-run recovery screen, at most once.
        if width == 1440 and "HEIGHT=816" in geometry.splitlines():
            words = text(state[1])
            if "trouble starting" in words and "cache" in words and "reload" in words:
                if reloaded:
                    raise RuntimeError("Startup recovery failed after a single Reload Boltex")
                button = [(v, a, b) for v, a, b in state[1]
                          if 645 < a < 790 and 450 < b < 497]
                if not click((state[0], button), ["reload", "boltex"]):
                    raise RuntimeError("No identifiable application recovery button")
                reloaded = True
                sleep(3)
                continue
        # OCR can split or omit the sign-in button. Use only the observed
        # welcome geometry for this check, independent of button text.
        if width == 1440 and "HEIGHT=816" in geometry.splitlines() and attempt >= 1:
            windows = visible_windows()
            print("Visible application sizes", [(w, h) for _, _, w, h in windows])
            if focus_existing_launcher(state[0], windows):
                foreground = observe("foreground-launcher")
                if launcher_ready(foreground[1], 892):
                    return foreground
            if (not summoned and len(windows) == 1 and not restored
                    and windows[0][1] == state[0] and attempt == 1):
                # Official local shortcut shown by the first-run tour.
                # Individual use is account-free. Never use a login button.
                summoned = True
                print("Requesting the local launcher with the tour shortcut")
                x("key", "ctrl+alt+space")
                sleep(1)
                continue
            if attempt >= 3:
                break
        print("Waiting for the local launcher, no account controls used")
    raise RuntimeError("Local launcher unavailable. No sign-in or import attempted.")


def tour_controls(words, width, height):
    # Bounds observed in the 1.0.5 Linux first-run panel. Do not interact with
    # account, capture or integration controls when layout or text is unknown.
    if (width, height) != (892, 720):
        return None
    if ("reaching boltex" in words or "press ctrl alt space" in words
            or ("customize" in words and "anywhere" in words)):
        return 709, 170
    if "page capture" in words and "settings" in words and "turn" in words:
        return 853, 617
    return None


def pair_position(words, left, right):
    # Tesseract's sparse mode may report text out of reading order.
    for first, x1, y1 in words:
        if first.strip(".,:") not in left:
            continue
        for other, x2, y2 in words:
            if other.strip(".,:") == right and 10 < x2-x1 < 95 and abs(y2-y1) <= 9:
                return x2, y2
    return None


def settings_screen(label):
    if "sign in with" in label or "keychain access" in label:
        return "stop"
    if re.search("sections|personalization|desktop app|window settings|system integration|boltex apps", label):
        return "settings"
    if re.search("search everything|quick note|hide tips|/notes|needs attention|mail and calendar", label):
        return "home"
    return "unknown"


def stable_settings(label):
    for attempt in range(2):
        key("ctrl+comma")
        sleep(1.6 if attempt == 0 else 2.6)
        state = observe(label + str(attempt))
        kind = settings_screen(text(state[1]))
        print("Surface after shortcut:", kind)
        if kind == "settings":
            sleep(0.6)
            state = observe(label + "-settled" + str(attempt))
            if settings_screen(text(state[1])) == "settings":
                return state
        if settings_screen(text(state[1])) != "home":
            break
        # The launcher may regain focus after first-run prompts. Restore
        # focus to its search box only on the known, compact home screen.
        geom = x("getwindowgeometry", "--shell", state[0])
        if "WIDTH=892" not in geom:
            break
        x("mousemove", "--window", state[0], 219, 125, "click", 1)
        sleep(0.6)
    return state


def rail_point(words):
    # Anchor the hover to the keyboard row in the two observed desktop layouts.
    for word, px, py in words:
        if word.strip(":") == "keyboard" and 140 < py < 480:
            if 100 <= px <= 155:
                return 26, py + 89
            if 166 <= px <= 235:
                return 92, py + 122
    return None


def device_header(words):
    for word, px, py in words:
        if word != "apps" or px < 140 or py < 250:
            continue
        row = {v for v, x0, y0 in words if 0 < x0-px < 170 and abs(y0-py) < 10}
        if {"on", "this", "device"} <= row:
            return px, py
    return None


def expand_device(state):
    # Collapse only the gallery header, never an Add or Share button.
    if "gallery" in text(state[1]) and "approved" in text(state[1]):
        header = [(v, px, py) for v, px, py in state[1]
                  if v == "gallery" and 145 < px < 455 and 290 < py < 340]
        if click((state[0], header), ["gallery"]):
            state = observe("gallery-folded")
    point = device_header(state[1])
    if point and window() == state[0]:
        x("mousemove", "--window", state[0], *point, "click", 1)
        sleep(1.1)
        state = observe("personal-apps")
    return state


def settings_import():
    state = stable_settings("settings")
    words = text(state[1])
    if settings_screen(words) != "settings":
        geom = x("getwindowgeometry", "--shell", state[0])
        if "WIDTH=892" not in geom or settings_screen(words) != "home":
            raise RuntimeError("No settings entry in the launcher")
        x("mousemove", "--window", state[0], 863, 126, "click", 1)
        sleep(1)
        if not click(observe("menu"), ["settings", "preferences"]):
            raise RuntimeError("Settings menu unavailable")
        sleep(1)
        state = observe("preferences")
    if "apps on this device" not in text(state[1]):
        # Hover first to identify the package icon without changing settings.
        hover = rail_point(state[1])
        rail = False
        if hover:
            x("mousemove", "--window", state[0], *hover)
            sleep(1.1)
            tip = observe("rail")
            if pair_position(tip[1], {"boltex", "bolt", "user"}, "apps"):
                x("click", 1)
                sleep(1.5)
                state = observe("rail-apps")
                rail = True
        opened = not rail and click(state, ["sections"])
        if not rail and not opened:
            # On the compact settings screen, use the observed button
            # next to Back only when the settings row is firmly located.
            point = next(((192, py) for word, px, py in state[1]
                          if word == "back" and 70 < px < 150 and 200 < py < 420), None)
            if point:
                x("mousemove", "--window", state[0], *point, "click", 1)
                sleep(1.2)
                opened = True
        if opened:
            state = observe("sections")
            if settings_screen(text(state[1])) == "home":
                state = stable_settings("reopened")
                if click(state, ["sections"]):
                    state = observe("section-list")
        # The narrow Linux layout uses a vertical icon rail. Use labelled
        # sections or their tooltips rather than a guessed position.
        target = pair_position(state[1], {"boltex", "bolt", "user"}, "apps")
        if not target and not rail:
            # The Settings search button is the first magnifier in its rail.
            # Query the settings list, not the global launcher or an account.
            if opened and settings_screen(text(state[1])) != "home":
                key("Escape")
                sleep(0.7)
                state = observe("settings-return")
            if settings_screen(text(state[1])) == "settings":
                anchor = rail_point(state[1])
                if anchor and ((anchor[0] == 26 and abs(anchor[1]-514) <= 8) or
                               (anchor[0] == 92 and abs(anchor[1]-403) <= 8)):
                    x("mousemove", "--window", state[0], anchor[0], 220 if anchor[0] == 26 else 99, "click", 1)
                    sleep(0.75)
                    state = observe("settings-search")
                    if "search" in text(state[1]) and settings_screen(text(state[1])) != "home":
                        x("type", "--delay", "60", "Boltex Apps")
                        sleep(0.9)
                        state = observe("matching-settings")
                        target = pair_position(state[1], {"boltex", "bolt", "user"}, "apps")
        if not rail:
            if not target:
                raise RuntimeError("Boltex Apps section unavailable")
            x("mousemove", "--window", state[0], *target, "click", 1)
            sleep(1.5)
            state = observe("apps")
    if not re.search("apps on this device|boltpack|drop.*pack|boltex apps", text(state[1])):
        raise RuntimeError("The personal pack import area is unavailable")
    return expand_device(state)


def install():
    state = startup()
    for i in range(4):
        words = text(state[1])
        if "keychain access" in words or "sign in instead" in words:
            raise RuntimeError("Startup blocked. No personal sign-in attempted.")
        geom = dict(re.findall(r"(\w+)=(\d+)", x("getwindowgeometry", "--shell", state[0])))
        target = tour_controls(words, int(geom["WIDTH"]), int(geom["HEIGHT"]))
        if target and window() == state[0]:
            x("mousemove", "--window", state[0], *target, "click", 1)
            sleep(1.2)
            if not window():
                break
            state = observe("dismiss-" + str(i))
            continue
        if not re.search("welcome|getting started|onboarding|quick tour|choose your", words):
            break
        if not click(state, ["skip", "later"]):
            break
        if not window():
            break
        state = observe("welcome-" + str(i))
    if not window():
        x("key", "ctrl+alt+space")
        sleep(1)
    wid = wait_window(5)
    x("windowactivate", wid)
    state = observe("launcher", wid)
    words = text(state[1])
    if "keychain" in words or "reaching boltex" in words or "sign in" in words:
        raise RuntimeError("Startup panel still open")
    return settings_import()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def live_rows():
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    url = "https://endoflife.date/api/v1/products/nodejs/"
    with client.open(url, timeout=10) as response:
        if response.url != url or response.status != 200:
            raise RuntimeError("Feed unavailable")
        raw = response.read(1048577)
    feed = inspect(raw)
    rows = feed["compare"]
    if (not rows["20"]["isEol"] or rows["26"]["isEol"] or
            not all(rows[m][k] for m in ("20","26") for k in ("eoasFrom","eolFrom"))):
        raise RuntimeError("Recheck the two test cases")
    result.update(feed_generated=feed["generated_at"], feed_sha256=sha256(raw).hexdigest(),
                  row_count=feed["count"], expected={m:rows[m] for m in ("20","26")})
    return rows


def active(wid):
    if window() != wid or x("getactivewindow", optional=True) != wid:
        raise RuntimeError("Focus lost")


def press(state, point, delay=1.0):
    active(state[0])
    if not point:
        raise RuntimeError("Cannot identify control")
    x("mousemove","--window",state[0],*point,"click",1)
    sleep(delay)


def enter_text(state, value):
    active(state[0])
    if value not in ("release-window","=release-window"):
        raise RuntimeError("Unexpected input")
    x("type","--delay","55",value)
    sleep(0.8)


def load_yaml(state):
    wid,words = state
    result["stage"]="open-folder"
    location=near(words,["open","folder"])
    reload_at=near(words,["reload"])
    if not location or not reload_at or abs(location[1]-reload_at[1])>12 or not device_header(words):
        raise RuntimeError("Missing app directory controls")
    guard=ROOT/"await-folder"
    guard.touch(exist_ok=False)
    try:
        press(state,location)
        for _ in range(24):
            if (ROOT/"chosen").is_file() and (ROOT/"chosen").stat().st_size:
                break
            sleep(0.2)
        dest=checked_folder((ROOT/"chosen").read_text(),Path.home())
    finally:
        guard.unlink()
    result["stage"]="copy-yaml"
    body=Path("/test/release-window.yaml").read_bytes()
    result["yaml_sha256"]=sha256(body).hexdigest()
    if result["yaml_sha256"]!="a217c8e45535070d38f2a7ed764f26fdd2a5bfb3817fef0efa5c0a22081c0b49":
        raise RuntimeError("Unexpected app bytes")
    target=dest/"release-window.yaml"
    with target.open("xb") as f:
        f.write(body)
    if target.read_bytes()!=body:
        raise RuntimeError("Copy mismatch")
    result["stage"]="reload"
    press(state,reload_at,1.7)
    state=observe("reloaded",wid)
    # Keep the filter local to Apps on this device.
    field=next(((px,py) for v,px,py in state[1] if norm(v)=="filter" and
                10<py-reload_at[1]<85 and px<510),None)
    if field:
        press(state,field,0.25)
        enter_text(state,"release-window")
        state=observe("filtered",wid)
    point=near(state[1],["release","window"])
    if not point or point[1]<reload_at[1]:
        raise RuntimeError("Cannot identify the loaded app")
    result["stage"]="review"
    press(state,point)
    state=observe("app-detail",wid)
    title=near(state[1],["release","window"])
    if not title or title[1]<reload_at[1]:
        raise RuntimeError("No identifiable app row")
    review=near(state[1],["review","and","accept"])
    result["review"]="no matching button seen"
    if review:
        # Only the scoped app and a visible, single-host request may be accepted.
        labels=text([item for item in state[1] if item[2]>=title[1]-10])
        if (not field or review[1]<title[1]-10 or "endoflife.date" not in labels or
                len([1 for v,_,py in state[1] if norm(v)=="accept" and py>=title[1]-10])!=1 or
                re.search("run(s)? (commands|programs)|read(s)? (your )?clipboard|vault access|install anyway|all apps access|sign in|terms of",labels)):
            raise RuntimeError("Requires manual permission review")
        press(state,review)
        reviewed=observe("reviewed",wid)
        if near(reviewed[1],["review","and","accept"]) or "confirm" in text(reviewed[1]):
            raise RuntimeError("Additional review required")
        result["review"]="review and accept clicked"
    elif re.search(r"needs approval|not approved|permission required|review required",text(state[1])):
        raise RuntimeError("Cannot identify permission review")
    result["stage"]="launcher"
    key("Escape")
    sleep(1)
    if not window() or settings_screen(text(observe("return")[1]))=="settings":
        x("key","ctrl+alt+space")
        sleep(1.3)
    state=observe("search")
    w,_=visible_size(state[0])
    if not launcher_ready(state[1],w) or settings_screen(text(state[1]))=="settings":
        raise RuntimeError("No clean launcher")
    key("ctrl+a")
    enter_text(state,"=release-window")
    key("Return")
    result["stage"]="dashboard"
    for _ in range(4):
        sleep(1.6)
        state=observe("dashboard")
        if near(state[1],["compare"]) and near(state[1],["verify"]):
            return state
    raise RuntimeError("No dashboard")


def demonstrate(state,rows,started):
    wid=state[0]
    width,height=visible_size(wid)
    filename=ROOT/"test.mp4"
    result["stage"]="capture"
    active(wid)
    recorder=sp.Popen(["ffmpeg","-v","error","-nostdin","-f","x11grab","-framerate","20",
                       "-window_id",wid,"-video_size",f"{width}x{height}","-i",os.environ["DISPLAY"],
                       "-an","-c:v","libx264","-preset","veryfast","-crf","20",
                       "-pix_fmt",pixel_format(width,height),"-movflags","+faststart",str(filename)])
    try:
        sleep(2)
        for major,view in (("20","support"),("26","support"),("26","compare"),("26","verify")):
            result["stage"]=view+"-"+major
            if view=="support":
                # Node 20 can be just below the fold. Scroll only the list.
                point=row_point(state[1],width,major,rows[major]["eolFrom"])
                if not point:
                    active(wid)
                    x("mousemove","--window",wid,width//6,height//2,"click","--repeat",2,
                      "5" if major=="20" else "4")
                    sleep(0.7)
                    state=observe("dashboard",wid)
                    point=row_point(state[1],width,major,rows[major]["eolFrom"])
            else:
                point=near([t for t in state[1] if t[1]>width*0.32 and t[2]<height*0.55],[view])
            press(state,point,1.45)
            active(wid)
            if visible_size(wid)!=(width,height) or recorder.poll() is not None:
                raise RuntimeError("Capture interrupted")
            state=observe(view,wid)
            if not check_visible(state[1],width,major,rows,view):
                raise RuntimeError("Expected fields not visible")
            result["confirmed"].append(view+"-"+major)
            if view=="support" and major=="26":
                result["two_rows_seconds"]=round(monotonic()-started,2)
                if result["two_rows_seconds"]>=120:
                    raise RuntimeError("Reproduction over two minutes")
            sleep(2.1)
        active(wid)
    finally:
        if recorder.poll() is None:
            recorder.send_signal(signal.SIGINT)
        recorder.wait(timeout=10)
    result["stage"]="probe"
    if recorder.returncode not in (0,255):
        raise RuntimeError("Recording failed")
    probe=json.loads(sp.check_output(["ffprobe","-v","error","-show_entries",
                      "stream=codec_type,codec_name,pix_fmt,width,height,duration:format=format_name,duration",
                      "-of","json",str(filename)],timeout=6))
    result["ffprobe"]=validate_probe(probe,width,height)
    result["capture_size"]=[width,height]
    result["stage"]="await-human-review"
    publish(filename,"interaction.mp4",64*1024*1024)


def publish(source,name,limit):
    if not 0<source.stat().st_size<=limit:
        raise RuntimeError("Evidence size")
    with (OUT/name).open("xb") as stream:
        with source.open("rb") as f:
            shutil.copyfileobj(f,stream)
        os.fchmod(stream.fileno(),0o640)


if __name__=="__main__":
    result={"stage":"feed","confirmed":[],"version":"1.0.5","platform":"Linux",
            "automated":True,"manual_review_required":True,"passed":False}
    app=wm=None
    try:
        rows=live_rows()
        result["stage"]="private-session"
        empty_session_keyring()
        wm=sp.Popen(["openbox","--config-file",str(ROOT/"wm.xml")],stdout=sp.DEVNULL,stderr=sp.DEVNULL)
        sleep(1)
        result["stage"]="startup-settings"
        started=monotonic()
        app=sp.Popen(["/usr/bin/bolt"],stdout=sp.DEVNULL,stderr=sp.DEVNULL,start_new_session=True)
        state=load_yaml(install())
        demonstrate(state,rows,started)
        result["passed"]=True
    except Exception as err:
        result["error_type"]=type(err).__name__
        print("STOP",result["stage"],result["error_type"])
        if (ROOT/"last.png").is_file() and str(err)!="Identity prompt":
            publish(ROOT/"last.png","last.png",5*1024*1024)
        raise SystemExit(1)
    finally:
        for child in (app,wm):
            if child and child.poll() is None:
                child.terminate()
        (ROOT/"result.json").write_text(json.dumps(result,indent=2))
        publish(ROOT/"result.json","result.json",8192)
