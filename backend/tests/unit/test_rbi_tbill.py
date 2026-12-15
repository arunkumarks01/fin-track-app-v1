"""RBI T-bill page parser: table-shaped, fail-closed, never guesses a rate."""

from __future__ import annotations

from datetime import date

import pytest

from app.data.rbi_tbill import RbiTBillError, continuous_rate_bps, parse_auction_page

# Modeled on a real RBI "Treasury Bills: Full Auction Result" release (BS_PressReleaseDisplay.aspx),
# flattened the way real auction-result HTML renders: one row label, then three (price, YTM)
# column values in fixed 91/182/364-day order.
REAL_SHAPED_PAGE = """
<html><body>
<p>Date : May 14, 2025</p>
<table>
<tr><td>III. Cut-off price / Yield</td>
<td>98.5651<br/>(YTM: 5.8392%)</td>
<td>97.1701<br/>(YTM: 5.8406%)</td>
<td>94.4951<br/>(YTM: 5.8416%)</td></tr>
</table>
</body></html>
"""

NO_CUTOFF_ROW = (
    "<html><body><p>Treasury Bills: Full Auction Result</p><p>No table today.</p></body></html>"
)

MALFORMED_PAIR = """
<html><body>
<table><tr><td>Cut-off price / Yield</td><td>not-a-number (YTM: n/a%)</td></tr></table>
</body></html>
"""


def test_continuous_rate_matches_the_documented_606bps_example() -> None:
    # app/core/config.py: 98.5000 @ 91 days -> 606bps continuous (6.0621%, RBI's 6.1081% simple)
    assert continuous_rate_bps(985_000, 91) == 606


def test_parses_the_91_day_column_from_a_real_shaped_table() -> None:
    result = parse_auction_page(REAL_SHAPED_PAGE, "https://example/prid=1", date(2025, 5, 14))
    assert result.cutoff_price_1e4 == 985_651
    assert result.ytm_simple_bps == 584  # round(5.8392 * 100)
    assert result.term_days == 91
    assert result.auction_date == date(2025, 5, 14)
    assert result.rate_continuous_bps == continuous_rate_bps(985_651, 91)


def test_rejects_a_page_with_no_cutoff_row() -> None:
    with pytest.raises(RbiTBillError, match="no 'cut-off price' row"):
        parse_auction_page(NO_CUTOFF_ROW, "https://example/prid=2", date(2025, 5, 14))


def test_rejects_a_cutoff_row_with_no_parseable_pair() -> None:
    with pytest.raises(RbiTBillError, match="no \\(price, YTM\\) pair"):
        parse_auction_page(MALFORMED_PAIR, "https://example/prid=3", date(2025, 5, 14))
