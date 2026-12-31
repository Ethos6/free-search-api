"""Brave Search (independent index, HTML)."""

from __future__ import annotations

from ..models import Result, SearchRequest
from .base import Engine, RequestSpec, first, node_text, parse_html, split_date_prefix, split_region

TIME = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}


class Brave(Engine):
    name = "brave"
    weight = 1.1
    description = "Brave Search — its own independent web index"
    block_markers = ("pow-captcha", "/search/captcha", "decided to schedule a captcha")
    # Brave throttles by rate: 200 x4 at 1 s spacing, 200 x8 at 5 s, block clears in ~90 s.
    min_interval = 5.0
    # Measured recovery: a 429 clears in under 90 s; do not park longer than that.
    block_cooldown = 90.0

    def build(self, req: SearchRequest) -> RequestSpec:
        country, _lang = split_region(req.region)
        params: dict[str, str] = {"q": req.q, "source": "web"}
        if req.page > 1:
            params["offset"] = str(req.page - 1)
        if req.time_range:
            params["tf"] = TIME[req.time_range]
        cookies = {"safesearch": req.safesearch, "country": country, "useLocation": "0"}
        return RequestSpec(url="https://search.brave.com/search", params=params, cookies=cookies)

    def parse(self, text: str, req: SearchRequest) -> list[Result]:
        tree = parse_html(text)
        out: list[Result] = []
        for item in tree.xpath("//div[@data-type='web']"):
            a = first(
                item.xpath(".//a[contains(concat(' ', normalize-space(@class), ' '), ' l1 ')]"),
                item.xpath(".//a[starts-with(@href, 'http')]"),
            )
            if a is None:
                continue
            url = self.resolve(a.get("href", ""), item)
            if not url:
                continue
            title_node = first(item.xpath(".//*[contains(concat(' ', normalize-space(@class), ' '), ' title ')]"))
            title = node_text(title_node) or node_text(a)
            desc = first(
                item.xpath(".//div[contains(@class,'generic-snippet')]//div[contains(@class,'content')]"),
                item.xpath(".//div[contains(@class,'generic-snippet')]"),
                item.xpath(".//*[contains(@class,'snippet-description')]"),
            )
            date, snippet = split_date_prefix(node_text(desc))
            out.append(Result(title=title, url=url, content=snippet, published_date=date))
        return out

    def resolve(self, href: str, item) -> str:
        """Brave links results through /go/v1/<token>; the real URL sits in the item's <cite>."""
        if href.startswith("http"):
            return href
        if not href.startswith("/go/"):
            return ""
        cite = first(item.xpath(".//cite[contains(@class,'snippet-url')]"))
        if cite is None:
            return ""
        text = node_text(cite).split(" ")[0].strip()
        return text if text.startswith("http") else ""
