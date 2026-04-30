import re
from typing import Optional, Type
from urllib.parse import urlparse

import aiohttp
from mautrix.util.config import BaseProxyConfig, ConfigUpdateHelper
from maubot import Plugin, MessageEvent
from maubot.handlers import command


# Shlink slugs are alphanumeric + hyphen + underscore. Length cap is
# generous; Shlink will reject overly-long ones server-side anyway.
SLUG_RE = re.compile(r"^[a-zA-Z0-9_-]{1,128}$")


def _extract_slug(arg: str) -> str:
    """Accept a bare slug or a full short-URL form. For a URL like
    `https://l.sage.edu/abc`, returns `abc`. Trailing slashes are
    tolerated. Returns an empty string if nothing usable is found."""
    arg = (arg or "").strip()
    if arg.startswith(("http://", "https://")):
        path = urlparse(arg).path.strip("/")
        return path.split("/")[-1] if path else ""
    return arg


class Config(BaseProxyConfig):
    def do_update(self, helper: ConfigUpdateHelper) -> None:
        helper.copy("shlink_url")
        helper.copy("api_key")
        helper.copy("default_domain")
        helper.copy("default_tags")
        helper.copy("find_if_exists")
        helper.copy("allowed_users")


class ShlinkPlugin(Plugin):
    async def start(self) -> None:
        await super().start()
        self.config.load_and_update()

    @classmethod
    def get_config_class(cls) -> Type[BaseProxyConfig]:
        return Config

    def _allowed(self, sender: str) -> bool:
        allowed = self.config["allowed_users"] or []
        return not allowed or sender in allowed

    def _api(self) -> Optional[tuple[str, str]]:
        """Return (base_url, api_key) or None if unconfigured."""
        api_key = self.config["api_key"]
        shlink_url = (self.config["shlink_url"] or "").rstrip("/")
        if not api_key or not shlink_url:
            return None
        return shlink_url, api_key

    @command.new(
        "short",
        aliases=("shorten",),
        help="Shorten a URL via Shlink. !short <url> [slug]",
    )
    @command.argument("url", required=True)
    @command.argument("slug", required=False)
    async def short(self, evt: MessageEvent, url: str, slug: str = "") -> None:
        if not self._allowed(evt.sender):
            return

        if not (url.startswith("http://") or url.startswith("https://")):
            await evt.reply("URL must start with `http://` or `https://`.")
            return

        if slug and not SLUG_RE.match(slug):
            await evt.reply(
                f"Invalid slug `{slug}`. Use letters, digits, `-`, `_` (max 128 chars)."
            )
            return

        api = self._api()
        if not api:
            await evt.reply(
                "Shlink isn't configured yet -- set `shlink_url` and `api_key` "
                "in the instance config."
            )
            return
        shlink_url, api_key = api

        await evt.mark_read()

        body: dict = {"longUrl": url}
        if slug:
            body["customSlug"] = slug
        if self.config["default_domain"]:
            body["domain"] = self.config["default_domain"]
        if self.config["default_tags"]:
            body["tags"] = self.config["default_tags"]
        # findIfExists makes Shlink return the existing short URL for a
        # repeat long URL instead of creating a second one. Avoids slug
        # sprawl when the same source gets shared multiple times.
        if self.config["find_if_exists"]:
            body["findIfExists"] = True

        try:
            async with self.http.post(
                f"{shlink_url}/rest/v3/short-urls",
                json=body,
                headers={"X-Api-Key": api_key},
            ) as resp:
                # Shlink returns JSON for both successes (201) and errors (4xx);
                # bypass content_type sniffing in case the server omits it.
                data = await resp.json(content_type=None)
                if resp.status >= 400:
                    detail = data.get("detail") or data.get("title") or str(data)
                    await evt.reply(f"Shlink returned {resp.status}: `{detail}`")
                    return
        except aiohttp.ClientError as e:
            await evt.reply(f"Shlink request failed: `{e}`")
            return
        except Exception as e:
            self.log.exception("Shlink short URL creation failed")
            await evt.reply(f"Failed to create short URL: `{e}`")
            return

        short_url = data.get("shortUrl", "")
        long_url = data.get("longUrl", url)
        if not short_url:
            await evt.reply(f"Shlink response missing shortUrl: `{data}`")
            return

        await evt.reply(
            f"**Shortened**: {short_url}\n"
            f"Target: {long_url}"
        )

    @command.new(
        "shortinfo",
        aliases=("shortstats",),
        help="Show info + visit count for a short URL. !shortinfo <slug-or-url>",
    )
    @command.argument("target", required=True)
    async def shortinfo(self, evt: MessageEvent, target: str) -> None:
        if not self._allowed(evt.sender):
            return

        slug = _extract_slug(target)
        if not slug or not SLUG_RE.match(slug):
            await evt.reply(f"Invalid slug `{slug or target}`.")
            return

        api = self._api()
        if not api:
            await evt.reply(
                "Shlink isn't configured yet -- set `shlink_url` and `api_key` "
                "in the instance config."
            )
            return
        shlink_url, api_key = api

        await evt.mark_read()
        try:
            async with self.http.get(
                f"{shlink_url}/rest/v3/short-urls/{slug}",
                headers={"X-Api-Key": api_key},
            ) as resp:
                data = await resp.json(content_type=None)
                if resp.status == 404:
                    await evt.reply(f"No short URL with slug `{slug}`.")
                    return
                if resp.status >= 400:
                    detail = data.get("detail") or data.get("title") or str(data)
                    await evt.reply(f"Shlink returned {resp.status}: `{detail}`")
                    return
        except aiohttp.ClientError as e:
            await evt.reply(f"Shlink request failed: `{e}`")
            return

        # visitsSummary is the v3 shape; fall back to legacy `visitsCount`
        # if the Shlink instance is older.
        summary = data.get("visitsSummary") or {}
        total = summary.get("total", data.get("visitsCount", 0))
        non_bots = summary.get("nonBots")
        bots = summary.get("bots")
        if non_bots is not None and bots is not None:
            visits = f"{total} ({non_bots} humans, {bots} bots)"
        else:
            visits = str(total)

        # ISO-8601 with offset; trim to date+time-no-seconds for the room.
        created = (data.get("dateCreated") or "")[:16].replace("T", " ")
        tags = ", ".join(data.get("tags") or []) or "—"
        body = (
            f"short    {data.get('shortUrl', '')}\n"
            f"target   {data.get('longUrl', '')}\n"
            f"created  {created}\n"
            f"visits   {visits}\n"
            f"tags     {tags}"
        )
        await evt.reply(f"**Short URL `{slug}`**\n```\n{body}\n```")

    @command.new(
        "unshort",
        aliases=("shortrm",),
        help="Delete a short URL. !unshort <slug-or-url>",
    )
    @command.argument("target", required=True)
    async def unshort(self, evt: MessageEvent, target: str) -> None:
        if not self._allowed(evt.sender):
            return

        slug = _extract_slug(target)
        if not slug or not SLUG_RE.match(slug):
            await evt.reply(f"Invalid slug `{slug or target}`.")
            return

        api = self._api()
        if not api:
            await evt.reply(
                "Shlink isn't configured yet -- set `shlink_url` and `api_key` "
                "in the instance config."
            )
            return
        shlink_url, api_key = api

        await evt.mark_read()
        try:
            async with self.http.delete(
                f"{shlink_url}/rest/v3/short-urls/{slug}",
                headers={"X-Api-Key": api_key},
            ) as resp:
                if resp.status == 204:
                    await evt.reply(f"Deleted short URL `{slug}`.")
                    return
                if resp.status == 404:
                    await evt.reply(f"No short URL with slug `{slug}`.")
                    return
                # Anything else: surface Shlink's error detail.
                try:
                    data = await resp.json(content_type=None)
                    detail = data.get("detail") or data.get("title") or str(data)
                except Exception:
                    detail = await resp.text()
                # Shlink returns 422 with INVALID_SHORTCODE_DELETION when the
                # short URL has more visits than the configured threshold.
                # Surfacing the message verbatim so the user knows to delete
                # via the admin UI (which can override the threshold).
                await evt.reply(f"Shlink returned {resp.status}: `{detail}`")
        except aiohttp.ClientError as e:
            await evt.reply(f"Shlink request failed: `{e}`")
