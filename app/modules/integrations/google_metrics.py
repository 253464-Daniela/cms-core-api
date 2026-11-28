from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

import httpx

_GOOGLE_API_TIMEOUT = httpx.Timeout(45.0)


def _default_dates(
    date_from: str | None, date_to: str | None
) -> tuple[str, str]:
    end = date_to[:10] if date_to else date.today().isoformat()
    start = (
        date_from[:10]
        if date_from
        else (date.today() - timedelta(days=30)).isoformat()
    )
    return start, end


class GoogleAnalyticsAdapter:
    """Adapter for GA4 Data API (runReport + runRealtimeReport)."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport or httpx.AsyncHTTPTransport(retries=1)

    async def fetch_report(
        self,
        *,
        access_token: str,
        property_id: str,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        start_date, end_date = _default_dates(date_from, date_to)
        headers = {"Authorization": f"Bearer {access_token}"}
        report_url = (
            f"https://analyticsdata.googleapis.com/v1beta/properties/{property_id}:runReport"
        )
        realtime_url = (
            f"https://analyticsdata.googleapis.com/v1beta/properties/{property_id}:runRealtimeReport"
        )

        async with httpx.AsyncClient(
            timeout=_GOOGLE_API_TIMEOUT, transport=self._transport
        ) as client:
            report_resp = await client.post(
                report_url,
                headers=headers,
                json={
                    "dateRanges": [{"startDate": start_date, "endDate": end_date}],
                    "dimensions": [{"name": "date"}],
                    "metrics": [
                        {"name": "sessions"},
                        {"name": "activeUsers"},
                        {"name": "screenPageViews"},
                    ],
                },
            )
            if report_resp.status_code >= 400:
                return {
                    "source": "ga4",
                    "status": "error",
                    "property_id": property_id,
                    "detail": f"GA4 API returned {report_resp.status_code}",
                }

            realtime_users = 0
            try:
                rt_resp = await client.post(
                    realtime_url,
                    headers=headers,
                    json={"metrics": [{"name": "activeUsers"}]},
                )
                if rt_resp.status_code == 200:
                    rt_rows = rt_resp.json().get("rows") or []
                    if rt_rows:
                        realtime_users = int(
                            rt_rows[0].get("metricValues", [{}])[0].get("value", 0)
                        )
            except httpx.HTTPError:
                realtime_users = 0

        body = report_resp.json()
        sessions = 0
        active_users = 0
        page_views = 0
        daily_series = []
        for row in body.get("rows") or []:
            dims = row.get("dimensionValues") or []
            vals = row.get("metricValues") or []
            s_val = int(vals[0].get("value", 0)) if len(vals) > 0 else 0
            u_val = int(vals[1].get("value", 0)) if len(vals) > 1 else 0
            p_val = int(vals[2].get("value", 0)) if len(vals) > 2 else 0
            sessions += s_val
            active_users += u_val
            page_views += p_val
            daily_series.append(
                {
                    "date": dims[0].get("value", "") if dims else "",
                    "sessions": s_val,
                    "active_users": u_val,
                    "screen_page_views": p_val,
                }
            )

        return {
            "source": "ga4",
            "status": "ok",
            "property_id": property_id,
            "date_from": start_date,
            "date_to": end_date,
            "sessions": sessions,
            "active_users": active_users,
            "screen_page_views": page_views,
            "realtime_active_users": realtime_users,
            "daily_series": daily_series,
        }


class SearchConsoleAdapter:
    """Adapter for Google Search Console Search Analytics API."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport or httpx.AsyncHTTPTransport(retries=1)

    async def fetch_search_analytics(
        self,
        *,
        access_token: str,
        site_url: str,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        start_date, end_date = _default_dates(date_from, date_to)
        encoded_site = quote(site_url, safe="")
        url = f"https://searchconsole.googleapis.com/webmasters/v3/sites/{encoded_site}/searchAnalytics/query"

        async with httpx.AsyncClient(
            timeout=_GOOGLE_API_TIMEOUT, transport=self._transport
        ) as client:
            response = await client.post(
                url,
                headers={"Authorization": f"Bearer {access_token}"},
                json={
                    "startDate": start_date,
                    "endDate": end_date,
                    "dimensions": ["query"],
                    "rowLimit": 25,
                },
            )

        if response.status_code >= 400:
            return {
                "source": "gsc",
                "status": "error",
                "site_url": site_url,
                "detail": f"Search Console API returned {response.status_code}",
            }

        rows = response.json().get("rows") or []
        total_clicks = sum(int(row.get("clicks", 0)) for row in rows)
        total_impressions = sum(int(row.get("impressions", 0)) for row in rows)
        avg_ctr = (total_clicks / total_impressions) if total_impressions else 0.0
        avg_pos = (
            sum(float(row.get("position", 0.0)) for row in rows) / len(rows)
            if rows
            else 0.0
        )
        top_queries = [
            {
                "query": (row.get("keys") or [""])[0],
                "clicks": int(row.get("clicks", 0)),
                "impressions": int(row.get("impressions", 0)),
                "ctr": float(row.get("ctr", 0.0)),
                "position": float(row.get("position", 0.0)),
            }
            for row in rows
        ]

        return {
            "source": "gsc",
            "status": "ok",
            "site_url": site_url,
            "date_from": start_date,
            "date_to": end_date,
            "clicks": total_clicks,
            "impressions": total_impressions,
            "ctr": round(avg_ctr, 4),
            "position": round(avg_pos, 2),
            "top_queries": top_queries,
        }
