import unittest
from unittest import mock

import zh_tags


class OfflineFallbackTests(unittest.TestCase):
    def setUp(self):
        zh_tags._translate_cached.cache_clear()
        zh_tags.reset_online_state()

    def tearDown(self):
        zh_tags._translate_cached.cache_clear()
        zh_tags.reset_online_state()

    def test_timeout_returns_empty_and_enters_local_mode(self):
        with mock.patch.object(zh_tags, "google_translate", side_effect=TimeoutError("Fetch timeout")) as online:
            self.assertEqual(zh_tags.translate("未收录词甲", "谷歌"), "")
            self.assertEqual(zh_tags.translate("未收录词乙", "谷歌"), "")
            self.assertEqual(online.call_count, 1)

    def test_dictionary_still_works_and_unknown_text_is_preserved(self):
        known_tag = zh_tags.get_dict().best_tag("黑丝")
        self.assertIsNotNone(known_tag)
        with mock.patch.object(zh_tags, "google_translate", side_effect=TimeoutError("Fetch timeout")):
            out = zh_tags.translate_prompt("黑丝，一个词典里没有的描述", "谷歌")
        self.assertEqual(out, f"{zh_tags.format_tag(known_tag)}, 一个词典里没有的描述")

    def test_failed_translation_preserves_weight_syntax(self):
        with mock.patch.object(zh_tags, "google_translate", side_effect=TimeoutError("Fetch timeout")):
            out = zh_tags.translate_prompt("(一个词典里没有的描述:1.2)", "谷歌")
        self.assertEqual(out, "(一个词典里没有的描述:1.2)")

    def test_local_only_mode_never_calls_network(self):
        with mock.patch.object(zh_tags, "google_translate") as online:
            self.assertEqual(zh_tags.translate("任何中文", "关闭"), "")
            online.assert_not_called()

    def test_online_translation_can_recover_after_reset(self):
        with mock.patch.object(zh_tags, "google_translate", side_effect=TimeoutError("Fetch timeout")):
            self.assertEqual(zh_tags.translate("未收录词", "谷歌"), "")
        zh_tags.reset_online_state()
        with mock.patch.object(zh_tags, "google_translate", return_value="A Test Phrase。"):
            self.assertEqual(zh_tags.translate("未收录词", "谷歌"), "a test phrase")

    def test_deepseek_and_google_failure_does_not_raise(self):
        with mock.patch.object(zh_tags, "deepseek_translate", side_effect=TimeoutError("DeepSeek timeout")), \
                mock.patch.object(zh_tags, "google_translate", side_effect=OSError("Network unreachable")):
            self.assertEqual(zh_tags.translate("未收录词", "DeepSeek"), "")

    def test_mixed_segment_only_sends_chinese_to_online_translation(self):
        with mock.patch.object(zh_tags, "google_translate", return_value="a translated phrase") as online:
            out = zh_tags.translate_prompt("一个词典里没有的描述1girl", "谷歌")
        self.assertEqual(out, "a translated phrase 1girl")
        online.assert_called_once_with("一个词典里没有的描述")

    def test_mixed_dictionary_translation_preserves_english_and_weight(self):
        known_tag = zh_tags.get_dict().best_tag("黑丝")
        with mock.patch.object(zh_tags, "google_translate") as online:
            out = zh_tags.translate_prompt("(黑丝1girl:1.2)", "谷歌")
        self.assertEqual(out, f"({zh_tags.format_tag(known_tag)} 1girl:1.2)")
        online.assert_not_called()

    def test_mixed_offline_failure_preserves_original_english_tag(self):
        with mock.patch.object(zh_tags, "google_translate", side_effect=TimeoutError("Fetch timeout")) as online:
            out = zh_tags.translate_prompt("1girl一个词典里没有的描述", "谷歌")
        self.assertEqual(out, "1girl一个词典里没有的描述")
        online.assert_called_once_with("一个词典里没有的描述")

    def test_concurrent_requests_share_one_failure_and_report_offline(self):
        import threading

        started = threading.Event()
        release = threading.Event()
        results = []

        def fail_after_wait(_text):
            started.set()
            release.wait(2)
            raise TimeoutError("offline")

        with mock.patch.object(zh_tags, "google_translate", side_effect=fail_after_wait) as online:
            first = threading.Thread(target=lambda: results.append(zh_tags.translate("并发词甲", "谷歌")))
            second = threading.Thread(target=lambda: results.append(zh_tags.translate("并发词乙", "谷歌")))
            first.start()
            self.assertTrue(started.wait(1))
            second.start()
            release.set()
            first.join(2)
            second.join(2)

        self.assertFalse(first.is_alive())
        self.assertFalse(second.is_alive())
        self.assertEqual(results, ["", ""])
        self.assertEqual(online.call_count, 1)
        self.assertTrue(zh_tags.online_status()["offline"])
        self.assertGreater(zh_tags.online_status()["retry_after"], 0)


class FailureReasonTests(unittest.TestCase):
    """在线翻译没成时要说清原因：以前一律显示「无网络连接」，没填翻译 API 的人看不懂"""

    def setUp(self):
        zh_tags._translate_cached.cache_clear()
        zh_tags.reset_online_state()
        zh_tags.clear_notice()
        self.saved = dict(zh_tags._config)

    def tearDown(self):
        zh_tags._config.clear()
        zh_tags._config.update(self.saved)
        zh_tags._translate_cached.cache_clear()
        zh_tags.reset_online_state()
        zh_tags.clear_notice()

    def _fail_google(self):
        return mock.patch.object(zh_tags, "google_translate", side_effect=TimeoutError("timed out"))

    def test_google_unreachable_without_key_asks_for_api(self):
        zh_tags._config["deepseek_key"] = ""
        with self._fail_google():
            self.assertEqual(zh_tags.translate("未收录词", "谷歌"), "")
        status = zh_tags.online_status()
        self.assertTrue(status["offline"])
        self.assertEqual(status["reason"], "need_api")

    def test_google_unreachable_with_key_suggests_switching_engine(self):
        zh_tags._config["deepseek_key"] = "sk-test"
        with self._fail_google():
            zh_tags.translate("未收录词", "谷歌")
        self.assertEqual(zh_tags.online_status()["reason"], "google_failed")

    def test_deepseek_without_key(self):
        zh_tags._config["deepseek_key"] = ""
        with self._fail_google():
            zh_tags.translate("未收录词", "DeepSeek")
        self.assertEqual(zh_tags.online_status()["reason"], "missing_key")

    def test_deepseek_rejects_key(self):
        import urllib.error
        zh_tags._config["deepseek_key"] = "sk-wrong"
        for code, reason in ((401, "auth_failed"), (402, "no_balance")):
            zh_tags._translate_cached.cache_clear()
            zh_tags.reset_online_state()
            err = urllib.error.HTTPError("https://api.deepseek.com", code, "x", None, None)
            with mock.patch.object(zh_tags.urllib.request, "urlopen", side_effect=err), self._fail_google():
                zh_tags.translate("未收录词", "DeepSeek")
            self.assertEqual(zh_tags.online_status()["reason"], reason)

    def test_both_down_with_key_is_plain_unavailable(self):
        zh_tags._config["deepseek_key"] = "sk-test"
        with mock.patch.object(zh_tags, "deepseek_translate", side_effect=TimeoutError("x")), self._fail_google():
            zh_tags.translate("未收录词", "DeepSeek")
        self.assertEqual(zh_tags.online_status()["reason"], "unavailable")

    def test_missing_key_with_working_google_translates_and_leaves_a_notice(self):
        zh_tags._config["deepseek_key"] = ""
        with mock.patch.object(zh_tags, "google_translate", return_value="a phrase"):
            self.assertEqual(zh_tags.translate("未收录词", "DeepSeek"), "a phrase")
        status = zh_tags.online_status()
        self.assertFalse(status["offline"])          # 缺 Key 是配置问题，谷歌能用就不进本地模式
        self.assertEqual((status["reason"], status["notice"]), ("", "missing_key"))

    def test_reason_and_notice_clear_when_settings_change(self):
        zh_tags._config["deepseek_key"] = ""
        with self._fail_google():
            zh_tags.translate("未收录词", "谷歌")
        with mock.patch("builtins.open", mock.mock_open()):
            zh_tags.save_config({"deepseek_key": "sk-new"})
        status = zh_tags.online_status()
        self.assertEqual((status["offline"], status["reason"], status["notice"]), (False, "", ""))


if __name__ == "__main__":
    unittest.main()
