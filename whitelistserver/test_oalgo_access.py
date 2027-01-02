#!/usr/bin/env python3
"""Unit tests for whitelistserver/oalgo_access.py (standard library only, Python 3.9+)."""

import http.client
import io
import json
import os
import re
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest import mock
from urllib.parse import quote, urlencode

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oalgo_access as oa  # noqa: E402

TEST_ENDPOINT = "https://" + ("0" * 32) + ".r2.cloudflarestorage.com"
TEST_BUCKET = "mod"
TEST_ACCESS_KEY = "TESTKEY0000000001"
TEST_SECRET_KEY = "TESTSECRET00000000001"


def make_jar_bytes(entries=(("META-INF/MANIFEST.MF", b"Manifest-Version: 1.0\r\n"),)):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for name, data in entries:
            zf.writestr(name, data)
    return buf.getvalue()


def make_multipart(boundary, fields, files):
    parts = []
    for name, value in fields:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode("utf-8")
        )
    for name, filename, data in files:
        parts.append(
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"; filename=\"{filename}\"\r\n"
            f"Content-Type: application/java-archive\r\n\r\n".encode("utf-8")
            + data
            + b"\r\n"
        )
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts)


class SigV4AndR2Tests(unittest.TestCase):
    def test_canonical_query_sorts_by_encoded_key(self):
        # Unencoded '-' (0x2D) < '.' (0x2E); encoded 'a b' sorts after 'a-b' ('%'=0x25 vs '-'=0x2D).
        got = oa._canonical_query({"a b": "1", "a-b": "2", "z": "x/y"})
        self.assertEqual(got, "a%20b=1&a-b=2&z=x%2Fy")

    def test_presign_url_validates_expiry(self):
        host = TEST_ENDPOINT.split("://", 1)[1]
        url = oa.presign_url("GET", host, "/mod/test.jar", TEST_ACCESS_KEY, TEST_SECRET_KEY, 900,
                             amz_date="20261227T000000Z")
        self.assertTrue(url.startswith(f"https://{host}/mod/test.jar?"))
        self.assertIn("X-Amz-Expires=900", url)
        self.assertIn("X-Amz-Signature=", url)
        for bad in (0, -1, 604801, True, "900"):
            with self.assertRaises(ValueError):
                oa.presign_url("GET", host, "/mod/test.jar", TEST_ACCESS_KEY, TEST_SECRET_KEY, bad)

    def test_r2config_validates_endpoint_and_bucket_and_handles_bad_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "r2.json")
            cfg = oa.R2Config(path)
            cfg.save({"endpoint": TEST_ENDPOINT, "bucket": TEST_BUCKET,
                      "access_key": TEST_ACCESS_KEY, "secret_key": TEST_SECRET_KEY})
            self.assertIsNotNone(cfg.client())

            with mock.patch.dict(os.environ, {"OALGO_R2_ENDPOINT": "https://evil.example.com",
                                              "OALGO_R2_ACCESS_KEY": TEST_ACCESS_KEY,
                                              "OALGO_R2_SECRET_KEY": TEST_SECRET_KEY}, clear=False):
                bad_cfg = oa.R2Config(os.path.join(tmp, "missing.json"))
                self.assertIsNone(bad_cfg.client())

            with open(path, "w", encoding="utf-8") as f:
                json.dump({"endpoint": TEST_ENDPOINT + "/extra", "bucket": TEST_BUCKET,
                           "access_key": TEST_ACCESS_KEY, "secret_key": TEST_SECRET_KEY}, f)
            self.assertIsNone(cfg.client())

            with open(path, "w", encoding="utf-8") as f:
                json.dump({"endpoint": TEST_ENDPOINT, "bucket": "BAD_BUCKET",
                           "access_key": TEST_ACCESS_KEY, "secret_key": TEST_SECRET_KEY}, f)
            self.assertIsNone(cfg.client())

            with open(path, "w", encoding="utf-8") as f:
                json.dump(["not", "a", "dict"], f)
            loaded = cfg.load()
            self.assertEqual(loaded["bucket"], TEST_BUCKET)

    def test_r2_list_detects_repeating_token_and_bad_size(self):
        client = oa.R2(TEST_ENDPOINT, TEST_BUCKET, TEST_ACCESS_KEY, TEST_SECRET_KEY)
        xml_repeat = (
            b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            b'<IsTruncated>true</IsTruncated><NextContinuationToken>tok1</NextContinuationToken>'
            b'<Contents><Key>a.jar</Key><Size>12</Size><LastModified>2026-12-27T00:00:00Z</LastModified>'
            b'<ETag>"abc"</ETag></Contents></ListBucketResult>'
        )
        with mock.patch.object(client, "request", return_value=(200, xml_repeat)):
            with self.assertRaisesRegex(oa.R2Error, "repeating page token"):
                client.list()

        xml_bad_size = (
            b'<ListBucketResult><IsTruncated>false</IsTruncated>'
            b'<Contents><Key>a.jar</Key><Size>nope</Size></Contents></ListBucketResult>'
        )
        with mock.patch.object(client, "request", return_value=(200, xml_bad_size)):
            with self.assertRaisesRegex(oa.R2Error, "could not read"):
                client.list()

        xml_neg_size = (
            b'<ListBucketResult><IsTruncated>false</IsTruncated>'
            b'<Contents><Key>a.jar</Key><Size>-5</Size></Contents></ListBucketResult>'
        )
        with mock.patch.object(client, "request", return_value=(200, xml_neg_size)):
            with self.assertRaisesRegex(oa.R2Error, "could not read"):
                client.list()

    def test_r2config_survives_corrupt_json_and_store_rejects_non_dict(self):
        with tempfile.TemporaryDirectory() as tmp:
            r2_path = os.path.join(tmp, "r2.json")
            with open(r2_path, "w", encoding="utf-8") as f:
                f.write("{corrupt json")
            cfg = oa.R2Config(r2_path)
            loaded = cfg.load()
            self.assertEqual(loaded["bucket"], oa.R2_DEFAULT_BUCKET)

            store_path = os.path.join(tmp, "access.json")
            with open(store_path, "w", encoding="utf-8") as f:
                f.write('["not-an-object"]')
            with self.assertRaises(ValueError):
                oa.Store(store_path)

    def test_write_private_concurrent_atomic_saves_leave_no_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "state.json")
            errors = []

            def worker(idx):
                try:
                    for j in range(10):
                        oa._write_private(target, lambda f, i=idx, k=j: json.dump({"w": i, "k": k}, f))
                except Exception as exc:
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=10)
            self.assertEqual(errors, [])
            with open(target, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.assertIn("w", data)
            self.assertEqual(os.listdir(tmp), ["state.json"])

    def test_r2_403_distinguishes_access_denied_from_bad_keys(self):
        client = oa.R2(TEST_ENDPOINT, TEST_BUCKET, TEST_ACCESS_KEY, TEST_SECRET_KEY)
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(b"data")
            path = tf.name
        try:
            with mock.patch.object(client, "request", return_value=(403, b"<Error><Code>AccessDenied</Code></Error>")):
                with self.assertRaisesRegex(oa.R2Error, "can only read"):
                    client.put_file("a.jar", path, oa.EMPTY_SHA256, 4)
                with self.assertRaisesRegex(oa.R2Error, "can only read"):
                    client.delete("a.jar")

            bad_sig = b"<Error><Code>SignatureDoesNotMatch</Code></Error>"
            with mock.patch.object(client, "request", return_value=(403, bad_sig)):
                with self.assertRaisesRegex(oa.R2Error, "SignatureDoesNotMatch"):
                    client.put_file("a.jar", path, oa.EMPTY_SHA256, 4)
                with self.assertRaisesRegex(oa.R2Error, "SignatureDoesNotMatch"):
                    client.delete("a.jar")
        finally:
            os.remove(path)


class JarAndRateLimiterTests(unittest.TestCase):
    def test_jar_name_collapses_dotdot_and_trailing_dot(self):
        self.assertEqual(oa.jar_name("my..mod.jar"), "my.mod.jar")
        self.assertEqual(oa.jar_name("foo...bar.jar"), "foo.bar.jar")
        long_stem = "a" * 149 + ".extra.jar"
        sanitized = oa.jar_name(long_stem)
        self.assertNotIn("..", sanitized)
        self.assertTrue(sanitized.endswith(".jar"))
        self.assertIsNone(oa.jar_name(".jar"))
        self.assertIsNone(oa.jar_name("mod.exe"))
        self.assertEqual(oa.jar_name("CON.jar"), "mod_CON.jar")
        self.assertEqual(oa.jar_name("nul.extra.jar"), "mod_nul.extra.jar")
        self.assertEqual(oa.jar_name("COM1.jar"), "mod_COM1.jar")

    def test_spool_file_validates_real_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok_spool = oa.SpoolFile(tmp, "valid.jar")
            ok_spool.write(make_jar_bytes())
            ok_spool.close()
            self.assertIsNone(ok_spool.error)
            ok_spool.discard()

            fake_spool = oa.SpoolFile(tmp, "fake.jar")
            fake_spool.write(b"PK\x03\x04not-a-zip")
            fake_spool.close()
            self.assertEqual(fake_spool.error, "this is not a real .jar file")
            fake_spool.discard()

            real = make_jar_bytes()
            trunc_spool = oa.SpoolFile(tmp, "trunc.jar")
            trunc_spool.write(real[: len(real) // 2])
            trunc_spool.close()
            self.assertEqual(trunc_spool.error, "this is not a real .jar file")
            trunc_spool.discard()

            empty_spool = oa.SpoolFile(tmp, "empty.jar")
            empty_spool.close()
            self.assertEqual(empty_spool.error, "the file is empty")
            empty_spool.discard()

    def test_rate_limiter_prunes_expired_before_active(self):
        limiter = oa.RateLimiter(limit=1, window=10, max_keys=4)
        with mock.patch.object(oa.time, "monotonic", return_value=1.0):
            limiter.hit("old1")
            limiter.hit("old2")
            limiter.hit("old3")
        with mock.patch.object(oa.time, "monotonic", return_value=20.0):
            limiter.hit("active")
            limiter.hit("other1")
            limiter.hit("other2")
            limiter.hit("other3")
            self.assertTrue(limiter.blocked("active"))


class FakeR2:
    def __init__(self, items=()):
        self.items = list(items)
        self.uploaded = {}
        self.deleted = []

    def list(self):
        return list(self.items)

    def exists(self, key):
        return any(item[0] == key for item in self.items)

    def put_file(self, key, path, sha256, size, content_type="application/java-archive"):
        with open(path, "rb") as f:
            self.uploaded[key] = (size, sha256, f.read())

    def delete(self, key):
        self.deleted.append(key)

    def presign_get(self, key, expires=900):
        host = TEST_ENDPOINT.split("://", 1)[1]
        return oa.presign_url("GET", host, "/" + TEST_BUCKET + "/" + quote(key, safe="/-_.~"),
                              TEST_ACCESS_KEY, TEST_SECRET_KEY, expires)


class HttpServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.orig_iter = oa.PBKDF2_ITERATIONS
        oa.PBKDF2_ITERATIONS = 1000
        self.addCleanup(setattr, oa, "PBKDF2_ITERATIONS", self.orig_iter)

        self.store = oa.Store(os.path.join(self.tmp.name, "access.json"))
        self.store.data["admin"] = {"name": "boss", "must_change": False,
                                    **oa.hash_password("CorrectHorse!1", iterations=1000)}
        self.store.save()

        self.fake_r2 = FakeR2([
            ("good.jar", 123, "2026-12-27T01:02:03Z", "etag1"),
            ("bad..name.jar", 10, "2026-12-27T01:02:03Z", "etag2"),
            ("ctrl\x07.jar", 10, "2026-12-27T01:02:03Z", "etag3"),
            (" spaced.jar ", 15, "2026-12-27T01:02:03Z", "etag4"),
        ])

        self.orig_handler_state = (
            oa.Handler.store, oa.Handler.r2config, oa.Handler.upload_dir,
            oa.Handler.secure_cookie, dict(oa.Handler.admin_sessions),
        )
        oa.Handler.store = self.store
        oa.Handler.upload_dir = os.path.join(self.tmp.name, "uploads")
        os.makedirs(oa.Handler.upload_dir, exist_ok=True)
        oa.Handler.secure_cookie = False
        oa.Handler.admin_sessions.clear()
        oa.Handler.invalidate_mods_cache()

        r2cfg = mock.Mock()
        r2cfg.load.return_value = {"endpoint": TEST_ENDPOINT, "bucket": TEST_BUCKET,
                                   "access_key": TEST_ACCESS_KEY, "secret_key": TEST_SECRET_KEY}
        r2cfg.client.return_value = self.fake_r2
        oa.Handler.r2config = r2cfg

        for lim in (oa.LOGIN_FAIL_IP, oa.LOGIN_FAIL_USER, oa.REGISTER_IP, oa.ADMIN_FAIL_IP, oa.API_IP):
            lim.events.clear()
            lim.in_flight.clear()

        self.server = oa.Server(("127.0.0.1", 0), oa.Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop_server)

    def _stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        (oa.Handler.store, oa.Handler.r2config, oa.Handler.upload_dir,
         oa.Handler.secure_cookie, orig_sessions) = self.orig_handler_state
        oa.Handler.admin_sessions.clear()
        oa.Handler.admin_sessions.update(orig_sessions)
        oa.Handler.invalidate_mods_cache()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, dict(resp.getheaders()), resp.read().decode("utf-8", "replace")
        finally:
            conn.close()

    def admin_login_and_csrf(self):
        body = urlencode({"username": "boss", "password": "CorrectHorse!1"})
        status, hdrs, _ = self.request("POST", "/admin/login", body=body,
                                       headers={"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 303)
        cookie = hdrs["Set-Cookie"].split(";", 1)[0]
        status, _, html_body = self.request("GET", "/admin", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        csrf = re.search(r'name="csrf" value="([^"]+)"', html_body).group(1)
        return cookie, csrf, html_body

    def test_bad_origin_checks_scheme_and_host(self):
        oa.Handler.secure_cookie = True
        handler = object.__new__(oa.Handler)
        handler.secure_cookie = True
        for origin, host, expected_bad in (
            (None, "access.setupr.xyz:6767", False),
            ("https://access.setupr.xyz:6767", "access.setupr.xyz:6767", False),
            ("http://access.setupr.xyz:6767", "access.setupr.xyz:6767", True),
            ("https://evil.example.com", "access.setupr.xyz:6767", True),
            ("null", "access.setupr.xyz:6767", True),
            ("https://access.setupr.xyz:6767", "", True),
        ):
            hdrs = {"Host": host}
            if origin is not None:
                hdrs["Origin"] = origin
            handler.headers = hdrs
            self.assertEqual(handler.bad_origin(), expected_bad, (origin, host))

    def test_admin_pages_have_no_inline_styles_and_login_checks_origin(self):
        status, _, _ = self.request(
            "POST", "/admin/login",
            body=urlencode({"username": "boss", "password": "CorrectHorse!1"}),
            headers={"Content-Type": "application/x-www-form-urlencoded", "Origin": "https://evil.example.com"},
        )
        self.assertEqual(status, 400)

        # Oversized body returns 400 without consuming ADMIN_FAIL_IP.
        status, _, _ = self.request(
            "POST", "/admin/login",
            body="x" * (oa.MAX_BODY + 1),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(status, 400)
        self.assertFalse(oa.ADMIN_FAIL_IP.events)

        cookie, csrf, home_html = self.admin_login_and_csrf()
        self.assertNotIn("style=", home_html)
        oa.Handler.r2config.load.return_value = {"endpoint": TEST_ENDPOINT + "/", "bucket": " " + TEST_BUCKET + " ",
                                                  "access_key": TEST_ACCESS_KEY, "secret_key": TEST_SECRET_KEY}
        status, _, files_html = self.request("GET", "/admin/files", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertNotIn("style=", files_html)
        self.assertIn(f'value="{TEST_ENDPOINT}/{TEST_BUCKET}"', files_html)
        status, _, css = self.request("GET", "/admin.css")
        self.assertEqual(status, 200)
        self.assertIn(".inline{", css)
        self.assertIn(".r{", css)
        self.assertIn(".nowrap{", css)
        self.assertTrue(csrf)

    def test_admin_credentials_rejects_overlong_current_password(self):
        long_pw = "A" * oa.PASSWORD_MAX
        self.store.data["admin"] = {"name": "boss", "must_change": False,
                                    **oa.hash_password(long_pw, iterations=1000)}
        self.store.save()
        status, hdrs, _ = self.request(
            "POST", "/admin/login",
            body=urlencode({"username": "boss", "password": long_pw}),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(status, 303)
        cookie = hdrs["Set-Cookie"].split(";", 1)[0]
        _, _, html_body = self.request("GET", "/admin", headers={"Cookie": cookie})
        csrf = re.search(r'name="csrf" value="([^"]+)"', html_body).group(1)
        status, _, resp_html = self.request(
            "POST", "/admin/credentials",
            body=urlencode({"csrf": csrf, "current": long_pw + "X", "username": "boss",
                            "password": "NewPassword!234", "password2": "NewPassword!234"}),
            headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(status, 400)
        self.assertIn("current password is wrong", resp_html)

    def test_upload_multipart_case_insensitive_partial_failure_and_delete_spaces(self):
        cookie, csrf, _ = self.admin_login_and_csrf()
        boundary = "TestBoundary123"
        payload = make_multipart(
            boundary,
            [("csrf", csrf)],
            [("file", "good_new.jar", make_jar_bytes()), ("file", "fake.jar", b"PK\x03\x04bad")],
        )
        # Reject spoofed content-type prefix.
        status, _, _ = self.request(
            "POST", "/admin/files/upload", body=payload,
            headers={"Cookie": cookie, "Content-Type": f"multipart/form-data-evil; boundary={boundary}"},
        )
        self.assertEqual(status, 400)

        # Accept mixed-case Multipart/Form-Data and quoted Boundary parameter.
        status, _, _ = self.request(
            "POST", "/admin/files/upload", body=payload,
            headers={"Cookie": cookie, "Content-Type": f'Multipart/Form-Data; Boundary="{boundary}"'},
        )
        self.assertEqual(status, 303)
        self.assertIn("good_new.jar", self.fake_r2.uploaded)
        self.assertNotIn("fake.jar", self.fake_r2.uploaded)

        status, _, files_html = self.request("GET", "/admin/files", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertIn("Uploaded 1 of 2.", files_html)
        self.assertNotIn("These did not go up:", files_html)
        self.assertIn("Failed: fake.jar", files_html)
        self.assertIn("Uploaded: good_new.jar", files_html)

        # Delete preserves leading/trailing spaces in key name.
        status, _, _ = self.request(
            "POST", "/admin/files/delete",
            body=urlencode({"csrf": csrf, "key": " spaced.jar "}),
            headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(status, 303)
        self.assertEqual(self.fake_r2.deleted, [" spaced.jar "])

    def test_api_register_precheck_and_api_mods_filter(self):
        status, _, body = self.request(
            "POST", "/api/register",
            body=json.dumps({"username": "Alice_1", "password": "Password123"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        token = json.loads(body)["token"]
        self.store.data["whitelist"]["alice_1"] = {"name": "Alice_1", "added": oa.now()}
        self.store.save()

        with mock.patch.object(oa, "hash_password", side_effect=AssertionError("should not hash duplicate")):
            status, _, _ = self.request(
                "POST", "/api/register",
                body=json.dumps({"username": "alice_1", "password": "Password123"}),
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(status, 409)

        status, _, body = self.request("GET", "/api/mods", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(status, 200)
        names = [f["name"] for f in json.loads(body)["files"]]
        self.assertEqual(names, ["good.jar"])

    def test_api_mods_etag_304_windows_invalid_names_and_empty_login(self):
        # Empty username/password rejected immediately without PBKDF2 hashing.
        with mock.patch.object(oa, "check_password", side_effect=AssertionError("should not hash empty creds")):
            for payload in ({"username": "", "password": "Password123"}, {"username": "   ", "password": "x"},
                            {"username": "Alice", "password": ""}):
                status, _, _ = self.request(
                    "POST", "/api/login",
                    body=json.dumps(payload),
                    headers={"Content-Type": "application/json"},
                )
                self.assertEqual(status, 400)

        status, _, body = self.request(
            "POST", "/api/register",
            body=json.dumps({"username": "Bob_2", "password": "Password123"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        token = json.loads(body)["token"]
        self.store.data["whitelist"]["bob_2"] = {"name": "Bob_2", "added": oa.now()}
        self.store.save()

        self.fake_r2.items.append(("bad:win?.jar", 10, "2026-12-27T01:02:03Z", "etag-win"))
        self.fake_r2.items.append((" leadspace.jar", 10, "2026-12-27T01:02:03Z", "etag-sp"))
        self.fake_r2.items.append(("CON.jar", 10, "2026-12-27T01:02:03Z", "etag-con"))
        self.fake_r2.items.append(("nul.mod.jar", 10, "2026-12-27T01:02:03Z", "etag-nul"))

        status, hdrs, body = self.request("GET", "/api/mods", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(status, 200)
        etag = hdrs.get("ETag")
        self.assertTrue(etag and etag.startswith('"'))
        self.assertEqual([f["name"] for f in json.loads(body)["files"]], ["good.jar"])

        # Conditional GET with matching ETag returns 304 without body.
        status, hdrs304, body304 = self.request(
            "GET", "/api/mods",
            headers={"Authorization": f"Bearer {token}", "If-None-Match": f'W/{etag}'},
        )
        self.assertEqual(status, 304)
        self.assertEqual(hdrs304.get("ETag"), etag)
        self.assertEqual(body304, "")

        # Adding a mod changes the ETag and returns 200 with updated listing.
        self.fake_r2.items.append(("second.jar", 456, "2026-12-27T01:03:00Z", "etag-second"))
        oa.Handler.invalidate_mods_cache()
        status, hdrs2, body2 = self.request(
            "GET", "/api/mods",
            headers={"Authorization": f"Bearer {token}", "If-None-Match": etag},
        )
        self.assertEqual(status, 200)
        etag2 = hdrs2.get("ETag")
        self.assertNotEqual(etag2, etag)
        self.assertEqual(sorted(f["name"] for f in json.loads(body2)["files"]), ["good.jar", "second.jar"])

        # A case-only rename with identical size & R2 ETag must still invalidate the /api/mods ETag.
        self.fake_r2.items[-1] = ("Second.jar", 456, "2026-12-27T01:03:00Z", "etag-second")
        oa.Handler.invalidate_mods_cache()
        status, hdrs3, body3 = self.request(
            "GET", "/api/mods",
            headers={"Authorization": f"Bearer {token}", "If-None-Match": etag2},
        )
        self.assertEqual(status, 200)
        self.assertNotEqual(hdrs3.get("ETag"), etag2)
        self.assertEqual([f["name"] for f in json.loads(body3)["files"]], ["good.jar", "Second.jar"])

    def test_upload_rejects_duplicate_sanitized_names_and_spool_disk_error(self):
        cookie, csrf, _ = self.admin_login_and_csrf()
        boundary = "DupBoundary"
        payload = make_multipart(
            boundary,
            [("csrf", csrf)],
            [("file", "my mod.jar", make_jar_bytes()), ("file", "my_mod.jar", make_jar_bytes())],
        )
        status, _, _ = self.request(
            "POST", "/admin/files/upload", body=payload,
            headers={"Cookie": cookie, "Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        self.assertEqual(status, 303)
        status, _, files_html = self.request("GET", "/admin/files", headers={"Cookie": cookie})
        self.assertEqual(status, 200)
        self.assertIn("Uploaded 1 of 2.", files_html)
        self.assertIn("duplicate file name", files_html)

        with tempfile.TemporaryDirectory() as tmp:
            sp = oa.SpoolFile(tmp, "diskfull.jar")
            real_f = sp.f

            class FailingWriter:
                def write(self, _data):
                    raise OSError("No space left on device")

                def close(self):
                    real_f.close()

            sp.f = FailingWriter()
            with self.assertRaisesRegex(oa.UploadRejected, "disk space"):
                sp.write(b"abc")
            self.assertFalse(os.path.exists(sp.path))

    def test_main_rejects_only_key_without_cert(self):
        import contextlib
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(sys, "argv", ["oalgo_access.py", "--data", tmp, "--key", os.path.join(tmp, "k.pem")]):
                with contextlib.redirect_stdout(io.StringIO()):
                    with self.assertRaises(SystemExit) as ctx:
                        oa.main()
            self.assertIn("--cert and --key", str(ctx.exception))

    def test_rate_limiter_lru_eviction_and_atomic_reservations(self):
        limiter = oa.RateLimiter(limit=2, window=60, max_keys=4)
        with mock.patch.object(oa.time, "monotonic", return_value=10.0):
            limiter.hit("k1")
            limiter.hit("k2")
            limiter.hit("k3")
        with mock.patch.object(oa.time, "monotonic", return_value=15.0):
            # Touch k1 so it becomes the most recently used key, then trigger eviction with k5.
            limiter.hit("k1")
            limiter.hit("k4")
            limiter.hit("k5")
            self.assertIn("k1", limiter.events)
            self.assertNotIn("k2", limiter.events)

        # In-flight reservations block concurrent overshoot even before PBKDF2 finishes.
        rlim = oa.RateLimiter(limit=2, window=60, max_keys=10)
        self.assertTrue(rlim.reserve("ip1"))
        self.assertTrue(rlim.reserve("ip1"))
        self.assertFalse(rlim.reserve("ip1"))
        rlim.release("ip1", record_hit=True)
        self.assertFalse(rlim.reserve("ip1"))
        rlim.release("ip1", record_hit=False)
        self.assertTrue(rlim.reserve("ip1"))
        rlim.release("ip1", record_hit=False)

    def test_sigv4_headers_deterministic_signature_and_ssl_context_cached(self):
        host = TEST_ENDPOINT.split("://", 1)[1]
        h1 = oa.sigv4_headers("GET", host, "/mod/test.jar", {"list-type": "2"}, {}, oa.EMPTY_SHA256,
                              TEST_ACCESS_KEY, TEST_SECRET_KEY, amz_date="20261227T000000Z")
        h2 = oa.sigv4_headers("GET", host, "/mod/test.jar", {"list-type": "2"}, {}, oa.EMPTY_SHA256,
                              TEST_ACCESS_KEY, TEST_SECRET_KEY, amz_date="20261227T000000Z")
        self.assertEqual(h1["authorization"], h2["authorization"])
        self.assertIn("Credential=TESTKEY0000000001/20261227/auto/s3/aws4_request", h1["authorization"])
        self.assertIn("SignedHeaders=host;x-amz-content-sha256;x-amz-date", h1["authorization"])
        self.assertRegex(h1["authorization"], r"Signature=[0-9a-f]{64}$")

        ctx1 = oa._get_ssl_context()
        ctx2 = oa._get_ssl_context()
        self.assertIs(ctx1, ctx2)

    def test_r2_list_iterparse_handles_pagination_and_keeps_session(self):
        client = oa.R2(TEST_ENDPOINT, TEST_BUCKET, TEST_ACCESS_KEY, TEST_SECRET_KEY)
        page1 = (
            b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            b'<IsTruncated>true</IsTruncated><NextContinuationToken>p2</NextContinuationToken>'
            b'<Contents><Key>a.jar</Key><Size>11</Size><LastModified>2026-12-27T00:00:00Z</LastModified>'
            b'<ETag>"e1"</ETag></Contents></ListBucketResult>'
        )
        page2 = (
            b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
            b'<IsTruncated>false</IsTruncated>'
            b'<Contents><Key>b.jar</Key><Size>22</Size><LastModified>2026-12-27T00:01:00Z</LastModified>'
            b'<ETag>"e2"</ETag></Contents></ListBucketResult>'
        )
        with mock.patch.object(client, "request", side_effect=[(200, page1), (200, page2)]) as req:
            items = client.list()
        self.assertEqual(req.call_count, 2)
        self.assertEqual(items, [
            ("a.jar", 11, "2026-12-27T00:00:00Z", "e1"),
            ("b.jar", 22, "2026-12-27T00:01:00Z", "e2"),
        ])

    def test_read_multipart_enforces_total_deadline_and_chunk_split(self):
        boundary = "SplitB"
        payload = make_multipart(boundary, [("csrf", "tok123")], [("file", "a.jar", b"X" * 70000)])
        fields, files = {}, {}

        class ChunkWriter:
            def __init__(self, name):
                self.name = name
                self.buf = bytearray()

            def write(self, data):
                self.buf.extend(data)

            def close(self):
                files[self.name] = bytes(self.buf)

        oa.read_multipart(io.BytesIO(payload), len(payload), boundary.encode("latin-1"),
                          lambda k, v: fields.__setitem__(k, v), lambda _n, fn: ChunkWriter(fn))
        self.assertEqual(fields["csrf"], b"tok123")
        self.assertEqual(files["a.jar"], b"X" * 70000)

        with self.assertRaisesRegex(oa.UploadRejected, "too long"):
            oa.read_multipart(io.BytesIO(payload), len(payload), boundary.encode("latin-1"),
                              lambda _k, _v: None, lambda _n, fn: ChunkWriter(fn),
                              deadline=oa.time.monotonic() - 1.0)

    def test_api_login_me_logout_and_session_cap(self):
        status, _, body = self.request(
            "POST", "/api/register",
            body=json.dumps({"username": "Player1", "password": "Password123"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        tok0 = json.loads(body)["token"]

        # Unwhitelisted /api/me returns access=False.
        status, _, body = self.request("GET", "/api/me", headers={"Authorization": f"Bearer {tok0}"})
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["access"])

        # Wrong password returns 401; 6 logins cap at SESSIONS_PER_USER=5 (evicting tok0).
        status, _, _ = self.request(
            "POST", "/api/login",
            body=json.dumps({"username": "Player1", "password": "WrongPassword"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 401)
        last_tok = None
        for _ in range(oa.SESSIONS_PER_USER):
            st, _, b = self.request(
                "POST", "/api/login",
                body=json.dumps({"username": "Player1", "password": "Password123"}),
                headers={"Content-Type": "application/json"},
            )
            self.assertEqual(st, 200)
            last_tok = json.loads(b)["token"]

        st_evicted, _, _ = self.request("GET", "/api/me", headers={"Authorization": f"Bearer {tok0}"})
        self.assertEqual(st_evicted, 401)

        # Logout revokes active token.
        st_out, _, _ = self.request("POST", "/api/logout", headers={"Authorization": f"Bearer {last_tok}"})
        self.assertEqual(st_out, 200)
        st_after, _, _ = self.request("GET", "/api/me", headers={"Authorization": f"Bearer {last_tok}"})
        self.assertEqual(st_after, 401)

    def test_api_mods_cache_head_fastpath_hsts_and_js_cache(self):
        status, _, body = self.request(
            "POST", "/api/register",
            body=json.dumps({"username": "ModUser", "password": "Password123"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(status, 200)
        token = json.loads(body)["token"]
        # Non-whitelisted user gets 403.
        st_403, _, _ = self.request("GET", "/api/mods", headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(st_403, 403)
        st_401, _, _ = self.request("GET", "/api/mods")
        self.assertEqual(st_401, 401)

        self.store.data["whitelist"]["moduser"] = {"name": "ModUser", "added": oa.now()}
        self.store.save()
        with mock.patch.object(self.fake_r2, "list", wraps=self.fake_r2.list) as list_spy, \
                mock.patch.object(self.fake_r2, "presign_get", wraps=self.fake_r2.presign_get) as sign_spy:
            st1, h1, _ = self.request("GET", "/api/mods", headers={"Authorization": f"Bearer {token}"})
            st2, h2, _ = self.request("GET", "/api/mods", headers={"Authorization": f"Bearer {token}"})
            st_head, h_head, b_head = self.request("HEAD", "/api/mods", headers={"Authorization": f"Bearer {token}"})
            st_star, _, _ = self.request("GET", "/api/mods",
                                         headers={"Authorization": f"Bearer {token}", "If-None-Match": "*"})
            self.assertEqual((st1, st2, st_head, st_star), (200, 200, 200, 304))
            self.assertEqual(h1["ETag"], h2["ETag"])
            self.assertEqual(h_head["ETag"], h1["ETag"])
            self.assertEqual(b_head, "")
            self.assertEqual(list_spy.call_count, 1)
            # Only 2 GETs signed URLs for good.jar; HEAD skipped presigning completely.
            self.assertEqual(sign_spy.call_count, 2)

        # /admin.js gets public max-age caching; secure_cookie=True emits HSTS header.
        oa.Handler.secure_cookie = True
        st_js, h_js, _ = self.request("GET", "/admin.js")
        self.assertEqual(st_js, 200)
        self.assertIn("max-age=86400", h_js.get("Cache-Control", ""))
        self.assertIn("max-age=31536000", h_js.get("Strict-Transport-Security", ""))

    def test_admin_login_blank_pw_and_credentials_skips_third_pbkdf2(self):
        with mock.patch.object(oa, "check_password", side_effect=AssertionError("should not hash blank pw")):
            st, _, _ = self.request(
                "POST", "/admin/login",
                body=urlencode({"username": "boss", "password": ""}),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            self.assertEqual(st, 401)
        # Clear failed blank attempt, sign in, and change password: check_password runs ONCE (not twice).
        oa.ADMIN_FAIL_IP.events.clear()
        cookie, csrf, _ = self.admin_login_and_csrf()
        with mock.patch.object(oa, "check_password", wraps=oa.check_password) as cp_spy:
            st, _, resp_html = self.request(
                "POST", "/admin/credentials",
                body=urlencode({"csrf": csrf, "current": "CorrectHorse!1", "username": "boss",
                                "password": "CorrectHorse!1", "password2": "CorrectHorse!1"}),
                headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
            )
            self.assertEqual(st, 400)
            self.assertIn("not the current one", resp_html)
            self.assertEqual(cp_spy.call_count, 1)

        # Valid change invalidates any other admin session.
        oa.Handler.admin_sessions["other-tok"] = {"csrf": "x", "created": oa.time.monotonic(), "seen": oa.time.monotonic()}
        st, _, _ = self.request(
            "POST", "/admin/credentials",
            body=urlencode({"csrf": csrf, "current": "CorrectHorse!1", "username": "boss2",
                            "password": "BrandNewPassword!99", "password2": "BrandNewPassword!99"}),
            headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(st, 303)
        self.assertNotIn("other-tok", oa.Handler.admin_sessions)

    def test_admin_play_whitelist_and_account_delete_invalidate_sessions(self):
        st, _, body = self.request(
            "POST", "/api/register",
            body=json.dumps({"username": "Target_9", "password": "Password123"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(st, 200)
        user_tok = json.loads(body)["token"]

        cookie, csrf, _ = self.admin_login_and_csrf()
        # Play toggle off with blank message falls back to default message.
        st, _, _ = self.request(
            "POST", "/admin/play",
            body=urlencode({"csrf": csrf, "message": "   "}),
            headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(st, 303)
        _, _, me_body = self.request("GET", "/api/me", headers={"Authorization": f"Bearer {user_tok}"})
        play = json.loads(me_body)["play"]
        self.assertFalse(play["enabled"])
        self.assertEqual(play["message"], oa.PLAY_OFF_DEFAULT)

        # Whitelist add & remove.
        st, _, _ = self.request(
            "POST", "/admin/whitelist/add",
            body=urlencode({"csrf": csrf, "username": "Target_9"}),
            headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(st, 303)
        self.assertTrue(self.store.is_whitelisted("target_9"))
        st, _, _ = self.request(
            "POST", "/admin/whitelist/remove",
            body=urlencode({"csrf": csrf, "username": "target_9"}),
            headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(st, 303)
        self.assertFalse(self.store.is_whitelisted("target_9"))

        # Account delete drops all sessions immediately.
        st, _, _ = self.request(
            "POST", "/admin/account/delete",
            body=urlencode({"csrf": csrf, "username": "target_9"}),
            headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(st, 303)
        st_me, _, _ = self.request("GET", "/api/me", headers={"Authorization": f"Bearer {user_tok}"})
        self.assertEqual(st_me, 401)

    def _api(self, method, path, token=None, obj=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        st, _, body = self.request(method, path, body=json.dumps(obj) if obj else None, headers=headers)
        return st, json.loads(body)

    def _admin_post(self, path, cookie, **fields):
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        if cookie:
            headers["Cookie"] = cookie
        st, hdrs, _ = self.request("POST", path, body=urlencode(fields), headers=headers)
        return st, hdrs.get("Location")

    def test_admin_developer_role_is_reported_persisted_and_gives_no_access(self):
        account = {"username": "Dev_1", "password": "Password123"}
        st, reply = self._api("POST", "/api/register", obj=account)
        self.assertEqual(st, 200)
        self.assertIs(reply["developer"], False)
        token = reply["token"]
        cookie, csrf, page = self.admin_login_and_csrf()
        self.assertIn("Make dev", page)
        self.assertNotIn("Remove dev", page)

        # The posted value is the wanted state: sending it twice keeps it on.
        for _ in range(2):
            self.assertEqual(self._admin_post("/admin/account/developer", cookie, csrf=csrf, username="dev_1", developer="1"),
                             (303, "/admin?m=dev_on"))
        self.assertIs(self._api("GET", "/api/me", token)[1]["developer"], True)
        self.assertIs(self._api("POST", "/api/login", obj=account)[1]["developer"], True)
        self.assertTrue(oa.Store(self.store.path).is_developer("dev_1"))
        self.assertIn("Remove dev", self.request("GET", "/admin", headers={"Cookie": cookie})[2])

        # Being a developer does not replace the whitelist.
        self.assertIs(self._api("GET", "/api/me", token)[1]["access"], False)
        self.assertEqual(self._api("GET", "/api/mods", token)[0], 403)

        self.assertEqual(self._admin_post("/admin/account/developer", cookie, csrf=csrf, username="dev_1", developer="0"),
                         (303, "/admin?m=dev_off"))
        self.assertIs(self._api("GET", "/api/me", token)[1]["developer"], False)
        self.assertFalse(oa.Store(self.store.path).is_developer("dev_1"))

    def test_admin_developer_role_needs_admin_form_and_existing_account(self):
        account = {"username": "Dev_2", "password": "Password123"}
        _, reply = self._api("POST", "/api/register", obj=account)
        cookie, csrf, _ = self.admin_login_and_csrf()
        path = "/admin/account/developer"

        self.assertEqual(self._admin_post(path, None, csrf=csrf, username="dev_2", developer="1"), (303, "/admin/login"))
        self.assertEqual(self._admin_post(path, cookie, csrf="wrong", username="dev_2", developer="1")[0], 400)
        self.assertIs(self._api("GET", "/api/me", reply["token"])[1]["developer"], False)

        self.assertEqual(self._admin_post(path, cookie, csrf=csrf, username="nobody", developer="1"), (303, "/admin?m=gone"))
        self.assertNotIn("nobody", self.store.data["users"])

        # Whoever registers a deleted developer's name starts as a normal player.
        self._admin_post(path, cookie, csrf=csrf, username="dev_2", developer="1")
        self.assertTrue(self.store.is_developer("dev_2"))
        self._admin_post("/admin/account/delete", cookie, csrf=csrf, username="dev_2")
        st, reply = self._api("POST", "/api/register", obj=account)
        self.assertEqual(st, 200)
        self.assertIs(reply["developer"], False)

    def test_api_mods_development_channel_is_for_whitelisted_developers(self):
        dev_r2 = FakeR2([("dev.jar", 5, "2026-12-30T01:02:03Z", "etag-dev")])
        buckets = {None: self.fake_r2, "development": dev_r2}
        oa.Handler.r2config.client.side_effect = lambda bucket=None: buckets[bucket]
        tokens = {}
        for name, listed, developer in (("Dev_1", True, True), ("Player_1", True, False), ("Dev_2", False, True)):
            _, reply = self._api("POST", "/api/register", obj={"username": name, "password": "Password123"})
            tokens[name] = reply["token"]
            if listed:
                self.store.data["whitelist"][name.lower()] = {"name": name, "added": oa.now()}
            if developer:
                self.store.data["users"][name.lower()]["developer"] = True
        development = "/api/mods?channel=development"

        st, reply = self._api("GET", development, tokens["Dev_1"])
        self.assertEqual((st, reply["channel"], [f["name"] for f in reply["files"]]), (200, "development", ["dev.jar"]))
        for path in ("/api/mods", "/api/mods?channel=main"):
            for name in ("Dev_1", "Player_1"):
                st, reply = self._api("GET", path, tokens[name])
                self.assertEqual((st, reply["channel"], [f["name"] for f in reply["files"]]), (200, "main", ["good.jar"]))

        self.assertEqual(self._api("GET", development, tokens["Player_1"])[0], 403)
        self.assertEqual(self._api("GET", development, tokens["Dev_2"])[0], 403)
        self.assertEqual(self._api("GET", development)[0], 401)
        self.assertEqual(self._api("GET", "/api/mods?channel=mod", tokens["Dev_1"])[0], 400)

        # An empty development bucket must not look like "remove every mod".
        dev_r2.items = []
        oa.Handler.invalidate_mods_cache()
        self.assertEqual(self._api("GET", development, tokens["Dev_1"])[0], 503)

    def test_r2config_client_can_use_the_development_bucket(self):
        cfg = oa.R2Config(os.path.join(self.tmp.name, "r2.json"))
        cfg.save({"endpoint": TEST_ENDPOINT, "bucket": TEST_BUCKET,
                  "access_key": TEST_ACCESS_KEY, "secret_key": TEST_SECRET_KEY})
        self.assertEqual(cfg.client().bucket, TEST_BUCKET)
        self.assertEqual(cfg.client(oa.R2_DEVELOPMENT_BUCKET).bucket, "development")

    def test_upload_and_delete_invalidate_mods_cache(self):
        cookie, csrf, _ = self.admin_login_and_csrf()
        oa.Handler._mods_cache[("obj", id(self.fake_r2))] = (oa.time.monotonic(), list(self.fake_r2.items))
        boundary = "CacheInvB"
        payload = make_multipart(boundary, [("csrf", csrf)], [("file", "fresh.jar", make_jar_bytes())])
        st, _, _ = self.request(
            "POST", "/admin/files/upload", body=payload,
            headers={"Cookie": cookie, "Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        self.assertEqual(st, 303)
        self.assertEqual(oa.Handler._mods_cache, {})

        oa.Handler._mods_cache[("obj", id(self.fake_r2))] = (oa.time.monotonic(), list(self.fake_r2.items))
        st, _, _ = self.request(
            "POST", "/admin/files/delete",
            body=urlencode({"csrf": csrf, "key": "good.jar"}),
            headers={"Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"},
        )
        self.assertEqual(st, 303)
        self.assertEqual(oa.Handler._mods_cache, {})

    def test_concurrent_login_respects_pbkdf2_rate_limit_reservation(self):
        self.request(
            "POST", "/api/register",
            body=json.dumps({"username": "BurstUser", "password": "Password123"}),
            headers={"Content-Type": "application/json"},
        )
        oa.LOGIN_FAIL_IP.limit = 2
        oa.LOGIN_FAIL_USER.limit = 2
        self.addCleanup(setattr, oa.LOGIN_FAIL_IP, "limit", 10)
        self.addCleanup(setattr, oa.LOGIN_FAIL_USER, "limit", 10)
        statuses = []
        errors = []
        lock = threading.Lock()
        # Use 4 threads (== MAX_PER_IP) so none are dropped by the per-IP socket cap.
        barrier = threading.Barrier(4)

        def try_bad():
            try:
                barrier.wait(timeout=5)
                st, _, _ = self.request(
                    "POST", "/api/login",
                    body=json.dumps({"username": "BurstUser", "password": "WrongPassword"}),
                    headers={"Content-Type": "application/json"},
                )
                with lock:
                    statuses.append(st)
            except Exception as exc:
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=try_bad) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=5)
        self.assertEqual(errors, [])
        self.assertEqual(statuses.count(401), 2)
        self.assertEqual(statuses.count(429), 2)

    def test_deprecated_kairavk_filtered_from_api_mods_and_blocked_from_upload(self):
        self.fake_r2.items = [
            ("iris-neoforge-1.12.5+mc26.4.1.jar", 1024, "2027-01-01T00:00:00Z", "etag-iris"),
            ("kaira-fractal-vulkan-26.4-1.0.0.jar", 457309, "2027-01-01T00:00:00Z", "etag-kvk"),
            ("kairavk-1.0.0.jar", 1000, "2027-01-01T00:00:00Z", "etag-kvk2"),
            ("_oalgomind-1.0.0-mc26.4.jar", 2048, "2027-01-01T00:00:00Z", "etag-mind"),
        ]
        oa.Handler.invalidate_mods_cache()
        self.store.data["whitelist"]["player1"] = {"added": oa.now(), "by": "admin"}
        self.store.save()
        st, _, body = self.request(
            "POST", "/api/register",
            body=json.dumps({"username": "Player1", "password": "Password123"}),
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(st, 200)
        token = json.loads(body)["token"]
        st, _, body = self.request(
            "GET", "/api/mods",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(st, 200)
        names = [f["name"] for f in json.loads(body)["files"]]
        self.assertEqual(names, ["iris-neoforge-1.12.5+mc26.4.1.jar", "_oalgomind-1.0.0-mc26.4.jar"])

        spool = oa.SpoolFile(self.tmp.name, "kaira-fractal-vulkan-26.4-1.0.0.jar")
        self.assertIsNotNone(spool.error)
        self.assertIn("removed from the pack", spool.error)
        spool.discard()


if __name__ == "__main__":
    unittest.main()
