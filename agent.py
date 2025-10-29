from dotenv import load_dotenv
from livekit import agents
from livekit.agents import AgentSession, Agent, RoomInputOptions, ChatContext
from livekit.plugins import (
    noise_cancellation,
)
from livekit.plugins import google
from prompts import AGENT_INSTRUCTION, SESSION_INSTRUCTION
from tools import get_weather, search_web, send_email
from mem0 import AsyncMemoryClient
import os
import json
import logging

import helpers.date_helper
import helpers.file_helper
import helpers.string_helper
import helpers.validation_helper
load_dotenv()


class Assistant(Agent):
    def __init__(self, chat_ctx=None) -> None:
        super().__init__(
            instructions=AGENT_INSTRUCTION,
            llm=google.beta.realtime.RealtimeModel(
            voice="Aoede",
            temperature=0.8,
        ),
            tools=[
                get_weather,
                search_web,
                send_email
            ],
            chat_ctx=chat_ctx

        )
        


async def entrypoint(ctx: agents.JobContext):
    
    # Memory functionality with graceful fallback
    mem0_client = None
    initial_ctx = ChatContext()
    memory_str = ''
    
    try:
        # Initialize Mem0 client if credentials are available
        api_key = os.getenv("MEM0_API_KEY")
        project_id = os.getenv("MEM0_PROJECT_ID")
        org_id = os.getenv("MEM0_ORG_ID")
        
        if api_key and project_id and org_id:
            logging.info("Initializing Mem0 memory client...")
            mem0_client = AsyncMemoryClient(
                api_key=api_key,
                project_id=project_id,
                org_id=org_id
            )
            
            # Try to retrieve existing memories
            user_name = 'Masum'
            results = await mem0_client.get_all(user_id=user_name)
            
            if results:
                memories = [
                    {
                        "memory": result["memory"],
                        "updated_at": result["updated_at"]
                    }
                    for result in results
                ]
                memory_str = json.dumps(memories)
                logging.info(f"Retrieved {len(results)} memories from Mem0")
                initial_ctx.add_message(
                    role="assistant",
                    content=f"The user's name is {user_name}, and this is relevant context about him: {memory_str}."
                )
            else:
                logging.info("No existing memories found")
        else:
            logging.info("Mem0 credentials not available, continuing without memory")
            
    except Exception as e:
        logging.warning(f"Failed to initialize or retrieve memories: {e}. Continuing without memory.")
        mem0_client = None

    # Shutdown hook for saving memories
    async def save_memories_on_shutdown():
        if mem0_client is None:
            return
            
        try:
            # Get the chat context from the session
            chat_ctx = session._agent.chat_ctx
            messages_formatted = []
            
            for item in chat_ctx.items:
                content_str = ''.join(item.content) if isinstance(item.content, list) else str(item.content)
                
                # Skip if this content was part of the initial memory
                if memory_str and memory_str in content_str:
                    continue
                    
                if item.role in ['user', 'assistant']:
                    messages_formatted.append({
                        "role": item.role,
                        "content": content_str.strip()
                    })
            
            if messages_formatted:
                await mem0_client.add(messages_formatted, user_id="Masum")
                logging.info(f"Saved {len(messages_formatted)} new messages to memory")
            
        except Exception as e:
            logging.warning(f"Failed to save memories on shutdown: {e}")

    session = AgentSession(
        
    )

    await session.start(
        room=ctx.room,
        agent=Assistant(chat_ctx=initial_ctx),
        room_input_options=RoomInputOptions(
            # LiveKit Cloud enhanced noise cancellation
            # - If self-hosting, omit this parameter
            # - For telephony applications, use `BVCTelephony` for best results
            video_enabled=True,
            noise_cancellation=noise_cancellation.BVC(),
        ),
    )

    await ctx.connect()

    await session.generate_reply(
        instructions=SESSION_INSTRUCTION,
    )
    
    # Add shutdown callback for saving memories
    if mem0_client is not None:
        ctx.add_shutdown_callback(save_memories_on_shutdown)


if __name__ == "__main__":
    agents.cli.run_app(agents.WorkerOptions(entrypoint_fnc=entrypoint))


