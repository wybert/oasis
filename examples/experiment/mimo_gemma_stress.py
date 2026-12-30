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
import argparse
import asyncio
import json
import os
import resource
import time
from collections import Counter
from pathlib import Path

from utils import create_model_manager

import oasis
from oasis import (ActionType, AgentGraph, ManualAction, SocialAgent, UserInfo)


async def run_stress_test(num_agents: int, semaphore: int, output_dir: str,
                          full_actions: bool, backend: str,
                          local_url: str) -> None:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    metrics_path = output / f"requests_{num_agents}.jsonl"
    backends = [{
        "model_type": "gemma4-e2b-16k",
        "url": local_url,
        "timeout": 120,
        "model_config_dict": {
            "max_tokens": 1024,
            "temperature": 0.0,
            "extra_body": {
                "chat_template_kwargs": {
                    "enable_thinking": False
                }
            },
        },
    }]
    if backend == "dual":
        backends.insert(0, {
            "model_type": "mimo-v2.6-flash",
            "url": "https://token-plan-cn.xiaomimimo.com/v1",
            "api_key_env": "MIMO_API_KEY",
            "timeout": 120,
            "min_request_interval": 0.6,
            "model_config_dict": {
                "max_completion_tokens": 1024,
                "extra_body": {
                    "thinking": {
                        "type": "disabled"
                    }
                },
            },
        })
    model = create_model_manager({
        "scheduling_strategy": "round_robin",
        "metrics_path": str(metrics_path),
        "context_window": 16384,
        "backends": backends,
    })
    total_started_at = time.perf_counter()
    graph = AgentGraph()
    actions = [
        ActionType.LIKE_POST,
        ActionType.DO_NOTHING,
        ActionType.REFRESH,
    ]
    if full_actions:
        actions.append(ActionType.CREATE_COMMENT)
    for agent_id in range(num_agents):
        graph.add_agent(
            SocialAgent(
                agent_id=agent_id,
                user_info=UserInfo(
                    user_name=f"stress_agent_{agent_id}",
                    name=f"Stress Agent {agent_id}",
                    description="A technology enthusiast participating in a "
                    "social media simulation.",
                    profile=None,
                    recsys_type="reddit",
                ),
                agent_graph=graph,
                model=model,
                available_actions=actions,
            ))

    db_path = output / f"stress_{num_agents}.db"
    if db_path.exists():
        db_path.unlink()
    os.environ["OASIS_DB_PATH"] = str(db_path.absolute())
    env = oasis.make(
        agent_graph=graph,
        platform=oasis.DefaultPlatformType.REDDIT,
        database_path=str(db_path),
        semaphore=semaphore,
    )
    await env.reset()
    setup_seconds = time.perf_counter() - total_started_at

    posts = [
        ManualAction(
            action_type=ActionType.CREATE_POST,
            action_args={
                "content": f"Stress-test discussion post {post_id} about "
                "artificial intelligence and social platforms."
            },
        ) for post_id in range(min(5, num_agents))
    ]
    await env.step({graph.get_agent(0): posts})
    await env.platform.update_rec_table()

    inference_started_at = time.perf_counter()
    responses = await asyncio.gather(
        *(env._perform_llm_action(agent) for _, agent in graph.get_agents()))
    inference_seconds = time.perf_counter() - inference_started_at
    await env.close()

    outcome = Counter()
    errors = Counter()
    for response in responses:
        if isinstance(response, Exception):
            outcome["error"] += 1
            errors[type(response).__name__] += 1
        elif response is None:
            outcome["empty_response"] += 1
        elif response.info.get("tool_calls"):
            outcome["tool_call"] += 1
        else:
            outcome["no_tool_call"] += 1

    rows = [
        json.loads(line)
        for line in metrics_path.read_text(encoding="utf-8").splitlines()
    ]
    model_stats = {}
    for model_name in sorted({row["model"] for row in rows}):
        model_rows = [row for row in rows if row["model"] == model_name]
        model_stats[model_name] = {
            "requests": len(model_rows),
            "errors": sum("error" in row for row in model_rows),
            "request_seconds": sum(row["duration_seconds"]
                                   for row in model_rows),
            "usage": {
                key: sum((row.get("usage") or {}).get(key, 0) or 0
                         for row in model_rows)
                for key in ["prompt_tokens", "completion_tokens", "total_tokens"]
            },
            "cached_tokens": sum(
                ((row.get("usage") or {}).get("prompt_tokens_details") or {})
                .get("cached_tokens") or 0 for row in model_rows),
        }
    summary = {
        "num_agents": num_agents,
        "semaphore": semaphore,
        "full_actions": full_actions,
        "backend": backend,
        "local_url": local_url,
        "setup_seconds": setup_seconds,
        "inference_seconds": inference_seconds,
        "total_seconds": time.perf_counter() - total_started_at,
        "agent_throughput_per_second": num_agents / inference_seconds,
        "successful_tool_calls_per_second": outcome["tool_call"] /
        inference_seconds,
        "outcomes": dict(outcome),
        "errors": dict(errors),
        "models": model_stats,
        "max_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024,
        "database": str(db_path),
        "requests": str(metrics_path),
    }
    summary_path = output / f"summary_{num_agents}.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--num-agents", type=int, required=True)
    parser.add_argument("--semaphore", type=int, default=128)
    parser.add_argument("--output-dir", default="data/stress")
    parser.add_argument("--full-actions", action="store_true")
    parser.add_argument("--backend", choices=["dual", "local"], default="dual")
    parser.add_argument("--local-url", default="http://127.0.0.1:8083/v1")
    args = parser.parse_args()
    asyncio.run(run_stress_test(args.num_agents, args.semaphore,
                                args.output_dir, args.full_actions,
                                args.backend, args.local_url))
