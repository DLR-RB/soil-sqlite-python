import pytest
from soil.data import Path, Sample, SampleTree, Timestamp, Value
from soil.storage import InMemoryStorage

BASE = 1000.0


def time(offset: float) -> Timestamp:
    return Timestamp.fromTimeIntervalSince1970(BASE + offset)


def sample(value: object, offset: float) -> Sample:
    return Sample(Value(value), time(offset))  # type: ignore[arg-type]


def sampleTree() -> SampleTree:
    return SampleTree(
        [sample(i, i) for i in range(1, 6)],
        {
            "a": SampleTree(
                [sample("x", 2), sample("y", 4)],
                {"b": SampleTree([sample(9, 3)])},
            ),
            "c": SampleTree(children={"d": SampleTree([sample(1.5, 1)])}),
        },
    )


@pytest.fixture
def errors() -> list[Exception]:
    return []


@pytest.fixture
def handler(errors: list[Exception]):
    return errors.append


async def fill(storage: InMemoryStorage, tree: SampleTree, path: Path) -> None:
    await storage.accept(tree, path)
