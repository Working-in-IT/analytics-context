"""Synthetic public CLI rehearsal. No model, live approval or isolation claim."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

from . import store_fixture

BASE = Path(__file__).resolve().parents[1]
EX = json.loads((BASE/'tests/expected/contract.json').read_text())


def proposal(root):
    batch = deepcopy(EX[4])
    src = 'inputs/sources.md'
    headings = [h for h in (root/src).read_text().splitlines() if h.startswith('## S')]
    for i,heading in enumerate(headings[:3],1):
        batch['records'].append(dict(kind='evidence',id=f'e{i}',path=src,section=heading))
    batch['records'].append(dict(kind='evidence',id='daily',path='inputs/weekly/daily.csv'))
    batch['additions'][0]['text'] = ('Web. Weeks start on Monday and use the creation date in Europe/Moscow. '
        'Divide total paid checkouts by total checkouts. Return NULL for a zero denominator.')
    batch['additions'][1]['text'] += ' Return NULL if no days qualify.'
    batch['additions'].append(dict(path='product/index.md',purpose='navigation',heading='Payment',
        text='See [definitions](metrics.md). The weighting needs a separate decision.'))
    for row in batch['records']:
        if row['kind']=='claim':
            row['evidence'] = ['e1','e2','e3',*row['evidence'],'daily']
            row['limitations'] += ['Payment must succeed after creation. Messages can arrive more than once. '
                'Deduplicate by event_id and take the first creation and first successful payment '
                'per checkout_id. Keep unpaid checkouts. Use one row per local web checkout creation '
                'date in Europe/Moscow. Count payments strictly before the next midnight. '
                'A checkout at 23:58 paid at 00:02 counts only in the denominator.',
                'The backfill schedule and purpose of the old SQL are unknown. Aggregates cannot establish '
                'event completeness or accuracy. Unavailable documents were not checked.']
    batch['questions'][0]['impact'] = 'Weighting checkouts equally and weighting days equally give different results.'
    return batch


def run(archive,lab):
    lab.mkdir(mode=0o700,parents=True)
    root,receipt = lab/'first store',lab/'private.json'
    store_fixture.prepare(root,receipt)
    digest = sha256(archive.read_bytes()).hexdigest()
    log = []

    def call(op,body,code=0,readonly=False):
        access = EX[0]['access']
        if readonly:
            access = access | dict(write=[],state='read')
        request = dict(v=1,access=access) | body
        argv = [sys.executable,str(archive),op,'--root',str(root)]
        p = subprocess.run(argv,input=json.dumps(request).encode(),capture_output=True,
                           cwd=lab,env={'HOME':str(lab)})
        response = json.loads(p.stdout)
        log.append(dict(argv=argv,request=request,exit=p.returncode,archive_sha256=digest,response=response))
        if p.returncode!=code or p.stderr:
            raise RuntimeError((op,p.returncode,response['status'],response['issues']))
        return response['data'],p.stdout

    def version():
        data,_ = call('inspect',dict(view='current'))
        return dict(plan_id=data['plan_id'],expected=data['revision'])

    def deliver(phase):
        call('rebuild',dict(run_id='idx'+phase)|version())
        snapshot,_ = call('inspect',dict(view='current'))
        sender = [r['id'] for k in ('records','questions') for r in snapshot[k]]
        search,_ = call('search',dict(query='payment',scope='web'),readonly=True)
        seed = next(c['id'] for c in search['candidates'] if c['reason']=='alias')
        body = dict(ids=[seed],scope='web',applies_to='weekly report',
                    question='Which definition should the report for October 19–25, 2026 use?')
        data,raw = call('assemble',body,3 if phase=='blind' else 0,True)
        out = lab/phase
        out.mkdir()
        (out/'response.json').write_bytes(raw)
        (out/'received.md').write_text(data['markdown'])
        (out/'calls.json').write_text(json.dumps(log[-2:],ensure_ascii=False,indent=2))
        stage = 'blind' if phase=='blind' else 'owner'
        # Deliberately fail the observation gate. A scripted process is no client trial.
        trace = dict(direction='synthetic',phase=stage,scope='web',weekly_use=body['applies_to'],
            sender_ids=sender,archive=str(archive),archive_sha256=digest,calls=log[-2:],
            response_sha256=sha256(raw).hexdigest(),
            markdown_sha256=sha256((out/'received.md').read_bytes()).hexdigest())
        (out/'trace.json').write_text(json.dumps(trace,ensure_ascii=False,indent=2))
        result = subprocess.run([sys.executable,'-m','tools.check_store','--root',root,
            '--phase',stage,'--response',out/'response.json','--markdown',out/'received.md',
            '--trace',out/'trace.json'],cwd=BASE,capture_output=True)
        (out/'checks.json').write_bytes(result.stdout)
        failed = [c for c in json.loads(result.stdout)['checks'] if not c['ok']]
        if result.returncode!=1 or [c['criterion'] for c in failed]!=['observations']:
            raise RuntimeError(failed)
        packet = data['packet']
        if bool(packet['decisions'])!=(phase!='blind') or bool(packet['questions'])!=(phase=='blind'):
            raise RuntimeError('wrong decision state')
        return {r['id'] for k in ('claims','evidence','objects','decisions') for r in packet[k]}

    call('inspect',EX[1])
    preview,_ = call('preview-plan',dict(plan=EX[2]['plan']))
    call('approve',EX[2] | dict(fingerprint=preview['fingerprint'],
        confirmation=EX[2]['confirmation'] | dict(confirmed=True)))
    batch = proposal(root)|version()
    call('validate',batch)
    call('apply',batch)
    call('apply',batch)
    blind = deliver('blind')
    with (root/'product/metrics.md').open('a') as f:
        f.write('\n## Next review\nCheck late payments\n')
    store_fixture.reveal(root,receipt)
    call('apply',EX[5]|version())
    call('pending',{})
    choice = EX[6]|version()
    call('resolve',choice)
    call('resolve',choice)
    owner = deliver('owner')
    old = root
    root = shutil.copytree(old,lab/'moved store')
    store_fixture.rebind(root,receipt)
    old.rename(lab/'retired')
    (root/'.analytics-context/cache').rename(lab/'retired cache')
    if not blind < owner or deliver('moved')!=owner:
        raise RuntimeError('identity mismatch')
    card = (root/'product/metrics.md').read_text()
    for text in ('Keep the owner note','Check late payments','## Decision rule.weekly.weight'):
        if card.count(text)!=1:
            raise RuntimeError('lost or duplicated content')
    (lab/'synthetic-log.json').write_text(json.dumps(log,ensure_ascii=False,indent=2))
    print('Synthetic CLI only. blind=3 owner=0 moved=0',digest)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--out',type=Path,required=True)
    args = parser.parse_args()
    run(args.archive.resolve(strict=True),args.out.absolute())
