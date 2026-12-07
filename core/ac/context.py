"""Create a scoped handoff from the same authorized graph for both representations."""
from collections import Counter
from datetime import datetime, timezone
import json
import unicodedata

from . import facts, index, paths, records
from .paths import Invalid, canonical, digest, locked, quarantine

SECTIONS = [('knowledge','Basis for conclusions'),('claims','Claims'),('fragments','Definition fragments'),
            ('evidence','Evidence'),('questions','Open questions'),
            ('uncertainties','Conditions and outstanding checks'),
            ('purposes','Available purposes'),('decisions','Decisions'),('objects','Objects'),
            ('facts','Typed findings')]


def markdown(packet):
    # Keep exact field names, multiline extracts and hashes recoverable even for Markdown input.
    lines = ['# Analyst context','']
    for key,title in [('question','Question'),('scope','Scope'),('applies_to','Purpose'),
                      ('purpose_id','Purpose ID'),('checked_at','Checked at'),('issues','Issues')]:
        if packet.get(key):
            lines.extend([f'**{title}**', '', '    '+json.dumps(packet[key],ensure_ascii=False),''])
    for key,title in SECTIONS:
        # The fragments heading distinguishes an empty table from legacy inline packets.
        if key not in packet or (not packet[key] and key!='fragments'):
            continue
        lines.extend(['## '+title,''])
        for row in packet[key]:
            lines.extend(['### '+row['id'],''])
            lines.extend('    '+line for line in json.dumps(row,ensure_ascii=False,indent=2).split('\n'))
            lines.append('')
    return '\n'.join(lines)


def compact_definitions(claims):
    # Only factor out text already present in the authorized projection. Locators
    # and read times belong to individual claims, even for identical excerpts.
    texts = {}
    for claim in claims:
        loc = claim.get('definition')
        if not loc or not isinstance(loc.get('text'),str):
            continue
        ref = loc['fragment_sha256']
        compact = dict(loc,text_ref=ref)
        texts[ref] = compact.pop('text')
        claim['definition'] = compact
    return [dict(id=ref,text=text) for ref,text in sorted(texts.items())]


def assemble(ctx,request):
    allowed = {'ids','scope','question','applies_to','purpose_id','notes','limit'}
    ids = request.get('ids')
    scope,question = request.get('scope'),request.get('question')
    use,notes,limit = request.get('applies_to',''),request.get('notes',{}),request.get('limit',None)
    purpose_id = request.get('purpose_id')
    if 'purpose_id' in request and ('applies_to' in request or not isinstance(purpose_id,str)
                                    or not purpose_id.strip()):
        raise Invalid('request')
    if (request.keys()-allowed or not isinstance(ids,list) or not ids
        or not all(isinstance(s,str) and s.strip() for s in (scope,question))
        or not isinstance(use,str) or not isinstance(notes,dict)
        or not all(isinstance(v,str) for v in notes.values())
        or limit is not None and (type(limit) is not int or limit<1)):
        raise Invalid('request')
    with locked(ctx):
        selection = None

        def select(label, rows, seeds, required):
            nonlocal selection
            graph, selection = _purpose_graph(label, rows, seeds, required, use, purpose_id)
            return graph

        scope, related = index.scoped_related(ctx, ids, scope, select=select)
        rows = {r['id']:r for r in related}
        if set(ids)-rows.keys() or notes.keys()-rows.keys():
            raise Invalid('denied')
        if notes and not ctx.full:
            raise Invalid('denied')
        return packet_for(rows,scope,question,use,notes,limit,ctx.full and bool(quarantine(ctx)[2]),
                          purpose_id, selection=selection)


def uncertainties(rows):
    """Fold only the visible history. Missing or stale closure leaves the gap open."""
    following = {r['previous']:r for r in rows.values() if r['kind']=='uncertainty_update'}
    result = []
    for base in rows.values():
        if base['kind']!='uncertainty':
            continue
        history = []
        last = base
        while last['id'] in following:
            last = following[last['id']]
            history.append(last)
        closed = (last['status']=='closed' and last.get('freshness')!='stale'
                  and base.get('freshness')!='stale')
        result.append(dict(base,updates=history,status='closed' if closed else 'open'))
    return result


def knowledge_for(packet):
    """Project only active support. Keep a marker even when a classification expires."""
    claims = {c['id']:c for c in packet['claims']}
    evidence = {e['id']:e for e in packet['evidence']}
    active = {i for i,c in claims.items() if c.get('freshness') not in ('stale','needs_review')
              and c.get('verification')!='refuted'}
    entries = {}

    def add(source, ids, level, text, reasoning, refs):
        ids = sorted(set(ids) & claims.keys())
        refs = sorted(set(refs))
        if not ids or (level!='unknown' and (not active.issuperset(ids)
                or any(evidence.get(e,{}).get('freshness')!='current' for e in refs))):
            return
        entry = dict(source_kind=source['kind'],source_id=source['id'],claim_ids=ids,
                     level=level,text=text,reasoning=reasoning,evidence=refs)
        key = 'k.'+digest(canonical(entry))
        if key not in entries:
            entries[key] = dict(id=key,**entry)

    for cid,claim in claims.items():
        if 'knowledge' in claim:
            claim['knowledge_ids'] = []
            for item in claim.pop('knowledge'):
                add(claim,[cid],item['level'],item['text'],item['reasoning'],item['evidence'])
    for decision in packet['decisions']:
        rule = claims[decision['rule_id']]
        add(decision,[rule['id']],'approved',rule['value'],decision['confirmation']['text'],decision['evidence'])
    for q in packet['questions']:
        options = set(q.get('options',[])) & claims.keys()
        refs = [e for cid in options for e in claims[cid]['evidence']]
        if options:
            add(q,options,'unknown',q['text'],q['impact'],refs)
    for gap in packet.get('uncertainties',[]):
        ids = gap['depends_on']
        history = gap['updates']
        if any('level' in update for update in history):
            for cid in set(ids) & claims.keys():
                claims[cid].setdefault('knowledge_ids',[])
        if gap['status']=='open':
            refs = [e for r in [gap,*history] for e in r['evidence']]
            add(gap,ids,'unknown',gap['condition'],gap['missing_proof'],refs)
        elif history and 'level' in history[-1]:
            last = history[-1]
            add(last,ids,last['level'],last['text'],last['reasoning'],last['evidence'])
    for entry in entries.values():
        if entry['level']!='unknown':
            for cid in entry['claim_ids']:
                claims[cid].setdefault('knowledge_ids',[]).append(entry['id'])
    for cid,claim in claims.items():
        if claim.get('knowledge_ids')==[]:
            add(claim,[cid],'unknown','This claim has no current evidence.',
                'Check the claim status and sources before drawing the conclusion again.',
                claim['evidence'])
    return list(entries.values())


def purpose_key(scope,label):
    # Keep distinct legacy spellings addressable even when normalization collides.
    return 'purpose-'+digest(canonical([scope,label]))


def purpose_name(label):
    return ' '.join(unicodedata.normalize('NFC',label).lower().split())


def purpose_names(row):
    return {purpose_name(s) for s in [row['applies_to'],*row.get('purpose_aliases',[])] if s}


def _purpose_match(scope, row, use, purpose_id):
    return (purpose_id == purpose_key(scope, row["applies_to"])
            or bool(use and use in purpose_names(row)))


def _current_decision(row, rows):
    return (row.get("freshness") != "stale" and row["rule_id"] in rows
            and rows[row["rule_id"]].get("freshness") != "stale")


def _with_selected_decisions(rows, selected):
    return {i: row for i, row in rows.items() if row["kind"] != "decision" or i in selected}


def _purpose_graph(scope, rows, seeds, required, use, purpose_id):
    name = purpose_name(use)
    candidates = {i for i, row in rows.items() if row["kind"] == "decision"
                  and _current_decision(row, rows) and _purpose_match(scope, row, name, purpose_id)}
    graph = facts.close_dependencies(_with_selected_decisions(rows, candidates), required)
    if set(seeds) - graph.keys():
        return graph, None
    reached = {path[-1] for path in index._walk(graph, sorted(set(seeds)), required=required)}

    # Discover an authorized decision only through a reachable question. Its
    # excluded rule and proof must never provide links to another question.
    catalog = {i: row for i, row in rows.items()
               if row["kind"] == "decision" and row["question_id"] in reached}
    for decision in list(catalog.values()):
        rule = decision["rule_id"]
        if rule in rows:
            catalog[rule] = rows[rule]
    issues = []
    purposes, decisions = select_purpose(catalog, scope, use, purpose_id, issues)
    selected = {d["id"] for d in decisions}
    if selected != candidates:
        graph = facts.close_dependencies(_with_selected_decisions(graph, selected), required)
    return graph, (purposes, decisions, issues)


def select_purpose(rows,scope,use,purpose_id,issues):
    # Match each decision independently. An alias approved for one question
    # cannot authorize a second rule even when the canonical labels coincide.
    available, matches = [], []
    name = purpose_name(use)
    for row in rows.values():
        if row['kind']!='decision' or not row.get('applies_to'):
            continue
        key = purpose_key(scope,row['applies_to'])
        current = _current_decision(row, rows)
        if current:
            available.append(dict(id=key,label=row['applies_to'],question_id=row['question_id'],
                                  aliases=[s for s in row.get('purpose_aliases',[]) if s]))
        if _purpose_match(scope, row, name, purpose_id):
            matches.append((key,row,current))
    # A stale competitor still prevents automatic reinterpretation of a name.
    counts = Counter(row['question_id'] for _,row,_ in matches)
    if len({key for key,_,_ in matches})>1 or any(n>1 for n in counts.values()):
        issues.append('ambiguous_purpose')
        return available,[]
    if (name or purpose_id) and not any(current for _,_,current in matches) and available:
        issues.append('unknown_purpose')
    return available,[row for _,row,current in matches if current]


def packet_for(rows,scope,question,use,notes,limit,unfinished=False,purpose_id=None,*,selection=None):
    if selection is None:
        issues = []
        purposes,decisions = select_purpose(rows,scope,use,purpose_id,issues)
        rows = facts.close_visibility(_with_selected_decisions(rows, {d["id"] for d in decisions}), {})
    else:
        purposes,decisions,issues = selection
    if unfinished:
        issues.insert(0,'unfinished_group')
    decisions = [d for d in decisions if d["id"] in rows]
    closed = {d['question_id'] for d in decisions}
    rules = {d['rule_id'] for d in decisions}
    questions = [r for r in rows.values() if r['kind']=='question' and r['id'] not in closed]
    issues.extend(q['id'] for q in questions)
    claims = []
    gaps = uncertainties(rows)
    affected = set()
    used = set()
    for gap in gaps:
        for observation in [gap,*gap['updates']]:
            used.update(observation['evidence'])
        if gap['status']=='open':
            issues.append('uncertainty:'+gap['id'])
            affected.update(gap['depends_on'])
    for r in rows.values():
        if r['kind']!='claim' or ('applies_to' in r and r['id'] not in rules):
            continue
        current = r.get('freshness')!='stale'
        if not current:
            issues.append('recheck:'+r['id'])
        applicability = ('Needs review' if not current else
                         'Confirmed for the specified purpose' if r['id'] in rules else
                         'In scope. Original status and limitations still apply.')
        reason = ('The scope and purpose match the decision.' if r['id'] in rules
                  else 'The scope matches. Assess relevance to the question.')
        if r['id'] in affected:
            applicability = 'The conclusion depends on an unresolved condition. Check uncertainties.'
        claim = dict(r,applicability=applicability,applicability_reason=reason)
        if r['id'] in notes:
            claim['agent_note'] = notes[r['id']]
        claims.append(claim)
        used.update(r.get('evidence',[]))
        used.update(r.get(k) for k in ('subject','object'))
    findings = [row for row in rows.values() if row["kind"] == "fact"]
    for fact in findings:
        used.update(facts.references(fact))
        if fact.get("freshness") == "stale":
            issues.append(f"recheck:{fact['id']}")
    if not claims and not findings:
        issues.append('no_applicable_claim')
    label = decisions[0]["applies_to"] if purpose_id and decisions else use
    packet = dict(question=question,scope=scope,applies_to=label,
                  checked_at=datetime.now(timezone.utc).isoformat(),claims=claims,
                  questions=questions,decisions=decisions,issues=issues,fragments=compact_definitions(claims),
                  evidence=[r for r in rows.values() if r['kind']=='evidence' and r['id'] in used],
                  objects=[r for r in rows.values() if r['kind']=='object' and r['id'] in used])
    if findings:
        packet["facts"] = findings
    if purposes:
        packet["purposes"] = purposes
    if purpose_id:
        packet["purpose_id"] = purpose_id
    if gaps:
        packet["uncertainties"] = gaps
    knowledge = knowledge_for(packet)
    if knowledge:
        packet['knowledge'] = knowledge
    rendered = markdown(packet)
    if limit and len(rendered)>limit:
        # Never detach an assertion from its caveats. Drop optional commentary first.
        for claim in claims:
            claim.pop('agent_note',None)
        rendered = markdown(packet)
        if len(rendered)>limit:
            issues.append('increase_limit')
            for key,_ in SECTIONS:
                if key in packet:
                    packet[key] = []
            rendered = 'Increase the limit to include the evidence and caveats.'
            if len(rendered)>limit:
                rendered = ''
    return dict(packet=packet,markdown=rendered,_issues=issues)


def check_answer(ctx, request):
    """Check declared support against a fresh authorized packet, never infer prose meaning."""
    records._fields(request, 'context conclusions')
    conclusions = request['conclusions']
    if not isinstance(request['context'], dict) or not isinstance(conclusions, list) or not conclusions:
        raise Invalid('request')
    with locked(ctx):
        packet = assemble(ctx, request['context'])['packet']
        # Legacy questions may join public and private alternatives. Never
        # disclose whether an invisible competing option actually exists.
        # A narrowed plan can cover all current permissions yet hide older records.
        full_visibility = ctx.full and paths.visible(ctx).keys() == paths.registry(ctx).keys()
    claims = {r['id']:r for r in packet['claims']}
    evidence = {r['id']:r for r in packet['evidence']}
    gaps = packet.get('uncertainties', [])
    knowledge = {k['id']:k for k in packet.get('knowledge',[])}
    fragments = {f['id']:f['text'] for f in packet['fragments']}
    derived = {c for k in knowledge.values() if k['level']=='derived' for c in k['claim_ids']}
    reported, unknown = set(), set()
    remaining = {g['id'] for g in gaps if g['status']=='open'}
    for i, item in enumerate(conclusions):
        ptr = f'/conclusions/{i}'
        records._fields(item, 'text claim_ids evidence status uncertainties limitations',
                        'level knowledge_ids', pointer=ptr)
        records._text(item['text'], ptr+'/text')
        records._strings(item['limitations'], ptr+'/limitations')
        for field in ('claim_ids','evidence','uncertainties'):
            records._refs(item[field], ptr+'/'+field, field)
        ids = set(item['claim_ids'])
        if not ids or ids - claims.keys():
            raise records.SchemaError(ptr+'/claim_ids', 'Use available claims from this packet')
        if ('level' in item or 'knowledge_ids' in item or
                any('knowledge_ids' in claims[c] for c in ids)):
            refs = records._refs(item.get('knowledge_ids'),ptr+'/knowledge_ids','knowledge')
            if len(refs)!=1 or refs[0] not in knowledge:
                raise records.SchemaError(ptr+'/knowledge_ids','Cite one active knowledge entry from this packet')
            entry = knowledge[refs[0]]
            expected_text = entry['text']
            level = item.get('level')
            if entry['level']!=level:
                raise records.SchemaError(ptr+'/level','Match the level of the cited knowledge entry')
            if ids != set(entry['claim_ids']):
                raise records.SchemaError(ptr+'/claim_ids','Use exactly the claims linked to the cited knowledge')
            if (level=='unknown') != (item['status']=='unknown'):
                raise records.SchemaError(ptr+'/status','Use unknown status exactly for unknown knowledge')
            if level=='unknown':
                unknown.update(ids)
            elif level=='derived':
                reported.update(ids)
        else:
            if len(ids)!=1:
                raise records.SchemaError(ptr+'/claim_ids','Quote one unclassified claim per conclusion')
            claim = claims[item['claim_ids'][0]]
            definition = claim['definition']
            expected_text = claim.get('value',definition.get('text',fragments.get(definition.get('text_ref'))))
        if item['text'] != expected_text:
            raise records.SchemaError(ptr+'/text','Copy the exact knowledge text or legacy claim definition from the packet')
        linked = [g for g in gaps if ids.intersection(g['depends_on'])]
        opened = [g for g in linked if g['status']=='open']
        required = {g['id'] for g in opened}
        if set(item['uncertainties']) != required:
            raise records.SchemaError(ptr+'/uncertainties', 'Include all applicable open conditions')
        remaining -= required
        questions = [q for q in packet['questions'] if ids.intersection(q['options'])]
        limits = {q['impact'] for q in questions}
        for gap in opened:
            limits.update([gap['impact'],gap['missing_proof']])
        proof = {e for g in linked for r in [g,*g['updates']] for e in r['evidence']}
        factual = full_visibility and not (opened or questions or 'unfinished_group' in packet['issues'])
        for cid in ids:
            claim = claims[cid]
            limits.update(claim['limitations'])
            if 'coverage' in claim:
                limits.add(claim['coverage']['cannot_verify'])
            proof.update(claim['evidence'])
            factual &= (claim['freshness']=='current' and
                        (claim['verification']=='verified' or claim['approval']=='confirmed'))
        if set(item['evidence']) != proof or proof - evidence.keys():
            raise records.SchemaError(ptr+'/evidence', 'Cite exactly the linked evidence, including updates')
        if limits != set(item['limitations']):
            raise records.SchemaError(ptr+'/limitations', 'Include exactly the limitations, coverage, impacts and missing proof verbatim')
        factual &= all(evidence[e]['freshness']=='current' for e in proof)
        status = item['status']
        if (status not in ('fact','conditional','unknown') or (status=='fact' and not factual)
                or (status=='conditional' and any(claims[c]['verification']=='refuted' for c in ids))):
            raise records.SchemaError(ptr+'/status', 'Use fact only with full plan and registry visibility and supported current claims, conditional for qualified conclusions, unknown otherwise')
    if (unknown & derived) - reported:
        raise records.SchemaError('/conclusions','Separate available deductions on the same claims from unresolved questions')
    if remaining:
        raise records.SchemaError('/conclusions', 'Address every open condition in the packet')
    return dict(valid=True,checked=len(conclusions),text_match='exact',semantic_review_required=True)
