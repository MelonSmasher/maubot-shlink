# maubot-shlink

A [Maubot](https://github.com/maubot/maubot) plugin that creates short
URLs through a self-hosted [Shlink](https://shlink.io/) instance.

## Commands

- `!short <url>` (alias: `!shorten`) — create a short URL with a random
  slug.
- `!short <url> <slug>` — create a short URL with a specific slug.
  Slugs are letters, digits, `-`, `_` (max 128 chars). Shlink rejects
  the request if the slug is already taken.
- `!shortinfo <slug>` (alias: `!shortstats`) — show target, creation
  date, total visits (with bot/human breakdown when Shlink supports it),
  and tags. Accepts either a bare slug (`abc`) or a full short URL
  (`https://l.foo.bar/abc`).
- `!unshort <slug>` (alias: `!shortrm`) — delete a short URL. Same
  slug-or-URL acceptance as `!shortinfo`. Returns `404` if the slug
  doesn't exist; Shlink may return `422` if the short URL has more
  visits than the deletion threshold (configurable in Shlink itself).

The bot replies with the shortened URL and the original target so the
target stays visible in the room.

## Build

No external Python dependencies. Set up a venv with `mbc` and build:

```bash
python3 -m venv venv
source venv/bin/activate
pip install maubot
mbc build
```

Produces `com.melonsmasher.shlink-v0.1.0.mbp` in the project root.

## Shlink setup

You need a running Shlink instance and an API key.

1. Generate an API key in the Shlink admin UI (Settings → API Keys) or
   from the Shlink CLI: `shlink api-key:generate`.
2. Note the base URL of your Shlink instance — e.g.
   `https://l.example.com`. The plugin POSTs to
   `{shlink_url}/rest/v3/short-urls`.

## Install

In the Maubot UI:

1. **Plugins** tab → upload the `.mbp`. `com.melonsmasher.shlink` appears.
2. **Instances** tab → New →
   - **ID**: `shlink`
   - **Type**: `com.melonsmasher.shlink`
   - **Primary user**: your bot account
   - **Enabled**: yes
3. Edit the instance config: fill in `shlink_url` and `api_key`. Lock
   down `allowed_users` to whoever should be able to mint short URLs —
   they're permanent and consume the slug namespace on your domain.

## Config

| Key               | Default          | Description                                                                            |
| ----------------- | ---------------- | -------------------------------------------------------------------------------------- |
| `shlink_url`      | `""`             | Base URL of your Shlink instance, no trailing slash                                    |
| `api_key`         | `""`             | Shlink API key                                                                         |
| `default_domain`  | `""`             | Pin all short URLs to this Shlink-managed domain (only useful in multi-domain setups)  |
| `default_tags`    | `[matrix-bot]`   | Tags applied to every short URL the bot creates                                        |
| `find_if_exists`  | `true`           | Return existing short URL for a repeat long URL instead of creating a duplicate        |
| `allowed_users`   | `[]`             | Allowlist of Matrix user IDs; empty = unrestricted                                     |

## License

MIT — see [LICENSE](LICENSE).
