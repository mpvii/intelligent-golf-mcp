from __future__ import annotations

import pytest

from intelligent_golf_mcp import config


def test_bare_subdomain_becomes_an_ig_host(monkeypatch):
    monkeypatch.setenv("IG_CLUB", "myclub")
    assert config.base_url() == "https://myclub.intelligentgolf.co.uk"
    assert config.host() == "myclub.intelligentgolf.co.uk"
    assert config.site_name() == "myclub"


def test_full_host_and_url_are_accepted(monkeypatch):
    monkeypatch.setenv("IG_CLUB", "club.example.com")
    assert config.base_url() == "https://club.example.com"
    monkeypatch.setenv("IG_CLUB", "https://club.example.com/")
    assert config.base_url() == "https://club.example.com"


def test_explicit_club_wins_over_the_environment(monkeypatch):
    monkeypatch.setenv("IG_CLUB", "wrong")
    assert config.host("right") == "right.intelligentgolf.co.uk"


def test_site_name_keeps_custom_hosts_whole(monkeypatch):
    monkeypatch.setenv("IG_CLUB", "club.example.com")
    assert config.site_name() == "club.example.com"


def test_no_club_is_a_clear_error(monkeypatch):
    monkeypatch.delenv("IG_CLUB", raising=False)
    with pytest.raises(config.ConfigError, match="IG_CLUB"):
        config.base_url()
