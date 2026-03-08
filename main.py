"""
FastAPI Backend: LiveKit room creation and token generation only.
"""

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Dict, Optional, Any
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from config.settings import Config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan event handler for startup and shutdown."""
    logger.info("Starting backend initialization...")
    if is_livekit_available():
        logger.info("LiveKit configured - scheme rooms available")
    else:
        logger.warning(
            "LiveKit not configured - set LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET in .env"
        )
    logger.info("Backend initialized successfully")
    yield
    logger.info("Backend shutdown complete")


app = FastAPI(
    title="Voice Agent API",
    version="1.0.0",
    lifespan=lifespan,
)

_cors_origins_raw = (Config.CORS_ORIGINS or "*").strip()
if _cors_origins_raw == "*":
    _cors_origins = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
else:
    _cors_origins = [o.strip() for o in Config.CORS_ORIGINS.split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

active_sessions: Dict[str, Dict] = {}


class SchemeRoomRequest(BaseModel):
    """Request to create a scheme QA voice room."""

    user_name: Optional[str] = Field(None, description="User name")
    language: str = Field(default="en-US", description="Language code")


class SchemeRoomResponse(BaseModel):
    """Response with scheme room creation details."""

    success: bool
    session_id: str
    room_name: str
    token: str
    livekit_url: str
    user_name: Optional[str]
    language: str
    expires_in: int


class OutboundCallRequest(BaseModel):
    """Request to make an outbound call."""

    user_name: str = Field(..., description="User name")
    phone_number: str = Field(..., description="Phone number with country code (e.g., +1234567890)")
    language: str = Field(default="en-US", description="Language code")


class OutboundCallResponse(BaseModel):
    """Response with outbound call details."""

    success: bool
    session_id: str
    room_name: str
    livekit_url: str
    user_name: str
    phone_number: str
    call_status: str


def generate_livekit_token(
    room_name: str,
    participant_identity: str,
    participant_name: str,
    metadata: Optional[Dict[str, Any]] = None,
) -> str:
    """Generate LiveKit JWT token for participant access."""
    try:
        from livekit import api
        import json

        if not Config.LIVEKIT_API_KEY or not Config.LIVEKIT_API_SECRET or not Config.LIVEKIT_URL:
            raise ValueError("LiveKit credentials not configured")

        token = api.AccessToken(
            api_key=Config.LIVEKIT_API_KEY,
            api_secret=Config.LIVEKIT_API_SECRET,
        )
        token.with_identity(participant_identity)
        if participant_name:
            token.with_name(participant_name)
        if metadata:
            try:
                token.with_metadata(json.dumps(metadata))
            except Exception as e:
                logger.warning(f"Failed to attach metadata to token: {e}")
        token.with_grants(
            api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
                can_publish_data=True,
            )
        )
        jwt_token = token.to_jwt()
        logger.info(f"Generated token for {participant_identity} in room {room_name}")
        return jwt_token
    except Exception as e:
        logger.error(f"Error generating LiveKit token: {e}")
        raise


def is_livekit_available() -> bool:
    """Check if LiveKit is available."""
    return bool(
        Config.LIVEKIT_URL and Config.LIVEKIT_API_KEY and Config.LIVEKIT_API_SECRET
    )


def _livekit_config_hint() -> str:
    """Return a hint for missing LiveKit config."""
    missing = []
    if not Config.LIVEKIT_URL:
        missing.append("LIVEKIT_URL")
    if not Config.LIVEKIT_API_KEY:
        missing.append("LIVEKIT_API_KEY")
    if not Config.LIVEKIT_API_SECRET:
        missing.append("LIVEKIT_API_SECRET")
    if missing:
        return f" Set in .env: {', '.join(missing)}"
    return ""


def _create_livekit_api() -> Any:
    """Create LiveKit API client."""
    from livekit import api
    url = (Config.LIVEKIT_URL or "").strip()
    if url.startswith("wss://"):
        url = "https://" + url[6:]
    elif url.startswith("ws://"):
        url = "http://" + url[5:]
    return api.LiveKitAPI(
        url=url,
        api_key=Config.LIVEKIT_API_KEY,
        api_secret=Config.LIVEKIT_API_SECRET,
    )


AGENT_NAME = "scheme"


@app.post("/api/schemes/create-room", response_model=SchemeRoomResponse)
async def create_scheme_room(request: SchemeRoomRequest):
    """Create LiveKit room and return token for scheme QA voice session. Dispatches the voice agent so it joins and speaks."""
    try:
        if not is_livekit_available():
            hint = _livekit_config_hint()
            raise HTTPException(
                status_code=500,
                detail=f"LiveKit not available.{hint}",
            )
        room_name = f"scheme-{uuid.uuid4().hex[:8]}"
        session_id = str(uuid.uuid4())
        user_name = request.user_name or "User"
        identity = f"user-{session_id[:8]}"
        token_metadata = {
            "user_name": user_name,
            "session_id": session_id,
        }
        jwt_token = generate_livekit_token(
            room_name=room_name,
            participant_identity=identity,
            participant_name=user_name,
            metadata=token_metadata,
        )
        # Dispatch the voice agent to this room so it joins and says the greeting
        lkapi = _create_livekit_api()
        dispatch_metadata = json.dumps({"user_name": user_name, "session_id": session_id})
        from livekit.protocol.agent_dispatch import CreateAgentDispatchRequest
        await lkapi.agent_dispatch.create_dispatch(
            CreateAgentDispatchRequest(
                agent_name=AGENT_NAME,
                room=room_name,
                metadata=dispatch_metadata,
            )
        )
        logger.info(f"Agent dispatch created for room {room_name}; agent will join and greet user {user_name}")
        active_sessions[session_id] = {
            "session_id": session_id,
            "user_name": user_name,
            "room_name": room_name,
            "created_at": datetime.now(),
            "language": request.language,
            "status": "active",
        }
        logger.info(f"Created scheme room: {room_name} for user: {user_name}")
        return SchemeRoomResponse(
            success=True,
            session_id=session_id,
            room_name=room_name,
            token=jwt_token,
            livekit_url=Config.LIVEKIT_URL,
            user_name=user_name,
            language=request.language,
            expires_in=7200,
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Scheme room creation failed: {e}")
        raise HTTPException(
            status_code=500, detail=f"Scheme room creation failed: {str(e)}"
        )


# Log prefix for outbound call flow (grep for this to see full flow)
OUTBOUND_LOG = "[OUTBOUND_CALL]"


@app.post("/api/schemes/outbound-call", response_model=OutboundCallResponse)
async def make_outbound_call(request: OutboundCallRequest):
    """Create LiveKit room and initiate outbound call to phone number."""
    try:
        logger.info("%s Step 1: Request received (user_name=%s, phone_number=%s)", OUTBOUND_LOG, request.user_name, request.phone_number)

        if not is_livekit_available():
            hint = _livekit_config_hint()
            logger.error("%s Step 1 FAILED: LiveKit not available.%s", OUTBOUND_LOG, hint)
            raise HTTPException(
                status_code=500,
                detail=f"LiveKit not available.{hint}",
            )
        logger.info("%s Step 1 OK: LiveKit config present", OUTBOUND_LOG)

        trunk_id = (Config.SIP_OUTBOUND_TRUNK_ID or "").strip()
        if not trunk_id:
            logger.error("%s Step 2 FAILED: SIP_OUTBOUND_TRUNK_ID not set in .env", OUTBOUND_LOG)
            raise HTTPException(
                status_code=500,
                detail="SIP_OUTBOUND_TRUNK_ID not configured. Set in .env",
            )
        if not trunk_id.startswith("ST_"):
            logger.error("%s Step 2 FAILED: SIP_OUTBOUND_TRUNK_ID must start with ST_ (got %r)", OUTBOUND_LOG, trunk_id)
            raise HTTPException(
                status_code=500,
                detail="SIP_OUTBOUND_TRUNK_ID must be a LiveKit outbound trunk ID (starts with ST_). Check LiveKit Cloud → SIP.",
            )
        logger.info("%s Step 2 OK: SIP trunk id=%s", OUTBOUND_LOG, trunk_id)

        from livekit.protocol.sip import CreateSIPParticipantRequest
        from livekit.protocol.agent_dispatch import CreateAgentDispatchRequest
        from google.protobuf import duration_pb2

        room_name = f"call-{uuid.uuid4().hex[:8]}"
        session_id = str(uuid.uuid4())
        user_name = request.user_name.strip()
        phone_number = request.phone_number.strip()
        # Normalize to E.164: digits only, then add +
        digits_only = "".join(c for c in phone_number if c.isdigit())
        if not digits_only:
            logger.error("%s Invalid phone: no digits in %r", OUTBOUND_LOG, request.phone_number)
            raise HTTPException(status_code=400, detail="Phone number must contain digits.")
        phone_number = "+" + digits_only

        # Warn if number looks too short (e.g. India +91 should have 10 digits after)
        if phone_number.startswith("+91") and len(digits_only) != 12:  # +91 + 10 digits
            logger.warning("%s Phone may be invalid: India (+91) expects 10 digits after country code; got %s", OUTBOUND_LOG, digits_only)
        logger.info("%s Step 3: Room created room_name=%s | DIALING NUMBER: %s (verify this is correct)", OUTBOUND_LOG, room_name, phone_number)

        lkapi = _create_livekit_api()
        sip_participant = None

        try:
            logger.info("%s Step 4: Creating agent dispatch (agent_name=%s, room=%s) ...", OUTBOUND_LOG, AGENT_NAME, room_name)
            dispatch_metadata = json.dumps({"user_name": user_name, "phone_number": phone_number})
            await lkapi.agent_dispatch.create_dispatch(
                CreateAgentDispatchRequest(
                    agent_name=AGENT_NAME,
                    room=room_name,
                    metadata=dispatch_metadata,
                )
            )
            logger.info("%s Step 4 OK: Agent dispatch created; agent will join room %s", OUTBOUND_LOG, room_name)

            # Ring longer so the user has time to answer (default may be short)
            ringing_timeout = duration_pb2.Duration(seconds=45)
            logger.info("%s Step 5: Creating SIP participant (dialing %s, ring timeout=45s) ...", OUTBOUND_LOG, phone_number)
            sip_request = CreateSIPParticipantRequest(
                sip_trunk_id=trunk_id,
                sip_call_to=phone_number,
                room_name=room_name,
                participant_identity=f"phone-{session_id[:8]}",
                participant_name=user_name,
                krisp_enabled=True,
                wait_until_answered=False,
                play_dialtone=True,
                ringing_timeout=ringing_timeout,
            )

            sip_participant = await lkapi.sip.create_sip_participant(sip_request)
            logger.info(
                "%s Step 5 OK: SIP participant created; call is dialing. room=%s phone=%s participant_id=%s",
                OUTBOUND_LOG, room_name, phone_number, getattr(sip_participant, "participant_id", "?")
            )
        except Exception as sip_error:
            sip_status_code = getattr(sip_error, "metadata", {}).get("sip_status_code", "")
            sip_status = getattr(sip_error, "metadata", {}).get("sip_status", "")
            logger.error(
                "%s Step 5 FAILED: SIP participant creation failed: %s (sip_status_code=%s sip_status=%s)",
                OUTBOUND_LOG, sip_error, sip_status_code, sip_status
            )
            error_msg = f"Failed to initiate call: {str(sip_error)}"
            if sip_status_code:
                error_msg += f" (SIP {sip_status_code}: {sip_status})"
            raise HTTPException(status_code=500, detail=error_msg)
        finally:
            try:
                await lkapi.aclose()
            except Exception as close_error:
                logger.warning("%s LiveKit API close warning: %s", OUTBOUND_LOG, close_error)

        logger.info(
            "%s Step 6: Success. Dialed %s. If your phone never rang: 1) Twilio trial? Verify this number in Twilio Console → Verified Caller IDs. 2) LiveKit Cloud → SIP → Call history: check status (Failed = see error). See backend/OUTBOUND_CALLS.md",
            OUTBOUND_LOG, phone_number,
        )

        # Store session info
        active_sessions[session_id] = {
            "session_id": session_id,
            "user_name": user_name,
            "room_name": room_name,
            "phone_number": phone_number,
            "created_at": datetime.now(),
            "language": request.language,
            "status": "calling",
            "sip_participant_id": getattr(sip_participant, "participant_id", None),
        }

        return OutboundCallResponse(
            success=True,
            session_id=session_id,
            room_name=room_name,
            livekit_url=Config.LIVEKIT_URL,
            user_name=user_name,
            phone_number=phone_number,
            call_status="dialing",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Outbound call failed: {e}")
        raise HTTPException(
            status_code=500, detail=f"Outbound call failed: {str(e)}"
        )


@app.get("/api/health")
async def health():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/api/")
async def root():
    """Root endpoint."""
    return {
        "message": "Voice Agent API",
        "version": "1.0.0",
        "status": "running",
    }


if __name__ == "__main__":
    import uvicorn

    import os
    host = os.getenv("UVICORN_HOST", "0.0.0.0")
    port = int(os.getenv("UVICORN_PORT", "8000"))
    uvicorn.run(app, host=host, port=port)
