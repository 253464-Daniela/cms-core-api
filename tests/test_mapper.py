import copy
from uuid import UUID, uuid4

import pytest

from app.modules.documents.mapper import (
    map_document_to_ssg_snapshot,
    map_ssg_blocks_to_cms_blocks,
)

BEACON_URL = "http://metrics-navigation:8000/v1/beacon.js"
BEACON_KEY = "pk_test_beacon_key"


def _nine_blocks():
    return [
        {"type": "paragraph", "text": "Introducción del artículo"},
        {"type": "h2", "text": "Sección principal"},
        {"type": "h3", "text": "Subsección detallada"},
        {
            "type": "code",
            "language": "python",
            "code": "print('hola')",
            "filename": "ejemplo.py",
            "highlightLines": "1",
            "showLineNumbers": True,
            "caption": "Fragmento de ejemplo",
        },
        {
            "type": "image",
            "images": [
                {
                    "url": "https://example.test/imagen.png",
                    "alt": "Texto alternativo",
                    "caption": "Pie de imagen",
                    "width": 640,
                    "anchor": "figura-1",
                }
            ],
        },
        {"type": "quote", "text": "Cita de prueba", "cite": "Autora de la cita"},
        {
            "type": "callout",
            "variant": "warning",
            "title": "Atención",
            "text": "Contenido del aviso",
        },
        {"type": "list", "ordered": True, "text": "- Uno\n- Dos"},
        {"type": "divider"},
    ]


def _build_document(blocks=None):
    document_id = uuid4()
    return {
        "id": document_id,
        "slug": f"articulo-{document_id.hex[:8]}",
        "title": "Título de prueba",
        "excerpt": "Resumen de prueba",
        "seo_title": "Título SEO de prueba",
        "seo_desc": "Descripción SEO de prueba",
        "author_name": "Autora de prueba",
        "show_toc": True,
        "typography": {"font_family": "serif"},
        "blocks_json": _nine_blocks() if blocks is None else blocks,
    }


def _build_site(site_type="blog", engine="quarto"):
    return {
        "id": uuid4(),
        "slug": "devpulse",
        "site_type": site_type,
        "engine_preference": engine,
        "metrics_site_slug": "devpulse-prod",
        "ga4_measurement_id": "G-TEST123",
    }


def _build_template():
    return {
        "blog_layer": {"layout": "article"},
        "article_type_layers": {"post": True},
        "block_layers": {"callout": "banner"},
    }


@pytest.fixture
def document_and_site():
    return _build_document(), _build_site()


@pytest.fixture
def snapshot(document_and_site):
    document, site = document_and_site
    return map_document_to_ssg_snapshot(
        document,
        site,
        beacon_url=BEACON_URL,
        beacon_key=BEACON_KEY,
        canonical_url="https://example.test/canonical",
        template=_build_template(),
    )


def test_should_not_mutate_inputs_when_mapping(document_and_site):
    document, site = document_and_site
    template = _build_template()
    original_document = copy.deepcopy(document)
    original_site = copy.deepcopy(site)
    original_template = copy.deepcopy(template)

    map_document_to_ssg_snapshot(
        document, site, beacon_url=BEACON_URL, template=template
    )

    assert document == original_document
    assert site == original_site
    assert template == original_template


def test_should_build_snapshot_identity_with_blog_engine(document_and_site, snapshot):
    document, _ = document_and_site

    assert snapshot["slug"] == f"devpulse--{document['slug']}"
    assert snapshot["content_type"] == "DEV_BLOG"
    assert snapshot["engine_hint"] == "quarto"
    assert UUID(snapshot["document_id"]) == document["id"]


def test_should_map_the_nine_blocks_in_exact_order(snapshot):
    blocks = snapshot["canvas_blocks"]

    assert len(blocks) == 9
    assert [block["block_type"] for block in blocks] == [
        "PARAGRAPH",
        "HEADING",
        "HEADING",
        "CODE",
        "IMAGE",
        "QUOTE",
        "SECTION",
        "SECTION",
        "SECTION",
    ]
    assert [block["order_index"] for block in blocks] == list(range(1, 10))
    assert all(UUID(block["block_id"]) for block in blocks)
    assert len({block["block_id"] for block in blocks}) == 9


def test_should_map_heading_levels_and_code_payload_keys(snapshot):
    blocks = snapshot["canvas_blocks"]

    assert blocks[1]["content_payload"] == {"level": 2, "text": "Sección principal"}
    assert blocks[2]["content_payload"] == {"level": 3, "text": "Subsección detallada"}
    assert set(blocks[3]["content_payload"]) == {
        "language",
        "code",
        "filename",
        "highlightLines",
        "showLineNumbers",
        "caption",
    }
    assert blocks[3]["content_payload"]["language"] == "python"
    assert blocks[3]["content_payload"]["showLineNumbers"] is True


def test_should_map_image_quote_callout_list_and_divider(snapshot):
    blocks = snapshot["canvas_blocks"]
    image_payload = blocks[4]["content_payload"]
    quote_payload = blocks[5]["content_payload"]
    callout_payload = blocks[6]["content_payload"]
    list_payload = blocks[7]["content_payload"]

    assert set(image_payload) == {"url", "alt", "caption", "width", "anchor"}
    assert image_payload["url"] == "https://example.test/imagen.png"
    assert blocks[4]["style_config"]["anchor"] == "figura-1"
    assert blocks[4]["style_config"]["width"] == 640
    assert quote_payload["author"] == "Autora de la cita"
    assert callout_payload["variant"] == "callout"
    assert callout_payload["callout_variant"] == "warning"
    assert callout_payload["title"] == "Atención"
    assert list_payload["variant"] == "list"
    assert list_payload["ordered"] is True
    assert list_payload["items"] == ["Uno", "Dos"]
    assert blocks[8]["content_payload"] == {"variant": "divider"}


def test_should_include_metadata_and_analytics(snapshot, document_and_site):
    document, _ = document_and_site
    metadata = snapshot["metadata_values"]
    analytics = metadata["analytics"]

    assert {
        "title",
        "seo_title",
        "seo_desc",
        "author",
        "slug",
        "canonical_url",
        "description",
        "show_toc",
        "typography",
        "analytics",
    } <= set(metadata)
    assert metadata["title"] == document["title"]
    assert metadata["slug"] == snapshot["slug"]
    assert {
        "beacon_url",
        "beacon_key",
        "site_slug",
        "ga4_measurement_id",
    } <= set(analytics)
    assert analytics["beacon_url"] == BEACON_URL
    assert analytics["beacon_key"] == BEACON_KEY
    assert analytics["site_slug"] == "devpulse-prod"
    assert analytics["ga4_measurement_id"] == "G-TEST123"


def test_should_freeze_template_regions_and_disable_published_edit(snapshot):
    frozen_template = snapshot["frozen_template"]

    assert frozen_template["engine"] == "quarto"
    assert frozen_template["layout_structure"]["regions"] == [
        "header",
        "main_canvas",
        "footer",
    ]
    assert frozen_template["allow_published_edit"] is False


def test_should_raise_value_error_for_unknown_block_type():
    document = _build_document(blocks=[{"type": "bloque-desconocido", "text": "x"}])
    site = _build_site()

    with pytest.raises(ValueError, match="Unsupported block type"):
        map_document_to_ssg_snapshot(document, site)


def test_should_emit_one_image_block_per_image_entry():
    document = _build_document(
        blocks=[
            {
                "type": "image",
                "images": [
                    {"url": "https://example.test/uno.png"},
                    {"url": "https://example.test/dos.png"},
                ],
            }
        ]
    )
    site = _build_site()

    snapshot = map_document_to_ssg_snapshot(document, site)

    assert len(snapshot["canvas_blocks"]) == 2
    assert [block["block_type"] for block in snapshot["canvas_blocks"]] == [
        "IMAGE",
        "IMAGE",
    ]
    assert snapshot["canvas_blocks"][1]["content_payload"]["url"] == (
        "https://example.test/dos.png"
    )
    assert [block["order_index"] for block in snapshot["canvas_blocks"]] == [1, 2]
    assert len({block["block_id"] for block in snapshot["canvas_blocks"]}) == 2


def test_should_default_to_generic_landing_snapshot_without_valid_engine():
    document = _build_document(blocks=[])
    site = _build_site(site_type="landing", engine="engine-inexistente")

    snapshot = map_document_to_ssg_snapshot(document, site)

    assert snapshot["content_type"] == "LANDING_GENERIC"
    assert snapshot["engine_hint"] is None
    assert snapshot["frozen_template"]["engine"] == "astro"


def test_should_support_camel_case_seo_fields_and_flat_image_block():
    document = {
        "id": uuid4(),
        "slug": "landing-home",
        "title": "Inicio",
        "seoTitle": "SEO Landing",
        "seoDesc": "Descripción Landing",
        "author": "Equipo CMS",
        "showToc": True,
        "blocks": [
            {
                "id": "b1",
                "type": "image",
                "url": "https://example.test/hero.png",
                "alt": "Hero",
                "caption": "Portada",
                "width": 1200,
                "anchor": "full",
            }
        ],
    }
    site = _build_site(site_type="landing", engine="astro")

    snapshot = map_document_to_ssg_snapshot(
        document, site, beacon_url=BEACON_URL, beacon_key=BEACON_KEY
    )

    assert snapshot["metadata_values"]["seo_title"] == "SEO Landing"
    assert snapshot["metadata_values"]["seo_desc"] == "Descripción Landing"
    assert snapshot["metadata_values"]["author"] == "Equipo CMS"
    assert snapshot["metadata_values"]["show_toc"] is True
    assert snapshot["canvas_blocks"][0]["block_type"] == "IMAGE"
    assert snapshot["canvas_blocks"][0]["content_payload"]["url"] == (
        "https://example.test/hero.png"
    )


def test_should_roundtrip_all_nine_blocks_bidirectionally(snapshot):
    reversed_blocks = map_ssg_blocks_to_cms_blocks(snapshot["canvas_blocks"])

    assert [block["type"] for block in reversed_blocks] == [
        "paragraph",
        "h2",
        "h3",
        "code",
        "image",
        "quote",
        "callout",
        "list",
        "divider",
    ]
    assert [block["id"] for block in reversed_blocks] == [f"b{i}" for i in range(1, 10)]
    assert reversed_blocks[3]["language"] == "python"
    assert reversed_blocks[4]["images"][0]["url"] == "https://example.test/imagen.png"
    assert reversed_blocks[5]["cite"] == "Autora de la cita"
    assert reversed_blocks[6]["variant"] == "warning"
    assert reversed_blocks[7]["ordered"] is True
    assert reversed_blocks[7]["items"] == ["Uno", "Dos"]
