# standard-group-demo

Odoo 20 (Enterprise) demo database for the **Standard Group** business case.

Installing `standard_group_demo` loads everything as regular data (not demo data), so it also
loads on an Odoo.sh production build.

## What it sets up

| Business case | In the database |
| --- | --- |
| _to be filled in_ | |

## Run locally

```sh
cd ~/opt/odoo
venv/odoo-20/bin/python server/odoo-20/odoo-bin -c conf/standard_group.conf -i standard_group_demo
```

Then open <http://localhost:8073> (database `standard_group-20`, login `admin` / `admin`).
