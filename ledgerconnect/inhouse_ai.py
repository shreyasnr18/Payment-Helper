"""Self-hosted in-house AI engine: TF-IDF vector retrieval, NLP intent/entity parser, and Brand NLG.

Zero external LLM API keys or paid vector databases required (₹0 / $0 operating cost).
Every algorithm uses standard, explainable data structures and deterministic math.
"""

from __future__ import annotations

from collections import Counter
import math
import re
from typing import Any

from ledgerconnect.models import BrandWorkspace, CatalogItem, format_money

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
    "i", "in", "is", "it", "my", "of", "on", "or", "our", "please", "that", "the",
    "this", "to", "want", "we", "with", "you", "your",
}

_NEGATIVE_WORDS = {
    "angry", "bad", "broken", "cancel", "delay", "error", "fail", "failed",
    "frustrated", "glitch", "issue", "late", "problem", "refund", "stuck", "timeout", "urgent",
}
_POSITIVE_WORDS = {"great", "good", "happy", "love", "interested", "ready", "thanks", "upgrade"}


def tokenize(text: str) -> list[str]:
    """Lowercase alphanumeric tokenizer with stopword filtering — O(L) in string length."""
    return [tok for tok in _TOKEN_RE.findall((text or "").lower()) if tok not in _STOPWORDS and len(tok) > 1]


class TFIDFRetriever:
    """In-memory TF-IDF + Cosine Similarity retriever over brand policies and catalog SKUs.

    Complexity:
      - Indexing D documents of mean length T: O(D * T)
      - Querying with Q unique query tokens: O(D * Q)
    """

    def __init__(self, documents: list[dict[str, str]]) -> None:
        self.documents = documents
        self.doc_tfs: list[dict[str, float]] = []
        self.idf: dict[str, float] = {}
        self.doc_norms: list[float] = []
        self._build_index()

    def _build_index(self) -> None:
        n_docs = len(self.documents)
        if n_docs == 0:
            return

        df_counts: Counter[str] = Counter()
        tokenized_docs: list[list[str]] = []

        for doc in self.documents:
            tokens = tokenize(f"{doc.get('title', '')} {doc.get('text', '')}")
            tokenized_docs.append(tokens)
            for unique_tok in set(tokens):
                df_counts[unique_tok] += 1

        # Smoothed IDF: log((1 + N) / (1 + df)) + 1.0 avoids division by zero
        self.idf = {
            tok: math.log((1.0 + n_docs) / (1.0 + df)) + 1.0
            for tok, df in df_counts.items()
        }

        for tokens in tokenized_docs:
            if not tokens:
                self.doc_tfs.append({})
                self.doc_norms.append(1.0)
                continue
            counts = Counter(tokens)
            total = float(len(tokens))
            vec = {tok: (cnt / total) * self.idf[tok] for tok, cnt in counts.items()}
            norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
            self.doc_tfs.append(vec)
            self.doc_norms.append(norm)

    def search(self, query: str, top_k: int = 3) -> list[dict[str, Any]]:
        if not self.documents:
            return []
        q_tokens = tokenize(query)
        if not q_tokens:
            return []

        q_counts = Counter(q_tokens)
        q_total = float(len(q_tokens))
        q_vec = {
            tok: (cnt / q_total) * self.idf.get(tok, 1.0)
            for tok, cnt in q_counts.items()
        }
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

        scored: list[tuple[float, int]] = []
        for idx, d_vec in enumerate(self.doc_tfs):
            dot = sum(q_val * d_vec.get(tok, 0.0) for tok, q_val in q_vec.items())
            if dot > 0.0:
                sim = dot / (q_norm * self.doc_norms[idx])
                scored.append((sim, idx))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [
            {
                "id": self.documents[idx]["id"],
                "title": self.documents[idx].get("title", ""),
                "text": self.documents[idx].get("text", ""),
                "score": round(sim, 4),
            }
            for sim, idx in scored[:top_k]
        ]


def parse_customer_message(message: str, catalog: list[CatalogItem]) -> dict[str, Any]:
    """Extract buyer intent, sentiment, requested quantity, discount ask, and matched SKU."""
    text = (message or "").strip()
    lower = text.lower()
    tokens = tokenize(text)

    pos = sum(1 for t in tokens if t in _POSITIVE_WORDS)
    neg = sum(1 for t in tokens if t in _NEGATIVE_WORDS)
    sentiment = round((pos - neg) / max(pos + neg, 1), 2)
    urgency = "HIGH" if (neg >= 2 or "urgent" in lower or "immediately" in lower) else "NORMAL"

    # Extract explicit % discount ask (e.g., "25% off" or "30 percent discount")
    disc_match = re.search(r"(\d{1,2}(?:\.\d+)?)\s*(?:%|percent)\s*(?:off|discount)?", lower)
    requested_discount_pct = float(disc_match.group(1)) if disc_match else 0.0

    # Extract quantity (e.g. "200 bags", "15 units", "qty 50", "buy 10")
    qty = 1
    unit_words = "|".join(
        sorted({re.escape(c.unit_label.lower()) + "s?" for c in catalog} | {"units?", "pcs?", "pieces?", "bags?", "boxes?", "tons?", "kg"})
    )
    qty_match = re.search(rf"\b(\d{{1,5}})\s*(?:{unit_words})\b", lower) or re.search(
        r"\b(?:qty|quantity|order|need|buy)\s+(\d{1,5})\b", lower
    )
    if qty_match:
        qty = max(1, min(50_000, int(qty_match.group(1))))

    # Classify primary intent
    if any(w in lower for w in ("payment failed", "upi failed", "declined", "timed out", "timeout", "retry", "checkout error", "stuck")):
        intent = "PAYMENT_FAILED_RECOVERY"
    elif qty >= 10 or "bulk" in lower or "wholesale" in lower or "dealer" in lower or "contractor" in lower:
        intent = "BULK_B2B_QUOTE"
    elif requested_discount_pct > 0 or any(w in lower for w in ("discount", "coupon", "cheaper", "best price", "offer", "bargain")):
        intent = "DISCOUNT_NEGOTIATION"
    elif any(w in lower for w in ("delivery", "shipping", "return", "warranty", "refund", "policy", "days", "dispatch")):
        intent = "POLICY_OR_LOGISTICS_QUERY"
    else:
        intent = "PRODUCT_PURCHASE_INQUIRY"

    # Match most relevant SKU via TF-IDF over user's catalog
    matched_sku: CatalogItem | None = None
    if catalog:
        sku_docs = [
            {"id": c.sku_id, "title": c.name, "text": f"{c.name} {c.tags} {c.unit_label}"}
            for c in catalog
        ]
        hits = TFIDFRetriever(sku_docs).search(text, top_k=1)
        if hits:
            matched_sku = next((c for c in catalog if c.sku_id == hits[0]["id"]), None)
        if matched_sku is None:
            matched_sku = catalog[0]

    return {
        "intent": intent,
        "sentiment": sentiment,
        "urgency": urgency,
        "requested_qty": qty,
        "requested_discount_pct": requested_discount_pct,
        "matched_sku_id": matched_sku.sku_id if matched_sku else None,
    }


def compose_campaign_copy(
    *,
    brand: BrandWorkspace,
    item: CatalogItem,
    diagnosis: str,
    offer_price_minor: int,
    discount_pct: float,
    bundle_partner_name: str | None,
    checkout_url: str,
) -> dict[str, str]:
    """Generate brand-specific, tone-adapted multi-channel campaign copy grounded strictly in SKU data."""
    price_str = format_money(offer_price_minor, brand.currency)
    orig_str = format_money(item.price_minor, brand.currency)
    attrs = item.tags.strip() or item.industry if hasattr(item, "industry") else (item.tags.strip() or brand.industry)
    aud = brand.target_audience.strip() or f"{brand.industry} buyers"
    disc_clause = f"Save {discount_pct:.1f}% (was {orig_str}, now {price_str} per {item.unit_label})" if discount_pct > 0 else f"Direct verified rate: {price_str} per {item.unit_label}"
    bundle_clause = f" Paired with {bundle_partner_name} for single-dispatch efficiency." if bundle_partner_name else ""

    tone = brand.brand_tone
    if tone == "formal_b2b":
        headline = f"[{brand.company_name} Procurement Desk] {item.name} — {price_str}/{item.unit_label}"
        whatsapp = (
            f"{brand.company_name} ({brand.industry}): Supply allocation open for {item.name} ({attrs}). "
            f"{disc_clause}. Immediate stock: {item.stock_qty} {item.unit_label}(s) ready for dispatch to {aud}.{bundle_clause} "
            f"Confirm order: {checkout_url}"
        )
        banner = f"B2B Priority Allocation · {item.name} ({attrs}) · {price_str}/{item.unit_label} · {item.stock_qty} {item.unit_label}s in stock"
    elif tone == "direct_value":
        headline = f"{brand.company_name} Deal: {item.name} at {price_str}/{item.unit_label}"
        whatsapp = (
            f"Best value from {brand.company_name}! Grab {item.name} ({attrs}) — {disc_clause}.{bundle_clause} "
            f"Only {item.stock_qty} {item.unit_label}(s) left. 1-click checkout: {checkout_url}"
        )
        banner = f"{item.name} · {disc_clause} · Fast Dispatch ({item.stock_qty} left)"
    elif tone == "premium_editorial":
        headline = f"{brand.company_name} Selection — {item.name} ({price_str})"
        whatsapp = (
            f"Curated for {aud}: {item.name} by {brand.company_name} ({attrs}). "
            f"Available at {price_str} per {item.unit_label}.{bundle_clause} Reserve yours: {checkout_url}"
        )
        banner = f"Signature Collection · {item.name} · {price_str} per {item.unit_label}"
    else:  # friendly_retail
        headline = f"{brand.company_name}: {item.name} is ready for you ({price_str})"
        whatsapp = (
            f"Hi from {brand.company_name}! Built for {aud}: {item.name} ({attrs}). "
            f"{disc_clause}.{bundle_clause} {item.stock_qty} {item.unit_label}(s) available right now: {checkout_url}"
        )
        banner = f"Recommended for {aud} · {item.name} · {price_str}/{item.unit_label}"

    if diagnosis == "DIPPING_PAYMENT_FRICTION":
        whatsapp = (
            f"{brand.company_name} Instant Checkout Retry: Complete your {item.name} order at {price_str}/{item.unit_label} "
            f"via verified fast payment rail (stock reserved: {item.stock_qty} {item.unit_label}s): {checkout_url}"
        )

    return {
        "headline": headline,
        "whatsapp_and_sms": whatsapp,
        "storefront_banner": banner,
    }
