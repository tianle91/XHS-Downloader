import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

from curl_cffi.requests.cookies import Cookies
from fastapi import HTTPException

from webui.app import BatchOptions, CookieImport, Job, _run_job, validate_cookies
from webui.cookies import MAX_COOKIE_FILE_BYTES, parse_cookies_txt

HEADER = "# Netscape HTTP Cookie File\n"
EXPORT = HEADER + (
    "#HttpOnly_.rednote.com\tTRUE\t/\tTRUE\t0\tweb_session\trednote-session\n"
    ".xiaohongshu.com\tTRUE\t/explore\tFALSE\t4102444800\tweb_session\txhs-session\n"
    "www.rednote.com\tFALSE\t/\tTRUE\t\ta1\thost-only\n"
    ".example.com\tTRUE\t/\tFALSE\t0\tunrelated\tignore-me\n"
)


class CookieParsingTest(unittest.TestCase):
    def test_browser_export_preserves_scope_and_session_cookies(self):
        cookies = list(parse_cookies_txt("\ufeff" + EXPORT.replace("\n", "\r\n")))
        self.assertEqual(len(cookies), 3)
        self.assertEqual(cookies[0].domain, ".rednote.com")
        self.assertTrue(cookies[0].secure)
        self.assertTrue(cookies[0].has_nonstandard_attr("HttpOnly"))
        self.assertIsNone(cookies[0].expires)
        self.assertEqual(cookies[1].path, "/explore")
        self.assertEqual(cookies[1].value, "xhs-session")
        self.assertFalse(cookies[2].domain_specified)

    def test_expired_cookies_and_lookalike_domains_are_ignored(self):
        jar = parse_cookies_txt(EXPORT + (
            ".rednote.com\tTRUE\t/\tTRUE\t1\texpired\told\n"
            ".evilrednote.com\tTRUE\t/\tTRUE\t0\tlookalike\tbad\n"
            ".rednote.com.evil.com\tTRUE\t/\tTRUE\t0\tsuffix\tbad\n"
        ))
        self.assertEqual(len(jar), 3)

    def test_rejects_invalid_files_without_echoing_cookie_values(self):
        invalid = [
            "not a cookie export", HEADER,
            HEADER + ".example.com\tTRUE\t/\tTRUE\t0\tsecret\tvalue\n",
            HEADER + ".rednote.com\tTRUE\t/\tTRUE\t1\tsecret\tvalue\n",
            HEADER + "secret-value\n",
            HEADER + ".rednote.com\tFALSE\t/\tTRUE\t0\ta1\tsecret-value\n",
            HEADER + ".rednote.com\tTRUE\t/\tTRUE\tnope\ta1\tsecret-value\n",
            HEADER + ".rednote.com\tTRUE\t/\tTRUE\t0\ta1\tsecret;injection\n",
        ]
        for content in invalid:
            with self.subTest(content=content), self.assertRaises(ValueError) as caught:
                parse_cookies_txt(content)
            self.assertNotIn("secret", str(caught.exception))

    def test_size_limit(self):
        with self.assertRaisesRegex(ValueError, "1 MiB"):
            parse_cookies_txt("x" * (MAX_COOKIE_FILE_BYTES + 1))

    def test_file_takes_precedence_over_pasted_cookie(self):
        options = BatchOptions(links="x", cookie="a1=manual", cookies_txt=EXPORT)
        self.assertEqual(options.engine_kwargs(Path("/tmp/work"))["cookie"], "")
        self.assertNotIn("cookies_txt", options.model_dump())
        self.assertNotIn("rednote-session", repr(options))


class CookieIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def test_validation_returns_count_or_safe_error(self):
        self.assertEqual(await validate_cookies(CookieImport(content=EXPORT)), {"count": 3})
        with self.assertRaises(HTTPException) as caught:
            await validate_cookies(CookieImport(content=HEADER + "secret-value"))
        self.assertEqual(caught.exception.status_code, 400)
        self.assertNotIn("secret-value", caught.exception.detail)

    async def test_scoped_jar_is_installed_before_link_resolution(self):
        engine = MagicMock()
        engine.manager.request_client.cookies = Cookies({"stale": "old-job"})

        async def resolve(url):
            cookies = list(engine.manager.request_client.cookies.jar)
            self.assertEqual(len(cookies), 3)
            self.assertEqual(cookies[0].domain, ".rednote.com")
            return [url]

        engine.extract_links = AsyncMock(side_effect=resolve)
        engine.extract = AsyncMock(return_value=[{"作品ID": "test"}])
        context = MagicMock()
        context.__aenter__ = AsyncMock(return_value=engine)
        context.__aexit__ = AsyncMock(return_value=False)
        job = Job(id="cookie-import-test")
        with (
            tempfile.TemporaryDirectory() as directory,
            patch("webui.app.DOWNLOAD_DIR", Path(directory)),
            patch("webui.app.XHS", return_value=context),
        ):
            await _run_job(job, BatchOptions(
                links="https://www.rednote.com/explore/test", cookies_txt=EXPORT,
            ))
        self.assertEqual(job.status, "done")
        self.assertEqual(job.success, 1)
        self.assertNotIn("rednote-session", str(job.public()))
