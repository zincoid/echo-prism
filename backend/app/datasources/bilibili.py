"""Bilibili public content & nested-reply adapter with SSRF-safe short-link resolution."""

import asyncio
import hashlib
import re
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urljoin

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from app.datasources import bilibili_wbi as wbi
from app.datasources.url_safety import validate_safe_url
from app.domain.dataset import CanonicalDataset, ContentItem, FeedbackItem, SourceSpec
from app.domain.errors import PermanentError, TransientError, ValidationFailedError

ProgressCb = Callable[[int, int], Awaitable[None]]

_BV_PATTERN = re.compile(r"(BV[0-9A-Za-z]{10})")
_MAIN_HOSTS = {"bilibili.com", "www.bilibili.com", "m.bilibili.com"}
_ALL_ENTRY_HOSTS = {*_MAIN_HOSTS, "b23.tv"}
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class BilibiliPublicAdapter:
    """Fetches public Bilibili work metrics, top-level comments, and nested sub-replies."""

    source_type = "bilibili"

    def __init__(
        self,
        *,
        cookie: str = "",
        max_comments: int = 400,
        request_delay_sec: float = 0.35,
        resolve_dns: bool = True,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._cookie = cookie
        self._max_comments = max_comments
        self._delay = request_delay_sec
        self._resolve_dns = resolve_dns
        self._transport = transport

    def compute_fingerprint(self, spec: SourceSpec) -> str:
        raw = spec.source_uri.strip()
        match = _BV_PATTERN.search(raw)
        canonical = match.group(1) if match else raw
        cap = int(spec.options.get("max_comments", self._max_comments))
        return hashlib.sha256(f"bilibili:{canonical}:{cap}".encode()).hexdigest()

    async def validate(self, spec: SourceSpec) -> None:
        raw = spec.source_uri.strip()
        if not raw:
            raise ValidationFailedError("Bilibili source_uri (BV ID or video URL) is required")
        if _BV_PATTERN.fullmatch(raw):
            return
        validate_safe_url(raw, allowed_hosts=_ALL_ENTRY_HOSTS, resolve_dns=self._resolve_dns)

    async def fetch(
        self, spec: SourceSpec, *, on_progress: ProgressCb | None = None
    ) -> CanonicalDataset:
        await self.validate(spec)
        max_comments = min(int(spec.options.get("max_comments", self._max_comments)), 2000)
        headers = {"User-Agent": _USER_AGENT, "Referer": "https://www.bilibili.com/"}
        cookie = str(spec.options.get("cookie") or self._cookie).strip()
        if cookie:
            headers["Cookie"] = cookie

        async with httpx.AsyncClient(
            headers=headers,
            timeout=15.0,
            follow_redirects=False,
            transport=self._transport,
        ) as client:
            bvid = await self._resolve_bvid(client, spec.source_uri.strip())
            aid, item = await self._fetch_video_item(client, bvid)
            target = (
                min(max_comments, item.comment_count) if item.comment_count > 0 else max_comments
            )
            if on_progress is not None:
                await on_progress(0, target)
            mixin_key = await self._fetch_mixin_key(client)
            feedbacks = await self._fetch_feedbacks(
                client, aid, bvid, mixin_key, max_comments, target=target, on_progress=on_progress
            )

        if not feedbacks:
            raise PermanentError(f"No public comments available for Bilibili work {bvid}")
        return CanonicalDataset(
            name=spec.name or item.headline or bvid,
            source_type=self.source_type,
            source_uri=f"https://www.bilibili.com/video/{bvid}",
            metric_definitions=list(wbi.BILIBILI_METRICS),
            items=[item],
            feedbacks=feedbacks,
        )

    async def _resolve_bvid(self, client: httpx.AsyncClient, raw_uri: str) -> str:
        direct = _BV_PATTERN.search(raw_uri)
        if direct and "b23.tv" not in raw_uri.lower():
            return direct.group(1)

        validate_safe_url(raw_uri, allowed_hosts=_ALL_ENTRY_HOSTS, resolve_dns=self._resolve_dns)
        try:
            resp = await client.get(raw_uri)
        except httpx.HTTPError as exc:
            raise TransientError(f"Short-link resolution network error: {exc}") from exc

        if resp.status_code in {301, 302, 303, 307, 308}:
            target = urljoin(raw_uri, resp.headers.get("Location") or "")
            validate_safe_url(target, allowed_hosts=_MAIN_HOSTS, resolve_dns=self._resolve_dns)
            match = _BV_PATTERN.search(target)
            if match:
                return match.group(1)
        raise ValidationFailedError(f"Could not extract a valid BV identifier from '{raw_uri}'")

    @retry(
        retry=retry_if_exception_type(TransientError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=0.5, min=0.5, max=4.0),
        reraise=True,
    )
    async def _get_json(
        self, client: httpx.AsyncClient, url: str, params: dict[str, Any]
    ) -> dict[str, Any]:
        try:
            resp = await client.get(url, params=params)
        except httpx.HTTPError as exc:
            raise TransientError(f"Bilibili upstream request failed: {exc}") from exc
        if resp.status_code in {412, 429} or resp.status_code >= 500:
            raise TransientError(f"Bilibili upstream throttled ({resp.status_code})")
        if resp.status_code >= 400:
            raise PermanentError(f"Bilibili API rejected request ({resp.status_code})")
        body = resp.json()
        code = int(body.get("code", 0))
        if code in {-412, -509}:
            raise TransientError(f"Bilibili rate-limit code {code}: {body.get('message')}")
        if code != 0:
            raise PermanentError(f"Bilibili API error {code}: {body.get('message')}")
        return dict(body.get("data") or {})

    async def _fetch_video_item(
        self, client: httpx.AsyncClient, bvid: str
    ) -> tuple[int, ContentItem]:
        data = await self._get_json(
            client, "https://api.bilibili.com/x/web-interface/view", {"bvid": bvid}
        )
        aid = int(data.get("aid") or 0)
        if aid <= 0:
            raise PermanentError(f"Missing numeric aid for {bvid}")
        stat = data.get("stat") or {}
        owner = data.get("owner") or {}
        tname = str(data.get("tname") or "").strip()
        item = ContentItem(
            item_key=bvid,
            headline=str(data.get("title") or bvid).strip(),
            body_text=str(data.get("desc") or "").strip(),
            author_name=str(owner.get("name") or ""),
            published_at=wbi.unix_to_utc(data.get("pubdate")),
            tags=[tname] if tname else [],
            view_count=max(0, int(stat.get("view") or 0)),
            like_count=max(0, int(stat.get("like") or 0)),
            share_count=max(0, int(stat.get("share") or 0)),
            comment_count=max(0, int(stat.get("reply") or 0)),
            ext_metrics={
                "favorite_count": max(0, int(stat.get("favorite") or 0)),
                "coin_count": max(0, int(stat.get("coin") or 0)),
                "danmaku_count": max(0, int(stat.get("danmaku") or 0)),
            },
        )
        return aid, item

    async def _fetch_mixin_key(self, client: httpx.AsyncClient) -> str:
        try:
            resp = await client.get("https://api.bilibili.com/x/web-interface/nav")
            wbi_img = ((resp.json().get("data") or {}).get("wbi_img")) or {}
            img_key = wbi.extract_key_stem(str(wbi_img.get("img_url") or ""))
            sub_key = wbi.extract_key_stem(str(wbi_img.get("sub_url") or ""))
            return wbi.derive_mixin_key(img_key, sub_key) if img_key and sub_key else "0" * 32
        except Exception:
            return "0" * 32

    async def _fetch_feedbacks(
        self,
        client: httpx.AsyncClient,
        aid: int,
        bvid: str,
        mixin_key: str,
        max_comments: int,
        *,
        target: int = 0,
        on_progress: ProgressCb | None = None,
    ) -> list[FeedbackItem]:
        collected: list[FeedbackItem] = []
        seen: set[str] = set()
        next_offset = 0
        goal = target or max_comments
        for _ in range(25):
            if len(collected) >= max_comments:
                break
            signed = wbi.sign_wbi_params(
                {"type": 1, "oid": aid, "mode": 3, "next": next_offset, "ps": 20}, mixin_key
            )
            data = await self._get_json(
                client, "https://api.bilibili.com/x/v2/reply/wbi/main", signed
            )
            replies = data.get("replies") or []
            if not replies:
                break
            for raw in replies:
                root = wbi.parse_bilibili_reply(raw, bvid)
                if root and root.feedback_key not in seen:
                    seen.add(root.feedback_key)
                    collected.append(root)
                for sub in raw.get("replies") or []:
                    pkey = root.feedback_key if root else None
                    child = wbi.parse_bilibili_reply(sub, bvid, parent_key=pkey)
                    if child and child.feedback_key not in seen and len(collected) < max_comments:
                        seen.add(child.feedback_key)
                        collected.append(child)
            if on_progress is not None:
                await on_progress(min(len(collected), goal), goal)
            cursor = data.get("cursor") or {}
            if cursor.get("is_end") or cursor.get("next") is None:
                break
            next_offset = int(cursor["next"])
            if self._delay > 0:
                await asyncio.sleep(self._delay)
        return collected[:max_comments]
