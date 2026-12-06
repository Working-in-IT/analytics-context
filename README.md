# Analytics Context

Give the next analyst or agent a starting point. Analytics Context records what a metric means, where the definition came from, which rules an owner approved, and what still needs checking. It follows your existing folder structure and keeps its history and search index in `.analytics-context/`.

The guides and CLI are in English. The agent can interview you and answer in your language. It preserves original quotes and follows the language of your workspace when writing notes.

[Install from ZIP](#install-from-zip) · [CLI reference](docs/cli.md) · [Windows](docs/windows.md) · [Development and tests](docs/development.md)

## Install in Codex

Use a recent Codex CLI with `codex plugin` support, Git, and Python 3.11+ with SQLite FTS5 and serialization. Run `codex login` if you are signed out. No Python packages or separate database server are required.

macOS is the tested platform. Windows support targets local NTFS and still needs native verification. Read the [Windows precautions](docs/windows.md) before writing. Start with a disposable folder outside cloud sync.

```sh
codex plugin marketplace add Working-in-IT/analytics-context --ref v0.6.1
codex plugin add analytics-context@analytics-context-local
codex plugin list
```

Look for Analytics Context in the list. If the marketplace already exists, see [Updating](#updating). Start a new chat after installation.

## Try it in an empty folder

Create a small shop example. Run one of the following blocks in a location where you can create a new folder.

**macOS Terminal**

```sh
mkdir shop-demo && cd shop-demo
mkdir inputs product
echo 'Weekly payment rate is the mean of daily payment rates.' > inputs/report.md
echo 'The dashboard guide defines weekly payment rate as total paid checkouts divided by total checkouts for the week.' > inputs/dashboard.md
echo '# Shop metrics' > product/metrics.md
codex
```

**Windows PowerShell**

```powershell
mkdir shop-demo
cd shop-demo
mkdir inputs, product
'Weekly payment rate is the mean of daily payment rates.' | Set-Content -Encoding ascii inputs/report.md
'The dashboard guide defines weekly payment rate as total paid checkouts divided by total checkouts for the week.' | Set-Content -Encoding ascii inputs/dashboard.md
'# Shop metrics' | Set-Content -Encoding ascii product/metrics.md
codex
```

If Codex asks whether you trust the folder, verify that it is the demo you just created. Allow workspace writes for the collection step. If you resume a session, check that it still has workspace write access.

**1. Ask for a plan.** Paste this into Codex.

> Use Analytics Context to prepare the weekly payment rate definition for me, the shop analyst. You may read inputs/report.md, inputs/dashboard.md and product/metrics.md and show their contents to me. Propose a plan to record both definitions, their sources and any unresolved choice in product/metrics.md and the local plugin state. Keep inputs unchanged. Show the exact plan for approval before writing anything.

Check the paths and the proposed changes. A directory ending in a slash includes future files. Answer any questions. If the scope is right, reply in the same chat.

> I approve the exact plan you just showed. Save it and collect the context now. Leave the choice of formula open.

**2. Inspect the result.** Look for an update to `product/metrics.md` and a hidden `.analytics-context/` folder. Approving collection does not settle the business rule.

**3. Test a fresh chat.** Exit Codex and run `codex` again in the same folder. Paste this request.

> Use Analytics Context in read-only mode. What does weekly payment rate mean for this shop? You may read the saved plugin state, inputs/report.md, inputs/dashboard.md and product/metrics.md and share the evidence with me. Explain both definitions, what could make them differ and what still needs a decision. Do not change any files.

The answer should cite both documents. The report weights days equally. The dashboard formula gives more weight to days with more checkouts. Neither document establishes what the running code does or which rule the owner approved.

If the agent cannot find the skills, check `codex plugin list` and reopen Codex. For Python errors, ask the agent to run the bundled `ac.pyz doctor` and report the interpreter and SQLite checks. A passing runtime check alone does not verify workspace permissions.

## Use it on your project

Start in a copy. Name the product, the question, the audience and the sources you can share. Ask the agent to inspect the folder and suggest what to investigate first. Review permissions before approving. Other work can continue while disputed definitions await a decision.

| Skill | When to use it |
| --- | --- |
| `analytics-setup` | Interview the owner, inspect the folder and agree on a plan. |
| `analytics-collect` | Gather or refresh evidence and record gaps. |
| `analytics-review` | Compare alternatives and record an owner's decision for a specific use. |
| `analytics-context` | Prepare a source-backed handoff for another chat or analyst. |

The agent distinguishes documented claims, inferences, verified implementation, approved rules and unknowns. Exact text checks cannot establish that a paraphrase is true. Review consequential decisions yourself.

Use a trusted, single-owner folder. Anyone with direct file access can read history and bypass CLI restrictions. Your agent provider may process material you share. Keep secrets out and exclude the working knowledge base from public repositories.

## Install from ZIP

Download the [0.6.1 ZIP](https://github.com/Working-in-IT/analytics-context/releases/download/v0.6.1/analytics-context-0.6.1.zip) and [SHA256SUMS](https://github.com/Working-in-IT/analytics-context/releases/download/v0.6.1/SHA256SUMS). Compare the digest using `shasum -a 256` or PowerShell `Get-FileHash` on the ZIP. Extract it to a permanent location. From the directory containing `ac.pyz` and `plugin/`, run the following commands. This replaces the Git installation step.

```sh
codex plugin marketplace add .
codex plugin add analytics-context@analytics-context-local
codex plugin list
```

For another agent that supports skills, copy the complete skill directories from [plugin/skills](plugin/skills), including scripts and references. The top-level `skills/` directory is for development. A Claude Code manifest is included, but this release has not been tested in Claude Code. Clients that can run processes can also use the [JSON CLI](docs/cli.md).

## Updating

Stop writes, close editors and back up the whole workspace, including hidden state. Update all readers and writers together. Approving a new plan can migrate older state. To roll back, save subsequent manual edits and restore matching workspace and plugin versions.

Run `codex plugin marketplace list` and check the source. If you are replacing your previous Analytics Context installation, remove that plugin and its dedicated marketplace, then repeat the install steps for the new tag or ZIP. Leave unrelated marketplaces intact.

```sh
codex plugin remove analytics-context@analytics-context-local
codex plugin marketplace remove analytics-context-local
```
