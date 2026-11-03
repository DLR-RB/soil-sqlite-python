#!/usr/bin/env python3
"""
SOIL TCP + SQLite Archive Demo

This demonstrates a complete data pipeline:
1. A TCP client (device) publishes sensor readings
2. A TCP server (archive) receives messages and stores them in SQLite
3. Data persists across connection restarts

This mirrors the Swift demo pattern but uses soil-sqlite-python for storage.
"""

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path as FsPath

from soil.data import Path, Sample, SampleTree, Timestamp, Value
from soil.encoding.json import JsonEncoding
from soil.framing import SyncByteLengthFraming
from soil.interfaces.tcp.client import TcpSocketClient
from soil.interfaces.tcp.server import TcpSocketServer
from soil.messaging.message import Message, MessageType
from soil.requests import CompletedRequest

from soil_sqlite import SQLiteStorage

HOST = "127.0.0.1"
PORT = 12347  # Different port to avoid conflicts
SAMPLE_COUNT = 10
SAMPLE_INTERVAL = 0.5  # Faster for demo
DB_FILE = FsPath(__file__).resolve().parent / "archive.db"


class ArchiveReceiver:
    """Server-side message receiver: every DATA message -> SQLite storage.

    Contract notes (project SOIL lessons):
    - The connection actor awaits whatever acceptMessage returns, so return
      SOIL's CompletedRequest -- never None.
    - Do NOT send on the same connection from inside acceptMessage
      (re-entrancy deadlock family); this demo only receives anyway.
    """

    def __init__(self, storage: SQLiteStorage):
        self._storage = storage
        self._rows = 0

    @property
    def rowCount(self) -> int:
        return self._rows

    def acceptMessage(self, message) -> CompletedRequest:
        if message.type != MessageType.DATA:
            return CompletedRequest()

        # message.data is the SampleTree
        sample = message.data.newestSample
        if sample is None:
            print("[archive] data message without a sample -- ignored")
            return CompletedRequest()

        # Extract value and timestamp from the SOIL sample
        raw_value = sample.value
        timestamp = sample.time if sample.time else Timestamp.now()

        # Store in SQLite using the soil-sqlite-python storage
        # Use the message path for hierarchical storage
        storage_path = message.path

        # Create a SampleTree with the received sample
        tree = SampleTree([Sample(raw_value, timestamp)])
        self._storage.accept(tree, storage_path)

        self._rows += 1
        path_str = "/".join(str(segment) for segment in storage_path)
        print(f"[archive] stored {path_str} = {raw_value.doubleValue} (row {self._rows})")

        return CompletedRequest()


class Archive:
    """Instance B: SOIL TCP server that archives incoming values to SQLite."""

    def __init__(self, storage: SQLiteStorage):
        self._storage = storage
        self._receiver = ArchiveReceiver(storage)
        self._server = None

    async def start(self, host: str, port: int) -> None:
        self._server = TcpSocketServer(host=host, port=port)
        self._server.onConnection(self._handleConnection)
        # startAndWaitForConnections blocks until connection, run as task
        asyncio.create_task(self._server.startAndWaitForConnections())
        await asyncio.sleep(0.1)  # Let server bind
        print(f"[archive] listening at {host}:{port}")

    async def _handleConnection(self, connection) -> None:
        # TCP hands a StreamConnection; the two-hop chain is the verified 2.3.4 pattern:
        frames = await connection.apply(SyncByteLengthFraming())
        messages = await frames.apply(JsonEncoding())
        # Receiver BEFORE data flows
        messages.setReceiver(self._receiver)
        print("[archive] device connected")

    @property
    def receiver(self) -> ArchiveReceiver:
        return self._receiver

    async def stop(self) -> None:
        if self._server is not None:
            result = self._server.stop()
            if asyncio.iscoroutine(result):
                await result


async def runDevice(host: str, port: int, count: int, interval: float) -> None:
    """Instance A: SOIL TCP client publishing sensor values."""
    client = TcpSocketClient(host, port)
    stream = await client.connect()
    frames = await stream.apply(SyncByteLengthFraming())
    messages = await frames.apply(JsonEncoding())

    for index in range(count):
        # Simulate sensor readings: temperature increases over time
        temperature = 20.0 + 0.5 * index
        humidity = 45.0 + 0.3 * index

        # Create SOIL trees with proper Value wrappers
        temp_tree = SampleTree.ofValue(Value(temperature), Timestamp.now())
        humidity_tree = SampleTree.ofValue(Value(humidity), Timestamp.now())

        # Send as SOIL messages
        temp_msg = Message.tree(temp_tree, path=Path.of("sensor", "temperature"))
        humidity_msg = Message.tree(humidity_tree, path=Path.of("sensor", "humidity"))

        await messages.send(temp_msg)
        await messages.send(humidity_msg)

        print(f"[device] published temperature={temperature:.1f}C, humidity={humidity:.1f}%")
        await asyncio.sleep(interval)


async def runDemo() -> int:
    """Run the complete TCP + SQLite demo."""
    # Clean start - remove old database
    if DB_FILE.exists():
        DB_FILE.unlink()

    # Open SQLite storage
    storage = SQLiteStorage(str(DB_FILE))
    print(f"[demo] using database: {DB_FILE.name}")

    archive = Archive(storage)
    await archive.start(HOST, PORT)
    print(f"[demo] device -> archive over SOIL TCP, values stored in SQLite")

    await asyncio.sleep(0.5)  # Let server listen before device dials

    try:
        await runDevice(HOST, PORT, SAMPLE_COUNT, SAMPLE_INTERVAL)
        await asyncio.sleep(0.5)  # Let last messages land
    finally:
        await archive.stop()
        storage.close()

    # Verify data persisted
    print("\n[demo] Verifying stored data...")
    storage = SQLiteStorage(str(DB_FILE))

    # Query temperature samples
    temp_path = Path(["sensor", "temperature"])
    temp_samples = storage.samples(temp_path)
    print(f"  Temperature samples: {len(temp_samples)}")

    # Query humidity samples
    humidity_path = Path(["sensor", "humidity"])
    humidity_samples = storage.samples(humidity_path)
    print(f"  Humidity samples: {len(humidity_samples)}")

    # Get latest values
    latest_temp = storage.current_sample(temp_path)
    latest_humidity = storage.current_sample(humidity_path)

    if latest_temp and latest_humidity:
        print(f"\n  Latest temperature: {latest_temp.value.doubleValue:.1f}C")
        print(f"  Latest humidity: {latest_humidity.value.doubleValue:.1f}%")

    # Test tree retrieval (hierarchical)
    print("\n  Tree structure:")
    sensor_tree = storage.tree(Path(["sensor"]))
    print(f"    sensor children: {list(sensor_tree.children.keys())}")

    storage.close()

    expected_count = SAMPLE_COUNT
    if len(temp_samples) == expected_count and len(humidity_samples) == expected_count:
        print(f"\n[demo] OK -- all {expected_count * 2} values stored")
        return 0
    else:
        print(f"\n[demo] FAIL -- expected {expected_count} samples each, got {len(temp_samples)} temp, {len(humidity_samples)} humidity")
        return 1


async def queryDemo() -> int:
    """Query existing database (for --query mode)."""
    if not DB_FILE.exists():
        print(f"[query] Database not found: {DB_FILE}")
        return 1

    storage = SQLiteStorage(str(DB_FILE))

    # List all paths
    print("Stored paths:")
    # Query the path table directly for listing
    import sqlite3
    conn = sqlite3.connect(str(DB_FILE))
    cursor = conn.cursor()

    cursor.execute("""
        SELECT p1.component, p2.component, p3.component
        FROM path p3
        JOIN path p2 ON p3.parent = p2.id
        JOIN path p1 ON p2.parent = p1.id
        WHERE p1.parent = 0
    """)

    for row in cursor.fetchall():
        path_str = " > ".join(str(c) for c in row if c)
        print(f"  {path_str}")

    conn.close()

    # Query samples
    temp_samples = storage.samples(Path(["sensor", "temperature"]))
    print(f"\nTemperature readings: {len(temp_samples)}")
    for sample in temp_samples[:5]:
        print(f"  {sample.time.timeIntervalSince1970:.0f}s: {sample.value.doubleValue:.1f}C")
    if len(temp_samples) > 5:
        print(f"  ... and {len(temp_samples) - 5} more")

    storage.close()
    return 0


def main() -> int:
    if "--query" in sys.argv:
        return asyncio.run(queryDemo())
    return asyncio.run(runDemo())


if __name__ == "__main__":
    sys.exit(main())
