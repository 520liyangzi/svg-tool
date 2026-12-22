import unittest
from xml.etree.ElementTree import fromstring
from templates import fingerprint


class TestTemplates(unittest.TestCase):
    def test_signature(self):
        one = '<svg x="1" data-info="a" viewBox="0 0 5 5"><defs><g id="a"/><g id="b"/></defs><path d="M1 0" fill="url(#a)"/><use href="#b"/></svg>'
        two = """<svg xmlns="http://www.w3.org/2000/svg" data-icon="icon" viewBox="0,0  5 5" x="3">
                  <defs><g id="foo"/><g id="bar"/></defs>
                  <path fill="url( '#foo' )" d="M1 0"/><use href="#bar"/>
                </svg>"""
        digest = fingerprint(fromstring(one))
        self.assertEqual(digest, fingerprint(fromstring(two)))
        for source, replacement in [("#bar", "#foo"), ("#foo", "#bar"), ("M1", "M2"), ("<path", '<path transform="translate(3)"')]:
            self.assertNotEqual(digest, fingerprint(fromstring(two.replace(source, replacement))))


if __name__ == "__main__":
    unittest.main()
