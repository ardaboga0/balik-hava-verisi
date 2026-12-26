#!/usr/bin/env python3
"""Yeni hava dosyasını yayından önce denetler. Bozuksa durur, telefonlar son sağlam dosyayı kullanmaya devam eder."""
import json, pathlib, sys, time

yeni = json.loads(pathlib.Path(sys.argv[1]).read_text())
bas, yerler = yeni[0], {o["id"]: o for o in yeni[1:]}
liste = [y["id"] for y in json.loads((pathlib.Path(__file__).parent / "yerler.json").read_text())]
def dur(m): raise SystemExit("DURDU: " + m)

if sorted(liste) != sorted(yerler): dur("yer listesi uymuyor")
if time.time() - bas["kosu"] > 30 * 3600: dur("hava hesabı 30 saatten eski")
for k, o in yerler.items():
    for a, (alt, ust) in {"w": (0, 200), "g": (0, 300), "p": (93000, 107000), "t": (-40, 55), "r": (0, 3000), "h": (0, 200)}.items():
        if a == "h" and a not in o: continue
        if len(o[a]) != 88 or any(x is None or not alt <= x <= ust for x in o[a]): dur(f"{k} {a}: {o[a]}")
    if any(g < w for w, g in zip(o["w"], o["g"])): dur(f"{k}: hamle rüzgârdan küçük")
if len({tuple(o["w"]) for o in yerler.values()}) < len(yerler) // 2: dur("yerlerin çoğu aynı rüzgârı gösteriyor")
eski = pathlib.Path(sys.argv[2]) if len(sys.argv) > 2 else None
if eski and eski.exists() and json.loads(eski.read_text())[0]["kosu"] > bas["kosu"]: dur("yeni dosya eskisinden geride")
print("tamam:", len(yerler), "yer")
