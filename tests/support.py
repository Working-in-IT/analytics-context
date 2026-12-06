"""Shared public-protocol fixtures, using the same shapes as the CLI examples."""
from pathlib import Path

from ac import workspace
from ac.paths import Access


def rights(**changes):
    return dict(recipient="workspace-owner", metadata=["inputs/", "product/"],
                read=["inputs/", "product/"], share=["inputs/", "product/"],
                write=["product/metrics.md", "product/index.md"], state="write") | changes


def approval():
    return {"run_id": "r1", "plan": {
        "domain": "store", "mode": "local", "read": rights()["read"],
        "write": rights()["write"], "state": "write", "retain_displaced": True,
        "mapping": {"metric": "product/metrics.md", "navigation": "product/index.md"},
        "actions": ["append", "create", "resolve", "rebuild", "recover"],
        "scope": "Сравнение недельных определений и учёт будущего решения владельца"},
        "confirmation": {"actor": "участник примера", "at": "2026-10-26T12:00:00Z",
                         "text": "Подтверждаю показанный план"}}


def signed_plan(ctx, request):
    view = workspace.preview_plan(ctx, {"plan": request["plan"]})
    return request | dict(fingerprint=view["fingerprint"],
                          confirmation=request["confirmation"] | dict(confirmed=True))


def approved(root: Path) -> Access:
    if not (root / "inputs").exists():
        from tools.store_fixture import prepare
        prepare(root, root.parent / (root.name + ".receipt.json"))
    ctx = Access(root, rights())
    workspace.approve(ctx, signed_plan(ctx, approval()))
    return ctx


def proposal(root: Path) -> dict:
    import json
    fixture = Path(__file__).parent / "expected/contract.json"
    batch = json.loads(fixture.read_text(encoding="utf-8"))[4]
    with Access(root, rights()) as ctx:
        current = workspace.inspect(ctx, {"view": "current"})
    return batch | {"plan_id": current["plan_id"], "expected": current["revision"]}
