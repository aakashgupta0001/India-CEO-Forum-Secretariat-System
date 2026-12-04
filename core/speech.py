"""Speech to text with the recogniser built into Windows. The recording never leaves this computer and is deleted
straight after it is read."""
import os
import subprocess
import tempfile

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from .permissions import has_role, require

LIMIT = 8 * 1024 * 1024  # about four minutes of 16 kHz speech
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$engine = New-Object System.Speech.Recognition.SpeechRecognitionEngine ([Globalization.CultureInfo]'en-US')
$engine.LoadGrammar((New-Object System.Speech.Recognition.DictationGrammar))
$engine.SetInputToWaveFile($env:FORUM_WAV)
$words = @()
while ($true) {
  try { $result = $engine.Recognize() } catch [InvalidOperationException] { break }  # end of the recording
  if (-not $result) { break }
  $words += $result.Text
}
$engine.Dispose()
$words -join ' '
"""


class Failed(Exception):
    pass


def transcribe(wav_bytes):
    if os.name != "nt":
        raise Failed("Voice input needs Windows.")
    if wav_bytes[:4] != b"RIFF" or wav_bytes[8:12] != b"WAVE":
        raise Failed("The recording was not understood.")
    handle, path = tempfile.mkstemp(suffix=".wav")
    try:
        with os.fdopen(handle, "wb") as file:
            file.write(wav_bytes)
        try:
            done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
                                  capture_output=True, timeout=180, env={**os.environ, "FORUM_WAV": path},
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired):
            raise Failed("Speech recognition did not finish. Please type instead.")
        if done.returncode:
            raise Failed("Windows speech recognition is not available on this computer.")
        return done.stdout.decode("utf-8", "replace").strip()
    finally:
        os.remove(path)


@require(has_role)
@require_POST
def listen(request):
    upload = request.FILES.get("audio")
    if not upload or upload.size > LIMIT:
        return JsonResponse({"error": "Please keep a recording under four minutes."}, status=400)
    try:
        text = transcribe(upload.read())
    except Failed as problem:
        return JsonResponse({"error": str(problem)}, status=400)
    return JsonResponse({"text": text} if text else {"error": "I did not catch that. Please try again."},
                        status=200 if text else 400)
