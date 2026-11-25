"""
potong.py - memotong foto rak menjadi satu potongan per net pot.

Letak tiap pot dibaca dari koordinat.json (dibuat oleh kalibrasi.py).

Cara pakai:
    python potong.py foto_rak\\rak_s01_2026-11-16_173506.jpg s01

Hasil: folder potongan\\ berisi s01_pot01_....jpg sampai s01_pot32_....jpg
Semua potongan dibuat berukuran sama (UKURAN x UKURAN piksel).
"""

import json
import os
import sys
from PIL import Image

UKURAN = 320      # ukuran akhir tiap potongan, piksel
KELUAR = "potongan"


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return
    jalur, sesi = sys.argv[1], sys.argv[2]

    if not os.path.isfile("koordinat.json"):
        print("koordinat.json belum ada. Jalankan dulu:  python kalibrasi.py <foto_rak.jpg>")
        return
    with open("koordinat.json") as f:
        k = json.load(f)

    foto = Image.open(jalur).convert("RGB")
    W, H = foto.size
    s = W / k["lebar"]          # kalau resolusi foto beda dari foto acuan
    if abs(H / k["tinggi"] - s) > 0.02:
        print("PERHATIAN: bentuk foto ini berbeda dari foto acuan kalibrasi. Kalibrasi ulang.")
        return

    os.makedirs(KELUAR, exist_ok=True)
    nama_foto = os.path.splitext(os.path.basename(jalur))[0]
    digeser = []
    for p in k["pot"]:
        x, y, sisi = p["x"] * s, p["y"] * s, p["sisi"] * s
        # Kotak di tepi foto digeser masuk, supaya tidak ada pita hitam di potongan.
        sisi = min(sisi, W, H)
        nx = min(max(x, 0), W - sisi)
        ny = min(max(y, 0), H - sisi)
        if abs(nx - x) > 1 or abs(ny - y) > 1:
            digeser.append(p["no"])
        x, y = nx, ny
        potongan = foto.crop((int(x), int(y), int(x + sisi), int(y + sisi)))
        potongan = potongan.resize((UKURAN, UKURAN), Image.LANCZOS)
        nama = "%s_pot%02d_%s.jpg" % (sesi, p["no"], nama_foto)
        potongan.save(os.path.join(KELUAR, nama), quality=95)

    print("selesai: %d potongan dari %s" % (len(k["pot"]), jalur))
    if digeser:
        print("Pot di tepi foto (kotaknya digeser masuk): %s" % ", ".join("%02d" % n for n in digeser))
        print("Periksa potongannya. Lain kali sisakan ruang di sekeliling rak.")


if __name__ == "__main__":
    main()
