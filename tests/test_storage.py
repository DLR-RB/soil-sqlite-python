import math
import sqlite3
import threading

import pytest
from soil.data import Path, Sample, SampleTree, Value
from soil.encoding.json import CompactJsonEncoding, JsonEncoding
from soil.storage import InMemoryStorage

from soil.sqlite import (
    InvalidValueError,
    SQLiteError,
    SQLiteLockingMode,
    SQLiteStorage,
    SQLiteStorageError,
    UnsupportedSchemaVersionError,
)

from .conftest import sample, sampleTree, time


def p(*components: str) -> Path:
    return Path(components)


def makeStorages(handler, proxy: bool = False):
    root = SQLiteStorage(errorHandler=handler)
    # Data outside of the proxy must not be visible
    root.accept(SampleTree([sample(0, 1)]), p("x"))
    root.accept(SampleTree([sample(0, 1)]), p("other", "root"))
    storage = root.storage(p("x", "y")) if proxy else root.storage(p("other"))
    reference = InMemoryStorage()
    storage.accept(sampleTree(), p("root"))
    reference.root.findOrCreateNode(p("root")).save(sampleTree())
    return storage, reference


@pytest.mark.parametrize("proxy", [False, True])
@pytest.mark.parametrize(
    "start,end,depth,limit",
    [
        (None, None, None, None),
        (None, None, None, 2),
        (None, None, 0, None),
        (None, 3.0, 0, 1),
        (None, 3.5, None, 2),
        (None, 3.5, 1, 1),
        (1.0, None, None, 2),
        (1.0, 4.0, 1, None),
        (1.0, 4.0, 1, 0),
        (4.0, 1.0, None, 2),
        (4.0, 1.0, 0, None),
        (2.0, 2.0, None, None),
    ],
)
async def test_same_results_as_in_memory(handler, errors, proxy, start, end, depth, limit):
    storage, reference = makeStorages(handler, proxy)
    s = None if start is None else time(start)
    e = None if end is None else time(end)
    for path in [p(), p("root"), p("root", "a"), p("root", "c"), p("missing")]:
        expected = await reference.tree(path, s, e, depth, limit)
        result = await storage.tree(path, s, e, depth, limit)
        assert result.isEqualTo(expected), f"{path}:\n{result}\n!=\n{expected}"
    assert errors == []


@pytest.mark.parametrize("proxy", [False, True])
@pytest.mark.parametrize(
    "start,end,depth,count",
    [
        (None, None, 0, None),
        (None, 3.0, 0, None),
        (None, None, None, None),
        (2.0, 4.0, None, None),
        (None, None, None, 1),
        (None, None, 1, 2),
        (1.0, None, None, 1),
        (4.0, 1.0, None, None),
        (4.0, 1.0, None, 1),
        (None, None, None, 0),
    ],
)
async def test_delete_same_as_in_memory(handler, errors, proxy, start, end, depth, count):
    storage, reference = makeStorages(handler, proxy)
    s = None if start is None else time(start)
    e = None if end is None else time(end)
    for path in [p("root"), p("root", "a")]:
        storage.delete(path, s, e, depth, count)
        await reference.delete(path, s, e, depth, count)
    expected = await reference.tree(p("root"))
    result = await storage.tree(p("root"))
    # Empty nodes are removed by the database
    assert _samples(result) == _samples(expected)
    assert errors == []
    await reference.shutdown()


def _samples(tree: SampleTree, prefix: tuple[str, ...] = ()) -> dict[tuple[str, ...], list[Sample]]:
    result: dict[tuple[str, ...], list[Sample]] = {}
    if tree.samples:
        result[prefix] = tree.samples
    for name, child in tree.children.items():
        result.update(_samples(child, prefix + (name,)))
    return result


async def test_deleted_subtrees_are_removed(handler, errors):
    storage = SQLiteStorage(errorHandler=handler)
    storage.accept(SampleTree([sample(1, 1)]), p("root", "a", "b"))
    storage.accept(SampleTree([sample(2, 1)]), p("root", "c"))
    storage.delete(p("root"), end=time(10))
    tree = await storage.tree()
    assert tree.totalNumberOfSamples == 0
    # Writing again after deleting works
    storage.accept(SampleTree([sample(1, 1)]), p("root", "a", "b"))
    assert await storage.currentValue(p("root", "a", "b")) == Value(1)
    assert errors == []


VALUES = [
    None,
    0, -1, 2**63 - 1, -(2**63),
    1.5, -0.0, float("inf"), float("nan"),
    "", "Hello 🌍", "a\0b",
    b"", b"\x00\x01\x02\xff",
    Path([]), Path(["a", "b/c", "d\\"]),
    [], [Value(-3), Value("x"), Value(None), Value([Value(2.0)])],
    {}, {"a": Value(Path(["x"])), "b": Value(b"\x01"), "c": Value({"d": Value(300)})},
    [Value(2**63 - 1), Value(-(2**63)), Value(float("inf")), Value(-float("inf")), Value(-0.0), Value(0.1)],
]


@pytest.mark.parametrize("encoding", [None, JsonEncoding(), CompactJsonEncoding()], ids=["binary", "json", "compact"])
@pytest.mark.parametrize("raw", VALUES, ids=repr)
async def test_value_round_trip(handler, errors, raw, encoding):
    storage = SQLiteStorage(encoding=encoding, errorHandler=handler)
    value = Value(raw)
    storage.accept(SampleTree([Sample(value, time(1))]), p("value"))
    result = await storage.currentValue(p("value"))
    assert result is not None
    assert result.type == value.type
    if isinstance(raw, float) and math.isnan(raw):
        assert result.doubleValue is not None and math.isnan(result.doubleValue)
    else:
        assert result == value
    assert errors == []


async def test_timestamps_are_preserved(handler, errors):
    storage = SQLiteStorage(errorHandler=handler)
    from soil.data import Timestamp
    now = Timestamp.current()
    storage.accept(SampleTree([Sample(Value(1), now)]), p("a"))
    result = await storage.sample(p("a"))
    assert result is not None
    assert result.timestamp == now
    old = Timestamp(1950, 6, 7, 8, 9, 10, 123456)
    storage.accept(SampleTree([Sample(Value(2), old)]), p("b"))
    result = await storage.sample(p("b"), old)
    assert result is not None and result.timestamp == old
    assert errors == []


async def test_same_timestamp_replaces(handler, errors):
    storage = SQLiteStorage(errorHandler=handler)
    storage.accept(SampleTree([sample(1, 1)]), p("a"))
    storage.accept(SampleTree([sample("two", 1)]), p("a"))
    assert [s.value for s in await storage.samples(p("a"))] == [Value("two")]
    assert errors == []


async def test_special_paths(handler, errors):
    storage = SQLiteStorage(errorHandler=handler)
    paths = [p("a/b"), p(""), p("a", ""), p("🌍", "ü"), p("with space", "'quote\"")]
    for i, path in enumerate(paths):
        storage.accept(SampleTree([sample(i, 1)]), path)
    for i, path in enumerate(paths):
        assert await storage.currentValue(path) == Value(i)
    assert errors == []


async def test_proxies(handler, errors):
    storage = SQLiteStorage(errorHandler=handler)
    app = storage.storage(p("app"))
    app.accept(SampleTree([sample(1, 1)]), p("a"))
    assert app.prefix == p("app")
    assert await storage.currentValue(p("app", "a")) == Value(1)
    assert await app.currentValue(p("a")) == Value(1)
    nested = app.storage(p("sub"))
    nested.accept(SampleTree([sample(2, 1)]), p("b"))
    assert await storage.currentValue(p("app", "sub", "b")) == Value(2)
    assert (await app.tree(p("missing"))).isEmpty
    assert errors == []


def test_ids_form_a_tree(tmp_path):
    path = tmp_path / "db.sqlite"
    with SQLiteStorage(path) as storage:
        storage.accept(SampleTree([sample(1, 1)]), p("a", "b"))
        storage.accept(SampleTree([sample(2, 1)]), p("a", "c"))
    with sqlite3.connect(path) as connection:
        ids = connection.execute("SELECT id, parent, name FROM ids ORDER BY id").fetchall()
        assert ids == [(1, 0, "a"), (2, 1, "b"), (3, 1, "c")]
        rows = connection.execute('SELECT id, time, type, value FROM "values" ORDER BY id').fetchall()
        # Seconds since 2001-01-01, 1970 + 1001 s
        assert rows == [(2, 1001 - 978307200.0, 1, 1), (3, 1001 - 978307200.0, 1, 2)]
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1


async def test_persistence_and_ids_after_reopen(tmp_path, handler, errors):
    path = tmp_path / "db.sqlite"
    with SQLiteStorage(path, errorHandler=handler) as storage:
        storage.accept(SampleTree([sample(1, 1)]), p("a", "b"))
    with SQLiteStorage(path, errorHandler=handler) as storage:
        assert await storage.currentValue(p("a", "b")) == Value(1)
        storage.accept(SampleTree([sample(2, 1)]), p("a", "c"))
        storage.accept(SampleTree([sample(3, 1)]), p("d"))
    with SQLiteStorage(path, errorHandler=handler) as storage:
        assert await storage.currentValue(p("a", "b")) == Value(1)
        assert await storage.currentValue(p("a", "c")) == Value(2)
        assert await storage.currentValue(p("d")) == Value(3)
    assert errors == []


def test_unsupported_schema(tmp_path):
    path = tmp_path / "db.sqlite"
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA user_version = 7")
    connection.close()
    with pytest.raises(UnsupportedSchemaVersionError):
        SQLiteStorage(path)


async def test_custom_encoding_is_used(handler, errors, tmp_path):
    class Prefixed:
        def __init__(self) -> None:
            self.json = JsonEncoding()

        def encodeValueContent(self, value):
            return b"custom" + self.json.encodeValueContent(value)

        def decodeValueContent(self, data, valueType):
            assert data.startswith(b"custom")
            return self.json.decodeValueContent(data[6:], valueType)

    path = tmp_path / "db.sqlite"
    with SQLiteStorage(path, encoding=Prefixed(), errorHandler=handler) as storage:
        storage.accept(SampleTree([sample([Value(1)], 1)]), p("l"))
        storage.accept(SampleTree([sample("text", 1)]), p("s"))
        assert await storage.currentValue(p("l")) == Value([Value(1)])
    with sqlite3.connect(path) as connection:
        blobs = [row[0] for row in connection.execute('SELECT value FROM "values" WHERE type = 6')]
        assert blobs and blobs[0].startswith(b"custom")
    assert errors == []


async def test_encoding_mismatch_is_reported(tmp_path):
    path = tmp_path / "db.sqlite"
    with SQLiteStorage(path, encoding=JsonEncoding()) as storage:
        storage.accept(SampleTree([sample([Value(1)], 1)]), p("l"))
    errors: list[Exception] = []
    with SQLiteStorage(path, errorHandler=errors.append) as storage:
        assert (await storage.tree(p("l"))).isEmpty
    assert len(errors) == 1


async def test_decoded_type_mismatch(tmp_path):
    class Wrong:
        def encodeValueContent(self, value):
            return b"x"

        def decodeValueContent(self, data, valueType):
            return Value(1)

    errors: list[Exception] = []
    storage = SQLiteStorage(encoding=Wrong(), errorHandler=errors.append)
    storage.accept(SampleTree([sample([Value(1)], 1)]), p("l"))
    assert (await storage.tree(p("l"))).isEmpty
    assert len(errors) == 1 and isinstance(errors[0], InvalidValueError)


def test_encoding_errors_are_reported():
    class Failing:
        def encodeValueContent(self, value):
            raise ValueError("no")

        def decodeValueContent(self, data, valueType):
            raise ValueError("no")

    errors: list[Exception] = []
    storage = SQLiteStorage(encoding=Failing(), errorHandler=errors.append)
    storage.accept(SampleTree([sample([Value(1)], 1), ]), p("l"))
    # The write is rolled back as a whole, including the node
    storage.accept(SampleTree([sample(5, 1)]), p("n"))
    assert len(errors) == 1
    assert storage.treeSync(p("l")).isEmpty
    assert storage.treeSync(p("n")).samples[0].value == Value(5)
    assert "l" not in storage.treeSync().children


async def test_usable_as_soil_storage():
    from soil.components import Storage
    storage = SQLiteStorage()
    assert isinstance(storage, Storage)
    request = storage.accept(SampleTree([sample(1, 1)]), p("a"))
    await request.wait()
    assert await storage.currentValue(p("a")) == Value(1)
    await storage.delete(p("a"))
    assert await storage.currentValue(p("a")) is None


# MARK: Batches

def test_batch_visible_and_persisted(tmp_path, errors):
    path = tmp_path / "db.sqlite"
    with SQLiteStorage(path, errorHandler=errors.append) as storage, storage.batch():
        storage.accept(SampleTree([sample("Alice", 1)]), p("person", "name"))
        storage.accept(SampleTree([sample(30, 1)]), p("person", "age"))
        assert storage.treeSync(p("person", "age")).samples[0].value == Value(30)
        # Not yet visible to other connections
        with sqlite3.connect(path) as other:
            assert other.execute('SELECT count(*) FROM "values"').fetchone()[0] == 0
    with SQLiteStorage(path, errorHandler=errors.append) as storage:
        assert storage.treeSync(p("person")).totalNumberOfSamples == 2
    assert errors == []


def test_failed_write_in_batch_is_rolled_back_alone():
    class Failing:
        def encodeValueContent(self, value):
            if value.listValue and value.listValue[0] == Value("fail"):
                raise ValueError("fail")
            return JsonEncoding().encodeValueContent(value)

        def decodeValueContent(self, data, valueType):
            return JsonEncoding().decodeValueContent(data, valueType)

    errors: list[Exception] = []
    storage = SQLiteStorage(encoding=Failing(), errorHandler=errors.append)
    with storage.batch():
        storage.accept(SampleTree([sample(1, 1)]), p("a"))
        storage.accept(SampleTree([sample([Value("fail")], 1)]), p("b"))
        storage.accept(SampleTree([sample(3, 1)]), p("c"))
    assert len(errors) == 1
    tree = storage.treeSync()
    assert set(tree.children) == {"a", "c"}


def test_throwing_batch_rolls_back_everything(errors):
    storage = SQLiteStorage(errorHandler=errors.append)
    storage.accept(SampleTree([sample(0, 1)]), p("keep"))
    with pytest.raises(RuntimeError), storage.batch():
        storage.accept(SampleTree([sample(1, 1)]), p("a"))
        storage.delete(p("keep"))
        raise RuntimeError("stop")
    assert set(storage.treeSync().children) == {"keep"}
    assert storage.treeSync(p("keep")).samples[0].value == Value(0)
    # The ids are consistent after the rollback
    storage.accept(SampleTree([sample(2, 1)]), p("b"))
    assert storage.treeSync(p("b")).samples[0].value == Value(2)
    assert errors == []


def test_nested_batches(errors):
    storage = SQLiteStorage(errorHandler=errors.append)
    with pytest.raises(RuntimeError), storage.batch():
        storage.accept(SampleTree([sample(1, 1)]), p("a"))
        with storage.batch():
            storage.accept(SampleTree([sample(2, 1)]), p("b"))
        raise RuntimeError("stop")
    assert storage.treeSync().children == {}
    with storage.batch():
        with storage.batch():
            storage.accept(SampleTree([sample(2, 1)]), p("b"))
        storage.accept(SampleTree([sample(3, 1)]), p("c"))
    assert set(storage.treeSync().children) == {"b", "c"}
    assert errors == []


def test_batches_wait_for_other_threads(errors):
    storage = SQLiteStorage(errorHandler=errors.append)

    def work(index: int) -> None:
        for i in range(50):
            with storage.batch():
                storage.accept(SampleTree([sample(i, i)]), p(f"t{index}", "a"))
                storage.accept(SampleTree([sample(i, i)]), p(f"t{index}", "b"))

    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert storage.treeSync().totalNumberOfSamples == 8 * 50 * 2
    assert errors == []


@pytest.mark.parametrize("mode", [SQLiteLockingMode.NORMAL, SQLiteLockingMode.EXCLUSIVE])
def test_locking(tmp_path, errors, mode):
    path = tmp_path / "db.sqlite"
    storage = SQLiteStorage(path, lockingMode=mode, errorHandler=errors.append)
    storage.accept(SampleTree([sample(1, 1)]), p("a"))
    if mode == SQLiteLockingMode.NORMAL:
        with SQLiteStorage(path) as other:
            assert other.treeSync(p("a")).samples[0].value == Value(1)
    else:
        with pytest.raises(SQLiteError) as info:
            SQLiteStorage(path)
        assert info.value.code == 5
    assert storage.treeSync(p("a")).samples[0].value == Value(1)
    storage.close()
    # The lock is released when the storage is closed
    with SQLiteStorage(path, lockingMode=mode, errorHandler=errors.append) as storage:
        assert storage.treeSync(p("a")).samples[0].value == Value(1)
    assert errors == []


def test_errors_are_storage_errors():
    assert issubclass(SQLiteError, SQLiteStorageError)
