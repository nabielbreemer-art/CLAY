"""
Test penjadwal CLAY (src/scheduler.py): membuat tugas, menghitung waktu jalan,
tick() yang menjalankan tugas jatuh tempo, notifikasi, dan tool untuk model.
Hanya pustaka standar (jalan dengan pytest maupun `python -m unittest`);
tidak ada panggilan jaringan, jam diganti jam palsu.
"""

import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import scheduler as S  # noqa: E402

# Kamis, 26 November 2026, 10:00
SEKARANG = datetime(2026, 11, 26, 10, 0, 0)


class Dasar(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._path = mock.patch.object(S, "JADWAL_PATH", os.path.join(self._tmp.name, "jadwal.json"))
        self._path.start()
        self.jam = [SEKARANG]
        self._now = mock.patch.object(S, "_now", lambda: self.jam[0])
        self._now.start()

    def tearDown(self):
        self._now.stop()
        self._path.stop()
        self._tmp.cleanup()

    def maju(self, **kw):
        self.jam[0] = self.jam[0] + timedelta(**kw)

    def buat(self, **kw):
        hasil = S.buat_tugas(user_id=1, **kw)
        self.assertTrue(hasil["success"], hasil)
        return hasil["tugas"]


class ParsingTest(unittest.TestCase):

    def test_jam(self):
        self.assertEqual(S._parse_jam("7"), (7, 0))
        self.assertEqual(S._parse_jam("07:30"), (7, 30))
        self.assertEqual(S._parse_jam("19.45"), (19, 45))
        self.assertEqual(S._parse_jam("pukul 6:05"), (6, 5))
        self.assertIsNone(S._parse_jam("24:00"))
        self.assertIsNone(S._parse_jam("12:60"))
        self.assertIsNone(S._parse_jam("pagi"))
        self.assertIsNone(S._parse_jam(None))

    def test_hari(self):
        self.assertEqual(S._parse_hari("senin, kamis"), [0, 3])
        self.assertEqual(S._parse_hari("Jumat dan Sabtu"), [4, 5])
        self.assertEqual(S._parse_hari(["rabu", 0]), [0, 2])
        self.assertEqual(S._parse_hari("ahad"), [6])
        self.assertIsNone(S._parse_hari("harihari"))
        self.assertIsNone(S._parse_hari(""))
        self.assertIsNone(S._parse_hari(9))


class BuatTugasTest(Dasar):

    def test_sekali_menit_lagi(self):
        t = self.buat(judul="Minum", ulang="sekali", menit_lagi=30)
        self.assertEqual(t["next_run"], "2026-11-26T10:30:00")
        self.assertEqual(t["isi"], "Minum")        # isi pengingat default = judul

    def test_sekali_jam_hari_ini_atau_besok(self):
        self.assertEqual(self.buat(judul="a", ulang="sekali", jam="19:00")["next_run"], "2026-11-26T19:00:00")
        self.assertEqual(self.buat(judul="b", ulang="sekali", jam="07:00")["next_run"], "2026-11-27T07:00:00")

    def test_sekali_tanggal(self):
        t = self.buat(judul="a", ulang="sekali", jam="08:00", tanggal="2026-12-01")
        self.assertEqual(t["next_run"], "2026-12-01T08:00:00")

    def test_sekali_tanggal_lewat_ditolak(self):
        h = S.buat_tugas(judul="a", ulang="sekali", jam="08:00", tanggal="2026-11-01")
        self.assertFalse(h["success"])
        self.assertIn("lewat", h["error"])

    def test_sekali_tanpa_waktu_ditolak(self):
        self.assertFalse(S.buat_tugas(judul="a", ulang="sekali")["success"])
        self.assertFalse(S.buat_tugas(judul="a", ulang="sekali", menit_lagi="abc")["success"])
        self.assertFalse(S.buat_tugas(judul="a", ulang="sekali", menit_lagi=0)["success"])

    def test_harian(self):
        self.assertEqual(self.buat(judul="a", ulang="harian", jam="07:00")["next_run"], "2026-11-27T07:00:00")
        self.assertEqual(self.buat(judul="b", ulang="harian", jam="21:00")["next_run"], "2026-11-26T21:00:00")

    def test_harian_tanpa_jam_ditolak(self):
        self.assertFalse(S.buat_tugas(judul="a", ulang="harian")["success"])

    def test_mingguan(self):
        # 26 Nov 2026 = Kamis. Senin berikutnya = 30 Nov.
        t = self.buat(judul="a", ulang="mingguan", jam="09:00", hari="senin")
        self.assertEqual(t["next_run"], "2026-11-30T09:00:00")
        # Kamis jam 15:00 -> hari ini
        t = self.buat(judul="b", ulang="mingguan", jam="15:00", hari="kamis")
        self.assertEqual(t["next_run"], "2026-11-26T15:00:00")
        # Kamis jam 09:00 sudah lewat -> Kamis depan
        t = self.buat(judul="c", ulang="mingguan", jam="09:00", hari="kamis")
        self.assertEqual(t["next_run"], "2026-12-03T09:00:00")

    def test_mingguan_butuh_hari(self):
        self.assertFalse(S.buat_tugas(judul="a", ulang="mingguan", jam="09:00")["success"])
        self.assertFalse(S.buat_tugas(judul="a", ulang="mingguan", jam="09:00", hari="xyz")["success"])

    def test_interval_dan_batas_minimal(self):
        t = self.buat(judul="a", ulang="interval", interval_menit=15)
        self.assertEqual(t["next_run"], "2026-11-26T10:15:00")
        self.assertFalse(S.buat_tugas(judul="a", ulang="interval", interval_menit=1)["success"])
        self.assertFalse(S.buat_tugas(judul="a", ulang="interval")["success"])
        self.assertFalse(S.buat_tugas(judul="a", ulang="interval", interval_menit=99999)["success"])
        # tugas AI lebih ketat: minimal 30 menit
        self.assertFalse(S.buat_tugas(judul="a", isi="cari", jenis="ai", ulang="interval", interval_menit=10)["success"])
        self.assertTrue(S.buat_tugas(judul="a", isi="cari", jenis="ai", ulang="interval", interval_menit=30)["success"])

    def test_validasi_dasar(self):
        self.assertFalse(S.buat_tugas(judul="", ulang="sekali", menit_lagi=5)["success"])
        self.assertFalse(S.buat_tugas(judul="a", jenis="aneh", menit_lagi=5)["success"])
        self.assertFalse(S.buat_tugas(judul="a", ulang="aneh")["success"])
        self.assertFalse(S.buat_tugas(judul="a", jenis="ai", ulang="sekali", menit_lagi=5)["success"])  # ai tanpa isi
        self.assertFalse(S.buat_tugas(judul="a", isi="x" * 3000, ulang="sekali", menit_lagi=5)["success"])

    def test_judul_bawaan_ringkasan_dan_periksa(self):
        self.assertEqual(self.buat(judul="", jenis="ringkasan", ulang="harian", jam="07:00")["judul"], "Ringkasan pagi")
        self.assertEqual(self.buat(judul="", jenis="periksa", ulang="harian", jam="07:00")["judul"], "Pemeriksaan proyek")

    def test_batas_jumlah_tugas(self):
        with mock.patch.object(S, "MAX_TUGAS", 2):
            self.buat(judul="a", ulang="sekali", menit_lagi=5)
            self.buat(judul="b", ulang="sekali", menit_lagi=5)
            h = S.buat_tugas(judul="c", ulang="sekali", menit_lagi=5)
            self.assertFalse(h["success"])

    def test_tersimpan_ke_disk(self):
        t = self.buat(judul="a", ulang="harian", jam="07:00")
        self.assertEqual([x["id"] for x in S.daftar_tugas(1)], [t["id"]])


class KelolaTest(Dasar):

    def test_hapus_lewat_id_dan_judul(self):
        a = self.buat(judul="Kirim laporan", ulang="sekali", menit_lagi=5)
        self.buat(judul="Minum obat", ulang="sekali", menit_lagi=5)
        self.assertTrue(S.hapus_tugas("laporan")["success"])
        self.assertEqual(len(S.daftar_tugas(1)), 1)
        self.assertFalse(S.hapus_tugas(a["id"])["success"])      # sudah terhapus
        self.assertFalse(S.hapus_tugas("")["success"])

    def test_hapus_judul_ambigu(self):
        self.buat(judul="Cek A", ulang="sekali", menit_lagi=5)
        self.buat(judul="Cek B", ulang="sekali", menit_lagi=5)
        h = S.hapus_tugas("cek")
        self.assertFalse(h["success"])
        self.assertIn("beberapa", h["error"])
        self.assertEqual(len(S.daftar_tugas(1)), 2)

    def test_jeda_dan_aktifkan(self):
        t = self.buat(judul="a", ulang="harian", jam="07:00")
        self.assertTrue(S.ubah_aktif(t["id"], False)["success"])
        self.maju(days=3)
        h = S.ubah_aktif(t["id"], True)          # next_run dihitung ulang dari sekarang
        self.assertTrue(h["success"])
        self.assertEqual(h["tugas"]["next_run"], "2026-11-30T07:00:00")

    def test_sekali_yang_lewat_tidak_bisa_diaktifkan(self):
        t = self.buat(judul="a", ulang="sekali", menit_lagi=5)
        S.ubah_aktif(t["id"], False)
        self.maju(hours=1)
        self.assertFalse(S.ubah_aktif(t["id"], True)["success"])

    def test_file_rusak_tidak_menghilangkan_diam_diam(self):
        with open(S.JADWAL_PATH, "w", encoding="utf-8") as f:
            f.write("{bukan json")
        self.assertEqual(S.daftar_tugas(), [])
        self.assertTrue(os.path.exists(S.JADWAL_PATH + ".rusak"))
        self.buat(judul="a", ulang="sekali", menit_lagi=5)        # tetap bisa dipakai lagi


class TickTest(Dasar):

    def test_belum_jatuh_tempo_tidak_jalan(self):
        self.buat(judul="a", ulang="sekali", menit_lagi=30)
        self.maju(minutes=29)
        self.assertEqual(S.tick(None), 0)
        self.assertEqual(S.daftar_notifikasi(), [])

    def test_pengingat_sekali_jadi_notifikasi_lalu_nonaktif(self):
        t = self.buat(judul="Kirim laporan", isi="Kirim laporan ke Budi", ulang="sekali", menit_lagi=30)
        self.maju(minutes=30)
        self.assertEqual(S.tick(None), 1)

        n = S.daftar_notifikasi()
        self.assertEqual(len(n), 1)
        self.assertEqual((n[0]["judul"], n[0]["isi"], n[0]["jenis"]), ("Kirim laporan", "Kirim laporan ke Budi", "pengingat"))
        self.assertFalse(n[0]["terlewat"])

        saved = S.daftar_tugas(1)[0]
        self.assertFalse(saved["aktif"])
        self.assertIsNone(saved["next_run"])
        self.assertEqual(saved["jumlah_jalan"], 1)

        self.assertEqual(S.tick(None), 0)       # tidak terpicu dua kali
        self.assertEqual(len(S.daftar_notifikasi()), 1)

    def test_sekali_terlewat_tetap_tampil_dengan_tanda(self):
        self.buat(judul="a", ulang="sekali", menit_lagi=30)
        self.maju(hours=5)                       # server mati 5 jam
        self.assertEqual(S.tick(None), 1)
        self.assertTrue(S.daftar_notifikasi()[0]["terlewat"])

    def test_harian_maju_ke_besok(self):
        self.buat(judul="a", ulang="harian", jam="11:00")
        self.maju(hours=1)
        self.assertEqual(S.tick(None), 1)
        self.assertEqual(S.daftar_tugas(1)[0]["next_run"], "2026-11-27T11:00:00")
        self.assertTrue(S.daftar_tugas(1)[0]["aktif"])

    def test_harian_terlewat_lebih_dari_3_jam_dilewati(self):
        self.buat(judul="a", ulang="harian", jam="11:00")
        self.maju(hours=1 + 4)                   # komputer baru nyala 4 jam setelah jadwal
        self.assertEqual(S.tick(None), 0)
        self.assertEqual(S.daftar_notifikasi(), [])
        self.assertEqual(S.daftar_tugas(1)[0]["next_run"], "2026-11-27T11:00:00")

    def test_harian_terlewat_kurang_dari_3_jam_tetap_jalan(self):
        self.buat(judul="a", ulang="harian", jam="11:00")
        self.maju(hours=1, minutes=45)
        self.assertEqual(S.tick(None), 1)
        self.assertTrue(S.daftar_notifikasi()[0]["terlewat"])

    def test_mingguan(self):
        self.buat(judul="a", ulang="mingguan", jam="10:30", hari="kamis")
        self.maju(minutes=30)
        self.assertEqual(S.tick(None), 1)
        self.assertEqual(S.daftar_tugas(1)[0]["next_run"], "2026-12-03T10:30:00")

    def test_interval(self):
        self.buat(judul="a", ulang="interval", interval_menit=10 if False else 15)
        self.maju(minutes=15)
        self.assertEqual(S.tick(None), 1)
        self.assertEqual(S.daftar_tugas(1)[0]["next_run"], "2026-11-26T10:30:00")

    def test_tugas_nonaktif_tidak_jalan(self):
        t = self.buat(judul="a", ulang="sekali", menit_lagi=5)
        S.ubah_aktif(t["id"], False)
        self.maju(minutes=10)
        self.assertEqual(S.tick(None), 0)

    def test_tugas_ai_dijalankan_dan_hasilnya_jadi_notifikasi(self):
        self.buat(judul="Kabar", isi="cari kabar X", jenis="ai", ulang="sekali", menit_lagi=5)
        self.maju(minutes=5)
        with mock.patch.object(S, "_jalankan_ai", return_value="Hasil: tidak ada kabar baru."):
            S.tick(None)
        n = S.daftar_notifikasi()[0]
        self.assertEqual((n["jenis"], n["isi"]), ("ai", "Hasil: tidak ada kabar baru."))

    def test_tugas_error_jadi_notifikasi_galat_dan_tidak_mengulang(self):
        self.buat(judul="Kabar", isi="cari kabar X", jenis="ai", ulang="harian", jam="10:05")
        self.maju(minutes=5)
        with mock.patch.object(S, "_jalankan_ai", side_effect=RuntimeError("koneksi putus")):
            self.assertEqual(S.tick(None), 1)
            self.assertEqual(S.tick(None), 0)                    # jadwal sudah maju, tidak diulang
        n = S.daftar_notifikasi()
        self.assertEqual(len(n), 1)
        self.assertEqual(n[0]["jenis"], "galat")
        self.assertIn("koneksi putus", n[0]["isi"])


class RingkasanTest(Dasar):

    def test_ringkasan_memuat_tanggal_dan_jadwal_hari_ini(self):
        self.buat(judul="Rapat tim", ulang="sekali", jam="14:00")
        self.buat(judul="Besok saja", ulang="sekali", jam="07:00")        # besok: tidak ikut
        teks = S._ringkasan_pagi(None, 1)
        self.assertIn("Kamis, 26 November 2026", teks)
        self.assertIn("14:00 - Rapat tim", teks)
        self.assertNotIn("Besok saja", teks)

    def test_ringkasan_kosong(self):
        self.assertIn("Tidak ada jadwal lain", S._ringkasan_pagi(None, 1))

    def test_ringkasan_lewat_tick(self):
        self.buat(judul="", jenis="ringkasan", ulang="harian", jam="10:01")
        self.maju(minutes=1)
        S.tick(None)
        n = S.daftar_notifikasi()[0]
        self.assertEqual(n["jenis"], "ringkasan")
        self.assertIn("Selamat pagi", n["isi"])


class NotifikasiTest(Dasar):

    def test_tandai_dibaca(self):
        a = S.tambah_notifikasi("A", "isi", user_id=1)
        S.tambah_notifikasi("B", "isi", user_id=1)
        self.assertEqual(S.tandai_dibaca(ids=[a["id"]]), 1)
        self.assertEqual([n["judul"] for n in S.daftar_notifikasi()], ["B"])
        self.assertEqual(S.tandai_dibaca(semua=True), 1)
        self.assertEqual(S.daftar_notifikasi(), [])

    def test_batas_jumlah(self):
        with mock.patch.object(S, "MAX_NOTIFIKASI", 3):
            for i in range(6):
                S.tambah_notifikasi(f"n{i}", "x", user_id=1)
        self.assertEqual([n["judul"] for n in S.daftar_notifikasi(False)], ["n3", "n4", "n5"])

    def test_yang_dibaca_dan_lama_dibuang(self):
        a = S.tambah_notifikasi("lama", "x", user_id=1)
        S.tandai_dibaca(ids=[a["id"]])
        self.maju(days=8)
        S.tandai_dibaca(semua=True)
        self.assertEqual(S.daftar_notifikasi(False), [])

    def test_hasil_dipotong(self):
        n = S.tambah_notifikasi("A", "x" * 10000, user_id=1)
        self.assertEqual(len(n["isi"]), S.MAX_HASIL)


class ToolModelTest(Dasar):

    def test_schema_dan_fungsi_sinkron(self):
        nama = {s["function"]["name"] for s in S.JADWAL_TOOL_SCHEMAS}
        self.assertEqual(nama, set(S.JADWAL_TOOL_FUNCTIONS))
        buat = next(s for s in S.JADWAL_TOOL_SCHEMAS if s["function"]["name"] == "jadwal_buat")
        self.assertEqual(buat["function"]["parameters"]["required"], ["judul", "ulang"])

    def test_jadwal_buat_lewat_tool(self):
        h = S.JADWAL_TOOL_FUNCTIONS["jadwal_buat"](
            judul="Kirim laporan", ulang="sekali", jam="19:00", argumen_asing="diabaikan")
        self.assertTrue(h["success"], h)
        self.assertIn("19:00", h["pesan"])
        self.assertEqual(len(S.daftar_tugas()), 1)

    def test_jadwal_buat_error_dikembalikan_bukan_dilempar(self):
        h = S.JADWAL_TOOL_FUNCTIONS["jadwal_buat"](judul="a", ulang="harian")
        self.assertFalse(h["success"])
        self.assertIn("jam", h["error"])

    def test_jadwal_lihat_memuat_jam_sekarang(self):
        self.buat(judul="a", ulang="harian", jam="07:00")
        h = S.JADWAL_TOOL_FUNCTIONS["jadwal_lihat"]()
        self.assertIn("Kamis, 26 November 2026 pukul 10:00", h["sekarang"])
        self.assertEqual(h["jumlah"], 1)

    def test_jadwal_hapus_lewat_tool(self):
        self.buat(judul="Kirim laporan", ulang="sekali", menit_lagi=5)
        self.assertTrue(S.JADWAL_TOOL_FUNCTIONS["jadwal_hapus"](id_atau_judul="laporan")["success"])


class JalankanAiTest(Dasar):
    """_jalankan_ai memanggil brain.think(terjadwal=True) -- brain diganti tiruan."""

    def test_memanggil_think_mode_terjadwal(self):
        import types
        panggilan = {}

        def think_palsu(teks, **kw):
            panggilan.update(kw, teks=teks)
            return "  jawaban  "

        brain = types.ModuleType("src.brain")
        brain.think = think_palsu
        models = types.ModuleType("src.models")
        models.owner_email = lambda: "owner@clay.local"

        class _Ctx:
            def __enter__(self): return self
            def __exit__(self, *a): return False

        app = types.SimpleNamespace(app_context=lambda: _Ctx())

        with mock.patch.dict(sys.modules, {"src.brain": brain, "src.models": models}):
            hasil = S._jalankan_ai(app, {"isi": "cari X", "user_id": 1})

        self.assertEqual(hasil, "jawaban")
        self.assertTrue(panggilan["terjadwal"])
        self.assertEqual(panggilan["teks"], "cari X")
        self.assertEqual(panggilan["user_email"], "owner@clay.local")


if __name__ == "__main__":
    unittest.main()