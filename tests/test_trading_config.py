import pytest

from core.services.trading.risk_engine import RiskLimits
from core.services.trading.trading_config import TradingConfig


def test_default_trading_config():
    config = TradingConfig()

    assert config.capital == 3000.0
    assert config.risk_limits == RiskLimits()


def test_custom_trading_capital():
    config = TradingConfig(capital=5000.0)

    assert config.capital == 5000.0


def test_custom_risk_limits():
    limits = RiskLimits(max_risk_pct=1.5)

    config = TradingConfig(risk_limits=limits)

    assert config.risk_limits.max_risk_pct == 1.5


@pytest.mark.parametrize("capital", [0, -100, float("inf"), float("nan")])
def test_invalid_trading_capital(capital):
    with pytest.raises(ValueError):
        TradingConfig(capital=capital)


def test_trading_config_is_immutable():
    config = TradingConfig()

    with pytest.raises(AttributeError):
        config.capital = 5000.0