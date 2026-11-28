import pytest

from make_test_library import build


@pytest.fixture
def library(tmp_path):
    root = tmp_path / "music"
    build(root, 12, tracks_per_album=4, covers=True)
    return root
