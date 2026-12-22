# Real Urdu audio smoke test — 19 November 2026

> **Operating-mode note:** This test record references the earlier single-host
> exhibition setup. In the current **Merchant Platform** (React portal +
> Celery voice worker), uploaded voice notes are transcribed offline and
> **always require staff review** before updating an order reply. See
> [MERCHANT_PLATFORM.md](MERCHANT_PLATFORM.md) and [FEATURE_STATUS.md](FEATURE_STATUS.md).

Command: `python scripts/test_voice.py` (exit 0), using the bundled, attributed
Google FLEURS Urdu/Pakistan recording, test row 0, record ID 1806. This is general
read speech, not a COD customer note. See `data/voice_samples/ATTRIBUTION.md`.

Backend: faster-whisper 1.2.1, multilingual `small`, CPU / int8; cached weights,
offline inference; PyAV 16.1.0. The transcript below is the actual output,
including its errors. It has not been replaced with the dataset reference text.

## Transcript (verbatim)

```text
ان کے دور میں خفیب تلو اس ایزا مسئلہ نہیں تھا جیسا کہ وہ آج ہے ان کی سقونت ایسے شہروں یا حوزات میں ہے جہاں تک بہسانی پہنچا جا سکتا ہے بہنسبتین مقامات کے جو مادرن زمانے میں تعمیر کی گئے گئے
```

Intent: `UNCLEAR`. This sample does not confirm or deny a COD order. It is a
pipeline smoke test, not an Urdu ASR accuracy benchmark or a customer-study result.

## Failure found and repaired

The initial install resolved PyAV 19.0.2. The real transcription and a minimal
decoder regression both failed with:

```text
TypeError: open() got an unexpected keyword argument 'metadata_errors'
```

faster-whisper 1.2.1 passes that argument to PyAV. Pinning PyAV 16.1.0 repaired
the decoder and the same audio then transcribed successfully. The regression
decodes an actual WAV without downloading model weights, so CI catches this
dependency breakage cheaply. Other voice tests cover missing/oversized input,
verbatim output, and explicit model-unavailable errors.

The dashboard and API preview transcripts before applying them. Silence or
low-confidence output requests another reply; it cannot be applied by the voice
action. The parser is conservative offline rules, not a claimed multilingual LLM.
# Voice job latency budget

On a warmed exhibition machine, allow 30 seconds of inference for the bundled
12-second clip and 60 seconds from submission when both worker slots are busy.
Rehearse the actual stage machine and use the scripted text reply if the voice
budget is exceeded. Longer clips (up to 60 seconds of audio) can take longer.

The authenticated API returns 202 for a valid upload. Poll
`GET /orders/{order_id}/voice/{job_id}` for `queued`, `running`, `done`, or
`failed`. Two worker slots share one offline Whisper model per process. The
four-job admission limit includes running jobs. A full queue returns 429.
The same operator and order are required to retrieve a result. Finished
results expire after ten minutes. Applied text follows the raw-reply retention
policy. The dashboard keeps an explicit transcript preview and apply action.

With `commit_decision=true`, the API applies an eligible transcript only if
the decision revision still matches the submission. A superseded result
remains visible in the completed job with `applied=false`, `superseded=true`
and `needs_review=true`. Its audit event records the revisions. The decision
and reply history retain the newer answer.

Restarting the process discards all voice and retrain job IDs, including jobs
still running. Check the order's saved decision before submitting audio again.
