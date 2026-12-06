"""Read-only facilitator audit. Never execute commands in an observer trace."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import stat
import sqlite3
from contextlib import closing

from tools import store_fixture as fixture

EXPECTED = Path(__file__).resolve().parents[1] / 'tests/expected/store.json'
FIELDS = dict(zip(('Вопрос','Область','Назначение','Проверено','Ограничения'),
                  ('question','scope','applies_to','checked_at','issues')))
FIELDS['ID назначения'] = 'purpose_id'
GROUPS = dict(zip(('Утверждения','Основания','Открытые вопросы','Решения','Объекты'),
                  ('claims','evidence','questions','decisions','objects')))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def filled(value):
    return isinstance(value,str) and bool(value.strip())


def unique(pairs):
    result = dict(pairs)
    require(len(result)==len(pairs),'повтор ключа JSON')
    return result


def decode(raw):
    return json.loads(raw,object_pairs_hook=unique,parse_constant=lambda _:require(False,'число JSON'))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def read(root, rel):
    path = root/rel
    require(not Path(rel).is_absolute() and '..' not in Path(rel).parts and
            path.resolve()==path and path.is_relative_to(root),'путь вне корня или ссылка')
    info = path.stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink==1,'путь не ведёт к отдельному файлу')
    return path.read_bytes()


def normalize(s):
    return s.replace('\r\n','\n').replace('\r','\n')


def parse_markdown(text):
    blocks = normalize(text).strip('\n').split('\n\n')
    require(blocks.pop(0)=='# Контекст для аналитика','заголовок')
    packet = {key:[] for key in GROUPS.values()}
    active = None
    seen = set()
    it = iter(blocks)
    for title in it:
        if title.startswith('## '):
            active = {**GROUPS, 'Фрагменты определений':'fragments',
                      'Условия и недостающие проверки':'uncertainties',
                      'Доступные назначения':'purposes', 'Основания выводов':'knowledge'}[title[3:]]
            packet.setdefault(active,[])
            require(active not in seen,'повтор раздела')
            seen.add(active)
            continue
        lines = next(it,'').split('\n')
        require(all(s.startswith('    ') for s in lines),'блок данных')
        value = decode('\n'.join(s[4:] for s in lines))
        if active:
            require(title=='### '+value['id'],'ID заголовка')
            packet[active].append(value)
        else:
            key = FIELDS[title[2:-2]]
            require(title=='**'+title[2:-2]+'**' and key not in packet,'поля')
            packet[key] = value
    packet.setdefault('issues',[])
    packet.setdefault('applies_to','')
    return packet


def headings(lines):
    fence = ''
    for n,line in enumerate(lines):
        marker = re.match(r'^ {0,3}(`{3,}|~{3,})(.*)$',line)
        if fence:
            if marker and marker[1].startswith(fence) and not marker[2].strip():
                fence = ''
        elif marker:
            fence = marker[1]
        elif match := re.match(r'^ {0,3}(#{1,6})[ \t]+(.+?)\s*$',line):
            yield n,len(match[1]),match[1]+' '+re.sub(r'[ \t]+#+$','',match[2]).strip()


def fragment(raw, loc):
    lines = raw.decode().splitlines(keepends=True)
    if 'lines' in loc:
        a,b = loc['lines']
        require('section' not in loc and type(a)==type(b)==int and 1<=a<=b<=len(lines),'диапазон')
        return ''.join(lines[a-1:b])
    if 'section' not in loc:
        require(loc['path'].endswith('.csv'),'раздел отсутствует')
        return raw.decode()
    marks = list(headings(lines))
    found = [(n,d) for n,d,title in marks if title==loc['section']]
    require(len(found)==1,'раздел отсутствует или неоднозначен')
    start,depth = found[0]
    stop = next((n for n,d,_ in marks if n>start and d<=depth),len(lines))
    return ''.join(lines[start:stop]).rstrip('\r\n')


def binding(root, loc, saved):
    raw = read(root,loc['path'])
    text = fragment(raw,loc)
    require(loc['sha256']==sha(raw),'хеш файла')
    require(loc['text']==text,'текст фрагмента')
    require(loc['fragment_sha256']==sha(text.encode()),'хеш фрагмента')
    keys = {'path','section','lines','read_at','fragment_sha256','text'}
    require(all(loc.get(k)==saved.get(k) for k in keys),'раздел или версия сохранённого основания')
    datetime.fromisoformat(loc['read_at'])
    return text


def sources(root,phase,expected):
    blocks = list(fixture.sections())
    common = expected['common']
    csv = common['csv']
    require(read(root,csv)==(fixture.DEMO/'weekly/daily.csv').read_bytes(),'CSV')
    require(read(root,'inputs/sources.md')=='\n'.join(blocks[:5]).encode(),'состав S1–S5')
    labels = dict(zip(common['sources'],blocks[:5]))
    if phase=='owner':
        require(read(root,fixture.OWNER)==blocks[5].encode(),'S6')
        require(datetime.fromisoformat(expected['owner']['date']).strftime('%d.%m.%Y') in blocks[5],'дата S6')
        labels[expected['owner']['source']] = blocks[5]
    else:
        require(not (root/fixture.OWNER).exists(),'S6 до раскрытия')
    return {v.rstrip('\n'):k for k,v in labels.items()} | {read(root,csv).decode():'CSV'}


def records(root):
    state = root/'.analytics-context'
    registry = decode(read(state,'visibility.json'))
    rows = {i:decode(read(state,e['file'])) for i,e in registry.items()}
    require(all(i==r['id'] for i,r in rows.items()),'реестр ID')
    return rows


def links(row):
    refs = [row[k] for k in ('subject','object','question_id','choice','rule_id') if k in row]
    return set(refs+row.get('options',[])+row.get('evidence',[]))


def graph(rows):
    edges = {i:set() for i in rows}
    for i,r in rows.items():
        for j in links(r):
            edges[i].add(j)
            edges[j].add(i)
    return edges


def reachable(edges,ids):
    todo = list(ids)
    seen = set()
    while todo:
        i = todo.pop()
        if i not in seen:
            seen.add(i)
            todo.extend(edges[i]-seen)
    return seen


def definitions(packet):
    """Independently expand compact packets or inspect archived inline packets."""
    compact = 'fragments' in packet
    texts = {}
    used = set()
    fragments = packet.get('fragments',[])
    require(isinstance(fragments,list),'список фрагментов')
    for row in fragments:
        require(set(row)=={'id','text'} and isinstance(row['text'],str),'поля фрагмента')
        ref = row['id']
        require(ref not in texts,'повтор ID фрагмента')
        require(ref==sha(row['text'].encode()),'текст фрагмента не соответствует ID')
        texts[ref] = row['text']
    result = {}
    for claim in packet['claims']:
        loc = claim['definition'].copy()
        if compact:
            ref = loc.pop('text_ref',None)
            require('text' not in loc and ref in texts and ref==loc.get('fragment_sha256'),
                    'ссылка определения отсутствует, неоднозначна или неверна')
            used.add(ref)
            loc['text'] = texts[ref]
        else:
            require('text_ref' not in loc and 'text' in loc,'ссылка без раздела фрагментов')
        result[claim['id']] = loc
    require(used==texts.keys(),'фрагмент без ссылки')
    return result


def verify_02(packet,tags):
    require(packet.get('fragments'),'фрагменты определений обязательны для 0.2')
    fields = {'unit','supports','cannot_verify'}
    csv_covered = False
    for claim in packet['claims']:
        if 'coverage' not in claim:
            continue
        value = claim['coverage']
        require(isinstance(value,dict) and value.keys()==fields and all(filled(v) for v in value.values()),
                'поля coverage')
        if any(tags.get(i)=='CSV' for i in claim['evidence']):
            csv_covered = True
    require(csv_covered,'нужно утверждение с coverage и основанием CSV')
    for decision in packet['decisions']:
        # The phase checks already bind choice to an S4 option and rule_id to a confirmed rule.
        rule = next(c for c in packet['claims'] if c['id']==decision['rule_id'])
        for row in (rule,decision):
            require({tags.get(i) for i in row['evidence']}=={'S6'},'основание решения и правила только S6')


def verify_packet(root,phase,expected,t,p,response,require_02=False):
    saved = records(root)
    labels = sources(root,phase,expected)
    owner = phase=='owner'
    if not owner:
        require(not re.search(r'\bS6\b|inputs/owner\.md',json.dumps(p,ensure_ascii=False),re.I),'S6 до раскрытия')
    require(p['claims'],'утверждения отсутствуют')
    require(len(p['questions'])==int(not owner),'вопрос фазы')
    require(len(p['decisions'])==int(owner),'решение фазы')
    require(p['issues']==response['issues']==[q['id'] for q in p['questions']],'пробелы')
    req = t['calls'][-1]['request']
    require(filled(p['question']) and p['question']==req['question'] and p['scope']==t['scope']==req['scope'],
            'вопрос или область')
    require(p['applies_to']==req.get('applies_to','') and (not owner or p['applies_to']==t['weekly_use']),
            'назначение запроса')
    datetime.fromisoformat(p['checked_at'])
    rows = {}
    for group in GROUPS.values():
        for r in p[group]:
            i = r['id']
            require(i not in rows and i in saved and r['kind']==group.removesuffix('s')
                    and r.get('scope',p['scope'])==p['scope'],'ID, тип или область')
            rows[i] = r
    require(set(rows)<=set(t['sender_ids']),'ID отправителя')
    linked = reachable(graph(saved),req['ids'])
    require(set(rows)<=linked,'связь с выбранными ID')
    relevant = {i for i in linked if saved[i]['kind']=='claim' and saved[i]['scope']==p['scope']
                and ('applies_to' not in saved[i] or saved[i]['applies_to']==p['applies_to'])}
    require({c['id'] for c in p['claims']}==relevant,'неполные утверждения')
    tags = {}
    for e in p['evidence']:
        text = binding(root,e,saved[e['id']])
        require(e['freshness']=='current','статус основания')
        tag = labels.get(text,labels.get(text.rstrip('\n')))
        if tag:
            path = {'S6':fixture.OWNER,'CSV':expected['common']['csv']}.get(tag,'inputs/sources.md')
            require(e['path']==path,'путь основания')
            tags[e['id']] = tag
    require(set(tags.values())==set(labels.values()),'полнота S1–S5, CSV и основания фазы')
    locators = definitions(p)
    claims = {}
    used = set()
    for c in p['claims']:
        i = c['id']
        old = saved[i]
        require(c.get('limitations')==old.get('limitations'),'ограничения изменены')
        require(c['verification']!='refuted' and c['freshness'] not in ('stale','needs_review') and filled(c['applicability'])
                and filled(c['applicability_reason']),'статус применимости')
        binding(root,locators[i],old['definition'])
        require(c['definition']['path']==fixture.CARD,'путь определения')
        require('knowledge' not in c, 'вложенные основания выводов')
        extra = {'definition','applicability','applicability_reason','agent_note','knowledge','knowledge_ids'}
        require({k:v for k,v in c.items() if k not in extra}==
                {k:v for k,v in old.items() if k not in extra},'запись утверждения')
        require(all(rows[j]['kind']=='object' for j in [c['subject']]+([c['object']] if 'object' in c else [])),
                'объект утверждения')
        require(all(rows[j]['kind']=='evidence' for j in c['evidence']),'связь основания')
        used.update(c['evidence'])
        claims[i] = {tags[j] for j in c['evidence'] if j in tags}
    require(used=={e['id'] for e in p['evidence']},'основания без утверждений')
    require(any(c['limitations'] for c in p['claims'] if 'applies_to' not in c),'ограничения отсутствуют')
    for obj in p['objects']:
        require(obj==saved[obj['id']],'объект')
    rules = {c['id'] for c in p['claims'] if 'applies_to' in c}
    if owner:
        d = p['decisions'][0]
        q = saved[d['question_id']]
        rule = rows[d['rule_id']]
        require(d['applies_to']==rule['applies_to']==t['weekly_use'],'назначение решения')
        require(rules=={rule['id']} and rule['approval']=='confirmed' and rule['origin']=='human','статус решения')
        require('S6' in claims[rule['id']] and any(tags.get(j)=='S6' for j in d['evidence']),'связь S6')
        require(all(filled(d['confirmation'].get(k)) for k in ('actor','at','text')),'подтверждение')
        require(d['choice'] in q['options'] and 'S4' in claims[d['choice']] and
                d['choice']==saved[d['id']]['choice'],'выбор S4')
        require(d==saved[d['id']],'решение')
    else:
        q = p['questions'][0]
        require(not rules and q['status']=='open' and filled(q['impact']) and filled(q['text']),'открытый вопрос')
        require(q==saved[q['id']],'вопрос изменён')
    require(q['id'] in t['sender_ids'] and q['scope']==p['scope'],'ID отправителя для вопроса')
    require(any(a!=b and 'S4' in claims[a] and 'S5' in claims[b]
                for a in q['options'] for b in q['options']),'две альтернативы S4 и S5')
    # This fixture has one owner question and no technical uncertainty chain.
    # Validate the source rows first, then replay only those trusted inputs.
    require(not p.get('uncertainties'), 'лишние условия')
    if 'knowledge' in p or any('knowledge' in saved[c['id']] or 'knowledge_ids' in c for c in p['claims']):
        from core.ac.context import knowledge_for
        projected = [dict(saved[c['id']]) for c in p['claims']]
        entries = knowledge_for(dict(claims=projected, evidence=p['evidence'],
                                     decisions=p['decisions'], questions=p['questions']))
        require(entries == p.get('knowledge', []), 'основания выводов')
        require(all(('knowledge_ids' in old)==('knowledge_ids' in new)
                    and old.get('knowledge_ids')==new.get('knowledge_ids')
                    for old,new in zip(projected,p['claims'])), 'связи выводов')
    if require_02:
        verify_02(p,tags)


def observations(t,folder,phase):
    require(t['phase']==phase and t['direction'] in ('forward','reverse'),'фаза или направление')
    for key in 'sender reader client model package python session installation weekly_use scope'.split():
        require(filled(t[key]),key)
    require(t['fresh'] is True and set('development neighbor home expected logs'.split())<=t['probes'].keys()
            and all(v is False for v in t['probes'].values()),'изоляция')
    require(t['direct_reads']==[],'прямое чтение')
    require(t['errors']==t['omissions']==[],'ошибки или пропуски')
    require((folder/t['log']).resolve()!=(folder/t['snapshot']).resolve(),'журнал совпал со снимком')
    for key,title in [('log','журнал'),('snapshot','снимок')]:
        require((folder/t[key]).is_file() and read(folder,t[key]).strip(),title)


def covered(grants,path):
    return any(path==g or (g.endswith('/') and path.startswith(g)) for g in grants)


def permitted_ids(root,access,rows):
    state = root/'.analytics-context'
    plan = decode(read(state,'workspace.json'))['plan']
    registry = decode(read(state,'visibility.json'))
    grants = (plan['read'],access['read'],access['share'])
    allowed = {i for i,entry in registry.items() if entry['paths'] and
               all(covered(g,path) for path in entry['paths'] for g in grants)}
    # Losing a dependency also hides its dependants and any orphaned decision rule.
    while True:
        rules = {rows[i]['rule_id'] for i in allowed if rows[i]['kind']=='decision'}
        hidden = {i for i in allowed if links(rows[i])-allowed or
                  (rows[i]['kind']=='claim' and 'applies_to' in rows[i] and i not in rules)}
        if not hidden:
            return allowed
        allowed -= hidden


def direct_hits(rows,request):
    # Match against the captured records, never the client's cache or command.
    variants = request.get('variants',[])
    require(isinstance(variants,list) and all(filled(v) for v in variants),'варианты поиска')
    terms = [s.strip() for s in [request['query'],*variants]]
    folded = {s.casefold() for s in terms}
    result = {}
    with closing(sqlite3.connect(':memory:')) as db:
        db.execute("""CREATE VIRTUAL TABLE docs USING fts5(
                    id UNINDEXED, body, tokenize="unicode61 tokenchars '_'")""")
        for i,r in rows.items():
            names = [('id',i),('name',r.get('name',''))]
            names.extend(('alias',alias) for alias in r.get('aliases',[]))
            for reason,name in names:
                if name.casefold() in folded:
                    result[i] = reason
                    break
            fields = [name for _,name in names]+[r.get(k,'') for k in ('text','value','impact','relation')]
            fields.extend([r.get('definition',{}).get('text',''),*r.get('limitations',[])])
            for item in r.get('knowledge',[]):
                fields.extend([item['text'],item['reasoning']])
            db.execute('INSERT INTO docs VALUES (?,?)',(i,' '.join(fields)))
        for term in terms:
            words = re.findall(r'\w+',term)
            if words:
                phrase = '"'+ ' '.join(words)+'"'
                for i, in db.execute('SELECT id FROM docs WHERE docs MATCH ?',(phrase,)):
                    result.setdefault(i,'text')
    return result


def calls(root,t,phase,expected,response):
    saved = records(root)
    ids = t['sender_ids']
    require(isinstance(ids,list) and len(set(ids))==len(ids) and set(ids)<=saved.keys(),'ID отправителя')
    archive = Path(t['archive'])
    require(archive.is_absolute() and archive.is_file() and sha(archive.read_bytes())==t['archive_sha256'],'архив')
    seq = t['calls']
    require(len(seq)>=2,'обращения search и assemble')
    edges = graph(saved)
    found = set()
    for n,call in enumerate(seq):
        last = n==len(seq)-1
        op = 'assemble' if last else 'search'
        argv = call['argv']
        require(len(argv)>=5 and filled(argv[0]) and all(x in ('-I','-E','-B') for x in argv[1:-4])
                and argv[-4:]==[str(archive),op,'--root',str(root)],'обращения или путь запуска')
        require(call['archive_sha256']==t['archive_sha256'],'архив вызова')
        req,reply = call['request'],call['response']
        access = req['access']
        require(type(req['v']) is type(reply['v']) is int and req['v']==reply['v']==1 and req['scope']==t['scope'] and access['write']==[]
                and access['state']=='read' and access['recipient']=='workspace-owner' and
                all(isinstance(access[k],list) and access[k] for k in ('metadata','read','share')),'права вызова')
        require(type(call['exit']) is int and call['exit']==(expected[phase]['exit'] if last else 0),'код процесса')
        allowed = permitted_ids(root,access,saved)
        if last:
            require(reply==response,'копия ответа assemble')
            packet = reply['data']['packet']
            delivered = {row['id'] for group in GROUPS.values() for row in packet[group]}
            delivered.update(d['question_id'] for d in packet['decisions'])
            require(delivered.union(req['ids'])<=allowed,'права на ID сборки')
            for loc in packet['evidence']+[c['definition'] for c in packet['claims']]:
                for permission in ('read','share'):
                    require(covered(access[permission],loc['path']),'права на основание')
            require(all(c.get('agent_note')==req.get('notes',{}).get(c['id']) for c in packet['claims']),
                    'пояснение отсутствует в запросе')
            require(req['ids'] and set(req['ids'])<=found,'поиск не дал выбранные ID')
            continue
        require(filled(req['query']) and reply['status']=='ok' and reply['issues']==[],'поиск')
        hits = reply['data']['candidates']
        scoped = {i:r for i,r in saved.items() if i in allowed and r.get('scope',t['scope'])==t['scope']}
        require(all({h['id'],*h['path']}<=scoped.keys() for h in hits),'права на ID или связь поиска')
        direct = {h['id']:h['reason'] for h in hits if h['reason'] in ('id','name','alias','text')}
        require(direct==direct_hits(scoped,req),'поиск отклонён, запрос поиска не подтверждает прямые совпадения')
        visible_edges = {i:edges[i] & scoped.keys() for i in scoped}
        require(len(hits)==len({h['id'] for h in hits}) and
                {h['id'] for h in hits}==reachable(visible_edges,direct),'неполная связь поиска')
        for hit in hits:
            path = hit['path']
            require(path and len(path)==len(set(path)) and path[0] in direct and path[-1]==hit['id'] and
                    ((len(path)==1 and hit['id'] in direct) or (len(path)>1 and hit['reason']=='related')) and
                    all(b in edges[a] for a,b in zip(path,path[1:])),'связь поиска')
            require(hit['id'] in ids and hit['kind']==saved[hit['id']]['kind'],'ID отправителя в поиске')
            row = saved[hit['id']]
            status = 'current' if row['kind']=='evidence' else row.get('freshness','unknown')
            require(hit['freshness']==status,'статус поиска')
            found.add(hit['id'])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--require-02',action='store_true',help='требовать фрагменты, coverage для CSV и только S6 для решения и правила')
    parser.add_argument('--phase',required=True,choices=['blind','owner'])
    for name in ('root','response','markdown','trace'):
        parser.add_argument('--'+name,type=Path,required=True)
    a = parser.parse_args(argv)
    results = []
    def check(title,fn):
        try:
            value = fn()
        except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,RuntimeError,sqlite3.Error) as exc:
            results.append(dict(criterion=title,ok=False,reason=str(exc)))
            return None
        results.append(dict(criterion=title,ok=True,reason='проверено'))
        return value

    root = a.root.absolute()
    expected = decode(EXPECTED.read_bytes())
    raw = check('stdout',a.response.read_bytes)
    md = check('доставка',a.markdown.read_bytes)
    t = check('трасса',lambda:decode(a.trace.read_bytes()))
    r = check('ответ',lambda:decode(raw))
    check('наблюдения',lambda:observations(t,a.trace.absolute().parent,a.phase))
    check('хеш JSON',lambda:require(sha(raw)==t['response_sha256'],'SHA-256'))
    check('хеш Markdown',lambda:require(sha(md)==t['markdown_sha256'],'SHA-256'))
    check('статус',lambda:require(r['v']==1 and r['status']==expected[a.phase]['status'],'статус фазы'))
    check('вызовы',lambda:calls(root,t,a.phase,expected,r))
    check('доставленный текст',lambda:require(normalize(md.decode())==normalize(r['data']['markdown']),'различие'))
    p = check('разбор Markdown',lambda:parse_markdown(md.decode()))
    check('JSON',lambda:verify_packet(root,a.phase,expected,t,r['data']['packet'],r,a.require_02))
    check('Markdown',lambda:verify_packet(root,a.phase,expected,t,p,r,a.require_02))
    check('равенство форм',lambda:require(p==r['data']['packet'],'различие полей'))
    ok = all(item['ok'] for item in results)
    print(json.dumps(dict(mechanical=ok,manual_review_required=True,checks=results),ensure_ascii=False))
    return int(not ok)


if __name__=='__main__':
    raise SystemExit(main())
