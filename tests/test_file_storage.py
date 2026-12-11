import sqlite3

import pytest
from soil.data import Path, Sample, SampleTree, Value
from soil.encoding.json import JsonEncoding
from soil.storage import InMemoryStorage

from soil_sqlite import (
    FileValueTypes,
    InvalidValueError,
    SQLiteFileStorage,
    SQLiteStorage,
)

from .conftest import sample, sampleTree, time

LARGE = bytes(range(256)) * 8  # 2048 bytes


def p(*components: str) -> Path:
    return Path(components)


@pytest.fixture
def location(tmp_path):
    return tmp_path / "db.sqlite", tmp_path / "files"


def make(location, errors, fileTypes=FileValueTypes.DATA, **kwargs) -> SQLiteFileStorage:
    path, directory = location
    return SQLiteFileStorage(path, directory, fileTypes=fileTypes, minimumFileSize=1000, errorHandler=errors.append, **kwargs)


def storedTypes(location) -> list[int]:
    with sqlite3.connect(location[0]) as connection:
        return [row[0] for row in connection.execute('SELECT type FROM "values" ORDER BY id, time')]


def files(location) -> list[str]:
    return sorted(f.name for f in location[1].iterdir())


async def test_large_data_is_stored_in_a_file(location, errors):
    storage = make(location, errors)
    storage.accept(SampleTree([sample(LARGE, 1)]), p("big"))
    storage.accept(SampleTree([sample(b"small", 1)]), p("small"))
    assert len(files(location)) == 1
    assert (location[1] / files(location)[0]).read_bytes() == LARGE
    assert sorted(storedTypes(location)) == [4, 104]
    assert await storage.currentValue(p("big")) == Value(LARGE)
    assert await storage.currentValue(p("small")) == Value(b"small")
    assert errors == []


@pytest.mark.parametrize("encoding", [None, JsonEncoding()], ids=["binary", "json"])
async def test_selected_types_are_stored_in_files(location, errors, encoding):
    storage = make(location, errors, FileValueTypes.ALL, encoding=encoding)
    values = {
        "data": Value(LARGE),
        "string": Value("x" * 2000),
        "path": Value(Path(["a" * 600, "b" * 600])),
        "list": Value([Value("y" * 1500)]),
        "map": Value({"k": Value(LARGE)}),
        "int": Value(5),
    }
    for name, value in values.items():
        storage.accept(SampleTree([Sample(value, time(1))]), p(name))
    assert len(files(location)) == 5
    for name, value in values.items():
        assert await storage.currentValue(p(name)) == value
    assert errors == []


async def test_unselected_types_stay_in_database(location, errors):
    storage = make(location, errors, FileValueTypes.DATA)
    storage.accept(SampleTree([sample("x" * 2000, 1)]), p("s"))
    assert files(location) == []
    assert storedTypes(location) == [3]
    assert await storage.currentValue(p("s")) == Value("x" * 2000)


async def test_files_remain_readable_after_changing_types(location, errors):
    with make(location, errors, FileValueTypes.DATA) as storage:
        storage.accept(SampleTree([sample(LARGE, 1)]), p("a"))
    with make(location, errors, FileValueTypes.STRING) as storage:
        assert await storage.currentValue(p("a")) == Value(LARGE)
        # Replacing the value removes the file, even if the type is no longer selected
        storage.accept(SampleTree([sample(5, 1)]), p("a"))
        assert files(location) == []
    assert errors == []


@pytest.mark.parametrize("start,end,depth,limit", [(None, None, None, None), (None, 3.5, 1, 1), (1.0, 4.0, 1, None), (4.0, 1.0, None, 2)])
async def test_same_results_as_in_memory(location, errors, start, end, depth, limit):
    storage = make(location, errors, FileValueTypes.ALL).storage(p("sub"))
    reference = InMemoryStorage()
    storage.accept(sampleTree(), p("root"))
    reference.root.findOrCreateNode(p("root")).save(sampleTree())
    s = None if start is None else time(start)
    e = None if end is None else time(end)
    for path in [p(), p("root"), p("root", "a")]:
        expected = await reference.tree(path, s, e, depth, limit)
        assert (await storage.tree(path, s, e, depth, limit)).isEqualTo(expected)
    await reference.shutdown()


async def test_replace_and_delete_remove_files(location, errors):
    storage = make(location, errors)
    storage.accept(SampleTree([sample(LARGE, 1)]), p("a"))
    storage.accept(SampleTree([sample(LARGE + b"1", 1)]), p("a"))
    assert len(files(location)) == 1
    storage.accept(SampleTree([sample(LARGE, 2), sample(LARGE, 3)]), p("b"))
    assert len(files(location)) == 3
    storage.delete(p("b"), start=time(2))
    assert len(files(location)) == 2
    storage.delete(p("a"), count=1)
    storage.delete(p("b"))
    assert files(location) == []
    assert errors == []


def test_rolled_back_batch(location, errors):
    storage = make(location, errors)
    storage.accept(SampleTree([sample(LARGE, 1)]), p("keep"))
    before = files(location)
    with pytest.raises(RuntimeError), storage.batch():
        storage.accept(SampleTree([sample(LARGE, 1)]), p("new"))
        storage.accept(SampleTree([sample(LARGE + b"x", 1)]), p("keep"))
        storage.delete(p("keep"))
        assert len(files(location)) == 3
        raise RuntimeError("stop")
    assert files(location) == before
    assert storage.treeSync(p("keep")).samples[0].value == Value(LARGE)
    assert errors == []


def test_failed_write_in_batch_removes_only_its_files(location, errors):
    class Failing:
        def encodeValueContent(self, value):
            if value.listValue and value.listValue[0] == Value("fail"):
                raise ValueError("fail")
            return JsonEncoding().encodeValueContent(value)

        def decodeValueContent(self, data, valueType):
            return JsonEncoding().decodeValueContent(data, valueType)

    storage = make(location, errors, FileValueTypes.DATA, encoding=Failing())
    with storage.batch():
        storage.accept(SampleTree([sample(LARGE, 1)]), p("a"))
        # The file of the first sample is written before the second one fails
        storage.accept(SampleTree([sample(LARGE, 1), sample([Value("fail")], 2)], {}), p("b"))
        storage.accept(SampleTree([sample(LARGE, 1)]), p("c"))
    assert len(errors) == 1
    assert len(files(location)) == 2
    assert set(storage.treeSync().children) == {"a", "c"}


def test_persistence_and_unreferenced_files(location, errors):
    with make(location, errors) as storage:
        storage.accept(SampleTree([sample(LARGE, 1)]), p("a"))
    (location[1] / "orphan").write_bytes(b"x")
    with make(location, errors) as storage:
        assert storage.treeSync(p("a")).samples[0].value == Value(LARGE)
        assert len(files(location)) == 2
        assert storage.removeUnreferencedFiles() == 1
        assert len(files(location)) == 1
        assert storage.treeSync(p("a")).samples[0].value == Value(LARGE)
    assert errors == []


def test_unreferenced_files_of_a_batch_are_kept(location, errors):
    storage = make(location, errors)
    with storage.batch():
        storage.accept(SampleTree([sample(LARGE, 1)]), p("a"))
        assert storage.removeUnreferencedFiles() == 0
    assert len(files(location)) == 1


def test_missing_file_is_reported(location, errors):
    storage = make(location, errors)
    storage.accept(SampleTree([sample(LARGE, 1)]), p("a"))
    (location[1] / files(location)[0]).unlink()
    assert storage.treeSync(p("a")).isEmpty
    assert len(errors) == 1


def test_storage_without_directory_reports_files(location, errors):
    with make(location, errors) as storage:
        storage.accept(SampleTree([sample(LARGE, 1)]), p("a"))
    reported: list[Exception] = []
    with SQLiteStorage(location[0], errorHandler=reported.append) as storage:
        assert storage.treeSync(p("a")).isEmpty
    assert len(reported) == 1 and isinstance(reported[0], InvalidValueError)
