# Rak Pakcoy — Prototipe Klasifikasi Umur Pakcoy Hidroponik (MobileNetV2)

Prototipe sistem yang memotret rak hidroponik secara terjadwal, memotong citra per net pot,
lalu mengklasifikasikan umur setiap tanaman pakcoy ke dalam 4 kelas:

| Kelas | Umur |
|---|---|
| KELAS 1 | 0–8 HST |
| KELAS 2 | 9–16 HST |
| KELAS 3 | 17–24 HST |
| KELAS 4 | ≥25 HST (siap panen) |

HST = hari setelah tanam (dihitung sejak pindah tanam ke sistem hidroponik).

> Repository ini **private**. Hanya anggota yang diundang yang dapat membukanya.

## Struktur

```
rak-pakcoy/
├── vps/                 Server di VPS (ai.hidroiot.sbs)
│   ├── server.py        Terima foto, letak pot, potong 32 pot, API web
│   ├── kalibrasi.py     Cari letak net pot dengan pengolahan citra
│   ├── klasifikasi.py   Jalankan model TFLite (MobileNetV2) + deteksi pot kosong
│   ├── web/index.html   Dashboard web (tab Dasbor & Kamera)
│   ├── rak-pakcoy.service      Contoh layanan systemd
│   ├── nginx_rak.conf.contoh   Potongan konfigurasi nginx
│   └── .env.contoh             Contoh isi .env (token & sandi)
├── raspberry/
│   ├── kamera.py              Jadwal foto, antrean kirim, detak & perintah
│   └── kirim.json.contoh      Contoh alamat VPS + token
├── laptop/              Program alur dataset (potong, sortir, bagi, cek)
├── notebook/            Notebook pelatihan (Colab & Jupyter lokal)
├── alat/tandai_pot.html Alat menandai letak 32 pot (buka di browser)
└── docs/                Dokumentasi arsitektur (+ diagram Mermaid)
```

## Yang TIDAK disimpan di GitHub
- **Rahasia**: `.env`, `kirim.json`, kunci `.pem`/`.ppk` → lihat `.gitignore`
- **Dataset dan foto** (terlalu besar) → tetap di `D:\dataset_pakcoy` / Google Drive
- **Model** `model.tflite` → `D:\dataset_pakcoy\hasil_latih` / Google Drive
- `venv_tf`, `_arsip`

## Alur singkat
1. **Raspberry Pi** memotret rak (07.00, 12.00, 16.00 + tombol manual) → kirim ke VPS (HTTPS + token).
2. **VPS** menentukan letak 32 pot → potong 320×320 → klasifikasi MobileNetV2 → simpan SQLite.
3. **Dashboard web** `https://ai.hidroiot.sbs/rak/` menampilkan hasil per pot, riwayat, dan pengujian.
4. **Pelatihan**: unduh foto → `potong.py` → `sortir.py` → `bagi.py` → `cek_dataset.py` → notebook → `model.tflite` → salin ke VPS.

## Memasang perubahan kode
Mengedit kode di GitHub **tidak otomatis** mengubah server atau Raspberry. Setelah kode diubah:

**VPS**
```
scp -i "C:\Users\MARKOS\Downloads\serverVPS (1).pem" vps\server.py vps\web\index.html markos@<alamat-vps>:~/
sudo cp ~/server.py /opt/rak-pakcoy/server.py
sudo cp ~/index.html /var/www/rak-pakcoy/index.html
sudo systemctl restart rak-pakcoy
```

**Raspberry Pi**
```
scp raspberry\kamera.py markos@<alamat-tailscale>:~/kamera.py
sudo systemctl restart kamera-pakcoy
```
