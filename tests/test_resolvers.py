"""
Tests for the name/ID resolvers and ``validate_exactly_one``.

Each resolver takes exactly one of a name or an ID. The ID path validates the ID
and sends no request; the name path sends one search and raises ``IRPAPIError``
unless exactly one record matches. ``resolve_analysis_id(exposure_id=...)``
first looks up the EDM name, because Search Analyses has no ``exposureId``
filter (probe ``i1_name_id_filters``, run 2026-12-11).

Every manager here is real and sits over one ``FakeClient``, so the tests pin
the filters sent and the number of requests.
"""

from types import SimpleNamespace

import pytest

from irp_integration.analysis import AnalysisManager
from irp_integration.edm import EDMManager
from irp_integration.exceptions import IRPAPIError, IRPValidationError
from irp_integration.portfolio import PortfolioManager
from irp_integration.validators import validate_exactly_one

from conftest import FakeClient, FakeResponse

# Invented names. This file ships in the sdist, so a real name here is published.
EDM_NAME = "example edm"
PORTFOLIO_NAME = "example portfolio"
ANALYSIS_NAME = "example analysis"


def make_irp(responses=None):
    """Build real EDM, portfolio and analysis managers over one FakeClient."""
    client = FakeClient(responses)
    irp = SimpleNamespace(client=client)
    irp.edm = EDMManager(irp)
    irp.portfolio = PortfolioManager(irp)
    irp.analysis = AnalysisManager(irp)
    return irp, client


def ok(body):
    return FakeResponse(200, json_body=body)


# --- validate_exactly_one -----------------------------------------------------

@pytest.mark.parametrize("first, second, given", [("a", 1, "both"), (None, None, "neither")])
def test_validate_exactly_one_names_both_parameters(first, second, given):
    with pytest.raises(IRPValidationError, match=f"edm_name or exposure_id, got {given}"):
        validate_exactly_one(first, "edm_name", second, "exposure_id")


@pytest.mark.parametrize("first, second", [("a", None), (None, 1), ("", None), (None, 0)])
def test_validate_exactly_one_counts_only_none_as_missing(first, second):
    validate_exactly_one(first, "edm_name", second, "exposure_id")


# --- both or neither, every resolver -------------------------------------------

RESOLVERS = [
    ("edm", "resolve_exposure_id", {}, "edm_name", "exposure_id", EDM_NAME),
    ("portfolio", "resolve_portfolio_id", {"exposure_id": 5}, "portfolio_name", "portfolio_id", PORTFOLIO_NAME),
    ("analysis", "resolve_analysis_id", {"exposure_id": 5}, "analysis_name", "analysis_id", ANALYSIS_NAME),
]


@pytest.mark.parametrize("manager, method, extra, name_param, id_param, name", RESOLVERS)
@pytest.mark.parametrize("both", [True, False])
def test_both_or_neither_raises_before_any_request(manager, method, extra, name_param, id_param, name, both):
    irp, client = make_irp()
    kwargs = {name_param: name, id_param: 7} if both else {}

    with pytest.raises(IRPValidationError, match=f"{name_param} or {id_param}"):
        getattr(getattr(irp, manager), method)(**extra, **kwargs)
    assert client.calls == []


@pytest.mark.parametrize("manager, method, extra, name_param, id_param, name", RESOLVERS)
def test_identifiers_are_keyword_only(manager, method, extra, name_param, id_param, name):
    irp, _ = make_irp()
    with pytest.raises(TypeError):
        getattr(getattr(irp, manager), method)(name)


# --- EDMManager.resolve_exposure_id / get_edm_by_id ---------------------------

def test_exposure_id_path_sends_no_request():
    irp, client = make_irp()
    assert irp.edm.resolve_exposure_id(exposure_id=42) == 42
    assert client.calls == []


def test_exposure_id_path_rejects_a_non_positive_id():
    irp, _ = make_irp()
    with pytest.raises(IRPValidationError, match="exposure_id must be positive"):
        irp.edm.resolve_exposure_id(exposure_id=0)


def test_edm_name_path_searches_by_exposure_name():
    irp, client = make_irp([ok([{'exposureId': 42, 'exposureName': EDM_NAME}])])
    assert irp.edm.resolve_exposure_id(edm_name=EDM_NAME) == 42
    assert client.calls[0]['params']['filter'] == f'exposureName="{EDM_NAME}"'


@pytest.mark.parametrize("matches", [[], [{'exposureId': 1}, {'exposureId': 2}]])
def test_edm_name_path_needs_exactly_one_match(matches):
    irp, _ = make_irp([ok(matches)])
    with pytest.raises(IRPAPIError, match=f"Expected 1 EDM with name '{EDM_NAME}', found {len(matches)}"):
        irp.edm.resolve_exposure_id(edm_name=EDM_NAME)


def test_get_edm_by_id_searches_by_exposure_id():
    record = {'exposureId': 42, 'exposureName': EDM_NAME}
    irp, client = make_irp([ok([record])])
    assert irp.edm.get_edm_by_id(42) == record
    assert client.calls[0]['params']['filter'] == "exposureId = 42"


@pytest.mark.parametrize("matches", [[], [{'exposureId': 42}, {'exposureId': 42}]])
def test_get_edm_by_id_needs_exactly_one_match(matches):
    irp, _ = make_irp([ok(matches)])
    with pytest.raises(IRPAPIError, match=f"exposure ID 42, found {len(matches)}"):
        irp.edm.get_edm_by_id(42)


# --- PortfolioManager.resolve_portfolio_id ------------------------------------

def test_portfolio_id_path_sends_no_request():
    irp, client = make_irp()
    assert irp.portfolio.resolve_portfolio_id(exposure_id=5, portfolio_id=3) == 3
    assert client.calls == []


def test_portfolio_name_path_searches_within_the_edm():
    irp, client = make_irp([ok([{'portfolioId': 3}])])
    assert irp.portfolio.resolve_portfolio_id(exposure_id=5, portfolio_name=PORTFOLIO_NAME) == 3
    assert client.calls[0]['path'] == '/platform/riskdata/v1/exposures/5/portfolios'
    assert client.calls[0]['params']['filter'] == f'portfolioName="{PORTFOLIO_NAME}"'


@pytest.mark.parametrize("matches", [[], [{'portfolioId': 3}, {'portfolioId': 4}]])
def test_portfolio_name_path_needs_exactly_one_match(matches):
    irp, _ = make_irp([ok(matches)])
    with pytest.raises(IRPAPIError, match=f"'{PORTFOLIO_NAME}' in exposure ID 5, found {len(matches)}"):
        irp.portfolio.resolve_portfolio_id(exposure_id=5, portfolio_name=PORTFOLIO_NAME)


# --- AnalysisManager.resolve_analysis_id --------------------------------------

def test_analysis_id_path_sends_no_request():
    irp, client = make_irp()
    assert irp.analysis.resolve_analysis_id(analysis_id=9) == 9
    assert client.calls == []


@pytest.mark.parametrize("edm", [{"edm_name": EDM_NAME}, {"exposure_id": 5}])
def test_analysis_id_with_an_edm_argument_raises(edm):
    irp, client = make_irp()
    with pytest.raises(IRPValidationError, match="pass analysis_id alone"):
        irp.analysis.resolve_analysis_id(analysis_id=9, **edm)
    assert client.calls == []


@pytest.mark.parametrize("edm, given", [({}, "neither"), ({"edm_name": EDM_NAME, "exposure_id": 5}, "both")])
def test_analysis_name_needs_exactly_one_edm_argument(edm, given):
    irp, client = make_irp()
    with pytest.raises(IRPValidationError, match=f"edm_name or exposure_id, got {given}"):
        irp.analysis.resolve_analysis_id(analysis_name=ANALYSIS_NAME, **edm)
    assert client.calls == []


def test_analysis_name_with_edm_name_sends_one_search():
    irp, client = make_irp([ok([{'analysisId': 9}])])
    assert irp.analysis.resolve_analysis_id(analysis_name=ANALYSIS_NAME, edm_name=EDM_NAME) == 9
    assert [call['params']['filter'] for call in client.calls] == [
        f'analysisName = "{ANALYSIS_NAME}" AND exposureName = "{EDM_NAME}"',
    ]


def test_analysis_name_with_exposure_id_looks_up_the_edm_name_first():
    irp, client = make_irp([
        ok([{'exposureId': 5, 'exposureName': EDM_NAME}]),
        ok([{'analysisId': 9}]),
    ])
    assert irp.analysis.resolve_analysis_id(analysis_name=ANALYSIS_NAME, exposure_id=5) == 9
    assert [call['params']['filter'] for call in client.calls] == [
        "exposureId = 5",
        f'analysisName = "{ANALYSIS_NAME}" AND exposureName = "{EDM_NAME}"',
    ], "Search Analyses rejects exposureId, so the EDM name is fetched first"


@pytest.mark.parametrize("matches, message", [
    ([], "not found"),
    ([{'analysisId': 9}, {'analysisId': 10}], "Multiple analyses"),
])
def test_analysis_name_path_needs_exactly_one_match(matches, message):
    irp, _ = make_irp([ok(matches)])
    with pytest.raises(IRPAPIError, match=message):
        irp.analysis.resolve_analysis_id(analysis_name=ANALYSIS_NAME, edm_name=EDM_NAME)
