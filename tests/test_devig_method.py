"""``devig_method`` goes out on every call that returns +EV rows, and on no other."""

import inspect
from typing import get_args
from urllib.parse import parse_qs, urlsplit

import pytest

from sharpapi import AsyncSharpAPI, DevigMethod, SharpAPI


@pytest.mark.parametrize("method", get_args(DevigMethod))
def test_ev_get_sends_the_method(call, api, method):
    call("ev.get", devig_method=method)
    assert api.requests[-1].url.params["devig_method"] == method
    call("ev.get")
    assert "devig_method" not in api.requests[-1].url.params


def test_the_streams_with_ev_rows_send_the_method():
    stream = SharpAPI("sk_test").stream
    for open_stream in (stream.opportunities, stream.all):
        query = parse_qs(urlsplit(open_stream(devig_method="worst_case")._url).query)
        assert query["devig_method"] == ["worst_case"]
        assert "devig_method" not in open_stream()._url


def test_only_calls_with_ev_rows_take_it():
    # On other calls the API does not use it, so the SDK must not offer it there.
    def takes(client) -> set[str]:
        return {
            f"{resource}.{name}"
            for resource, value in vars(client).items()
            if not resource.startswith("_")
            for name, method in inspect.getmembers(value, inspect.ismethod)
            if not name.startswith("_") and "devig_method" in inspect.signature(method).parameters
        }

    assert takes(AsyncSharpAPI("sk_test")) == {"ev.get"}
    assert takes(SharpAPI("sk_test")) == {"ev.get", "stream.opportunities", "stream.all"}
