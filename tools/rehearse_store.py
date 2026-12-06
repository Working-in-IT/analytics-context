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
    batch['additions'][0]['text'] = ('Web, неделя с понедельника по дате создания Europe/Moscow. '
        'Делить сумму оплат на сумму оформлений. При нуле в знаменателе NULL.')
    batch['additions'][1]['text'] += ' Если подходящих дней нет, результат NULL.'
    batch['additions'].append(dict(path='product/index.md',purpose='navigation',heading='Оплата',
        text='См. [определения](metrics.md). Выбор веса требует отдельного решения.'))
    for row in batch['records']:
        if row['kind']=='claim':
            row['evidence'] = ['e1','e2','e3',*row['evidence'],'daily']
            row['limitations'] += ['Успешная оплата после создания. Доставка может повторяться. '
                'После дедупликации по event_id берём первое создание и первую успешную оплату '
                'по checkout_id. Сохраняем неоплаченные оформления. Одна строка на местный день '
                'создания web в Europe/Moscow. Оплата до следующей полуночи, граница исключена. '
                'При 23:58 → 00:02 оформление только в знаменателе.',
                'Срок догрузки и назначение старого SQL неизвестны. Агрегаты не доказывают '
                'полноту или корректность отдельных событий. Недоступные документы не проверены.']
    batch['questions'][0]['impact'] = 'Одинаковый вес оформлений и одинаковый вес дней дают разные итоги.'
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
        search,_ = call('search',dict(query='оплата',scope='web'),readonly=True)
        seed = next(c['id'] for c in search['candidates'] if c['reason']=='alias')
        body = dict(ids=[seed],scope='web',applies_to='недельный отчёт',
                    question='Какое определение использовать для отчёта за 19–25 октября 2026 года?')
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
        if result.returncode!=1 or [c['criterion'] for c in failed]!=['наблюдения']:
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
        f.write('\n## Заметка к следующей проверке\nПроверить поздние оплаты\n')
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
    for text in ('Сохранить заметку владельца','Проверить поздние оплаты','## Решение rule.weekly.weight'):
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
