# Continue the work on another computer (Mac)

How to pick up this project, and the Claude Code conversation about it, on another Mac.

## 1. The code

```bash
git clone git@github-work:shamim-inovi/standard-group-demo.git   # or, if already there:
cd standard-group-demo && git checkout 20.0 && git pull
```

`git@github-work:` is the SSH alias of the work GitHub account (in `~/.ssh/config`). On a new Mac,
add it first (same key as on the office Mac), or clone with `git@github.com:` and the right key.

## 2. The Claude conversation (optional)

The full conversation is not in git (it holds emails and demo passwords). It is in Google Drive,
folder **"Claude History - Standard Group Demo"**, file **`claude-history.tar.xz`**.

1. Download `claude-history.tar.xz` (to `~/Downloads`).
2. Unpack it and put the files where Claude Code looks for them. The folder name comes from the
   path Claude is started in, `/` replaced by `-`: for `/Users/shamim/opt/odoo` it is
   `-Users-shamim-opt-odoo`.

```bash
cd ~/Downloads
tar -xJf claude-history.tar.xz          # gives the folder claude-history/
mkdir -p ~/.claude/projects/-Users-shamim-opt-odoo
cp claude-history/*.jsonl ~/.claude/projects/-Users-shamim-opt-odoo/
cp -R claude-history/memory ~/.claude/projects/-Users-shamim-opt-odoo/
```

3. Start Claude from that same path and pick the conversation:

```bash
cd /Users/shamim/opt/odoo
claude --resume
```

If the path on this Mac is different (another user name or folder), use its own folder name in
`~/.claude/projects/` (for `/Users/razu/work/odoo`: `-Users-razu-work-odoo`) and start `claude`
from that path.

## 3. Without the conversation

Open Claude in the repository and say: "Read CLAUDE.md and continue." `CLAUDE.md` has the project,
how we work, the Odoo 20 gotchas and where we are.

## 4. Odoo

The demo the customer sees is on Odoo.sh: nothing to install for it. To run Odoo locally on this Mac
you need what `CLAUDE.md` lists under "Environments" (Odoo 20 and Enterprise source, a Python venv
with `requirements.txt`, PostgreSQL, the `conf/standard_group.conf` config); ask Claude to set it up.
