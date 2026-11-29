import json
from datetime import datetime, timezone
from typing import Any

from app.db.models import Document, Site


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


def serialize_landing_content_json(
    document: Document, site: Site, snapshot: dict[str, Any]
) -> str:
    metadata = snapshot.get("metadata_values") or {}
    payload = {
        "title": document.title or site.name,
        "excerpt": document.excerpt or "",
        "seoTitle": document.seo_title or document.title or site.name,
        "seoDesc": document.seo_desc or document.excerpt or "",
        "canonicalUrl": metadata.get("canonical_url") or site.live_url or "",
        "slug": document.slug,
        "author": document.author_name or "",
        "coverImage": document.cover_image or "",
        "analytics": metadata.get("analytics") or {},
        "blocks": _blocks_list(document),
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
