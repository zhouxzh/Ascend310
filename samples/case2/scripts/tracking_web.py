"""Serve one shared tracking pipeline for viewers on the local network."""

import argparse
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Event, Lock, Thread

import uvicorn
from fastapi import FastAPI, Response
from fastapi.responses import FileResponse

import tracking_app


class LiveTracking:
    def __init__(self, args):
        self.args = args
        self.stop = Event()
        self.lock = Lock()
        self.jpeg = None
        self.status = {"state": "starting", "model": None, "frames": 0}
        self.thread = Thread(target=self.run, name="tracking-camera", daemon=True)

    def run(self):
        backend = capture = None
        try:
            args = self.args
            labels, class_ids, model, backend, capture, tracker = (
                tracking_app.prepare_tracking_runtime(args, Path(args.model_dir).expanduser().resolve())
            )
            tracking_app.print_tracking_startup(args, labels, class_ids, model, backend, capture)
            pending, pending_ms = capture.first_frame, capture.first_read_ms
            timings = tracking_app.create_timing_totals()
            count = 0
            while not self.stop.is_set():
                frame, read_ms, pending, pending_ms = tracking_app.read_frame(capture, pending, pending_ms)
                if frame is None:
                    raise RuntimeError("视频输入已结束或摄像头读帧失败")
                count += 1
                annotated, fps = tracking_app.render_tracking_frame(
                    args, frame, read_ms, labels, model, backend, tracker,
                    class_ids, timings, count, capture,
                )
                ok, encoded = tracking_app.cv2.imencode(
                    ".jpg", annotated, [tracking_app.cv2.IMWRITE_JPEG_QUALITY, 80]
                )
                if not ok:
                    raise RuntimeError("JPEG编码失败")
                with self.lock:
                    self.jpeg = encoded.tobytes()
                    self.status = {
                        "state": "live", "model": model.name, "frames": count,
                        "width": frame.shape[1], "height": frame.shape[0], "fps": round(fps, 1),
                    }
        except Exception:
            logging.exception("Tracking pipeline failed")
            with self.lock:
                self.jpeg = None
                self.status = {**self.status, "state": "error"}
        finally:
            try:
                if capture is not None:
                    capture.cap.release()
            finally:
                if backend is not None:
                    backend.release()


def create_app(args):
    @asynccontextmanager
    async def lifespan(app):
        worker = LiveTracking(args)
        app.state.worker = worker
        worker.thread.start()
        try:
            yield
        finally:
            worker.stop.set()
            worker.thread.join(timeout=5)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/")
    def index():
        return FileResponse(Path(__file__).resolve().parents[1] / "web" / "index.html")

    @app.get("/api/status")
    def status():
        worker = app.state.worker
        with worker.lock:
            return dict(worker.status, device=args.device)

    @app.get("/api/frame")
    def frame(after: int = 0):
        worker = app.state.worker
        headers = {"Cache-Control": "no-store"}
        with worker.lock:
            if worker.jpeg is None or worker.status["frames"] <= after:
                return Response(status_code=204, headers=headers)
            headers["X-Frame-Number"] = str(worker.status["frames"])
            return Response(worker.jpeg, media_type="image/jpeg", headers=headers)

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5002)
    web_args, tracking_args = parser.parse_known_args()
    args = tracking_app.parse_args(tracking_args)
    uvicorn.run(create_app(args), host=web_args.host, port=web_args.port, access_log=False)
