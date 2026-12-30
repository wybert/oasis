# =========== Copyright 2023 @ CAMEL-AI.org. All Rights Reserved. ===========
# Licensed under the Apache License, Version 2.0 (the “License”);
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an “AS IS” BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
# =========== Copyright 2023 @ CAMEL-AI.org. All Rights Reserved. ===========
import asyncio
import functools
import json
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from camel.models import ModelFactory, ModelManager
from camel.types import ModelPlatformType


def create_model_urls(server_config):
    urls = []
    for server in server_config:
        host = server['host']
        for port in server['ports']:
            url = f"http://{host}:{port}/v1"
            urls.append(url)
    return urls


class ContextLimitedModelManager(ModelManager):

    def __init__(self, *args, context_window: int, **kwargs):
        super().__init__(*args, **kwargs)
        self._context_window = context_window

    @property
    def token_limit(self):
        return self._context_window


def create_model_manager(inference_configs):
    metrics_path = inference_configs.get("metrics_path")
    if metrics_path:
        Path(metrics_path).parent.mkdir(parents=True, exist_ok=True)
        Path(metrics_path).unlink(missing_ok=True)
    write_lock = threading.Lock()
    models = []
    for backend in inference_configs["backends"]:
        backend = backend.copy()
        api_key_env = backend.pop("api_key_env", None)
        min_request_interval = backend.pop("min_request_interval", 0)
        api_key = os.environ[api_key_env] if api_key_env else "not-required"
        rate_lock = asyncio.Lock()
        next_request_at = [0.0]
        model = ModelFactory.create(
            model_platform=ModelPlatformType.OPENAI_COMPATIBLE_MODEL,
            api_key=api_key,
            **backend,
        )
        if metrics_path:
            def record(model, started_at, response=None, error=None):
                usage = getattr(response, "usage", None)
                if usage is not None and hasattr(usage, "model_dump"):
                    usage = usage.model_dump()
                entry = {
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "model": str(model.model_type),
                    "duration_seconds": time.perf_counter() - started_at,
                    "usage": usage,
                }
                if error is not None:
                    entry["error"] = f"{type(error).__name__}: {error}"
                with write_lock:
                    with open(metrics_path, "a", encoding="utf-8") as file:
                        file.write(json.dumps(entry, ensure_ascii=False) + "\n")

            original_run = model.run
            original_arun = model.arun

            @functools.wraps(original_run)
            def timed_run(*args, _model=model, _run=original_run, **kwargs):
                started_at = time.perf_counter()
                try:
                    response = _run(*args, **kwargs)
                except Exception as exc:
                    record(_model, started_at, error=exc)
                    raise
                record(_model, started_at, response=response)
                return response

            @functools.wraps(original_arun)
            async def timed_arun(*args, _model=model, _arun=original_arun,
                                 _interval=min_request_interval,
                                 _rate_lock=rate_lock,
                                 _next_request_at=next_request_at, **kwargs):
                if _interval:
                    async with _rate_lock:
                        delay = _next_request_at[0] - time.perf_counter()
                        if delay > 0:
                            await asyncio.sleep(delay)
                        _next_request_at[0] = time.perf_counter() + _interval
                started_at = time.perf_counter()
                try:
                    response = await _arun(*args, **kwargs)
                except Exception as exc:
                    record(_model, started_at, error=exc)
                    raise
                record(_model, started_at, response=response)
                return response

            model.run = timed_run
            model.arun = timed_arun
        models.append(model)
    manager_class = (ContextLimitedModelManager
                     if "context_window" in inference_configs else ModelManager)
    kwargs = {}
    if manager_class is ContextLimitedModelManager:
        kwargs["context_window"] = inference_configs["context_window"]
    return manager_class(
        models=models,
        scheduling_strategy=inference_configs.get("scheduling_strategy",
                                                  "round_robin"),
        **kwargs,
    )
