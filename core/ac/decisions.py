"""Keep the alternatives immutable. A human choice adds a separate scoped rule."""
from collections import Counter

from . import context, index, paths, records, workspace, writer
from .paths import Conflict, Invalid, canonical, identifier, locked


def pending(ctx):
    with locked(ctx):
        rows = index.projection(ctx)
        counts = Counter((r['question_id'],r['applies_to']) for r in rows.values()
                         if r['kind']=='decision')
        closed = {r['question_id'] for r in rows.values() if r['kind']=='decision'
                  and counts[r['question_id'],r['applies_to']]==1
                  and r.get('freshness')!='stale'
                  and rows.get(r['rule_id'],{}).get('freshness','stale')!='stale'}
        questions = [dict(q,alternatives=[rows[i] for i in q['options'] if i in rows])
                     for q in rows.values() if q['kind']=='question' and q['id'] not in closed]
        result = dict(questions=questions,
                      evidence=[r for r in rows.values() if r['kind']=='evidence'])
        gaps = [g for g in context.uncertainties(rows) if g['status']=='open']
        if gaps:
            result['uncertainties'] = gaps
        if ctx.full:
            result.update(revision=workspace.revision(ctx),plan_id=ctx.plan_id)
        return result


def _prepare(ctx,req):
    if not ctx.full or ctx.state!='write' or 'resolve' not in ctx.plan['actions']:
        raise Invalid('denied')
    # Old journals keep their exact request hashes. Only new proposals reach here.
    field = 'evidence' if 'evidence' in req else 'rule_evidence'
    refs = req.get(field)
    if ('evidence' in req and 'rule_evidence' in req or not isinstance(refs,list)
        or len(refs)>1 or any(not isinstance(ref,str) or not ref.strip() for ref in refs)):
        raise records.SchemaError('/'+field,
            'Передайте только rule_evidence с одним независимым основанием правила '
            'или [] для прямого ответа владельца. Оставьте основания реализации '
            'у альтернатив. Согласуйте формулировку и основание заново.')
    records._fields(req,'run_id plan_id group_id expected question_id choice rule scope applies_to confirmation '+field,
                    'purpose_aliases')
    if req['plan_id']!=ctx.plan_id or req['expected']!=workspace.revision(ctx):
        raise Conflict('changed_snapshot')
    workspace.confirmation(req['confirmation'])
    rule = req['rule']
    workspace._fields(rule,'id subject relation value')
    for value in [*rule.values(),req['scope'],req['applies_to']]:
        workspace._text(value)
    aliases = req.get('purpose_aliases',[])
    records._strings(aliases,'/purpose_aliases')
    names = context.purpose_names(req)
    if len(names)!=1+len(aliases):
        raise records.SchemaError('/purpose_aliases','Use distinct names including applies_to')
    rid = identifier(rule['id'])
    did = identifier('decision.'+rid)
    visible = paths.visible(ctx)
    if {paths.key(i) for i in paths.registry(ctx)} & {paths.key(rid),paths.key(did)}:
        raise Conflict('id_conflict')
    rows = index.projection(ctx)
    if any(label['file'].startswith('decisions/') and key not in rows
           for key,label in paths.registry(ctx).items()):
        raise Invalid('denied')
    q = rows.get(identifier(req['question_id']),{})
    if (q.get('kind')!='question' or q['scope']!=req['scope'] or req['choice'] not in q['options']
        or rows.get(rule['subject'],{}).get('kind')!='object'):
        raise Invalid('choice')
    if any(d['kind']=='decision' and d['question_id']==q['id'] and context.purpose_names(d) & names
           for d in rows.values()):
        raise Conflict('already_decided')
    for ref in refs:
        row = rows.get(identifier(ref),{})
        if row.get('kind')!='evidence' or row.get('freshness')=='stale':
            raise Invalid('evidence')
    path = ctx.plan['mapping']['metric']
    title = 'Решение '+rid
    text = req['scope']+' / '+req['applies_to']+'\n\n'+rule['value']
    writes = records.append_sections(ctx,[dict(path=path,heading=title,text=text)])
    loc = records.bind(ctx,dict(path=path,section='## '+title),writes)
    common = dict(scope=req['scope'],applies_to=req['applies_to'],evidence=refs)
    claim = dict(rule,**common,kind='claim',definition=loc,origin='human',
                 verification='unchecked',approval='confirmed',freshness='current',
                 limitations=['Только для указанного назначения.',
                              *([] if refs else ['Основание только в ответе человека.'])])
    decision = dict(common,id=did,kind='decision',question_id=q['id'],choice=req['choice'],
                    rule_id=rid,confirmation=req['confirmation'])
    if aliases:
        decision['purpose_aliases'] = aliases
    deps = {path}
    for ref in [rule['subject'],*refs]:
        deps.update(visible[ref]['paths'])
    labels = {}
    for row,folder,extra in [(claim,'records',[]),(decision,'decisions',visible[q['id']]['paths'])]:
        key = row['id']
        file = folder+'/'+key+'.json'
        labels[key] = dict(file=file,paths=sorted(deps.union(extra)),targets=[path])
        writes[paths.STATE+'/'+file] = canonical(row)
    return writes,labels,[rid,did]


def resolve(ctx,request):
    result = writer.commit_group(ctx,request,_prepare)
    rid = request['rule']['id']
    return dict(result,decision_id='decision.'+rid,rule_id=rid,
                purpose_id=context.purpose_key(request['scope'],request['applies_to']))
