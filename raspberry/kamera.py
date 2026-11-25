#!/usr/bin/env python3
"""
kamera.py - halaman sederhana untuk mengatur dan mengambil foto rak.

Jalankan di Raspberry Pi:

    python3 kamera.py

Lalu buka dari laptop atau ponsel di jaringan yang sama:

    http://ta112.local:8000

Foto tersimpan di ~/pakcoy/foto_rak/
Kalau ~/pakcoy/kirim.json ada, tiap foto juga dikirim ke VPS (lihat bagian "Kirim ke VPS").
Hanya butuh OpenCV, tidak perlu memasang apa pun lagi.
"""

import os
import re
import json
import urllib.request
import urllib.error
import time
import threading
import collections
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import cv2

PORT = 8000
PERANGKAT = 0
FOLDER = os.path.expanduser("~/pakcoy/foto_rak")

# Dicoba dari yang tertinggi; yang pertama berhasil dipakai.
KANDIDAT = [
    (3840, 2160), (2592, 1944), (2560, 1440), (2048, 1536),
    (1920, 1080), (1600, 1200), (1280, 1024), (1280, 960),
    (1280, 720), (1024, 768), (800, 600), (640, 480),
]

os.makedirs(FOLDER, exist_ok=True)


class Kamera:
    """Membuka webcam dan terus mencoba lagi kalau gagal atau terputus."""

    def __init__(self):
        self.cap = None
        self.bingkai = None
        self.kunci = threading.Lock()
        self.lebar = self.tinggi = 0
        self.siap = False
        self.pesan = "belum dibuka"
        threading.Thread(target=self._jaga, daemon=True).start()

    def _coba(self, w, h):
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        for _ in range(3):
            ok, b = self.cap.read()
            if ok and b is not None:
                return b.shape[1], b.shape[0]
        return 0, 0

    def _cari_tertinggi(self):
        try:
            self.cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        except Exception:
            pass
        print("Mencari resolusi tertinggi yang didukung webcam...", flush=True)
        terbaik = (0, 0)
        for w, h in KANDIDAT:
            aw, ah = self._coba(w, h)
            if aw * ah > terbaik[0] * terbaik[1]:
                terbaik = (aw, ah)
            print("   minta %dx%d  ->  dapat %dx%d" % (w, h, aw, ah), flush=True)
            if aw == w and ah == h:
                break
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, terbaik[0])
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, terbaik[1])
        return terbaik

    def _buka(self):
        cap = cv2.VideoCapture(PERANGKAT)
        if not cap.isOpened():
            cap.release()
            return False
        self.cap = cap
        w, h = self._cari_tertinggi()
        if w == 0:
            cap.release()
            self.cap = None
            return False
        self.lebar, self.tinggi = w, h
        self.siap = True
        self.pesan = "siap"
        print("Resolusi terpakai: %d x %d" % (w, h), flush=True)
        return True

    def _tutup(self, alasan):
        self.siap = False
        self.lebar = self.tinggi = 0
        self.pesan = alasan
        with self.kunci:
            self.bingkai = None
        try:
            self.cap.release()
        except Exception:
            pass
        self.cap = None

    def _jaga(self):
        gagal_buka = 0
        while True:
            if not self.siap:
                if self._buka():
                    gagal_buka = 0
                else:
                    gagal_buka += 1
                    self.pesan = "webcam tidak bisa dibuka (dicoba lagi tiap 5 detik)"
                    if gagal_buka == 1 or gagal_buka % 12 == 0:
                        print("Webcam /dev/video%d belum bisa dibuka. Sedang dipakai program lain, atau tidak tercolok? "
                              "Dicoba lagi tiap 5 detik." % PERANGKAT, flush=True)
                    time.sleep(5)
                    continue
            gagal = 0
            while self.siap:
                ok, b = self.cap.read()
                if ok and b is not None:
                    gagal = 0
                    with self.kunci:
                        self.bingkai = b
                else:
                    gagal += 1
                    time.sleep(0.2)
                    if gagal >= 50:
                        print("Gambar dari webcam terputus. Mencoba membuka ulang...", flush=True)
                        self._tutup("gambar terputus, membuka ulang")

    def ambil(self):
        with self.kunci:
            return None if self.bingkai is None else self.bingkai.copy()


kamera = Kamera()

# ============================================================
# Jadwal otomatis
# ============================================================
BERKAS_JADWAL = os.path.expanduser("~/pakcoy/jadwal.json")
BERKAS_LOG = os.path.expanduser("~/pakcoy/log_jadwal.txt")
JADWAL_AWAL = {"aktif": True, "jam": ["07:00", "10:00", "13:00", "16:00"], "sesi": "auto"}
kunci_jadwal = threading.Lock()
riwayat_otomatis = collections.deque(maxlen=30)


def baca_jadwal():
    with kunci_jadwal:
        try:
            with open(BERKAS_JADWAL) as f:
                j = json.load(f)
            return {"aktif": bool(j.get("aktif", True)),
                    "jam": [x for x in j.get("jam", []) if jam_sah(x)],
                    "sesi": j.get("sesi", "auto") or "auto"}
        except Exception:
            return dict(JADWAL_AWAL)


def tulis_jadwal(j):
    with kunci_jadwal:
        with open(BERKAS_JADWAL, "w") as f:
            json.dump(j, f, indent=1)


def jam_sah(x):
    try:
        h, m = str(x).split(":")
        return len(h) == 2 and len(m) == 2 and 0 <= int(h) <= 23 and 0 <= int(m) <= 59
    except Exception:
        return False


def berikutnya(j):
    if not j["aktif"] or not j["jam"]:
        return None
    sekarang = datetime.now()
    calon = []
    for hari in (0, 1):
        for x in j["jam"]:
            h, m = map(int, x.split(":"))
            t = sekarang.replace(hour=h, minute=m, second=0, microsecond=0)
            t = t.fromtimestamp(t.timestamp() + hari * 86400)
            if t > sekarang:
                calon.append(t)
    return min(calon).strftime("%Y-%m-%d %H:%M") if calon else None


def simpan_foto(sesi):
    b = kamera.ambil()
    if b is None:
        return None, "kamera belum siap"
    nama = "rak_%s_%s.jpg" % (sesi, datetime.now().strftime("%Y-%m-%d_%H%M%S"))
    # ditulis ke nama sementara dulu, supaya pengirim tidak mengirim berkas setengah jadi
    sementara = os.path.join(FOLDER, "." + nama + ".tmp.jpg")
    if not cv2.imwrite(sementara, b, [int(cv2.IMWRITE_JPEG_QUALITY), 95]):
        return None, "gagal menyimpan berkas"
    os.replace(sementara, os.path.join(FOLDER, nama))
    bangunkan_pengirim.set()
    return (nama, b.shape[1], b.shape[0]), None


# ============================================================
# Kirim ke VPS
# ============================================================
# ~/pakcoy/kirim.json berisi:
#   {"url": "https://ai.hidroiot.sbs/api/rak/upload", "token": "<token dari VPS>"}
# Foto yang sudah terkirim dicatat di ~/pakcoy/terkirim.txt.
# Kalau internet putus, foto menunggu dan dikirim begitu tersambung lagi.
BERKAS_KIRIM = os.path.expanduser("~/pakcoy/kirim.json")
BERKAS_TERKIRIM = os.path.expanduser("~/pakcoy/terkirim.txt")
POLA_FOTO = re.compile(r"^rak_[A-Za-z0-9-]+_\d{4}-\d{2}-\d{2}_\d{6}\.jpg$")
bangunkan_pengirim = threading.Event()
kunci_terkirim = threading.Lock()
terkirim = set()
status_kirim = {"diatur": False, "antre": 0, "terakhir_ok": None, "hasil_terakhir": "",
                "galat": "", "waktu_galat": None}


def baca_kirim():
    try:
        with open(BERKAS_KIRIM) as f:
            c = json.load(f)
        if c.get("url") and c.get("token"):
            return c
    except Exception:
        pass
    return None


def muat_terkirim():
    try:
        with open(BERKAS_TERKIRIM) as f:
            for b in f:
                nama = b.split("\t")[0].strip()
                if nama:
                    terkirim.add(nama)
    except Exception:
        pass


def tandai_terkirim(nama, ket):
    with kunci_terkirim:
        terkirim.add(nama)
        with open(BERKAS_TERKIRIM, "a") as f:
            f.write("%s\t%s\t%s\n" % (nama, datetime.now().strftime("%Y-%m-%d %H:%M:%S"), ket))


def kirim_satu(nama, c):
    with open(os.path.join(FOLDER, nama), "rb") as f:
        isi = f.read()
    minta = urllib.request.Request(c["url"], data=isi, method="POST", headers={
        "X-Token": c["token"], "X-Nama": nama, "Content-Type": "image/jpeg"})
    try:
        with urllib.request.urlopen(minta, timeout=120) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}


def antrean():
    sekarang = time.time()
    calon = []
    for f in os.listdir(FOLDER):
        if f in terkirim or not POLA_FOTO.match(f):
            continue
        t = os.path.getmtime(os.path.join(FOLDER, f))
        if sekarang - t > 3:
            calon.append((t, f))
    calon.sort(reverse=True)          # yang terbaru dulu, supaya dasbor cepat terbarui
    return [f for _, f in calon]


def pengirim():
    while True:
        bangunkan_pengirim.wait(30)
        bangunkan_pengirim.clear()
        time.sleep(4)
        c = baca_kirim()
        status_kirim["diatur"] = bool(c)
        if not c:
            continue
        try:
            kirim_hapus_vps(c)
        except Exception as e:
            status_kirim.update(galat="gagal mengabari VPS soal foto yang dihapus (%s)" % e.__class__.__name__,
                                waktu_galat=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        try:
            daftar = antrean()
            status_kirim["antre"] = len(daftar)
            for nama in daftar[:5]:
                try:
                    kode, jawab = kirim_satu(nama, c)
                except Exception as e:
                    kode, jawab = 0, {"galat": "tidak tersambung (%s)" % e.__class__.__name__}
                if kode == 200:
                    ket = "%s/%s pot" % (jawab.get("pot_terbaca", "?"), jawab.get("pot_harap", "?"))
                    tandai_terkirim(nama, "OK " + ket)
                    status_kirim.update(terakhir_ok=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                        hasil_terakhir="%s (%s)" % (nama, ket), galat="")
                    status_kirim["antre"] -= 1
                elif kode == 400:     # ditolak karena berkasnya sendiri, jangan dicoba terus
                    tandai_terkirim(nama, "DITOLAK " + jawab.get("galat", ""))
                    status_kirim["antre"] -= 1
                else:
                    pesan = jawab.get("galat") or ("kode %d" % kode)
                    if kode == 401:
                        pesan = "token salah, periksa ~/pakcoy/kirim.json"
                    status_kirim.update(galat=pesan, waktu_galat=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                    break
            else:
                if status_kirim["antre"] > 0:
                    bangunkan_pengirim.set()      # masih ada sisa, lanjut sebentar lagi
        except Exception as e:
            status_kirim.update(galat=str(e), waktu_galat=datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


# ============================================================
# Sampah
# ============================================================
# Foto yang dihapus dipindah ke ~/pakcoy/sampah/ (bisa dikembalikan).
# Penghapusan dari halaman ini juga dikabarkan ke VPS lewat antrean hapus_vps.txt,
# supaya foto yang sama ikut pindah ke Sampah di VPS.
SAMPAH = os.path.expanduser("~/pakcoy/sampah")
BERKAS_HAPUS_VPS = os.path.expanduser("~/pakcoy/hapus_vps.txt")
os.makedirs(SAMPAH, exist_ok=True)
kunci_sampah = threading.Lock()


def nama_aman(n):
    n = str(n)
    return n if (n == os.path.basename(n) and n.lower().endswith(".jpg") and not n.startswith(".")) else None


def antre_hapus_vps(daftar):
    with kunci_sampah, open(BERKAS_HAPUS_VPS, "a") as f:
        for n in daftar:
            f.write(n + "\n")
    bangunkan_pengirim.set()


def pindah_ke_sampah(daftar, kabari_vps=True):
    dipindah = []
    with kunci_sampah:
        for n in daftar:
            n = nama_aman(n)
            if n and os.path.isfile(os.path.join(FOLDER, n)):
                os.replace(os.path.join(FOLDER, n), os.path.join(SAMPAH, n))
                dipindah.append(n)
    if dipindah:
        catat("HAPUS", "%d foto ke sampah%s" % (len(dipindah), "" if kabari_vps else " (dari VPS)"))
    if kabari_vps:
        # termasuk foto yang sudah tidak ada di sini, supaya VPS tetap ikut menghapus
        antre_hapus_vps([n for n in map(nama_aman, daftar) if n])
    return dipindah


def lupakan_terkirim(daftar):
    """Supaya foto yang dikembalikan dikirim ulang ke VPS."""
    with kunci_terkirim:
        for n in daftar:
            terkirim.discard(n)
        try:
            with open(BERKAS_TERKIRIM) as f:
                sisa = [b for b in f if b.split("\t")[0].strip() not in daftar]
            with open(BERKAS_TERKIRIM, "w") as f:
                f.writelines(sisa)
        except OSError:
            pass


def pulihkan_dari_sampah(daftar, dari_vps=False):
    kembali = []
    with kunci_sampah:
        for n in daftar:
            n = nama_aman(n)
            if n and os.path.isfile(os.path.join(SAMPAH, n)) and not os.path.exists(os.path.join(FOLDER, n)):
                os.replace(os.path.join(SAMPAH, n), os.path.join(FOLDER, n))
                kembali.append(n)
    if kembali:
        catat("PULIH", "%d foto dikembalikan%s" % (len(kembali), " (dari VPS)" if dari_vps else ""))
        if dari_vps:
            for n in kembali:
                if n not in terkirim:
                    tandai_terkirim(n, "OK dipulihkan di VPS")
        else:
            lupakan_terkirim(kembali)
            bangunkan_pengirim.set()
    return kembali


def isi_sampah():
    hasil = []
    for f in sorted(os.listdir(SAMPAH), reverse=True):
        if f.lower().endswith(".jpg"):
            hasil.append({"nama": f, "ukuran": "%d KB" % (os.path.getsize(os.path.join(SAMPAH, f)) // 1024)})
    return hasil


def kirim_hapus_vps(c):
    """Kirim antrean hapus ke VPS. True kalau berhasil atau tidak ada antrean."""
    with kunci_sampah:
        try:
            with open(BERKAS_HAPUS_VPS) as f:
                daftar = sorted({b.strip() for b in f if b.strip()})
        except OSError:
            return True
    if not daftar:
        return True
    minta_vps(c, "/pi/hapus", json.dumps({"nama": daftar}).encode())
    with kunci_sampah:
        with open(BERKAS_HAPUS_VPS) as f:
            sisa = [b for b in f if b.strip() and b.strip() not in daftar]
        with open(BERKAS_HAPUS_VPS, "w") as f:
            f.writelines(sisa)
    return True


def info_kirim():
    d = dict(status_kirim)
    d["diatur"] = bool(baca_kirim())
    return d


# ============================================================
# Kotak perintah di VPS
# ============================================================
# VPS tidak bisa menghubungi Raspberry langsung, jadi Raspberry yang bertanya
# tiap 10 detik: "ada perintah?" (ambil foto / ubah jadwal). Sekalian melapor
# keadaannya. Kalau ada yang membuka pratinjau di halaman /rak/, Raspberry
# mengirim gambar kecil tiap 2 detik.
hasil_perintah = []


def keadaan_pi():
    j = info_jadwal()
    j["riwayat"] = j["riwayat"][:10]
    return {"kamera": {"siap": kamera.siap, "lebar": kamera.lebar, "tinggi": kamera.tinggi, "pesan": kamera.pesan},
            "jadwal": j, "kirim": info_kirim()}


def minta_vps(c, jalur, isi, jenis="application/json"):
    dasar = c["url"].rsplit("/upload", 1)[0]
    minta = urllib.request.Request(dasar + jalur, data=isi, method="POST",
                                   headers={"X-Token": c["token"], "Content-Type": jenis})
    with urllib.request.urlopen(minta, timeout=20) as r:
        return json.loads(r.read() or b"{}")


def jalankan_perintah(p):
    isi = p.get("isi") or {}
    if p.get("jenis") == "jepret":
        sesi = "".join(ch for ch in str(isi.get("sesi", "")) if ch.isalnum() or ch == "-") or "manual"
        hasil, galat = simpan_foto(sesi)
        return (True, hasil[0]) if hasil else (False, galat)
    if p.get("jenis") == "jadwal":
        jam = sorted({x for x in isi.get("jam", []) if jam_sah(x)})
        aktif = bool(isi.get("aktif"))
        tulis_jadwal({"aktif": aktif, "jam": jam, "sesi": baca_jadwal()["sesi"]})
        ket = "jadwal %s: %s" % ("aktif" if aktif else "mati", ", ".join(jam) or "-")
        catat("ATUR", ket + " (dari VPS)")
        return True, ket
    if p.get("jenis") == "hapus":
        n = pindah_ke_sampah(isi.get("nama", []), kabari_vps=False)
        return True, "%d foto dipindah ke sampah Raspberry" % len(n)
    if p.get("jenis") == "pulihkan":
        n = pulihkan_dari_sampah(isi.get("nama", []), dari_vps=True)
        return True, "%d foto dikembalikan di Raspberry" % len(n)
    return False, "perintah tidak dikenal"


def kotak_perintah():
    while True:
        jeda = 10
        c = baca_kirim()
        if c:
            try:
                dilapor = hasil_perintah[:]
                jawab = minta_vps(c, "/pi/detak", json.dumps({"hasil": dilapor, "keadaan": keadaan_pi()}).encode())
                del hasil_perintah[:len(dilapor)]
                for p in jawab.get("perintah", []):
                    try:
                        ok, pesan = jalankan_perintah(p)
                    except Exception as e:
                        ok, pesan = False, str(e)
                    hasil_perintah.append({"id": p.get("id"), "ok": ok, "pesan": pesan})
                if hasil_perintah:
                    jeda = 0.5           # segera laporkan hasilnya
                if jawab.get("pratinjau"):
                    b = kamera.ambil()
                    if b is not None:
                        kecil = cv2.resize(b, (960, int(960 * b.shape[0] / b.shape[1])))
                        ok, buf = cv2.imencode(".jpg", kecil, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
                        if ok:
                            minta_vps(c, "/pi/pratinjau", buf.tobytes(), "image/jpeg")
                    jeda = min(jeda, 2)
            except Exception:
                jeda = 15
        time.sleep(jeda)


def catat(hasil, ket):
    baris = {"waktu": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "hasil": hasil, "ket": ket}
    riwayat_otomatis.appendleft(baris)
    try:
        with open(BERKAS_LOG, "a") as f:
            f.write("%s\t%s\t%s\n" % (baris["waktu"], hasil, ket))
    except Exception:
        pass


def muat_log_lama():
    try:
        with open(BERKAS_LOG) as f:
            for b in f.readlines()[-30:]:
                p = b.rstrip("\n").split("\t")
                if len(p) == 3:
                    riwayat_otomatis.appendleft({"waktu": p[0], "hasil": p[1], "ket": p[2]})
    except Exception:
        pass


def penjadwal():
    # jangan memotret dua kali di menit yang sama, juga setelah program dimulai ulang
    terakhir = next((r["waktu"][:16] for r in riwayat_otomatis if r["hasil"] == "OK"), None)
    while True:
        try:
            j = baca_jadwal()
            sekarang = datetime.now()
            hhmm = sekarang.strftime("%H:%M")
            kunci = sekarang.strftime("%Y-%m-%d ") + hhmm
            if j["aktif"] and hhmm in j["jam"] and kunci != terakhir:
                terakhir = kunci
                time.sleep(2)
                hasil, galat = simpan_foto(j["sesi"])
                if hasil:
                    catat("OK", hasil[0])
                else:
                    catat("GAGAL", galat)
        except Exception as e:
            catat("GAGAL", str(e))
        time.sleep(10)


def info_jadwal():
    j = baca_jadwal()
    return {"aktif": j["aktif"], "jam": j["jam"], "sesi": j["sesi"],
            "sekarang": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "zona": time.strftime("%Z"),
            "berikutnya": berikutnya(j),
            "riwayat": list(riwayat_otomatis)}

HALAMAN = """<!DOCTYPE html>
<html lang="id"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Kamera Rak Pakcoy</title>
<style>
:root{--hijau:#2f7d4f;--krem:#f4f2ea;--putih:#fff;--teks:#1f2420;
--redup:#6f756c;--garis:#e3e0d5;--merah:#c0453f;--amber:#b5820f}
*{box-sizing:border-box}
body{margin:0;background:var(--krem);color:var(--teks);font-size:14px;line-height:1.5;
font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif}
header{background:#24502f;color:#fff;padding:14px 0}
.bungkus{max-width:1000px;margin:0 auto;padding:0 16px}
h1{margin:0;font-size:19px;font-weight:600}
main{padding:16px 0 40px}
.kartu{background:var(--putih);border:1px solid var(--garis);border-radius:10px;
padding:14px 16px;margin-bottom:14px}
h2{font-size:15px;font-weight:600;margin:0 0 10px}
#panggung{position:relative;background:#111;border-radius:8px;overflow:hidden;line-height:0}
#pratinjau{width:100%;display:block}
#garis{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.atur{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px 16px;margin-top:12px}
.atur label{display:block;font-size:12.5px;color:var(--redup);margin-bottom:3px}
.baris{display:flex;align-items:center;gap:8px}
.baris input[type=range]{flex:1;accent-color:var(--hijau);min-width:0}
input[type=number],input[type=text]{width:84px;padding:5px 7px;border:1px solid var(--garis);
border-radius:5px;font-family:inherit;font-size:13px}
button{background:var(--putih);border:1px solid var(--garis);border-radius:6px;padding:9px 16px;
font-family:inherit;font-size:14px;color:var(--teks);cursor:pointer}
button:hover{border-color:var(--hijau);background:#f7f6f0}
#jepret{background:var(--hijau);border-color:var(--hijau);color:#fff;font-weight:500}
#jepret:hover{background:#276942}
#jepret:disabled{opacity:.55;cursor:default}
.info{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:10px;margin-top:12px}
.info div{background:#f7f6f0;border-radius:7px;padding:8px 11px}
.info span{display:block;font-size:12px;color:var(--redup)}
.info strong{display:block;font-size:17px;font-weight:600}
.pita{font-size:13px;padding:9px 13px;border-left:4px solid;margin-top:10px}
.p-merah{background:#fbecec;border-color:var(--merah);color:#8a2b26}
.p-amber{background:#fdf6e3;border-color:var(--amber);color:#7a5410}
.p-hijau{background:#e8f3ea;border-color:var(--hijau);color:#1f5c35}
ul{list-style:none;margin:0;padding:0;font-size:13px}
li{padding:7px 0;border-bottom:1px solid #f0eee6;display:flex;justify-content:space-between;gap:10px}
li:last-child{border-bottom:none}
li a{color:#1f5c35}
.kecil{font-size:12.5px;color:var(--redup)}
.tab{display:flex;gap:6px;margin-bottom:14px}
.tab button{border-radius:8px}
.tab button[aria-selected=true]{background:var(--hijau);border-color:var(--hijau);color:#fff}
input[type=time]{padding:5px 7px;border:1px solid var(--garis);border-radius:5px;font-family:inherit;font-size:14px}
.jamitem{display:inline-flex;align-items:center;gap:8px;border:1px solid var(--garis);border-radius:20px;padding:4px 6px 4px 12px;margin:0 6px 8px 0;font-size:14px;font-weight:600}
.jamitem button{padding:2px 8px;font-size:12px;border-radius:12px}
.sakelar{display:flex;align-items:center;gap:8px;font-size:14px;margin:4px 0 14px;cursor:pointer}
.sakelar input{width:18px;height:18px;accent-color:var(--hijau)}
.alat{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:8px;font-size:13px}
.alat label{display:flex;gap:6px;align-items:center;cursor:pointer}
.kecil-tombol{background:#fff;border:1px solid #d9d6cb;border-radius:6px;padding:5px 12px;font:inherit;font-size:13px;cursor:pointer}
.kecil-tombol:disabled{opacity:.5;cursor:default}
.kecil-tombol.merah{color:#a33;border-color:#e3b9b6}
li label.f{display:flex;gap:8px;align-items:center;min-width:0}
li label.f input{flex:none;width:16px;height:16px}
.ok{color:#1f7a45;font-weight:600}.gagal{color:#a33;font-weight:600}
</style></head><body>

<header><div class="bungkus"><h1>Kamera Rak Pakcoy</h1></div></header>

<main class="bungkus">
  <div class="tab" role="tablist">
    <button type="button" role="tab" id="t-ambil" aria-selected="true" onclick="bukaTab('ambil')">Ambil foto</button>
    <button type="button" role="tab" id="t-jadwal" aria-selected="false" onclick="bukaTab('jadwal')">Jadwal</button>
  </div>

  <section id="p-ambil">
  <div class="kartu">
    <div id="panggung">
      <img id="pratinjau" alt="pratinjau kamera">
      <svg id="garis" viewBox="0 0 100 100" preserveAspectRatio="none"></svg>
    </div>

    <div class="atur">
      <div><label for="kolom">Kolom (arah mendatar)</label><div class="baris">
        <input type="range" id="kolom" min="1" max="16" value="8">
        <input type="number" id="nkolom" min="1" max="16" value="8"></div></div>
      <div><label for="baris">Baris (arah tegak)</label><div class="baris">
        <input type="range" id="baris" min="1" max="16" value="4">
        <input type="number" id="nbaris" min="1" max="16" value="4"></div></div>
    </div>

    <div class="info" id="info"></div>
    <div id="pesan"></div>
  </div>

  <div class="kartu">
    <h2>Ambil foto</h2>
    <div class="baris" style="flex-wrap:wrap">
      <label for="sesi" style="font-size:13px;color:var(--redup)">Kode sesi</label>
      <input type="text" id="sesi" value="s01" style="width:80px">
      <button id="jepret" onclick="jepret()">Ambil foto</button>
      <span class="kecil" id="status"></span>
    </div>
    <p class="kecil" style="margin:10px 0 0">Tersimpan di ~/pakcoy/foto_rak/ pada Raspberry.</p>
  </div>

  <div class="kartu">
    <h2>Kirim ke VPS</h2>
    <div id="infoKirim" class="kecil">Memuat...</div>
  </div>

  <div class="kartu">
    <h2>Foto tersimpan <span class="kecil" id="jmlFoto"></span></h2>
    <div class="alat">
      <label><input type="checkbox" id="pilihSemua" onchange="pilihSemuaFoto(this.checked)"> Pilih semua</label>
      <button type="button" class="kecil-tombol merah" id="tombolHapus" onclick="hapusTerpilih()" disabled>Pindah ke Sampah</button>
      <span class="kecil" id="pesanHapus"></span>
    </div>
    <ul id="daftar"><li class="kecil">Memuat...</li></ul>
    <p class="kecil" style="margin:8px 0 0">Foto yang dipindah ke Sampah juga ikut dipindah ke Sampah di VPS (Dasbor /rak/). Bisa dikembalikan dari kartu Sampah.</p>
  </div>

  <div class="kartu">
    <h2>Sampah <span class="kecil" id="jmlSampah"></span></h2>
    <div class="alat">
      <button type="button" class="kecil-tombol" id="tombolPulih" onclick="pulihkanTerpilih()" disabled>Kembalikan yang dipilih</button>
      <button type="button" class="kecil-tombol merah" onclick="kosongkanSampah()">Kosongkan sampah</button>
      <span class="kecil" id="pesanSampah"></span>
    </div>
    <ul id="daftarSampah"><li class="kecil">Memuat...</li></ul>
  </div>
  </section>

  <section id="p-jadwal" hidden>
  <div class="kartu">
    <h2>Jadwal pemotretan otomatis</h2>
    <div class="info" id="infoJadwal"></div>
    <label class="sakelar"><input type="checkbox" id="aktif"> Jadwal aktif</label>
    <div id="daftarJam"></div>
    <div class="baris" style="flex-wrap:wrap;margin-top:6px">
      <input type="time" id="jamBaru" value="07:00">
      <button type="button" onclick="tambahJam()">Tambah jam</button>
    </div>
    <div class="baris" style="margin-top:14px;flex-wrap:wrap">
      <button type="button" id="simpanJadwal" onclick="simpanJadwal()" style="background:var(--hijau);border-color:var(--hijau);color:#fff">Simpan jadwal</button>
      <span class="kecil" id="statusJadwal"></span>
    </div>
    <div class="pita p-amber"><b>Saat sesi tukar tanaman kelas 4, matikan jadwal dulu.</b> Kalau tidak, foto otomatis yang kebetulan terambil saat itu akan diberi umur tanaman Anda sendiri, padahal isinya tanaman lain.</div>
    <p class="kecil" style="margin:12px 0 0">Foto otomatis bernama <b>rak_auto_tanggal_jam.jpg</b>, disimpan di folder yang sama. Program ini harus terus berjalan supaya jadwalnya jalan.</p>
  </div>

  <div class="kartu">
    <h2>Riwayat foto otomatis</h2>
    <ul id="riwayatOto"><li class="kecil">Memuat...</li></ul>
  </div>
  </section>
</main>

<script>
let lebar = 0, tinggi = 0, pesanKamera = "";

let tabAktif = "ambil", jamLokal = [];

function bukaTab(n){
  tabAktif = n;
  ["ambil","jadwal"].forEach(t => {
    document.getElementById("p-" + t).hidden = (t !== n);
    document.getElementById("t-" + t).setAttribute("aria-selected", t === n);
  });
  if (n === "jadwal") muatJadwal(true);
}

async function muatJadwal(timpa){
  try {
    const j = await (await fetch("/jadwal")).json();
    tulisJadwal(j, timpa);
  } catch(e){ document.getElementById("infoJadwal").innerHTML = '<span class="gagal">Gagal membaca jadwal.</span>'; }
}

function tulisJadwal(j, timpa){
  if (timpa) { jamLokal = j.jam.slice(); document.getElementById("aktif").checked = j.aktif; gambarJam(); }
  document.getElementById("infoJadwal").innerHTML =
    '<div><span>Jam Raspberry</span><strong>' + j.sekarang.slice(11, 16) + ' ' + (j.zona || '') + '</strong></div>' +
    '<div><span>Status</span><strong>' + (j.aktif ? 'Aktif' : 'Mati') + '</strong></div>' +
    '<div><span>Foto berikutnya</span><strong>' + (j.berikutnya ? (j.berikutnya.slice(0, 10) === j.sekarang.slice(0, 10) ? 'hari ini ' : 'besok ') + j.berikutnya.slice(11) : '-') + '</strong></div>';
  document.getElementById("riwayatOto").innerHTML = j.riwayat.length
    ? j.riwayat.map(r => '<li><span>' + r.waktu + '</span><span class="' + (r.hasil === "OK" ? "ok" : r.hasil === "GAGAL" ? "gagal" : "kecil") + '">' + (r.hasil === "ATUR" ? "diubah" : r.hasil) + '</span><span class="kecil">' + r.ket + '</span></li>').join("")
    : '<li class="kecil">Belum ada foto otomatis.</li>';
}

function gambarJam(){
  jamLokal.sort();
  document.getElementById("daftarJam").innerHTML = jamLokal.length
    ? jamLokal.map((x, i) => '<span class="jamitem">' + x + ' <button type="button" onclick="hapusJam(' + i + ')" aria-label="hapus">hapus</button></span>').join("")
    : '<p class="kecil">Belum ada jam. Tambahkan minimal satu.</p>';
}
function tambahJam(){
  const v = document.getElementById("jamBaru").value;
  if (!v) return;
  if (!jamLokal.includes(v)) jamLokal.push(v);
  gambarJam();
  document.getElementById("statusJadwal").textContent = "belum disimpan";
}
function hapusJam(i){ jamLokal.splice(i, 1); gambarJam(); document.getElementById("statusJadwal").textContent = "belum disimpan"; }

async function simpanJadwal(){
  const st = document.getElementById("statusJadwal");
  st.textContent = "menyimpan...";
  try {
    const r = await fetch("/jadwal", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({aktif: document.getElementById("aktif").checked, jam: jamLokal})});
    const j = await r.json();
    if (j.ok === false) { st.textContent = "gagal: " + j.pesan; return; }
    tulisJadwal(j, true);
    st.textContent = "tersimpan";
  } catch(e){ st.textContent = "gagal menghubungi Raspberry"; }
}
document.getElementById("aktif").addEventListener("change", () => document.getElementById("statusJadwal").textContent = "belum disimpan");
setInterval(() => { if (tabAktif === "jadwal") muatJadwal(false); }, 15000);

function segarkan(){
  if (tabAktif !== "ambil") { setTimeout(segarkan, 1000); return; }
  const img = document.getElementById("pratinjau");
  img.src = "/pratinjau.jpg?t=" + Date.now();
}
document.getElementById("pratinjau").addEventListener("load", ()=>{
  setTimeout(segarkan, 400);
});

async function muatInfo(){
  try {
    const r = await fetch("/info");
    const j = await r.json();
    lebar = j.lebar; tinggi = j.tinggi; pesanKamera = j.pesan || "";
    tulisInfo();
    setTimeout(muatInfo, lebar ? 15000 : 2000);
  } catch(e){ setTimeout(muatInfo, 2000); }
}
document.getElementById("pratinjau").addEventListener("error", ()=>setTimeout(segarkan, 1500));

function nilai(id){ return +document.getElementById(id).value || 1; }

[["kolom","nkolom"],["baris","nbaris"]].forEach(([r,n])=>{
  const a = document.getElementById(r), b = document.getElementById(n);
  const ubah = v => { a.value = v; b.value = v; gambarGaris(); tulisInfo(); };
  a.addEventListener("input", e=>ubah(e.target.value));
  b.addEventListener("input", e=>ubah(e.target.value));
});

function gambarGaris(){
  const k = nilai("kolom"), b = nilai("baris");
  let s = "";
  for (let i=1; i<k; i++){
    const x = i*100/k;
    s += '<line x1="'+x+'" y1="0" x2="'+x+'" y2="100" stroke="#1de08a" stroke-width="0.25" vector-effect="non-scaling-stroke"/>';
  }
  for (let i=1; i<b; i++){
    const y = i*100/b;
    s += '<line x1="0" y1="'+y+'" x2="100" y2="'+y+'" stroke="#1de08a" stroke-width="0.25" vector-effect="non-scaling-stroke"/>';
  }
  s += '<rect x="0" y="0" width="100" height="100" fill="none" stroke="#1de08a" stroke-width="0.5" vector-effect="non-scaling-stroke"/>';
  document.getElementById("garis").innerHTML = s;
}

function tulisInfo(){
  const k = nilai("kolom"), b = nilai("baris");
  const px = lebar ? Math.min(Math.floor(lebar/k), Math.floor(tinggi/b)) : 0;
  document.getElementById("info").innerHTML =
    '<div><span>Resolusi kamera</span><strong>' + (lebar ? lebar+" x "+tinggi : "-") + '</strong></div>' +
    '<div><span>Jumlah pot</span><strong>' + (k*b) + '</strong></div>' +
    '<div><span>Piksel per pot</span><strong>' + (px || "-") + '</strong></div>';

  let p = "";
  if (!lebar) p = '<div class="pita p-amber">Menunggu gambar dari kamera: ' + (pesanKamera || '...') + '</div>';
  else if (px < 200) p = '<div class="pita p-merah"><b>Potongan terlalu kecil (' + px + ' px).</b> Idealnya minimal 200. Dekatkan kamera, atau potret rak dalam dua bagian.</div>';
  else p = '<div class="pita p-hijau"><b>Ukuran memadai (' + px + ' px per pot).</b> Luruskan rak dengan garis bantu, lalu ambil foto.</div>';
  document.getElementById("pesan").innerHTML = p;
}

async function jepret(){
  const tombol = document.getElementById("jepret");
  const stat = document.getElementById("status");
  tombol.disabled = true; stat.textContent = "mengambil...";
  try {
    const r = await fetch("/jepret?sesi=" + encodeURIComponent(document.getElementById("sesi").value));
    const j = await r.json();
    stat.textContent = j.ok ? "tersimpan: " + j.nama : "gagal: " + j.pesan;
    muatDaftar();
  } catch(e){ stat.textContent = "gagal menghubungi kamera"; }
  tombol.disabled = false;
}

let terpilih = new Set(), terpilihSampah = new Set();
function kotakPilih(nama, set, kelas){
  return '<input type="checkbox" class="' + kelas + '" data-nama="' + nama + '"' + (set.has(nama) ? ' checked' : '') + '>';
}
async function muatDaftar(){
  try {
    const j = await (await fetch("/daftar")).json();
    const ada = new Set(j.berkas.map(f => f.nama));
    terpilih = new Set([...terpilih].filter(n => ada.has(n)));
    document.getElementById("jmlFoto").textContent = "(" + j.berkas.length + " foto)";
    document.getElementById("daftar").innerHTML = j.berkas.length
      ? j.berkas.map(f=>'<li><label class="f">' + kotakPilih(f.nama, terpilih, "pf") + '<a href="/foto/'+encodeURIComponent(f.nama)+'" download>'+f.nama+'</a></label><span class="kecil">'+f.ukuran+(f.terkirim ? ' <span class="ok" title="sudah di VPS">&#10003; terkirim</span>' : '')+'</span></li>').join("")
      : '<li class="kecil">Belum ada foto.</li>';
    document.querySelectorAll(".pf").forEach(k => k.onchange = () => { k.checked ? terpilih.add(k.dataset.nama) : terpilih.delete(k.dataset.nama); tombolPilihan(); });
    tombolPilihan();
    muatSampah();
  } catch(e){}
}
function tombolPilihan(){
  const t = document.getElementById("tombolHapus");
  t.disabled = terpilih.size === 0;
  t.textContent = terpilih.size ? "Pindah " + terpilih.size + " foto ke Sampah" : "Pindah ke Sampah";
  const n = document.querySelectorAll(".pf").length;
  document.getElementById("pilihSemua").checked = n > 0 && terpilih.size === n;
}
function pilihSemuaFoto(ya){
  document.querySelectorAll(".pf").forEach(k => { k.checked = ya; ya ? terpilih.add(k.dataset.nama) : terpilih.delete(k.dataset.nama); });
  tombolPilihan();
}
async function kirimPost(jalur, isi){
  const r = await fetch(jalur, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(isi || {})});
  return r.json();
}
async function hapusTerpilih(){
  const daftar = [...terpilih];
  if (!daftar.length) return;
  if (!confirm("Pindahkan " + daftar.length + " foto ke Sampah? Foto yang sama di VPS juga ikut dipindah ke Sampah.")) return;
  const j = await kirimPost("/hapus", {nama: daftar});
  document.getElementById("pesanHapus").textContent = j.ok ? j.jumlah + " foto dipindah ke Sampah" : "gagal: " + (j.pesan || "");
  terpilih.clear(); muatDaftar();
}
async function muatSampah(){
  try {
    const j = await (await fetch("/sampah")).json();
    const ada = new Set(j.berkas.map(f => f.nama));
    terpilihSampah = new Set([...terpilihSampah].filter(n => ada.has(n)));
    document.getElementById("jmlSampah").textContent = "(" + j.berkas.length + " foto)";
    document.getElementById("daftarSampah").innerHTML = j.berkas.length
      ? j.berkas.map(f => '<li><label class="f">' + kotakPilih(f.nama, terpilihSampah, "ps") + '<span>' + f.nama + '</span></label><span class="kecil">' + f.ukuran + '</span></li>').join("")
      : '<li class="kecil">Sampah kosong.</li>';
    document.querySelectorAll(".ps").forEach(k => k.onchange = () => { k.checked ? terpilihSampah.add(k.dataset.nama) : terpilihSampah.delete(k.dataset.nama); document.getElementById("tombolPulih").disabled = terpilihSampah.size === 0; });
    document.getElementById("tombolPulih").disabled = terpilihSampah.size === 0;
  } catch(e){}
}
async function pulihkanTerpilih(){
  const j = await kirimPost("/pulihkan", {nama: [...terpilihSampah]});
  document.getElementById("pesanSampah").textContent = j.ok ? j.jumlah + " foto dikembalikan dan akan dikirim ulang ke VPS" : "gagal";
  terpilihSampah.clear(); muatDaftar();
}
async function kosongkanSampah(){
  if (!confirm("Hapus PERMANEN semua foto di Sampah Raspberry? Tidak bisa dikembalikan.")) return;
  const j = await kirimPost("/kosongkan");
  document.getElementById("pesanSampah").textContent = j.ok ? j.jumlah + " foto dihapus permanen" : "gagal";
  muatSampah();
}

async function muatKirim(){
  try {
    const k = await (await fetch("/kirim")).json();
    let h;
    if (!k.diatur) h = '<div class="pita p-amber">Belum diatur. Buat berkas <b>~/pakcoy/kirim.json</b> berisi url dan token dari VPS.</div>';
    else {
      h = '<div class="info">' +
        '<div><span>Menunggu dikirim</span><strong>' + k.antre + ' foto</strong></div>' +
        '<div><span>Terakhir berhasil</span><strong>' + (k.terakhir_ok ? k.terakhir_ok.slice(5, 16) : '-') + '</strong></div></div>';
      if (k.hasil_terakhir) h += '<p class="kecil" style="margin:8px 0 0">Terakhir: ' + k.hasil_terakhir + '</p>';
      if (k.galat) h += '<div class="pita p-merah"><b>Gagal mengirim</b> (' + (k.waktu_galat || '').slice(11, 16) + '): ' + k.galat + '. Akan dicoba lagi otomatis.</div>';
    }
    document.getElementById("infoKirim").innerHTML = h;
  } catch(e){}
}
setInterval(() => { if (tabAktif === "ambil") { muatKirim(); muatDaftar(); } }, 10000);

gambarGaris(); tulisInfo(); muatInfo(); segarkan(); muatDaftar(); muatKirim();
</script></body></html>
"""


class Penangan(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _kirim(self, kode, tipe, isi):
        self.send_response(kode)
        self.send_header("Content-Type", tipe)
        self.send_header("Content-Length", str(len(isi)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(isi)
        except BrokenPipeError:
            pass

    def do_GET(self):
        u = urlparse(self.path)
        jalur = u.path

        if jalur == "/":
            return self._kirim(200, "text/html; charset=utf-8", HALAMAN.encode("utf-8"))

        if jalur == "/pratinjau.jpg":
            b = kamera.ambil()
            if b is None:
                return self._kirim(503, "text/plain", b"kamera belum siap")
            kecil = cv2.resize(b, (960, int(960 * b.shape[0] / b.shape[1])))
            ok, buf = cv2.imencode(".jpg", kecil, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
            return self._kirim(200, "image/jpeg", buf.tobytes())

        if jalur == "/jepret":
            sesi = (parse_qs(u.query).get("sesi", ["s01"])[0] or "s01").strip()
            sesi = "".join(c for c in sesi if c.isalnum() or c in "-") or "s01"
            hasil, galat = simpan_foto(sesi)
            if not hasil:
                return self._kirim(200, "application/json",
                                   json.dumps({"ok": False, "pesan": galat}).encode())
            isi = json.dumps({"ok": True, "nama": hasil[0], "lebar": hasil[1], "tinggi": hasil[2]})
            return self._kirim(200, "application/json", isi.encode())

        if jalur == "/jadwal":
            return self._kirim(200, "application/json", json.dumps(info_jadwal()).encode())

        if jalur == "/info":
            isi = json.dumps({"lebar": kamera.lebar, "tinggi": kamera.tinggi, "pesan": kamera.pesan})
            return self._kirim(200, "application/json", isi.encode())

        if jalur == "/daftar":
            berkas = sorted([f for f in os.listdir(FOLDER) if f.lower().endswith(".jpg") and not f.startswith(".")],
                            reverse=True)[:1000]
            baris = []
            for f in berkas:
                kb = os.path.getsize(os.path.join(FOLDER, f)) // 1024
                baris.append({"nama": f, "ukuran": "%d KB" % kb, "terkirim": f in terkirim})
            return self._kirim(200, "application/json", json.dumps({"berkas": baris}).encode())

        if jalur == "/kirim":
            return self._kirim(200, "application/json", json.dumps(info_kirim()).encode())

        if jalur == "/sampah":
            return self._kirim(200, "application/json", json.dumps({"berkas": isi_sampah()}).encode())

        if jalur.startswith("/foto/"):
            nama = os.path.basename(jalur[len("/foto/"):])
            lengkap = os.path.join(FOLDER, nama)
            if not os.path.isfile(lengkap):
                return self._kirim(404, "text/plain", b"tidak ada")
            with open(lengkap, "rb") as f:
                return self._kirim(200, "image/jpeg", f.read())

        self._kirim(404, "text/plain", b"tidak ada")

    def do_POST(self):
        jalur = urlparse(self.path).path
        if jalur in ("/hapus", "/pulihkan", "/kosongkan"):
            try:
                panjang = int(self.headers.get("Content-Length", "0"))
                masuk = json.loads(self.rfile.read(min(panjang, 200000)) or b"{}")
                if jalur == "/hapus":
                    n = pindah_ke_sampah(masuk.get("nama", []))
                elif jalur == "/pulihkan":
                    n = pulihkan_dari_sampah(masuk.get("nama", []))
                else:
                    n = []
                    with kunci_sampah:
                        for f in os.listdir(SAMPAH):
                            if f.lower().endswith(".jpg"):
                                os.remove(os.path.join(SAMPAH, f)); n.append(f)
                    catat("HAPUS", "%d foto dihapus permanen dari sampah" % len(n))
                return self._kirim(200, "application/json", json.dumps({"ok": True, "jumlah": len(n)}).encode())
            except Exception as e:
                return self._kirim(200, "application/json", json.dumps({"ok": False, "pesan": str(e)}).encode())
        if jalur != "/jadwal":
            return self._kirim(404, "text/plain", b"tidak ada")
        try:
            panjang = int(self.headers.get("Content-Length", "0"))
            masuk = json.loads(self.rfile.read(min(panjang, 10000)) or b"{}")
            jam = sorted({x for x in masuk.get("jam", []) if jam_sah(x)})
            if len(jam) > 24:
                raise ValueError("terlalu banyak jam")
            lama = baca_jadwal()
            tulis_jadwal({"aktif": bool(masuk.get("aktif", True)), "jam": jam, "sesi": lama["sesi"]})
            catat("ATUR", "jadwal %s: %s" % ("aktif" if masuk.get("aktif", True) else "mati", ", ".join(jam) or "-"))
            return self._kirim(200, "application/json", json.dumps(info_jadwal()).encode())
        except Exception as e:
            return self._kirim(200, "application/json", json.dumps({"ok": False, "pesan": str(e)}).encode())


if __name__ == "__main__":
    for _ in range(40):
        if kamera.siap:
            break
        time.sleep(0.25)
    if not kamera.siap:
        print("Webcam belum terbaca. Halaman tetap jalan, webcam akan dicoba lagi terus.")
        print("Periksa dengan:  ls /dev/video*   dan   sudo fuser -v /dev/video0")
    print("Buka dari laptop atau ponsel:")
    print("   http://ta112.local:%d" % PORT)
    print("   (atau http://<alamat-ip-pi>:%d)" % PORT)
    print("Foto tersimpan di", FOLDER)
    if not os.path.isfile(BERKAS_JADWAL):
        tulis_jadwal(dict(JADWAL_AWAL))
    muat_log_lama()
    threading.Thread(target=penjadwal, daemon=True).start()
    muat_terkirim()
    threading.Thread(target=pengirim, daemon=True).start()
    threading.Thread(target=kotak_perintah, daemon=True).start()
    bangunkan_pengirim.set()
    print("Kirim ke VPS:", "aktif" if baca_kirim() else "belum diatur (~/pakcoy/kirim.json)")
    j = baca_jadwal()
    print("Jadwal otomatis:", "aktif" if j["aktif"] else "mati", "-", ", ".join(j["jam"]) or "-")
    print("Jam Raspberry sekarang:", datetime.now().strftime("%H:%M"), time.strftime("%Z"))
    print("Hentikan dengan Ctrl+C")
    ThreadingHTTPServer(("0.0.0.0", PORT), Penangan).serve_forever()
