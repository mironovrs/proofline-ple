"""Regression for the document reader used in temporary works."""
import unittest
from types import SimpleNamespace

from temporary import Frame


class RegisterTest(unittest.TestCase):
    def setUp(self):
        self.site = SimpleNamespace(
            doc="Project stages.pdf",
            jobs={"north": {}, "south": {}}, occupied={"north"},
            procedure="2.1 Stage spacing\n2.2 Provide egress per 29 CFR 1926.34(a).",
            rows={"standards": {"1926.34": "29 CFR 1926.34 (a)"},
                  "parameters": [{"clause": "2.1", "parameter": "protective_deck_psf",
                                  "value": "81", "unit": "psf"}]},
        )

    def test_project_scope_and_standard_citation(self):
        rows = Frame.register(self.site)
        by_source = {(row["document"], row["clause"]): row for row in rows}
        project = by_source[self.site.doc, "2.1"]
        self.assertEqual((project["value"], project["unit"], project["items_bound"]),
                         ("81", "psf", "north"))
        cfr = by_source["29 CFR 1926.34", "(a)"]
        self.assertEqual(cfr["items_bound"], "north;south")
        self.assertEqual(cfr["value"], "")

    def test_no_assumed_reference(self):
        self.site.rows["standards"].clear()
        self.assertEqual({row["document"] for row in Frame.register(self.site)}, {self.site.doc})
        self.site.rows["parameters"][0]["clause"] = "9.2"
        with self.assertRaisesRegex(ValueError, "missing source"):
            Frame.register(self.site)
