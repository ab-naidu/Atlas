"""Synthetic local judge messages. No benchmark criteria or model needed."""
import json
import unittest

from research.judge_format import format_request, response_format


def message(ids, body="A red apple."):
    columns = {"index": {"type": "integer"},
               "score": {"type": "number", "minimum": 0, "maximum": 1},
               "passed": {"type": "boolean"}, "evidence": {"type": "string"},
               "reason": {"type": "string"}}
    row = dict(type="object", properties=columns, required=list(columns), additionalProperties=False)
    schema = dict(type="object", required=["grades"], additionalProperties=False,
                  properties={"grades": dict(type="array", items=row)})
    task = {"task_prompt": "Check fruit.", "criteria": [{"index": i} for i in ids]}
    return (json.dumps(task) + "\n\nReturn JSON matching this schema:\n"
            + json.dumps(schema) + "\n" + body)


def job():
    return {"model": "atlas-ple-gemma", "max_completion_tokens": 32000,
            "messages": [{"role": "system", "content": "Judge fruit."},
                         {"role": "user", "content": message([2, 7, 18])}]}


class JudgeFormatTest(unittest.TestCase):
    def test_preserve_request_and_only_pin_row_count_and_ids(self):
        original = job()
        edited = json.loads(format_request(json.dumps(original).encode(), expected_system="Judge fruit."))
        fmt = edited.pop("response_format")
        self.assertEqual(edited, original)
        array = fmt["json_schema"]["schema"]["properties"]["grades"]
        self.assertEqual((array["minItems"], array["maxItems"]), (3, 3))
        self.assertEqual(len(array["prefixItems"]), 3)
        for row, index in zip(array["prefixItems"], [2, 7, 18]):
            fields = row["properties"]
            self.assertEqual(fields["index"], {"type": "integer", "const": index})
            self.assertEqual(fields["score"], {"type": "number", "minimum": 0, "maximum": 1})
            self.assertEqual(fields["passed"], {"type": "boolean"})
            for key in ("reason", "evidence"):
                self.assertEqual(fields[key], {"type": "string"})

    def test_opaque_candidate_and_long_sparse_rubric(self):
        ids = list(range(120, 0, -2))
        schema = response_format(message(ids, body=message([999])))
        array = schema["json_schema"]["schema"]["properties"]["grades"]
        self.assertEqual(ids, [r["properties"]["index"]["const"] for r in array["prefixItems"]])
        self.assertEqual(schema, response_format(message(ids)))

    def test_reject_unexpected_contracts(self):
        invalid = [message(ids) for ids in ([], [1, 1], [True], [-1], [2.5], ["1"], range(257))]
        valid = message([1])
        invalid.extend([valid.replace('"index": 1', '"index": 1, "index": 3'),
                        valid.replace('"maximum": 1', '"maximum": 2'),
                        valid.replace("matching", "replacing"), "{}", "", None])
        for i, prompt in enumerate(invalid):
            with self.subTest(case=i), self.assertRaises(ValueError):
                response_format(prompt)

    def test_reject_worker_unknown_keys_and_changed_limits(self):
        for change in ({"model": "other"}, {"messages": []}, {"stream": True}, {"tools": []},
                       {"response_format": {}}, {"max_tokens": 1}, {"max_completion_tokens": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                format_request(json.dumps(job() | change).encode(), expected_system="Judge fruit.")
        with self.assertRaises(ValueError):
            format_request(json.dumps(job()).encode(), expected_system="Worker")
