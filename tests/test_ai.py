import unittest

from research_agent.ai import AIError, parse_json_object, validate_preparation


class AIParsingTests(unittest.TestCase):
    def test_fenced_json_is_accepted(self):
        value = parse_json_object('```json\n{"subject":"Hello","body":"Body","sample":"Sample","terms":[]}\n```')
        self.assertEqual(value["subject"], "Hello")

    def test_surrounding_prose_is_accepted(self):
        value = parse_json_object('Here is the draft: {"subject":"Hello","body":"Body","sample":"Sample"}')
        self.assertEqual(value["body"], "Body")

    def test_invalid_json_is_rejected(self):
        with self.assertRaises(AIError):
            parse_json_object("not json")

    def test_preparation_requires_truthful_sample_and_email(self):
        value = validate_preparation(
            {"subject": "Research help", "body": "Hello", "sample": "Original sample", "terms": ["Fixed scope"]}
        )
        self.assertEqual(value["sample"], "Original sample")
        self.assertEqual(value["terms"][0]["label"], "Option 1")
        with self.assertRaises(AIError):
            validate_preparation({"subject": "Hello", "body": "Body"})


if __name__ == "__main__":
    unittest.main()
