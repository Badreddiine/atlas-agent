import pytest

from database.db import connect
from database.seed import seed


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "test.db"
    seed(path)
    return path


@pytest.fixture
def conn(db_path):
    connection = connect(db_path)
    yield connection
    connection.close()
