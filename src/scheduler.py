"""
CLAY JADWAL -- tugas terjadwal & inisiatif sendiri
===================================================

Sebelumnya CLAY hanya bergerak kalau pemilik mengirim pesan. Modul ini
membuat CLAY bisa bekerja sendiri pada waktu yang ditentukan, selama server
CLAY menyala:

  jenis      isinya
  ---------  ------------------------------------------------------------
  pengingat  menampilkan teks pengingat (tanpa model, instan)
  ringkasan  ringkasan pagi: jadwal hari ini + rencana proyek yang belum
             selesai (tanpa model, instan)
  periksa    pemeriksaan sintaks rutin pada proyek (kode tidak dijalankan)
  ai         CLAY mengerjakan sebuah perintah (mis. "cari kabar terbaru
             tentang X") lalu hasilnya jadi notifikasi

  ulang      artinya
  ---------  ------------------------------------------------------------
  sekali     satu kali pada waktu tertentu
  harian     tiap hari pada jam tertentu
  mingguan   pada hari-hari tertentu tiap minggu, jam tertentu
  interval   tiap N menit

Hasil setiap tugas masuk ke "kotak notifikasi" (tersimpan di disk). Halaman
CLAY memeriksanya berkala dan menampilkannya, jadi pengingat yang jatuh saat
CLAY terkunci/ditutup tetap muncul begitu CLAY dibuka lagi.

KEAMANAN
--------
* Tugas jenis "ai" dijalankan dalam mode terbatas (brain.think(terjadwal=True)):
  hanya tool baca (hitung, cari web, baca halaman). Tidak bisa menulis file,
  mengirim email, atau menjalankan kode, dan tidak menulis ke memori jangka
  panjang. Tidak ada aksi berisiko yang berjalan tanpa kamu.
* Jumlah tugas dibatasi, dan interval tugas "ai" minimal 30 menit.
* Tugas hanya jalan selama server CLAY hidup. Kalau komputer mati, tugas
  "sekali" yang terlewat ditampilkan saat CLAY nyala lagi (ditandai
  "terlewat"); tugas harian/mingguan yang terlewat > 3 jam dilewati.

Penyimpanan: data/jadwal.json (ditulis atomik).
"""

import json
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JADWAL_PATH = os.path.join(PROJECT_ROOT, "data", "jadwal.json")

MAX_TUGAS = 50
MAX_NOTIFIKASI = 100
MAX_JUDUL = 80
MAX_ISI = 2000
MAX_HASIL = 4000                  # panjang maksimal hasil tugas AI di notifikasi
CEK_DETIK = 20                    # seberapa sering penjadwal memeriksa
GRACE_TERLEWAT_MENIT = 180        # harian/mingguan yang terlewat lebih dari ini dilewati

JENIS = ("pengingat", "ringkasan", "periksa", "ai")
ULANG = ("sekali", "harian", "mingguan", "interval")

MIN_INTERVAL_MENIT = {"pengingat": 5, "ringkasan": 60, "periksa": 30, "ai": 30}
MAX_INTERVAL_MENIT = 10080        # 7 hari

_HARI = {
    "senin": 0, "selasa": 1, "rabu": 2, "kamis": 3,
    "jumat": 4, "jum'at": 4, "jumaat": 4, "sabtu": 5,
    "minggu": 6, "ahad": 6,
}
_NAMA_HARI = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]
_NAMA_BULAN = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli",
    "Agustus", "September", "Oktober", "November", "Desember",
]

_lock = threading.RLock()
_now = datetime.now               # bisa diganti saat tes
_thread = None


# ------------------------------------------------------------ penyimpanan

def _kosong():
    return {"tugas": [], "notifikasi": []}


def _muat():
    with _lock:
        try:
            with open(JADWAL_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return _kosong()
        except (OSError, ValueError):
            # file rusak: simpan salinannya, jangan hilangkan diam-diam
            try:
                os.replace(JADWAL_PATH, JADWAL_PATH + ".rusak")
            except OSError:
                pass
            return _kosong()

        if not isinstance(data, dict):
            return _kosong()
        if not isinstance(data.get("tugas"), list):
            data["tugas"] = []
        if not isinstance(data.get("notifikasi"), list):
            data["notifikasi"] = []
        return data


def _simpan(data):
    with _lock:
        os.makedirs(os.path.dirname(JADWAL_PATH), exist_ok=True)
        tmp = JADWAL_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, JADWAL_PATH)


def _iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%S") if dt else None


def _dari_iso(teks):
    try:
        return datetime.strptime(teks, "%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return None


def format_waktu(dt):
    """'Kamis, 26 November 2026 pukul 19:00'."""

    return (
        f"{_NAMA_HARI[dt.weekday()]}, {dt.day} {_NAMA_BULAN[dt.month - 1]} "
        f"{dt.year} pukul {dt.strftime('%H:%M')}"
    )


# ------------------------------------------------------------ parsing waktu

def _parse_jam(teks):
    """'7', '07:30', '7.30' -> (jam, menit) atau None."""

    t = str(teks or "").strip().lower().replace("pukul", "").replace("jam", "").strip()
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?", t)
    if not m:
        return None
    jam, menit = int(m.group(1)), int(m.group(2) or 0)
    if jam > 23 or menit > 59:
        return None
    return jam, menit


def _parse_hari(nilai):
    """'senin, kamis' / ['senin', 3] / 0 -> daftar angka 0..6 terurut, atau None."""

    if nilai is None or nilai == "":
        return None
    if isinstance(nilai, (list, tuple, set)):
        bagian = list(nilai)
    else:
        bagian = re.split(r"[,\s/&]+|dan", str(nilai))

    hasil = set()
    for b in bagian:
        if isinstance(b, bool):
            return None
        if isinstance(b, int):
            if 0 <= b <= 6:
                hasil.add(b)
                continue
            return None
        s = str(b).strip().lower()
        if not s:
            continue
        if s.isdigit() and 0 <= int(s) <= 6:
            hasil.add(int(s))
        elif s in _HARI:
            hasil.add(_HARI[s])
        else:
            return None
    return sorted(hasil) or None


def hitung_next_run(tugas, sekarang):
    """Waktu jalan BERIKUTNYA (> sekarang) untuk tugas berulang; None kalau tidak ada."""

    ulang = tugas.get("ulang")

    if ulang == "interval":
        menit = int(tugas.get("interval_menit") or 0)
        return sekarang + timedelta(minutes=menit) if menit > 0 else None

    jam = _parse_jam(tugas.get("jam"))
    if jam is None:
        return None

    if ulang == "harian":
        kandidat = sekarang.replace(hour=jam[0], minute=jam[1], second=0, microsecond=0)
        if kandidat <= sekarang:
            kandidat += timedelta(days=1)
        return kandidat

    if ulang == "mingguan":
        hari = tugas.get("hari") or []
        if not hari:
            return None
        for tambah in range(0, 8):
            tgl = sekarang + timedelta(days=tambah)
            kandidat = tgl.replace(hour=jam[0], minute=jam[1], second=0, microsecond=0)
            if kandidat.weekday() in hari and kandidat > sekarang:
                return kandidat
        return None

    return None


# ------------------------------------------------------------ membuat tugas

def _gagal(pesan):
    return {"success": False, "error": pesan}


def _int_atau_none(nilai):
    if nilai is None or nilai == "":
        return None
    try:
        return int(float(nilai))
    except (TypeError, ValueError):
        return "salah"


def buat_tugas(
    judul="",
    isi="",
    jenis="pengingat",
    ulang="sekali",
    jam=None,
    tanggal=None,
    menit_lagi=None,
    hari=None,
    interval_menit=None,
    user_id=None,
):
    """
    Membuat tugas terjadwal. Return {"success": True, "tugas": {...}, "pesan": "..."}
    atau {"success": False, "error": "..."}.

    Cara menentukan waktu:
      sekali   : menit_lagi, ATAU jam (+ tanggal 'YYYY-MM-DD' kalau bukan hari ini/besok)
      harian   : jam
      mingguan : jam + hari ('senin,kamis')
      interval : interval_menit
    """

    jenis = str(jenis or "pengingat").strip().lower()
    ulang = str(ulang or "sekali").strip().lower()

    if jenis not in JENIS:
        return _gagal(f"Jenis '{jenis}' tidak dikenal. Pilihan: {', '.join(JENIS)}.")
    if ulang not in ULANG:
        return _gagal(f"Pengulangan '{ulang}' tidak dikenal. Pilihan: {', '.join(ULANG)}.")

    judul = " ".join(str(judul or "").split())
    isi = str(isi or "").strip()

    if not judul:
        judul = {"ringkasan": "Ringkasan pagi", "periksa": "Pemeriksaan proyek"}.get(jenis, "")
    if not judul:
        return _gagal("Judul/isi pengingat tidak boleh kosong.")
    if len(judul) > MAX_JUDUL:
        judul = judul[:MAX_JUDUL].rstrip()
    if len(isi) > MAX_ISI:
        return _gagal(f"Isi terlalu panjang (maksimal {MAX_ISI} karakter).")

    if jenis == "pengingat" and not isi:
        isi = judul
    if jenis == "ai" and not isi:
        return _gagal("Tugas jenis 'ai' butuh isi: perintah yang akan dikerjakan CLAY.")

    sekarang = _now().replace(microsecond=0)
    tugas = {
        "id": uuid.uuid4().hex[:8],
        "judul": judul,
        "isi": isi,
        "jenis": jenis,
        "ulang": ulang,
        "jam": None,
        "hari": [],
        "interval_menit": None,
        "next_run": None,
        "last_run": None,
        "jumlah_jalan": 0,
        "aktif": True,
        "dibuat": _iso(sekarang),
        "user_id": int(user_id) if user_id is not None else _user_aktif(),
    }

    if ulang == "sekali":
        menit_lagi = _int_atau_none(menit_lagi)
        if menit_lagi == "salah":
            return _gagal("menit_lagi harus berupa angka.")

        if menit_lagi is not None:
            if menit_lagi < 1 or menit_lagi > 525600:
                return _gagal("menit_lagi harus antara 1 dan 525600 (1 tahun).")
            waktu = sekarang + timedelta(minutes=menit_lagi)
        else:
            j = _parse_jam(jam)
            if j is None:
                return _gagal("Untuk 'sekali', isi menit_lagi atau jam (mis. '19:30').")
            if tanggal:
                try:
                    tgl = datetime.strptime(str(tanggal).strip(), "%Y-%m-%d")
                except ValueError:
                    return _gagal("Format tanggal harus YYYY-MM-DD, mis. 2026-12-01.")
                waktu = tgl.replace(hour=j[0], minute=j[1])
            else:
                waktu = sekarang.replace(hour=j[0], minute=j[1], second=0)
                if waktu <= sekarang:
                    waktu += timedelta(days=1)
            tugas["jam"] = f"{j[0]:02d}:{j[1]:02d}"

        if waktu <= sekarang:
            return _gagal(f"Waktunya sudah lewat ({format_waktu(waktu)}). Sebutkan waktu yang akan datang.")
        tugas["next_run"] = _iso(waktu)

    else:
        if ulang in ("harian", "mingguan"):
            j = _parse_jam(jam)
            if j is None:
                return _gagal(f"Untuk '{ulang}', isi jam dengan format HH:MM, mis. '07:00'.")
            tugas["jam"] = f"{j[0]:02d}:{j[1]:02d}"

        if ulang == "mingguan":
            h = _parse_hari(hari)
            if not h:
                return _gagal("Untuk 'mingguan', isi hari, mis. 'senin,kamis'.")
            tugas["hari"] = h

        if ulang == "interval":
            menit = _int_atau_none(interval_menit)
            if menit in (None, "salah"):
                return _gagal("Untuk 'interval', isi interval_menit (angka, dalam menit).")
            batas = MIN_INTERVAL_MENIT[jenis]
            if menit < batas:
                return _gagal(f"Interval minimal untuk jenis '{jenis}' adalah {batas} menit.")
            if menit > MAX_INTERVAL_MENIT:
                return _gagal(f"Interval maksimal {MAX_INTERVAL_MENIT} menit (7 hari).")
            tugas["interval_menit"] = menit

        waktu = hitung_next_run(tugas, sekarang)
        if waktu is None:
            return _gagal("Tidak bisa menghitung waktu jalan berikutnya. Periksa jam/hari/interval.")
        tugas["next_run"] = _iso(waktu)

    with _lock:
        data = _muat()
        aktif = [t for t in data["tugas"] if t.get("aktif")]
        if len(aktif) >= MAX_TUGAS:
            return _gagal(f"Sudah ada {MAX_TUGAS} tugas aktif. Hapus beberapa dulu.")
        data["tugas"].append(tugas)
        _simpan(data)

    return {
        "success": True,
        "tugas": tugas,
        "pesan": f"Tugas '{judul}' dijadwalkan. {deskripsi_jadwal(tugas)}",
    }


def deskripsi_jadwal(tugas):
    """Kalimat singkat: kapan & seberapa sering tugas ini jalan."""

    nxt = _dari_iso(tugas.get("next_run"))
    ulang = tugas.get("ulang")

    if ulang == "sekali":
        return f"Berjalan sekali pada {format_waktu(nxt)}." if nxt else "Sudah dijalankan."
    if ulang == "harian":
        kalimat = f"Tiap hari pukul {tugas.get('jam')}."
    elif ulang == "mingguan":
        nama = ", ".join(_NAMA_HARI[h] for h in tugas.get("hari") or [])
        kalimat = f"Tiap {nama} pukul {tugas.get('jam')}."
    else:
        kalimat = f"Tiap {tugas.get('interval_menit')} menit."
    if nxt:
        kalimat += f" Berikutnya {format_waktu(nxt)}."
    return kalimat


def _user_aktif():
    try:
        from src.user_context import get_current_user
        return int(get_current_user())
    except Exception:
        return 1


# ------------------------------------------------------------ kelola tugas

def daftar_tugas(user_id=None):
    data = _muat()
    hasil = data["tugas"]
    if user_id is not None:
        hasil = [t for t in hasil if int(t.get("user_id", 1)) == int(user_id)]
    return sorted(hasil, key=lambda t: (not t.get("aktif"), t.get("next_run") or "9999"))


def _cari(data, ref):
    """Cari satu tugas lewat id persis atau potongan judul. Return (tugas, error)."""

    ref = str(ref or "").strip()
    if not ref:
        return None, "Sebutkan id atau judul tugasnya."

    for t in data["tugas"]:
        if t.get("id") == ref:
            return t, None

    cocok = [t for t in data["tugas"] if ref.lower() in str(t.get("judul", "")).lower()]
    if len(cocok) == 1:
        return cocok[0], None
    if not cocok:
        return None, f"Tugas '{ref}' tidak ditemukan."
    daftar = "; ".join(f"{t['id']} ({t['judul']})" for t in cocok[:5])
    return None, f"Ada beberapa tugas yang cocok: {daftar}. Sebutkan id-nya."


def hapus_tugas(ref):
    with _lock:
        data = _muat()
        tugas, err = _cari(data, ref)
        if err:
            return _gagal(err)
        data["tugas"] = [t for t in data["tugas"] if t is not tugas]
        _simpan(data)
    return {"success": True, "pesan": f"Tugas '{tugas['judul']}' dihapus."}


def ubah_aktif(ref, aktif):
    with _lock:
        data = _muat()
        tugas, err = _cari(data, ref)
        if err:
            return _gagal(err)

        tugas["aktif"] = bool(aktif)
        if aktif:
            sekarang = _now().replace(microsecond=0)
            if tugas.get("ulang") == "sekali":
                nxt = _dari_iso(tugas.get("next_run"))
                if nxt is None or nxt <= sekarang:
                    return _gagal("Tugas sekali ini sudah lewat. Buat tugas baru dengan waktu baru.")
            else:
                nxt = hitung_next_run(tugas, sekarang)
                tugas["next_run"] = _iso(nxt)
        _simpan(data)
    return {"success": True, "tugas": tugas}


# ------------------------------------------------------------ notifikasi

def tambah_notifikasi(judul, isi, jenis="pengingat", tugas_id=None, user_id=None, terlewat=False):
    notif = {
        "id": uuid.uuid4().hex[:10],
        "waktu": _iso(_now().replace(microsecond=0)),
        "judul": str(judul or "")[:MAX_JUDUL],
        "isi": str(isi or "")[:MAX_HASIL],
        "jenis": jenis,
        "tugas_id": tugas_id,
        "terlewat": bool(terlewat),
        "dibaca": False,
        "user_id": int(user_id) if user_id is not None else _user_aktif(),
    }
    with _lock:
        data = _muat()
        data["notifikasi"].append(notif)
        data["notifikasi"] = data["notifikasi"][-MAX_NOTIFIKASI:]
        _simpan(data)
    return notif


def daftar_notifikasi(belum_dibaca=True, user_id=None):
    hasil = _muat()["notifikasi"]
    if user_id is not None:
        hasil = [n for n in hasil if int(n.get("user_id", 1)) == int(user_id)]
    if belum_dibaca:
        hasil = [n for n in hasil if not n.get("dibaca")]
    return hasil


def tandai_dibaca(ids=None, semua=False):
    ids = set(ids or [])
    with _lock:
        data = _muat()
        n = 0
        for notif in data["notifikasi"]:
            if (semua or notif.get("id") in ids) and not notif.get("dibaca"):
                notif["dibaca"] = True
                n += 1
        # buang yang sudah dibaca dan lama supaya file tidak membengkak
        batas = _iso(_now() - timedelta(days=7))
        data["notifikasi"] = [
            x for x in data["notifikasi"]
            if not (x.get("dibaca") and (x.get("waktu") or "") < batas)
        ]
        _simpan(data)
    return n


# ------------------------------------------------------------ eksekusi

def _ringkasan_pagi(app, user_id):
    """Teks ringkasan: jadwal hari ini + rencana proyek yang belum selesai. Tanpa model."""

    sekarang = _now()
    baris = [f"Selamat pagi. Hari ini {_NAMA_HARI[sekarang.weekday()]}, "
             f"{sekarang.day} {_NAMA_BULAN[sekarang.month - 1]} {sekarang.year}.", ""]

    # jadwal hari ini (selain ringkasan itu sendiri)
    hari_ini = []
    for t in daftar_tugas(user_id):
        if not t.get("aktif") or t.get("jenis") == "ringkasan":
            continue
        nxt = _dari_iso(t.get("next_run"))
        if nxt and nxt.date() == sekarang.date():
            hari_ini.append((nxt, t))

    if hari_ini:
        baris.append("Jadwal hari ini:")
        for nxt, t in sorted(hari_ini, key=lambda x: x[0]):
            baris.append(f"• {nxt.strftime('%H:%M')} - {t['judul']}")
        baris.append("")

    # rencana proyek yang masih berjalan
    tertunda = []
    try:
        from src import project as proj
        from src.models import Conversation

        with app.app_context():
            for c in Conversation.query.filter_by(user_id=user_id, is_project=True).all():
                plan = proj._load_plan(proj.project_dir(user_id, c.id))
                langkah = plan.get("langkah") or []
                if not langkah:
                    continue
                if all(s.get("status") in ("selesai", "batal") for s in langkah):
                    continue
                selesai = sum(1 for s in langkah if s.get("status") == "selesai")
                berikut = (
                    next((s for s in langkah if s.get("status") == "sedang"), None)
                    or next((s for s in langkah if s.get("status") == "belum"), None)
                )
                teks = f"• {c.title}: {selesai}/{len(langkah)} langkah selesai"
                if berikut:
                    teks += f". Berikutnya: nomor {berikut.get('nomor')} - {berikut.get('teks', '')}"
                tertunda.append(teks)
    except Exception:
        pass

    if tertunda:
        baris.append("Proyek yang belum selesai:")
        baris.extend(tertunda)
        baris.append("")

    if not hari_ini and not tertunda:
        baris.append("Tidak ada jadwal lain hari ini dan tidak ada rencana proyek yang tertunda.")

    return "\n".join(baris).strip()


def _periksa_proyek(app, user_id, filter_judul=""):
    """Pemeriksaan sintaks semua proyek (atau yang judulnya mengandung filter_judul)."""

    from src import project as proj
    from src.models import Conversation

    laporan = []
    with app.app_context():
        konversasi = Conversation.query.filter_by(user_id=user_id, is_project=True).all()
        for c in konversasi:
            if filter_judul and filter_judul.lower() not in (c.title or "").lower():
                continue
            root = proj.project_dir(user_id, c.id)
            if not os.path.isdir(root):
                continue
            proj.set_project_root(root)
            try:
                hasil = proj.project_check("")
            finally:
                proj.set_project_root(None)

            if not isinstance(hasil, dict) or not hasil.get("success"):
                continue
            periksa = hasil.get("diperiksa", 0)
            masalah = hasil.get("hasil") or []
            if not masalah:
                laporan.append(f"✓ {c.title}: {periksa} file diperiksa, tidak ada masalah sintaks.")
                continue
            laporan.append(f"✗ {c.title}: {hasil.get('bermasalah', len(masalah))} dari {periksa} file bermasalah.")
            for m in masalah[:5]:
                pesan = ""
                if isinstance(m.get("masalah"), list) and m["masalah"]:
                    p = m["masalah"][0]
                    pesan = f" (baris {p.get('baris')}: {p.get('pesan')})"
                laporan.append(f"   - {m.get('path')}{pesan}")

    if not laporan:
        return "Tidak ada proyek yang bisa diperiksa."
    return "\n".join(laporan)


def _jalankan_ai(app, tugas):
    """Jalankan perintah tugas 'ai' lewat brain.think dalam mode terbatas."""

    from src.brain import think
    from src.models import owner_email
    from src.user_context import set_current_user, clear_current_user

    user_id = int(tugas.get("user_id", 1))
    set_current_user(user_id)
    try:
        with app.app_context():
            email = owner_email()
        jawaban = think(
            tugas["isi"],
            ui_language="id-ID",
            user_email=email,
            terjadwal=True,
        )
    finally:
        clear_current_user()
    return str(jawaban or "").strip()[:MAX_HASIL] or "(CLAY tidak menghasilkan jawaban.)"


def eksekusi(app, tugas, terlewat=False):
    """Jalankan satu tugas dan simpan hasilnya sebagai notifikasi. Tidak melempar error."""

    jenis = tugas.get("jenis")
    uid = int(tugas.get("user_id", 1))

    try:
        if jenis == "ringkasan":
            judul, isi = tugas["judul"], _ringkasan_pagi(app, uid)
        elif jenis == "periksa":
            judul, isi = tugas["judul"], _periksa_proyek(app, uid, tugas.get("isi", ""))
        elif jenis == "ai":
            judul, isi = tugas["judul"], _jalankan_ai(app, tugas)
        else:
            judul, isi = tugas["judul"], tugas.get("isi") or tugas["judul"]
    except Exception as error:
        return tambah_notifikasi(
            f"Gagal: {tugas.get('judul', '')}",
            f"Tugas terjadwal tidak bisa dijalankan: {error}",
            jenis="galat",
            tugas_id=tugas.get("id"),
            user_id=uid,
        )

    return tambah_notifikasi(
        judul, isi, jenis=jenis, tugas_id=tugas.get("id"), user_id=uid, terlewat=terlewat
    )


def jalankan_sekarang(app, ref):
    """Tes manual dari UI: jalankan tugas itu SEKARANG tanpa mengubah jadwalnya."""

    data = _muat()
    tugas, err = _cari(data, ref)
    if err:
        return _gagal(err)
    return {"success": True, "notifikasi": eksekusi(app, tugas)}


# ------------------------------------------------------------ penjadwal

def tick(app):
    """Satu putaran: jalankan semua tugas yang sudah jatuh tempo. Return jumlah yang dijalankan."""

    sekarang = _now().replace(microsecond=0)
    jatuh_tempo = []

    # Tandai & majukan jadwal DULU (di bawah lock), baru jalankan. Dengan begitu
    # tugas AI yang lama tidak terpicu dua kali, dan tugas yang selalu error
    # tidak mengulang terus.
    with _lock:
        data = _muat()
        ubah = False
        for t in data["tugas"]:
            if not t.get("aktif"):
                continue
            nxt = _dari_iso(t.get("next_run"))
            if nxt is None or nxt > sekarang:
                continue

            terlambat_menit = (sekarang - nxt).total_seconds() / 60.0
            lewati = (
                t.get("ulang") in ("harian", "mingguan")
                and terlambat_menit > GRACE_TERLEWAT_MENIT
            )

            if t.get("ulang") == "sekali":
                t["aktif"] = False
                t["next_run"] = None
            else:
                t["next_run"] = _iso(hitung_next_run(t, sekarang))

            if not lewati:
                t["last_run"] = _iso(sekarang)
                t["jumlah_jalan"] = int(t.get("jumlah_jalan", 0)) + 1
                jatuh_tempo.append((dict(t), terlambat_menit > 5))
            ubah = True

        if ubah:
            _simpan(data)

    for t, terlewat in jatuh_tempo:
        eksekusi(app, t, terlewat=terlewat)

    return len(jatuh_tempo)


def _loop(app, jeda):
    time.sleep(5)
    while True:
        try:
            tick(app)
        except Exception as error:   # penjadwal tidak boleh mati karena satu galat
            print(f"[Jadwal] galat: {error}", flush=True)
        time.sleep(jeda)


def mulai(app, jeda=CEK_DETIK):
    """Nyalakan penjadwal di thread latar (sekali saja)."""

    global _thread
    with _lock:
        if _thread is not None and _thread.is_alive():
            return _thread
        _thread = threading.Thread(target=_loop, args=(app, jeda), daemon=True, name="clay-jadwal")
        _thread.start()
    print("[Jadwal] Penjadwal aktif.", flush=True)
    return _thread


# ------------------------------------------------------------ tool untuk model

def jadwal_buat(
    judul="", isi="", jenis="pengingat", ulang="sekali", jam=None,
    tanggal=None, menit_lagi=None, hari=None, interval_menit=None, **_lain,
):
    # **_lain: argumen tak dikenal dari model diabaikan, bukan menggagalkan panggilan.
    hasil = buat_tugas(
        judul=judul, isi=isi, jenis=jenis, ulang=ulang, jam=jam, tanggal=tanggal,
        menit_lagi=menit_lagi, hari=hari, interval_menit=interval_menit,
    )
    if hasil.get("success"):
        return {
            "success": True,
            "id": hasil["tugas"]["id"],
            "pesan": hasil["pesan"],
            "catatan": "Tugas hanya berjalan selama server CLAY menyala.",
        }
    return hasil


def jadwal_lihat(**_lain):
    sekarang = _now()
    tugas = daftar_tugas(_user_aktif())
    return {
        "success": True,
        "sekarang": format_waktu(sekarang),
        "jumlah": len(tugas),
        "tugas": [
            {
                "id": t["id"],
                "judul": t["judul"],
                "jenis": t["jenis"],
                "aktif": t["aktif"],
                "jadwal": deskripsi_jadwal(t),
            }
            for t in tugas[:30]
        ],
    }


def jadwal_hapus(id_atau_judul="", **_lain):
    return hapus_tugas(id_atau_judul)


JADWAL_TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "jadwal_buat",
            "description": (
                "Membuat tugas terjadwal: pengingat, ringkasan pagi, pemeriksaan proyek rutin, "
                "atau perintah yang dikerjakan CLAY sendiri pada waktu tertentu. Gunakan kalau "
                "pengguna minta 'ingatkan aku...', 'tiap pagi ...', 'setiap Senin ...', dst. "
                "JANGAN menghitung tanggal sendiri: pakai menit_lagi untuk 'X menit/jam lagi', "
                "atau jam (HH:MM) untuk 'jam 7 malam' (otomatis hari ini atau besok). "
                "Panggil jadwal_lihat dulu kalau perlu tahu jam sekarang. "
                "jenis: 'pengingat' (tampilkan isi), 'ringkasan' (ringkasan pagi), "
                "'periksa' (cek sintaks proyek; isi = potongan judul proyek, boleh kosong), "
                "'ai' (CLAY mengerjakan perintah di isi, hanya dengan tool baca: cari web, hitung; "
                "tidak bisa menulis file/kirim email). "
                "ulang: 'sekali', 'harian', 'mingguan', 'interval'."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "judul": {"type": "string", "description": "Judul singkat tugas."},
                    "isi": {
                        "type": "string",
                        "description": "Teks pengingat, atau perintah untuk jenis 'ai'.",
                    },
                    "jenis": {"type": "string", "enum": list(JENIS)},
                    "ulang": {"type": "string", "enum": list(ULANG)},
                    "jam": {"type": "string", "description": "Format HH:MM (24 jam), mis. '19:30'."},
                    "tanggal": {
                        "type": "string",
                        "description": "YYYY-MM-DD, hanya untuk 'sekali' bila bukan hari ini/besok.",
                    },
                    "menit_lagi": {"type": "integer", "description": "Untuk 'sekali': berapa menit dari sekarang."},
                    "hari": {"type": "string", "description": "Untuk 'mingguan', mis. 'senin,kamis'."},
                    "interval_menit": {"type": "integer", "description": "Untuk 'interval': tiap berapa menit."},
                },
                "required": ["judul", "ulang"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "jadwal_lihat",
            "description": (
                "Melihat semua tugas terjadwal beserta jam sekarang. Gunakan saat pengguna "
                "bertanya jadwal/pengingatnya, atau sebelum menghapus tugas."
            ),
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "jadwal_hapus",
            "description": "Menghapus satu tugas terjadwal lewat id atau potongan judulnya.",
            "parameters": {
                "type": "object",
                "properties": {
                    "id_atau_judul": {"type": "string", "description": "Id tugas atau potongan judul."},
                },
                "required": ["id_atau_judul"],
            },
        },
    },
]

JADWAL_TOOL_FUNCTIONS = {
    "jadwal_buat": jadwal_buat,
    "jadwal_lihat": jadwal_lihat,
    "jadwal_hapus": jadwal_hapus,
}