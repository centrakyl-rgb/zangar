import io
import os
import unittest
from publish import normalize, digest, execute, publish
from unittest.mock import patch, MagicMock
class CrosspostTests(unittest.TestCase):
    def setUp(self):
        self.job={"id":"synthetic","targets":{"telegram":{"text":"sample"},"max":{"text":"sample"}}}
        self.config={"TELEGRAM_BOT_TOKEN":"dummy","TELEGRAM_CHAT_ID":"@zangar_masjid","MAX_BOT_TOKEN":"dummy","MAX_CHAT_ID":"1"}
    def test_preview_validation(self):
        self.assertIs(normalize(self.job),self.job)
        for data in ({"id":"../bad","targets":{"telegram":{"text":"test"}}},{"id":"x","targets":{"instagram":{"text":"x"}}},{"id":"x","targets":{"youtube":{"title":"x"}}},{"id":"x","targets":{"max":{"video_url":"https://example.com/a.mp4"}}}):
            with self.assertRaises(ValueError): normalize(data)
    def test_destination_and_copy_binding(self):
        with patch.dict(os.environ,self.config,clear=True):
            a=digest(self.job)
            os.environ["MAX_CHAT_ID"]="2"
            self.assertNotEqual(a,digest(self.job))
            os.environ["MAX_CHAT_ID"]="1"
            self.job["targets"]["telegram"]["text"]="other"
            self.assertNotEqual(a,digest(self.job))
    def test_lock_and_single_target(self):
        with patch.dict(os.environ,self.config,clear=True), patch.object(os,"fsync"):
            ledger=MagicMock()
            record=ledger.__truediv__.return_value
            f=record.open.return_value.__enter__.return_value
            publisher=MagicMock(return_value={"id":"fake"})
            key=digest(self.job)
            with self.assertRaises(ValueError): execute(self.job,"telegram","wrong",ledger,publisher)
            publisher.assert_not_called()
            self.assertEqual(execute(self.job,"telegram",key,ledger,publisher),{"id":"fake"})
            publisher.assert_called_once()
            self.assertEqual(publisher.call_args.args[0],"telegram")
            record.open.side_effect=FileExistsError
            with self.assertRaises(ValueError): execute(self.job,"telegram",key,ledger,publisher)
            publisher.assert_called_once()
    def test_uncertain_outcome_stays_locked(self):
        with patch.dict(os.environ,self.config,clear=True), patch.object(os,"fsync"):
            ledger=MagicMock()
            record=ledger.__truediv__.return_value
            publisher=MagicMock(side_effect=RuntimeError("simulated timeout"))
            with self.assertRaisesRegex(RuntimeError,"not confirmed"): execute(self.job,"telegram",digest(self.job),ledger,publisher)
            record.write_text.assert_not_called()
    def test_telegram_checks_channel(self):
        with patch("publish.json_request",side_effect=[{"result":{"type":"channel","username":"wrong"}}]) as req:
            with self.assertRaises(ValueError): publish("telegram",{"text":"x"},self.config,"key")
            req.assert_called_once()
        with patch("publish.json_request",side_effect=[{"result":{"type":"channel","username":"zangar_masjid"}},{"result":{"message_id":42}}]) as req:
            self.assertEqual(publish("telegram",{"text":"x"},self.config,"key")["url"],"https://t.me/zangar_masjid/42")
            self.assertEqual(req.call_count,2)
    def test_max_request(self):
        with patch("publish.json_request",return_value={"message":{"body":{"mid":"dummy-id"}}}) as req:
            self.assertEqual(publish("max",{"text":"x"},self.config,"key")["id"],"dummy-id")
            self.assertEqual(req.call_args.kwargs["params"],{"chat_id":"1"})
    def test_vk_request(self):
        with patch("publish.json_request",return_value={"response":{"post_id":7}}) as req:
            conf={"VK_GROUP_ID":"123","VK_ACCESS_TOKEN":"dummy","VK_API_VERSION":"5.199"}
            self.assertEqual(publish("vk",{"text":"x"},conf,"hash")["id"],"7")
            self.assertEqual(req.call_args.kwargs["data"]["owner_id"],"-123")
    def test_instagram_container_before_publish(self):
        with patch("publish.json_request",side_effect=[{"id":"123"},{"status_code":"FINISHED"},{"id":"456"}]) as req:
            conf={"INSTAGRAM_ACCOUNT_ID":"99","INSTAGRAM_ACCESS_TOKEN":"dummy","INSTAGRAM_API_VERSION":"v27.0"}
            self.assertEqual(publish("instagram",{"text":"x","photo_url":"https://example.com/a.jpg"},conf,"hash")["id"],"456")
            self.assertTrue(req.call_args.args[1].endswith("/media_publish"))
            self.assertEqual(req.call_args.kwargs["json"],{"creation_id":"123"})

if __name__ == "__main__":
    unittest.main()
