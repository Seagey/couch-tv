import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "bridge"))
import config
import server


class PrivateDnsSettingsTests(unittest.TestCase):
    """home.private_dns in config.json and the synced Home settings keep only what PrivateDns.kt takes."""

    GOOD = {
        "off": "off",
        "AdGuard": "adguard",
        "controld": "controld",
        "abc123.dns.nextdns.io": "abc123.dns.nextdns.io",
        " tls://DNS.Example.com:853/ ": "dns.example.com",
        "dns.example.com.": "dns.example.com",
    }
    BAD = (True, 0, None, "", "localhost", "192.168.1.1", "https://dns.example.com/dns-query", "dns example.com",
           "-dns.example.com", "dns_x.example.com", "a" * 64 + ".com", ["adguard"])

    def test_home_config_keeps_choices_and_hostnames(self):
        for given, kept in self.GOOD.items():
            with self.subTest(given=given):
                self.assertEqual(config._home({"private_dns": given})["private_dns"], kept)

    def test_home_config_drops_anything_else(self):
        for given in self.BAD:
            with self.subTest(given=given):
                self.assertNotIn("private_dns", config._home({"private_dns": given}))

    def test_nothing_chosen_leaves_it_out(self):
        self.assertNotIn("private_dns", config._home({}))

    def test_synced_settings_keep_the_choice_and_the_typed_server(self):
        out = server.clean_settings({"private_dns": "abc123.dns.nextdns.io", "private_dns_host": "abc123.dns.nextdns.io"})
        self.assertEqual(out["private_dns"], "abc123.dns.nextdns.io")
        self.assertEqual(out["private_dns_host"], "abc123.dns.nextdns.io")

    def test_synced_settings_drop_bad_values(self):
        out = server.clean_settings({"private_dns": "not a host", "private_dns_host": "adguard"})
        self.assertNotIn("private_dns", out)
        self.assertNotIn("private_dns_host", out)   # a typed server is a hostname, never a short name


if __name__ == "__main__":
    unittest.main()
