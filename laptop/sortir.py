"""
sortir.py - memindahkan potongan net pot ke folder kelas.

Dijalankan SETELAH potong.py. Alurnya:

    rak_s01_....jpg  --potong.py-->  potongan/s01_pot01_....jpg
                                     potongan/s01_pot02_....jpg
                                     ...
                     --sortir.py-->  dataset/KELAS 1/s01_pot01_....jpg
                                     dataset/KELAS 4/s02_pot01_....jpg

Cara pakai:   python sortir.py
"""

import os
import re
import shutil
from datetime import date

# ============================================================
# BAGIAN YANG ANDA UBAH
# ============================================================

# Batas kelas dalam HST (hari setelah pindah tanam).
# Kalau dosen mengubah batasnya, cukup ubah angka di sini lalu jalankan ulang.
KELAS = [
    ("KELAS 1", 0, 8),
    ("KELAS 2", 9, 16),
    ("KELAS 3", 17, 24),
    ("KELAS 4", 25, 999),
]

# Tanggal pindah tanam tanaman di rak Anda (tahun-bulan-tanggal).
# Dipakai untuk menghitung umur foto otomatis dari tanggal di nama berkasnya.
TANGGAL_PINDAH_TANAM = "2026-11-12"

# Satu baris per sesi pemotretan: kode sesi -> umur tanaman saat itu (HST).
# Tulis "otomatis" untuk foto dari jadwal: umurnya dihitung sendiri dari tanggal foto.
# Sesi tukar tanaman (misalnya kelas 4 dari luar) TETAP diisi angka umurnya sendiri.
SESI = {
    "s01": 4,             # 16 Nov 17.35
    "s02": 4,             # 16 Nov 17.20
    "s03": 4,             # 16 Nov 17.24
    "s04": 5,   
    "k3b": 20,   # bak kiri, KELAS 3
    "k1b": 5,    # bak kanan, KELAS 1
"s05": 5,  
    "s06": 7,             # tanaman sendiri, 19 Nov 21.34 (malam, dalam ruangan)
        # 17 Nov 16.26-16.27, 5 foto
"k4a": 30,   
    "k3a": 20,            # tanaman beli, 19 Nov 21.45

  "auto": "otomatis",   # foto dari jadwal di kamera.py
}

# Lubang yang KOSONG pada sesi tertentu (tidak ada tanamannya).
# Potongan dari lubang ini dibuang, tidak masuk dataset.
# Contoh:  "s02": [19, 20, 21]   berarti pada sesi 2 lubang 19-21 kosong.
KOSONG = {
    # "s02": [19, 20, 21],
}

SUMBER = "potongan"    # folder hasil potong.py
TUJUAN = "dataset"     # folder dataset yang akan dibuat
SALIN = True           # True = disalin (aman). False = dipindahkan.

# ============================================================


POLA = re.compile(r"^([a-z0-9-]+)_pot(\d+)_", re.IGNORECASE)
POLA_TANGGAL = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def umur_dari(sesi, berkas):
    nilai = SESI[sesi]
    if nilai != "otomatis":
        return nilai
    m = POLA_TANGGAL.search(berkas)
    if not m:
        return None
    pindah = date(*map(int, TANGGAL_PINDAH_TANAM.split("-")))
    return (date(*map(int, m.groups())) - pindah).days


def kelas_dari(umur):
    for nama, batas_bawah, batas_atas in KELAS:
        if batas_bawah <= umur <= batas_atas:
            return nama
    return None


def main():
    if not os.path.isdir(SUMBER):
        print("Folder '%s' tidak ditemukan. Jalankan potong.py dulu." % SUMBER)
        return

    for nama, _, _ in KELAS:
        os.makedirs(os.path.join(TUJUAN, nama), exist_ok=True)

    jumlah = {nama: 0 for nama, _, _ in KELAS}
    dilewati, tak_dikenal = 0, []

    for berkas in sorted(os.listdir(SUMBER)):
        if not berkas.lower().endswith((".jpg", ".jpeg", ".png")):
            continue

        cocok = POLA.match(berkas)
        if not cocok:
            tak_dikenal.append(berkas)
            continue

        sesi = cocok.group(1).lower()
        pot = int(cocok.group(2))

        if sesi not in SESI:
            tak_dikenal.append(berkas)
            continue

        if pot in KOSONG.get(sesi, []):
            dilewati += 1
            continue

        umur = umur_dari(sesi, berkas)
        nama_kelas = kelas_dari(umur) if umur is not None and umur >= 0 else None
        if nama_kelas is None:
            tak_dikenal.append(berkas)
            continue

        asal = os.path.join(SUMBER, berkas)
        tujuan = os.path.join(TUJUAN, nama_kelas, berkas)
        if SALIN:
            shutil.copy2(asal, tujuan)
        else:
            shutil.move(asal, tujuan)
        jumlah[nama_kelas] += 1

    print("\nHasil penyortiran")
    print("-" * 34)
    for nama, batas_bawah, batas_atas in KELAS:
        rentang = "%d-%d HST" % (batas_bawah, batas_atas)
        print("%-9s %-12s %5d foto" % (nama, rentang, jumlah[nama]))
    print("-" * 34)
    print("%-22s %5d foto" % ("Jumlah", sum(jumlah.values())))

    if dilewati:
        print("\n%d potongan dilewati (lubang kosong)." % dilewati)

    if tak_dikenal:
        print("\n%d berkas tidak dikenali:" % len(tak_dikenal))
        for b in tak_dikenal[:10]:
            print("   ", b)
        if len(tak_dikenal) > 10:
            print("    ... dan %d lainnya" % (len(tak_dikenal) - 10))
        print("Periksa: kode sesinya sudah ada di daftar SESI?")

    kosong = [n for n, j in jumlah.items() if j == 0]
    if kosong:
        print("\nPerhatian: belum ada foto untuk " + ", ".join(kosong) + ".")


if __name__ == "__main__":
    main()
