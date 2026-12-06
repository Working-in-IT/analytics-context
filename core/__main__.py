import json
import sys

from ac.runtime import ensure

runtime = ensure()
if sys.argv[1:] == ['doctor']:
    try:
        from ac import paths, publish
        if sys.platform == 'darwin' and not hasattr(publish.LIB, 'renameatx_np'):
            runtime['backend'] = 'unsupported'
    except (ImportError, AttributeError, OSError):
        runtime['backend'] = 'unsupported'
    if runtime['backend'] == 'unsupported':
        print(json.dumps(dict(v=1, status='invalid', data=runtime, issues=['backend_unavailable'])))
        raise SystemExit(2)
    print(json.dumps(dict(v=1, status='ok', data=runtime, issues=[])))
    raise SystemExit(0)

from ac.cli import main

raise SystemExit(main())
