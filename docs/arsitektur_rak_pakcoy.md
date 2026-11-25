# Arsitektur Sistem Klasifikasi Umur Pakcoy Hidroponik (Rak 32 Net Pot)

Dokumen ini berisi deskripsi lengkap dan kode diagram (Mermaid) untuk sistem
klasifikasi umur tanaman pakcoy hidroponik berbasis kamera, Raspberry Pi, VPS,
dan model MobileNetV2. Gunakan untuk membuat diagram arsitektur yang rinci
(BAB 3 skripsi).

---

## 1. Ringkasan sistem

- **Tujuan:** mengklasifikasikan umur tiap tanaman pakcoy di rak hidroponik
  menjadi 4 kelas berdasarkan foto dari atas.
  - KELAS 1: 0–8 HST
  - KELAS 2: 9–16 HST
  - KELAS 3: 17–24 HST
  - KELAS 4: 25+ HST
  (HST = hari setelah pindah tanam)
- **Rak:** 2 bak berdampingan, masing-masing 4 × 4 net pot = 32 pot.
  Nomor pot 01–32 dihitung per baris, kiri ke kanan, melintasi kedua bak.
- **Metode:** bukan object detection. Letak 32 pot dicari dengan pengolahan
  citra / letak pot manual, tiap pot dipotong, lalu tiap potongan
  diklasifikasi oleh MobileNetV2 (TFLite).
- **Mode kerja:** tidak real-time. Foto terjadwal 3× sehari
  (07.00, 12.00, 16.00) + tombol "Ambil foto" manual dari web.

## 2. Komponen

### 2.1 Lokasi rak (perangkat keras)
| Komponen | Keterangan |
|---|---|
| Webcam USB 4K | Dipasang ±1 m di atas rak, tegak lurus ke bawah, posisi tetap |
| Raspberry Pi 4 | Menjalankan `kamera.py` sebagai layanan systemd `kamera-pakcoy.service` |
| Tailscale | Jaringan privat khusus untuk perawatan (SSH). Port SSH tidak dibuka ke internet |

**Isi `kamera.py` (Raspberry Pi):**
- Penjadwal foto (jam-jam di `jadwal.json`)
- Menyimpan foto ke `~/pakcoy/foto_rak/rak_<sesi>_<YYYY-MM-DD>_<HHMMSS>.jpg`
- **Antrean kirim**: foto dikirim ke VPS lewat HTTPS dengan token (header `X-Token`);
  kalau internet mati, foto tetap di antrean (`kirim.json`, `terkirim.txt`) dan
  dikirim ulang otomatis
- **Detak tiap 10 detik** ke VPS (`/api/rak/pi/detak`) untuk melaporkan status
  dan mengambil perintah dari web
- Perintah yang dikenali: `jepret` (ambil foto), `jadwal` (ubah jadwal),
  `hapus` / `pulihkan` (pindah foto ke/dari sampah)
- Mengirim gambar pratinjau kecil (`/api/rak/pi/pratinjau`) saat halaman Kamera dibuka
- Folder sampah lokal `~/pakcoy/sampah/`

### 2.2 Server VPS (domain ai.hidroiot.sbs)
| Komponen | Keterangan |
|---|---|
| Nginx + HTTPS (Let's Encrypt) | `/` dialihkan ke `/rak/`; `/rak/` → halaman web statis; `/api/rak/` → `127.0.0.1:8200` |
| `rak-pakcoy.service` (systemd) | Menjalankan `server.py` otomatis, user khusus `rakpakcoy`, Python venv |
| `server.py` | Server HTTP Python (ThreadingHTTPServer, port 8200 internal) |
| `kalibrasi.py` | Mencari letak net pot (pot hitam di styrofoam putih) dengan pengolahan citra |
| `klasifikasi.py` | Memuat `model.tflite` dengan LiteRT, deteksi pot kosong (proporsi hijau), menebak kelas |
| `model/model.tflite` + `info.json` | Model MobileNetV2, label kelas, versi, status final/uji coba; dimuat ulang otomatis bila file berubah |
| `.env` | Token Raspberry dan kata sandi web (rahasia) |

**Alur proses satu foto di `server.py`:**
1. Terima foto (`POST /api/rak/upload`, cek `X-Token`), simpan ke `data/foto/`
2. Tentukan letak 32 pot, urutan prioritas:
   a. letak pot manual (dari alat Tandai Pot, dikunci untuk posisi kamera ini)
   b. deteksi otomatis 32/32 pot → jadi acuan baru
   c. deteksi sebagian → pakai acuan (`koordinat_acuan.json`)
   Foto unggahan laptop tidak pernah mengubah acuan.
3. Potong tiap pot: kotak persegi = 2,3 × garis tengah net pot → diubah ke 320 × 320 px → `data/potongan/<sesi>_potNN_<nama_foto>.jpg`
4. Buat foto tampilan 1600 px → `data/tampil/`
5. Simpan data foto ke SQLite
6. Klasifikasi tiap potongan:
   - proporsi hijau di tengah potongan < ambang → "kosong"
   - selain itu → MobileNetV2 (masukan 224 × 224 RGB) → kelas + keyakinan + peluang 4 kelas
7. Simpan hasil per pot ke tabel `hasil`

**Penyimpanan (`/opt/rak-pakcoy/data/`):**
- `foto/` foto asli · `potongan/` potongan per pot · `tampil/` foto kecil untuk web ·
  `sampah/` foto yang dihapus (bisa dipulihkan) · `koordinat_acuan.json` letak pot acuan
- `rak.db` (SQLite) dengan tabel:
  - `foto` (nama, sesi, waktu, jumlah pot terbaca, sumber letak, koordinat)
  - `hasil` (nama_foto, no_pot, kelas, keyakinan, peluang, kosong)
  - `perintah` (kotak perintah untuk Raspberry: jenis, isi, status)
  - `login` (sesi login web)
  - `kunci_kelas` (kunci jawaban pengujian: kelas asli tiap pot)
  - `tanam` (opsional: tanggal pindah tanam tiap pot)
  - `unggahan` (foto yang diunggah dari laptop + koordinat manualnya)

### 2.3 Pengguna (web `/rak/`)
- **Dasbor (publik):** foto terbaru dengan kotak 32 pot berwarna sesuai kelas tebakan,
  denah rak, detail pot (potongan + peluang 4 kelas), kartu **Pengujian**
  (akurasi, benar/salah per pot, matriks kebingungan, unduh CSV),
  riwayat foto dengan tombol unduh foto asli / zip potongan
- **Kamera (perlu login):** pratinjau, tombol Ambil foto, jadwal otomatis,
  letak pot kamera (pasang file koordinat Tandai Pot), kunci jawaban
  (pilih pot → klik KELAS 1–4), unggah foto rak dari laptop,
  kelola/unduh foto, sampah, info model + klasifikasi ulang, riwayat perintah

### 2.4 Pelatihan model (sesekali, terpisah dari sistem harian)
| Tahap | Tempat | Isi |
|---|---|---|
| Ambil foto | Web → tombol unduh | Foto asli rak (3840 × 2160) |
| Letak pot | Alat "Tandai Pot" (halaman web) | Klik 4 sudut tiap bak → koordinat 32 pot (`koordinat.json`) |
| Potong | Laptop `potong.py` | 32 potongan 320 × 320 per foto |
| Sortir | Laptop `sortir.py` | Potongan → folder `dataset/KELAS n` menurut kode sesi → umur HST |
| Bagi | Laptop `bagi.py` | Per tanaman (nomor pot): validasi = pot 4, 12, 20, 28; uji = pot 7, 15, 23, 31; sisanya latih |
| Cek | Laptop `cek_dataset.py` | Jumlah per kelas, cek kebocoran antar bagian |
| Latih | Google Colab (GPU T4) | MobileNetV2 transfer learning 2 tahap, augmentasi, bobot kelas, evaluasi data uji |
| Ekspor | Colab → Google Drive | `model.tflite`, `info.json`, grafik, confusion matrix, laporan |
| Pasang | Laptop → VPS (scp) | Salin ke `/opt/rak-pakcoy/model/`, lalu "Klasifikasi ulang" di web |

### 2.5 Keamanan
- Semua lalu lintas internet lewat HTTPS
- Unggah foto dari Raspberry wajib token (`X-Token`)
- Halaman Kamera dan semua aksi ubah data wajib login (cookie sesi)
- Rahasia disimpan di `.env` di VPS, tidak di kode
- SSH VPS memakai kunci privat; SSH Raspberry hanya lewat Tailscale

---

## 3. Kode diagram (Mermaid)

### 3.1 Arsitektur rinci

```mermaid
flowchart LR
  subgraph RAK["Lokasi rak (rumah)"]
    CAM["Webcam USB 4K<br/>±1 m, tegak lurus"]
    subgraph PI["Raspberry Pi 4 · kamera-pakcoy.service"]
      JAD["Penjadwal foto<br/>07.00 · 12.00 · 16.00"]
      SIMPAN["Simpan foto<br/>~/pakcoy/foto_rak"]
      ANTRE["Antrean kirim<br/>kirim ulang saat online"]
      DETAK["Detak tiap 10 detik<br/>ambil perintah"]
      PRAT["Kirim pratinjau"]
    end
    CAM --> JAD --> SIMPAN --> ANTRE
    DETAK -->|perintah jepret| SIMPAN
  end

  subgraph VPS["VPS ai.hidroiot.sbs"]
    NGINX["Nginx + HTTPS<br/>/ → /rak/<br/>/rak/ → web statis<br/>/api/rak/ → :8200"]
    WEB["index.html<br/>Dasbor + Kamera"]
    subgraph SRV["server.py · rak-pakcoy.service (port 8200)"]
      API["API HTTP<br/>upload · detak · perintah<br/>riwayat · uji · unduh"]
      LETAK["Letak 32 pot<br/>manual / otomatis / acuan"]
      KAL["kalibrasi.py<br/>cari net pot"]
      POT["Potong pot<br/>2,3 × diameter → 320 px"]
      KLS["klasifikasi.py<br/>cek kosong + MobileNetV2"]
      UJI["Pengujian<br/>banding kunci jawaban"]
    end
    MODEL[("model.tflite<br/>info.json")]
    DB[("rak.db SQLite<br/>foto · hasil · perintah<br/>login · kunci_kelas · unggahan")]
    FILES[("data/<br/>foto · potongan · tampil · sampah<br/>koordinat_acuan.json")]
    NGINX --> WEB
    NGINX --> API
    API --> LETAK
    LETAK --> KAL
    LETAK --> POT --> KLS
    KLS --> MODEL
    POT --> FILES
    KLS --> DB
    API --> DB
    API --> UJI --> DB
  end

  subgraph USER["Pengguna"]
    BROWSER["Browser laptop / HP<br/>peneliti, dosen"]
  end

  subgraph LATIH["Pelatihan model (sesekali)"]
    TANDAI["Alat Tandai Pot<br/>koordinat 32 pot"]
    LAPTOP["Laptop D:\dataset_pakcoy<br/>potong → sortir → bagi → cek"]
    DRIVE["Google Drive<br/>dataset_bagi.zip"]
    COLAB["Google Colab GPU<br/>MobileNetV2 2 tahap"]
    HASIL["model.tflite + info.json<br/>grafik, confusion matrix"]
    TANDAI --> LAPTOP --> DRIVE --> COLAB --> HASIL
  end

  ANTRE -->|"HTTPS + X-Token<br/>POST /api/rak/upload"| NGINX
  DETAK <-->|"HTTPS<br/>/api/rak/pi/detak"| NGINX
  PRAT -->|"HTTPS<br/>/api/rak/pi/pratinjau"| NGINX
  BROWSER <-->|"HTTPS<br/>login cookie"| NGINX
  BROWSER -->|"unduh foto asli"| LAPTOP
  HASIL -->|"scp ke /opt/rak-pakcoy/model"| MODEL
```

### 3.2 Alur satu foto (dari kamera sampai Dasbor)

```mermaid
sequenceDiagram
  autonumber
  participant J as Penjadwal / tombol web
  participant P as Raspberry Pi (kamera.py)
  participant N as Nginx (HTTPS)
  participant S as server.py
  participant M as Model TFLite
  participant D as SQLite + folder data
  participant B as Browser (Dasbor)

  J->>P: waktunya memotret (jadwal atau perintah jepret)
  P->>P: ambil foto 4K, simpan lokal, masuk antrean
  P->>N: POST /api/rak/upload (X-Token, foto)
  N->>S: teruskan ke 127.0.0.1:8200
  S->>S: cek token, simpan foto asli
  S->>S: tentukan letak 32 pot (manual / otomatis / acuan)
  S->>D: simpan 32 potongan 320 px + foto tampil
  loop tiap pot (1–32)
    S->>S: cek proporsi hijau (kosong?)
    S->>M: potongan 224 px
    M-->>S: peluang 4 kelas
  end
  S->>D: simpan foto + hasil per pot
  S-->>P: 200 OK
  P->>P: tandai terkirim
  B->>N: GET /api/rak/terbaru (tiap menit)
  N->>S: teruskan
  S-->>B: foto + 32 kotak + kelas + pengujian
```

### 3.3 Alur perintah "Ambil foto" dari web

```mermaid
sequenceDiagram
  autonumber
  participant B as Browser (tab Kamera, login)
  participant S as server.py
  participant D as SQLite (tabel perintah)
  participant P as Raspberry Pi

  B->>S: POST /api/rak/perintah {jepret, sesi}
  S->>D: simpan perintah status "menunggu"
  loop detak tiap 10 detik
    P->>S: POST /api/rak/pi/detak (status kamera, jadwal)
    S->>D: ambil perintah yang menunggu
    S-->>P: daftar perintah
  end
  P->>P: ambil foto
  P->>S: upload foto (alur 3.2)
  P->>S: lapor perintah "berhasil" + nama foto
  S->>D: perbarui status perintah
  B->>S: lihat riwayat perintah / Dasbor
  Note over S,D: Perintah jepret yang tidak diambil dalam 5 menit dibatalkan otomatis
```

### 3.4 Alur pelatihan dan pemasangan model

```mermaid
flowchart TD
  A["Foto rak asli 3840×2160<br/>diunduh dari web"] --> B["Tandai Pot<br/>klik 4 sudut tiap bak → koordinat.json"]
  B --> C["potong.py<br/>32 potongan 320×320 per foto"]
  C --> D["sortir.py<br/>kode sesi → HST → KELAS 1–4"]
  D --> E["bagi.py<br/>per nomor pot:<br/>validasi 4,12,20,28 · uji 7,15,23,31 · sisanya latih"]
  E --> F["cek_dataset.py<br/>jumlah per kelas + cek kebocoran"]
  F --> G["tar → dataset_bagi.zip<br/>unggah ke Google Drive"]
  G --> H["Colab: MobileNetV2 ImageNet<br/>tahap 1: kepala · tahap 2: fine-tune 30 lapisan atas<br/>augmentasi, bobot kelas, early stopping"]
  H --> I["Evaluasi data uji<br/>akurasi, ±1 kelas, confusion matrix, per pot"]
  I --> J["Ekspor model.tflite + info.json"]
  J --> K["scp ke VPS /opt/rak-pakcoy/model/<br/>dimuat ulang otomatis"]
  K --> L["Web: Klasifikasi ulang foto terakhir"]
```

---

## 4. Instruksi untuk AI pembuat diagram

Buat diagram arsitektur yang rapi untuk dokumen skripsi (BAB 3) berdasarkan
deskripsi dan kode Mermaid di atas:

1. **Gambar 1 – Arsitektur rinci** (dari 3.1): kelompokkan menjadi 4 area
   berlabel: Lokasi rak, VPS, Pengguna, Pelatihan model. Tulis protokol di
   setiap panah (HTTPS, X-Token, port 8200, scp).
2. **Gambar 2 – Alur satu foto** (sequence diagram dari 3.2).
3. **Gambar 3 – Alur perintah dari web** (sequence diagram dari 3.3).
4. **Gambar 4 – Alur pelatihan** (flowchart dari 3.4).
- Bahasa Indonesia, huruf kalimat biasa (bukan huruf kapital semua).
- Warna per kelompok: perangkat lapangan, server, pengguna, pelatihan.
- Jangan mencantumkan alamat IP, token, atau kata sandi.
