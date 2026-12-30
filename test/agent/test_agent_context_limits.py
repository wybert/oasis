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
import pytest
from camel.memories import MemoryRecord
from camel.messages import BaseMessage
from camel.models import ModelFactory
from camel.types import ModelPlatformType, OpenAIBackendRole

from oasis import ActionType, SocialAgent, UserInfo
from oasis.social_agent.agent_environment import SocialEnvironment


def make_agent(message_window_size=None):
    model = ModelFactory.create(
        model_platform=ModelPlatformType.OPENAI_COMPATIBLE_MODEL,
        model_type="local-test",
        url="http://127.0.0.1:8081/v1",
        api_key="not-required",
    )
    return SocialAgent(
        agent_id=0,
        user_info=UserInfo(name="test"),
        model=model,
        available_actions=[ActionType.DO_NOTHING],
        message_window_size=message_window_size,
    )


def test_message_window_limits_retrieved_history():
    agent = make_agent(message_window_size=7)
    for index in range(10):
        message = BaseMessage.make_user_message(
            role_name="User", content=f"message-{index}")
        agent.memory.write_record(
            MemoryRecord(message=message,
                         role_at_backend=OpenAIBackendRole.USER))
    records = agent.memory.retrieve()
    assert len(records) == 8
    assert records[-1].memory_record.message.content == "message-9"


def test_message_window_defaults_to_unbounded():
    agent = make_agent()
    for index in range(10):
        message = BaseMessage.make_user_message(
            role_name="User", content=f"message-{index}")
        agent.memory.write_record(
            MemoryRecord(message=message,
                         role_at_backend=OpenAIBackendRole.USER))
    assert len(agent.memory.retrieve()) == 11


class FakeAction:

    async def refresh(self):
        return {
            "success": True,
            "posts": [{
                "post_id": 1,
                "comments": [{
                    "content": f"comment-{index}"
                } for index in range(25)],
            }],
        }


@pytest.mark.asyncio
async def test_post_environment_limits_comments():
    environment = SocialEnvironment(FakeAction(), max_comments_per_post=10)
    prompt = await environment.get_posts_env()
    assert "comment-14" not in prompt
    assert "comment-15" in prompt
    assert "comment-24" in prompt


@pytest.mark.asyncio
async def test_post_environment_preserves_all_comments_by_default():
    environment = SocialEnvironment(FakeAction())
    prompt = await environment.get_posts_env()
    assert "comment-0" in prompt
    assert "comment-24" in prompt
