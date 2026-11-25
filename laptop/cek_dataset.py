"""
cek_dataset.py - memeriksa seluruh dataset pakcoy dalam satu kali jalan.

Taruh di D:\\dataset_pakcoy lalu jalankan:   python cek_dataset.py

Yang diperiksa:
  1. foto_rak      : jumlah foto rak per kode sesi
  2. potongan      : jumlah potongan per sesi, dan foto yang potongannya tidak 32
  3. sortir.py     : kode sesi yang belum terdaftar di SESI
  4. dataset       : jumlah per kelas (hasil sortir.py)
  5. dataset_bagi  : jumlah latih / validasi / uji per kelas (hasil bagi.py)
  6. kebocoran     : pot yang muncul di lebih dari satu kelompok (latih/validasi/uji)
Program ini hanya membaca, tidak mengubah atau menghapus apa pun.
"""

import os
import re
from collections import defaultdict, Counter

KELAS = ["KELAS 1", "KELAS 2", "KELAS 3", "KELAS 4"]
BAGIAN = ["latih", "validasi", "uji"]
TARGET = 384
POLA_FOTO = re.compile(r"^rak_([A-Za-z0-9-]+)_(\d{4}-\d{2}-\d{2})_(\d{6})")
POLA_POT = re.compile(r"^([A-Za-z0-9-]+)_pot(\d+)_(.+)\.(jpg|jpeg|png)$", re.IGNORECASE)


def gambar(folder):
    if not os.path.isdir(folder):
        return []
    return [f for f in os.listdir(folder) if f.lower().endswith((".jpg", ".jpeg", ".png"))]


def garis(judul):
    print("\n" + "=" * 60)
    print(judul)
    print("=" * 60)


def sesi_terdaftar():
    """Membaca kode sesi dari SESI di sortir.py tanpa menjalankannya."""
    try:
        teks = open("sortir.py", encoding="utf-8").read()
    except OSError:
        return None
    m = re.search(r"SESI\s*=\s*\{(.*?)\}", teks, re.S)
    if not m:
        return None
    hasil = {}
    for baris in m.group(1).splitlines():
        baris = baris.split("#")[0]
        for k, v in re.findall(r'"([A-Za-z0-9-]+)"\s*:\s*("?[A-Za-z0-9]+"?)', baris):
            hasil[k.lower()] = v.strip('"')
    return hasil


def main():
    # 1. foto rak
    garis("1. FOTO RAK (folder foto_rak)")
    foto = gambar("foto_rak")
    per_sesi = Counter()
    for f in foto:
        m = POLA_FOTO.match(f)
        per_sesi[m.group(1).lower() if m else "(nama lain)"] += 1
    for s, n in sorted(per_sesi.items()):
        print("  %-12s %4d foto" % (s, n))
    print("  %-12s %4d foto" % ("JUMLAH", len(foto)))

    # 2. potongan
    garis("2. POTONGAN (folder potongan)")
    pot = gambar("potongan")
    sesi_pot = Counter()
    per_foto = Counter()
    for f in pot:
        m = POLA_POT.match(f)
        if m:
            sesi_pot[m.group(1).lower()] += 1
            per_foto[(m.group(1).lower(), m.group(3))] += 1
    for s, n in sorted(sesi_pot.items()):
        jml_foto = len({k for k in per_foto if k[0] == s})
        print("  %-12s %5d potongan dari %2d foto" % (s, n, jml_foto))
    print("  %-12s %5d potongan" % ("JUMLAH", len(pot)))
    aneh = [(k, n) for k, n in per_foto.items() if n != 32]
    if aneh:
        print("\n  Perhatian: foto yang potongannya bukan 32:")
        for (s, f), n in sorted(aneh):
            print("    %s / %s : %d potongan" % (s, f, n))

    # 3. sortir.py
    garis("3. DAFTAR SESI DI sortir.py")
    daftar = sesi_terdaftar()
    if daftar is None:
        print("  sortir.py tidak ditemukan atau bagian SESI tidak terbaca.")
    else:
        for s, v in sorted(daftar.items()):
            ket = "umur dihitung dari tanggal" if v == "otomatis" else "%s HST" % v
            print("  %-12s %s" % (s, ket))
        belum = sorted(s for s in sesi_pot if s not in daftar)
        if belum:
            print("\n  BELUM TERDAFTAR (potongannya tidak akan masuk dataset): " + ", ".join(belum))
        else:
            print("\n  Semua sesi di folder potongan sudah terdaftar.")

    # 4. dataset
    garis("4. DATASET PER KELAS (folder dataset, hasil sortir.py)")
    if not os.path.isdir("dataset"):
        print("  Folder dataset belum ada. Jalankan: python sortir.py")
    else:
        for k in KELAS:
            n = len(gambar(os.path.join("dataset", k)))
            persen = 100 * n / TARGET
            batang = "#" * min(20, int(persen / 5))
            print("  %-8s %5d / %d  %-20s %3.0f%%" % (k, n, TARGET, batang, persen))

    # 5. dataset_bagi
    garis("5. PEMBAGIAN (folder dataset_bagi, hasil bagi.py)")
    if not os.path.isdir("dataset_bagi"):
        print("  Folder dataset_bagi belum ada. Jalankan: python bagi.py")
        return
    print("  %-8s %7s %9s %5s %7s" % ("", "latih", "validasi", "uji", "jumlah"))
    pot_di = defaultdict(set)   # (kelas, pot) -> bagian
    for k in KELAS:
        angka = []
        for b in BAGIAN:
            isi = gambar(os.path.join("dataset_bagi", b, k))
            angka.append(len(isi))
            for f in isi:
                m = POLA_POT.match(f)
                if m:
                    pot_di[(k, int(m.group(2)))].add(b)
        print("  %-8s %7d %9d %5d %7d" % (k, angka[0], angka[1], angka[2], sum(angka)))

    # 6. kebocoran
    garis("6. CEK KEBOCORAN (satu pot hanya boleh di satu kelompok)")
    bocor = [(k, p, sorted(b)) for (k, p), b in pot_di.items() if len(b) > 1]
    if bocor:
        for k, p, b in sorted(bocor):
            print("  BOCOR: %s pot %02d ada di %s" % (k, p, ", ".join(b)))
    else:
        print("  Aman: setiap pot hanya ada di satu kelompok.")
    for b in BAGIAN:
        semua = sorted({p for (k, p), bb in pot_di.items() if b in bb})
        print("  %-9s pot: %s" % (b, ", ".join("%02d" % p for p in semua) or "-"))


if __name__ == "__main__":
    main()
