"""Download and catalog against a stubbed network."""

from __future__ import annotations

import email.message
import gzip
import io
import json
import urllib.error
import urllib.parse
import urllib.request

import pytest

from fairness_ledger import edgar
from fairness_ledger.catalog import build_catalog
from fairness_ledger.edgar import FetchError, SecClient, user_agent_from_env
from fairness_ledger.market import fetch_dgs10, load_dgs10

URL = "https://www.sec.gov/x"


class Response(io.BytesIO):
    def __init__(self, body: bytes, encoding: str = "") -> None:
        super().__init__(body)
        self.headers = {"Content-Encoding": encoding}


def http_error(url: str, status: int, reason: str) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, status, reason, email.message.Message(), None)


@pytest.fixture
def network(monkeypatch):
    """Replace the network by ``answer(url)``; returns the list of requested addresses."""
    requested: list[str] = []

    def install(answer):
        def urlopen(request, timeout=0):
            requested.append(request.full_url)
            result = answer(request.full_url)
            if isinstance(result, Exception):
                raise result
            return result if isinstance(result, Response) else Response(result)

        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(edgar.time, "sleep", lambda seconds: None)
        return requested

    return install


def client(tmp_path) -> SecClient:
    return SecClient(tmp_path, user_agent="test test@example.org")


def test_passing_failures_are_tried_again(tmp_path, network):
    answers = iter(
        [
            http_error(URL, 503, "Service Unavailable"),
            urllib.error.URLError("no route to host"),
            TimeoutError("timed out"),
            Response(gzip.compress(b"body"), "gzip"),
        ]
    )
    requested = network(lambda url: next(answers))
    assert client(tmp_path)._download(URL) == b"body"
    assert len(requested) == 4


def test_a_permanent_status_is_named_and_not_tried_again(tmp_path, network):
    requested = network(lambda url: http_error(url, 404, "Not Found"))
    with pytest.raises(FetchError, match=r"^HTTP 404 Not Found for https://www\.sec\.gov/x$"):
        client(tmp_path)._download(URL)
    assert len(requested) == 1


def test_giving_up_names_the_last_failure(tmp_path, network):
    requested = network(lambda url: http_error(url, 429, "Too Many Requests"))
    with pytest.raises(FetchError, match="after 3 attempts: HTTP Error 429: Too Many Requests"):
        client(tmp_path)._download(URL, attempts=3)
    assert len(requested) == 3


def test_a_response_that_is_no_json_is_not_stored(tmp_path, network):
    network(lambda url: b"<html>please come back later</html>")
    with pytest.raises(FetchError, match="failed validation"):
        client(tmp_path).submissions(7)
    assert not list(tmp_path.rglob("*.gz"))


def test_user_agent_needs_a_contact(monkeypatch):
    monkeypatch.setenv("SEC_USER_AGENT", "my script")
    with pytest.raises(RuntimeError, match="'my script' and contains no e-mail address"):
        user_agent_from_env()


FILER = {"0000000001": "ALPHA CORP", "0000000002": "BETA INC"}


def sec(url: str):
    """Two merger proxies; the company record of the second filer does not exist."""
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    if url.startswith(edgar.EFTS_URL):
        hits = [
            {
                "_id": f"{cik}-20-000001:proxy.htm",
                "_source": {
                    "form": "DEFM14A",
                    "file_type": "DEFM14A",
                    "file_date": "2020-03-02",
                    "ciks": [cik],
                    "display_names": [f"{name}  (CIK {cik})"],
                    "sics": ["7372"],
                },
            }
            for cik, name in FILER.items()
        ]
        assert query["startdt"] == ["2020-01-01"]
        return json.dumps({"hits": {"total": {"value": len(hits)}, "hits": hits}}).encode()
    if url.endswith("CIK0000000001.json"):
        record = {"name": "Alpha Holdings", "sic": "3674", "sicDescription": "Semiconductors"}
        return json.dumps({**record, "tickers": ["ALPH"], "filings": {"recent": {}}}).encode()
    if "submissions" in url:
        return http_error(url, 404, "Not Found")
    name = "Alpha Corp" if "/1/" in url else "Beta Inc"
    listed = f"{name} common stock is listed on the Nasdaq under the symbol \u201c{name[:4].upper()}\u201d."
    filler = "".join(f"<p>{name} paragraph {i} about the merger.</p>" for i in range(60))
    return f"<html><body><p>{listed}</p>{filler}</body></html>".encode()


def test_catalog_is_built_and_missing_company_records_are_reported(tmp_path, network, capsys):
    requested = network(sec)
    stages = []
    deals = build_catalog(
        client(tmp_path),
        [2020],
        workers=1,
        progress=lambda stage, done, total: stages.append(stage),
    )
    filings = {f.cik: f for d in deals for f in d.filings}
    assert len(deals) == 2
    alpha, beta = (filings[cik] for cik in FILER)
    assert (alpha.current_name, alpha.sic_description) == ("Alpha Holdings", "Semiconductors")
    assert (alpha.tickers, alpha.symbol) == (("ALPH",), "ALPH")
    assert (beta.company, beta.tickers, beta.symbol) == ("BETA INC", (), "BETA")
    assert {"search 2020", "company metadata", "download"} <= set(stages)
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("warning: no company record for 1 of 2 companies")
    assert "First: CIK 0000000002, HTTP 404 Not Found for" in captured.err
    before = len(requested)
    build_catalog(client(tmp_path), [2020], workers=1)
    assert len(requested) == before + 1  # only the missing record is asked for again


def test_other_errors_are_not_taken_for_a_missing_record(tmp_path, network, monkeypatch):
    network(sec)
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    monkeypatch.setattr(SecClient, "discover", lambda self, *args, **kwargs: HITS)
    with pytest.raises(RuntimeError, match="Set SEC_USER_AGENT"):
        build_catalog(SecClient(tmp_path), [2020], download=False, workers=1)


HITS = [
    edgar.Hit("1-20-1", "p.htm", "DEFM14A", "DEFM14A", "2020-03-02", ("1",), ("A (CIK 1)",), ("1",))
]


def test_treasury_yields_are_stored_without_holidays(tmp_path, network):
    network(lambda url: b"observation_date,DGS10\n2020-01-01,.\n2020-01-02,1.88\n2020-01-03,1.80\n")
    path = fetch_dgs10(tmp_path / "dgs10.csv")
    assert path.read_text(encoding="utf-8") == "date,dgs10\n2020-01-02,1.88\n2020-01-03,1.8\n"
    assert load_dgs10(path).iloc[-1] == 1.80
