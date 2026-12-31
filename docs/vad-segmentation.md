# VAD Segmentation

murmur uses WebRTC VAD to convert continuous audio into speech segments. The
same timing settings drive both live segmentation and offline segmentation, but
the two paths differ in how they receive audio:

- Live VAD consumes queued recorder blocks while capture is active.
- Offline VAD receives the full recorded clip during fallback or non-live
  processing.

## Timing Model

```mermaid
flowchart LR
    RecorderBlock["Recorder block<br/>100 ms float32 audio"] --> Buffer["Pending frame buffer"]
    Buffer --> FrameA["20 ms frame"]
    Buffer --> FrameB["20 ms frame"]
    Buffer --> FrameC["20 ms frame"]
    Buffer --> FrameD["20 ms frame"]
    Buffer --> FrameE["20 ms frame"]

    FrameA --> PCM["float32 to PCM16"]
    FrameB --> PCM
    FrameC --> PCM
    FrameD --> PCM
    FrameE --> PCM

    PCM --> WebRTC["WebRTC VAD<br/>speech or silence"]
    WebRTC --> SegmentState["Segment state machine"]
    SegmentState --> SpeechSegment["SpeechSegment or LiveSpeechSegment"]
```

The VAD timing model starts with `VADSettings`. In normal app runtime,
`VADSettings.from_app_config()` overrides the user-facing values from config.

| Setting | Class default | App runtime default | Purpose |
| --- | ---: | ---: | --- |
| `frame_duration_ms` | 20 | 20 | Fixed frame size passed to WebRTC VAD. |
| `aggressiveness` | 1 | `vad_aggressiveness` = 1 | WebRTC speech detection strictness, shown in Settings as **Ignore background noise**. |
| `start_padding_ms` | 132 | derived from `vad_padding_ms` | Audio kept before detected speech starts. |
| `end_padding_ms` | 220 | `vad_padding_ms` = 220 | Audio kept after detected speech ends, shown in Settings as **Extra audio around speech**. |
| `silence_duration_ms` | 320 | `vad_silence_duration_ms` = 400 | Silence needed before closing a segment, shown in Settings as **Pause between phrases**. |
| `min_segment_duration_ms` | 220 | 220 | Shorter segments are discarded. |
| `merge_gap_ms` | 120 | 120 | Small gaps between padded segments are merged. |

`start_padding_ms` is derived from the user-facing `vad_padding_ms` setting in
the app config. The configured value becomes end padding, and start padding is
roughly 60 percent of that value. The current app defaults therefore produce
132 ms of start padding, 220 ms of end padding, a 400 ms silence close window,
and a 20 ms WebRTC frame size.

## Segment State Machine

```mermaid
stateDiagram-v2
    [*] --> WaitingForSpeech
    WaitingForSpeech --> WaitingForSpeech: silence frame
    WaitingForSpeech --> InSpeech: speech frame detected
    InSpeech --> InSpeech: speech frame
    InSpeech --> CountingSilence: silence frame
    CountingSilence --> InSpeech: speech frame resets silence run
    CountingSilence --> CountingSilence: too early to split
    CountingSilence --> SealSegment: silence threshold reached and merge impossible
    InSpeech --> SealSegment: recording stopped
    CountingSilence --> SealSegment: recording stopped
    SealSegment --> WaitingForSpeech: padded segment too short
    SealSegment --> EmitSegment: padded segment meets minimum duration
    EmitSegment --> WaitingForSpeech
```

## Live VAD Details

The live worker keeps enough state to handle recorder blocks that do not align
perfectly with VAD frames:

```mermaid
flowchart TB
    Input["submit_audio_block(block)"] --> Queue["Queue[np.ndarray]"]
    Queue --> WorkerThread["live-vad-segmentation thread"]
    WorkerThread --> PendingBlock["Append to pending_block"]
    PendingBlock --> CompleteFrames{"Enough samples for frame?"}
    CompleteFrames -->|yes| BuildFrame["Build AudioFrame"]
    CompleteFrames -->|no| KeepRemainder["Keep remainder for next block"]
    BuildFrame --> ProcessFrame["_process_frame"]
    ProcessFrame --> PreSpeech["Keep recent silence for start padding"]
    PreSpeech --> CurrentAudio["Open segment"]
    ProcessFrame --> CurrentAudio
    CurrentAudio -->|split or stop| Seal["_seal_current_segment"]
    Seal -->|long enough| Callback["on_segment(LiveSpeechSegment)"]
```

The live worker keeps a segment open until silence reaches the close threshold
and the next speech frame could no longer merge with it. The offline segmenter
merges when the gap **after padding** is at most the merge limit. Live VAD
therefore waits for silence to exceed the sum of end padding, merge gap and
start padding. Both paths trim padding to exact samples.

With the app defaults, 220 + 120 + 132 = 472 ms. The first 20 ms frame past
that limit ends at 480 ms. If speech resumes after 460 ms, Whisper gets one
combined segment. A longer silence lets Whisper start work during recording.
Stopping flushes available audio immediately, without waiting for more silence.

## Offline VAD Details

Offline VAD receives a full waveform and returns ordered `SpeechSegment`
objects:

```mermaid
flowchart LR
    AudioData["Full AudioData.audio"] --> Resample{"Sample rate supported by WebRTC?"}
    Resample -->|yes| VadAudio["Use original waveform"]
    Resample -->|no| Resampled["Resample to VAD sample rate<br/>low-pass before downsampling"]
    Resampled --> Frames["Generate 20 ms frames"]
    VadAudio --> Frames
    Frames --> Detect["_detect_segments"]
    Detect --> Merge["_merge_segments"]
    Merge --> Map["Map bounds back to original sample rate"]
    Map --> Output["SpeechSegment list"]
```

Offline VAD can resample unsupported source rates for analysis and then map
segment bounds back to the original waveform. Analysis uses the shared resampler,
which low-pass filters before downsampling; the returned segments retain the
original recording samples. Live VAD currently requires a
WebRTC-supported sample rate because it processes frames continuously as audio
arrives. If live VAD cannot start, recording continues with the full audio
buffer and the stop-time offline fallback.

WebRTC VAD decisions are only used to close speech segments; they do not stop a
recording. The overall recording ends at the stop hotkey or the configured
`max_recording_duration` limit.

## Practical Reading

When inspecting a VAD behavior change, read in this order:

1. [`src/vad_config.py`](https://github.com/laceyp99/murmur/blob/main/src/vad_config.py) for timing values.
2. [`src/vad_audio.py`](https://github.com/laceyp99/murmur/blob/main/src/vad_audio.py) for frame generation and PCM
   conversion.
3. [`src/vad_live.py`](https://github.com/laceyp99/murmur/blob/main/src/vad_live.py) for live worker state.
4. [`src/vad_segmenter.py`](https://github.com/laceyp99/murmur/blob/main/src/vad_segmenter.py) for offline segmentation.
5. [`tests/test_vad.py`](https://github.com/laceyp99/murmur/blob/main/tests/test_vad.py) for expected edge cases.
