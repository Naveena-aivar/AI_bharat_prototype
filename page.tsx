'use client';

import { Suspense, useState } from 'react';
import {
  RoomAudioRenderer,
  StartAudio,
  RoomContext,
  useTrackToggle,
  useLocalParticipant,
  useVoiceAssistant,
  useTranscriptions,
  useRoomContext,
  useChat,
  type ReceivedChatMessage,
  type TextStreamData,
} from '@livekit/components-react';
import { Room, RoomEvent, Track } from 'livekit-client';
import { apiFetch } from '../lib/api';
import { toAviarState, getAgentStateText } from '../lib/agentState';
import { AviarLogo } from '../components/AviarLogo';

function cleanText(text: string): string {
  if (!text) return '';
  return text
    .replace(/\*\*\*(.*?)\*\*\*/g, '$1')
    .replace(/\*\*(.*?)\*\*/g, '$1')
    .replace(/\*(.*?)\*/g, '$1')
    .replace(/`([^`]+)`/g, '$1')
    .trim();
}

function transcriptionToChatMessage(
  textStream: TextStreamData,
  room: Room
): ReceivedChatMessage {
  return {
    id: textStream.streamInfo.id,
    timestamp: textStream.streamInfo.timestamp,
    type: 'chatMessage',
    message: cleanText(textStream.text),
    from:
      textStream.participantInfo.identity === room.localParticipant.identity
        ? room.localParticipant
        : Array.from(room.remoteParticipants.values()).find(
            (p) => p.identity === textStream.participantInfo.identity
          ),
  };
}

function ChatEntry({ entry }: { entry: ReceivedChatMessage }) {
  const isUser = entry.from?.isLocal ?? false;
  const displayName = isUser ? (entry.from?.name || 'You') : 'Nila';
  return (
    <li className="group flex flex-col gap-2 mb-4">
      <div className="flex items-center gap-2 mb-1">
        <span
          className={`text-sm font-semibold ${isUser ? 'text-cyan-400' : 'text-blue-400'}`}
        >
          {displayName}
        </span>
      </div>
      <div
        className={`max-w-[75%] rounded-xl p-4 text-sm ${
          isUser
            ? 'ml-auto bg-gradient-to-r from-cyan-500 to-blue-600 text-white'
            : 'mr-auto bg-gray-800/80 text-gray-100 border border-cyan-500/20'
        }`}
      >
        <p className="whitespace-pre-wrap break-words">{cleanText(entry.message)}</p>
      </div>
    </li>
  );
}

function ChatInput({
  onSend,
  disabled,
}: {
  onSend: (message: string) => void;
  disabled?: boolean;
}) {
  const [message, setMessage] = useState('');

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (message.trim() && !disabled) {
      onSend(message.trim());
      setMessage('');
    }
  };

  return (
    <form onSubmit={handleSubmit} className="flex gap-3 items-center">
      <input
        type="text"
        value={message}
        onChange={(e) => setMessage(e.target.value)}
        placeholder="Type a message..."
        disabled={disabled}
        className="flex-1 px-5 py-3.5 bg-gray-900/70 border border-cyan-500/30 rounded-xl focus:ring-2 focus:ring-cyan-500 text-white placeholder-gray-400 disabled:opacity-50"
      />
      <button
        type="submit"
        disabled={disabled || !message.trim()}
        className="px-6 py-3.5 bg-gradient-to-r from-cyan-500 to-blue-600 text-white rounded-xl hover:from-cyan-600 hover:to-blue-700 disabled:opacity-50 disabled:cursor-not-allowed"
      >
        Send
      </button>
    </form>
  );
}

function VoiceRoomView({ userName }: { userName: string }) {
  const room = useRoomContext();
  const { state: agentState } = useVoiceAssistant();
  const microphoneToggle = useTrackToggle({ source: Track.Source.Microphone });
  const transcriptions = useTranscriptions();
  const chat = useChat();

  const messages: ReceivedChatMessage[] = [
    ...transcriptions.map((t) => transcriptionToChatMessage(t, room)),
    ...chat.chatMessages,
  ].sort((a, b) => a.timestamp - b.timestamp);

  return (
    <>
      <RoomAudioRenderer />
      <StartAudio label="Start Audio" />
      <div className="flex-1 flex flex-col overflow-hidden">
        <div className="bg-gray-800/50 border-b border-cyan-500/20 p-4 flex items-center justify-between">
          <h2 className="text-xl font-semibold text-cyan-400">Scheme Session</h2>
          <div className="flex items-center gap-2">
            <button
              onClick={() => microphoneToggle.toggle()}
              disabled={microphoneToggle.pending}
              className={`p-2 rounded ${
                microphoneToggle.enabled ? 'bg-green-600/20 text-green-400' : 'bg-red-600/20 text-red-400'
              } disabled:opacity-50`}
              title="Toggle microphone"
            >
              {microphoneToggle.enabled ? 'Mic on' : 'Mic off'}
            </button>
          </div>
        </div>
        <div className="flex-1 overflow-y-auto p-6 bg-gray-900/30">
          {messages.length === 0 ? (
            <div className="flex flex-col items-center justify-center h-full text-gray-400">
              <p className="text-sm">Conversation will appear here. Start speaking or type a message.</p>
            </div>
          ) : (
            <ul className="space-y-1">
              {messages.map((msg) => (
                <ChatEntry key={msg.id} entry={msg} />
              ))}
            </ul>
          )}
        </div>
        {agentState && agentState !== 'disconnected' && (
          <div className="bg-cyan-500/10 border-t border-cyan-500/30 px-4 py-2 flex items-center gap-3">
            <AviarLogo state={toAviarState(agentState)} className="h-8 w-8" />
            <span className="text-sm text-cyan-200 font-medium">
              {getAgentStateText(agentState)}
            </span>
          </div>
        )}
        <div className="bg-gray-800/50 border-t border-cyan-500/20 p-4">
          <ChatInput onSend={(m) => chat.send(m)} disabled={!room} />
        </div>
      </div>
    </>
  );
}

// Country codes with phone prefixes
const COUNTRY_CODES = [
  { code: 'IN', name: 'India', prefix: '+91' },
  { code: 'US', name: 'United States', prefix: '+1' },
  { code: 'GB', name: 'United Kingdom', prefix: '+44' },
  { code: 'CA', name: 'Canada', prefix: '+1' },
  { code: 'AU', name: 'Australia', prefix: '+61' },
  { code: 'DE', name: 'Germany', prefix: '+49' },
  { code: 'FR', name: 'France', prefix: '+33' },
  { code: 'IT', name: 'Italy', prefix: '+39' },
  { code: 'ES', name: 'Spain', prefix: '+34' },
  { code: 'NL', name: 'Netherlands', prefix: '+31' },
  { code: 'BE', name: 'Belgium', prefix: '+32' },
  { code: 'CH', name: 'Switzerland', prefix: '+41' },
  { code: 'AT', name: 'Austria', prefix: '+43' },
  { code: 'SE', name: 'Sweden', prefix: '+46' },
  { code: 'NO', name: 'Norway', prefix: '+47' },
  { code: 'DK', name: 'Denmark', prefix: '+45' },
  { code: 'FI', name: 'Finland', prefix: '+358' },
  { code: 'PL', name: 'Poland', prefix: '+48' },
  { code: 'PT', name: 'Portugal', prefix: '+351' },
  { code: 'GR', name: 'Greece', prefix: '+30' },
  { code: 'IE', name: 'Ireland', prefix: '+353' },
  { code: 'NZ', name: 'New Zealand', prefix: '+64' },
  { code: 'SG', name: 'Singapore', prefix: '+65' },
  { code: 'MY', name: 'Malaysia', prefix: '+60' },
  { code: 'JP', name: 'Japan', prefix: '+81' },
  { code: 'KR', name: 'South Korea', prefix: '+82' },
  { code: 'CN', name: 'China', prefix: '+86' },
  { code: 'HK', name: 'Hong Kong', prefix: '+852' },
  { code: 'TW', name: 'Taiwan', prefix: '+886' },
  { code: 'TH', name: 'Thailand', prefix: '+66' },
  { code: 'VN', name: 'Vietnam', prefix: '+84' },
  { code: 'PH', name: 'Philippines', prefix: '+63' },
  { code: 'ID', name: 'Indonesia', prefix: '+62' },
  { code: 'BR', name: 'Brazil', prefix: '+55' },
  { code: 'MX', name: 'Mexico', prefix: '+52' },
  { code: 'AR', name: 'Argentina', prefix: '+54' },
  { code: 'CL', name: 'Chile', prefix: '+56' },
  { code: 'CO', name: 'Colombia', prefix: '+57' },
  { code: 'PE', name: 'Peru', prefix: '+51' },
  { code: 'ZA', name: 'South Africa', prefix: '+27' },
  { code: 'EG', name: 'Egypt', prefix: '+20' },
  { code: 'AE', name: 'UAE', prefix: '+971' },
  { code: 'SA', name: 'Saudi Arabia', prefix: '+966' },
  { code: 'IL', name: 'Israel', prefix: '+972' },
  { code: 'TR', name: 'Turkey', prefix: '+90' },
  { code: 'RU', name: 'Russia', prefix: '+7' },
];

function HomeContent() {
  const [room, setRoom] = useState<Room | null>(null);
  const [isConnecting, setIsConnecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [userName, setUserName] = useState('');
  const [phoneNumber, setPhoneNumber] = useState('');
  const [selectedCountry, setSelectedCountry] = useState(COUNTRY_CODES[0]); // Default to India
  const [callStatus, setCallStatus] = useState<string | null>(null);

  const makeOutboundCall = async () => {
    if (!userName.trim()) {
      setError('Please enter your name');
      return;
    }
    if (!phoneNumber.trim()) {
      setError('Please enter a phone number');
      return;
    }
    setIsConnecting(true);
    setError(null);
    setCallStatus('Initiating call...');
    try {
      const fullPhoneNumber = `${selectedCountry.prefix}${phoneNumber.trim().replace(/[^\d]/g, '')}`;
      const response = await apiFetch('/api/schemes/outbound-call', {
        method: 'POST',
        body: JSON.stringify({
          user_name: userName.trim(),
          phone_number: fullPhoneNumber,
          language: 'en-US',
        }),
      });
      if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        throw new Error(err.detail || 'Failed to initiate call');
      }
      const data = await response.json();
      const displayedNumber = fullPhoneNumber.replace(/(\+\d{2})(\d{4})(\d{3})(\d+)/, '$1 $2 $3 $4');
      setCallStatus(`Calling ${displayedNumber} — if you don't receive the call, check that this is your number and your phone is on.`);
      setIsConnecting(false);
      // Note: User doesn't join via browser - the phone call connects to the room
      console.log(`Outbound call initiated: room=${data.room_name} dialed=${data.phone_number}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
      setCallStatus(null);
      setIsConnecting(false);
    }
  };

  const createRoom = async () => {
    if (!userName.trim()) {
      setError('Please enter your name');
      return;
    }
    setIsConnecting(true);
    setError(null);
    try {
      const response = await apiFetch('/api/schemes/create-room', {
        method: 'POST',
        body: JSON.stringify({
          user_name: userName.trim(),
          language: 'en-US',
        }),
      });
      if (!response.ok) {
        const err = await response.json().catch(() => ({}));
        throw new Error(err.detail || 'Failed to create room');
      }
      const data = await response.json();
      const newRoom = new Room({ adaptiveStream: true, dynacast: true });
      newRoom.on(RoomEvent.Connected, () => setIsConnecting(false));
      newRoom.on(RoomEvent.Disconnected, () => setRoom(null));
      await newRoom.connect(data.livekit_url, data.token);
      await newRoom.localParticipant.setMicrophoneEnabled(true);
      setRoom(newRoom);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unknown error');
      setIsConnecting(false);
    }
  };

  const disconnect = () => {
    if (room) {
      room.disconnect();
      setRoom(null);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-gray-900 via-gray-800 to-black text-white">
      <div className="flex flex-col h-screen max-w-4xl mx-auto p-6">
        <header className="mb-6">
          <h1 className="text-2xl font-bold bg-gradient-to-r from-cyan-400 to-blue-500 bg-clip-text text-transparent">
            Schemes QA
          </h1>
          <p className="text-gray-400 text-sm mt-1">Voice agent for scheme eligibility &amp; info — LiveKit + Bedrock + Sarvam STT/TTS</p>
        </header>

        {!room ? (
          <div className="flex-1 flex items-center justify-center">
            <div className="w-full max-w-md bg-gray-800/50 border border-cyan-500/30 rounded-2xl p-8">
              <label className="block text-sm font-semibold text-gray-300 mb-2">
                Your name
              </label>
              <input
                type="text"
                value={userName}
                onChange={(e) => setUserName(e.target.value)}
                placeholder="Enter your name"
                disabled={isConnecting}
                className="w-full px-4 py-3 bg-gray-900/70 border border-cyan-500/30 rounded-xl focus:ring-2 focus:ring-cyan-500 text-white placeholder-gray-500 mb-4"
              />
              
              <label className="block text-sm font-semibold text-gray-300 mb-2">
                Phone number
              </label>
              <div className="flex gap-2 mb-4">
                <select
                  value={selectedCountry.code}
                  onChange={(e) => {
                    const country = COUNTRY_CODES.find(c => c.code === e.target.value);
                    if (country) setSelectedCountry(country);
                  }}
                  disabled={isConnecting}
                  className="px-3 py-3 bg-gray-900/70 border border-cyan-500/30 rounded-xl focus:ring-2 focus:ring-cyan-500 text-white text-sm min-w-[180px]"
                >
                  {COUNTRY_CODES.map((country) => (
                    <option key={country.code} value={country.code}>
                      {country.prefix} {country.name}
                    </option>
                  ))}
                </select>
                <input
                  type="tel"
                  value={phoneNumber}
                  onChange={(e) => setPhoneNumber(e.target.value.replace(/[^\d]/g, ''))}
                  placeholder="Phone number"
                  disabled={isConnecting}
                  onKeyDown={(e) => e.key === 'Enter' && makeOutboundCall()}
                  className="flex-1 px-4 py-3 bg-gray-900/70 border border-cyan-500/30 rounded-xl focus:ring-2 focus:ring-cyan-500 text-white placeholder-gray-500"
                />
              </div>
              
              {callStatus && (
                <div className="mb-4 p-3 bg-cyan-900/30 border border-cyan-500/50 rounded-lg text-cyan-300 text-sm">
                  {callStatus}
                </div>
              )}
              
              {error && (
                <div className="mb-4 p-3 bg-red-900/30 border border-red-500/50 rounded-lg text-red-300 text-sm">
                  {error}
                </div>
              )}
              
              <button
                onClick={makeOutboundCall}
                disabled={isConnecting || !userName.trim() || !phoneNumber.trim()}
                className="w-full bg-gradient-to-r from-cyan-500 to-blue-600 text-white py-3 px-6 rounded-xl font-semibold hover:from-cyan-600 hover:to-blue-700 disabled:opacity-50 disabled:cursor-not-allowed mb-3"
              >
                {isConnecting ? 'Calling...' : 'Make outbound call'}
              </button>
              
              <div className="text-center text-gray-400 text-xs mb-2">or</div>
              
              <button
                onClick={createRoom}
                disabled={isConnecting || !userName.trim()}
                className="w-full bg-gray-700/50 text-white py-3 px-6 rounded-xl font-semibold hover:bg-gray-700/70 disabled:opacity-50 disabled:cursor-not-allowed border border-gray-600/50"
              >
                Start scheme session
              </button>
            </div>
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between mb-4">
              <p className="text-gray-400">
                Connected as <span className="text-cyan-400">{userName || 'Guest'}</span>
              </p>
              <button
                onClick={disconnect}
                className="px-4 py-2 bg-red-600/20 text-red-400 rounded-lg hover:bg-red-600/30 border border-red-500/30"
              >
                End session
              </button>
            </div>
            <div className="flex-1 min-h-0 rounded-xl border border-cyan-500/20 overflow-hidden bg-gray-900/50">
              <RoomContext.Provider value={room}>
                <VoiceRoomView userName={userName} />
              </RoomContext.Provider>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

export default function Home() {
  return (
    <Suspense
      fallback={
        <div className="min-h-screen bg-gradient-to-br from-gray-900 via-gray-800 to-black flex items-center justify-center">
          <div className="animate-spin rounded-full h-12 w-12 border-b-2 border-cyan-500" />
        </div>
      }
    >
      <HomeContent />
    </Suspense>
  );
}
