"""
Test pemahaman perintah pengiriman (src/intent.py) dan keputusan kartu di
src/project.py: ZIP vs per file, multi-bahasa, negasi, dan perpindahan
otomatis chat biasa -> chat PROYEK. Hanya pustaka standar.
"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import project as P  # noqa: E402
from src.intent import analyze_delivery as A, wants_project_mode as W  # noqa: E402

# (kalimat, minta_zip, minta_per_file, menolak_zip, jadi_chat_proyek)
CASES = [
    ("buatkan aku website sederhana menggunakan HTML dan css dan kirim dalam bentuk file zip!", 1, 0, 0, 1),
    ("kirim dalam file zip", 1, 0, 0, 1),
    ("kirimin zip nya dong", 1, 0, 0, 1),
    ("tolong kasih semuanya dalam bentuk zip", 1, 0, 0, 1),
    ("kirim per file", 0, 1, 0, 1),
    ("kirim satu per satu filenya", 0, 1, 0, 1),
    ("kirim file Config.lua", 0, 1, 0, 0),
    ("kirim filenya", 0, 1, 0, 0),
    ("jangan kirim zip, kirim per file saja", 0, 1, 1, 1),
    ("kirim per file, bukan zip", 0, 1, 1, 1),
    ("kirim zip, bukan per file", 1, 0, 0, 1),
    ("tanpa zip ya, file nya aja", 0, 1, 1, 0),
    ("gausah zip, kirim per file", 0, 1, 1, 1),
    ("jelaskan apa itu file zip", 0, 0, 0, 0),
    ("cara membuat file zip di windows", 0, 0, 0, 0),
    ("tunjukkan cara membuat zip", 0, 0, 0, 0),
    ("kirim zip, jelaskan cara pakainya", 1, 0, 0, 1),
    ("send me the website as a zip file", 1, 0, 0, 1),
    ("build me a landing page and send it as a zip", 1, 0, 0, 1),
    ("send each file separately", 0, 1, 0, 1),
    ("send me the files one by one", 0, 1, 0, 1),
    ("don't zip it, send the files individually", 0, 1, 1, 1),
    ("without zip please, just the files", 0, 1, 1, 0),
    ("what is a zip file?", 0, 0, 0, 0),
    ("how to make a zip file", 0, 0, 0, 0),
    ("create a game and give me the files", 0, 1, 0, 1),
    ("envíame todo en un zip", 1, 0, 0, 1),
    ("envíalo archivo por archivo", 0, 1, 0, 1),
    ("no lo envíes en zip, mándame los archivos por separado", 0, 1, 1, 1),
    ("envoie-moi tout dans un zip", 1, 0, 0, 1),
    ("envoie les fichiers un par un", 0, 1, 0, 1),
    ("sende alles als zip", 1, 0, 0, 1),
    ("schick die dateien einzeln", 0, 1, 0, 1),
    ("envie tudo em zip", 1, 0, 0, 1),
    ("me mande arquivo por arquivo", 0, 1, 0, 1),
    ("请把网站打包发给我 zip", 1, 0, 0, 1),
    ("请逐个发送文件", 0, 1, 0, 1),
    ("不要zip，分别发送文件", 0, 1, 1, 1),
    ("zipで送って", 1, 0, 0, 1),
    ("ファイルを一つずつ送って", 0, 1, 0, 1),
    ("zip으로 보내줘", 1, 0, 0, 1),
    ("파일을 하나씩 보내줘", 0, 1, 0, 1),
    ("отправь всё в zip", 1, 0, 0, 1),
    ("отправь файлы по одному", 0, 1, 0, 1),
    ("أرسل لي كل شيء في zip", 1, 0, 0, 1),
    ("hantar fail satu per satu", 0, 1, 0, 1),
    ("buatkan sistem inventory roblox lalu kirim per file", 0, 1, 0, 1),
    ("apa kabar hari ini", 0, 0, 0, 0),
    ("buatkan essay tentang lingkungan", 0, 0, 0, 0),
    ("buatkan website sederhana", 0, 0, 0, 0),
]


class TestIntent(unittest.TestCase):
    def test_table(self):
        bad = []
        for text, z, pf, nz, proj in CASES:
            d = A(text)
            got = (int(d["zip"]), int(d["per_file"]), int(d["no_zip"]), int(W(text)))
            if got != (z, pf, nz, proj):
                bad.append((text, got, (z, pf, nz, proj)))
        self.assertEqual(bad, [])


class TestDeliveryDecision(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "p")
        os.makedirs(self.root)
        self.addCleanup(P.set_project_root, None)
        P.set_project_root(self.root)

    def build_site(self):
        P.project_write("index.html", "<h1>a</h1>")
        P.project_write("style.css", "h1{}")

    def kinds(self, sent):
        return [x["kind"] for x in sent]

    def test_zip_request_sends_only_zip(self):
        self.build_site()
        sent = P.finalize_sent(self.root, "buatkan website dan kirim dalam bentuk file zip")
        self.assertEqual(self.kinds(sent), ["zip"])
        self.assertNotIn("auto", sent[0])

    def test_per_file_request_sends_files_without_zip(self):
        self.build_site()
        sent = P.finalize_sent(self.root, "buatkan website, kirim per file")
        self.assertEqual(self.kinds(sent), ["file", "file"])

    def test_refusing_zip_removes_zip_even_if_model_sent_it(self):
        self.build_site()
        P.project_send_zip()
        sent = P.finalize_sent(self.root, "jangan zip, kirim file-nya saja")
        self.assertEqual(self.kinds(sent), ["file", "file"])

    def test_both_requested(self):
        self.build_site()
        sent = P.finalize_sent(self.root, "kirim per file dan juga zip")
        self.assertEqual(self.kinds(sent), ["file", "file", "zip"])

    def test_no_instruction_default_still_files_plus_auto_zip(self):
        self.build_site()
        sent = P.finalize_sent(self.root, "buatkan website sederhana")
        self.assertEqual(self.kinds(sent), ["file", "file", "zip"])

    def test_how_to_zip_question_sends_nothing(self):
        P.project_write("a.txt", "x")
        P.finalize_sent(self.root, "")
        P.set_project_root(self.root)
        self.assertEqual(P.finalize_sent(self.root, "cara membuat file zip di windows"), [])

    def test_send_all_files_one_by_one(self):
        for n in ("a.lua", "b.lua", "c.lua"):
            P.project_write(n, "x")
        P.finalize_sent(self.root, "")
        P.set_project_root(self.root)
        sent = P.finalize_sent(self.root, "kirim semua file satu per satu")
        self.assertEqual([x["path"] for x in sent], ["a.lua", "b.lua", "c.lua"])

    def test_other_languages(self):
        self.build_site()
        self.assertEqual(self.kinds(P.finalize_sent(self.root, "send it as a zip")), ["zip"])
        P.set_project_root(self.root)
        self.build_site()
        self.assertEqual(self.kinds(P.finalize_sent(self.root, "envíalo archivo por archivo")), ["file", "file"])

    def test_delivery_hint(self):
        self.assertIn("ZIP", P.delivery_hint("kirim dalam bentuk zip"))
        self.assertIn("PER FILE", P.delivery_hint("kirim per file"))
        self.assertIn("TIDAK mau ZIP", P.delivery_hint("tanpa zip"))
        self.assertEqual(P.delivery_hint("halo"), "")


if __name__ == "__main__":
    unittest.main()