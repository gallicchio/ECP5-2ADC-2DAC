#!/usr/bin/env python3
"""Download the datasheet JLCPCB holds for an LCSC part code into ../datasheets/.

    python3 jlc_datasheet.py C187932 [C54408 ...]

LCSC's own datasheet URLs refuse scripted fetches; JLCPCB's file endpoint,
keyed by the dataManualFileAccessId the parts search returns, does not.  A part
with no such id is fetched from LCSC's file host instead, through its redirect.
"""
import os, sys, re, urllib.request, jlc_api

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "datasheets")
UA = jlc_api.UA

def get(url, referer="https://jlcpcb.com/"):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*", "Referer": referer})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def fetch(code):
    part, ts = jlc_api.by_code(code)
    if part is None:
        print("%s: not found" % code); return None
    aid = part.get("dataManualFileAccessId")
    mpn = re.sub(r"[^A-Za-z0-9._-]+", "_", part.get("componentModelEn") or code)
    name = "%s_%s.pdf" % (mpn, code)
    path = os.path.join(OUT, name)
    if os.path.exists(path) and os.path.getsize(path) > 10000:
        print("%s: already have %s" % (code, name)); return path
    urls = []
    if aid:
        urls.append("https://jlcpcb.com/api/file/downloadByFileSystemAccessId/%s" % aid)
    if part.get("dataManualUrl"):
        urls.append(part["dataManualUrl"])
    for u in urls:
        try:
            data = get(u)
            # LCSC's own link answers a web page.  The same file name on its file host answers one line of script
            # that sends the browser to the PDF: follow it (found for C91145, the microSD socket, 2026-12-23).
            m = re.search(r"/lcsc_datasheet_([^/]+\.pdf)$", u)
            if data[:4] != b"%PDF" and m:
                hop = get("https://wmsc.lcsc.com/wmsc/upload/file/pdf/v2/lcsc/" + m.group(1), "https://www.lcsc.com/")
                m2 = re.search(rb"location\.href='([^']+\.pdf[^']*)'", hop)
                if m2:
                    u = m2.group(1).decode()
                    data = get(u, "https://www.lcsc.com/")
            if data[:4] == b"%PDF":
                os.makedirs(OUT, exist_ok=True)
                open(path, "wb").write(data)
                print("%s: %s (%d kB) from %s" % (code, name, len(data)//1024, u[:60]))
                return path
            print("%s: not a PDF from %s (%d bytes)" % (code, u[:60], len(data)))
        except Exception as e:
            print("%s: %s -> %s" % (code, u[:60], e))
    return None

if __name__ == "__main__":
    for c in sys.argv[1:]:
        fetch(c)
