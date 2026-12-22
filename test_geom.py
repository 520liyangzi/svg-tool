"""Geometry tests, with no dependency on the actual OTDR assets."""
import unittest
from xml.etree.ElementTree import fromstring

from geom import geometry


def results(xml):
    def walk(e, parent):
        state, info = geometry(e, parent)
        yield info
        for child in e:
            yield from walk(child, state)
    return list(walk(fromstring(xml), None))


class GeometryTests(unittest.TestCase):
    def test_otdr_style(self):
        xml = """<svg xmlns="http://www.w3.org/2000/svg" width="625" height="200" viewBox="0 -50 700 500">
        <g transform="translate(0.0,50.0)"><svg width="65" height="108" viewBox="0 0 65 108">
        <g transform="translate(15.0,49.0)"><svg width="34" height="44" viewBox="0 0 34 44">
        <text x="17" y="18">端口</text></svg></g></svg></g></svg>"""
        actual = results(xml)
        self.assertEqual(actual[0]['bbox'], [0,-50,700,500])
        self.assertEqual(actual[4]['bbox'], [15,99,34,44])
        self.assertEqual(actual[5]['anchor'], [32,117])

    def test_viewbox_percentage(self):
        view = '<svg viewBox="0 0 120 100"><svg x="10%" y="10%" width="50%" height="20%" viewBox="-5 5 10 10" {}><rect x="-5" y="5" width="100%" height="100%"/></svg></svg>'
        cases = [
            ('', [32,10,20,20]),
            ('preserveAspectRatio="none"', [12,10,60,20]),
            ('preserveAspectRatio="xMidYMax slice"', [12,-30,60,60]),
        ]
        for attribute, expected in cases:
            with self.subTest(attribute=attribute):
                _, vp, rect = results(view.format(attribute))
                self.assertEqual(vp['bbox'], [12,10,60,20])
                self.assertEqual(rect['bbox'], expected)

    def test_transform_order_and_rotation(self):
        x = results('<svg><g transform="translate(4 6) scale(2)"><rect x="1" y="2" width="2" height="4" transform="rotate(90 1 2)"/></g></svg>')
        self.assertEqual(x[-1]['bbox'], [-2,10,8,4])
        line = results('<svg><line x2="3" transform="matrix(2 0 0 2 3 4)"/></svg>')[-1]
        self.assertEqual((line['start'],line['end']), ([3,4],[9,4]))
        self.assertEqual(results('<circle r="4" transform="scale(2 3)"/>')[0]['bbox'], [-8,-12,16,24])

    def test_path_commands(self):
        for path, start, end, box in [
            ('M.5.5h64v107H.5z', [.5,.5], [.5,.5], [.5,.5,64,107]),
            ('m1 2 3 4 5-3', [1,2],[9,3],[1,2,8,4]),
            ('M1e-1 -.2Q0 0 1 2S3 4 5 6a2 2 0 013 4', [.1,-.2],[8,10],None),
            ('M0 0L1 2Z m3 4t5 6', [0,0],[8,10],None),
        ]:
            with self.subTest(path=path):
                v = results(f'<path d="{path}"/>')[0]
                self.assertEqual((v['start'],v['end'],v['bbox']), (start,end,box))
        p = results('<polyline points="1,2 3,0 4,6"/>')[0]
        self.assertEqual((p['start'],p['end'],p['bbox']), ([1,2],[4,6],[1,0,3,6]))

    def test_safe_unknown(self):
        for invalid in ['<rect width="1e999" height="1"/>','<svg viewBox="0 0 0 5"/>',
                        '<path d="M2"/>', '<g transform="rotate(15 2)"/>',
                        '<path d="M0 0 z 3"/>','<svg width="12em"/>']:
            with self.subTest(invalid=invalid):
                v = results(invalid)[0]
                self.assertEqual(v['status'], 'unknown')
                self.assertIn('error', v)
        self.assertIsNone(results('<g transform="bogus()"><rect width="5" height="6"/></g>')[-1]['matrix'])


if __name__ == '__main__':
    unittest.main()
