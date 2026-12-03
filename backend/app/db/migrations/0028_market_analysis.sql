-- Separate observations: never promote on-demand/provisional bars into finalized history.
CREATE TABLE app.market_analysis_observations (
    symbol text NOT NULL,
    timeframe text NOT NULL CHECK (timeframe IN ('1m','D')),
    ts timestamptz NOT NULL,
    observed_at timestamptz NOT NULL,
    open bigint NOT NULL CHECK (open > 0),
    high bigint NOT NULL,
    low bigint NOT NULL CHECK (low > 0),
    close bigint NOT NULL,
    volume bigint NOT NULL CHECK (volume >= 0),
    CHECK (low <= open AND open <= high AND low <= close AND close <= high),
    PRIMARY KEY (symbol,timeframe,ts)
);
-- Latest observations only; immutable reports below preserve what each analysis actually saw.
CREATE TABLE app.market_analysis_snapshots (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol text NOT NULL,
    mode text NOT NULL CHECK (mode IN ('intraday','swing','positional')),
    as_of timestamptz NOT NULL,
    generated_at timestamptz NOT NULL,
    report jsonb NOT NULL
);
CREATE INDEX market_analysis_history_idx
    ON app.market_analysis_snapshots(symbol,mode,as_of DESC,id DESC);

-- The same session-anchored SQL bucket convention as app.intraday_bars().
-- Historical input is minute-grain, filtered BEFORE aggregation, so an as-of query
-- cannot accidentally consume the later minutes of a derived candle.
CREATE FUNCTION app.market_analysis_minutes(
    p_symbol text,p_from timestamptz,p_as_of timestamptz,p_live boolean,p_width interval)
RETURNS TABLE(t timestamptz,open bigint,high bigint,low bigint,close bigint,
              volume bigint,minutes bigint,session_open timestamptz,last_input_at timestamptz)
LANGUAGE sql STABLE AS $$
 WITH candidates AS (
   SELECT m.ts,m.open::bigint,m.high::bigint,m.low::bigint,m.close::bigint,
          m.volume,0 AS priority
   FROM app.ohlcv_1m m JOIN app.instrument_ids i USING(sid)
   WHERE i.symbol=p_symbol AND m.ts>=p_from AND m.ts+interval '1 minute'<=p_as_of
   UNION ALL
   SELECT o.ts,o.open,o.high,o.low,o.close,o.volume,1
   FROM app.market_analysis_observations o
   WHERE o.symbol=p_symbol AND o.timeframe='1m' AND o.ts>=p_from AND o.ts<p_as_of
     AND o.observed_at<=p_as_of
     AND (p_live OR o.ts+interval '1 minute'<=p_as_of)
 ), selected AS (
   SELECT DISTINCT ON(ts) * FROM candidates ORDER BY ts,priority ASC
 ), anchored AS (
   SELECT m.*,s.session_open AS actual_open,
          coalesce(s.session_open,
             min(m.ts) OVER(PARTITION BY (m.ts AT TIME ZONE 'Asia/Kolkata')::date)) AS anchor
   FROM selected m LEFT JOIN app.exchange_sessions s
     ON s.exchange=split_part(p_symbol,':',1)
     AND s.session_date=(m.ts AT TIME ZONE 'Asia/Kolkata')::date
 )
 SELECT time_bucket(p_width,ts,'Asia/Kolkata',anchor),
        first(open,ts),max(high),min(low),last(close,ts),sum(volume)::bigint,
        count(*),min(actual_open),max(ts)
 FROM anchored GROUP BY 1 ORDER BY 1
$$;
