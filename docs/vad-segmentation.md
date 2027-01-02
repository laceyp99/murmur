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
| `silence_duration_ms` | 320 | `vad_silence_duration_ms` = 400 | Silence needed before ending a phrase, shown in Settings as **Pause between phrases**. |
| `min_segment_duration_ms` | 220 | 220 | Shorter phrases are discarded, unless they fall inside a group. |
| `merge_gap_ms` | 40 | 40 | Merge phrases when the gap remaining after padding is at most this long. |
| `group_duration_ms` | 0 (off) | 10000 | Join phrases until they span at least this long, including the pauses between them. |
| `group_max_pause_ms` | 0 | 3000 | Send a shorter group once a pause reaches this length. |

**Extra audio around speech** controls how much audio Murmur keeps on both
sides of each phrase. It keeps a little more at the end than at the start.

## Phrase Grouping

Whisper makes more mistakes on clips that last only a second or two. Murmur
therefore finds phrases first, then joins neighboring phrases into one segment
before transcription. The audio between them is kept.

A group is sent to Whisper when the first of these happens:

- It spans at least 10 seconds when a phrase ends. Murmur never cuts a phrase to
  hit 10 seconds, so groups can be longer.
- You pause for 3 seconds. This keeps long silences out of the audio given to
  Whisper.
- You stop recording.

For example, phrases lasting 4, 3, and 5 seconds with short pauses become one
segment. Live and offline segmentation group phrases the same way.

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
    CountingSilence --> ClosePhrase: silence threshold reached and merge impossible
    InSpeech --> ClosePhrase: recording stopped
    CountingSilence --> ClosePhrase: recording stopped
    ClosePhrase --> WaitingForSpeech: no group and padded phrase too short
    ClosePhrase --> GroupOpen: phrase accepted or group already open
    GroupOpen --> InSpeech: speech frame detected
    GroupOpen --> EmitSegment: 10 s spanned, 3 s pause, or recording stopped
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
    CurrentAudio -->|split or stop| Close["_close_phrase"]
    Close -->|group needs more audio| CurrentAudio
    Close -->|group ready| Seal["_seal_segment"]
    CurrentAudio -->|long pause| Seal
    Seal --> Callback["on_segment(LiveSpeechSegment)"]
```

Live and offline detection both account for the extra audio around each
phrase when deciding where to split. A brief pause can keep two phrases
together. A longer pause completes the phrase and adds it to the current
[group](#phrase-grouping), which Whisper transcribes while you continue recording.

When you stop, Murmur sends the remaining audio to Whisper immediately.
It does not wait for more silence.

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
    Map --> Group["_group_segments"]
    Group --> Output["SpeechSegment list"]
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
