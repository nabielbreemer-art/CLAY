"""
Test percepatan CLAY: jawaban cepat "tampilkan rencana" tanpa model,
pemendekan riwayat tool lama, urutan provider untuk prompt besar, dan batas
riwayat chat. Hanya memakai pustaka standar (jalan dengan pytest maupun
`python -m unittest`); tidak ada panggilan jaringan.
"""

import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import project as P  # noqa: E402


def _tulis_rencana(root, langkah, tujuan="Bikin inventaris"):
    with open(os.path.join(root, P.PLAN_NAME), "w", encoding="utf-8") as f:
        json.dump({"tujuan": tujuan, "langkah": langkah}, f)


class JawabCepatRencanaTest(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        _tulis_rencana(self.root, [
            {"nomor": 1, "teks": "Buat ItemData", "status": "selesai"},
            {"nomor": 2, "teks": "Buat Inventory", "status": "sedang"},
            {"nomor": 3, "teks": "Buat UI", "status": "belum"},
        ])

    def tearDown(self):
        self._tmp.cleanup()

    def test_kalimat_yang_dijawab_cepat(self):
        for kalimat in (
            "tampilkan rencana",
            "Tampilkan rencananya dong",
            "lihat rencana kerja",
            "sudah sampai mana rencananya?",
            "show plan",
            "cek progres",
        ):
            with self.subTest(kalimat=kalimat):
                teks = P.jawab_cepat_proyek(self.root, kalimat)
                self.assertIsNotNone(teks)
                self.assertIn("1/3 langkah selesai", teks)
                self.assertIn("Buat Inventory", teks)
                self.assertIn("Langkah berikutnya: nomor 2", teks)

    def test_permintaan_kerja_tetap_ke_model(self):
        for kalimat in (
            "buat rencana baru untuk ui",
            "tampilkan rencana lalu kerjakan langkah 2",
            "lanjutkan rencana",
            "ubah rencana langkah 3",
            "tampilkan rencana dan perbaiki ui.py",
            "hapus rencana",
            "tampilkan semua file",
            "tampilkan ui.py",
            "halo",
            "",
        ):
            with self.subTest(kalimat=kalimat):
                self.assertIsNone(P.jawab_cepat_proyek(self.root, kalimat))

    def test_pesan_panjang_tidak_dijawab_cepat(self):
        panjang = "tampilkan rencana " + "x" * 100
        self.assertIsNone(P.jawab_cepat_proyek(self.root, panjang))

    def test_tanpa_rencana(self):
        os.remove(os.path.join(self.root, P.PLAN_NAME))
        teks = P.jawab_cepat_proyek(self.root, "tampilkan rencana")
        self.assertIn("Belum ada rencana", teks)

    def test_semua_selesai(self):
        _tulis_rencana(self.root, [
            {"nomor": 1, "teks": "A", "status": "selesai"},
            {"nomor": 2, "teks": "B", "status": "batal"},
        ])
        teks = P.jawab_cepat_proyek(self.root, "lihat rencana")
        self.assertIn("1/2 langkah selesai", teks)
        self.assertIn("Semua langkah sudah selesai", teks)
        self.assertNotIn("Langkah berikutnya", teks)

    def test_tanpa_root(self):
        self.assertIsNone(P.jawab_cepat_proyek(None, "tampilkan rencana"))


class RingkasRiwayatToolTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from src import brain
        cls.brain = brain

    def _pesan(self):
        besar = "x" * 10000
        msgs = [
            {"role": "system", "content": "S" * 5000},
            {"role": "user", "content": "U" * 5000},
        ]
        # 4 putaran lama + 1 putaran baru
        for i in range(5):
            msgs.append({"role": "assistant", "content": "", "tool_calls": [{
                "id": f"w{i}", "type": "function",
                "function": {"name": "project_write",
                             "arguments": json.dumps({"path": f"f{i}.py", "content": besar})},
            }, {
                "id": f"r{i}", "type": "function",
                "function": {"name": "project_read",
                             "arguments": json.dumps({"path": f"f{i}.py"})},
            }]})
            msgs.append({"role": "tool", "tool_call_id": f"w{i}",
                         "content": json.dumps({"success": True, "log": besar})})
            msgs.append({"role": "tool", "tool_call_id": f"r{i}",
                         "content": json.dumps({"success": True, "isi": besar})})
        return msgs

    def test_yang_lama_dipendekkan_yang_baru_utuh(self):
        msgs = self._pesan()
        hasil = self.brain._ringkas_riwayat_tools(msgs, penuh=3)

        self.assertEqual(len(hasil), len(msgs))
        # tiga pesan terakhir utuh
        self.assertEqual(hasil[-3:], msgs[-3:])
        # system dan user tidak disentuh
        self.assertEqual(hasil[0], msgs[0])
        self.assertEqual(hasil[1], msgs[1])

        # tool_call lama: isi file di argumen dipendekkan tapi JSON tetap sah
        lama = hasil[2]["tool_calls"][0]["function"]["arguments"]
        args = json.loads(lama)
        self.assertEqual(args["path"], "f0.py")
        self.assertLess(len(args["content"]), 3000)
        self.assertIn("dipotong dari riwayat", args["content"])

        # id dan struktur tetap sama
        self.assertEqual(hasil[2]["tool_calls"][0]["id"], "w0")
        self.assertEqual(hasil[3]["tool_call_id"], "w0")

    def test_project_read_diberi_batas_lebih_longgar(self):
        msgs = self._pesan()
        hasil = self.brain._ringkas_riwayat_tools(msgs, penuh=3)
        hasil_tulis = hasil[3]["content"]   # project_write lama
        hasil_baca = hasil[4]["content"]    # project_read lama
        self.assertLess(len(hasil_tulis), len(hasil_baca))
        self.assertLessEqual(len(hasil_tulis), self.brain.HASIL_TOOL_MAKS + 200)
        self.assertLessEqual(len(hasil_baca), self.brain.HASIL_READ_MAKS + 200)

    def test_daftar_asli_tidak_berubah(self):
        msgs = self._pesan()
        salinan = json.dumps(msgs, sort_keys=True)
        self.brain._ringkas_riwayat_tools(msgs, penuh=2)
        self.assertEqual(json.dumps(msgs, sort_keys=True), salinan)

    def test_jauh_lebih_kecil(self):
        msgs = self._pesan()
        sebelum = self.brain._ukuran_prompt(msgs)
        sesudah = self.brain._ukuran_prompt(
            self.brain._ringkas_riwayat_tools(msgs, penuh=3)
        )
        self.assertLess(sesudah, sebelum * 0.6)

    def test_pesan_pendek_tidak_berubah(self):
        msgs = [
            {"role": "system", "content": "s"},
            {"role": "user", "content": "u"},
            {"role": "assistant", "content": "", "tool_calls": [{
                "id": "1", "type": "function",
                "function": {"name": "project_tree", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "1", "content": '{"success": true}'},
        ]
        self.assertEqual(self.brain._ringkas_riwayat_tools(msgs, penuh=0), msgs)

    def test_argumen_bukan_json_dibiarkan(self):
        msgs = [
            {"role": "system", "content": "s"},
            {"role": "assistant", "content": "", "tool_calls": [{
                "id": "1", "type": "function",
                "function": {"name": "project_write", "arguments": "{rusak"}}]},
            {"role": "tool", "tool_call_id": "1", "content": "ok"},
            {"role": "user", "content": "u"},
        ]
        hasil = self.brain._ringkas_riwayat_tools(msgs, penuh=1)
        self.assertEqual(hasil[1]["tool_calls"][0]["function"]["arguments"], "{rusak")


class UrutanProviderPromptBesarTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        from src import brain
        cls.brain = brain

    def setUp(self):
        self.b = self.brain
        self.dipanggil = []
        self._asli = (
            self.b.FALLBACK_PROVIDERS, self.b.URUTAN_PROMPT_BESAR,
            self.b.client, self.b.gemini_client, self.b.AMBANG_PROMPT_BESAR,
            self.b.UJI_CADANGAN,
        )
        self.b.UJI_CADANGAN = False
        self.b.AMBANG_PROMPT_BESAR = 1000

    def tearDown(self):
        (self.b.FALLBACK_PROVIDERS, self.b.URUTAN_PROMPT_BESAR,
         self.b.client, self.b.gemini_client, self.b.AMBANG_PROMPT_BESAR,
         self.b.UJI_CADANGAN) = self._asli

    def _klien(self, nama, gagal=False):
        def buat(**kw):
            self.dipanggil.append(nama)
            if gagal:
                raise RuntimeError("gagal")
            return SimpleNamespace(model=nama)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=buat)))

    def _pasang(self, cerebras, gemini, urutan):
        self.b.FALLBACK_PROVIDERS = [
            ("Cerebras", cerebras, "m-c", False),
            ("Gemini", gemini, "m-g", False),
            ("Mistral", None, "m-m", False),
        ]
        self.b.gemini_client = gemini
        self.b.URUTAN_PROMPT_BESAR = urutan
        self.b.client = self._klien("Groq")

    def _panggil(self, besar=True):
        isi = "x" * (5000 if besar else 10)
        return self.b._raw_create_chat_completion(
            [{"role": "user", "content": isi}], [], 100, 0.3
        )

    def test_cerebras_dulu_lalu_gemini(self):
        self._pasang(self._klien("Cerebras"), self._klien("Gemini"), ("Cerebras", "Gemini"))
        resp, cadangan = self._panggil()
        self.assertEqual(self.dipanggil, ["Cerebras"])
        self.assertTrue(cadangan)
        self.assertEqual(resp.model, "Cerebras")

    def test_cerebras_gagal_jatuh_ke_gemini(self):
        self._pasang(self._klien("Cerebras", gagal=True), self._klien("Gemini"), ("Cerebras", "Gemini"))
        self._panggil()
        self.assertEqual(self.dipanggil, ["Cerebras", "Gemini"])

    def test_tanpa_kunci_cerebras_sama_seperti_dulu(self):
        self._pasang(None, self._klien("Gemini"), ("Cerebras", "Gemini"))
        self._panggil()
        self.assertEqual(self.dipanggil, ["Gemini"])

    def test_urutan_bisa_dibalik(self):
        self._pasang(self._klien("Cerebras"), self._klien("Gemini"), ("Gemini", "Cerebras"))
        self._panggil()
        self.assertEqual(self.dipanggil, ["Gemini"])

    def test_prompt_kecil_tetap_ke_groq(self):
        self._pasang(self._klien("Cerebras"), self._klien("Gemini"), ("Cerebras", "Gemini"))
        self._panggil(besar=False)
        self.assertEqual(self.dipanggil, ["Groq"])


class RiwayatChatTest(unittest.TestCase):

    def _baris(self, n, panjang):
        return [
            SimpleNamespace(role="user" if i % 2 == 0 else "assistant", content="x" * panjang)
            for i in range(n)
        ]

    def test_bawaan_lebih_ringan_dari_dulu(self):
        for nama in ("CLAY_RIWAYAT_PESAN", "CLAY_RIWAYAT_PER_PESAN", "CLAY_RIWAYAT_TOTAL"):
            os.environ.pop(nama, None)
        hasil = P.build_history(self._baris(40, 9000))
        self.assertLessEqual(len(hasil), 14)
        self.assertLessEqual(sum(len(m["content"]) for m in hasil), 24000 + 14 * 40)
        self.assertTrue(all(len(m["content"]) <= 3100 for m in hasil))

    def test_bisa_diatur_lewat_env(self):
        os.environ["CLAY_RIWAYAT_PESAN"] = "4"
        try:
            self.assertEqual(len(P.build_history(self._baris(40, 10))), 4)
        finally:
            os.environ.pop("CLAY_RIWAYAT_PESAN", None)

    def test_argumen_eksplisit_tetap_dihormati(self):
        hasil = P.build_history(self._baris(40, 10), max_messages=20, per_message=5000, total_chars=45000)
        self.assertEqual(len(hasil), 20)


class GroqRateLimitTest(unittest.TestCase):
    """Groq kena 429: langsung pindah ke cadangan, dan Groq dilewati sementara."""

    @classmethod
    def setUpClass(cls):
        from src import brain
        cls.brain = brain

    def setUp(self):
        self.b = self.brain
        self.dipanggil = []
        self._asli = (
            self.b.FALLBACK_PROVIDERS, self.b.client, self.b.gemini_client,
            self.b.UJI_CADANGAN, self.b._groq_dingin_sampai,
        )
        self.b.UJI_CADANGAN = False
        self.b._groq_dingin_sampai = 0.0

    def tearDown(self):
        (self.b.FALLBACK_PROVIDERS, self.b.client, self.b.gemini_client,
         self.b.UJI_CADANGAN, self.b._groq_dingin_sampai) = self._asli

    def _error_429(self, retry_after="7"):
        import httpx
        headers = {"retry-after": retry_after} if retry_after is not None else {}
        respons = httpx.Response(
            429, headers=headers, request=httpx.Request("POST", "http://x")
        )
        return self.b.RateLimitError("limit", response=respons, body=None)

    def _klien(self, nama, error=None):
        def buat(**kw):
            self.dipanggil.append(nama)
            if error is not None:
                raise error
            return SimpleNamespace(model=nama)
        return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=buat)))

    def _pasang(self, groq, gemini):
        self.b.client = groq
        self.b.gemini_client = gemini
        self.b.FALLBACK_PROVIDERS = [
            ("Cerebras", None, "m-c", False),
            ("Gemini", gemini, "m-g", False),
            ("Mistral", None, "m-m", False),
        ]

    def _panggil(self):
        return self.b._raw_create_chat_completion(
            [{"role": "user", "content": "halo"}], [], 100, 0.3
        )

    def test_klien_groq_tidak_menunggu_diam_diam(self):
        from src import brain
        self.assertEqual(brain.client.max_retries, brain.GROQ_MAX_RETRIES)

    def test_429_pindah_ke_gemini_dan_mencatat_masa_tunggu(self):
        self._pasang(self._klien("Groq", self._error_429("7")), self._klien("Gemini"))
        resp, cadangan = self._panggil()
        self.assertEqual(self.dipanggil, ["Groq", "Gemini"])
        self.assertTrue(cadangan)
        self.assertGreater(self.b._groq_dingin_sampai, __import__("time").time() + 5)

    def test_selama_masa_tunggu_groq_dilewati(self):
        self._pasang(self._klien("Groq", self._error_429("30")), self._klien("Gemini"))
        self._panggil()
        self.dipanggil.clear()
        self._panggil()
        self.assertEqual(self.dipanggil, ["Gemini"])

    def test_setelah_masa_tunggu_groq_dicoba_lagi(self):
        self._pasang(self._klien("Groq"), self._klien("Gemini"))
        self.b._groq_dingin_sampai = 0.0
        resp, cadangan = self._panggil()
        self.assertEqual(self.dipanggil, ["Groq"])
        self.assertFalse(cadangan)

    def test_tanpa_cadangan_groq_tetap_dicoba_dan_error_diteruskan(self):
        self._pasang(self._klien("Groq", self._error_429("30")), None)
        with self.assertRaises(self.b.RateLimitError):
            self._panggil()
        self.dipanggil.clear()
        with self.assertRaises(self.b.RateLimitError):
            self._panggil()
        self.assertEqual(self.dipanggil, ["Groq"])

    def test_detik_tunggu(self):
        self.assertEqual(self.b._detik_tunggu_groq(self._error_429("7")), 7.0)
        self.assertEqual(self.b._detik_tunggu_groq(self._error_429("500")), 60.0)
        self.assertEqual(self.b._detik_tunggu_groq(self._error_429("0")), 1.0)
        self.assertEqual(self.b._detik_tunggu_groq(self._error_429(None)), 10.0)
        self.assertEqual(self.b._detik_tunggu_groq(RuntimeError("x")), 10.0)


if __name__ == "__main__":
    unittest.main()