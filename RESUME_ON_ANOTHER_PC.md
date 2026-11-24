# Continue the work on another computer

How to pick up this project, and the Claude Code conversation about it, on another computer (Linux or Mac).

## 1. The code

```bash
git clone git@github-work:shamim-inovi/standard-group-demo.git   # or, if already there:
cd standard-group-demo && git checkout 20.0 && git pull
```

`git@github-work:` is the SSH alias of the work GitHub account (in `~/.ssh/config`). On a new computer,
add it first (same key as on the other one), or clone with `git@github.com:` and the right key.

## 2. The Claude conversation (optional)

The full conversation is not in git (it holds emails and demo passwords). It is in Google Drive,
folder **"Claude History - Standard Group Demo"**, in parts of 5 MB at most (the Drive upload
limit from Claude): `claude-history-<date>.tar.xz.part00`, `part01`, `part02`... Take the
latest date. (The older `claude-history.tar.xz` is a single file: unpack it the same way, without
the `cat`.)

1. Download all the parts of that date to `~/Downloads`.
2. Join them, unpack, and put the files where Claude Code looks for them. The folder name comes
   from the path Claude is started in (the repository), `/` replaced by `-`:
   `/opt/odoo/custom-addons/standard-group-demo` gives
   `-opt-odoo-custom-addons-standard-group-demo`,
   `/Users/shamim/opt/odoo/custom-addons/standard-group-demo` gives
   `-Users-shamim-opt-odoo-custom-addons-standard-group-demo`.

```bash
cd ~/Downloads
cat claude-history-<date>.tar.xz.part* > claude-history.tar.xz
tar -xJf claude-history.tar.xz          # gives the folder claude-history/
FOLDER=~/.claude/projects/-opt-odoo-custom-addons-standard-group-demo   # from the repository path
mkdir -p "$FOLDER"
cp claude-history/*.jsonl "$FOLDER"/
cp -R claude-history/memory "$FOLDER"/
```

3. Start Claude from the repository (the same path the folder name comes from) and pick the
   conversation:

```bash
cd /opt/odoo/custom-addons/standard-group-demo
git checkout 20.0 && git pull
claude --resume
```

To save the conversation again at the end of the day, ask Claude: "upload the Claude history to
Drive". It packs the `.jsonl` files and `memory/` of that folder (`tar` + `xz -9e`), splits them
(`split -b 5M -d`) and uploads the parts to the same Drive folder.

## 3. Without the conversation

Open Claude in the repository and say: "Read CLAUDE.md and continue." `CLAUDE.md` has the project,
how we work, the Odoo 20 gotchas and where we are.

## 4. Odoo

The demo the customer sees is on Odoo.sh: nothing to install for it. To run Odoo locally on this computer
you need what `CLAUDE.md` lists under "Environments" (Odoo 20 and Enterprise source, a Python venv
with `requirements.txt`, PostgreSQL, the `conf/standard_group.conf` config); ask Claude to set it up.
