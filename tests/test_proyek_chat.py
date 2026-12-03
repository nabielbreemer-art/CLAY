"""
Test mode proyek CLAY:
  * saklar CLAY_PROYEK_FILE (bawaan ON: kartu file/ZIP; OFF: kode dijawab di chat)
  * lokasi penyimpanan proyek BARU di luar folder CLAY + pembersihan otomatis
  * jawaban chat biasa (aturan kode, panjang jawaban, input panjang)
Tanpa jaringan: panggilan model diganti tiruan.
"""

import os
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import project as proj  # noqa: E402


class SaklarTest(unittest.TestCase):

    def test_bawaan_menyala(self):
        with mock.patch.dict(os.environ):
            os.environ.pop("CLAY_PROYEK_FILE", None)
            self.assertTrue(proj.proyek_file_aktif())

    def test_nilai_mematikan(self):
        for v in ("off", "OFF", "0", "false", "no", " tidak "):
            with mock.patch.dict(os.environ, {"CLAY_PROYEK_FILE": v}):
                self.assertFalse(proj.proyek_file_aktif(), v)

    def test_nilai_lain_tetap_menyala(self):
        for v in ("on", "1", "true", "", "entahlah"):
            with mock.patch.dict(os.environ, {"CLAY_PROYEK_FILE": v}):
                self.assertTrue(proj.proyek_file_aktif(), v)


class LokasiProyekTest(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dasar = self.tmp.name
        self.lama = os.path.join(self.dasar, "CLAY", "workspace", "projects")
        self.temp_sistem = os.path.join(self.dasar, "TEMP")
        os.makedirs(self.temp_sistem)

        self._p1 = mock.patch.object(proj, "PROJECTS_ROOT", self.lama)
        self._p2 = mock.patch.object(tempfile, "gettempdir", lambda: self.temp_sistem)
        self._env = mock.patch.dict(os.environ)
        self._p1.start(); self._p2.start(); self._env.start()
        os.environ.pop("CLAY_WORKSPACE_DIR", None)
        os.environ.pop("CLAY_PROYEK_HARI", None)

    def tearDown(self):
        self._env.stop(); self._p2.stop(); self._p1.stop()
        self.tmp.cleanup()

    def test_proyek_baru_di_luar_folder_clay(self):
        d = proj.project_dir(1, 7)
        self.assertEqual(d, os.path.join(self.temp_sistem, "CLAY_proyek", "u1", "c7"))
        self.assertFalse(d.startswith(os.path.join(self.dasar, "CLAY")))

    def test_proyek_lama_tetap_di_tempatnya(self):
        os.makedirs(os.path.join(self.lama, "u1", "c3"))
        self.assertEqual(proj.project_dir(1, 3), os.path.join(self.lama, "u1", "c3"))
        self.assertTrue(proj.project_dir(1, 4).startswith(self.temp_sistem))

    def test_lokasi_pilihan_sendiri(self):
        pilihan = os.path.join(self.dasar, "HasilCLAY")
        os.environ["CLAY_WORKSPACE_DIR"] = pilihan
        self.assertEqual(proj.project_dir(2, 9), os.path.join(pilihan, "u2", "c9"))

    def _buat(self, akar, u, c, umur_hari):
        d = os.path.join(akar, u, c)
        os.makedirs(os.path.join(d, "src"))
        f = os.path.join(d, "src", "a.py")
        with open(f, "w", encoding="utf-8") as fh:
            fh.write("x = 1\n")
        t = time.time() - umur_hari * 86400
        os.utime(f, (t, t)); os.utime(os.path.join(d, "src"), (t, t)); os.utime(d, (t, t))
        return d

    def test_bersihkan_hanya_yang_lama(self):
        akar = proj.projects_root_baru()
        lama_ = self._buat(akar, "u1", "c1", 20)
        baru_ = self._buat(akar, "u1", "c2", 2)
        asing = os.path.join(akar, "dokumen_penting")
        os.makedirs(asing)

        self.assertEqual(proj.bersihkan_proyek_lama(), 1)
        self.assertFalse(os.path.exists(lama_))
        self.assertTrue(os.path.exists(baru_))
        self.assertTrue(os.path.exists(asing))           # nama bukan u<angka>/c<angka>: aman

    def test_file_yang_baru_diubah_menahan_penghapusan(self):
        akar = proj.projects_root_baru()
        d = self._buat(akar, "u1", "c1", 20)
        with open(os.path.join(d, "src", "baru.py"), "w", encoding="utf-8") as fh:
            fh.write("y = 2\n")                                          # diubah baru saja
        self.assertEqual(proj.bersihkan_proyek_lama(), 0)
        self.assertTrue(os.path.exists(d))

    def test_batas_hari_bisa_diatur_dan_nol_berarti_jangan_hapus(self):
        akar = proj.projects_root_baru()
        d = self._buat(akar, "u1", "c1", 20)
        os.environ["CLAY_PROYEK_HARI"] = "0"
        self.assertEqual(proj.bersihkan_proyek_lama(), 0)
        os.environ["CLAY_PROYEK_HARI"] = "30"
        self.assertEqual(proj.bersihkan_proyek_lama(), 0)
        os.environ["CLAY_PROYEK_HARI"] = "10"
        self.assertEqual(proj.bersihkan_proyek_lama(), 1)
        self.assertFalse(os.path.exists(d))

    def test_folder_pilihan_sendiri_tidak_pernah_dibersihkan(self):
        pilihan = os.path.join(self.dasar, "HasilCLAY")
        os.environ["CLAY_WORKSPACE_DIR"] = pilihan
        d = self._buat(pilihan, "u1", "c1", 400)
        self.assertEqual(proj.bersihkan_proyek_lama(), 0)
        self.assertTrue(os.path.exists(d))

    def test_workspace_lama_tidak_pernah_dibersihkan(self):
        d = self._buat(self.lama, "u1", "c1", 400)
        self.assertEqual(proj.bersihkan_proyek_lama(), 0)
        self.assertTrue(os.path.exists(d))

    def test_tanpa_folder_tidak_error(self):
        self.assertEqual(proj.bersihkan_proyek_lama(), 0)


class JawabanChatTest(unittest.TestCase):
    """think() di chat biasa: aturan kode, panjang jawaban, panjang input."""

    def _jalankan(self, teks, proyek_file="off", **kw):
        from src import brain

        tangkap = {}

        def palsu(messages, tools=None, **k):
            tangkap["sistem"] = messages[0]["content"]
            tangkap["user"] = messages[-1]["content"]
            tangkap["max_tokens"] = k.get("max_tokens")
            msg = types.SimpleNamespace(content="Siap.", tool_calls=None)
            usage = types.SimpleNamespace(total_tokens=1, prompt_tokens=1, completion_tokens=0)
            return types.SimpleNamespace(
                choices=[types.SimpleNamespace(message=msg, finish_reason="stop")], usage=usage
            ), False

        with mock.patch.dict(os.environ, {"CLAY_PROYEK_FILE": proyek_file}), \
             mock.patch.object(brain, "create_chat_completion", palsu), \
             mock.patch.object(brain, "extract_profile_memories", mock.Mock(return_value=[])), \
             mock.patch.object(brain, "answer_profile_question", mock.Mock(return_value=None)), \
             mock.patch.object(brain, "run_post_response_learning", mock.Mock()), \
             mock.patch.object(brain, "_save_turn", mock.Mock()), \
             mock.patch.object(brain, "build_memory_context", mock.Mock(return_value="")), \
             mock.patch.object(brain, "build_conversation_context", mock.Mock(return_value="")):
            brain.think(teks, ui_language="id-ID", user_email="o@x", **kw)
        return tangkap

    def test_saklar_off_memuat_aturan_kode(self):
        t = self._jalankan("halo", proyek_file="off")
        self.assertIn("ATURAN KODE DI CHAT", t["sistem"])
        self.assertEqual(t["max_tokens"], 2048)

    def test_saklar_on_tidak_memasang_aturan_yang_melarang_file(self):
        t = self._jalankan("halo", proyek_file="on")
        self.assertNotIn("ATURAN KODE DI CHAT", t["sistem"])

    def test_minta_proyek_jawaban_lebih_panjang(self):
        for mode in ("on", "off"):
            t = self._jalankan("buatkan website portofolio lengkap, kirim per file", proyek_file=mode)
            self.assertEqual(t["max_tokens"], 4096, mode)

    def test_tugas_terjadwal_tanpa_aturan_kode(self):
        t = self._jalankan("cari kabar X", proyek_file="off", terjadwal=True)
        self.assertNotIn("ATURAN KODE DI CHAT", t["sistem"])

    def test_input_panjang_tidak_dipotong_di_4000(self):
        panjang = "def f():\n    return 1\n" * 400        # ~8800 karakter
        t = self._jalankan("perbaiki kode ini:\n" + panjang)
        self.assertGreater(len(t["user"]), 8000)


if __name__ == "__main__":
    unittest.main()