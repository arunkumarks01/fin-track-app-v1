-- 0029_paper_intraday_monitor — track which 1m bars have been processed per open position.
-- Never edit an applied migration; add a new one.

ALTER TABLE app.paper_orders
    ADD COLUMN intraday_checked_ts timestamptz;
