"""Unit tests for BilibiliPublicAdapter including short-link redirect SSRF defense."""

import httpx
import pytest

from app.datasources.bilibili import BilibiliPublicAdapter
from app.domain.dataset import SourceSpec
from app.domain.errors import ValidationFailedError


def _mock_bilibili_handler(request: httpx.Request) -> httpx.Response:
    host = request.url.host
    path = request.url.path
    if host == "b23.tv" and path == "/good":
        return httpx.Response(
            302, headers={"Location": "https://www.bilibili.com/video/BV1xx411c7mD"}
        )
    if host == "b23.tv" and path == "/ssrf":
        return httpx.Response(302, headers={"Location": "http://127.0.0.1:9000/internal"})
    if path == "/x/web-interface/view":
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "aid": 9988,
                    "bvid": "BV1xx411c7mD",
                    "title": "深度测评：新架构性能实测",
                    "desc": "全流程吞吐与延迟对比",
                    "pubdate": 1730000000,
                    "tname": "科技",
                    "owner": {"name": "极客频道"},
                    "stat": {
                        "view": 150000,
                        "like": 12000,
                        "share": 800,
                        "reply": 3,
                        "favorite": 4200,
                        "coin": 3100,
                        "danmaku": 650,
                    },
                },
            },
        )
    if path == "/x/web-interface/nav":
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "wbi_img": {
                        "img_url": "https://i0.hdslb.com/bfs/wbi/7cd084941338484aae1ad9425b84077c.png",
                        "sub_url": "https://i0.hdslb.com/bfs/wbi/4932caff0ff746eab6f01bf08b70ac45.png",
                    }
                },
            },
        )
    if path == "/x/v2/reply/wbi/main":
        return httpx.Response(
            200,
            json={
                "code": 0,
                "data": {
                    "cursor": {"is_end": True, "next": 0},
                    "replies": [
                        {
                            "rpid_str": "5001",
                            "like": 88,
                            "rcount": 1,
                            "ctime": 1730000500,
                            "member": {"uname": "技术控"},
                            "content": {"message": "实测数据非常扎实，功耗曲线很直观！"},
                            "replies": [
                                {
                                    "rpid_str": "5002",
                                    "like": 12,
                                    "rcount": 0,
                                    "ctime": 1730000600,
                                    "member": {"uname": "观众B"},
                                    "content": {"message": "附议，希望再测一下待机发热。"},
                                }
                            ],
                        }
                    ],
                },
            },
        )
    return httpx.Response(404, json={"code": -404, "message": "not found"})


async def test_bilibili_shortlink_fetches_canonical_dataset() -> None:
    adapter = BilibiliPublicAdapter(
        request_delay_sec=0.0,
        resolve_dns=False,
        transport=httpx.MockTransport(_mock_bilibili_handler),
    )
    spec = SourceSpec(source_type="bilibili", source_uri="https://b23.tv/good")
    dataset = await adapter.fetch(spec)

    assert len(dataset.items) == 1
    item = dataset.items[0]
    assert dataset.name == "深度测评：新架构性能实测"
    assert item.item_key == "BV1xx411c7mD"
    assert item.view_count == 150000
    assert item.ext_metrics["coin_count"] == 3100
    assert {m.key for m in dataset.metric_definitions} == {
        "favorite_count",
        "coin_count",
        "danmaku_count",
    }
    assert len(dataset.feedbacks) == 2
    assert dataset.feedbacks[1].parent_key == "5001"


async def test_bilibili_shortlink_blocks_redirect_to_private_ip() -> None:
    adapter = BilibiliPublicAdapter(
        request_delay_sec=0.0,
        resolve_dns=False,
        transport=httpx.MockTransport(_mock_bilibili_handler),
    )
    spec = SourceSpec(source_type="bilibili", source_uri="https://b23.tv/ssrf")
    with pytest.raises(ValidationFailedError):
        await adapter.fetch(spec)
