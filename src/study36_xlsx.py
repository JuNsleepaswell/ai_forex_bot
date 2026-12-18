import sys, zipfile, re, xml.etree.ElementTree as ET
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main", "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
def col(ref):
    s = re.match(r"[A-Z]+", ref).group(0); n = 0
    for ch in s: n = n * 26 + ord(ch) - 64
    return n - 1
def read(path):
    z = zipfile.ZipFile(path)
    ss = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS):
            ss.append("".join(t.text or "" for t in si.iter("{%s}t" % NS["m"])))
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    out = {}
    for sh in wb.find("m:sheets", NS):
        tgt = rels[sh.get("{%s}id" % NS["r"])]
        root = ET.fromstring(z.read("xl/" + tgt.lstrip("/").replace("xl/", "")))
        rows = []
        for r in root.iter("{%s}row" % NS["m"]):
            row = {}
            for c in r.findall("m:c", NS):
                v = c.find("m:v", NS); t = c.get("t")
                if t == "inlineStr":
                    val = "".join(x.text or "" for x in c.iter("{%s}t" % NS["m"]))
                elif v is None: continue
                elif t == "s": val = ss[int(v.text)]
                else: val = v.text
                row[col(c.get("r"))] = val
            rows.append(row)
        out[sh.get("name")] = rows
    return out
if __name__ == "__main__":
    d = sys.argv[1]
    for f in ("mps.xlsx", "usmpd.xlsx"):
        o = read(d + "/" + f)
        print("=====", f, list(o))
        for name, rows in o.items():
            print("--", name, "rows", len(rows))
            for r in rows[:5]:
                print("  ", [str(r.get(i, ""))[:45] for i in range(min(14, 1 + max(r) if r else 0))])
