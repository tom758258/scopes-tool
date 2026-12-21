import asyncio
import http.client
import json
import re
import socket
import threading

from fastapi.testclient import TestClient
import pytest
import uvicorn

from scopes_tool_webui import __version__
from scopes_tool_webui.app import app, job_events
from scopes_tool_webui.jobs import JobManager
from scopes_tool_webui import server


def test_health_identity_and_root_static_serving() -> None:
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {
        "status": "ok",
        "package": "scopes-tool-webui",
        "version": __version__,
    }

    root = client.get("/")
    assert root.status_code == 200
    assert '<title data-i18n="page.title">' in root.text
    assert "text/html" in root.headers["content-type"]

    stylesheet = client.get("/static/styles.css")
    script = client.get("/static/app.js")
    assert stylesheet.status_code == 200
    assert script.status_code == 200


def test_webui_assets_prevent_stale_browser_caching() -> None:
    client = TestClient(app)

    root = client.get("/")
    assert root.status_code == 200
    assert root.headers["Cache-Control"] == "no-store"
    versioned_urls = re.findall(r"/static/(?:styles\.css|app\.js)\?v=\d+", root.text)
    assert len(versioned_urls) == 2
    for url in versioned_urls:
        asset = client.get(url)
        assert asset.status_code == 200
        assert asset.headers["Cache-Control"] == "no-store"

    module = client.get("/static/command-form.js")
    assert module.status_code == 200
    assert module.headers["Cache-Control"] == "no-store"

    editor_bootstrap = client.get("/static/editor-bootstrap.js")
    assert editor_bootstrap.status_code == 200
    assert editor_bootstrap.headers["Cache-Control"] == "no-store"


def test_standalone_server_uses_fixed_loopback_default(monkeypatch) -> None:
    calls = []
    def fake_run(instance):
        calls.append((instance.config.host, instance.config.port))
        instance.started = True

    monkeypatch.setattr(uvicorn.Server, "run", fake_run)
    assert server.main([]) == 0
    assert server.main(["--port", "8030"]) == 0
    assert calls == [("127.0.0.1", 8025), ("127.0.0.1", 8030)]

    def interrupted_run(instance):
        fake_run(instance)
        raise KeyboardInterrupt

    monkeypatch.setattr(uvicorn.Server, "run", interrupted_run)
    assert server.main([]) == 0
    monkeypatch.setattr(uvicorn.Server, "run", lambda _instance: None)
    assert server.main([]) == 3


def test_offline_help_routes_are_local_and_no_store():
    client = TestClient(app)
    for name, lang in (("webui.html", "en"), ("webui.zh-TW.html", "zh-TW"),
                       ("supported-models.html", "en"), ("supported-models.zh-TW.html", "zh-TW")):
        response = client.get(f"/static/help/{name}?theme=dark")
        assert response.status_code == 200
        assert response.headers["Cache-Control"] == "no-store"
        assert "text/html" in response.headers["content-type"]
        assert f'<html lang="{lang}">' in response.text
    css = client.get("/static/help/help.css")
    assert css.status_code == 200 and css.headers["Cache-Control"] == "no-store"
    assert client.get("/static/help/missing.html").status_code == 404
    assert client.get("/static/help/%2e%2e/%2e%2e/%2e%2e/pyproject.toml").status_code == 404


def _job_request(tmp_path, command="capture-monitor"):
    return {
        "command": command,
        "mode": "simulate",
        "model_id": "keysight-dsox4024a",
        "parameters": {},
        "pc_output_dir": str(tmp_path),
    }


def _event_payload(frame):
    return json.loads(next(line[6:] for line in frame.splitlines() if line.startswith("data: ")))


@pytest.mark.parametrize("exit_code, status", [(0, "completed"), (1, "failed")])
def test_job_events_initial_terminal_and_unknown_job(monkeypatch, tmp_path, exit_code, status):
    manager = JobManager()
    monkeypatch.setattr("scopes_tool_webui.app.job_manager", manager)
    monkeypatch.setattr(
        "scopes_tool_webui.jobs.execute_command",
        lambda *_args, **_kwargs: {
            "exit_code": exit_code, "result": {"value": 42}, "artifacts": [],
        },
    )
    try:
        job = manager.submit(_job_request(tmp_path, "identify"))
        job.future.result(timeout=3)
        client = TestClient(app)
        assert client.get("/api/jobs/missing/events").status_code == 404
        response = client.get(f"/api/jobs/{job.job_id}/events")
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        assert response.headers["cache-control"] == "no-store"
        payload = _event_payload(response.text)
        assert payload["status"] == status
        assert payload["result"]["result"] == {"value": 42}
        assert client.get(f"/api/jobs/{job.job_id}").json() == payload
    finally:
        asyncio.run(manager.shutdown())


def test_monitor_events_push_replay_reset_and_terminal_ack(monkeypatch, tmp_path):
    manager = JobManager()
    monkeypatch.setattr("scopes_tool_webui.app.job_manager", manager)
    started = threading.Event()
    first = threading.Event()
    rest = threading.Event()
    finish = threading.Event()

    def fake_execute(_command, **kwargs):
        report = kwargs["sample_reporter"]
        started.set()
        assert first.wait(5)
        report({"capture_index": 1, "channels": {}, "time_s": [0], "dropped_capture_count": 0})
        assert rest.wait(5)
        for index in (2, 3, 4):
            report({
                "capture_index": index,
                "channels": {},
                "time_s": [0],
                "dropped_capture_count": int(index > 2),
            })
        assert finish.wait(5)
        report({"capture_index": 5, "channels": {}, "time_s": [0], "dropped_capture_count": 1})
        return {"exit_code": 0, "result": {}, "artifacts": []}

    monkeypatch.setattr("scopes_tool_webui.jobs.execute_command", fake_execute)

    async def exercise(job):
        async def next_payload(iterator):
            return _event_payload(await asyncio.wait_for(anext(iterator), timeout=3))

        assert await asyncio.to_thread(started.wait, 3)
        response = await job_events(job.job_id, last_event_id=None)
        stream = response.body_iterator
        try:
            assert (await next_payload(stream))["status"] == "running"
            first.set()
            update = await next_payload(stream)
            assert update["monitor_runtime"]["sequence"] == 1
            assert [item["sequence"] for item in update["monitor_runtime"]["updates"]] == [1]
        finally:
            await stream.aclose()
        # Disconnect must not cancel the job. Allow enough updates to exceed retention.
        rest.set()

        async def wait_for_sequence():
            while job.to_payload()["monitor_runtime"]["sequence"] < 4:
                await asyncio.sleep(0.001)

        await asyncio.wait_for(wait_for_sequence(), timeout=3)
        replay = await job_events(job.job_id, last_event_id="1")
        stream = replay.body_iterator
        try:
            update = await next_payload(stream)
            runtime = update["monitor_runtime"]
            assert update["status"] == "running"
            assert runtime["reset"] is True
            assert [item["sequence"] for item in runtime["updates"]] == [3, 4]
        finally:
            await stream.aclose()
        finish.set()
        await asyncio.to_thread(job.future.result, 3)

        # A client that missed the final event can still reconnect and get it.
        for _ in range(2):
            replay = await job_events(job.job_id, last_event_id="4")
            stream = replay.body_iterator
            try:
                payload = await next_payload(stream)
                assert payload["status"] == "completed"
                assert [item["sequence"] for item in payload["monitor_runtime"]["updates"]] == [5]
            finally:
                await stream.aclose()

    try:
        job = manager.submit(_job_request(tmp_path))
        asyncio.run(exercise(job))
        client = TestClient(app)
        # Losing a recovery GET response must leave the last chunk replayable.
        recovery_url = f"/api/jobs/{job.job_id}?after_sequence=4&release_monitor=false"
        for _ in range(2):
            recovered = client.get(recovery_url).json()["monitor_runtime"]
            assert [item["sequence"] for item in recovered["updates"]] == [5]
        replay = client.get(f"/api/jobs/{job.job_id}/events?after_sequence=4")
        assert [item["sequence"] for item in
                _event_payload(replay.text)["monitor_runtime"]["updates"]] == [5]
        ack = client.get(f"/api/jobs/{job.job_id}?after_sequence=5")
        assert ack.json()["monitor_runtime"]["updates"] == []
        assert client.get(f"/api/jobs/{job.job_id}").json()["monitor_runtime"]["updates"] == []
    finally:
        first.set()
        rest.set()
        finish.set()
        asyncio.run(manager.shutdown())


@pytest.mark.parametrize("release", ["submit", "get", "ack", "abandoned"])
def test_terminal_monitor_release_preserves_active_streams(monkeypatch, tmp_path, release):
    if release == "abandoned":
        monkeypatch.setattr("scopes_tool_webui.jobs._MONITOR_RECOVERY_SECONDS", 3.0)
    manager = JobManager()
    monkeypatch.setattr("scopes_tool_webui.app.job_manager", manager)
    started = threading.Event()
    finish = threading.Event()

    def fake_execute(_command, **kwargs):
        if not started.is_set():
            started.set()
            assert finish.wait(5)
            kwargs["sample_reporter"]({
                "capture_index": 1, "channels": {}, "time_s": [0],
                "dropped_capture_count": 0,
            })
        return {"exit_code": 0, "result": {}, "artifacts": []}

    monkeypatch.setattr("scopes_tool_webui.jobs.execute_command", fake_execute)
    client = TestClient(app)

    async def exercise(job):
        async def next_payload(stream):
            return _event_payload(await asyncio.wait_for(anext(stream), 3))

        async def get_runtime(query=""):
            response = await asyncio.to_thread(client.get, f"/api/jobs/{job.job_id}{query}")
            assert response.status_code == 200
            return response.json()["monitor_runtime"]

        def assert_final(payload):
            assert payload["status"] == "completed"
            runtime = payload["monitor_runtime"]
            assert runtime["sequence"] == 1
            assert not runtime["reset"]
            assert [item["sequence"] for item in runtime["updates"]] == [1]

        assert await asyncio.to_thread(started.wait, 3)
        first = (await job_events(job.job_id, last_event_id=None)).body_iterator
        second = (await job_events(job.job_id, last_event_id=None)).body_iterator
        try:
            assert (await next_payload(first))["status"] == "running"
            assert (await next_payload(second))["status"] == "running"
            finish.set()
            await asyncio.to_thread(job.future.result, 3)

            if release == "abandoned":
                await first.aclose()
                await second.aclose()
                manager.submit(_job_request(tmp_path))
                assert job.to_payload(release_monitor=False)["monitor_runtime"]["updates"]

                async def wait_for_release():
                    while job.to_payload(release_monitor=False)["monitor_runtime"]["updates"]:
                        await asyncio.sleep(0.02)

                await asyncio.wait_for(wait_for_release(), 6)
                expired = job.to_payload(release_monitor=False)["monitor_runtime"]
                assert expired["sequence"] == 1
                assert expired["reset"] is True
                assert expired["updates"] == []
                return

            if release == "submit":
                manager.submit(_job_request(tmp_path))
            if release in {"submit", "get"}:
                runtime = await get_runtime()
                assert [item["sequence"] for item in runtime["updates"]] == [1]
                assert (await get_runtime())["updates"] == []

            assert_final(await next_payload(first))
            if release == "ack":
                assert (await get_runtime("?after_sequence=1"))["updates"] == []

            with pytest.raises(StopAsyncIteration):
                await asyncio.wait_for(anext(first), 3)
            # The other active stream still owns delivery of the retained data.
            runtime = await get_runtime("?release_monitor=false")
            assert [item["sequence"] for item in runtime["updates"]] == [1]
            assert_final(await next_payload(second))
            with pytest.raises(StopAsyncIteration):
                await asyncio.wait_for(anext(second), 3)
            assert (await get_runtime("?release_monitor=false"))["updates"] == []
        finally:
            await first.aclose()
            await second.aclose()

    try:
        job = manager.submit(_job_request(tmp_path))
        asyncio.run(exercise(job))
    finally:
        finish.set()
        asyncio.run(manager.shutdown())


@pytest.mark.parametrize(
    "connection, status",
    [
        ("late", "completed"), ("late", "failed"), ("late", "cancelled"),
        ("disconnect", "completed"), ("disconnect", "failed"), ("disconnect", "cancelled"),
        ("active", "completed"),
    ],
)
def test_overlapping_monitor_jobs_release_superseded_windows(monkeypatch, tmp_path, connection, status):
    manager = JobManager()
    monkeypatch.setattr("scopes_tool_webui.app.job_manager", manager)
    monkeypatch.setattr("scopes_tool_webui.jobs._MONITOR_RECOVERY_SECONDS", 3.0)
    started = threading.Event()
    finish = threading.Event()

    def fake_execute(_command, **kwargs):
        first = not started.is_set()
        report = kwargs["sample_reporter"]
        report({"capture_index": 1, "channels": {}, "time_s": [0], "dropped_capture_count": 0})
        if first:
            started.set()
            assert finish.wait(5)
        report({"capture_index": 2, "channels": {}, "time_s": [0], "dropped_capture_count": 0})
        return {"exit_code": int(first and status == "failed"), "result": {}, "artifacts": []}

    monkeypatch.setattr("scopes_tool_webui.jobs.execute_command", fake_execute)

    async def exercise():
        first = manager.submit(_job_request(tmp_path))
        assert await asyncio.to_thread(started.wait, 3)
        stream = None
        try:
            if connection != "late":
                stream = (await job_events(first.job_id, last_event_id=None)).body_iterator
                initial = _event_payload(await asyncio.wait_for(anext(stream), 3))
                assert initial["status"] == "running"
                assert [item["sequence"] for item in initial["monitor_runtime"]["updates"]] == [1]
            jobs = [first] + [manager.submit(_job_request(tmp_path)) for _ in range(5)]
            if connection == "disconnect":
                await stream.aclose()
                stream = None
            if status == "cancelled":
                assert manager.cancel(first.job_id)[2]
            finish.set()
            for job in jobs:
                await asyncio.to_thread(job.future.result, 3)
            if stream is None:
                cursor = "1" if connection == "disconnect" else None
                stream = (await job_events(first.job_id, last_event_id=cursor)).body_iterator
            final = _event_payload(await asyncio.wait_for(anext(stream), 3))
            assert final["status"] == status
            runtime = final["monitor_runtime"]
            assert runtime["sequence"] == 2
            assert not runtime["reset"]
            assert runtime["summary"]["capture_index"] == 2
            expected = [1, 2] if connection == "late" else [2]
            assert [item["sequence"] for item in runtime["updates"]] == expected
            with pytest.raises(StopAsyncIteration):
                await asyncio.wait_for(anext(stream), 3)
            # Acknowledgment releases the first window immediately; all other
            # superseded, unacknowledged windows expire without another submit.
            assert first.to_payload(after_sequence=2)["monitor_runtime"]["updates"] == []
            assert first.to_payload(release_monitor=False)["monitor_runtime"]["updates"] == []

            async def wait_for_release():
                while any(
                    job.to_payload(release_monitor=False)["monitor_runtime"]["updates"]
                    for job in jobs[:-1]
                ):
                    await asyncio.sleep(0.02)

            await asyncio.wait_for(wait_for_release(), 6)
            assert len(jobs[-1].to_payload(release_monitor=False)["monitor_runtime"]["updates"]) == 2
        finally:
            if stream is not None:
                await stream.aclose()

    try:
        asyncio.run(exercise())
    finally:
        finish.set()
        asyncio.run(manager.shutdown())


@pytest.mark.parametrize("release, arrival", [("ack", "early"), ("expire", "early"), ("ack", "late")])
def test_event_stream_capacity_leaves_rest_control_available(monkeypatch, tmp_path, release, arrival):
    manager = JobManager()
    monkeypatch.setattr("scopes_tool_webui.app.job_manager", manager)
    if release == "expire":
        monkeypatch.setattr("scopes_tool_webui.jobs._MONITOR_RECOVERY_SECONDS", 3.0)
    started = threading.Event()
    finish = threading.Event()
    monitor_sample = threading.Event()
    finish_monitor = threading.Event()

    def fake_execute(command, **kwargs):
        if command == "capture-monitor":
            report = kwargs["sample_reporter"]
            report({"capture_index": 1, "channels": {}, "time_s": [0], "dropped_capture_count": 0})
            monitor_sample.set()
            assert finish_monitor.wait(5)
            report({"capture_index": 2, "channels": {}, "time_s": [0], "dropped_capture_count": 0})
        else:
            started.set()
            while not kwargs["stop_requested"]() and not finish.wait(0.01):
                pass
        return {"exit_code": 0, "result": {}, "artifacts": []}

    monkeypatch.setattr("scopes_tool_webui.jobs.execute_command", fake_execute)

    async def exercise(job):
        with socket.create_server(("127.0.0.1", 0)) as listener:
            port = listener.getsockname()[1]
            instance = server.create_uvicorn_server(port)
            task = asyncio.create_task(instance.serve(sockets=[listener]))
            connections = []
            responses = []

            async def request(method, path):
                connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                connections.append(connection)
                await asyncio.to_thread(connection.request, method, path)
                response = await asyncio.to_thread(connection.getresponse)
                responses.append(response)
                return response

            async def wait_for_start():
                while not instance.started:
                    if task.done():
                        await task
                        raise AssertionError("Server exited before startup")
                    await asyncio.sleep(0.01)

            try:
                await asyncio.wait_for(wait_for_start(), 5)
                path = f"/api/jobs/{job.job_id}/events"
                for _ in range(4):
                    response = await request("GET", path)
                    assert response.status == 200
                for _ in range(2):
                    response = await request("GET", path)
                    assert response.status == 503
                    await asyncio.to_thread(response.read)
                # REST remains available with four long-lived responses.
                recovery = await request("GET", f"/api/jobs/{job.job_id}?release_monitor=false")
                assert recovery.status == 200
                assert json.loads(await asyncio.to_thread(recovery.read))["status"] == "running"
                # A rejected Monitor is still being observed through recovery GETs.
                monitor = manager.submit(_job_request(tmp_path))
                assert await asyncio.to_thread(monitor_sample.wait, 3)
                monitor_path = f"/api/jobs/{monitor.job_id}"
                if arrival == "early":
                    denied = await request("GET", f"{monitor_path}/events")
                    assert denied.status == 503
                    await asyncio.to_thread(denied.read)
                    recovery = await request("GET", f"{monitor_path}?release_monitor=false")
                    initial = json.loads(await asyncio.to_thread(recovery.read))
                    assert initial["status"] == "running"
                    assert [item["sequence"] for item in initial["monitor_runtime"]["updates"]] == [1]
                    assert not monitor.listeners

                newer = manager.submit(_job_request(tmp_path))
                finish_monitor.set()
                await asyncio.to_thread(monitor.future.result, 3)
                await asyncio.to_thread(newer.future.result, 3)

                if arrival == "late":
                    denied = await request("GET", f"{monitor_path}/events")
                    assert denied.status == 503
                    await asyncio.to_thread(denied.read)
                cursor = 1 if arrival == "early" else 0
                recovery = await request(
                    "GET", f"{monitor_path}?after_sequence={cursor}&release_monitor=false"
                )
                final = json.loads(await asyncio.to_thread(recovery.read))
                assert final["status"] == "completed"
                runtime = final["monitor_runtime"]
                assert runtime["sequence"] == 2
                assert not runtime["reset"]
                expected = [2] if arrival == "early" else [1, 2]
                assert [item["sequence"] for item in runtime["updates"]] == expected
                assert runtime["summary"]["capture_index"] == 2
                if release == "ack":
                    ack = await request("GET", f"{monitor_path}?after_sequence=2")
                    assert json.loads(await asyncio.to_thread(ack.read))["monitor_runtime"]["updates"] == []
                else:
                    # No more requests: the abandoned recovery window must expire
                    # even if the operator never submits another Monitor.
                    async def wait_for_release():
                        while monitor.to_payload(release_monitor=False)["monitor_runtime"]["updates"]:
                            await asyncio.sleep(0.02)

                    await asyncio.wait_for(wait_for_release(), 6)
                assert monitor.to_payload(release_monitor=False)["monitor_runtime"]["updates"] == []
                assert len(newer.to_payload(release_monitor=False)["monitor_runtime"]["updates"]) == 2

                cancelled = await request("POST", f"/api/jobs/{job.job_id}/cancel")
                assert cancelled.status == 200
                assert json.loads(await asyncio.to_thread(cancelled.read))["ok"]
                await asyncio.to_thread(job.future.result, 3)
                assert job.to_payload()["status"] == "cancelled"
                # After terminal delivery, the released slots admit a new stream.
                for response in responses[:4]:
                    await asyncio.to_thread(response.read)
                replay = await request("GET", path)
                assert replay.status == 200
                assert _event_payload((await asyncio.to_thread(replay.read)).decode())[
                    "status"
                ] == "cancelled"
            finally:
                finish.set()
                finish_monitor.set()
                for response in responses:
                    response.close()
                for connection in connections:
                    connection.close()
                instance.should_exit = True
                await asyncio.wait_for(task, 6)

    try:
        # Keep the capacity blocker independent of the simulated instrument lock.
        job = manager.submit({**_job_request(tmp_path, "measure-log"), "mode": "dry-run"})
        assert started.wait(3)
        asyncio.run(exercise(job))
    finally:
        finish.set()
        finish_monitor.set()
        asyncio.run(manager.shutdown())


def test_job_events_progress_and_cancelled_terminal(monkeypatch, tmp_path):
    from scopes_tool_core.workflow import WorkflowProgress

    manager = JobManager()
    monkeypatch.setattr("scopes_tool_webui.app.job_manager", manager)
    started = threading.Event()
    report = threading.Event()
    finish = threading.Event()

    def fake_execute(_command, **kwargs):
        started.set()
        assert report.wait(5)
        kwargs["progress_reporter"](WorkflowProgress(
            completed_count=1, total_count=2, elapsed_seconds=0.1,
        ))
        assert finish.wait(5)
        assert kwargs["stop_requested"]()
        return {"exit_code": 0, "result": {}, "artifacts": []}

    monkeypatch.setattr("scopes_tool_webui.jobs.execute_command", fake_execute)

    async def exercise(job):
        assert await asyncio.to_thread(started.wait, 3)
        response = await job_events(job.job_id, last_event_id=None)
        stream = response.body_iterator
        try:
            assert _event_payload(await asyncio.wait_for(anext(stream), 3))["status"] == "running"
            report.set()
            payload = _event_payload(await asyncio.wait_for(anext(stream), 3))
            assert payload["progress"]["completed_count"] == 1
            assert manager.cancel(job.job_id)[0] == "running"
            finish.set()
            payload = _event_payload(await asyncio.wait_for(anext(stream), 3))
            assert payload["status"] == "cancelled"
            with pytest.raises(StopAsyncIteration):
                await anext(stream)
        finally:
            await stream.aclose()

    try:
        job = manager.submit(_job_request(tmp_path, "measure-log"))
        asyncio.run(exercise(job))
    finally:
        report.set()
        finish.set()
        asyncio.run(manager.shutdown())


def test_standalone_shutdown_finishes_active_job_stream(monkeypatch, tmp_path):
    manager = JobManager()
    monkeypatch.setattr("scopes_tool_webui.app.job_manager", manager)
    release = threading.Event()
    started = threading.Event()

    def fake_execute(_command, **kwargs):
        started.set()
        while not kwargs["stop_requested"]():
            if release.wait(0.01):
                break
        return {"exit_code": 0, "result": {}, "artifacts": []}

    monkeypatch.setattr("scopes_tool_webui.jobs.execute_command", fake_execute)

    async def exercise(job):
        with socket.create_server(("127.0.0.1", 0)) as listener:
            port = listener.getsockname()[1]
            instance = server.create_uvicorn_server(port)
            task = asyncio.create_task(instance.serve(sockets=[listener]))
            connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)

            def read_event(response):
                while line := response.readline():
                    if line.startswith(b"data: "):
                        return json.loads(line[6:])
                raise AssertionError("SSE ended before the expected job event")

            async def wait_for_start():
                while not instance.started:
                    if task.done():
                        await task
                        raise AssertionError("Server exited before startup")
                    await asyncio.sleep(0.01)

            try:
                await asyncio.wait_for(wait_for_start(), 5)
                await asyncio.to_thread(connection.request, "GET", f"/api/jobs/{job.job_id}/events")
                response = await asyncio.to_thread(connection.getresponse)
                assert response.status == 200
                assert (await asyncio.to_thread(read_event, response))["status"] == "running"
                instance.should_exit = True
                terminal = await asyncio.to_thread(read_event, response)
                assert terminal["status"] == "cancelled"
                await asyncio.wait_for(asyncio.shield(task), 5)
                assert job.to_payload()["status"] == "cancelled"
            finally:
                connection.close()
                release.set()
                instance.should_exit = True
                await asyncio.wait_for(task, 6)

    try:
        job = manager.submit(_job_request(tmp_path, "measure-log"))
        assert started.wait(3)
        asyncio.run(exercise(job))
    finally:
        release.set()
        asyncio.run(manager.shutdown())


@pytest.mark.parametrize("entrypoint", ["desktop", "launcher"])
def test_slow_event_stream_does_not_block_owned_server_shutdown(monkeypatch, entrypoint):
    from fastapi import FastAPI
    from fastapi.responses import StreamingResponse

    from scopes_tool_webui import _desktop_host, launcher

    owner = _desktop_host if entrypoint == "desktop" else launcher

    async def exercise():
        test_app = FastAPI()
        connected = asyncio.Event()
        finish = asyncio.Event()
        sending = asyncio.Event()

        @test_app.get("/events")
        async def events():
            async def frames():
                connected.set()
                yield b"data: running\n\n"
                await finish.wait()
                sending.set()
                # Force socket backpressure; the client deliberately never reads.
                yield b"data: " + b"x" * (32 * 1024 * 1024) + b"\n\n"

            return StreamingResponse(frames(), media_type="text/event-stream")

        monkeypatch.setattr("scopes_tool_webui.app.app", test_app)
        with socket.create_server(("127.0.0.1", 0)) as listener:
            instance = owner.create_uvicorn_server(listener.getsockname()[1])
            task = asyncio.create_task(instance.serve(sockets=[listener]))
            with socket.socket() as client:
                client.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1024)
                client.setblocking(False)
                loop = asyncio.get_running_loop()

                async def wait_for_start():
                    while not instance.started:
                        if task.done():
                            await task
                            raise AssertionError("Server exited before startup")
                        await asyncio.sleep(0.01)

                try:
                    await asyncio.wait_for(wait_for_start(), 5)
                    await loop.sock_connect(client, listener.getsockname())
                    await loop.sock_sendall(
                        client, b"GET /events HTTP/1.1\r\nHost: localhost\r\n\r\n"
                    )
                    await asyncio.wait_for(connected.wait(), 3)
                    # Model the HTTP shutdown after the owner has cleaned its jobs.
                    finish.set()
                    await asyncio.wait_for(sending.wait(), 3)
                    instance.should_exit = True
                    await asyncio.wait_for(
                        asyncio.shield(task), timeout=owner.SERVER_JOIN_TIMEOUT_S
                    )
                finally:
                    client.close()
                    finish.set()
                    instance.should_exit = True
                    await asyncio.wait_for(task, 6)

    asyncio.run(exercise())


@pytest.mark.parametrize(("command", "parameters", "extra"), [
    ("identify", {}, {"mod": "simulate"}),
    ("identify", {}, {"model": "keysight-dsox4024a"}),
    ("identify", {}, {"mode": "simulate", "extra": 1}),
    ("identify", {"extra": 1}, {}),
    ("capture-monitor", {"channels": "9", "count": 1, "retention_points": 1000}, {}),
    ("capture-monitor", {"channels": [9], "count": 1, "retention_points": 1000}, {}),
    ("capture-monitor", {"channels": [1, "x"], "count": 1, "retention_points": 1000}, {}),
    ("capture-monitor", {"channels": [1], "count": 1, "retention_points": 1001}, {}),
    ("capture-monitor", {"channels": [1], "count": 1, "retention_points": 1e15}, {}),
    ("measure-log", {}, {}),
    ("measure-log", {"count": 1, "channels": [1, "x"]}, {}),
    ("measure-log", {"count": 1, "channels": [9]}, {}),
    ("measure-log", {"count": 1, "items": ["bad"]}, {}),
    ("measure-log", {"count": 1, "pairs": ["bad"]}, {}),
    ("measure-log", {"count": 1, "pairs": ["1:1"]}, {}),
    ("measure-log", {"count": 1, "pairs": ["1:9"]}, {}),
    ("measure-log", {"count": 1, "pair_items": "vpp"}, {}),
    ("segmented-memory", {"action": "enable"}, {}),
    ("segmented-memory", {"action": "select"}, {}),
    ("segmented-memory", {"action": "query", "segments": 2}, {}),
    ("segmented-memory", {"action": "select", "index": 10**9}, {}),
    ("segmented-capture", {"segments": 10**9}, {}),
])
def test_invalid_job_is_rejected_before_submission(monkeypatch, command, parameters, extra):
    manager = JobManager()

    def unexpected_submit(_request):
        pytest.fail("invalid request reached job submission")

    monkeypatch.setattr(manager, "submit", unexpected_submit)
    monkeypatch.setattr("scopes_tool_webui.app.job_manager", manager)
    response = TestClient(app).post("/api/jobs", json={
        "command": command,
        "resource": "TCPIP0::scope.invalid::INSTR",
        "parameters": parameters,
        **extra,
    })
    assert response.status_code == 400, response.text
