"""End-to-end tests against a mock portal in headless Chrome. Run: python -m unittest discover tests"""
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import piexif
from selenium import webdriver

sys.path.insert(0, str(Path(__file__).parent.parent / "qoqolodownloader"))
import downloader  # noqa: E402

SMALL, FULL, VIDEO, PDF = b"small", b"full size", b"mp4 bytes", b"%PDF"
POST = ('<div class="panel panel-default infinite-item post " data-type="{type}" data-rid="{id}">'
        '<div class="media-right"><p class="text-muted"> {date} </p></div>'
        '<p><a href="/cos/o.x?func=view_album&rid={id}" class="view-album post-title">{title}</a></p><p>Some text</p>'
        '<div class="whole-album hidden">{media}</div>{extra}</div>')
MEDIA = '<a class="bi-gallery-item" href="{0}" data-type="{1}"><img></a>'


def photo(name):
    return MEDIA.format(f"/slot/.tn.{name}.JPG.big.jpg", "Image")


def posts(child, gid, page):
    if gid == "2025":  # the previous year's class
        return [POST.format(id="9", type="activity", date="3 Mar 2025, 09:00am", title="Old", media=photo("old"), extra="")]
    first = [
        POST.format(id="1", type="activity", date="16 Dec 2026, 12:55pm", title=f"{child} art/craft",
                    media=photo("a") + photo("no-original"), extra=""),
        # a post whose first item is a video
        POST.format(id="2", type="activity", date="7 Aug 2026, 12:25pm", title="Dance",
                    media=MEDIA.format("/slot/dance.mp4", "Video") + photo("b"), extra=""),
    ]
    second = [
        POST.format(id="3", type="url", date="1 Feb 2026, 08:00am", title="Song", media="",
                    extra='<a href="https://youtu.be/abc">https://youtu.be/abc</a>'),
        # same minute and title as another post, and a file that is gone
        POST.format(id="4", type="activity", date="7 Aug 2026, 12:25pm", title="Dance", media=photo("b"), extra=""),
        POST.format(id="5", type="activity", date="1 Jan 2026, 08:00am", title="Gone",
                    media=MEDIA.format("/slot/missing.mp4", "Video"), extra=""),
    ]
    return {"1": first, "2": second}.get(page, [])


class Portal(BaseHTTPRequestHandler):
    children = ["ALICE TAN", "Bob Tan"]
    menu_style, menu, switch_works, login_works = "", True, True, True
    child = None

    def log_message(self, *args):
        pass

    def send(self, body, kind="text/html; charset=utf-8", status=200, **headers):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(body)

    def page(self, body):
        self.send(f'<a href="#" class="dropdown-toggle"> {Portal.child} <b></b></a>'
                  '<a id="backtoparent" href="#" onclick="location=\'/menu\'">Switch Child</a>' + body)

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            self.send('<form action="/menu"><input name="name"><input name="password" type="password"></form>')
        elif url.path == "/menu" and not Portal.login_works:
            self.send('<form><input name="name"><input name="password" type="password"></form>')
        elif url.path == "/menu" and not Portal.menu:
            Portal.child = Portal.children[0]
            self.page("Welcome")
        elif url.path == "/menu":
            items = "".join(f'<li class="child-item" onclick="location=\'/pick?n={i}\'"><div><img></div>{c}</li>'
                            for i, c in enumerate(Portal.children))
            # like the real portal, the list arrives after the page
            self.send('<div id="mychild-cnt"><div>Loading child information.</div></div><script>setTimeout(() => {'
                      f'document.getElementById("mychild-cnt").innerHTML = `<ul style="{Portal.menu_style}">{items}</ul>`'
                      '}, 1500)</script>')
        elif url.path == "/pick":
            Portal.child = Portal.children[int(q["n"]) if Portal.switch_works else 0]
            self.page("Home")
        elif q.get("func") == "get_wall_posts":
            self.send('<div class="infinite-panel">' + "".join(posts(Portal.child, q["gid"], q["pg"])) + "</div>")
        elif q.get("c", "").endswith("/classspace"):
            self.page("".join(f'<a href="/cos/o.x?c=/x/classspace&func=view&gid={g}">Class ({g})</a>' for g in (2027, 2026, 2025)))
        elif q.get("func") == "view":
            self.page('<a href="/cos/o.x?c=/x/announce&func=download_attachment&id=7&slot_no=1">Download</a>'
                      '<a href="/slot/Menu%20Plan.pdf">menu</a><a href="http://localhost:1/other.pdf">elsewhere</a>')
        elif q.get("func") == "download_attachment":
            self.send(PDF, "application/pdf", Content_Disposition='attachment; filename="../Tom &amp; Notes.pdf"')
        elif q.get("c", "").endswith("/announce"):
            self.page('<table><tr><td>24 Dec 2026</td><td><a href="/cos/o.x?c=/x/announce&func=view&id=7">News</a></td></tr>'
                      '<tr><td>02 Jan 2025</td><td><a href="/cos/o.x?c=/x/announce&func=view&id=8">Old</a></td></tr></table>')
        elif url.path.endswith(".pdf"):
            self.send(PDF, "application/pdf")
        elif url.path == "/slot/dance.mp4":
            self.send(VIDEO, "video/mp4")
        elif url.path.startswith("/slot/.tn."):
            self.send(SMALL, "image/jpeg")
        elif url.path.startswith("/slot/") and "original" not in url.path and "missing" not in url.path:
            self.send(FULL, "image/jpeg")
        else:
            self.send("not found", status=404)


class DownloaderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), Portal)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        cls.driver = webdriver.Chrome(options=options)

    @classmethod
    def tearDownClass(cls):
        cls.driver.quit()
        cls.server.shutdown()

    def run_app(self, children, year="2026", portal=None, **options):
        """Run the app; returns {relative path: bytes} of what it saved."""
        defaults = dict(children=["ALICE TAN", "Bob Tan"], menu_style="", menu=True, switch_works=True,
                        login_works=True, child=None)
        for k, v in {**defaults, **(portal or {})}.items():
            setattr(Portal, k, v)
        base = f"http://127.0.0.1:{self.server.server_port}/"
        self.log = []
        with tempfile.TemporaryDirectory() as tmp:
            try:
                downloader.run_downloads(self.driver, {
                    "page_login": base, "page_activities": base + "cos/o.x?c=/x/classspace", "username": "u",
                    "password": "p", "childname": children, "signin_year_to_download": year,
                    "default_sleep_time": "1", **options}, tmp, log_fn=self.log.append)
            finally:
                self.saved = {p.relative_to(tmp).as_posix(): p.read_bytes() for p in Path(tmp).rglob("*") if p.is_file()}
        return self.saved

    # ── choosing the child ──

    def test_mixed_case_name_typed_in_caps(self):
        self.run_app("BOB  TAN")
        self.assertEqual(Portal.child, "Bob Tan")

    def test_collapsed_menu(self):
        self.run_app("Bob Tan", portal={"menu_style": "display:none"})
        self.assertEqual(Portal.child, "Bob Tan")

    def test_full_name_beats_longer_name(self):
        self.run_app("Bob Tan", portal={"children": ["Bob Tan Wei", "Bob Tan"]})
        self.assertEqual(Portal.child, "Bob Tan")

    def test_wrong_name_stops_before_downloading_anything(self):
        with self.assertRaisesRegex(ValueError, "ALICE TAN, Bob Tan"):
            self.run_app("Alice Tan, Carol Tan", download_activities="yes")
        self.assertEqual(self.saved, {})

    def test_ambiguous_name_stops(self):
        with self.assertRaisesRegex(ValueError, "more than one"):
            self.run_app("Tan")

    def test_stops_if_portal_did_not_switch(self):
        with self.assertRaisesRegex(ValueError, "Could not confirm"):
            self.run_app("Bob Tan", portal={"switch_works": False}, download_activities="yes")
        self.assertEqual(self.saved, {})

    def test_failed_login_stops(self):
        with self.assertRaisesRegex(ValueError, "Login failed"):
            self.run_app("Bob Tan", portal={"login_works": False})

    def test_account_without_menu(self):
        self.assertTrue(self.run_app("Alice Tan", portal={"menu": False}, download_activities="yes"))

    # ── what is saved ──

    def test_both_children_in_one_run(self):
        saved = self.run_app("alice tan, bob tan", download_activities="yes")
        for folder, name in (("alice_tan", "ALICE_TAN"), ("bob_tan", "Bob_Tan")):
            self.assertIn(f"{folder}/2026/activities/2026-12-16_125500_{name}_artcraft_001.jpg", saved)

    def test_activities(self):
        saved = {k.split("/")[-1]: v for k, v in self.run_app("Bob Tan", download_activities="yes").items()}
        self.assertEqual(saved, {
            "2026-12-16_125500_Bob_Tan_artcraft_001.jpg": FULL,   # original, not the reduced copy
            "2026-12-16_125500_Bob_Tan_artcraft_002.jpg": SMALL,  # no original, so the reduced copy
            "2026-08-07_122500_Dance_001.mp4": VIDEO,
            "2026-08-07_122500_Dance_002.jpg": FULL,
            "2026-08-07_122500_Dance_4_001.jpg": FULL,            # does not overwrite the other Dance post
            "links.txt": b"2026-02-01\tSong\thttps://youtu.be/abc\n".replace(b"\n", os.linesep.encode()),
        })
        self.assertTrue(any("1 failed" in m for m in self.log), self.log)

    def test_year_picks_that_years_class(self):
        saved = self.run_app("Bob Tan", year="2025", download_activities="yes")
        self.assertEqual(list(saved), ["bob_tan/2025/activities/2025-03-03_090000_Old_001.jpg"])

    def test_attachments(self):
        saved = {k.split("/", 2)[-1]: v for k, v in self.run_app("Bob Tan", download_attachments="yes").items()}
        self.assertEqual(saved, {"announcements/2026-12-24_News_1_..Tom & Notes.pdf": PDF,
                                 "announcements/2026-12-24_News_2_Menu Plan.pdf": PDF})

    def test_photo_date_is_written(self):
        when = downloader.datetime(2026, 8, 7, 12, 25)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "x.jpg")
            # smallest JPEG shell piexif accepts
            path.write_bytes(b"\xff\xd8\xff\xdb\x00\x43\x00" + b"\x01" * 64 + b"\xff\xda\x00\x02\xff\xd9")
            downloader._stamp(str(path), when, "Dance: 你好", self.fail)
            exif = piexif.load(str(path))
            self.assertEqual(exif["Exif"][piexif.ExifIFD.DateTimeOriginal], b"2026:08:07 12:25:00")
            self.assertEqual(path.stat().st_mtime, when.timestamp())


if __name__ == "__main__":
    unittest.main()
