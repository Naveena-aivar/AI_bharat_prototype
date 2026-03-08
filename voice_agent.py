"""
Voice agent: LiveKit room + Bedrock LLM + Sarvam STT/TTS with FAISS scheme RAG.
All interaction is voice-only (STT → LLM + RAG → TTS). No rule-based eligibility flow.
"""

import logging
import os
import sys
import json
from typing import Optional, Any
from dotenv import load_dotenv

from livekit.agents import Agent, AgentSession, JobContext, JobProcess, ChatContext, function_tool, RunContext
from livekit.agents import RoomInputOptions, WorkerOptions, cli
from livekit.plugins import noise_cancellation, silero
from livekit.plugins.turn_detector.multilingual import MultilingualModel
from livekit.plugins import aws, sarvam

_backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _backend_dir)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config.settings import Config
from prompts import VOICE_AGENT_PROMPT
from voice_recording_service import VoiceRecordingService
from schemes.faiss_store import SchemeStore

load_dotenv()
load_dotenv(".env.local", override=True)

logger = logging.getLogger("voice_agent")


def _get_scheme_store() -> Optional[SchemeStore]:
    """Create and load FAISS scheme store if configured."""
    if not Config.FAISS_INDEX_PATH or not Config.SCHEMES_META_PATH:
        return None
    store = SchemeStore(
        embedding_model_id=Config.BEDROCK_EMBEDDING_MODEL_ID,
        embedding_region=Config.AWS_REGION,
        index_path=Config.FAISS_INDEX_PATH,
        meta_path=Config.SCHEMES_META_PATH,
        **Config.get_aws_config(),
    )
    if store.load():
        return store
    return None


class VoiceAssistant(Agent):
    """Voice agent with FAISS-backed scheme document retrieval (RAG). LLM + RAG only; no rule-based eligibility."""

    def __init__(
        self,
        chat_ctx: ChatContext,
        scheme_store: Optional[SchemeStore] = None,
    ) -> None:
        self._scheme_store = scheme_store
        super().__init__(
            chat_ctx=chat_ctx,
            instructions=VOICE_AGENT_PROMPT,
        )

    @function_tool()
    async def _search_schemes(
        self,
        context: RunContext,
        query: str,
        domain: Optional[str] = None,
    ) -> str:
        """Search scheme documents for information. Use when the user asks about government schemes, eligibility, how to apply, or scheme details. If the user has already chosen a domain (agriculture, healthcare, education, women_empowerment), pass it to get results only from that domain.
        Args:
            query: The user's question or topic to search for (in their words, any language).
            domain: Optional. One of: agriculture, healthcare, education, women_empowerment. Use when the user selected a specific domain.
        """
        if not self._scheme_store or not self._scheme_store.is_loaded:
            return "Scheme documents are not loaded. Please try again later."
        try:
            return (
                self._scheme_store.search_as_context(
                    query, k=5, max_chars=3000, domain=domain
                )
                or "No matching scheme information found."
            )
        except Exception as e:
            logger.exception("Scheme search failed: %s", e)
            return "Could not search scheme documents. Please try again."


def prewarm(proc: JobProcess):
    """Prewarm: load VAD only."""
    logger.info("Starting prewarm...")
    proc.userdata["vad"] = silero.VAD.load(
        min_speech_duration=0.2,
        min_silence_duration=0.45,
        activation_threshold=0.5,
    )
    logger.info("Prewarm completed")


def _create_llm_instance():
    """Create LLM instance using AWS Bedrock. No max_output_tokens limit unless set in config."""
    kwargs = dict(
        model=Config.BEDROCK_MODEL_ID,
        region=Config.AWS_REGION,
        temperature=Config.TEMPERATURE,
    )
    if Config.LLM_VOICE_MAX_TOKENS > 0:
        kwargs["max_output_tokens"] = Config.LLM_VOICE_MAX_TOKENS
    return aws.LLM(**kwargs)


def _create_agent_session(ctx: JobContext, llm_instance):
    """Create AgentSession with Sarvam STT and Sarvam TTS (Tamil)."""
    logger.info("Creating agent session with Sarvam STT and Sarvam TTS (Tamil, ta-IN)")
    turn_detector = MultilingualModel()
    return AgentSession(
        stt=sarvam.STT(
            api_key=Config.SARVAM_API_KEY,
            language="ta-IN",
        ),
        llm=llm_instance,
        tts=sarvam.TTS(
            api_key=Config.SARVAM_API_KEY,
            target_language_code="ta-IN",
            speaker="ritu",
            model="bulbul:v3",
            pace=1.1,
            speech_sample_rate=22050,
            enable_preprocessing=True,
        ),
        turn_detection=turn_detector,
        vad=ctx.proc.userdata["vad"],
        preemptive_generation=True,
        allow_interruptions=True,
        user_away_timeout=8.0,
    )


async def entrypoint(ctx: JobContext):
    """Main entrypoint: connect, create session with Bedrock + Sarvam, start agent."""
    room_name = ctx.room.name
    is_outbound_room = room_name.startswith("call-")
    ctx.log_context_fields = {"room": room_name}
    logger.info(
        "[OUTBOUND_CALL] Voice agent entrypoint: room=%s (outbound=%s)",
        room_name, is_outbound_room,
    )

    await ctx.connect()
    num_participants = len(ctx.room.remote_participants)
    logger.info(
        "[OUTBOUND_CALL] Agent connected to room=%s; remote_participants=%s",
        room_name, num_participants,
    )

    user_name = None
    metadata_dict = {}
    try:
        job = getattr(ctx, "job", None)
        if job and getattr(job, "metadata", None):
            meta = job.metadata
            if meta and str(meta).strip():
                try:
                    metadata_dict = json.loads(meta) if isinstance(meta, str) else meta
                except json.JSONDecodeError:
                    pass  # empty or invalid JSON is normal for outbound (e.g. phone number string)
        for p in ctx.room.remote_participants.values():
            part_meta = getattr(p, "metadata", None)
            if part_meta and str(part_meta).strip():
                try:
                    data = json.loads(part_meta) if isinstance(part_meta, str) else part_meta
                    if data:
                        metadata_dict = {**(metadata_dict or {}), **data}
                except (json.JSONDecodeError, TypeError):
                    pass
        user_name = (metadata_dict or {}).get("user_name") or None
    except Exception as e:
        logger.warning("Metadata read failed: %s", e)

    scheme_store = _get_scheme_store()
    if scheme_store and scheme_store.is_loaded:
        logger.info("FAISS scheme store loaded for RAG")
    else:
        logger.info("FAISS scheme store not loaded (missing index or config)")

    llm_instance = _create_llm_instance()
    session = _create_agent_session(ctx, llm_instance)

    initial_ctx = ChatContext()
    initial_ctx.add_message(
        role="system",
        content="Your name is Nila (நிலா). Always respond in Tamil (தமிழ்). Speak in natural, short sentences for voice. No markdown.",
    )
    if user_name:
        initial_ctx.add_message(
            role="assistant",
            content=f"The user's name is {user_name}. Use it naturally when speaking in Tamil.",
        )

    session_id = (metadata_dict or {}).get("session_id") or room_name
    assistant = VoiceAssistant(chat_ctx=initial_ctx, scheme_store=scheme_store)

    recording_service = VoiceRecordingService(room_name=room_name, session_id=session_id)
    recording_started = await recording_service.setup_recording(ctx)
    if recording_started:
        logger.info("Voice recording started")
    else:
        logger.info("Voice recording not started (disabled or misconfigured)")

    greeting = (
        f"வணக்கம்{(' ' + user_name) if user_name else ''}! "
        "நான் நிலா. அரசு சலுகைகளின் தகுதியைக் கண்டறியவும், சலுகைகளைப் பற்றி விவாதிக்கவும் உதவும் குரல் உதவியாளர். "
        "எங்களிடம் நான்கு துறைகளில் சலுகைகள் உள்ளன: விவசாயம், சுகாதாரம், கல்வி, பெண் அதிகாரம். "
        "ஒரு துறையை தேர்ந்தெடுக்க விரும்புகிறீர்களா, அல்லது சலுகைகளைப் பற்றி பொதுவாகப் பேச விரும்புகிறீர்களா?"
    )
    await session.start(
        agent=assistant,
        room=ctx.room,
        room_input_options=RoomInputOptions(
            noise_cancellation=noise_cancellation.BVC(),
        ),
    )
    logger.info(
        "[OUTBOUND_CALL] Voice session started in room=%s; saying greeting (outbound=%s)",
        room_name, is_outbound_room,
    )
    await session.say(greeting)
    logger.info("[OUTBOUND_CALL] Greeting sent; agent ready for conversation in room=%s", room_name)


def run_voice_agent():
    """Run the voice agent worker."""
    config_status = Config.validate_config()
    if not config_status["valid"]:
        logger.error("Configuration issues: %s", config_status["issues"])
        return
    if config_status["warnings"]:
        logger.warning("Configuration warnings: %s", config_status["warnings"])
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            prewarm_fnc=prewarm,
            agent_name="scheme",
            job_memory_warn_mb=768,
        )
    )


if __name__ == "__main__":
    run_voice_agent()
