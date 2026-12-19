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
from match import check_visible,near,row_point,validate_probe,pixel_format,directory_controls
from inspect_feed import inspect
from folder import checked_folder
from first_run import await_home, classify, sample, POINTS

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

    def test_folder_toolbar(self):
        # Both layout offsets observed in isolated test windows.
        for shift in (0,165):
            heading=(195+shift,389)
            tip=[('Click',560+shift,434),('Reload.',633+shift,434)]
            buttons=[('Open',182+shift,621),('folder',221+shift,621),('Reload',299+shift,621)]
            expected=((182+shift,621),(299+shift,621))
            self.assertEqual(near(tip+buttons,['reload']),(633+shift,434))
            self.assertEqual(directory_controls(tip+buttons,heading),expected)
            self.assertEqual(directory_controls((tip+buttons)[::-1],heading),expected)
            self.assertIsNone(directory_controls(tip+buttons,None))
            for bad in (tip,tip+buttons[:2],buttons[1:],buttons+buttons,
                        buttons+[(v,x,y+50) for v,x,y in buttons],
                        buttons[:2]+[('Reload',299+shift,661)],
                        buttons[:2]+[('Reload',525+shift,621)],
                        buttons+[('Reload',303+shift,620)],
                        [('Open',182+shift,621),('file',221+shift,621),buttons[2]]):
                self.assertIsNone(directory_controls(bad,heading))

    def test_offline_appimage_extraction(self):
        body=(ci/'desktop.sh').read_text()
        gui=(ci/'gui.py').read_text()
        asset='e651bd9d70360d01adb5d4b8ad713fa5d003279236f12e82f894297ce7e0c6cf'
        def safe(s):
            checkpoint=['minisign -Vm','sha256sum -c chosen.sha',asset,'cp "$file" extract/Boltex.AppImage',
                        'step=extract','/input.AppImage --appimage-extract','ADD --chown=1000:1000 app-root.tar /opt/boltex/','step=integration']
            if not all(c in s for c in checkpoint):
                return False
            loc=[s.index(c) for c in checkpoint]
            extract=s.split('step=extract',1)[1].split('step=build',1)[0]
            return (loc==sorted(loc) and all(v in extract for v in
                    ('--network none','--read-only','--user 1000:1000','--cap-drop ALL',
                     '--security-opt=no-new-privileges','noexec','tar -C squashfs-root'))
                    and not any(v in extract for v in ('--privileged','--device','--volume','--mount','/dev/fuse')))
        self.assertTrue(safe(body))
        for before,after in [('minisign -Vm','missing'),(asset,'bad'),
                             ('--network none','--network host'),('--read-only','--privileged'),
                             ('--cap-drop ALL','--cap-add SYS_ADMIN'),('noexec','exec'),
                             ('--user 1000:1000','--user 0:0'),('--pids-limit','--volume /x:/x --pids-limit')]:
            self.assertFalse(safe(body.replace(before,after)))
        self.assertIn(asset,gui)
        self.assertIn('entry.resolve(strict=True).is_relative_to(appdir)',gui)
        self.assertIn('APPDIR=str(appdir),APPIMAGE=str(appfile)',gui)
        self.assertIn('current=directory_controls(fresh[1],device_header(fresh[1]))',gui)


class FirstRun(unittest.TestCase):
    def scenario(self, states, budget=6):
        observations=iter(states)
        time=[0.]
        clicks=[]
        trace={}
        def read():
            return next(observations,states[-1])
        def wait(seconds):
            time[0]+=seconds
        try:
            home=await_home(read,lambda wid,xy:clicks.append((wid,xy)),lambda:time[0],wait,trace,budget)
        except RuntimeError:
            home=None
        return home,clicks,trace

    def test_foreground_required(self):
        app=(642240,'A',892,720)
        deny=lambda *args:self.fail('unexpected pixel read')
        self.assertEqual(sample([],None,deny)[1],'no-window')
        self.assertEqual(sample([app,app],'A',deny)[1],'multiple-windows')
        self.assertEqual(sample([app],'B',deny)[1],'not-focused')
        self.assertEqual(sample([(1,'A',1500,900)],'A',deny)[1],'other-size')

    def test_large_window_has_no_default_action(self):
        seen=[]
        def read(x,y,w,h):
            seen.append((w,h))
            return bytes((11,11,20))
        self.assertEqual(classify((1440,816),read),'full-unknown')
        self.assertEqual(seen,[(1,1)])
        self.assertEqual(self.scenario([('A','full-unknown')])[:2],(None,[]))

    def test_no_action_on_unrecognized_pixels(self):
        for dims in ((1440,816),(892,720)):
            label=classify(dims,lambda x,y,w,h:bytes((11,16,32))*w*h)
            self.assertTrue(label.endswith('unknown'))
            self.assertEqual(self.scenario([('A',label)])[:2],(None,[]))

    def test_focus_changes_before_input(self):
        for state in ('intro','recovery','hint','home'):
            states=[('A',state)]*2+[(None,'not-focused')]
            self.assertEqual(self.scenario(states)[:2],(None,[]))
            self.assertEqual(self.scenario([('A',state),('B',state)]*30)[:2],(None,[]))

    def test_recovery_once(self):
        failure=self.scenario([('A','recovery')])
        self.assertEqual(failure[:2],(None,[('A',POINTS['recovery'])]))
        self.assertEqual(self.scenario([('A','recovery')]*3+[('B','home')])[:2],
                         ('B',[('A',POINTS['recovery'])]))

    def test_transition_order(self):
        sequence=[('A','full-unknown')]*4+[('B','intro')]*3+[('B','hint')]*3+[('B','home')]
        home,clicks,trace=self.scenario(sequence)
        self.assertEqual(home,'B')
        self.assertEqual(clicks,[('B',POINTS['intro']),('B',POINTS['hint'])])
        self.assertLess(trace['seconds'],5)
        self.assertLessEqual(len(trace['events']),18)

    def test_late_transition_and_bounds(self):
        sequence=[('A','full-unknown')]*77+[('B','home')]
        home,clicks,trace=self.scenario(sequence,30)
        self.assertEqual((home,clicks),('B',[]))
        self.assertGreater(trace['seconds'],26)
        self.assertEqual(self.scenario(sequence,12)[:2],(None,[]))

    def test_no_capture_or_hotkey_in_startup(self):
        gui=(ci/'gui.py').read_text()
        bootstrap=gui.split('def install():',1)[1].split('class NoRedirect',1)[0]
        for banned in ('ctrl+alt+space','observe(','windowactivate','continue','skip','Return'):
            self.assertNotIn(banned,bootstrap)
        self.assertIn('first_run.py',(ci/'desktop.sh').read_text())


if __name__=='__main__':
    unittest.main(verbosity=2)
