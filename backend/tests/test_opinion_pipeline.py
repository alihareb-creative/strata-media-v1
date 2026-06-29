import unittest
from unittest.mock import Mock, patch

from embeddings import build_doc_text
from enrich import _claim_chunks, _validate_claims, _validate_enrichment
from opinion_analysis import (
    _effective_filters,
    cluster_claims,
    infer_claim_filters,
    is_pattern_question,
    normalize_analysis_filters,
    retrieve_claims,
)
from store import save_opinion_claims


class ClaimValidationTests(unittest.TestCase):
    def test_long_sources_are_windowed_for_claim_extraction(self):
        text = "x" * 25000
        chunks = _claim_chunks(text)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(len(chunks[0]), 11000)
        self.assertEqual(chunks[0][-1000:], chunks[1][:1000])

    def test_language_is_normalized(self):
        result = _validate_enrichment(
            {"summary": "Summary", "source_language": "AR"},
            source_text="نص",
        )
        self.assertEqual(result["source_language"], "ar")

    def test_embeddings_prefer_english_translation(self):
        text = build_doc_text({
            "title": "Review",
            "text": "Texte français",
            "english_text": "English review",
        })
        self.assertIn("English review", text)
        self.assertNotIn("français", text)

    def test_requires_verbatim_evidence(self):
        raw = [{
            "aspect": "interior.leather",
            "theme": "leather feels cheap",
            "sentiment": "negative",
            "speaker_type": "enthusiast",
            "claim": "The leather feels cheap.",
            "evidence": "the leather feels cheap",
            "confidence": 0.9,
        }]
        self.assertEqual(
            len(_validate_claims(raw, "Several drivers said the leather feels cheap.")),
            1,
        )
        raw[0]["evidence"] = "fabricated quotation"
        self.assertEqual(_validate_claims(raw, "The leather feels cheap."), [])

    def test_normalizes_bounded_fields(self):
        raw = [{
            "aspect": "Interior Leather",
            "theme": "Cheap",
            "sentiment": "bad-value",
            "speaker_type": "fan",
            "claim": "Cheap leather",
            "evidence": "Cheap leather",
            "confidence": 4,
        }]
        claim = _validate_claims(raw, "Cheap leather")[0]
        self.assertEqual(claim["aspect"], "interior_leather")
        self.assertEqual(claim["sentiment"], "neutral")
        self.assertEqual(claim["speaker_type"], "unknown")
        self.assertEqual(claim["confidence"], 1.0)

    def test_promotional_flag_requires_boolean(self):
        raw = [{
            "aspect": "value",
            "theme": "limited-time offer",
            "sentiment": "positive",
            "speaker_type": "official",
            "is_promotional": True,
            "claim": "The offer is attractive.",
            "evidence": "The offer is attractive.",
        }]
        self.assertIs(
            _validate_claims(raw, "The offer is attractive.")[0]["is_promotional"],
            True,
        )


class ClaimAnalysisTests(unittest.TestCase):
    def test_infers_structured_filters(self):
        self.assertEqual(
            infer_claim_filters("What are negative enthusiasts saying about leather?"),
            ("negative", "enthusiast"),
        )
        self.assertTrue(is_pattern_question("What is the most repeated complaint?"))

    def test_attached_filters_are_validated_and_intersected(self):
        filters = normalize_analysis_filters({
            "enabled": True,
            "sources": ["Forum", "", "Forum"],
            "sentiments": ["POSITIVE", "invalid"],
            "categories": ["Review"],
            "exclude_promotional": True,
        })
        self.assertEqual(filters["sources"], ["Forum"])
        self.assertEqual(filters["sentiments"], ["positive"])
        self.assertEqual(filters["categories"], ["review"])
        effective = _effective_filters("What negative themes appear?", filters)
        self.assertEqual(effective["sentiments"], ["__no_match__"])
        self.assertTrue(effective["exclude_promotional"])

    def test_clusters_paraphrases_and_counts_distinct_sources(self):
        rows = [
            {
                "source_table": "articles", "source_row_id": 1,
                "theme": "leather feels cheap", "aspect": "interior.leather",
                "sentiment": "negative", "evidence": "It feels cheap.",
                "embedding": [1.0, 0.0], "confidence": 0.9, "similarity": 0.8,
            },
            {
                "source_table": "articles", "source_row_id": 2,
                "theme": "upholstery feels synthetic", "aspect": "interior.leather",
                "sentiment": "negative", "evidence": "Very synthetic.",
                "embedding": [0.99, 0.05], "confidence": 0.8, "similarity": 0.7,
            },
            {
                "source_table": "articles", "source_row_id": 1,
                "theme": "cheap cabin materials", "aspect": "interior.leather",
                "sentiment": "negative", "evidence": "Cheap again.",
                "embedding": [0.98, 0.06], "confidence": 0.7, "similarity": 0.6,
            },
            {
                "source_table": "articles", "source_row_id": 3,
                "theme": "steering lacks feedback", "aspect": "handling.steering",
                "sentiment": "negative", "evidence": "No feedback.",
                "embedding": [0.0, 1.0], "confidence": 0.9, "similarity": 0.7,
            },
        ]
        themes = cluster_claims(rows, threshold=0.9)
        self.assertEqual(len(themes), 2)
        self.assertEqual(themes[0]["mentions"], 2)
        self.assertEqual(themes[0]["claim_rows"], 3)

    @patch("opinion_analysis.requests.post")
    @patch("opinion_analysis.embed_query", return_value=[1.0, 0.0])
    def test_retrieval_sends_attached_filters_to_rpc(self, _embed, post):
        response = Mock()
        response.json.return_value = []
        response.raise_for_status.return_value = None
        post.return_value = response
        with patch("opinion_analysis.config.SUPABASE_URL", "https://db.example"):
            with patch("opinion_analysis.config.SUPABASE_SERVICE_KEY", "secret"):
                retrieve_claims(
                    "What do enthusiasts like?",
                    event_id=7,
                    filters={
                        "enabled": True,
                        "sources": ["forum.example"],
                        "sentiments": ["positive"],
                        "categories": ["review"],
                        "exclude_promotional": True,
                    },
                )
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["match_event_id"], 7)
        self.assertEqual(payload["match_sources"], ["forum.example"])
        self.assertEqual(payload["match_sentiments"], ["positive"])
        self.assertEqual(payload["match_categories"], ["review"])
        self.assertTrue(payload["exclude_promotional"])


class ClaimStorageTests(unittest.TestCase):
    @patch("store.requests.post")
    @patch("embeddings.embed_texts", return_value=[[0.1, 0.2]])
    def test_claims_are_embedded_and_upserted(self, _embed, post):
        response = Mock()
        response.raise_for_status.return_value = None
        post.return_value = response
        saved = [{"id": 12, "url": "https://example.test/review"}]
        original = [{
            "url": "https://example.test/review",
            "event_id": 4,
            "opinion_claims": [{
                "aspect": "interior.leather",
                "theme": "leather feels premium",
                "sentiment": "positive",
                "speaker_type": "enthusiast",
                "is_promotional": False,
                "claim": "The leather feels premium.",
                "evidence": "The leather feels premium.",
                "confidence": 0.9,
            }],
        }]
        with patch("store.config.SUPABASE_URL", "https://db.example"):
            with patch("store.config.SUPABASE_SERVICE_KEY", "secret"):
                count = save_opinion_claims("articles", saved, original)
        self.assertEqual(count, 1)
        row = post.call_args.kwargs["json"][0]
        self.assertEqual(row["source_row_id"], 12)
        self.assertEqual(row["event_id"], 4)
        self.assertFalse(row["is_promotional"])
        self.assertEqual(row["embedding"], "[0.1,0.2]")

    @patch("store.requests.post")
    @patch("embeddings.embed_texts", return_value=[[0.1], [0.2]])
    def test_duplicate_claim_keys_are_collapsed_before_upsert(self, _embed, post):
        response = Mock()
        response.ok = True
        response.raise_for_status.return_value = None
        post.return_value = response
        claim = {
            "aspect": "ride.comfort",
            "theme": "ride feels composed",
            "sentiment": "positive",
            "speaker_type": "journalist",
            "is_promotional": False,
            "claim": "The ride feels composed.",
            "evidence": "The ride feels composed.",
            "confidence": 0.7,
        }
        original = [{
            "url": "https://example.test/review",
            "opinion_claims": [claim, {**claim, "confidence": 0.9}],
        }]
        with patch("store.config.SUPABASE_URL", "https://db.example"):
            with patch("store.config.SUPABASE_SERVICE_KEY", "secret"):
                count = save_opinion_claims(
                    "articles",
                    [{"id": 9, "url": "https://example.test/review"}],
                    original,
                )
        self.assertEqual(count, 1)
        rows = post.call_args.kwargs["json"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["confidence"], 0.9)


if __name__ == "__main__":
    unittest.main()
