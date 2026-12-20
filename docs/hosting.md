# Hosting Antibody for other people

On your own PC you need none of this. Antibody then uses your `gh` sign-in and only answers to
this PC. Setting `GITHUB_CLIENT_ID` turns on the hosted mode:

- Visitors sign in with GitHub and only see their own workspaces.
- Their projects run in Docker containers with no internet, no write access to the server and
  limits on memory, processor and time. Only ready-made packages (wheels) from PyPI
  and packages from the npm registry are installed, and npm install scripts never run.
- Each account can have 10 workspaces and 20 checks a day. Two checks run at the same time.
- Writing your own line in "Plant a bug" is off, because that code would run on the server itself.

## What you need

A small Linux server (4 GB of memory or more) with Docker, git, Python 3.12 and uv, and a domain
name that points to it. Antibody needs to start containers, so run it directly on the server and
not inside a container. Serverless hosts such as Vercel can't run it.

## 1. Create the GitHub app

On GitHub open Settings, Developer settings, OAuth Apps, New OAuth App.

- Homepage URL: `https://antibody.example.com`
- Authorization callback URL: `https://antibody.example.com/auth/callback`

GitHub's `repo` permission covers every repo the visitor can open, because OAuth apps have no
smaller one that includes private code. The sign-in page tells visitors this.

## 2. Settings

Put these in `.env` on the server and keep that file readable by the service user only:

```
FIREWORKS_API_KEY=...
GITHUB_CLIENT_ID=...
GITHUB_CLIENT_SECRET=...
ANTIBODY_PUBLIC_URL=https://antibody.example.com
ANTIBODY_ALLOWED_USERS=first-user,second-user
```

Leave `ANTIBODY_ALLOWED_USERS` empty to let anyone with a GitHub account in. Every check then uses
your AI key, so each account gets 20 checks a day; set a spending limit at Fireworks too. Leave
`ANTIBODY_PR_REPO` empty unless visitors may add commits to that repo by pressing Break My App.

## 3. Start it

```
docker pull python:3.12-slim
docker pull node:22-slim
uv venv -p 3.12 && uv pip install -e .
```

`/etc/systemd/system/antibody.service`:

```
[Unit]
After=network-online.target docker.service
Requires=docker.service

[Service]
User=antibody
WorkingDirectory=/srv/antibody
ExecStart=/srv/antibody/.venv/bin/python -m antibody up
Restart=on-failure
UMask=0022

[Install]
WantedBy=multi-user.target
```

The `antibody` user must be in the `docker` group. That group can control the whole server, so
don't use this server for anything else.

## 4. HTTPS

Antibody only listens on `127.0.0.1:8000`. Put [Caddy](https://caddyserver.com) in front, which
also gets the certificate. The whole `/etc/caddy/Caddyfile`:

```
antibody.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

## Good to know

- Sign-ins are kept in memory, so a restart signs everyone out. Run one copy of Antibody only.
- The code of added projects stays in `runs/workspaces/` until its workspace is removed.
- Containers share the server's Linux kernel. They are a strong wall but not a perfect one, so
  keep the server and Docker up to date, and use the guest list if you can.
