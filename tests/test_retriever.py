import unittest
from unittest import mock

import retriever


class Chunking(unittest.TestCase):
    def test_every_document_is_chunked_and_bounded(self):
        chunks = retriever.load_chunks()
        self.assertEqual(len({c["source"] for c in chunks}), 5)
        self.assertTrue(all(len(c["text"]) <= retriever.MAX_CHARS + 300 for c in chunks))

    def test_image_only_rules_are_searchable(self):
        text = " ".join(c["text"] for c in retriever.load_chunks())
        self.assertIn("48 hours or more", text)
        self.assertIn("GOLD: 30 minutes", text)

    def test_ranking(self):
        words = ["grace", "battery", "kyc"]
        fake = lambda texts: [[t.lower().count(w) + 0.01 for w in words] for t in texts]
        with mock.patch.object(retriever, "embed", fake):
            retriever._index.cache_clear()
            self.assertIn("grace", retriever.search("grace", 1)[0]["text"].lower())
        retriever._index.cache_clear()


if __name__ == "__main__":
    unittest.main()
