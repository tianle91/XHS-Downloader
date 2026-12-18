"""Tests for the Web UI's request model.

Stdlib only — run from the repository root with::

    uv run python -m unittest discover webui/tests

``BatchOptions`` is the boundary between the browser and the engine: it decides
which options are accepted and how they are translated into ``XHS(...)`` keyword
arguments. These tests pin that translation down.
"""

from __future__ import annotations

import time
import unittest
from pathlib import Path

from pydantic import ValidationError

from webui.app import (
    DATE_FORMATS,
    DEFAULT_DATE_FORMAT,
    FOLDER_NAME_LENGTH,
    JOB_TTL_SECONDS,
    JOBS,
    MAX_LOG_LINES,
    NAME_FIELDS,
    BatchOptions,
    Job,
    LinkEntry,
    _cleanup_expired,
    folder_for_link,
    looks_like_xhs_link,
    resolve_failure_detail,
)


class NameFieldsTest(unittest.TestCase):
    def test_defaults_to_publish_time_author_title(self) -> None:
        options = BatchOptions(links="x")
        self.assertEqual(options.name_fields, ["publish_time", "author", "title"])
        self.assertEqual(options.name_format(), "发布时间 作者昵称 作品标题")

    def test_maps_ui_ids_to_engine_tokens_in_click_order(self) -> None:
        options = BatchOptions(links="x", name_fields=["title", "likes", "publish_time"])
        self.assertEqual(options.name_format(), "作品标题 点赞数量 发布时间")

    def test_every_ui_id_maps_to_a_token(self) -> None:
        options = BatchOptions(links="x", name_fields=list(NAME_FIELDS))
        self.assertEqual(options.name_format().split(), list(NAME_FIELDS.values()))

    def test_rejects_an_empty_selection(self) -> None:
        # The UI disables Start instead of sending this, but an API client can.
        with self.assertRaises(ValidationError) as caught:
            BatchOptions(links="x", name_fields=[])
        self.assertIn("at least one", str(caught.exception))

    def test_rejects_unknown_fields_rather_than_dropping_them(self) -> None:
        with self.assertRaises(ValidationError) as caught:
            BatchOptions(links="x", name_fields=["title", "no_such_field"])
        self.assertIn("no_such_field", str(caught.exception))


class DateFormatTest(unittest.TestCase):
    def test_default_matches_the_engine(self) -> None:
        options = BatchOptions(links="x")
        self.assertEqual(options.date_format, DEFAULT_DATE_FORMAT)
        self.assertEqual(options.time_format(), "%Y-%m-%d_%H:%M:%S")

    def test_preset_resolves_to_a_strftime_pattern(self) -> None:
        options = BatchOptions(links="x", date_format="date_compact")
        self.assertEqual(options.time_format(), "%Y%m%d")

    def test_rejects_a_raw_strftime_pattern(self) -> None:
        # Only presets are accepted: the rendered value lands in a file name, so
        # a pattern such as %Y/%m/%d must not be able to inject a path separator.
        with self.assertRaises(ValidationError):
            BatchOptions(links="x", date_format="%Y/%m/%d")

    def test_no_preset_can_produce_a_path_separator(self) -> None:
        for name, pattern in DATE_FORMATS.items():
            with self.subTest(preset=name):
                self.assertNotIn("/", pattern)
                self.assertNotIn("\\", pattern)


class EnumRejectionTest(unittest.TestCase):
    """Every enum field rejects rather than silently coercing to a default.

    Two policies for the same kind of field is surprising, and a silent
    fallback turns a client's typo into a wrong-format download.
    """

    def test_rejects_an_unknown_image_format(self) -> None:
        with self.assertRaises(ValidationError) as caught:
            BatchOptions(links="x", image_format="gif")
        self.assertIn("gif", str(caught.exception))

    def test_rejects_an_unknown_video_preference(self) -> None:
        with self.assertRaises(ValidationError):
            BatchOptions(links="x", video_preference="fastest")

    def test_image_format_is_case_insensitive(self) -> None:
        self.assertEqual(BatchOptions(links="x", image_format="webp").image_format, "WEBP")


class JobTest(unittest.TestCase):
    def test_logs_are_bounded(self) -> None:
        # A large batch logs a line per file; the browser only renders the tail.
        job = Job(id="j")
        for i in range(MAX_LOG_LINES + 50):
            job.logs.append(str(i))
        self.assertEqual(len(job.logs), MAX_LOG_LINES)
        self.assertEqual(job.public()["logs"][-1], str(MAX_LOG_LINES + 49))

    def test_only_finished_jobs_expire(self) -> None:
        # A batch running longer than the TTL must not be swept out from under
        # the browser polling it.
        stale = time.time() - JOB_TTL_SECONDS - 1
        JOBS.clear()
        for status in ("pending", "running", "done", "error"):
            JOBS[status] = Job(id=status, status=status, created_at=stale)
        _cleanup_expired()
        self.assertEqual(sorted(JOBS), ["pending", "running"])
        JOBS.clear()

    def test_fresh_finished_jobs_survive(self) -> None:
        JOBS.clear()
        JOBS["j"] = Job(id="j", status="done")
        _cleanup_expired()
        self.assertIn("j", JOBS)
        JOBS.clear()

    def test_link_queue_rides_along_with_the_job_status(self) -> None:
        # The queue table is rendered from job.public()["links"], so the
        # per-link rows must survive serialization as plain dicts.
        job = Job(id="j")
        self.assertEqual(job.public()["links"], [])
        job.links = [
            LinkEntry(link="https://xhslink.com/a", state="done", files=2, size=10),
            LinkEntry(link="https://xhslink.com/b", state="failed", detail="error_code=300031"),
        ]
        links = job.public()["links"]
        self.assertEqual(links[0]["state"], "done")
        self.assertEqual(links[0]["files"], 2)
        self.assertEqual(links[0]["size"], 10)
        self.assertEqual(links[1]["detail"], "error_code=300031")


class EngineKwargsTest(unittest.TestCase):
    def test_uses_current_chrome_profile(self) -> None:
        kwargs = BatchOptions(links="x").engine_kwargs(Path("/tmp/work"))
        self.assertEqual(kwargs["impersonate"], "chrome")

    def test_isolation_policy_is_hard_coded(self) -> None:
        kwargs = BatchOptions(links="x").engine_kwargs(Path("/tmp/work"))
        self.assertFalse(kwargs["download_record"])  # never skip already-seen works
        self.assertFalse(kwargs["record_data"])  # never write the metadata DB
        self.assertFalse(kwargs["script_server"])
        self.assertEqual(kwargs["work_path"], "/tmp/work")

    def test_time_format_is_not_an_engine_kwarg(self) -> None:
        # It is applied to xhs.explore at run time instead; see _run_job.
        self.assertNotIn("time_format", BatchOptions(links="x").engine_kwargs(Path("/tmp/work")))

    def test_upper_cases_a_valid_image_format(self) -> None:
        kwargs = BatchOptions(links="x", image_format="webp").engine_kwargs(Path("/tmp/work"))
        self.assertEqual(kwargs["image_format"], "WEBP")

    def test_extra_nesting_is_off(self) -> None:
        # Every link the engine accepts resolves to exactly one work, and that
        # work already has its own folder. Either of these would nest one
        # redundant level inside it.
        kwargs = BatchOptions(links="x").engine_kwargs(Path("/tmp/work"))
        self.assertFalse(kwargs["author_archive"])
        self.assertFalse(kwargs["folder_mode"])

    def test_layout_is_not_configurable(self) -> None:
        # A client cannot re-enable the nesting the UI removed.
        options = BatchOptions(links="x", folder_mode=True, author_archive=True)
        self.assertFalse(hasattr(options, "folder_mode"))
        self.assertFalse(options.engine_kwargs(Path("/tmp/work"))["folder_mode"])

    def test_engine_folder_is_not_the_download_folder(self) -> None:
        # The engine's folder holds ExploreData.db and lives in a temp dir;
        # media is redirected per link via xhs.downloader.folder. See _run_job.
        kwargs = BatchOptions(links="x").engine_kwargs(Path("/tmp/work"))
        self.assertEqual(kwargs["folder_name"], "engine")

    def test_blank_proxy_becomes_none(self) -> None:
        kwargs = BatchOptions(links="x", proxy="  ").engine_kwargs(Path("/tmp/work"))
        self.assertIsNone(kwargs["proxy"])


class FolderForLinkTest(unittest.TestCase):
    WORK = "https://www.xiaohongshu.com/explore/65a1b2c3"

    def test_derives_the_folder_from_the_link(self) -> None:
        self.assertEqual(folder_for_link(self.WORK), "xiaohongshu.com_explore_65a1b2c3")

    def test_short_links_are_named_as_pasted(self) -> None:
        # A short link redirects to a canonical discovery/item URL. The folder
        # must be named after what the user typed, not what it resolves to, or
        # they end up hunting for a work id they never saw.
        self.assertEqual(
            folder_for_link("http://xhslink.com/o/3Gx5N7WOIHi"),
            "xhslink.com_o_3Gx5N7WOIHi",
        )

    def test_short_link_scheme_is_ignored(self) -> None:
        self.assertEqual(
            folder_for_link("http://xhslink.com/o/3Gx5N7WOIHi"),
            folder_for_link("https://xhslink.com/o/3Gx5N7WOIHi"),
        )

    def test_xsec_token_does_not_change_the_folder(self) -> None:
        # The token is dated. The same work pasted a day later must land in the
        # folder it already has, or the skip check would never fire.
        tokened = f"{self.WORK}?xsec_token=ABC123&source=web"
        self.assertEqual(folder_for_link(tokened), folder_for_link(self.WORK))

    def test_scheme_and_www_are_noise(self) -> None:
        for variant in (
            "http://www.xiaohongshu.com/explore/65a1b2c3",
            "https://xiaohongshu.com/explore/65a1b2c3",
            "www.xiaohongshu.com/explore/65a1b2c3",
        ):
            with self.subTest(variant=variant):
                self.assertEqual(folder_for_link(variant), folder_for_link(self.WORK))

    def test_different_works_get_different_folders(self) -> None:
        other = "https://www.xiaohongshu.com/explore/99z9z9z9"
        self.assertNotEqual(folder_for_link(other), folder_for_link(self.WORK))

    def test_result_is_a_single_safe_path_segment(self) -> None:
        for hostile in ("http://../../etc/passwd", "https://a/../../b", "https://a/b\\c"):
            with self.subTest(link=hostile):
                name = folder_for_link(hostile)
                self.assertNotIn("/", name)
                self.assertNotIn("\\", name)
                self.assertNotIn("..", name)
                self.assertFalse(name.startswith("."))

    def test_name_is_bounded(self) -> None:
        name = folder_for_link("https://xiaohongshu.com/" + "a" * 500)
        self.assertLessEqual(len(name), FOLDER_NAME_LENGTH)

    def test_never_empty(self) -> None:
        self.assertTrue(folder_for_link("https://"))
        self.assertTrue(folder_for_link("///"))


class LooksLikeXhsLinkTest(unittest.TestCase):
    def test_short_links_count_as_links(self) -> None:
        for token in (
            "http://xhslink.com/o/4tdMekPCLb6",
            "https://xhslink.cn/m/abc",
            "xhslink.com/o/4tdMekPCLb6",
        ):
            with self.subTest(token=token):
                self.assertTrue(looks_like_xhs_link(token))

    def test_full_note_urls_count_as_links(self) -> None:
        # Same shapes extract_links accepts (engine class regexes).
        for token in (
            "https://www.xiaohongshu.com/explore/65a1b2c3",
            "https://www.xiaohongshu.com/discovery/item/65a1b2c3",
            "https://www.rednote.com/discovery/item/65a1b2c3",
            "https://www.xiaohongshu.com/user/profile/abc/65a1b2c3?xsec_token=1",
        ):
            with self.subTest(token=token):
                self.assertTrue(looks_like_xhs_link(token))

    def test_follows_engine_shapes_not_any_host_path(self) -> None:
        # A domain match alone is not enough — only explore / item / profile.
        self.assertFalse(looks_like_xhs_link("https://www.xiaohongshu.com/search/foo"))
        self.assertFalse(looks_like_xhs_link("https://www.xiaohongshu.com/"))

    def test_prose_does_not(self) -> None:
        for token in ("hello", "分享", "https://example.com/note"):
            with self.subTest(token=token):
                self.assertFalse(looks_like_xhs_link(token))


class ResolveFailureDetailTest(unittest.TestCase):
    def test_reads_error_code_and_message(self) -> None:
        url = (
            "https://www.xiaohongshu.com/404?"
            "source=/404/sec_x?"
            "redirectPath=https%3A%2F%2Fwww.xiaohongshu.com%2Fdiscovery%2Fitem%2Fabc"
            "&error_code=300031"
            "&error_msg=%E5%BD%93%E5%89%8D%E7%AC%94%E8%AE%B0%E6%9A%82%E6%97%B6%E6%97%A0%E6%B3%95%E6%B5%8F%E8%A7%88"
        )
        self.assertEqual(
            resolve_failure_detail(url),
            "error_code=300031 (当前笔记暂时无法浏览)",
        )

    def test_code_only(self) -> None:
        self.assertEqual(
            resolve_failure_detail("https://www.xiaohongshu.com/404?error_code=300031"),
            "error_code=300031",
        )

    def test_empty_falls_back(self) -> None:
        self.assertEqual(
            resolve_failure_detail(""),
            "could not resolve XiaoHongShu link",
        )


if __name__ == "__main__":
    unittest.main()
