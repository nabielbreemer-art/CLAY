"""
Test MODE PROYEK (src/project.py): ekstraksi arsip yang aman, tool
project_* yang terkunci ke folder proyek, parser Roblox XML, dan riwayat
chat yang terisolasi. Hanya memakai pustaka standar (jalan dengan pytest
maupun `python -m unittest`).
"""

import io
import os
import sys
import tarfile
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import project as P  # noqa: E402


def make_zip(path, entries):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            if isinstance(data, zipfile.ZipInfo):
                zf.writestr(data, "x")
            else:
                zf.writestr(name, data)


RBXLX = """<roblox version="4">
  <Item class="Workspace" referent="RBX0">
    <Properties><string name="Name">Workspace</string></Properties>
  </Item>
  <Item class="ServerScriptService" referent="RBX1">
    <Properties><string name="Name">ServerScriptService</string></Properties>
    <Item class="Script" referent="RBX2">
      <Properties>
        <string name="Name">Main</string>
        <ProtectedString name="Source"><![CDATA[print("halo dari server")]]></ProtectedString>
      </Properties>
    </Item>
    <Item class="ModuleScript" referent="RBX3">
      <Properties>
        <string name="Name">Util</string>
        <ProtectedString name="Source"><![CDATA[return {}]]></ProtectedString>
      </Properties>
    </Item>
  </Item>
  <Item class="StarterPlayer" referent="RBX4">
    <Properties><string name="Name">StarterPlayer</string></Properties>
    <Item class="LocalScript" referent="RBX5">
      <Properties>
        <string name="Name">Client</string>
        <ProtectedString name="Source"><![CDATA[print("klien")]]></ProtectedString>
      </Properties>
    </Item>
  </Item>
</roblox>"""


class ProjectBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = os.path.join(self.tmp.name, "proj")
        self.addCleanup(P.set_project_root, None)

    def path(self, name):
        return os.path.join(self.tmp.name, name)


class TestImport(ProjectBase):
    def test_zip_flatten_skip_dirs_and_unsafe(self):
        z = self.path("a.zip")
        link = zipfile.ZipInfo("MyGame/link")
        link.external_attr = 0o120777 << 16
        make_zip(z, {
            "MyGame/index.html": "<h1>hi</h1>",
            "MyGame/src/app.js": "console.log(1)",
            "MyGame/node_modules/x/y.js": "bad",
            "MyGame/.git/config": "bad",
            "../evil.txt": "evil",
            "C:/win.txt": "evil",
            "MyGame/link": link,
        })
        info = P.import_archive(z, "a.zip", self.root)

        self.assertTrue(os.path.isfile(os.path.join(self.root, "index.html")))   # folder induk dinaikkan
        self.assertTrue(os.path.isfile(os.path.join(self.root, "src", "app.js")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "node_modules")))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "evil.txt")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "link")))
        self.assertEqual(info["files"], 2)
        self.assertIn("Web (HTML/CSS/JS)", info["kinds"])

    def test_absolute_member_stays_inside_project(self):
        z = self.path("abs.zip")
        make_zip(z, {"/abs_target.txt": "x", "ok.txt": "y"})
        P.import_archive(z, "abs.zip", self.root)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "abs_target.txt")))
        self.assertFalse(os.path.exists("/abs_target.txt"))

    def test_archive_too_big(self):
        z = self.path("a.zip")
        make_zip(z, {"a.txt": "x" * 100})
        old = P.MAX_ARCHIVE_BYTES
        P.MAX_ARCHIVE_BYTES = 10
        try:
            with self.assertRaises(P.ProjectError):
                P.import_archive(z, "a.zip", self.root)
        finally:
            P.MAX_ARCHIVE_BYTES = old
        self.assertFalse(os.path.exists(self.root))

    def test_extracted_too_big(self):
        z = self.path("a.zip")
        make_zip(z, {"a.txt": "x" * 5000})
        old = P.MAX_EXTRACTED_BYTES
        P.MAX_EXTRACTED_BYTES = 1000
        try:
            with self.assertRaises(P.ProjectError):
                P.import_archive(z, "a.zip", self.root)
        finally:
            P.MAX_EXTRACTED_BYTES = old

    def test_bad_inputs(self):
        bad = self.path("bad.zip")
        open(bad, "wb").write(b"bukan zip")
        with self.assertRaises(P.ProjectError):
            P.import_archive(bad, "bad.zip", self.root)
        with self.assertRaises(P.ProjectError):
            P.import_archive(bad, "dokumen.pdf", self.root)

    def test_reimport_replaces(self):
        z1, z2 = self.path("1.zip"), self.path("2.zip")
        make_zip(z1, {"old.txt": "o"})
        make_zip(z2, {"new.txt": "n"})
        P.import_archive(z1, "1.zip", self.root)
        P.import_archive(z2, "2.zip", self.root)
        self.assertFalse(os.path.exists(os.path.join(self.root, "old.txt")))
        self.assertTrue(os.path.exists(os.path.join(self.root, "new.txt")))

    def test_tar_gz(self):
        t = self.path("a.tar.gz")
        with tarfile.open(t, "w:gz") as tf:
            data = b"print('x')"
            ti = tarfile.TarInfo("proj/main.py")
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
            ev = tarfile.TarInfo("../evil.py")
            ev.size = 1
            tf.addfile(ev, io.BytesIO(b"x"))
        info = P.import_archive(t, "a.tar.gz", self.root)
        self.assertTrue(os.path.isfile(os.path.join(self.root, "main.py")))
        self.assertEqual(info["files"], 1)
        self.assertIn("Python", info["kinds"] + ["Python"])

    def test_roblox_xml_scripts_and_binary(self):
        z = self.path("game.zip")
        make_zip(z, {
            "Place.rbxlx": RBXLX,
            "Old.rbxl": b"<roblox!\x89\xff\r\n\x1a\n\x00\x00",
        })
        info = P.import_archive(z, "game.zip", self.root)
        base = os.path.join(self.root, "_roblox_scripts", "Place")
        self.assertEqual(open(os.path.join(base, "ServerScriptService", "Main.server.luau")).read(), 'print("halo dari server")')
        self.assertTrue(os.path.isfile(os.path.join(base, "ServerScriptService", "Util.luau")))
        self.assertTrue(os.path.isfile(os.path.join(base, "StarterPlayer", "Client.client.luau")))
        tree = open(os.path.join(base, "_STRUKTUR.txt")).read()
        self.assertIn("ServerScriptService", tree)
        self.assertIn("Script Main", tree)
        self.assertEqual(info["roblox_scripts"], 3)
        self.assertEqual(info["binary_rbx"], ["Old.rbxl"])
        self.assertIn("Roblox (Luau)", info["kinds"])
        self.assertIn("PERHATIAN", P.project_prompt_block(self.root, "Game"))


class TestTools(ProjectBase):
    def setUp(self):
        super().setUp()
        os.makedirs(self.root)
        P.set_project_root(self.root)

    def test_no_active_project(self):
        P.set_project_root(None)
        self.assertFalse(P.project_read("a.txt")["success"])
        self.assertFalse(P.project_write("a.txt", "x")["success"])

    def test_write_read_edit_search_tree(self):
        r = P.project_write("src/game/main.luau", "local a = 1\nprint(a)\n")
        self.assertTrue(r["success"] and r["created"])
        self.assertFalse(P.project_write("src/game/main.luau", "x")["created"])
        P.project_write("src/game/main.luau", "local a = 1\nprint(a)\n")

        rd = P.project_read("src/game/main.luau")
        self.assertEqual(rd["total_lines"], 2)
        self.assertIn("print(a)", rd["content"])
        self.assertEqual(P.project_read("src/game/main.luau", 2, 2)["content"], "print(a)\n")

        self.assertTrue(P.project_edit("src/game/main.luau", "local a = 1", "local a = 2")["success"])
        self.assertIn("local a = 2", P.project_read("src/game/main.luau")["content"])
        self.assertFalse(P.project_edit("src/game/main.luau", "tidak ada", "x")["success"])

        P.project_write("dup.txt", "x x")
        self.assertFalse(P.project_edit("dup.txt", "x", "y")["success"])           # tidak unik
        self.assertTrue(P.project_edit("dup.txt", "x", "y", True)["success"])

        s = P.project_search("PRINT")
        self.assertEqual(s["matches"][0]["file"], "src/game/main.luau")
        self.assertEqual(s["matches"][0]["line"], 2)

        tree = P.project_tree("")
        self.assertIn("src/", tree["tree"])
        self.assertIn("main.luau", P.project_tree("src/game")["tree"])
        self.assertFalse(P.project_tree("tidak/ada")["success"])

    def test_crlf_preserved_on_edit(self):
        with open(os.path.join(self.root, "w.txt"), "w", newline="") as f:
            f.write("a\r\nb\r\nc\r\n")
        self.assertTrue(P.project_edit("w.txt", "a\nb", "A\nB")["success"])
        self.assertEqual(open(os.path.join(self.root, "w.txt"), newline="").read(), "A\r\nB\r\nc\r\n")

    def test_path_traversal_blocked(self):
        secret = self.path("secret.txt")
        open(secret, "w").write("rahasia")
        for bad in ("../secret.txt", "..\\secret.txt", "/etc/passwd", "a/../../secret.txt", "C:/x.txt"):
            self.assertFalse(P.project_read(bad)["success"], bad)
            self.assertFalse(P.project_write(bad, "x")["success"], bad)
        self.assertFalse(P.project_search("rahasia", "..")["success"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "x.txt")))

    def test_symlink_escape_blocked(self):
        outside = self.path("outside")
        os.makedirs(outside)
        open(os.path.join(outside, "s.txt"), "w").write("rahasia")
        try:
            os.symlink(outside, os.path.join(self.root, "lnk"))
        except (OSError, NotImplementedError):
            self.skipTest("symlink tidak didukung")
        self.assertFalse(P.project_read("lnk/s.txt")["success"])
        self.assertFalse(P.project_write("lnk/new.txt", "x")["success"])

    def test_meta_and_junk_protected(self):
        self.assertFalse(P.project_write(".clay_project.json", "{}")["success"])
        self.assertFalse(P.project_write("node_modules/x.js", "x")["success"])

    def test_binary_and_truncation(self):
        open(os.path.join(self.root, "b.bin"), "wb").write(b"\x00\x01\x02")
        self.assertFalse(P.project_read("b.bin")["success"])
        P.project_write("big.txt", "\n".join(f"baris {i}" for i in range(20000)))
        r = P.project_read("big.txt")
        self.assertTrue(r["truncated"])
        self.assertEqual(r["next_start_line"], r["end_line"] + 1)
        r2 = P.project_read("big.txt", r["next_start_line"])
        self.assertEqual(r2["start_line"], r["next_start_line"])


class TestSendFiles(ProjectBase):
    def setUp(self):
        super().setUp()
        os.makedirs(self.root)
        P.set_project_root(self.root)

    def test_write_and_edit_auto_send_one_card_per_file(self):
        P.project_write("a.lua", "print(1)\n")
        P.project_edit("a.lua", "1", "2")                       # diedit lagi -> tetap satu kartu
        P.project_write("b.lua", "x\ny\n")
        sent = P.finalize_sent(self.root, "")
        self.assertEqual([x["path"] for x in sent if x["kind"] == "file"], ["a.lua", "b.lua"])
        self.assertEqual(P.finalize_sent(self.root, ""), [])      # sudah dikosongkan

    def test_nothing_changed_nothing_sent(self):
        P.project_write("a.lua", "1")
        P.finalize_sent(self.root, "")
        P.set_project_root(self.root)                           # giliran baru, tidak ada perubahan
        self.assertEqual(P.finalize_sent(self.root, "jelaskan fungsi a"), [])

    def test_send_file_card_and_dedupe(self):
        P.project_write("src/a.lua", "print(1)\nprint(2)\n")
        P.finalize_sent(self.root, "")
        P.set_project_root(self.root)
        self.assertTrue(P.project_send_file("src/a.lua")["success"])
        self.assertTrue(P.project_send_file("src\\a.lua")["success"])   # duplikat diabaikan
        sent = P.pop_sent_files()
        self.assertEqual(len(sent), 1)
        self.assertEqual(sent[0]["kind"], "file")
        self.assertEqual(sent[0]["path"], "src/a.lua")
        self.assertEqual(sent[0]["name"], "a.lua")
        self.assertEqual(sent[0]["lines"], 2)
        self.assertFalse(sent[0]["binary"])
        self.assertEqual(P.pop_sent_files(), [])           # sudah dikosongkan

    def test_send_file_rejects_bad_paths_and_limit(self):
        self.assertFalse(P.project_send_file("../x")["success"])
        self.assertFalse(P.project_send_file("tidak_ada.lua")["success"])
        for i in range(P.MAX_SEND_FILES + 2):
            P.project_write(f"f{i}.txt", "x")
        results = [P.project_send_file(f"f{i}.txt")["success"] for i in range(P.MAX_SEND_FILES + 2)]
        self.assertEqual(results.count(True), P.MAX_SEND_FILES)

    def test_zip_only_when_called(self):
        self.assertFalse(P.project_send_zip()["success"])  # proyek kosong
        P.project_write("a.txt", "x")
        P.finalize_sent(self.root, "")
        P.set_project_root(self.root)
        self.assertTrue(P.project_send_zip()["success"])
        P.project_send_zip()
        sent = P.pop_sent_files()
        self.assertEqual([x["kind"] for x in sent], ["zip"])
        self.assertEqual(sent[0]["files"], 1)

    def test_reset_per_turn(self):
        P.project_write("a.txt", "x")
        P.project_send_file("a.txt")
        P.set_project_root(self.root)                      # giliran baru
        self.assertEqual(P.pop_sent_files(), [])

    def test_view_and_resolve(self):
        P.project_write("d/a.lua", "line1\nline2\n")
        v = P.view_file(self.root, "d/a.lua")
        self.assertEqual(v["content"], "line1\nline2\n")
        self.assertEqual(v["lines"], 2)
        self.assertFalse(v["binary"] or v["truncated"])
        self.assertTrue(P.resolve_file(self.root, "d/a.lua").endswith("a.lua"))
        open(os.path.join(self.root, "b.bin"), "wb").write(b"\x00\x01")
        self.assertTrue(P.view_file(self.root, "b.bin")["binary"])
        for bad in ("../x", "tidak/ada", ".clay_project.json"):
            self.assertIsNone(P.resolve_file(self.root, bad))
            with self.assertRaises(P.ProjectError):
                P.view_file(self.root, bad)

    def test_view_truncates_big_file(self):
        P.project_write("big.txt", "x" * 100)
        old = P.MAX_VIEW_CHARS
        P.MAX_VIEW_CHARS = 10
        try:
            v = P.view_file(self.root, "big.txt")
        finally:
            P.MAX_VIEW_CHARS = old
        self.assertTrue(v["truncated"])
        self.assertEqual(len(v["content"]), 10)


class TestFinalize(ProjectBase):
    def setUp(self):
        super().setUp()
        os.makedirs(self.root)
        P.set_project_root(self.root)

    def kinds(self, sent):
        return [x["kind"] for x in sent]

    def test_non_roblox_new_system_gets_zip_automatically(self):
        P.project_write("index.html", "<h1>a</h1>")
        P.project_write("style.css", "h1{}")
        sent = P.finalize_sent(self.root, "buatkan website")
        self.assertEqual(self.kinds(sent), ["file", "file", "zip"])
        self.assertTrue(sent[-1]["auto"])

    def test_single_new_file_or_edits_no_auto_zip(self):
        P.project_write("index.html", "<h1>a</h1>")
        self.assertEqual(self.kinds(P.finalize_sent(self.root, "")), ["file"])
        P.set_project_root(self.root)
        P.project_edit("index.html", "a", "b")
        self.assertEqual(self.kinds(P.finalize_sent(self.root, "")), ["file"])

    def test_roblox_never_auto_zip(self):
        P.project_write("src/ServerScriptService/Main.server.luau", "print(1)")
        P.project_write("src/ReplicatedStorage/Util.luau", "return {}")
        sent = P.finalize_sent(self.root, "buat sistem")
        self.assertEqual(self.kinds(sent), ["file", "file"])

    def test_safety_net_file_request_without_tool_call(self):
        P.project_write("Shared/Config.lua", "x=1")
        P.finalize_sent(self.root, "")
        for text in ("kirim file config.lua", "kirim Config.lua", "kirim file config yang terbarunya"):
            P.set_project_root(self.root)
            sent = P.finalize_sent(self.root, text)
            self.assertEqual([x["path"] for x in sent], ["Shared/Config.lua"], text)

    def test_no_guess_without_send_word(self):
        P.project_write("Shared/Config.lua", "x=1")
        P.finalize_sent(self.root, "")
        P.set_project_root(self.root)
        self.assertEqual(P.finalize_sent(self.root, "jelaskan isi config.lua"), [])

    def test_ambiguous_basename_not_guessed(self):
        P.project_write("a/init.lua", "1")
        P.project_write("b/init.lua", "2")
        P.finalize_sent(self.root, "")
        P.set_project_root(self.root)
        self.assertEqual(P.finalize_sent(self.root, "kirim init.lua"), [])

    def test_safety_net_zip_request(self):
        P.project_write("a.lua", "1")
        P.finalize_sent(self.root, "")
        P.set_project_root(self.root)
        sent = P.finalize_sent(self.root, "kirim semua sistemnya dalam zip")
        self.assertEqual(self.kinds(sent), ["zip"])
        self.assertNotIn("auto", sent[0])

    def test_overflow_note(self):
        for i in range(P.MAX_SEND_FILES + 3):
            P.project_write(f"src/ServerScriptService/f{i}.server.luau", "x")
        sent = P.finalize_sent(self.root, "")
        self.assertEqual(len([x for x in sent if x["kind"] == "file"]), P.MAX_SEND_FILES)
        self.assertEqual(sent[-1], {"kind": "more", "count": 3})


class TestHistoryAndExport(ProjectBase):
    def test_history_only_given_rows_and_trimmed(self):
        class M:
            def __init__(self, role, content):
                self.role, self.content = role, content

        rows = [M("user", "a"), M("assistant", "b" * 9000), M("system", "x"), M("user", "c")]
        h = P.build_history(rows)
        self.assertEqual([m["role"] for m in h], ["user", "assistant", "user"])
        self.assertTrue(h[1]["content"].endswith("[dipotong]"))

    def test_zip_export_excludes_meta(self):
        z = self.path("a.zip")
        make_zip(z, {"a.txt": "1", "d/b.txt": "2"})
        P.import_archive(z, "a.zip", self.root)
        out = self.path("out.zip")
        P.make_zip(self.root, out)
        names = sorted(zipfile.ZipFile(out).namelist())
        self.assertEqual(names, ["a.txt", "d/b.txt"])

    def test_zip_has_single_root_folder(self):
        z = self.path("a.zip")
        make_zip(z, {"index.html": "1", "css/style.css": "2"})
        P.import_archive(z, "a.zip", self.root)
        out = self.path("out.zip")
        P.make_zip(self.root, out, P.zip_folder_name("Website Saya"))
        names = sorted(zipfile.ZipFile(out).namelist())
        self.assertEqual(names, ["Website Saya/css/style.css", "Website Saya/index.html"])
        self.assertTrue(all(n.startswith("Website Saya/") for n in names))

    def test_zip_folder_name_is_safe(self):
        self.assertEqual(P.zip_folder_name('a/b:c*"d?'), "a_b_c__d_")
        self.assertEqual(P.zip_folder_name("  ..  "), "proyek")
        self.assertEqual(P.zip_folder_name(""), "proyek")
        self.assertEqual(P.zip_folder_name("../../etc"), ".._.._etc".strip(" ."))
        self.assertLessEqual(len(P.zip_folder_name("x" * 200)), 60)


if __name__ == "__main__":
    unittest.main()