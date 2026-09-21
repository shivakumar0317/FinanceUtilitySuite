from __future__ import annotations

from pydantic import BaseModel


class MTFSummary(BaseModel):
    total_clients: int
    total_symbols: int
    total_buy_value: float
    total_net_value: float
    total_mtm: float
    total_margin: float
    average_margin_percent: float
    positive_mtm_clients: int
    negative_mtm_clients: int
    risk_level: str


class MarginDistributionItem(BaseModel):
    range: str
    clients: int
    margin_value: float


class CapNetValueDistributionItem(BaseModel):
    """
    Existing MTF Dashboard market-cap distribution.

    IMPORTANT:
    This remains `mtf_margin`.

    `mtf_var` belongs to MTFStockMasterItem only.
    """

    cap_category: str
    mtf_margin: float
    net_value: float
    symbols: int


class SymbolExposureItem(BaseModel):
    symbol: str
    buy_value: float
    net_value: float
    mtm: float
    margin: float
    clients: int


class MTFStockMasterItem(BaseModel):
    """
    Enriched account-wise MTF Stock Master.

    Source ownership:

    var:
        Exchange/security-level VaR

    elm:
        Exchange ELM

    adhoc:
        Exchange adhoc margin

    mtf_var:
        MTF VAR directly from the uploaded MTF file

    nse_fo:
        Daily NFO file classification

    NOTE:
        mtf_margin is intentionally NOT present.
        mtf_eligibility is intentionally NOT present.
    """

    account_id: str
    symbol: str
    series: str | None = None
    isin: str | None = None
    scripcode: str | None = None

    # Exchange/security risk
    var: str | None = None
    elm: str | None = None
    adhoc: str | None = None

    # MTF-specific risk
    mtf_var: str | None = None

    # Market/business information
    market_cap: str | None = None
    turnover: str | None = None

    # NFO classification
    nse_fo: str | None = None

    # Classification
    market_cap_category: str | None = None
    sur_indicator: str | None = None

    # Identity
    company_name: str | None = None

    # Exchange enrichment
    exchange: str | None = None
    exchange_close_price: str | None = None
    exchange_trading_date: str | None = None
    exchange_data_status: str | None = None


class TopMarginClientItem(BaseModel):
    account_id: str
    margin: float
    buy_value: float
    net_value: float
    mtm: float
    symbols: int


class TopMarginSymbolItem(BaseModel):
    symbol: str
    margin: float
    buy_value: float
    net_value: float
    mtm: float
    clients: int


class TopMTMItem(BaseModel):
    account_id: str
    symbol: str
    mtm: float
    buy_value: float
    margin: float


class ClientRiskItem(BaseModel):
    account_id: str
    buy_value: float
    net_value: float
    mtm: float
    margin: float
    margin_percent: float
    mtm_percent: float
    symbols: int
    risk_score: float
    risk_level: str


class MTFDashboardResponse(BaseModel):
    summary: MTFSummary
    margin_distribution: list[MarginDistributionItem]
    cap_net_value_distribution: list[
        CapNetValueDistributionItem
    ]
    symbol_exposure: list[SymbolExposureItem]
    top_margin_clients: list[TopMarginClientItem]
    top_margin_symbols: list[TopMarginSymbolItem]
    top_mtm_gainers: list[TopMTMItem]
    top_mtm_losers: list[TopMTMItem]
    client_risk: list[ClientRiskItem]


class MTFSnapshotInfo(BaseModel):
    snapshot_id: str
    business_date: str
    filename: str
    records: int
    clients: int
    symbols: int
    total_exposure: float
    total_mtm: float
    risk_score: float
    health: str


class MTFUploadResponse(BaseModel):
    dashboard: MTFDashboardResponse
    snapshot: MTFSnapshotInfo