"""Unit tests for GenericCsvPackageAdapter (GB18030 encoding, ZIP bundles, ext_metrics)."""

import io
import zipfile
from pathlib import Path

from app.datasources.csv_package import GenericCsvPackageAdapter
from app.domain.dataset import SourceSpec

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "examples"


async def test_csv_adapter_parses_gb18030_chinese_columns() -> None:
    csv_text = (
        "作品id,评论id,昵称,评论内容,点赞数\n"
        "WB-9,C-1,小王,微博动态配图加载太慢了,1.5万\n"
        "WB-9,C-2,小李,同意楼上,23\n"
    )
    gb_bytes = csv_text.encode("gb18030")

    adapter = GenericCsvPackageAdapter()
    spec = SourceSpec(source_type="csv_package", filename="weibo_comments.csv", raw_bytes=gb_bytes)
    dataset = await adapter.fetch(spec)

    assert len(dataset.items) == 1
    assert dataset.items[0].item_key == "WB-9"
    assert len(dataset.feedbacks) == 2
    assert dataset.feedbacks[0].like_count == 15000
    assert "配图加载太慢" in dataset.feedbacks[0].raw_text


async def test_csv_adapter_parses_dual_csv_zip_and_infers_ext_metrics() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(EXAMPLES_DIR / "product_launch_items.csv", arcname="items.csv")
        zf.write(EXAMPLES_DIR / "product_launch_feedbacks.csv", arcname="feedbacks.csv")

    adapter = GenericCsvPackageAdapter()
    spec = SourceSpec(
        source_type="csv_package",
        name="新品发布评论包",
        filename="bundle.zip",
        raw_bytes=buf.getvalue(),
    )
    dataset = await adapter.fetch(spec)

    assert len(dataset.items) == 2
    metric_keys = {m.key for m in dataset.metric_definitions}
    assert {"favorite_count", "store_clicks"} <= metric_keys
    assert dataset.items[0].ext_metrics["favorite_count"] == 14900
    assert len(dataset.feedbacks) == 13
    replies = [f for f in dataset.feedbacks if f.parent_key == "FB-1001"]
    assert len(replies) == 2
