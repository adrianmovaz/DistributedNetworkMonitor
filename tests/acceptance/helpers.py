"""Shared HTTP traffic and concurrency checks for both acceptance laboratories."""

import http.client
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor


def call(server, path, method="GET", body=None):
    connection = http.client.HTTPConnection(*server.address, timeout=5)
    try:
        connection.request(
            method,
            path,
            json.dumps(body) if body is not None else None,
            {"Content-Type": "application/json"},
        )
        reply = connection.getresponse()
        raw = reply.read()
        return reply.status, json.loads(raw)
    finally:
        connection.close()


def wait_for(function, predicate, timeout=15):
    deadline = time.monotonic() + timeout
    while True:
        value = function()
        if predicate(value):
            return value
        assert time.monotonic() < deadline, value
        time.sleep(0.01)


def register(server, name, *, host="device.monitor.test"):
    status, device = call(
        server,
        "/devices",
        "POST",
        {
            "name": name,
            "host": host,
            "snmp_port": server.settings.snmp.port,
        },
    )
    assert status == 201
    return device


def monitor_many(server, devices):
    barrier = threading.Barrier(len(devices))

    def submit(device):
        barrier.wait(timeout=5)
        status, job = call(server, "/monitoring/jobs", "POST", {"device_id": device["id"]})
        assert status == 202
        return job

    with ThreadPoolExecutor(max_workers=len(devices)) as pool:
        jobs = list(pool.map(submit, devices))
    completed = [
        wait_for(
            lambda: call(server, f"/monitoring/jobs/{job['id']}")[1],
            lambda row: row["status"] in {"completed", "failed"},
        )
        for job in jobs
    ]
    assert all(job["status"] == "completed" for job in completed)
    return completed


def load(server, clients, requests=20):
    barrier = threading.Barrier(clients)
    samples, peak_threads = [], []
    lock = threading.Lock()
    started, cpu = time.perf_counter(), time.process_time()

    def client(index):
        connection = http.client.HTTPConnection(*server.address, timeout=5)
        connection.connect()
        original = connection.sock
        endpoint = original.getsockname()
        try:
            barrier.wait(timeout=5)
            for _ in range(requests):
                tick = time.perf_counter()
                connection.request("GET", "/health")
                reply = connection.getresponse()
                assert reply.status == 200
                assert json.loads(reply.read())["mode"] == server.settings.mode
                assert connection.sock is original
                with lock:
                    samples.append(time.perf_counter() - tick)
                    peak_threads.append(threading.active_count())
            return {
                "client": index,
                "local_endpoint": endpoint,
                "requests": requests,
                "same_socket": True,
            }
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=clients) as pool:
        connections = list(pool.map(client, range(clients)))
    assert len({tuple(row["local_endpoint"]) for row in connections}) == clients
    elapsed = time.perf_counter() - started
    return {
        "clients": clients,
        "requests_per_connection": requests,
        "successful_responses": len(samples),
        "connections": connections,
        "wall_seconds": elapsed,
        "cpu_seconds": time.process_time() - cpu,
        "requests_per_second": len(samples) / elapsed,
        "p95_request_seconds": sorted(samples)[min(len(samples) - 1, int(len(samples) * 0.95))],
        "peak_process_threads": max(peak_threads),
    }
