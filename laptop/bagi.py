"""
bagi.py - membagi dataset menjadi data latih, validasi, dan uji.

Dijalankan SETELAH sortir.py. Pembagian dilakukan per LUBANG POT, bukan per foto,
supaya tanaman yang sama tidak pernah muncul di dua bagian sekaligus.

    dataset\\KELAS 1\\s01_pot07_....jpg   -->   dataset_bagi\\uji\\KELAS 1\\s01_pot07_....jpg

Cara pakai:   python bagi.py
Aman dijalankan berulang kali; folder dataset_bagi dibuat ulang dari awal.
"""

import os
import re
import shutil

# ============================================================
# BAGIAN YANG ANDA UBAH (kalau perlu)
# ============================================================

# Rak 8 kolom x 4 baris, pot dinomori per baris dari kiri ke kanan.
# Kolom 4 -> validasi, kolom 7 -> uji. Sisanya data latih.
POT_VALIDASI = [4, 12, 20, 28]
POT_UJI      = [7, 15, 23, 31]

SUMBER = "dataset"
TUJUAN = "dataset_bagi"

# ============================================================

POLA = re.compile(r"^([a-z0-9-]+)_pot(\d+)_", re.IGNORECASE)
BAGIAN = ["latih", "validasi", "uji"]


def bagian_dari(pot):
    if pot in POT_UJI:
        return "uji"
    if pot in POT_VALIDASI:
        return "validasi"
    return "latih"


def main():
    if not os.path.isdir(SUMBER):
        print("Folder '%s' tidak ditemukan. Jalankan sortir.py dulu." % SUMBER)
        return
    if set(POT_VALIDASI) & set(POT_UJI):
        print("Ada nomor pot yang masuk validasi DAN uji. Perbaiki daftarnya dulu.")
        return

    if os.path.isdir(TUJUAN):
        shutil.rmtree(TUJUAN)

    kelas = sorted(d for d in os.listdir(SUMBER) if os.path.isdir(os.path.join(SUMBER, d)))
    jumlah = {k: {b: 0 for b in BAGIAN} for k in kelas}
    lewati = 0

    for k in kelas:
        for b in BAGIAN:
            os.makedirs(os.path.join(TUJUAN, b, k), exist_ok=True)
        for berkas in sorted(os.listdir(os.path.join(SUMBER, k))):
            cocok = POLA.match(berkas)
            if not cocok:
                lewati += 1
                continue
            b = bagian_dari(int(cocok.group(2)))
            shutil.copy2(os.path.join(SUMBER, k, berkas), os.path.join(TUJUAN, b, k, berkas))
            jumlah[k][b] += 1

    print("\nHasil pembagian")
    print("-" * 46)
    print("%-10s %8s %10s %6s %8s" % ("", "latih", "validasi", "uji", "jumlah"))
    total = {b: 0 for b in BAGIAN}
    for k in kelas:
        j = jumlah[k]
        print("%-10s %8d %10d %6d %8d" % (k, j["latih"], j["validasi"], j["uji"], sum(j.values())))
        for b in BAGIAN:
            total[b] += j[b]
    print("-" * 46)
    print("%-10s %8d %10d %6d %8d" % ("Jumlah", total["latih"], total["validasi"], total["uji"],
                                        sum(total.values())))
    print("\nPot validasi:", POT_VALIDASI)
    print("Pot uji     :", POT_UJI)
    if lewati:
        print("\n%d berkas dilewati karena namanya tidak berpola sNN_potNN_." % lewati)
    kosong = [k for k in kelas if sum(jumlah[k].values()) == 0]
    if kosong:
        print("\nBelum ada foto untuk: " + ", ".join(kosong))


if __name__ == "__main__":
    main()
