"""A revision-aware local font worker. Run with python -m typecraft.worker."""

import base64
import json
import sys
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from threading import Lock

from . import project, provider, studio
from .compiler import FORMATS, compile_font
from .document import Document, History, StaleRevision
from .prompt import plan

MAX_FRAME = 8 * 1024 * 1024
_BASE = {"id", "projectId", "method", "expectedRevision"}
_PARAMS = {
    "drawing": {"glyph", "drawing"},
    "model": {"prompt", "provider"}, "credential": {"provider", "secret"},
    "state": set(), "prompt": {"prompt"}, "export": {"format"},
    "undo": set(), "redo": set(), "restore": {"revision"}, "reset": set(),
    "save": {"includeChat"}, "open": {"project"}, "cancel": {"targetId"}, "shutdown": set(),
}
Emit = Callable[[dict], None]


def _id(value) -> str:
    return value if isinstance(value, str) and 0 < len(value) <= 128 else ""


def _validate(r: dict) -> None:
    method = r.get("method")
    if not _id(r.get("id")) or not _id(r.get("projectId")):
        raise ValueError("Expected nonempty id and projectId strings of at most 128 characters")
    if method == "studio":
        studio.validate(r, _BASE)
    elif not isinstance(method, str) or method not in _PARAMS or r.keys() - _BASE - _PARAMS[method]:
        raise ValueError("Unknown method or unexpected request fields")
    if type(r.get("expectedRevision")) is not int or r["expectedRevision"] < 0:
        raise ValueError("Expected a nonnegative expectedRevision")
    if method == "export" and r.get("format", "ttf") not in FORMATS:
        raise ValueError("Unsupported export format")
    if method == "cancel" and not _id(r.get("targetId")):
        raise ValueError("Expected targetId")
    if method == "open" and not isinstance(r.get("project"), str):
        raise ValueError("Expected base64 project data")
    if method == "save" and type(r.get("includeChat", False)) is not bool:
        raise ValueError("Expected boolean includeChat")
    if method == "drawing" and "drawing" not in r:
        raise ValueError("Supply a drawing or explicitly unlock with null")
    if method == "restore" and type(r.get("revision")) is not int:
        raise ValueError("Expected revision")


def _encode(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


@dataclass
class _Job:
    request: dict
    reply: Emit
    future: Future | None = None


class Worker:
    """Own one History. Dispatch quickly and serialize compilation off the input thread."""

    def __init__(self, history: History | None = None, *, compiler=compile_font):
        self.history = history or History(Document("Orbit"))
        self._compiler = compiler
        self._project_id = None
        self._lock = Lock()
        self._pool = ThreadPoolExecutor(max_workers=1)
        self._seen = deque(maxlen=1024)
        self._pending = None
        self._proof = None
        self._proof_report = {}
        self._glyphs = {}
        self.closed = False

    def _result(self, **fields) -> dict:
        h = self.history
        snapshot = h.snapshot(include_chat=True)
        prompts = {t["revision"]: t["prompt"] for t in snapshot["chat"]}
        history = [{"revision": 0, "label": h.at(0).family}]
        for rev, event in enumerate(snapshot["events"], 1):
            label = prompts.get(rev, event["action"].capitalize())
            if event["action"] == "restore":
                label += f" revision {event['revision']}"
            history.append({"revision": rev, "label": label})
        return dict(type="result", revision=h.revision, document=h.current.to_dict(),
                    canUndo=h.can_undo, canRedo=h.can_redo, history=history, **fields)

    def _error(self, code, message) -> dict:
        return dict(type="error", code=code, message=message, revision=self.history.revision)

    def _cancel(self) -> None:
        if job := self._pending:
            # Native outline operations cannot be interrupted halfway. Invalidate
            # the job first, so even an already running build can never commit.
            self._pending = None
            job.future.cancel()
            job.reply(self._error("CANCELLED", "Build cancelled"))

    def submit(self, request: dict, emit: Emit) -> None:
        """Emit progress followed by one result/error. Emit must be quick and non-reentrant."""
        r = dict(request) if isinstance(request, dict) else {}
        ids = dict(id=_id(r.get("id")), projectId=_id(r.get("projectId")))

        def reply(event):
            emit(ids | event)

        with self._lock:
            try:
                _validate(r)
                if self.closed:
                    return reply(self._error("CLOSED", "Worker is closed"))
                if self._project_id is None:
                    self._project_id = r["projectId"]
                if r["projectId"] != self._project_id:
                    return reply(self._error("WRONG_PROJECT", "Use a separate worker for each project"))
                if r["id"] in self._seen:
                    return reply(self._error("DUPLICATE_ID", "Use a new request id"))
                self._seen.append(r["id"])
                method = r["method"]
                if method == "state":
                    return reply(self._result())
                if method == "shutdown":
                    self.closed = True
                    self._cancel()
                    return reply(self._result())
                if method == "cancel":
                    if self._pending and self._pending.request["id"] == r["targetId"]:
                        self._cancel()
                        return reply(self._result())
                    return reply(self._error("NOT_PENDING", "No matching pending job"))
                if r["expectedRevision"] != self.history.revision:
                    return reply(self._error("STALE_REVISION", "Read the current project before retrying"))
                if method == "credential":
                    # An OS credential prompt can block. Never hold the input lock
                    # or put its secret into a job, history entry or response.
                    if self._pending:
                        return reply(self._error("BUSY", "Wait for the build to finish"))
                    self._pool.submit(self._credential, reply, r.get("provider"), r.get("secret"))
                    return
                if method == "save":
                    data = project.dumps(self.history, include_chat=r.get("includeChat", False))
                    return reply(self._result(project=_encode(data)))
                if method == "studio":
                    self._cancel()
                    job = self._pending = _Job(r, reply)
                    reply(dict(type="progress", stage="Preparing lettering", revision=self.history.revision))
                    job.future = self._pool.submit(self._studio, job)
                    return
                fmt = r.get("format", "ttf")
                if method == "export" and fmt == "ttf" and self._proof is not None:
                    return reply(self._result(font=self._proof, format="ttf", glyphs=self._glyphs,
                                              validation=self._proof_report))
                if method == "export" and self._pending:
                    return reply(self._error("BUSY", "Wait for the active build or cancel it"))

                candidate, commit = self._prepare(r)
                self._cancel()
                job = self._pending = _Job(r, reply)
                stage = "planning" if method == "model" else "compiling"
                reply(dict(type="progress", stage=stage, revision=self.history.revision))
                job.future = self._pool.submit(self._build, job, candidate, commit, fmt)
            except project.GeneratedProject as exc:
                reply(self._error("GENERATED_PROJECT", str(exc)))
            except (ValueError, RecursionError) as exc:
                reply(self._error("INVALID_REQUEST", str(exc)))

    def _studio(self, job: _Job) -> None:
        def progress(stage):
            with self._lock:
                if self._pending is job:
                    job.reply(dict(type="progress", stage=stage, revision=self.history.revision))

        try:
            archive, font, view = studio.run(job.request, cancelled=lambda: self._pending is not job,
                                             progress=progress)
            result = dict(project=_encode(archive), font=_encode(font), format="ttf", studio=view)
        except Exception as exc:
            with self._lock:
                if self._pending is job:
                    self._pending = None
                    code = "PROVIDER_FAILED" if isinstance(exc, provider.ProviderError) else "BUILD_FAILED"
                    message = str(exc) if isinstance(exc, ValueError) else "Could not build the lettering proof."
                    job.reply(self._error(code, message))
            return
        with self._lock:
            if self._pending is not job:
                return
            self._pending = None
            if job.request["expectedRevision"] != self.history.revision:
                return job.reply(self._error("STALE_REVISION", "Project changed during compilation"))
            # The studio never changes the preset history or its cached proof.
            event = self._result(**result)
            frame = dict(event, id=job.request["id"], projectId=self._project_id)
            if len(json.dumps(frame, separators=(",", ":"))) + 1 > MAX_FRAME:
                return job.reply(self._error("BUILD_FAILED", "Project too large. Try a smaller selection."))
            job.reply(event)

    def _credential(self, reply, config, secret):
        try:
            provider.credential(config, secret)
        except Exception:
            with self._lock:
                reply(self._error("KEYCHAIN_FAILED", "Check provider settings and unlock the OS keychain."))
        else:
            with self._lock:
                reply(self._result())

    def _prepare(self, r: dict) -> tuple[Document, Callable]:
        h = self.history
        rev, method = r["expectedRevision"], r["method"]
        if method == "open":
            loaded = project.loads(base64.b64decode(r["project"], validate=True))

            def replace():
                self.history = loaded

            return loaded.current, replace
        if method == "drawing":
            ops = [{"op": "drawing", "glyph": r.get("glyph"), "drawing": r["drawing"]}]
            return h.current.apply(ops), lambda: h.apply(ops, expected_revision=rev)
        if method == "prompt":
            text = r.get("prompt")
            ops = plan(text, h.current.to_dict())
            return h.current.apply(ops), lambda: h.apply(ops, expected_revision=rev, prompt=text)
        if method == "undo":
            return h.peek_undo(), lambda: h.undo(expected_revision=rev)
        if method == "redo":
            return h.peek_redo(), lambda: h.redo(expected_revision=rev)
        if method == "restore":
            return h.at(r["revision"]), lambda: h.restore(r["revision"], expected_revision=rev)
        if method == "reset":
            return Document("Orbit"), lambda: h.reset(expected_revision=rev)
        return h.current, lambda: None  # export or snapshot for model planning

    def _build(self, job: _Job, candidate: Document, commit: Callable, fmt: str) -> None:
        try:
            if job.request["method"] == "model":
                r = job.request
                try:
                    ops = provider.plan(r.get("prompt"), candidate.to_dict(), r.get("provider"),
                                        cancelled=lambda: self._pending is not job)
                    candidate = candidate.apply(ops)
                except Exception as exc:
                    message = str(exc) if isinstance(exc, provider.ProviderError) else "Model planning failed"
                    with self._lock:
                        if self._pending is job:
                            self._pending = None
                            job.reply(self._error("PROVIDER_FAILED", message))
                    return
                with self._lock:
                    if self._pending is not job:
                        return
                    job.reply(dict(type="progress", stage="compiling", revision=self.history.revision))
                # Only validated edits enter the project, never the request or response.
                def commit():
                    self.history.apply(ops, expected_revision=r["expectedRevision"])

            glyphs = {}
            report = {}
            options = {}
            if self._compiler is compile_font:
                options["report"] = report
                if fmt == "ttf":
                    options["glyphs"] = glyphs
            data = _encode(self._compiler(candidate.to_dict(), fmt, **options))
        except Exception as exc:
            with self._lock:
                if self._pending is job:
                    self._pending = None
                    job.reply(self._error("BUILD_FAILED", str(exc)))
            return
        with self._lock:
            if self._pending is not job:
                return
            self._pending = None
            try:
                if job.request["expectedRevision"] != self.history.revision:
                    raise StaleRevision("Project changed during compilation")
                commit()
            except StaleRevision as exc:
                return job.reply(self._error("STALE_REVISION", str(exc)))
            if fmt == "ttf":
                self._proof = data
                self._proof_report = report
                self._glyphs = glyphs
            job.reply(self._result(font=data, format=fmt, glyphs=glyphs, validation=report))

    def close(self, *, drain=False) -> None:
        with self._lock:
            self.closed = True
            if not drain:
                self._cancel()
        self._pool.shutdown(wait=True)


def main() -> None:
    worker = Worker()
    stream = sys.stdin.buffer

    def write(event):
        print(json.dumps(event, separators=(",", ":")), flush=True)

    try:
        while not worker.closed:
            line = stream.readline(MAX_FRAME + 1)
            if not line:
                break
            try:
                if len(line) > MAX_FRAME:
                    while line and not line.endswith(b"\n"):
                        line = stream.readline(MAX_FRAME + 1)
                    raise ValueError("Frame too large")
                request = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                request = None
            worker.submit(request, write)
            del request, line  # Drop any credential frame before blocking for the next one.
    finally:
        worker.close(drain=True)


if __name__ == "__main__":
    main()
