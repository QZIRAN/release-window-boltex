"""Read one public JSON response on stdin. Never fetch, start Boltex, or write files."""
from datetime import date, datetime
import json
import sys

def require(ok, msg):
    if not ok:
        raise ValueError(msg)

def inspect(raw):
    require(0 < len(raw) <= 1048576, "empty or oversized response")
    data = json.loads(raw)
    require(data["result"]["name"] == "nodejs", "unexpected product")
    stamp = datetime.fromisoformat(data["generated_at"].replace("Z","+00:00"))
    require(stamp.tzinfo is not None, "missing timezone")
    rows = data["result"]["releases"]
    require(isinstance(rows,list) and 0<len(rows)<=500,"unexpected rows")
    seen = set()
    wanted = {}
    for row in rows:
        name = row["name"]
        require(isinstance(name,str) and name.isascii() and name.isdecimal() and name not in seen,"bad major")
        seen.add(name)
        require(isinstance(row["label"],str) and row["label"].split()[0]==name,"bad label")
        for key in ("isEol","isEoas"):
            require(type(row[key]) is bool,"missing status")
        for key in ("eoasFrom","eolFrom"):
            v=row[key]
            if v is not None:
                require(date.fromisoformat(v).isoformat()==v,"bad date")
        if name in ("1","2","3","20","24","26"):
            wanted[name]={key:row[key] for key in ("isEol","isEoas","eolFrom","eoasFrom")}
    require({"20","24","26"}<=set(wanted),"review the test cases before using the GUI")
    return {"scope":"response shape only","generated_at":stamp.isoformat(),"count":len(rows),"compare":wanted}

if __name__ == "__main__":
    try:
        print(json.dumps(inspect(sys.stdin.buffer.read(1048577)),sort_keys=True))
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, RecursionError):
        sys.exit("STOP: unexpected or incomplete public Node release response")
