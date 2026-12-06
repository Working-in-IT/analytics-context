"""One request per process. Never pass exception text or tracebacks to a recipient."""
import argparse
import json
from pathlib import Path
import sys

from .paths import Access, Conflict, Invalid, locked, quarantine
from .records import SchemaError

OPS = 'inspect preview-plan approve validate apply recover pending resolve rebuild scopes search assemble check-answer'.split()


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Invalid('duplicate')
    return result


def reject(_):
    raise Invalid('invalid')


def dispatch(ctx, op, body):
    if op in ('inspect', 'preview-plan', 'approve'):
        from . import workspace
        return getattr(workspace, op.replace('-', '_'))(ctx, body)
    if op == 'validate':
        from .records import validate
        return validate(ctx, body)
    if op in ('apply', 'recover'):
        from . import writer
        return getattr(writer, op)(ctx, body)
    if op in ('pending','resolve'):
        from . import decisions
        if op == 'pending':
            if body:
                raise Invalid('unexpected')
            return decisions.pending(ctx)
        return decisions.resolve(ctx, body)
    if op == 'check-answer':
        from .context import check_answer
        return check_answer(ctx, body)
    if op in ('rebuild','search','scopes'):
        from . import index
        if op == 'scopes':
            return index.scopes(ctx, body)
        if op == 'search':
            return dict(candidates=index.search(ctx, body))
        return index.rebuild(ctx, body)
    from .context import assemble
    return assemble(ctx, body)


def run(op, root, raw):
    body = json.loads(raw, object_pairs_hook=unique, parse_constant=reject)
    if not isinstance(body,dict) or type(body.get('v')) is not int or body.pop('v') != 1:
        raise Invalid('version')
    with Access(root,body.pop('access')) as ctx:
        if op in ('pending','search','scopes') or op=='inspect' and body.get('view')=='current':
            with locked(ctx):
                data = dispatch(ctx,op,body)
                if ctx.full and quarantine(ctx)[2]:
                    data.setdefault('_issues',[]).append('unfinished_group')
        else:
            data = dispatch(ctx,op,body)
    issues = data.pop('_issues',[])
    if data.get('state') == 'conflict':
        return 3,'conflict',data,['review_required']
    if issues or data.get('quarantined_ids'):
        return 3,'partial',data,issues or ['review_required']
    return 0,'unchanged' if data.get('state')=='unchanged' else 'ok',data,[]


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("arguments")


def main(argv=None):
    parser = Parser(description='Analytics Context • JSON v1 on stdin')
    parser.add_argument('op',choices=OPS)
    parser.add_argument('--root',type=Path,required=True)
    try:
        args = parser.parse_args(argv)
        code,status,data,issues = run(args.op,args.root,sys.stdin.buffer.read().decode('utf-8-sig'))
        result = json.dumps(dict(v=1,status=status,data=data,issues=issues),
                            ensure_ascii=False,allow_nan=False).encode('utf8')
    except SchemaError as exc:
        code,result = 2,json.dumps(dict(v=1,status='invalid',data={},issues=['invalid',exc.detail])).encode()
    except Conflict:
        code,result = 3,b'{"v":1,"status":"conflict","data":{},"issues":["inspect_again"]}'
    except Exception as exc:
        # Output is deliberately identical for absent and inaccessible objects.
        denied = isinstance(exc,(PermissionError,FileNotFoundError)) or (
            isinstance(exc,Invalid) and str(exc)=='denied')
        status = 'denied' if denied else 'invalid'
        reason = str(exc) if isinstance(exc,Invalid) and str(exc) in ('fts5_unavailable','ambiguous_scope','local_ntfs_required','unsafe_windows_path','physical_root_required') else status
        code,result = 2,json.dumps(dict(v=1,status=status,data={},issues=[reason])).encode()
    sys.stdout.buffer.write(result+b'\n')
    return code
