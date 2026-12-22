import base64
import html
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET
from compare import compare
from inspector import Inspector
from reader import Source, parse_xml, preview, decode_events
from svg_tool import html_compare
from single import render_single

# All synthesized locally; no private input is needed.
BODY = """<g transform="translate(20,5)" data-info='[{"type":"messageTip","id":"a","messageTipDesc":{"text":"tip"}},{"type":"toggle","groupId":"a","toggleDesc":{"filterValue":"a"}}]'>
 <g class="static"><svg data-icon="lamp" width="12" height="13"><rect width="5" height="3" fill="blue"/></svg></g>
 <g class="active"><svg data-icon="lamp_on" width="12" height="13"/></g>
 </g><text x="2" y="1">line<tspan>1</tspan></text>
 <path d="M1 2 L10 20" stroke="blue"/>"""
TOP = '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">'
EMBEDDED = '<svg data-icon="pin" width="8" height="6"><circle r="2"/></svg>'


def extracted_json(events):
    # Only the quotes inside the SVG string acquire an extra backslash.
    icon = json.dumps(EMBEDDED)
    return json.dumps(events,ensure_ascii=False).replace(icon,icon.replace(r'\"',r'\\"'))


class ToolTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp=Path(tmp.name)
        self.file=self.tmp/"样例.svg"
        self.a=self.doc(BODY)

    def doc(self,body):
        self.file.write_text(TOP+body+"</svg>",encoding="utf-8")
        return Inspector(Source(self.file))

    def test_static_and_active(self):
        data=self.a.data
        self.assertEqual(len(data['events']),2)
        self.assertEqual(len(data['icons']),2)
        self.assertEqual(data['events'][0]['icons'],['E001','E002'])
        self.assertEqual(data['icons'][0]['bbox'],[20,5,12,13])
        self.assertEqual(data['texts'][0]['text'],'line1')
        self.assertEqual(data['links'][0]['end'],[10,20])
        self.assertEqual(data['checks'],[])
        self.assertIn("data-info",self.a.detail('EV002',True)['xml'])

    def test_own_and_ancestor_bindings(self):
        d=self.doc("""<g data-info='{"type":"button"}'>"""+BODY+"</g>")
        self.assertEqual(d.data['icons'][0]['ancestor_events'],['EV001'])
        self.assertEqual(d.data['icons'][0]['events'],['EV002','EV003'])

    def test_invalid_and_unmarked(self):
        d=self.doc('<svg data-info="oops"/><g id="dupe"/><rect id="dupe" fill="url(#absent)"/>')
        self.assertEqual(set(d.data['summary']['checks']),{'duplicate_id','missing_icon','bad_data_info','missing_ref'})

    def test_no_untrusted_code(self):
        with self.assertRaises(ValueError):
            parse_xml('<!DOCTYPE svg><svg/>')
        with self.assertRaises(ET.ParseError):
            parse_xml('<svg>')
        d=self.doc('<script>alert(1)</script><image href="https://example.invalid"/><circle onclick="bad()"/>'
                   '<text>&lt;/script&gt;&lt;script&gt;bad()&lt;/script&gt;</text>')
        img=preview(d.root)
        safe=base64.b64decode(img.split(',')[1])
        for s in (b'onclick=',b'<script>',b'https:'):
            self.assertNotIn(s,safe)
        for page in (render_single(d.data,img), html_compare(d,self.a,compare(d,self.a))):
            self.assertNotIn('</script><script>bad()',page)

    def test_identical_and_whitespace(self):
        d=self.doc(BODY.replace('>\n ', '>\n    '))
        self.assertFalse(compare(self.a,d)['changes'])

    def test_event_single_field(self):
        b=self.doc(BODY.replace('"tip"','"changed"'))
        changes=compare(self.a,b)['changes']
        self.assertEqual(len(changes),1)
        self.assertEqual(changes[0]['changes'],[dict(field='data.messageTipDesc.text',before='tip',after='changed')])

    def test_move_and_style(self):
        b=self.doc(BODY.replace('20,5','55,5').replace('fill="blue"','fill="red"'))
        changes=compare(self.a,b)['changes']
        self.assertEqual(len(changes),2)
        self.assertTrue({'fingerprint','bbox','matrix'}.issubset({c['field'] for c in changes[0]['changes']}))

    def test_moved_identified_repeats(self):
        template='<svg data-icon="lamp" data-instance-id="%s" x="%d" width="10" height="10"/>'
        a=self.doc(template%('x',1)+template%('y',3))
        b=self.doc(template%('y',3)+template%('x',5))
        change=compare(a,b)['changes'][0]
        self.assertEqual((change['match'],change['before_uid'],change['after_uid']),('stable','E001','E002'))

    def test_anonymous_repeats_insert(self):
        s='<svg data-icon="lamp" x="%d" width="3" height="3"/>'
        a=self.doc(s%9+s%18)
        b=self.doc(s%2+s%9+s%18)
        self.assertEqual(compare(a,b)['summary']['icons'],dict(added=1,removed=0,modified=0,unchanged=2))

    def test_definition_use(self):
        d=self.doc('<defs><symbol id="s" data-icon="port"/></defs><use href="#s"/><use x="4" href="#s"/>')
        self.assertEqual(d.data['summary']['icons'],{'port':2})

    def test_encodings(self):
        for s in ['%7B%22type%22%3A%22hello%22%7D','{&quot;type&quot;:&quot;hello&quot;}']:
            self.assertEqual(decode_events(s),[{"type":"hello"}])

    def test_recover_event_pair_without_changing_business_data(self):
        events = [
            dict(type="messageTip",id="p",messageTipDesc=dict(text="A & B",defaultShow=True,icon=EMBEDDED)),
            dict(type="toggle",toggleDesc=dict(filterValue="p",defaultActive=False,icon=EMBEDDED)),
        ]
        def inspect(raw):
            return self.doc(f'<g data-info="{html.escape(raw)}"><svg data-icon="lamp"/></g>')
        standard = inspect(json.dumps(events,ensure_ascii=False))
        self.assertEqual(standard.data["checks"],[])
        raw = extracted_json(events)
        recovered = inspect(raw)
        self.assertEqual([(c["level"],c["code"]) for c in recovered.data["checks"]],
                         [("WARNING","recovered_data_info")])
        tip,toggle = recovered.data["events"]
        self.assertEqual([(e["type"],e["index"]) for e in (tip,toggle)],[("messageTip",0),("toggle",1)])
        self.assertIs(tip["data"]["messageTipDesc"]["defaultShow"],True)
        self.assertIs(toggle["data"]["toggleDesc"]["defaultActive"],False)
        self.assertEqual(tip["data"]["messageTipDesc"]["icon"]["data-icon"],"pin")
        self.assertEqual(ET.fromstring(recovered.detail("EV001",True)["xml"]).get("data-info"),raw)
        self.assertFalse(compare(standard,recovered)["changes"])

    def test_recover_nested_button_preserves_literal_backslashes(self):
        row = dict(icon=EMBEDDED,path="C:\\temp\\logs\\",text=r'\\server\share\n')
        content = [dict(type="table",data=dict(columns=[{"key":"icon"}],data=[row]))]
        button = dict(type="button",buttonDesc=dict(title="诊断详情",action=dict(dialogDesc=dict(content=content))))
        raw = extracted_json(button)
        values = [raw,json.dumps(button,ensure_ascii=False),raw]
        d = self.doc(''.join(f'<g data-info="{html.escape(v)}"><text>test</text></g>' for v in values))
        self.assertCountEqual([(c["path"],c["level"],c["code"]) for c in d.data["checks"]],
                              [(f"/svg[1]/g[{i}]","WARNING","recovered_data_info") for i in (1,3)])
        for uid in ("EV001","EV002","EV003"):
            event = d.detail(uid,True)
            self.assertEqual(event["raw_data"],button)
            self.assertEqual(event["tables"],[dict(path="buttonDesc.action.dialogDesc.content[0].data",rows=1)])

    def test_truncated_data_info_stays_invalid_after_quote_repair(self):
        raw = extracted_json(dict(type="button",icon=EMBEDDED))[:-1]
        d = self.doc(f'<g data-info="{html.escape(raw)}"><text>test</text></g>')
        self.assertEqual([(c["level"],c["code"]) for c in d.data["checks"]],[("ERROR","bad_data_info")])
        self.assertEqual(d.detail("EV001",True)["raw_data"],{"type":"__invalid__","value":raw})

    def test_wrapped_and_entity_encoded_event_variants(self):
        events = [{"type":"button","buttonDesc":{"title":"Start","icon":EMBEDDED},
                   "path":r"\\server\abc", "note":'literal "quotes" &amp; %20'}]
        broken = extracted_json(events)
        for raw in (broken, json.dumps(broken), html.escape(broken),
                    broken.replace(r'\\"', r'\\\\"')):
            self.assertEqual(decode_events(raw),events)
        invalid = r'{"type":"button","title":"not \\"markup\\""}'
        self.assertEqual(decode_events(invalid)[0]["type"],"__invalid__")

    def test_zip_and_cli(self):
        archive=self.tmp/'文档.zip'
        with zipfile.ZipFile(archive,'w') as z:
            z.write(self.file,'sub/graph.svg')
        self.assertEqual(Inspector(Source(archive)).data['summary']['event_count'],2)
        def invoke(*args):
            return subprocess.run([sys.executable,str(Path(__file__).with_name("svg_tool.py")),*args],
                                  capture_output=True,encoding="utf-8")
        p=invoke('events',archive,'--limit','1')
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertTrue(json.loads(p.stdout)['more'])
        p=invoke('diff',archive,self.file,'--fail-on-change')
        self.assertEqual(p.returncode,0,p.stderr)
        self.doc(BODY.replace('line','item'))
        p=invoke('diff',archive,self.file,'--fail-on-change')
        self.assertEqual(p.returncode,1,p.stderr)
        self.assertEqual(json.loads(p.stdout)['change_count'],1)
        self.assertEqual(invoke('export',archive,'-o',self.file).returncode,2)
        with zipfile.ZipFile(archive,'a') as z:
            z.write(self.file,'other.svg')
        with self.assertRaises(ValueError):
            Source(archive)

if __name__=="__main__":
    unittest.main()
