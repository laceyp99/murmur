# Transcription And Cleanup

murmur uses Whisper for speech-to-text and an optional Ollama model—local by
default—for a single final cleanup pass. Segment transcription and document
cleanup are kept separate so the live path can transcribe chunks early without
asking the LLM to rewrite partial text.

## Whisper Model Ownership

`Transcriber` owns Whisper model loading, device selection, audio normalization,
segment transcription, and final document cleanup.

```mermaid
flowchart TB
    Config["Config<br/>model, device, language"] --> Device["_get_device"]
    Device --> Model["whisper.load_model"]
    Model --> Transcriber["Transcriber"]

    Segment["Audio segment"] --> Prepare["_prepare_audio<br/>float32 mono normalized"]
    Prepare --> Whisper["Whisper transcribe<br/>task=transcribe"]
    Whisper --> SegmentCleanup["_post_process_segment_text"]
    SegmentCleanup --> SegmentText["Segment text"]
```

The live worker calls `transcribe_segment()`, which returns segment text without
document-level cleanup. The offline path calls `transcribe_segments()`, which
transcribes each segment, joins the text, and then calls `finalize_text()`.

The configured `device` selects CUDA only when it is requested and available;
otherwise `Transcriber` uses CPU. Whisper calls are made with `task="transcribe"`
and the configured language (or automatic detection when language is empty or
`null`). Before text is accepted, Whisper result segments with both metadata
fields are filtered when `no_speech_prob > 0.4` and `avg_logprob <= -0.6`.
Segments with missing filter metadata are retained.

## Live Accumulation

```mermaid
flowchart LR
    Segment0["LiveSpeechSegment id=0"] --> Worker["LiveTranscriptionWorker"]
    Segment1["LiveSpeechSegment id=1"] --> Worker
    Segment2["LiveSpeechSegment id=2"] --> Worker

    Worker --> Chunk0["TranscriptChunk id=0"]
    Worker --> Chunk1["TranscriptChunk id=1"]
    Worker --> Chunk2["TranscriptChunk id=2"]

    Chunk0 --> Accumulator["TranscriptAccumulator"]
    Chunk1 --> Accumulator
    Chunk2 --> Accumulator
    Accumulator --> Ordered["ordered_chunks() sorted by segment_id"]
    Ordered --> Finalize["finalize_segment_texts<br/>remove boundary periods + document cleanup"]
```

`TranscriptAccumulator` stores chunks by `segment_id` and returns them in sorted
order. This makes the output stable even if callback timing changes.

At stop time, `finalize_segment_texts()` joins the ordered live chunks and applies
document cleanup. The offline path uses the same cleanup. Joining skips empty
chunks, normalizes spacing, and removes trailing periods from nonfinal chunks
to reduce breaks caused by pauses. Casing and other punctuation are preserved,
as are periods inside chunks and at the end of the final chunk. Document cleanup
adds final punctuation when needed. Real sentence breaks and abbreviation periods
at nonfinal chunk endings are also removed; unwanted capitals can remain.

## Final Cleanup

Final cleanup has two layers:

1. Local cleanup in `Transcriber._post_process_document()`.
2. Optional Ollama cleanup in `LLMPostProcessor.process()`.

The Ollama processor is constructed lazily on the first finalization that needs
it. When **Preload Ollama model** is on, warmup runs in the background after the
hotkey registers and again each time a recording starts. Ollama unloads a model
after 10 idle minutes, so warming at recording start lets a cold model load
while you speak instead of after Stop. Only one warmup runs at a time. Warmup
only checks for the configured installed model and attempts to load it into
memory; it does not download a missing model. If the client cannot be built, the
request fails, or the response fails the acceptance gate, the local cleanup
result is returned, and the overlay reads "Copied without cleanup."

During dictation, connecting to Ollama is capped at 5 seconds per address;
`ollama_timeout_seconds` (5 to 300 seconds, default 15) covers model loading
and the response. With warmup on, a loaded model usually replies in one or two
seconds, so the short default caps the wait for a stuck host. A request that
runs past it keeps the local cleanup result. Raise it if Ollama runs on a CPU
or long dictations come back without cleanup. Warmup runs in the
background, so it waits at least 120 seconds to connect and load (Windows
usually gives up on an unanswered connection after about 21 seconds). A failed
dictation connection makes later sessions skip Ollama for 30 seconds, recorded
as `cleanup_unreachable_skip`. A slow response is not remembered.

```mermaid
stateDiagram-v2
    state "Warmup at startup or recording start (background)" as Warmup
    state "Normal cleanup" as Normal
    state "Skipping Ollama for 30 s" as Skip

    [*] --> Warmup: murmur starts, hotkey ready
    Normal --> Warmup: recording starts
    Warmup --> Normal: model loaded
    Warmup --> Normal: no answer in about 21 s, warning only
    Normal --> Normal: connects within 5 s, cleaned text
    Normal --> Normal: slow reply times out, local text
    Normal --> Skip: no connection within 5 s, local text
    Skip --> Skip: dictation gets local text instantly
    Skip --> Normal: 30 s pass
```

All configured models receive the same request profile: thinking disabled,
`num_ctx=4096`, temperature `0`, and a 10-minute keep-alive.

Before sending a request, murmur conservatively estimates the complete message
token count as the larger of words divided by `0.75` or characters divided by
`4`, rounded up. The output allowance is the largest of three tokens per input
word, input characters divided by `4` rounded up, or 64 tokens. The cleanup
instructions, transcript, and space reserved for the response must fit within
90% of the model's context window. The remaining 10% provides a buffer for
errors in our token estimates. Requests that exceed that budget bypass Ollama
and return the locally cleaned transcript. This fallback emits a
content-safe operational log message without transcript text or a desktop warning.

```mermaid
flowchart TB
    RawText["Joined transcript text"] --> LocalCleanup["Local cleanup<br/>spacing, punctuation, capitalization"]
    LocalCleanup --> Empty{"Text empty?"}
    Empty -->|yes| ReturnEmpty["Return empty text"]
    Empty -->|no| Enabled{"ollama_enabled?"}
    Enabled -->|no| ReturnLocal["Return local cleaned text"]
    Enabled -->|yes| BuildProcessor["Build LLMPostProcessor lazily"]
    BuildProcessor --> Available{"Processor available?"}
    Available -->|no| ReturnLocal
    Available -->|yes| BuildMessages["Build system, examples, vocab, transcript prompt"]
    BuildMessages --> Budget{"Fits context budget?"}
    Budget -->|no| ReturnLocal
    Budget -->|yes| Recent{"Connection failed<br/>in last 30s?"}
    Recent -->|yes| ReturnLocal
    Recent -->|no| Ollama["Ollama chat request<br/>5s connect limit"]
    Ollama --> Completion{"done=true and done_reason=stop?"}
    Completion -->|yes| Content{"Message content is a string?"}
    Content -->|yes| Normalize["Normalize model output"]
    Content -->|no| ReturnLocal
    Completion -->|no| ReturnLocal
    Normalize --> Greeting["Strip invented greeting"]
    Greeting --> Gate{"Acceptable output?"}
    Gate -->|yes| ReturnLLM["Return LLM cleaned text"]
    Gate -->|no| ReturnLocal
    Ollama -->|exception| ReturnLocal
    Ollama -->|connection failed| Remember["Remember for 30s"] --> ReturnLocal
```

## Ollama Acceptance Gate

Before extracting text, the client requires `done=true` and `done_reason="stop"`
for both dictionary and SDK-object responses. Output-limit completion
(`done_reason="length"`), unfinished responses, and missing or unknown completion
metadata return the locally cleaned transcript through the existing failure
fallback. No partial model text is accepted or logged.

Message content must be a string for both dictionary and SDK-object responses.
Null and other non-string values are treated as empty output, so the existing
acceptance gate retains the locally cleaned Whisper transcript without logging
the response content.

The completed LLM output is accepted only if it still looks like transcript
text. The gate rejects output when it is:

- Empty.
- Opened with an assistant-style phrase the dictation did not open with, such as
  "sure", "of course", or "here's the cleaned transcript". The check also
  covers these phrases immediately after a retained greeting such as "Hi Pat,".
  Murmur compares the phrase at the same position in the dictation, allowing
  spelling corrections such as "High Pat" to "Hi Pat". Filler and repeated
  words in the dictation are ignored.
- Much longer than the input.
- Markdown heading shaped.
- List shaped.
- Chat transcript shaped with labels such as `user:` or `assistant:`, including
  a label immediately after a greeting.

This is intentionally conservative. The LLM pass should improve punctuation,
capitalization, spacing, and obvious recognition mistakes, but it should not
turn dictated text into an answer, a list, or a rewritten document.

Before the gate runs, code fences and quotation marks wrapped around the whole
output are removed. Quotes stay when the text inside has more of the same kind,
so `"Yes," she said, and then, "No."` keeps all four.

## Invented Greeting Guard

Before validation, `strip_invented_greeting` removes invented greetings to a
name in `speaker_names` or bare greeting lines such as `Hi,`. This lets the
gate catch assistant replies that start with a greeting, such as “Hi Pat,
here's the cleaned transcript.” Murmur keeps dictated greetings and greetings
to other people. It also keeps the greeting if removing it would leave no text.

The dictation check skips filler such as `um` or `like` and accepts misheard
greetings such as `High Pat`. A known miss is `High priority...`, which can
preserve an invented bare greeting.

## Vocabulary Overrides

`user_vocab.json` is loaded lazily when the LLM post-processor is built. It
fills the prompt's last section, `Confirmed vocabulary (use only in the matching
context, not as unconditional replacements):`. This keeps personal names and
project-specific terms out of the codebase while still allowing the local
cleanup model to prefer them. Source launches read the file from the repository
root; packaged launches read it from `%APPDATA%\murmur\user_vocab.json`.

The file is a JSON list of entries, each with a `category` and the `text` the
model should know, usually the correct term followed by its common mishearings:

```json
[
  {"category": "Self-introduction", "text": "Pat Lacey (Lacy, Lisey)."},
  {"category": "Technical context", "text": "MkDocs (MK docs), n8n (NAN)."}
]
```

Each entry becomes one line directly under the header, in file order:

```text
Confirmed vocabulary (use only in the matching context, not as unconditional replacements):
- Self-introduction: Pat Lacey (Lacy, Lisey).
- Technical context: MkDocs (MK docs), n8n (NAN).
```

Entries without a string `category` and `text` are skipped with a warning, and
a file that is not a JSON list is ignored with a warning. Without a file, or
without valid entries, the header is left out of the prompt.

## Implementation Map

| Concern | Code |
| --- | --- |
| Whisper model loading | [`src/transcription.py`](https://github.com/laceyp99/murmur/blob/main/src/transcription.py) |
| Segment transcription | [`src/transcription.py`](https://github.com/laceyp99/murmur/blob/main/src/transcription.py) |
| Live transcription queue | [`src/transcription_live.py`](https://github.com/laceyp99/murmur/blob/main/src/transcription_live.py) |
| Transcript ordering and metrics | [`src/transcription_live.py`](https://github.com/laceyp99/murmur/blob/main/src/transcription_live.py) |
| Ollama client wrapper | [`src/llm_postprocess.py`](https://github.com/laceyp99/murmur/blob/main/src/llm_postprocess.py) |
| LLM prompt and acceptance gate | [`src/llm_postprocess.py`](https://github.com/laceyp99/murmur/blob/main/src/llm_postprocess.py) |
| User vocabulary loading | [`src/user_vocab.py`](https://github.com/laceyp99/murmur/blob/main/src/user_vocab.py) |
