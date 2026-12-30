# OalgoCraft access server

The launcher only opens for **OalgoCraft accounts on the whitelist**. This server holds those accounts and the whitelist,
and has a small admin panel to manage them. It is one Python file (`oalgo_access.py`, standard library only) that uses
about 15-20 MB of RAM.

It listens on **port 6767** (HTTPS) for both:

| Path | Used by |
| --- | --- |
| `/api/register`, `/api/login`, `/api/me`, `/api/mods`, `/api/logout` | the launcher |
| `/admin` | you, in a browser |

The launcher connects to **`https://access.setupr.xyz:6767`**.

## 1. DNS (Cloudflare)

`setupr.xyz` goes through Cloudflare's proxy (orange cloud), which does not forward port 6767. Add a separate record:

| Type | Name | Content | Proxy status |
| --- | --- | --- | --- |
| A | `access` | `16.192.193.242` | **DNS only** (grey cloud) |

Open TCP port 6767 in the firewall (on AWS: the instance's security group).

Check: `nslookup access.setupr.xyz` must answer `16.192.193.242`. An answer like `188.114.x.x` means the record is
still proxied (orange cloud).

## 2. Certificate (Let's Encrypt, free)

The DNS challenge through Cloudflare needs no open port 80, so renewals never fail because of the firewall. If a
renewal ever failed, every launcher would lock (it accepts only a valid certificate), so this matters.

1. In Cloudflare: **My Profile → API Tokens → Create Token → "Edit zone DNS"**, zone `setupr.xyz`. Copy the token.
2. On the server:

```sh
sudo apt install certbot python3-certbot-dns-cloudflare     # or: pip install certbot certbot-dns-cloudflare
echo "dns_cloudflare_api_token = PASTE_THE_TOKEN" | sudo tee /root/cloudflare.ini >/dev/null
sudo chmod 600 /root/cloudflare.ini
sudo certbot certonly --dns-cloudflare --dns-cloudflare-credentials /root/cloudflare.ini -d access.setupr.xyz
```

3. Let every renewal copy the certificate to the access server (it picks up the new one by itself within a minute,
no restart):

```sh
sudo tee /etc/letsencrypt/renewal-hooks/deploy/oalgocraft-access.sh >/dev/null <<'HOOK'
#!/bin/sh
install -o oalgo -g oalgo -m 600 /etc/letsencrypt/live/access.setupr.xyz/fullchain.pem /opt/oalgocraft-access/data/cert.pem
install -o oalgo -g oalgo -m 600 /etc/letsencrypt/live/access.setupr.xyz/privkey.pem   /opt/oalgocraft-access/data/key.pem
HOOK
sudo chmod +x /etc/letsencrypt/renewal-hooks/deploy/oalgocraft-access.sh
```

The hook needs the `oalgo` user from step 3; the service steps below run it once.

## 3. Run it

Needs Python 3.9+. Without a certificate in `data/` it makes a self-signed one with `openssl` so it can start; the
launcher refuses that one until you copy in the Let's Encrypt certificate (step 2).

```sh
python3 oalgo_access.py
```

At the first start it prints, and saves in `data/first-login.txt`:

* a **one-time admin login** (`admin` and a random password). Sign in at `https://access.setupr.xyz:6767/admin` straight
  away: the panel asks you to choose your own admin username and password before anything else, and the one-time
  login stops working;
* the certificate's SHA-256 (only used for the self-signed option below).

Forgot your admin login? Stop the server and start it once with `--reset-admin`. It prints a new one-time login.

### As a service (Linux, systemd)

Copy this folder to `/opt/oalgocraft-access`, then:

```sh
sudo useradd --system --home /opt/oalgocraft-access oalgo
sudo mkdir -p /opt/oalgocraft-access/data
sudo chown -R oalgo: /opt/oalgocraft-access
sudo /etc/letsencrypt/renewal-hooks/deploy/oalgocraft-access.sh   # puts the certificate in data/
sudo cp oalgocraft-access.service /etc/systemd/system/
sudo systemctl enable --now oalgocraft-access
sudo journalctl -u oalgocraft-access     # shows the one-time admin login
```

The unit caps the process at 64 MB of memory.

On Windows, run `start-access-server.bat`. Windows has no `openssl` or certbot by default: get a certificate for
`access.setupr.xyz` with [win-acme](https://www.win-acme.com/) (PEM output) and start with
`--cert fullchain.pem --key key.pem`.

## The admin panel

* **Play button**: a switch at the top of the page. Off, every launcher grays out **Play** and shows your message
  across the top (*PLAY IS NOT AVAILABLE*); flip it back on and Play lights up again. Launchers ask every minute while
  it is off, and always just before starting the game. **Repair files** and downloads keep working. The message
  (up to 300 characters) is saved with the switch; an empty one falls back to a standard notice. The launcher learns
  about it in every `/api/login`, `/api/register` and `/api/me` answer: `"play": {"enabled": false, "message": "…"}`.
* **Add a player**: type their launcher username. You can add a name before the player registers it.
* **On the whitelist**: shows who you added and whether they have registered. **Remove** locks them out the next
  time their launcher checks, which happens at start, before **Play** and before **Repair files**.
* **Launcher accounts**: everyone who registered, with **Grant** / **Revoke** and **Delete**.
* **Make dev** / **Remove dev** (in the same table): marks an account as a developer. Every `/api/login`,
  `/api/register` and `/api/me` answer says so: `"developer": true`. It gives no access by itself: the whitelist still
  decides `"access"` and the mod downloads. The role belongs to the account, so **Delete** removes it too.
  Developers get a **Main / Development** menu in the launcher. Development takes the mods from the R2 bucket
  `development` (`/api/mods?channel=development`; the server refuses it to everyone else).

Anyone can register any free name. If someone registers your friend's name first, **Delete** that account; your friend
can then register it.

### Upload files (mod files in Cloudflare R2)

The **Upload files** tab puts `.jar` files in the R2 bucket `mod` and lists everything in it, with size, upload time
and **Delete** (which asks first).

* **First time:** in Cloudflare open R2 → **Manage API tokens** → **Create API token**, permission **Object Read &
  Write**, limited to the `mod` bucket. Paste the **Access Key ID** and **Secret Access Key** under
  **Storage settings** and press **Save and test**. They are kept in `data/r2.json` (only the service can read it) and
  never shown again. They can also come from the `OALGO_R2_ACCESS_KEY` / `OALGO_R2_SECRET_KEY` environment variables.
* Only `.jar` files are accepted, checked on the server by name and by content (a jar is a ZIP). Up to 50 files and
  512 MB per upload. Names are kept, with spaces and odd characters turned into `_`. A file with the same name
  replaces the old one, and the panel says so.
* Uploads are written to `data/uploads/` as they arrive (never held in memory), sent to R2, then deleted.
* The panel manages only the `mod` bucket. Fill `development` in Cloudflare. The R2 keys must have access to both
  buckets, and `development` must hold **every** mod, not only the changed ones: the launcher removes pack mods that
  are not in the bucket it uses. While it is empty, the launcher refuses to switch.
* Keep the bucket **private** (no r2.dev URL or public custom domain), or anyone could download the pack without
  being on the whitelist.

## Certificate

The launcher accepts only a certificate Windows trusts for `access.setupr.xyz`, so nobody can pretend to be the server
and collect passwords. Nothing is sent before that check passes.

**Without the domain** (self-signed certificate): paste the SHA-256 the server prints at start into
`PinnedCertificateSha256` in `launcher/Services/AccessService.cs`, set `DefaultServer` to the address, and rebuild.
The launcher then accepts exactly that certificate. Keep `data/key.pem`: a new self-signed certificate means a new
launcher build. Browsers warn about a self-signed admin panel; continue to the site.

Keep `data/`: it holds the accounts, the whitelist and the certificate.

## Security

* Passwords: PBKDF2-HMAC-SHA256, 600,000 rounds, a random salt each. Launcher tokens are stored only as SHA-256 hashes
  and expire after 60 days.
* Wrong passwords are rate-limited per address and per account (10 per 15 minutes); admin login allows 5 per 15
  minutes. Registration allows 5 accounts an hour per address.
* Admin panel: HttpOnly, Secure, SameSite=Strict cookie; CSRF token and Origin check on every form; one 3-line
  external script (`/admin.js`) for the Play toggle autosave; strict Content-Security-Policy; every name is HTML-escaped.
  Sessions end after 2 hours idle.
* At most 16 connections at once, 4 per address, 10 s timeout, 8 KB request bodies (except signed-in admin
  uploads, which go straight to disk). R2 keys are checked to be R2 addresses, so the panel cannot be pointed at
  another server.

## What it does not cover

* **The Minecraft server itself.** This list decides who can use the launcher. Keep the Minecraft server's own
  whitelist (`/whitelist add`) or online mode on, or anyone with a copy of the pack can still join.
* **Files already on a player's computer.** The launcher locks Play, Repair files and Game folder, but the launcher
  is a normal program that a determined person could modify. Mod files are only truly protected if the pack is not
  handed out any other way (for example the private Git repository).
