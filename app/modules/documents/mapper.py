import re
from typing import Any
from uuid import NAMESPACE_URL, uuid5

_SUPPORTED_ENGINES = {"astro", "hugo", "quarto"}
_LIST_PREFIX = re.compile(r"^\s*(?:[-*]|\d+[.)])\s*")


def _value(obj: Any, key: str, default: Any = None) -> Any:
    if obj is None:
        return default
    try:
        return obj[key]
    except (TypeError, KeyError, IndexError):
        return getattr(obj, key, default)


def _first_present(obj: Any, *keys: str, default: Any = None) -> Any:
    for key in keys:
        val = _value(obj, key, None)
        if val is not None:
            return val
    return default


def _block(
    block_type: str,
    index: int,
    document_id: str,
    payload: dict[str, Any],
    style_config: dict[str, Any] | None = None,
    identity_suffix: str | None = None,
) -> dict[str, Any]:
    identity = f"{document_id}:{index}"
    if identity_suffix is not None:
        identity = f"{identity}:{identity_suffix}"
    block_id = str(uuid5(NAMESPACE_URL, identity))
    return {
        "block_id": block_id,
        "id": block_id,
        "block_type": block_type,
        "type": block_type,
        "order_index": index,
        "content_payload": payload,
        "style_config": style_config or {},
    }


def _image_blocks(block: Any, index: int, document_id: str) -> list[dict[str, Any]]:
    images = _value(block, "images") or []
    if not isinstance(images, list):
        images = [images]
    if not images:
        images = [
            {
                "url": _value(block, "url", ""),
                "alt": _value(block, "alt", ""),
                "caption": _value(block, "caption", ""),
                "width": _value(block, "width", ""),
                "anchor": _value(block, "anchor", ""),
            }
        ]
    result = []
    for image_index, image in enumerate(images, start=1):
        source = image if isinstance(image, dict) else {"url": str(image)}
        url = _value(source, "url", "")
        alt = _value(source, "alt", "")
        caption = _value(source, "caption", "")
        width = _value(source, "width", "")
        anchor = _value(source, "anchor", "")
        style_config: dict[str, Any] = {}
        if anchor not in (None, ""):
            style_config["anchor"] = anchor
        if width not in (None, ""):
            style_config["width"] = width
        payload = {
            "url": url,
            "alt": alt,
            "caption": caption,
            "width": width,
            "anchor": anchor,
        }
        result.append(
            _block(
                "IMAGE",
                index,
                document_id,
                payload,
                style_config,
                identity_suffix=str(image_index),
            )
        )
    return result


def _list_items(block: Any) -> list[Any]:
    items = _value(block, "items")
    if isinstance(items, list) and items:
        return list(items)
    text = str(_value(block, "text", "") or "")
    return [
        cleaned
        for line in text.splitlines()
        if (cleaned := _LIST_PREFIX.sub("", line).strip())
    ]


def _code_payload(block: Any) -> dict[str, Any]:
    return {
        "language": _value(block, "language", ""),
        "code": _value(block, "code", ""),
        "filename": _value(block, "filename", ""),
        "highlightLines": _value(block, "highlightLines", ""),
        "showLineNumbers": bool(_value(block, "showLineNumbers", False)),
        "caption": _value(block, "caption", ""),
    }


def _map_block(block: Any, index: int, document_id: str) -> list[dict[str, Any]]:
    raw_type = str(_value(block, "type", "") or "")
    block_type = raw_type.lower()

    if block_type == "paragraph":
        return [
            _block("PARAGRAPH", index, document_id, {"text": _value(block, "text", "")})
        ]
    if block_type in ("h2", "h3"):
        return [
            _block(
                "HEADING",
                index,
                document_id,
                {"level": 2 if block_type == "h2" else 3, "text": _value(block, "text", "")},
            )
        ]
    if block_type == "code":
        return [_block("CODE", index, document_id, _code_payload(block))]
    if block_type == "image":
        return _image_blocks(block, index, document_id)
    if block_type == "quote":
        author = _first_present(block, "cite", "author", default="")
        payload = {"text": _value(block, "text", ""), "author": author}
        return [_block("QUOTE", index, document_id, payload)]
    if block_type == "callout":
        payload = {
            "variant": "callout",
            "callout_variant": _value(block, "variant", "info") or "info",
            "title": _value(block, "title", ""),
            "text": _value(block, "text", ""),
        }
        return [_block("SECTION", index, document_id, payload)]
    if block_type == "list":
        payload = {
            "variant": "list",
            "ordered": bool(_value(block, "ordered", False)),
            "items": _list_items(block),
        }
        return [_block("SECTION", index, document_id, payload)]
    if block_type == "divider":
        return [_block("SECTION", index, document_id, {"variant": "divider"})]
    if block_type in ("hero", "features", "cta", "stats", "faq", "contact"):
        payload = {
            "variant": block_type,
            "title": _value(block, "title", ""),
            "text": _value(block, "text", ""),
            "ctaLabel": _value(block, "ctaLabel", ""),
            "ctaUrl": _value(block, "ctaUrl", ""),
            "secondaryLabel": _value(block, "secondaryLabel", ""),
            "secondaryUrl": _value(block, "secondaryUrl", ""),
            "cite": _value(block, "cite", ""),
            "landingItems": _value(block, "landingItems", []) or [],
        }
        return [_block("SECTION", index, document_id, payload)]
    raise ValueError(f"Unsupported block type: {raw_type}")


def _frozen_template(engine_hint: str | None, template: Any) -> dict[str, Any]:
    frozen: dict[str, Any] = {
        "engine": engine_hint or "astro",
        "layout_structure": {"regions": ["header", "main_canvas", "footer"]},
        "allow_published_edit": False,
    }
    if template is not None:
        frozen["blog_layer"] = _value(template, "blog_layer")
        frozen["article_type_layers"] = _value(template, "article_type_layers")
        frozen["block_layers"] = _value(template, "block_layers")
    return frozen


def _metadata_values(
    document: Any,
    site_slug: str,
    slug: str,
    beacon_url: str,
    beacon_key: str,
    canonical_url: str | None,
    site: Any,
) -> dict[str, Any]:
    seo_title = _first_present(document, "seo_title", "seoTitle")
    seo_desc = _first_present(document, "seo_desc", "seoDesc")
    author = _first_present(document, "author_name", "author")
    show_toc = bool(_first_present(document, "show_toc", "showToc", default=False))
    return {
        "title": _value(document, "title"),
        "seo_title": seo_title,
        "seo_desc": seo_desc,
        "author": author,
        "slug": slug,
        "canonical_url": canonical_url,
        "description": _value(document, "excerpt"),
        "show_toc": show_toc,
        "typography": _value(document, "typography"),
        "analytics": {
            "beacon_url": beacon_url,
            "beacon_key": beacon_key,
            "site_slug": _value(site, "metrics_site_slug") or site_slug,
            "ga4_measurement_id": _value(site, "ga4_measurement_id") or "",
        },
    }


def map_document_to_ssg_snapshot(
    document: Any,
    site: Any,
    *,
    beacon_url: str = "",
    beacon_key: str = "",
    canonical_url: str | None = None,
    template: Any = None,
) -> dict[str, Any]:
    document_id = str(_value(document, "id"))
    site_slug = str(_value(site, "slug") or "")
    slug = f"{site_slug}--{_value(document, 'slug') or ''}"

    engine_preference = _value(site, "engine_preference")
    engine_hint = engine_preference if engine_preference in _SUPPORTED_ENGINES else None
    content_type = "DEV_BLOG" if _value(site, "site_type") == "blog" else "LANDING_GENERIC"

    raw_blocks = _first_present(document, "blocks_json", "blocks", default=[]) or []
    if isinstance(raw_blocks, dict):
        raw_blocks = raw_blocks.get("blocks", [])
    canvas_blocks: list[dict[str, Any]] = []
    for index, block in enumerate(raw_blocks, start=1):
        for mapped_block in _map_block(block, index, document_id):
            mapped_block["order_index"] = len(canvas_blocks) + 1
            canvas_blocks.append(mapped_block)

    return {
        "document_id": document_id,
        "slug": slug,
        "content_type": content_type,
        "frozen_template": _frozen_template(engine_hint, template),
        "canvas_blocks": canvas_blocks,
        "metadata_values": _metadata_values(
            document, site_slug, slug, beacon_url, beacon_key, canonical_url, site
        ),
        "engine_hint": engine_hint,
    }


def map_ssg_blocks_to_cms_blocks(
    canvas_blocks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Reverse-maps SSG canvas_blocks back into cms-view EditorBlock items."""
    cms_blocks: list[dict[str, Any]] = []
    ordered = sorted(canvas_blocks, key=lambda item: int(item.get("order_index", 0)))
    for idx, block in enumerate(ordered, start=1):
        b_type = str(block.get("block_type") or block.get("type") or "").upper()
        payload = block.get("content_payload") or {}
        short_id = f"b{idx}"

        if b_type == "PARAGRAPH":
            cms_blocks.append(
                {"id": short_id, "type": "paragraph", "text": payload.get("text", "")}
            )
        elif b_type == "HEADING":
            level = int(payload.get("level", 2))
            cms_blocks.append(
                {
                    "id": short_id,
                    "type": "h3" if level == 3 else "h2",
                    "text": payload.get("text", ""),
                }
            )
        elif b_type == "CODE":
            cms_blocks.append(
                {
                    "id": short_id,
                    "type": "code",
                    "language": payload.get("language", ""),
                    "code": payload.get("code", ""),
                    "filename": payload.get("filename", ""),
                    "highlightLines": payload.get("highlightLines", ""),
                    "showLineNumbers": bool(payload.get("showLineNumbers", False)),
                    "caption": payload.get("caption", ""),
                }
            )
        elif b_type == "IMAGE":
            cms_blocks.append(
                {
                    "id": short_id,
                    "type": "image",
                    "images": [
                        {
                            "id": f"img_{idx}",
                            "url": payload.get("url", ""),
                            "alt": payload.get("alt", ""),
                            "caption": payload.get("caption", ""),
                            "width": payload.get("width", ""),
                            "anchor": payload.get("anchor", ""),
                        }
                    ],
                }
            )
        elif b_type == "QUOTE":
            cms_blocks.append(
                {
                    "id": short_id,
                    "type": "quote",
                    "text": payload.get("text", ""),
                    "cite": payload.get("author", ""),
                }
            )
        elif b_type == "SECTION":
            variant = str(payload.get("variant") or "").lower()
            if variant == "callout":
                cms_blocks.append(
                    {
                        "id": short_id,
                        "type": "callout",
                        "variant": payload.get("callout_variant", "info"),
                        "title": payload.get("title", ""),
                        "text": payload.get("text", ""),
                    }
                )
            elif variant == "list":
                items = payload.get("items") or []
                text = "\n".join(f"- {item}" for item in items)
                cms_blocks.append(
                    {
                        "id": short_id,
                        "type": "list",
                        "ordered": bool(payload.get("ordered", False)),
                        "items": list(items),
                        "text": text,
                    }
                )
            elif variant == "divider":
                cms_blocks.append({"id": short_id, "type": "divider"})
            elif variant in ("hero", "features", "cta", "stats", "faq", "contact"):
                cms_blocks.append(
                    {
                        "id": short_id,
                        "type": variant,
                        "title": payload.get("title", ""),
                        "text": payload.get("text", ""),
                        "ctaLabel": payload.get("ctaLabel", ""),
                        "ctaUrl": payload.get("ctaUrl", ""),
                        "secondaryLabel": payload.get("secondaryLabel", ""),
                        "secondaryUrl": payload.get("secondaryUrl", ""),
                        "cite": payload.get("cite", ""),
                        "landingItems": list(payload.get("landingItems") or []),
                    }
                )
            else:
                raise ValueError(f"Unsupported SECTION variant: {variant}")
        else:
            raise ValueError(f"Unsupported SSG block type: {b_type}")
    return cms_blocks
