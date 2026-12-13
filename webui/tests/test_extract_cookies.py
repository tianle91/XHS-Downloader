import unittest

from webui.scripts.extract_cookies import extract
from source.module.manager import Manager


class CookieTests(unittest.TestCase):
    def test_scope_duplicates_and_quoting(self):
        session = "#HttpOnly_.rednote.com\tTRUE\t/\tTRUE\t0\tweb_session\ttest"
        rows = [
            "# Netscape HTTP Cookie File",
            session,
            session,
            'www.rednote.com\tFALSE\t/\tTRUE\t0\tg_state\t{"x":1,"y":2}',
            ".rednote.com.evil.org\tTRUE\t/\tTRUE\t0\ta1\tother",
            ".xiaohongshu.com\tTRUE\t/\tTRUE\t0\ta1\tother",
            ".rednote.com\tTRUE\t/\tTRUE\t1\texpired\told",
            ".rednote.com\tTRUE\t/private\tTRUE\t0\tprivate\tother",
        ]
        header, names = extract(rows, "rednote.com")
        self.assertEqual(names, ["web_session", "g_state"])
        self.assertEqual(
            Manager.cookie_str_to_dict(header),
            {"web_session": "test", "g_state": '{"x":1,"y":2}'},
        )
        self.assertEqual(extract(rows, "xiaohongshu.com")[0], "a1=other")

    def test_empty_or_conflicting_export(self):
        row = ".rednote.com\tTRUE\t/\tTRUE\t0\ta1\t"
        for rows in ([], [row + "one", row + "two"], [".rednote.com\tbad"]):
            with self.assertRaises(ValueError):
                extract(rows, "rednote.com")
