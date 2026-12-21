import os

import pytest

from src.storage.graph_store import GraphStore


@pytest.fixture
def store():
    if os.getenv("MEMORYMESH_TEST_DISPOSABLE") != "yes":
        pytest.skip("Disposable Neo4j not enabled")
    graph = GraphStore(sandbox="test")
    try:
        graph.setup()
        yield graph
    finally:
        try:
            graph.reset_graph()
        finally:
            graph.close()
