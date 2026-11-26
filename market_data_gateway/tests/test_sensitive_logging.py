import logging

from app.services.angelone_service import SmartApiSensitiveLogFilter


def test_smartapi_sensitive_request_details_are_redacted():
    log_filter = SmartApiSensitiveLogFilter()

    record = logging.LogRecord(
        name="logzero_default",
        level=logging.ERROR,
        pathname="smartConnect.py",
        lineno=221,
        msg=(
            "Error occurred while making a POST request. "
            "Headers: {'X-PrivateKey': 'secret-key'}, "
            "Request: {'password': 'secret-password', 'totp': '123456'}"
        ),
        args=(),
        exc_info=None,
    )

    assert log_filter.filter(record) is True

    message = record.getMessage()

    assert "secret-key" not in message
    assert "secret-password" not in message
    assert "123456" not in message
    assert "Sensitive request headers and body have been redacted." in message