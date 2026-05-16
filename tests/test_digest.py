from __future__ import annotations

import unittest

from smartcam_local.digest import build_authorization, parse_www_authenticate


class DigestTests(unittest.TestCase):
    def test_parse_digest_challenge_selects_auth_qop(self) -> None:
        challenge = parse_www_authenticate(
            'Digest realm="iPOLiS", nonce="abc", qop="auth,auth-int", opaque="xyz"'
        )

        self.assertEqual(challenge.realm, "iPOLiS")
        self.assertEqual(challenge.nonce, "abc")
        self.assertEqual(challenge.qop, "auth")
        self.assertEqual(challenge.opaque, "xyz")

    def test_build_authorization_matches_rfc_example(self) -> None:
        challenge = parse_www_authenticate(
            'Digest realm="testrealm@host.com", '
            'qop="auth", '
            'nonce="dcd98b7102dd2f0e8b11d0f600bfb0c093", '
            'opaque="5ccc069c403ebaf9f0171e9517f40e41"'
        )

        header = build_authorization(
            challenge=challenge,
            username="Mufasa",
            password="Circle Of Life",
            method="GET",
            uri="/dir/index.html",
            nonce_count=1,
            cnonce="0a4f113b",
        )

        self.assertIn('response="6629fae49393a05397450978507c4ef1"', header)
        self.assertIn("qop=auth", header)
        self.assertIn("nc=00000001", header)


if __name__ == "__main__":
    unittest.main()
