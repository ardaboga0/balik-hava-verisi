#!/usr/bin/env python3
"""Tüm yerlerin tahminini tek bir küçük dosyaya (veri.json) yazar.

Kaynak: ECMWF IFS (9 km) ve dalga modeli, Open-Meteo'nun AWS açık veri deposundan. CC BY 4.0.
Deniz suyu sıcaklığı: Copernicus Marine (Météo-France), aynı depodan.
Güvenlik için rüzgâr, hamle ve dalgada en yakın üç noktanın EN YÜKSEĞİ alınır.
Kullanım: python3 cek.py [çıktı.json]      Gerekenler: pip install omfiles s3fs numpy
"""
import json, math, sys, time, pathlib
from concurrent.futures import ThreadPoolExecutor
import fsspec, numpy as np, omfiles

KOK = "openmeteo/data/"
N, GUN = 1280, 11            # O1280 ızgarası, dünden başlayarak gün sayısı
fs = fsspec.filesystem("s3", anon=True)
burasi = pathlib.Path(__file__).parent
DY = 180 / (2 * N + 0.5)

def nx(y): return 20 + 4 * y if y < N else 20 + 4 * (2 * N - 1 - y)
BAS = np.concatenate([[0], np.cumsum([nx(y) for y in range(2 * N)])])

def adaylar(lat, lon, yari=0.45):
    """Yakındaki ızgara noktaları: (uzaklık km, sıra)"""
    orta = round(N - 1 - (lat - DY / 2) / DY)
    out = []
    for y in range(orta - 7, orta + 8):
        la = 90 - (y + 0.75) * DY
        dx = 360 / nx(y)
        for x in range(int((lon - yari) / dx), int((lon + yari) / dx) + 2):
            lo = x * dx
            km = math.hypot((la - lat) * 111.2, (lo - lon) * 111.2 * math.cos(math.radians(lat)))
            out.append((km, int(BAS[y]) + x))
    return sorted(out)

def ac(yol): return omfiles.OmFileReader.from_fsspec(fs, KOK + yol)

def main():
    meta = json.loads(fs.cat(KOK + "ecmwf_ifs/static/meta.json"))
    kosu = meta["last_run_initialisation_time"]
    simdi = int(time.time())
    yerel_gece = ((simdi + 10800) // 86400) * 24 - 3      # bugün 00:00 (TSİ), saat cinsinden UTC
    bas = yerel_gece - 24                                  # dün 00:00: 24 saatlik değişim için
    son = bas + GUN * 24

    def seri(degisken):
        c0, c1 = bas // 504, (son - 1) // 504
        okur = [ac(f"{degisken}/chunk_{c}.om") for c in range(c0, c1 + 1)]
        def al(i):
            d = np.concatenate([r[0, i, :] for r in okur])
            return d[bas - c0 * 504: son - c0 * 504]
        return al

    ad = {"u": "wind_u_component_10m", "v": "wind_v_component_10m", "g": "wind_gusts_10m",
          "p": "pressure_msl", "t": "temperature_2m", "r": "precipitation", "c": "cloud_cover", "k": "cape"}
    S = {k: seri("ecmwf_ifs/" + v) for k, v in ad.items()}
    dalga = seri("ecmwf_wam/wave_height")
    yuk = ac("ecmwf_ifs/static/HSURF.om")
    # su sıcaklığı: 1/12 derece düz ızgara, 6 saatlik
    sm = json.loads(fs.cat(KOK + "meteofrance_sea_surface_temperature/static/meta.json"))
    sadim, sboy = sm["temporal_resolution_seconds"] // 3600, sm["chunk_time_length"]
    t0 = (bas + 24 + 12) // sadim
    sst = ac(f"meteofrance_sea_surface_temperature/sea_surface_temperature/chunk_{t0 // sboy}.om")

    def su(lat, lon):
        y0, x0 = round((lat + 79.958336) * 12), round((lon + 179.95833) * 12)
        b = sst[y0 - 4:y0 + 5, x0 - 4:x0 + 5, t0 % sboy]
        if b.ndim == 3: b = b[:, :, 0]
        yy, xx = np.mgrid[-4:5, -4:5]
        m = np.where(np.isnan(b), 1e9, np.hypot(yy, xx * .76))
        return None if m.min() > 1e8 else round(float(b.flat[m.argmin()]), 1)

    def uc(x, f):  # 3 saatlik kutular
        return f(x[: len(x) // 3 * 3].reshape(-1, 3), axis=1)
    def tam(x, k=1): return [None if np.isnan(a) else int(round(float(a) * k)) for a in x]

    def yer(q):
        lat, lon = q["k"]; ada = adaylar(lat, lon); deniz = q["b"] != "tatli"
        if deniz:
            nok, dal = [], []
            for km, i in ada:
                if len(nok) < 3 and float(yuk[0, i]) <= -900: nok.append((km, i))
                if len(dal) < 3:
                    d = dalga(i)
                    if not np.isnan(d).all(): dal.append((km, d))
                if len(nok) == 3 and len(dal) == 3: break
        else:
            nok, dal = ada[:3], []
        idx = [i for _, i in nok]
        w = np.max([np.hypot(S["u"](i), S["v"](i)) for i in idx], 0) * 3.6
        g = np.max([S["g"](i) for i in idx], 0) * 3.6
        u, v = S["u"](idx[0]), S["v"](idx[0])
        yon = (np.degrees(np.arctan2(-uc(u, np.mean), -uc(v, np.mean))) + 360) % 360
        o = {"w": tam(uc(w, np.max)), "g": tam(uc(np.maximum(g, w), np.max)), "d": tam(yon / 10),
             "p": tam(uc(S["p"](idx[0]), np.mean)), "t": tam(uc(S["t"](ada[0][1]), np.mean)),
             "r": tam(uc(S["r"](idx[0]), np.sum), 10), "c": tam(uc(S["c"](idx[0]), np.mean) / 10),
             "k": tam(uc(np.max([S["k"](i) for i in idx], 0), np.max) / 100)}
        if deniz:
            if not q.get("dalgaYok"): o["h"] = tam(uc(np.nanmax([d for _, d in dal], 0), np.max), 10)
            o["su"] = su(lat, lon)
        o["km"] = [round(nok[0][0]), round(dal[0][0]) if dal else None]
        return q["id"], o

    yerler = json.loads((burasi / "yerler.json").read_text())
    with ThreadPoolExecutor(12) as h: sonuc = dict(h.map(yer, yerler))
    for k, o in sonuc.items():                             # eksik veri sessizce geçmesin
        for a in "wgdptr" + ("h" if "h" in o else ""):
            if None in o[a]: raise SystemExit(f"eksik veri: {k} {a}")
    cikti = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else burasi.parent / "veri.json")
    bas_ = {"uretim": simdi, "kosu": kosu, "bas": bas * 3600, "adim": 3,
            "kaynak": "ECMWF, Open-Meteo.com, E.U. Copernicus Marine Service. CC BY 4.0, üç saatlik özete çevrildi."}
    cikti.write_text("[" + json.dumps(bas_, ensure_ascii=False) + ",\n" + ",\n".join(
        json.dumps({"id": k, **v}, separators=(",", ":")) for k, v in sonuc.items()) + "]\n")
    print(cikti, cikti.stat().st_size, "bayt", len(sonuc), "yer")

if __name__ == "__main__": main()
