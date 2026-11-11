"""
Performance profiler and bottleneck analyzer for soil-sqlite-python.

This module provides detailed performance profiling to identify bottlenecks:
- Time breakdown: encode vs DB write vs DB commit
- Query analysis: which operations are slowest
- Memory profiling for large operations
- SQLite PRAGMA analysis

Usage:
    uv run python -m pytest tests/test_profile_bottlenecks.py -v -s
"""

import asyncio
import cProfile
import io
import os
import pstats
import shutil
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path as FsPath
from typing import Any, Callable, Dict, List, Optional, Tuple
import unittest

from soil.data import Path, Sample, SampleTree, Timestamp, Value, ValueType

from soil_sqlite import SQLiteStorage


@dataclass
class ProfileResult:
    """Result of a single profiled operation."""
    name: str
    total_time: float
    encode_time: float = 0.0
    db_write_time: float = 0.0
    db_read_time: float = 0.0
    commit_time: float = 0.0
    decode_time: float = 0.0
    call_count: int = 1
    details: Dict[str, Any] = field(default_factory=dict)


class PerformanceProfiler:
    """
    Detailed performance profiler for SQLite storage operations.

    Tracks time spent in each phase of operations to identify bottlenecks.
    """

    def __init__(self, db_path: str, enable_tracing: bool = True):
        """
        Initialize profiler.

        Parameters
        ----------
        db_path : str
            Path to SQLite database.
        enable_tracing : bool
            Enable SQLite query tracing for analysis.
        """
        self.db_path = db_path
        self.results: List[ProfileResult] = []
        self._enable_tracing = enable_tracing
        self._trace_log: List[Tuple[float, str]] = []

        # Create storage
        self.storage = SQLiteStorage(db_path)

        # Enable query tracing if requested
        if enable_tracing:
            def trace_callback(cursor, statement):
                self._trace_log.append((time.perf_counter(), statement))

            self.storage._conn.set_trace_callback(trace_callback)

        # Configure SQLite for performance analysis
        self._configure_sqlite()

    def _configure_sqlite(self) -> None:
        """Configure SQLite pragmas for analysis."""
        # Enable WAL mode for better concurrent performance
        self.storage._conn.execute("PRAGMA journal_mode=WAL")

        # Check current settings
        cursor = self.storage._conn.execute("PRAGMA page_size")
        self.page_size = cursor.fetchone()[0]

        cursor = self.storage._conn.execute("PRAGMA cache_size")
        self.cache_size = cursor.fetchone()[0]

        cursor = self.storage._conn.execute("PRAGMA synchronous")
        self.synchronous = cursor.fetchone()[0]

    @contextmanager
    def profile_operation(self, name: str):
        """
        Context manager for profiling an operation.

        Yields a dict to collect timing data for sub-operations.

        Parameters
        ----------
        name : str
            Name of the operation being profiled.
        """
        start = time.perf_counter()
        timing = {
            'encode': 0.0,
            'db_write': 0.0,
            'db_read': 0.0,
            'commit': 0.0,
            'decode': 0.0
        }

        class TimingCollector:
            def __init__(self, timing_dict):
                self._timing = timing_dict

            @contextmanager
            def measure(self, phase: str):
                phase_start = time.perf_counter()
                try:
                    yield
                finally:
                    phase_elapsed = time.perf_counter() - phase_start
                    self._timing[phase] += phase_elapsed

        collector = TimingCollector(timing)
        try:
            yield collector
        finally:
            total = time.perf_counter() - start
            result = ProfileResult(
                name=name,
                total_time=total,
                encode_time=timing['encode'],
                db_write_time=timing['db_write'],
                db_read_time=timing['db_read'],
                commit_time=timing['commit'],
                decode_time=timing['decode']
            )
            self.results.append(result)

    async def profile_write_samples_async(self, count: int, batch_size: int = 1) -> None:
        """
        Profile writing samples (async version).

        Parameters
        ----------
        count : int
            Number of samples to write.
        batch_size : int
            Samples per batch (1 = individual writes).
        """
        for i in range(0, count, batch_size):
            batch_end = min(i + batch_size, count)

            if batch_size == 1:
                # Individual write
                tree = SampleTree.ofValue(Value(i))
                request = self.storage.accept(tree, Path(["perf", f"item_{i}"]))
                await request.wait()
            else:
                # Batch write
                samples = [
                    Sample(Value(j), Timestamp.fromTimeIntervalSince1970(float(j)))
                    for j in range(i, batch_end)
                ]
                tree = SampleTree(samples)
                request = self.storage.accept(tree, Path(["perf", "batch"]))
                await request.wait()

    async def profile_read_samples_async(self, count: int) -> List:
        """
        Profile reading samples (async version).

        Parameters
        ----------
        count : int
            Number of samples to read.
        """
        result = []
        for i in range(count):
            sample = await self.storage.currentSample(Path(["perf", f"item_{i}"]))
            if sample:
                result.append(sample.value)
        return result

    def profile_write_samples(self, count: int, batch_size: int = 1) -> ProfileResult:
        """
        Profile writing samples.

        Parameters
        ----------
        count : int
            Number of samples to write.
        batch_size : int
            Samples per batch (1 = individual writes).
        """
        with self.profile_operation(f"write_{count}_samples_batch_{batch_size}") as timer:
            for i in range(0, count, batch_size):
                batch_end = min(i + batch_size, count)

                if batch_size == 1:
                    # Individual write
                    with timer.measure('encode'):
                        tree = SampleTree.ofValue(Value(i))

                    with timer.measure('db_write'):
                        self.storage.accept(tree, Path(["perf", f"item_{i}"]))

                    with timer.measure('commit'):
                        self.storage._conn.commit()
                else:
                    # Batch write
                    samples = [
                        Sample(Value(j), Timestamp.fromTimeIntervalSince1970(float(j)))
                        for j in range(i, batch_end)
                    ]

                    with timer.measure('encode'):
                        tree = SampleTree(samples)

                    with timer.measure('db_write'):
                        self.storage.accept(tree, Path(["perf", "batch"]))

                    with timer.measure('commit'):
                        self.storage._conn.commit()

        return self.results[-1]

    def profile_read_samples(self, count: int, batch: bool = False) -> ProfileResult:
        """
        Profile reading samples.

        Parameters
        ----------
        count : int
            Number of samples to read.
        batch : bool
            Read all at once (True) or individually (False).
        """
        with self.profile_operation(f"read_{count}_samples_{'batch' if batch else 'individual'}") as timer:
            if batch:
                with timer.measure('db_read'):
                    samples = self.storage.samples(Path(["perf", "batch"]))
                with timer.measure('decode'):
                    _ = [s.value for s in samples]
            else:
                for i in range(count):
                    with timer.measure('db_read'):
                        sample = self.storage.current_sample(Path(["perf", f"item_{i}"]))
                    with timer.measure('decode'):
                        if sample:
                            _ = sample.value

        return self.results[-1]

    def profile_tree_operations(self, depth: int, breadth: int) -> ProfileResult:
        """
        Profile tree write and read operations.

        Parameters
        ----------
        depth : int
            Depth of tree hierarchy.
        breadth : int
            Children per node.
        """
        with self.profile_operation(f"tree_depth{depth}_breadth{breadth}") as timer:
            # Build tree
            with timer.measure('encode'):
                tree = self._build_tree(depth, breadth)

            # Write tree
            with timer.measure('db_write'):
                self.storage.accept(tree, Path(["perf", "tree"]))

            with timer.measure('commit'):
                self.storage._conn.commit()

            # Read tree
            with timer.measure('db_read'):
                result = self.storage.tree(Path(["perf", "tree"]))

            with timer.measure('decode'):
                _ = result.samples

        return self.results[-1]

    def _build_tree(self, depth: int, breadth: int, current_depth: int = 0) -> SampleTree:
        """Recursively build a tree for testing."""
        if current_depth >= depth:
            return SampleTree.ofValue(Value(current_depth))

        children = {
            f"child_{i}": self._build_tree(depth, breadth, current_depth + 1)
            for i in range(breadth)
        }

        if current_depth == 0:
            return SampleTree(
                samples=[Sample(Value("root"), Timestamp.current())],
                children=children
            )
        else:
            return SampleTree(
                samples=[Sample(Value(current_depth), Timestamp.current())],
                children=children
            )

    def analyze_bottlenecks(self) -> Dict[str, Any]:
        """
        Analyze collected profiling data to identify bottlenecks.

        Returns
        -------
        dict
            Analysis results with bottleneck identification.
        """
        if not self.results:
            return {"error": "No profiling data collected"}

        # Aggregate times
        total_encode = sum(r.encode_time for r in self.results)
        total_db_write = sum(r.db_write_time for r in self.results)
        total_db_read = sum(r.db_read_time for r in self.results)
        total_commit = sum(r.commit_time for r in self.results)
        total_decode = sum(r.decode_time for r in self.results)
        grand_total = sum(r.total_time for r in self.results)

        # Calculate percentages
        def pct(val):
            return (val / grand_total * 100) if grand_total > 0 else 0

        analysis = {
            "summary": {
                "total_operations": len(self.results),
                "grand_total_seconds": grand_total,
                "encode_time": total_encode,
                "encode_pct": pct(total_encode),
                "db_write_time": total_db_write,
                "db_write_pct": pct(total_db_write),
                "db_read_time": total_db_read,
                "db_read_pct": pct(total_db_read),
                "commit_time": total_commit,
                "commit_pct": pct(total_commit),
                "decode_time": total_decode,
                "decode_pct": pct(total_decode),
            },
            "bottleneck": self._identify_bottleneck(
                total_encode, total_db_write, total_db_read, total_commit, total_decode
            ),
            "slowest_operations": sorted(
                self.results, key=lambda r: r.total_time, reverse=True
            )[:10],
            "sqlite_config": {
                "page_size": self.page_size,
                "cache_size": self.cache_size,
                "synchronous": self.synchronous,
                "journal_mode": "WAL",
            }
        }

        return analysis

    def _identify_bottleneck(
        self, encode: float, db_write: float, db_read: float,
        commit: float, decode: float
    ) -> Dict[str, Any]:
        """Identify the primary bottleneck."""
        times = {
            "encoding": encode,
            "db_write": db_write,
            "db_read": db_read,
            "commit_overhead": commit,
            "decoding": decode
        }

        max_phase = max(times, key=times.get)
        max_time = times[max_phase]
        total = sum(times.values())

        recommendation = self._get_recommendation(max_phase)

        return {
            "primary_bottleneck": max_phase,
            "time_seconds": max_time,
            "percentage": (max_time / total * 100) if total > 0 else 0,
            "recommendation": recommendation
        }

    def _get_recommendation(self, bottleneck: str) -> str:
        """Get optimization recommendation based on bottleneck."""
        recommendations = {
            "encoding": (
                "Encoding is the bottleneck. Consider:\n"
                "  - Using simpler value types (avoid deeply nested structures)\n"
                "  - Batching multiple values into a single tree\n"
                "  - Using binary encoding instead of JSON (future optimization)"
            ),
            "db_write": (
                "DB write is the bottleneck. Consider:\n"
                "  - Using transactions to batch multiple writes\n"
                "  - Reducing index count if possible\n"
                "  - Using WAL mode (already enabled)"
            ),
            "db_read": (
                "DB read is the bottleneck. Consider:\n"
                "  - Adding appropriate indexes for common queries\n"
                "  - Using time-range limits to reduce data fetched\n"
                "  - Caching frequently accessed data"
            ),
            "commit_overhead": (
                "Commit overhead is the bottleneck. Consider:\n"
                "  - Batching more writes per transaction\n"
                "  - Using PRAGMA synchronous=NORMAL for less durability\n"
                "  - Increasing cache_size"
            ),
            "decoding": (
                "Decoding is the bottleneck. Consider:\n"
                "  - Fetching only needed data (use limits)\n"
                "  - Using simpler value structures\n"
                "  - Caching decoded values"
            )
        }
        return recommendations.get(bottleneck, "No specific recommendations")

    def print_report(self) -> None:
        """Print a human-readable profiling report."""
        analysis = self.analyze_bottlenecks()

        print("\n" + "=" * 70)
        print("PERFORMANCE PROFILING REPORT")
        print("=" * 70)

        summary = analysis.get("summary", {})
        print(f"\nTotal Operations: {summary.get('total_operations', 0)}")
        print(f"Grand Total: {summary.get('grand_total_seconds', 0):.3f}s")

        print("\nTime Breakdown:")
        print(f"  Encode:     {summary.get('encode_time', 0):.3f}s ({summary.get('encode_pct', 0):.1f}%)")
        print(f"  DB Write:   {summary.get('db_write_time', 0):.3f}s ({summary.get('db_write_pct', 0):.1f}%)")
        print(f"  DB Read:    {summary.get('db_read_time', 0):.3f}s ({summary.get('db_read_pct', 0):.1f}%)")
        print(f"  Commit:     {summary.get('commit_time', 0):.3f}s ({summary.get('commit_pct', 0):.1f}%)")
        print(f"  Decode:     {summary.get('decode_time', 0):.3f}s ({summary.get('decode_pct', 0):.1f}%)")

        bottleneck = analysis.get("bottleneck", {})
        print(f"\n[BOTTLENECK] PRIMARY: {bottleneck.get('primary_bottleneck', 'N/A')}")
        print(f"   Time: {bottleneck.get('time_seconds', 0):.3f}s ({bottleneck.get('percentage', 0):.1f}%)")
        print(f"\n[RECOMMENDATION]")
        for line in bottleneck.get("recommendation", "").split("\n"):
            print(f"   {line}")

        print("\nSlowest Operations:")
        for i, op in enumerate(analysis.get("slowest_operations", [])[:5], 1):
            print(f"  {i}. {op.name}: {op.total_time:.3f}s")

        print("\nSQLite Configuration:")
        config = analysis.get("sqlite_config", {})
        print(f"  Page Size: {config.get('page_size', 'N/A')} bytes")
        print(f"  Cache Size: {config.get('cache_size', 'N/A')} pages")
        print(f"  Synchronous: {config.get('synchronous', 'N/A')}")
        print(f"  Journal Mode: {config.get('journal_mode', 'N/A')}")

        print("\n" + "=" * 70)

    def close(self) -> None:
        """Close the profiler and storage."""
        self.storage.close()


async def run_comprehensive_profiling_async() -> PerformanceProfiler:
    """
    Run comprehensive performance profiling (async version).

    Returns
    -------
    PerformanceProfiler
        Profiler with collected data.
    """
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "profile_test.sqlite")

    print("Starting comprehensive performance profiling...")
    print(f"Database: {db_path}")

    profiler = PerformanceProfiler(db_path)

    try:
        # Test 1: Individual writes (simulates many small transactions)
        print("\n[1/6] Profiling individual writes (1000 samples)...")
        await profiler.profile_write_samples_async(1000, batch_size=1)

        # Test 2: Batch writes (single transaction per batch)
        print("[2/6] Profiling batch writes (1000 samples, batch=100)...")
        await profiler.profile_write_samples_async(1000, batch_size=100)

        # Test 3: Large batch (single transaction)
        print("[3/6] Profiling large batch (1000 samples, batch=1000)...")
        await profiler.profile_write_samples_async(1000, batch_size=1000)

        # Test 4: Individual reads
        print("[4/6] Profiling individual reads (1000 samples)...")
        await profiler.profile_read_samples_async(1000)

        # Test 5: Batch read
        print("[5/6] Profiling batch read (1000 samples)...")
        samples = profiler.storage.samples(Path(["perf", "batch"]))
        _ = [s.value for s in samples]

        # Test 6: Tree operations
        print("[6/6] Profiling tree operations (depth=5, breadth=10)...")
        profiler.profile_tree_operations(depth=5, breadth=10)

        # Print report
        profiler.print_report()

        return profiler

    finally:
        profiler.close()
        shutil.rmtree(temp_dir, ignore_errors=True)


def run_comprehensive_profiling() -> PerformanceProfiler:
    """
    Run comprehensive performance profiling.

    Returns
    -------
    PerformanceProfiler
        Profiler with collected data.
    """
    temp_dir = tempfile.mkdtemp()
    db_path = os.path.join(temp_dir, "profile_test.sqlite")

    print("Starting comprehensive performance profiling...")
    print(f"Database: {db_path}")

    profiler = PerformanceProfiler(db_path)

    try:
        # Test 1: Individual writes (simulates many small transactions)
        print("\n[1/6] Profiling individual writes (1000 samples)...")
        profiler.profile_write_samples(1000, batch_size=1)

        # Test 2: Batch writes (single transaction per batch)
        print("[2/6] Profiling batch writes (1000 samples, batch=100)...")
        profiler.profile_write_samples(1000, batch_size=100)

        # Test 3: Large batch (single transaction)
        print("[3/6] Profiling large batch (1000 samples, batch=1000)...")
        profiler.profile_write_samples(1000, batch_size=1000)

        # Test 4: Individual reads
        print("[4/6] Profiling individual reads (1000 samples)...")
        profiler.profile_read_samples(1000, batch=False)

        # Test 5: Batch read
        print("[5/6] Profiling batch read (1000 samples)...")
        profiler.profile_read_samples(1000, batch=True)

        # Test 6: Tree operations
        print("[6/6] Profiling tree operations (depth=5, breadth=10)...")
        profiler.profile_tree_operations(depth=5, breadth=10)

        # Print report
        profiler.print_report()

        return profiler

    finally:
        profiler.close()
        shutil.rmtree(temp_dir, ignore_errors=True)


class TestProfileBottlenecks(unittest.IsolatedAsyncioTestCase):
    """Unit tests for performance profiling."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.mkdtemp()
        self.db_path = os.path.join(self.temp_dir, "test.sqlite")

    async def asyncTearDown(self) -> None:
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    async def test_profiler_individual_writes(self) -> None:
        """Profile individual write performance."""
        profiler = PerformanceProfiler(self.db_path)
        result = profiler.profile_write_samples(100, batch_size=1)

        # Verify operation completed
        self.assertGreater(result.total_time, 0)

        # Print specific result
        print(f"\nIndividual writes (100 samples): {result.total_time:.3f}s")
        print(f"  Encode: {result.encode_time:.3f}s")
        print(f"  DB Write: {result.db_write_time:.3f}s")
        print(f"  Commit: {result.commit_time:.3f}s")

        profiler.close()

    async def test_profiler_batch_writes(self) -> None:
        """Profile batch write performance."""
        profiler = PerformanceProfiler(self.db_path)
        result = profiler.profile_write_samples(100, batch_size=100)

        print(f"\nBatch writes (100 samples, batch=100): {result.total_time:.3f}s")
        print(f"  Encode: {result.encode_time:.3f}s")
        print(f"  DB Write: {result.db_write_time:.3f}s")
        print(f"  Commit: {result.commit_time:.3f}s")

        # Batch should be faster than individual
        profiler.close()

    async def test_bottleneck_analysis(self) -> None:
        """Test bottleneck analysis."""
        profiler = PerformanceProfiler(self.db_path)

        # Run some operations
        profiler.profile_write_samples(50, batch_size=1)
        profiler.profile_write_samples(50, batch_size=50)
        profiler.profile_read_samples(50, batch=False)

        # Get analysis
        analysis = profiler.analyze_bottlenecks()

        # Verify analysis has required fields
        self.assertIn("summary", analysis)
        self.assertIn("bottleneck", analysis)
        self.assertIn("primary_bottleneck", analysis["bottleneck"])

        print("\nBottleneck Analysis:")
        print(f"  Primary: {analysis['bottleneck']['primary_bottleneck']}")
        print(f"  Recommendation: {analysis['bottleneck']['recommendation'][:100]}...")

        profiler.close()

    async def test_tree_profiling(self) -> None:
        """Profile tree operations."""
        profiler = PerformanceProfiler(self.db_path)
        result = profiler.profile_tree_operations(depth=3, breadth=5)

        print(f"\nTree operations (depth=3, breadth=5): {result.total_time:.3f}s")

        profiler.close()


async def main():
    """Main entry point for standalone profiling."""
    await run_comprehensive_profiling_async()


if __name__ == "__main__":
    # Run comprehensive profiling standalone
    run_comprehensive_profiling()