"""
Test pesan pemulihan saat putaran tool habis (project.ringkasan_kegagalan)
dan pencatatan file/kendala di loop brain.think(). Hanya memakai pustaka
standar (jalan dengan pytest maupun `python -m unittest`).
"""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import project as P  # noqa: E402


def _tulis_rencana(root, langkah, tujuan="Bikin inventaris"):
    with open(os.path.join(root, P.PLAN_NAME), "w", encoding="utf-8") as f:
        json.dump({"tujuan": tujuan, "langkah": langkah}, f)


class RingkasanKegagalanTest(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_tanpa_rencana_dan_tanpa_file(self):
        teks = P.ringkasan_kegagalan(self.root, {}, 24)
        self.assertIn("24 putaran", teks)
        self.assertIn("lebih kecil dan spesifik", teks)
        self.assertNotIn("lanjutkan", teks)

    def test_rencana_sebagian_selesai(self):
        _tulis_rencana(self.root, [
            {"nomor": 1, "teks": "Buat ItemData", "status": "selesai"},
            {"nomor": 2, "teks": "Buat InventoryService", "status": "sedang"},
            {"nomor": 3, "teks": "Buat ServerScript", "status": "belum"},
        ])
        teks = P.ringkasan_kegagalan(
            self.root, {"ItemData.lua": False, "InventoryService.lua": True}, 24, "old_str tidak ditemukan"
        )
        self.assertIn("1/3 langkah selesai", teks)
        self.assertIn("[x] 1. Buat ItemData", teks)
        self.assertIn("Langkah berikutnya: nomor 2", teks)
        self.assertIn("- ItemData.lua", teks)
        self.assertIn("InventoryService.lua  (pemeriksaan sintaks", teks)
        self.assertIn("Kendala terakhir: old_str tidak ditemukan", teks)
        self.assertIn('"lanjutkan"', teks)

    def test_semua_langkah_selesai(self):
        _tulis_rencana(self.root, [
            {"nomor": 1, "teks": "A", "status": "selesai"},
            {"nomor": 2, "teks": "B", "status": "batal"},
        ])
        teks = P.ringkasan_kegagalan(self.root, {}, 24)
        self.assertIn("Semua 2 langkah", teks)
        self.assertIn("ringkas hasilnya", teks)
        self.assertNotIn("Langkah berikutnya", teks)

    def test_file_tanpa_rencana(self):
        teks = P.ringkasan_kegagalan(self.root, {"a.lua": False}, 24)
        self.assertIn("- a.lua", teks)
        self.assertIn('"lanjutkan"', teks)

    def test_daftar_file_dipotong(self):
        files = {f"f{i}.lua": False for i in range(13)}
        teks = P.ringkasan_kegagalan(self.root, files, 24)
        self.assertIn("dan 3 file lain", teks)
        self.assertNotIn("f12.lua", teks)

    def test_root_kosong_tidak_error(self):
        self.assertIn("CLAY sudah bekerja", P.ringkasan_kegagalan(None, None, 0))


class ProjectPlanTanpaActionTest(unittest.TestCase):
    """Model kadang lupa mengisi action; project_plan menebaknya."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        P.set_project_root(self.root)
        self.addCleanup(P.set_project_root, None)
        self.addCleanup(self._tmp.cleanup)

    def test_schema_tidak_mewajibkan_action(self):
        skema = next(
            t for t in P.PROJECT_TOOL_SCHEMAS
            if t["function"]["name"] == "project_plan"
        )
        self.assertNotIn("action", skema["function"]["parameters"].get("required", []))

    def test_pembaruan_tanpa_action_jadi_perbarui(self):
        P.project_plan(action="buat", tujuan="T", langkah=["a", "b"])
        r = P.project_plan(pembaruan=[{"nomor": 1, "status": "selesai"}])
        self.assertTrue(r["success"])
        self.assertEqual(r["ringkasan"], "1/2 selesai")

    def test_nomor_dan_status_tanpa_action(self):
        P.project_plan(action="buat", tujuan="T", langkah=["a", "b"])
        r = P.project_plan(nomor=2, status="sedang")
        self.assertTrue(r["success"])
        self.assertIn("[~] 2.", r["rencana"])

    def test_langkah_tanpa_action_buat_lalu_tambah(self):
        r = P.project_plan(tujuan="T", langkah=["a"])
        self.assertEqual(r["ringkasan"], "0/1 selesai")
        r = P.project_plan(langkah=["b"])
        self.assertEqual(r["ringkasan"], "0/2 selesai")

    def test_tanpa_apa_apa_jadi_lihat(self):
        r = P.project_plan()
        self.assertTrue(r["success"])
        self.assertIsNone(r["rencana"])


class TeksMiripPanggilanToolTest(unittest.TestCase):
    """Panggilan tool yang ditulis sebagai teks tidak boleh jadi jawaban akhir."""

    @classmethod
    def setUpClass(cls):
        from src import brain
        cls.brain = brain

    def test_json_array_path_content_terdeteksi(self):
        teks = '[{"content": "print(1)\\n", "path": "src/ui.py"}]'
        self.assertTrue(self.brain._mirip_panggilan_tool_teks(teks))

    def test_didahului_kalimat_pengantar_terdeteksi(self):
        teks = 'Berikut file terakhir:\n[{"content": "x = 1", "path": "a.py"}]'
        self.assertTrue(self.brain._mirip_panggilan_tool_teks(teks))

    def test_bentuk_riwayat_terdeteksi(self):
        self.assertTrue(self.brain._mirip_panggilan_tool_teks(
            '[Memanggil alat project_write dengan argumen {"path": "a"}]'
        ))

    def test_jawaban_biasa_tidak_terdeteksi(self):
        self.assertFalse(self.brain._mirip_panggilan_tool_teks(""))
        self.assertFalse(self.brain._mirip_panggilan_tool_teks(
            "Sistem inventaris sudah jadi: items.py, inventory.py, dan ui.py."
        ))
        self.assertFalse(self.brain._mirip_panggilan_tool_teks(
            'Gunakan {"path": "a.py"} sebagai contoh.'
        ))

    def test_catatan_riwayat_gemini_mengizinkan_tool_lanjutan(self):
        msgs = [
            {"role": "user", "content": "buat"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "1", "type": "function",
                 "function": {"name": "project_write", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "1", "content": "{}"},
        ]
        hasil = self.brain._ratakan_riwayat_tools(msgs)
        self.assertIn("JANGAN menulis panggilan alat sebagai teks", hasil[-1]["content"])


class SelamatkanTeksPanggilanToolTest(unittest.TestCase):
    """Panggilan tool yang ditulis sebagai teks dibaca lalu dijalankan."""

    @classmethod
    def setUpClass(cls):
        from src import brain
        cls.brain = brain
        cls.valid = {"project_write": 1, "project_edit": 1, "project_plan": 1}

    def _urai(self, teks):
        return [
            (c.function.name, json.loads(c.function.arguments))
            for c in self.brain._parse_panggilan_teks(teks, self.valid)
        ]

    def test_bentuk_memanggil_alat(self):
        teks = (
            '[Memanggil alat project_write dengan argumen '
            '{"path": "a.lua", "content": "print(1)"}]'
        )
        self.assertEqual(
            self._urai(teks),
            [("project_write", {"path": "a.lua", "content": "print(1)"})],
        )

    def test_json_array_dua_file(self):
        teks = (
            'Berikut:\n[{"path": "a.lua", "content": "x"}, '
            '{"path": "b.lua", "content": "y"}]'
        )
        self.assertEqual(
            [n for n, _ in self._urai(teks)], ["project_write", "project_write"]
        )

    def test_json_edit(self):
        teks = '{"path": "a.lua", "old_str": "x", "new_str": "y"}'
        self.assertEqual(self._urai(teks)[0][0], "project_edit")

    def test_tool_tidak_dikenal_atau_json_rusak_diabaikan(self):
        self.assertEqual(self._urai('[Memanggil alat hapus_semua dengan argumen {}]'), [])
        self.assertEqual(self._urai('[{"path": "a.lua", "content": "x'), [])
        self.assertEqual(self._urai('[{"nama": "a"}]'), [])

    def test_riwayat_gemini_tidak_lagi_berbentuk_json_panggilan(self):
        msgs = [
            {"role": "user", "content": "buat"},
            {"role": "assistant", "content": "", "tool_calls": [
                {"id": "1", "type": "function", "function": {
                    "name": "project_write",
                    "arguments": json.dumps({"path": "m/Item.lua", "content": "local x = 1\n" * 40}),
                }}]},
            {"role": "tool", "tool_call_id": "1", "content": "{}"},
        ]
        teks = self.brain._ratakan_riwayat_tools(msgs)[1]["content"]
        self.assertIn("m/Item.lua", teks)
        self.assertIn("local x = 1", teks)
        self.assertNotIn('"path"', teks)
        self.assertNotIn("[Memanggil alat", teks)
        self.assertTrue(self.brain._mirip_panggilan_tool_teks(teks))


if __name__ == "__main__":
    unittest.main()