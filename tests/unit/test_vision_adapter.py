"""视觉 Adapter UT（M2 新增，docs/10 §9.2 UT-VIS-10~14）。

断言：/parse 请求体（pdf_path/lang/backend）、/parse_upload 切换（multipart）、
MinerU 异常映射（非 2xx/超时 → VisionUnavailableError）、Ollama 图片 base64、
title_block 尽力解析、健康检查三态。用 httpx.MockTransport mock HTTP（不真连）。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from vv.adapters.vision_adapter import VisionAdapter
from vv.config import MinerUConfig, OllamaConfig, VisionConfig
from vv.exceptions import VisionUnavailableError
from vv.models.vision import Answer, HealthStatus, TextSpan


def _make_adapter(
    monkeypatch: pytest.MonkeyPatch,
    *,
    handler: Any,
    config: VisionConfig | None = None,
) -> VisionAdapter:
    """构造带 MockTransport 的 VisionAdapter（所有 httpx 请求走 handler）。"""
    cfg = config if config is not None else VisionConfig()
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport)

    def fake_post(url: str | httpx.URL, **kwargs: Any) -> httpx.Response:
        return client.post(str(url), **kwargs)

    def fake_get(url: str | httpx.URL, **kwargs: Any) -> httpx.Response:
        return client.get(str(url), **kwargs)

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    adapter = VisionAdapter(cfg)
    return adapter


def _png_file(tmp_path: Path, size: int = 100) -> Path:
    """生成假 PNG 文件（内容任意字节，够 base64 用）。"""
    p = tmp_path / "render.png"
    p.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * size)
    return p


def _pdf_file(tmp_path: Path) -> Path:
    p = tmp_path / "render.pdf"
    p.write_bytes(b"%PDF-1.4\n% fake pdf\n")
    return p


# ---------- MinerU ----------


def _mineru_ok_handler(request: httpx.Request) -> httpx.Response:
    """/parse 正常：返回实测结构（status/files/markdown）。"""
    if request.url.path == "/health":
        return httpx.Response(200, json={"status": "ok"})
    body = json.loads(request.content.decode("utf-8"))
    assert body.get("pdf_path", "").endswith("render.pdf"), f"pdf_path 应为服务端路径：{body}"
    assert body.get("lang") == "ch"
    assert body.get("backend") == "pipeline"
    return httpx.Response(
        200,
        json={
            "status": "ok",
            "output_dir": "D:\\MinerU\\service_out\\render.pdf\\auto",
            "md_path": "D:\\MinerU\\service_out\\render.pdf\\auto\\render.pdf.md",
            "files": [],
            "markdown": "压力机 总装图\\n技术要求：\\n1. 未注圆角 R2",
        },
    )


def test_call_mineru_parse_body(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """UT-VIS-10 /parse 请求体：POST body 含 pdf_path/lang/backend。"""
    adapter = _make_adapter(monkeypatch, handler=_mineru_ok_handler)
    result = adapter._call_mineru(_pdf_file(tmp_path))
    assert result.ok is True
    assert "压力机 总装图" in result.md_content
    assert result.page_count == 1


def _content_list_handler(request: httpx.Request) -> httpx.Response:
    """/parse 返回含 content_list.json 文件（结构化 text 块）。"""
    return httpx.Response(
        200,
        json={
            "status": "ok",
            "files": [
                "D:\\MinerU\\service_out\\x.pdf\\auto\\x.pdf_content_list.json",
            ],
            "markdown": "",
        },
    )


def test_extract_annotations_text_spans(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """extract_annotations：content_list text 块 → TextSpan（source=vision_ocr，bbox 转换）。"""
    cl_path = tmp_path / "x.pdf_content_list.json"
    cl_path.write_text(
        json.dumps(
            [
                {"type": "text", "text": "技术要求", "bbox": [10, 20, 50, 25], "page_idx": 0},
                {"type": "text", "text": "1. 未注圆角 R2", "bbox": [10, 30, 60, 35], "page_idx": 0},
                {"type": "table", "text": "表", "bbox": [0, 0, 1, 1], "page_idx": 0},
            ]
        ),
        encoding="utf-8",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        files = [str(cl_path)]
        return httpx.Response(200, json={"status": "ok", "files": files, "markdown": ""})

    adapter = _make_adapter(monkeypatch, handler=handler)
    spans = adapter.extract_annotations(_pdf_file(tmp_path))
    assert len(spans) == 2  # table 块不计
    assert spans[0].text == "技术要求"
    assert spans[0].source == "vision_ocr"
    assert spans[0].page == 1
    assert spans[0].bbox is not None
    assert spans[0].bbox.x == 10
    assert spans[0].bbox.w == 40
    assert spans[0].confidence is None


def test_extract_annotations_markdown_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """content_list 无文本块 → markdown 行兜底（annotations 不空）。"""
    adapter = _make_adapter(monkeypatch, handler=_mineru_ok_handler)
    spans = adapter.extract_annotations(_pdf_file(tmp_path))
    assert spans, "markdown 兜底应产出 TextSpan"
    assert any("压力机 总装图" in s.text for s in spans)
    assert all(s.source == "vision_ocr" for s in spans)


def test_call_mineru_use_upload(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """UT-VIS-11 use_upload=true → 走 /parse_upload multipart（files 字段）。"""
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["content_type"] = request.headers.get("content-type", "")
        return httpx.Response(200, json={"status": "ok", "files": [], "markdown": ""})

    cfg = VisionConfig(mineru=MinerUConfig(use_upload=True))
    adapter = _make_adapter(monkeypatch, handler=handler, config=cfg)
    adapter._call_mineru(_pdf_file(tmp_path))
    assert seen["path"] == "/parse_upload"
    assert "multipart/form-data" in seen["content_type"]


def test_call_mineru_http_500(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """UT-VIS-12 MinerU 非 2xx → VisionUnavailableError（message 含端点）。"""
    adapter = _make_adapter(
        monkeypatch, handler=lambda req: httpx.Response(500, text="boom")
    )
    with pytest.raises(VisionUnavailableError) as excinfo:
        adapter._call_mineru(_pdf_file(tmp_path))
    assert "8000" in str(excinfo.value) or "/parse" in str(excinfo.value)


def test_call_mineru_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """MinerU 超时（httpx.TimeoutException）→ VisionUnavailableError。"""
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("connection timed out", request=request)

    adapter = _make_adapter(monkeypatch, handler=handler)
    with pytest.raises(VisionUnavailableError) as excinfo:
        adapter._call_mineru(_pdf_file(tmp_path))
    assert "MinerU" in str(excinfo.value)


# ---------- Ollama ----------


def _ollama_ok_handler(request: httpx.Request) -> httpx.Response:
    """/api/generate 正常：校验 body 含 model/images/stream=false。"""
    if request.url.path == "/api/tags":
        return httpx.Response(
            200,
            json={"models": [{"name": "qwen3-vl:30b"}, {"name": "other"}]},
        )
    body = json.loads(request.content.decode("utf-8"))
    assert body["model"] == "qwen3-vl:30b"
    assert body["stream"] is False
    assert body["images"], "images 应为非空 base64 列表"
    assert isinstance(body["images"][0], str)
    return httpx.Response(
        200,
        json={
            "response": "这是一张装配图。标题栏：{\"图号\": \"FL-001\", \"图名\": \"压力机\", "
            "\"材料\": \"Q235\"}",
            "total_duration": 1500000000,
        },
    )


def test_understand_ollama_body_and_answer(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """UT-VIS-13 Ollama 图片 base64 + Answer 规整（title_block 尽力解析，latency_ms）。"""
    adapter = _make_adapter(monkeypatch, handler=_ollama_ok_handler)
    png = _png_file(tmp_path)
    answer = adapter.understand(png, _pdf_file(tmp_path), question="这张图表达什么？")
    assert isinstance(answer, Answer)
    assert answer.question == "这张图表达什么？"
    assert "装配图" in answer.text
    assert answer.title_block == {"图号": "FL-001", "图名": "压力机", "材料": "Q235"}
    assert answer.model == "qwen3-vl:30b"
    assert answer.latency_ms == 1500  # 1_500_000_000 ns → 1500 ms


def test_understand_default_prompt_used(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """question 缺省 → 用 OllamaConfig.prompt_template。"""
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(200, json={"response": "ok", "total_duration": 0})

    adapter = _make_adapter(monkeypatch, handler=handler)
    adapter.understand(_png_file(tmp_path), _pdf_file(tmp_path), question="")
    assert "CAD 图纸" in captured["body"]["prompt"]
    assert captured["body"]["images"]


def test_title_block_no_json(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """UT-VIS-14 title_block 无 JSON 片段 → 空 dict 不抛。"""
    adapter = _make_adapter(
        monkeypatch,
        handler=lambda req: httpx.Response(
            200, json={"response": "没有 JSON 的回答", "total_duration": 0}
        ),
    )
    answer = adapter.understand(_png_file(tmp_path), _pdf_file(tmp_path), question="q")
    assert answer.title_block == {}


def test_ollama_retry_then_unavailable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Ollama 持续 500 → 重试 retry_max 次后抛 VisionUnavailableError（含模型指引）。"""
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(500, text="model error")

    cfg = VisionConfig(ollama=OllamaConfig(retry_max=1))
    adapter = _make_adapter(monkeypatch, handler=handler, config=cfg)
    with pytest.raises(VisionUnavailableError) as excinfo:
        adapter._call_ollama([_png_file(tmp_path)], "prompt")
    # 1 次初始 + 1 次重试（retry_max=1）
    assert len(calls) == 2
    assert "ollama pull qwen3-vl:30b" in str(excinfo.value)


# ---------- 健康检查 ----------


def test_check_health_all_ok(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """check_health 全通过：ok=True 三态 True。"""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(
            200, json={"models": [{"name": "qwen3-vl:30b"}]}
        )

    adapter = _make_adapter(monkeypatch, handler=handler)
    status = adapter.check_health()
    assert isinstance(status, HealthStatus)
    assert status.ok is True
    assert status.mineru_ok is True
    assert status.ollama_ok is True
    assert status.model_ok is True
    assert status.detail is None


def test_check_health_mineru_down(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """单挂：MinerU 不可达 → ok=False + detail 含端点。"""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            raise httpx.ConnectError("refused", request=request)
        return httpx.Response(
            200, json={"models": [{"name": "qwen3-vl:30b"}]}
        )

    adapter = _make_adapter(monkeypatch, handler=handler)
    status = adapter.check_health()
    assert status.ok is False
    assert status.mineru_ok is False
    assert status.ollama_ok is True
    assert status.model_ok is True
    assert "MinerU" in (status.detail or "")


def test_check_health_model_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """模型缺失：model_ok=False 时 detail 含 `ollama pull qwen3-vl:30b` 指引。"""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        return httpx.Response(200, json={"models": [{"name": "other-model"}]})

    adapter = _make_adapter(monkeypatch, handler=handler)
    status = adapter.check_health()
    assert status.ok is False
    assert status.mineru_ok is True
    assert status.ollama_ok is True
    assert status.model_ok is False
    assert "ollama pull qwen3-vl:30b" in (status.detail or "")


def test_encode_image_base64(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """_encode_image：返回 PNG base64（非空、可解码）。"""
    png = _png_file(tmp_path)
    b64 = VisionAdapter._encode_image(png)
    assert b64
    import base64

    raw = base64.b64decode(b64)
    assert raw.startswith(b"\x89PNG")


def test_text_span_source_and_serialization(tmp_path: Path) -> None:
    """TextSpan camelCase 序列化（source=vision_ocr，bbox 键）。"""
    span = TextSpan(text="技术要求", page=1, bbox=None, confidence=None, source="vision_ocr")
    dumped = span.model_dump(by_alias=True)
    assert dumped["text"] == "技术要求"
    assert dumped["page"] == 1
    assert dumped["bbox"] is None
    assert dumped["confidence"] is None
    assert dumped["source"] == "vision_ocr"
