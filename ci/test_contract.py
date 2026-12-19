"""Local structural and negative tests. No Boltex process or network access."""
from pathlib import Path
from hashlib import sha256
import sys
import json
import os
import re
import tempfile
import unittest

ci=Path(__file__).resolve().parent
sys.path.insert(0,str(ci))
sys.dont_write_bytecode=True
from match import check_visible,near,row_point,validate_probe,pixel_format
from inspect_feed import inspect
from folder import checked_folder

root=ci.parent
app=root/'apps/release-window'
yaml=(app/'utilities/release-window.yaml').read_text(encoding='utf-8')
# Synthetic values for parser and OCR tests only. The GUI reads a live HTTPS response.
rows={n:dict(name=n,label=n,isEol=n=='20',isEoas=n!='26',
             eolFrom='203'+str(i)+'-04-30',eoasFrom='202'+str(i)+'-10-20')
      for i,n in enumerate(('20','24','26'))}


class Contract(unittest.TestCase):
    def test_bytes(self):
        for line in (ci/'app.sha256').read_text().splitlines():
            digest,rel=line.split()
            self.assertEqual(sha256((root/rel).read_bytes()).hexdigest(),digest)
        self.assertEqual(sorted(p.name for p in app.rglob('*') if p.is_file()),
                         ['README.md','bolt-app.json','release-window.yaml'])

    def test_permissions(self):
        self.assertIn('runtime: live\n',yaml)
        self.assertIn('  endpoint: "https://endoflife.date/api/v1/products/nodejs/"',yaml)
        self.assertIn('  allowed_hosts: ["endoflife.date"]',yaml)
        self.assertIn('  rows_path: result.releases',yaml)
        self.assertNotRegex(yaml,r'(?m)^\s*(detect|bridge|http|args|headers|vault_item_hint|body):')
        self.assertEqual(yaml.count('kind: composer'),2)
        self.assertEqual(yaml.count('url_template:'),1)
        self.assertIn('url_template: "https://github.com/nodejs/Release#release-schedule"',yaml)

    def test_dates(self):
        templates=[json.loads(l.split('insert: ',1)[1]) for l in yaml.splitlines() if l.startswith('    insert:')]
        self.assertEqual(len(templates),2)
        for text in templates:
            for token in ('','null',' ','2027-10-27'):
                s=text.replace('{{row.eoasFrom}}',token).replace('{{row.eolFrom}}',token)
                self.assertIn('active end ['+token+']',s)
                self.assertIn('security end ['+token+']',s)
                self.assertIn('Blank or null means unknown.',s)
                self.assertIn('Do not approve cutover with unknown or conflicting dates.',s)
                self.assertIn('Official active end ___ | Official security end ___',s)
                self.assertIn('Reviewer ___ | Decision ___',s)
                self.assertLessEqual(len(s),10000)

    def test_response(self):
        data=dict(result=dict(name='nodejs',releases=list(rows.values())),generated_at='2026-12-19T01:00:00Z')
        self.assertEqual(inspect(json.dumps(data).encode())['count'],3)
        for bad in [b'',b'{}',b'blocked',b' ' * 1048577]:
            with self.assertRaises((ValueError,KeyError)):
                inspect(bad)
        for key,value in [('name','24'),('isEol','true'),('eoasFrom','2028-02-31')]:
            copy=json.loads(json.dumps(data))
            copy['result']['releases'][0][key]=value
            with self.assertRaises(ValueError):
                inspect(json.dumps(copy).encode())

    def test_selection(self):
        left=[('20',70,115),(rows['20']['eolFrom'],100,135),('26',70,160),(rows['26']['eolFrom'],100,175)]
        self.assertEqual(row_point(left,900,'20',rows['20']['eolFrom']),(70,115))
        self.assertIsNone(near([('open',170,100),('folder',209,120)],['open','folder']))
        for n in ('20','26'):
            detail=[('node',480,110),(n,525,110),('security',480,180),('active',480,250),
                    (rows[n]['eolFrom'],660,180),(rows[n]['eoasFrom'],660,250),
                    ('eol',510,220),(str(rows[n]['isEol']).lower(),660,220)]
            for invalid in (left, left+detail[:-1],left+detail[2:],left+detail[:-1]+[('false' if n=='20' else 'true',660,220)]):
                self.assertFalse(check_visible(invalid,900,n,rows,'support'))
            self.assertTrue(check_visible(left+detail,900,n,rows,'support'))
            self.assertFalse(check_visible(left+detail,900,'20' if n=='26' else '26',rows,'support'))
            self.assertFalse(check_visible(left+detail,900,n,rows,'verify'))
            self.assertTrue(check_visible(left+detail+[('official',610,110),('schedule',680,110),('feed',460,170)],900,n,rows,'verify'))

    def test_comparison_heading_and_columns(self):
        def heading(n):
            return [('Compare',375,95),('with',440,95),('Node',490,95),
                    (n,530,95),(rows[n]['eolFrom'],630,95)]
        table=[('Line',360,150),('EOL?',428,150),('Active',525,150),('end',572,150),
               ('Security',700,150),('end',757,150),
               (rows['20']['eolFrom'],717,230),(rows['26']['eolFrom'],717,192)]
        valid=heading('26')+table
        self.assertTrue(check_visible(valid,900,'26',rows,'compare'))
        wrong=table.copy()
        wrong[4]=('Support',700,150)
        for invalid in (heading('20')+table,table,heading('26')[:-1]+table,
                        heading('26')+wrong,heading('26')+table[:-1],
                        heading('26')[:-1]+heading('20')[-1:]+table,
                        [(v,x//3,y) for v,x,y in valid],
                        [('Support',375,95)]+valid[1:]):
            self.assertFalse(check_visible(invalid,900,'26',rows,'compare'))

    def test_video_contract(self):
        for w,h,fmt in ((892,720,'yuv420p'),(891,720,'yuv444p'),(892,719,'yuv444p')):
            self.assertEqual(pixel_format(w,h),fmt)
            stream=dict(codec_type='video',codec_name='h264',pix_fmt=fmt,width=w,height=h,duration='22.0')
            probe=dict(streams=[stream],format=dict(format_name='mov,mp4,m4a',duration='22.0'))
            self.assertEqual(validate_probe(probe,w,h),probe)
            for change in [dict(width=w+1),dict(height=h+1),dict(codec_name='vp9'),dict(pix_fmt='rgb24'),
                           dict(duration='14.999'),dict(duration='60.01')]:
                with self.assertRaises(ValueError):
                    validate_probe(dict(probe,streams=[dict(stream,**change)]),w,h)
            for invalid in [dict(probe,streams=[stream,dict(codec_type='audio')]),
                            dict(probe,format=dict(format_name='mp4',duration='14.0'))]:
                with self.assertRaises(ValueError):
                    validate_probe(invalid,w,h)

    @unittest.skipUnless(os.name=='posix','GIO directory targets are Linux paths')
    def test_folder_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp).resolve()/'home'
            real=home/'Boltex Apps'
            real.mkdir(parents=True)
            self.assertEqual(checked_folder(real.as_uri(),home),real)
            alias=home/'bolt-link'
            alias.symlink_to(real)
            for value in ('https://example.org','file://other/dir',str(alias),str(home),str(home.parent)):
                with self.assertRaises(ValueError):
                    checked_folder(value,home)

    def test_trigger(self):
        workflow=(root/'.github/workflows/desktop.yml').read_text()
        self.assertIn('on:\n  workflow_dispatch:\npermissions:\n  contents: read\n',workflow)
        for condition in ("github.event.repository.private == false","github.actor == github.repository_owner",
                          "github.triggering_actor == github.repository_owner","github.run_attempt == '1'",
                          "github.ref == 'refs/heads/main'","timeout-minutes: 8","runs-on: ubuntu-24.04",
                          "retention-days: 1","github.repository == 'QZIRAN/release-window-boltex'"):
            self.assertIn(condition,workflow)
        self.assertNotRegex(workflow,r'(?i)secrets\.|pull_request|self-hosted|schedule:|GITHUB_TOKEN')
        self.assertEqual(len(re.findall(r'uses: actions/upload-artifact@[a-f0-9]{40}',workflow)),1)

    def test_isolation(self):
        build=(ci/'desktop.sh').read_text()
        for flag in ('--cap-drop ALL','--security-opt=no-new-privileges','--read-only','--user "1000:',
                     'minisign -Vm','sha256sum -c chosen.sha','--network=none'):
            self.assertIn(flag,build)
        self.assertNotRegex(build,r'--privileged|--network.host|/var/run/docker.sock|\bsudo\b|--cap-add|--device')
        self.assertEqual(build.count('--volume'),1)
        self.assertNotIn('peerstep',build.lower())


if __name__=='__main__':
    unittest.main(verbosity=2)
