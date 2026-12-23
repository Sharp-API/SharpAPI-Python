"""``response.pagination``, and the ``cursor=`` that reads the next page."""

import inspect

import httpx
import pytest
from conftest import recorded

from sharpapi import AsyncSharpAPI, Pagination, SharpAPI

# The calls whose answers carry a ``next_cursor``.
CURSOR_CALLS = ("odds.get", "events.list", "ev.get")


def test_pagination_reaches_the_caller(call):
    page = call("odds.get", limit=7).pagination
    assert page == Pagination(
        limit=7, offset=0, count=7, has_more=True, next_offset=7, next_cursor="ZXhhbXBsZS1jdXJzb3I"
    )
    assert page.total is None and page.warning is None


@pytest.mark.parametrize(
    ("method", "answer"),
    [
        ("odds.best", "odds_best"),
        ("ev.get", "ev"),
        ("arbitrage.get", "arbitrage"),
        ("middles.get", "middles"),
        ("low_hold.get", "low_hold"),
        ("events.list", "events"),
    ],
)
def test_each_list_says_how_long_it_is(call, method, answer):
    page = call(method).pagination
    sent = recorded(answer)["pagination"]
    assert page.total == sent["total"] > page.count
    assert (page.has_more, page.next_offset) == (True, sent["next_offset"])


def test_a_grouped_answer_counts_events_not_rows(call):
    page = call("odds.get", group_by="event", limit=2).pagination
    assert (page.count, page.total) == (2, 39)


def test_an_answer_without_pages_has_no_pagination(call):
    assert call("sports.list").pagination is None


def test_the_server_can_say_that_it_changed_the_request(call, api):
    answer = recorded("odds")
    warning = "limit capped at 200"
    api.answers["odds"] = {**answer, "pagination": {**answer["pagination"], "warning": warning}}
    assert call("odds.get", limit=500).pagination.warning == warning


@pytest.mark.parametrize("method", CURSOR_CALLS)
def test_cursor_is_sent_as_given(call, api, method):
    call(method, limit=200, cursor="ZXhhbXBsZS1jdXJzb3I")
    call(method)
    assert dict(api.requests[0].url.params) == {"limit": "200", "cursor": "ZXhhbXBsZS1jdXJzb3I"}
    assert "cursor" not in api.requests[1].url.params


def test_only_the_calls_with_a_cursor_offer_one():
    """The others page by ``offset``: a cursor there would be ignored without a word."""
    for client in (SharpAPI("sk_test"), AsyncSharpAPI("sk_test")):
        offered = {
            f"{resource}.{name}"
            for resource, value in vars(client).items()
            if not resource.startswith("_") and resource != "stream"
            for name, method in inspect.getmembers(value, inspect.ismethod)
            if "cursor" in inspect.signature(method).parameters
        }
        assert offered == set(CURSOR_CALLS)


def test_a_loop_over_the_cursor_reads_every_page_once():
    rows = recorded("odds")["data"]
    # Cursor of the request: the rows it answers with, and the cursor it sends back.
    pages = {
        None: (rows[:3], "after-3"),
        "after-3": (rows[3:6], "after-6"),
        "after-6": (rows[6:], None),
    }

    def answer(request: httpx.Request) -> httpx.Response:
        data, following = pages[request.url.params.get("cursor")]
        paging = {"limit": 3, "offset": 0, "count": len(data), "has_more": following is not None}
        if following:
            paging["next_cursor"] = following
        return httpx.Response(200, json={"data": data, "pagination": paging})

    client = SharpAPI("sk_test")
    client._http = httpx.Client(
        base_url=client._http.base_url, transport=httpx.MockTransport(answer)
    )
    seen, cursor = [], None
    while True:
        page = client.odds.get(limit=3, cursor=cursor)
        seen += [row.id for row in page.data]
        if not page.pagination or not page.pagination.has_more:
            break
        cursor = page.pagination.next_cursor
    assert seen == [row["id"] for row in rows]
