import json
from datetime import datetime, timezone
from typing import Any

from app.db.models import Document, Site, Template


def _escape_yaml_string(value: Any) -> str:
    text = str(value or "")
    return (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace("\r", "\\n")
    )


def _blocks_list(document: Document) -> list[dict[str, Any]]:
    raw = document.blocks_json or []
    if isinstance(raw, dict):
        raw = raw.get("blocks", [])
    return list(raw) if isinstance(raw, list) else []


def _estimate_read_time_minutes(blocks: list[dict[str, Any]]) -> int:
    words = 0
    for block in blocks:
        for key in ("text", "title", "code"):
            val = block.get(key)
            if isinstance(val, str) and val.strip():
                words += len(val.split())
        items = block.get("items")
        if isinstance(items, list):
            for item in items:
                if isinstance(item, str) and item.strip():
                    words += len(item.split())
    return max(1, round(words / 200))


def serialize_landing_content_json(
    document: Document, site: Site, snapshot: dict[str, Any]
) -> str:
    metadata = snapshot.get("metadata_values") or {}
    blocks = _blocks_list(document)
    published_date = (
        document.published_at.date().isoformat()
        if document.published_at
        else datetime.now(timezone.utc).date().isoformat()
    )
    tags = document.tags if isinstance(document.tags, list) else []
    payload = {
        "title": document.title or site.name,
        "excerpt": document.excerpt or "",
        "seoTitle": document.seo_title or document.title or site.name,
        "seoDesc": document.seo_desc or document.excerpt or "",
        "canonicalUrl": metadata.get("canonical_url") or site.live_url or "",
        "slug": document.slug,
        "author": document.author_name or "",
        "category": document.category or "General",
        "date": published_date,
        "readTime": _estimate_read_time_minutes(blocks),
        "tags": tags,
        "showToc": bool(document.show_toc),
        "coverImage": document.cover_image or "",
        "analytics": metadata.get("analytics") or {},
        "blocks": blocks,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _block_to_markdown(block: dict[str, Any]) -> str:
    b_type = str(block.get("type") or "").lower()
    if b_type == "paragraph":
        return str(block.get("text") or "")
    if b_type == "h2":
        return f"## {block.get('text') or ''}"
    if b_type == "h3":
        return f"### {block.get('text') or ''}"
    if b_type == "list":
        items = block.get("items")
        if isinstance(items, list) and items:
            ordered = bool(block.get("ordered", False))
            return "\n".join(
                f"{i}. {item}" if ordered else f"- {item}"
                for i, item in enumerate(items, start=1)
            )
        return str(block.get("text") or "")
    if b_type == "quote":
        cite = block.get("cite") or block.get("author")
        quote_text = f"> {block.get('text') or ''}"
        return f"{quote_text}\n>\n> — {cite}" if cite else quote_text
    if b_type == "callout":
        variant = str(block.get("variant") or "info").upper()
        title = str(block.get("title") or "")
        text = str(block.get("text") or "")
        return f"> **[{variant}] {title}**\n> {text}"
    if b_type == "image":
        slots = block.get("images")
        if not isinstance(slots, list) or not slots:
            slots = [{"url": block.get("url", ""), "alt": block.get("alt", ""), "caption": block.get("caption", "")}]
        lines = []
        for slot in slots:
            if not isinstance(slot, dict) or not slot.get("url"):
                continue
            alt = slot.get("alt") or ""
            url = slot.get("url")
            caption = slot.get("caption")
            md = f"![{alt}]({url})"
            if caption:
                md += f"\n*{caption}*"
            lines.append(md)
        return "\n\n".join(lines)
    if b_type == "divider":
        return "---"
    if b_type == "code":
        lang = str(block.get("language") or "")
        filename = block.get("filename")
        meta = f' title="{filename}"' if filename else ""
        code = str(block.get("code") or "")
        return f"```{lang}{meta}\n{code}\n```"
    return ""


def serialize_blog_post_markdown(document: Document) -> str:
    tags = document.tags if isinstance(document.tags, list) else []
    tags_yaml = ", ".join(f'"{_escape_yaml_string(tag)}"' for tag in tags)
    published_date = (
        document.published_at.date().isoformat()
        if document.published_at
        else datetime.now(timezone.utc).date().isoformat()
    )
    frontmatter_lines = [
        "---",
        f'title: "{_escape_yaml_string(document.title or document.slug)}"',
        f'slug: "{_escape_yaml_string(document.slug)}"',
        f'date: "{published_date}"',
        f'author: "{_escape_yaml_string(document.author_name or "Equipo CMS")}"',
        f'category: "{_escape_yaml_string(document.category or "General")}"',
        f"tags: [{tags_yaml}]",
        f'seoTitle: "{_escape_yaml_string(document.seo_title or document.title or document.slug)}"',
        f'seoDesc: "{_escape_yaml_string(document.seo_desc or document.excerpt or "")}"',
        f'excerpt: "{_escape_yaml_string(document.excerpt or "")}"',
        f'status: "{_escape_yaml_string(document.status)}"',
        f"showToc: {'true' if document.show_toc else 'false'}",
    ]
    if document.cover_image:
        frontmatter_lines.append(
            f'coverImage: "{_escape_yaml_string(document.cover_image)}"'
        )
    frontmatter_lines.extend(["---", ""])
    frontmatter = "\n".join(frontmatter_lines)
    sections = [
        rendered
        for block in _blocks_list(document)
        if (rendered := _block_to_markdown(block))
    ]
    body = "\n\n".join(sections)
    return f"{frontmatter}{body}\n"


def serialize_theme_css(template: Template | None, document: Document) -> str | None:
    """Build :root CSS variables from assigned site Template (and/or document typography)."""
    blog_layer = template.blog_layer if template and isinstance(template.blog_layer, dict) else {}
    palette = blog_layer.get("palette") if isinstance(blog_layer.get("palette"), dict) else {}
    tpl_typo = blog_layer.get("typography") if isinstance(blog_layer.get("typography"), dict) else {}
    doc_typo = document.typography if isinstance(document.typography, dict) else {}

    if not blog_layer and not doc_typo:
        return None

    bg = blog_layer.get("surfaceSubtle") or palette.get("bg") or "#f8fafc"
    surface = blog_layer.get("surfaceBg") or palette.get("surface") or "#ffffff"
    text = blog_layer.get("textPrimary") or palette.get("text") or "#0f172a"
    muted = blog_layer.get("textSecondary") or palette.get("muted") or "#64748b"
    accent = blog_layer.get("accentColor") or palette.get("accent") or "#2563eb"
    border = blog_layer.get("borderColor") or palette.get("border") or "#e2e8f0"

    heading_font = (
        blog_layer.get("headingFont")
        or tpl_typo.get("headingFont")
        or doc_typo.get("headingFont")
        or "system-ui, -apple-system, sans-serif"
    )
    body_font = (
        blog_layer.get("bodyFont")
        or tpl_typo.get("bodyFont")
        or doc_typo.get("bodyFont")
        or "system-ui, -apple-system, sans-serif"
    )
    code_font = (
        blog_layer.get("codeFont")
        or tpl_typo.get("codeFont")
        or doc_typo.get("codeFont")
        or "ui-monospace, SFMono-Regular, monospace"
    )
    font_size = blog_layer.get("baseFontSize") or tpl_typo.get("fontSize") or doc_typo.get("fontSize") or 16
    line_height = blog_layer.get("lineHeight") or tpl_typo.get("lineHeight") or doc_typo.get("lineHeight") or 1.7

    return (
        ":root {\n"
        f"  --bg: {bg};\n"
        f"  --surface: {surface};\n"
        f"  --text: {text};\n"
        f"  --muted: {muted};\n"
        f"  --accent: {accent};\n"
        f"  --border: {border};\n"
        f"  --font-heading: {heading_font};\n"
        f"  --font-body: {body_font};\n"
        f"  --font-code: {code_font};\n"
        f"  --font-size-base: {font_size}px;\n"
        f"  --line-height-base: {line_height};\n"
        "}\n"
    )
