"""Overlapping published IP ranges in lists.match_ip() (agentcake.detect.lists).

    python3 -I -m unittest discover -s tests -p "test_lists*.py" -v      (from the repository root)

Checks that match_ip() returns every published agent or bot range holding an address (preserving the first match in
the top-level fields and unioning `verifies` without aliasing), across both the bundled ip_ranges.json snapshot and
synthetic overlapping ranges using RFC 5737 / RFC 3849 documentation prefixes only.
"""
import ipaddress
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from agentcake.detect import lists  # noqa: E402

BUNDLED = os.path.join(HERE, "agentcake", "data", "lists")


def _read_bundled(name):
    with open(os.path.join(BUNDLED, name), encoding="utf-8") as f:
        return json.load(f)


def _networks(spec):
    return [ipaddress.ip_network(block) for block in spec["v4"] + spec["v6"]]


def shared_address(snapshot, first_id, second_id):
    """An address belonging to both published ranges, derived from bundled CIDRs so no literal IP is written."""
    by_id = {spec["id"]: spec for spec in snapshot.raw_ranges()}
    first_nets, second_nets = _networks(by_id[first_id]), _networks(by_id[second_id])
    for net in first_nets:
        candidate = net[0]
        if any(candidate in other for other in second_nets):
            return str(candidate)
    for net in second_nets:
        candidate = net[0]
        if any(candidate in other for other in first_nets):
            return str(candidate)
    raise AssertionError(f"no overlapping address found between {first_id} and {second_id}")


def exclusive_address(snapshot, range_id, excluded_id):
    """An address belonging to range_id that does not belong to excluded_id, derived from bundled CIDRs."""
    by_id = {spec["id"]: spec for spec in snapshot.raw_ranges()}
    excluded_nets = _networks(by_id[excluded_id])
    for net in _networks(by_id[range_id]):
        candidate = net[0]
        if not any(candidate in other for other in excluded_nets):
            return str(candidate)
    raise AssertionError(f"every block of {range_id} overlaps {excluded_id}")


def synthetic_lists(ranges):
    """A Lists instance with custom ip_ranges.json entries (RFC 5737 / RFC 3849 prefixes) and bundled names."""
    files = {name: _read_bundled(name) for name in lists.SNAPSHOT_FILES}
    files["ip_ranges.json"] = {**files["ip_ranges.json"], "ranges": ranges}
    return lists.Lists(files, _read_bundled("kinds.json"), "synthetic")


class BundledOverlapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = lists.Lists.load(BUNDLED)

    def test_every_published_cidr_is_reported_in_ranges_and_verifies(self):
        for spec in self.snapshot.raw_ranges():
            if spec["kind"] not in lists.PUBLISHED_KINDS:
                continue
            expected = {"range": spec["label"], "range_id": spec["id"], "range_kind": spec["kind"],
                        "operator": spec.get("operator"), "verifies": list(spec.get("verifies", []))}
            for block in spec["v4"] + spec["v6"]:
                address = str(ipaddress.ip_network(block)[0])
                found = self.snapshot.match_ip(address)
                with self.subTest(range_id=spec["id"], block=block):
                    self.assertIn(spec["id"], [item["range_id"] for item in found["ranges"]])
                    matched = next(item for item in found["ranges"] if item["range_id"] == spec["id"])
                    self.assertEqual(matched, expected)
                    for list_id in spec.get("verifies", []):
                        self.assertIn(list_id, found["verifies"])

    def test_openai_searchbot_and_gptbot_shared_address_reports_both_ranges(self):
        address = shared_address(self.snapshot, "openai-searchbot", "openai-gptbot")
        found = self.snapshot.match_ip(address)
        self.assertEqual([item["range_id"] for item in found["ranges"]], ["openai-searchbot", "openai-gptbot"])
        self.assertEqual((found["range"], found["range_id"], found["range_kind"], found["operator"]),
                         ("OpenAI OAI-SearchBot", "openai-searchbot", "bot", "OpenAI"))
        self.assertEqual(found["verifies"], ["oai-searchbot", "gptbot"])
        self.assertEqual([item["verifies"] for item in found["ranges"]], [["oai-searchbot"], ["gptbot"]])
        self.assertIsNot(found["verifies"], found["ranges"][0]["verifies"])
        self.assertIsNot(found["verifies"], found["ranges"][1]["verifies"])
        found["verifies"].append("mutated-check")
        self.assertEqual(found["ranges"][0]["verifies"], ["oai-searchbot"])
        self.assertEqual(self.snapshot.match_ip(address)["verifies"], ["oai-searchbot", "gptbot"])
        self.assertEqual(self.snapshot.match_ip("::ffff:" + address), self.snapshot.match_ip(address))
        self.assertNotIn(address, json.dumps(self.snapshot.match_ip(address)))


class SyntheticOverlapTest(unittest.TestCase):
    def test_two_overlapping_ranges_from_different_operators(self):
        snapshot = synthetic_lists([
            {"id": "alpha-bot", "label": "Alpha Crawler", "kind": "bot", "operator": "Alpha",
             "verifies": ["oai-searchbot"], "v4": ["198.51.100.0/25"], "v6": ["2001:db8::/48"]},
            {"id": "beta-bot", "label": "Beta Crawler", "kind": "bot", "operator": "Beta",
             "verifies": ["gptbot"], "v4": ["198.51.100.0/24"], "v6": ["2001:db8::/32"]},
        ])
        for address in ("198.51.100.12", "2001:db8::1"):
            with self.subTest(address=address):
                found = snapshot.match_ip(address)
                self.assertEqual((found["range"], found["range_id"], found["range_kind"], found["operator"]),
                                 ("Alpha Crawler", "alpha-bot", "bot", "Alpha"))
                self.assertEqual(found["verifies"], ["oai-searchbot", "gptbot"])
                self.assertEqual(found["ranges"], [
                    {"range": "Alpha Crawler", "range_id": "alpha-bot", "range_kind": "bot",
                     "operator": "Alpha", "verifies": ["oai-searchbot"]},
                    {"range": "Beta Crawler", "range_id": "beta-bot", "range_kind": "bot",
                     "operator": "Beta", "verifies": ["gptbot"]},
                ])
                self.assertIsNot(found["verifies"], found["ranges"][0]["verifies"])

    def test_bot_range_before_agent_range_keeps_both(self):
        snapshot = synthetic_lists([
            {"id": "example-bot", "label": "Example Bot", "kind": "bot", "operator": "Example",
             "verifies": ["oai-searchbot"], "v4": ["198.51.100.0/25"], "v6": []},
            {"id": "example-agent", "label": "Example Agent", "kind": "agent", "operator": "Example",
             "verifies": ["chatgpt-user"], "v4": ["198.51.100.0/25"], "v6": []},
        ])
        found = snapshot.match_ip("198.51.100.10")
        self.assertEqual((found["range_id"], found["range_kind"]), ("example-bot", "bot"))
        self.assertEqual([(item["range_id"], item["range_kind"]) for item in found["ranges"]],
                         [("example-bot", "bot"), ("example-agent", "agent")])
        self.assertEqual(found["verifies"], ["oai-searchbot", "chatgpt-user"])

    def test_overlapping_ranges_deduplicate_shared_verifies_preserving_order(self):
        snapshot = synthetic_lists([
            {"id": "first-range", "label": "First Range", "kind": "bot", "operator": "First",
             "verifies": ["googlebot", "oai-searchbot"], "v4": ["198.51.100.0/25"], "v6": []},
            {"id": "second-range", "label": "Second Range", "kind": "bot", "operator": "Second",
             "verifies": ["oai-searchbot", "gptbot", "googlebot"], "v4": ["198.51.100.0/25"], "v6": []},
        ])
        found = snapshot.match_ip("198.51.100.42")
        self.assertEqual(found["verifies"], ["googlebot", "oai-searchbot", "gptbot"])
        self.assertEqual(found["ranges"][0]["verifies"], ["googlebot", "oai-searchbot"])
        self.assertEqual(found["ranges"][1]["verifies"], ["oai-searchbot", "gptbot", "googlebot"])

    def test_unlisted_cloud_only_and_published_plus_cloud_rfc5737_addresses(self):
        snapshot = synthetic_lists([
            {"id": "first-bot", "label": "First Bot", "kind": "bot", "operator": "OpA",
             "verifies": ["oai-searchbot"], "v4": ["198.51.100.0/25"], "v6": []},
            {"id": "second-bot", "label": "Second Bot", "kind": "bot", "operator": "OpB",
             "verifies": ["gptbot"], "v4": ["198.51.100.0/25"], "v6": []},
            {"id": "example-cloud", "label": "Example Cloud", "kind": "cloud", "operator": "Cloud",
             "verifies": [], "v4": ["198.51.100.0/24", "203.0.113.0/24"], "v6": []},
        ])
        unlisted = snapshot.match_ip("192.0.2.5")
        self.assertEqual((unlisted["range"], unlisted["ranges"], unlisted["verifies"], unlisted["cloud"]),
                         (None, [], [], None))
        cloud_only = snapshot.match_ip("203.0.113.5")
        self.assertEqual((cloud_only["range"], cloud_only["ranges"], cloud_only["verifies"], cloud_only["cloud"]),
                         (None, [], [], "Example Cloud"))
        overlap_cloud = snapshot.match_ip("198.51.100.5")
        self.assertEqual([item["range_id"] for item in overlap_cloud["ranges"]], ["first-bot", "second-bot"])
        self.assertEqual(overlap_cloud["cloud"], "Example Cloud")


if __name__ == "__main__":
    unittest.main()
