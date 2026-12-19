"""Text and geometry checks shared by the GUI and offline tests."""
import re


def norm(value):
    return re.sub(r'[^a-z0-9]', '', value.lower())


def near(words, tokens, gap=120):
    # Require a complete label on the same baseline, in order.
    for name, x, y in words:
        if norm(name) != tokens[0]:
            continue
        last=x
        for token in tokens[1:]:
            matches=[px for v,px,py in words if norm(v)==token and 0<px-last<gap and abs(py-y)<=9]
            if not matches:
                break
            last=min(matches)
        else:
            return x,y
    return None


def directory_controls(words,header):
    # The instructions above the toolbar also contain the word Reload.
    # Require a unique pair of adjacent controls below Apps on this device.
    if not header:
        return None
    hx,hy=header
    candidates=[]
    for name,x,y in words:
        if norm(name)!='open' or not (hy+100<y<hy+350 and abs(hx-x)<100):
            continue
        same=[(norm(v),px,py) for v,px,py in words if abs(py-y)<=9]
        second=[px for v,px,_ in same if v=='folder' and 10<px-x<72]
        reloads=[(px,py) for v,px,py in same if v=='reload' and 78<px-x<158]
        if len(second)==1 and len(reloads)==1:
            candidates.append(((x,y),reloads[0]))
    return candidates[0] if len(candidates)==1 else None


def row_point(words, width, major, end):
    items=[(v,x,y) for v,x,y in words if x<width*0.40]
    dates=[(x,y) for v,x,y in items if norm(v)==norm(end)]
    labels=[(x,y) for v,x,y in items if norm(v) in (major,major+'lts')]
    for a,b in labels:
        if any(abs(y-b)<=33 and abs(x-a)<230 for x,y in dates):
            return a,b
    return dates[0] if len(dates)==1 else None


def check_visible(words,width,major,source,view):
    # The list on the left is never enough evidence of the selection.
    right=[(norm(v),x,y) for v,x,y in words if x>width*0.36]
    values={v for v,_,_ in right}
    if view=='compare':
        # Only the heading of the comparison pane identifies the active row.
        # Exclude the tab strip and the repeated dates in the table below it.
        selected=near(right,['compare','with','node',major])
        if not selected:
            return False
        sx,sy=selected
        if not any(v==norm(source[major]['eolFrom']) and x>sx+80 and abs(y-sy)<=10
                   for v,x,y in right):
            return False
        columns=near([p for p in right if p[2]>sy+12],['line','eol','active','end','security','end'],gap=260)
        if not columns:
            return False
        security=near([p for p in right if abs(p[2]-columns[1])<=9],['security','end'])
        if not security:
            return False
        return all(any(v==norm(source[n]['eolFrom']) and y>columns[1]+8 and
                       abs(x-security[0])<90 for v,x,y in right) for n in ('20','26'))
    if not near(right,['node',major]) and 'node'+major not in values:
        return False
    if norm(source[major]['eolFrom']) not in values or norm(source[major]['eoasFrom']) not in values:
        return False
    if view=='verify':
        return 'official' in values and 'schedule' in values and 'feed' in values
    if view!='support':
        return False
    expected=str(source[major]['isEol']).lower()
    return 'security' in values and 'active' in values and any(
        v=='eol' and any(w==expected and a>x and abs(b-y)<14 for w,a,b in right)
        for v,x,y in right)


def pixel_format(width,height):
    return 'yuv420p' if width%2==0 and height%2==0 else 'yuv444p'


def validate_probe(probe,width,height):
    streams=probe['streams']
    if len(streams)!=1:
        raise ValueError('Expected one video stream')
    track=streams[0]
    duration=float(probe['format']['duration'])
    if (track['codec_type']!='video' or track['codec_name']!='h264'
            or track['pix_fmt']!=pixel_format(width,height)
            or (track['width'],track['height'])!=(width,height)
            or 'mp4' not in probe['format']['format_name'].split(',')
            or not 15<=duration<=60 or not 15<=float(track['duration'])<=60):
        raise ValueError('Unexpected video properties')
    return probe
