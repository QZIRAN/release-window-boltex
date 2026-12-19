"""First-run recognition for one disposable, empty 1440 x 960 X11 display.
Only the approved launcher labels and close controls or the explicit recovery
message and Reload control can match. No account page image is collected.
"""
from hashlib import sha256

AREAS = {'intro': [(176, 159, 200, 51), (695, 156, 29, 30)],
         'hint': [(552, 552, 228, 27), (845, 610, 17, 16)],
         'home': [(59, 110, 104, 28), (172, 107, 227, 35)],
         'recovery': [(590, 349, 267, 26), (655, 457, 130, 30)]}
KNOWN = {
    'intro': {
        '42f99bb1fad6d060f9e709602c96ac7292cd9c8cb1c411a7bad812993fa24563',
        '47c25159d53df70cf574f9eb136302e37dae1ffc02c075c0e8a07ec06ade762c',
    },
    'hint': {
        '554d4c16c3e566b5fd7d44a8bd2240e634e81761cbc3d9f39d03c5593b76d1a5',
        '3702812cbcfe3559fea1482eb5f815611b4e739b23a20efadb0a5d3d123c6b87',
    },
    'home': {
        'b73db055b95da06b65bff7a3998ed1ed5a4531b4f7de2325ea36dd3f3b6fedd7',
        'cc290ed058c00e490206440cbf57e947cb96c974de6b7267e4788d9b44d9e2df',
    },
    'recovery': {
        'd0329722ee9275cd0e26fd0b8a0f3bb808369efe9094fe25a9d1915d44962a61',
    },
}


HINT_PARTS = {
    '34f8903c490e60b465195dd62eca41978ede61c89ef6e654b2367f6d15d79b8a',
    '82d2a761c392e14b3145ba6c3d4eeb2ea6a19a09f6a59cc66eaa39be4fcb6034',
    'c9885041a136469ace8a3e05b7f05debd6640a7b3844dd3caf8a214cd7014ee1',
}


POINTS = {"intro": (709,170), "hint": (853,617), "recovery": (718,472)}


def classify(size, pixels):
    if size == (1440,816):
        # Only probe two single, blank margin pixels. The ordinary full-size
        # welcome and unknown backgrounds receive no further read or input.
        dark = bytes((11,16,32))
        if any(pixels(x,400,1,1)!=dark for x in (20,1400)):
            return "full-unknown"
        kinds=("recovery",)
    elif size == (892,720):
        kinds=("intro","hint","home")
    else:
        return "other-size"
    for kind in kinds:
        parts=[pixels(*area) for area in AREAS[kind]]
        if sha256(b"".join(parts)).hexdigest() in KNOWN[kind]:
            return kind
        # The search box remains visible under the page-capture hint.
        # An unmatched close button or label must not fall through to home.
        if kind=="hint" and any(sha256(p).hexdigest() in HINT_PARTS for p in parts):
            return "compact-unknown"
    return "compact-unknown" if size==(892,720) else "full-unknown"


def probe(wid,size):
    # Use the current app's XID only. No screenshot file, screen capture,
    # OCR, browser or account control is needed before the launcher is known.
    import gi
    gi.require_version("Gtk","3.0")
    gi.require_version("Gdk","3.0")
    gi.require_version("GdkX11","3.0")
    from gi.repository import Gdk,GdkX11,Gtk
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)
    display=Gdk.Display.get_default()
    if display is None:
        raise RuntimeError("GDK display unavailable")
    native=GdkX11.X11Window.foreign_new_for_display(display,int(wid))
    if native is None:
        return "transition"
    def pixels(x,y,w,h):
        pix=Gdk.pixbuf_get_from_window(native,x,y,w,h)
        if pix is None or (pix.get_width(),pix.get_height())!=(w,h):
            raise RuntimeError("Window changed during label check")
        buf=pix.get_pixels()
        pitch=pix.get_rowstride()
        channels=pix.get_n_channels()
        if channels not in (3,4):
            raise RuntimeError("Unsupported pixel format")
        return b"".join(buf[i:i+3] for row in range(h)
                        for i in range(row*pitch,row*pitch+w*channels,channels))
    return classify(size,pixels)


def sample(windows,focus,reader):
    # Never activate a hidden or background window. A local launcher must
    # already be the sole visible foreground member of the app process group.
    if not windows:
        return None,"no-window"
    if len(windows)!=1:
        return None,"multiple-windows"
    _,wid,w,h=windows[0]
    if wid!=focus:
        return None,"not-focused"
    if (w,h) not in ((892,720),(1440,816)):
        return wid,"other-size"
    return wid,reader(wid,(w,h))


def await_home(read_state,press,now,wait,trace,budget=30):
    start=now()
    previous=None
    used=set()
    events=trace["events"]=[]
    trace["samples"]=0
    while now()-start<budget:
        current=read_state()
        wid,kind=current
        trace["samples"]+=1
        trace["last"]=kind
        if current!=previous:
            if len(events)<18:
                events.append([round(now()-start,2),kind])
            previous=current
        elif wid and (kind in POINTS or kind=="home") and kind not in used:
            # Require a stable pair separated in time, then recheck the active
            # window and both labels immediately before any input.
            if read_state()!=current:
                previous=None
                wait(0.35)
                continue
            if kind=="home":
                trace["seconds"]=round(now()-start,2)
                return wid
            if kind=="recovery" and used:
                raise RuntimeError("Recovery after a local action")
            if kind=="intro" and "hint" in used:
                raise RuntimeError("Unexpected onboarding sequence")
            used.add(kind)
            trace.setdefault("actions",[]).append(kind)
            press(wid,POINTS[kind])
            previous=None
        wait(0.35)
    raise RuntimeError("No stable local home in the bounded startup period")
