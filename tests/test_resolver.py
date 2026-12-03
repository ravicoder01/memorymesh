from src.ingestion.resolver import resolve_name

KNOWN = ["server_a", "server_b", "team_platform", "ci_pipeline", "payments_db", "orders_db"]


def test_exact_name_is_kept():
    assert resolve_name("server_a", KNOWN) == "server_a"


def test_word_order_does_not_matter():
    assert resolve_name("platform_team", KNOWN) == "team_platform"


def test_short_name_maps_to_full_name():
    assert resolve_name("ci", KNOWN) == "ci_pipeline"


def test_small_typo_is_fixed():
    assert resolve_name("payment_db", KNOWN) == "payments_db"


def test_different_identifier_is_never_merged():
    assert resolve_name("server_c", KNOWN) == "server_c"


def test_ambiguous_name_is_not_guessed():
    # 'db' fits both payments_db and orders_db, so we must not guess
    assert resolve_name("db", KNOWN) == "db"


def test_brand_new_name_is_kept():
    assert resolve_name("redis_cache", KNOWN) == "redis_cache"


def test_none_context_stays_none():
    assert resolve_name(None, KNOWN) is None