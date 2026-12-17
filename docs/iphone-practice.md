# Practice capture feasibility · 17 December 2026

Use permitted practice or postgame review only. The fallback is a completed
local MOV or MP4 via #23. [Apple's recording guide](https://support.apple.com/en-us/102653)
describes Control Center recording to Photos. Some apps prohibit capture and
screen mirroring cannot run concurrently. For an external console, a screen
recording alone cannot see the TV. Use the phone camera for a local recording.

A candidate for on-device content is a user-started broadcast extension.
[ReplayKit sample handling](https://developer.apple.com/documentation/replaykit/rpbroadcastsamplehandler)
is the integration point to investigate on the target SDK. Confirm API availability,
signing, extension memory and thermal behavior on each target device before use.
No extension is built here. Disable the microphone, silence notifications,
exclude unrelated screens, keep processing local and discard raw samples.

For each device and OS, compare a short and sustained practice session.
Timestamp every selected frame before buffering and after recognition on
the same monotonic clock. Feed sequence numbers and both times in milliseconds
to assess_stream. Preselect a budget. Fall back on missing frames or excess
p95. A stopped stream needs a separate watchdog. Test interruptions, recovery,
battery draw and OCR against manually labeled recordings. No device results yet.
