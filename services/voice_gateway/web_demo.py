"""Minimal self-contained HTML demo page for the JanMitra voice gateway.

Returns a single HTML string with no external asset dependencies.
The page uses the browser MediaRecorder API to capture microphone audio,
POSTs it to /voice/audio as multipart/form-data, and plays back the
returned WAV response.

A text fallback form POSTs to /voice/text for environments where the
browser microphone is unavailable or for quick demo use.
"""

from __future__ import annotations


def get_demo_html() -> str:
    return """\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>JanMitra Voice Demo</title>
<style>
  body { font-family: sans-serif; max-width: 640px; margin: 2rem auto; padding: 0 1rem; }
  h1 { color: #1a4c8e; }
  .lang-select { margin-bottom: 1rem; }
  button { padding: 0.5rem 1.2rem; font-size: 1rem; border-radius: 4px; cursor: pointer; }
  #record-btn { background: #1a4c8e; color: #fff; border: none; }
  #record-btn.recording { background: #c0392b; }
  #status { margin-top: 0.5rem; font-size: 0.9rem; color: #555; min-height: 1.2em; }
  audio { display: block; margin-top: 1rem; width: 100%; }
  hr { margin: 2rem 0; }
  .text-form input[type=text] { width: 70%; padding: 0.4rem; font-size: 1rem; }
  .text-form button { margin-left: 0.5rem; background: #2ecc71; color: #fff; border: none; }
  #text-response { margin-top: 1rem; background: #f4f4f4; padding: 0.8rem; border-radius: 4px;
                   white-space: pre-wrap; min-height: 2em; font-size: 0.95rem; }
  .label { font-weight: bold; margin-bottom: 0.3rem; display: block; }
</style>
</head>
<body>
<h1>JanMitra &#x0B1C;&#x0B28; &#x0B2E;&#x0BF1;&#x0B24;&#x0B4D;&#x0BB0;</h1>
<p>Voice demo &mdash; speak in Odia, Hindi, or English.</p>

<div class="lang-select">
  <label for="lang"><span class="label">Language / &#x0B2D;&#x0B3E;&#x0B37;&#x0B3E;</span></label>
  <select id="lang">
    <option value="or">Odia (&#x0B13;&#x0B21;&#x0B3C;&#x0B3F&#x0B06;)</option>
    <option value="hi">Hindi (&#x0939;&#x093F;&#x0928;&#x094D;&#x0926;&#x0940;)</option>
    <option value="en" selected>English</option>
    <option value="sat">Santali</option>
    <option value="kxu">Kui</option>
    <option value="hoc">Ho</option>
  </select>
</div>

<button id="record-btn">&#x1F3A4; Start Recording</button>
<div id="status">Click the button to begin.</div>
<audio id="playback" controls hidden></audio>

<hr />

<h2>Text Input (bypass STT/TTS)</h2>
<div class="text-form">
  <input type="text" id="user-text" placeholder="Type your question here&hellip;" />
  <button id="send-btn">Send</button>
</div>
<div id="text-response"></div>

<script>
(function () {
  var convId = null;
  var mediaRec = null;
  var chunks = [];
  var isRecording = false;
  var recBtn = document.getElementById('record-btn');
  var statusEl = document.getElementById('status');
  var audioEl = document.getElementById('playback');
  var sendBtn = document.getElementById('send-btn');
  var textInput = document.getElementById('user-text');
  var textResp = document.getElementById('text-response');

  // ---- Voice recording ----
  recBtn.addEventListener('click', function () {
    if (isRecording) {
      stopRecording();
    } else {
      startRecording();
    }
  });

  function startRecording() {
    if (!navigator.mediaDevices) {
      statusEl.textContent = 'Microphone not available in this browser/context.';
      return;
    }
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      chunks = [];
      mediaRec = new MediaRecorder(stream);
      mediaRec.ondataavailable = function (e) { if (e.data.size > 0) chunks.push(e.data); };
      mediaRec.onstop = function () { handleAudioBlob(stream); };
      mediaRec.start();
      isRecording = true;
      recBtn.textContent = '⏹ Stop Recording';
      recBtn.classList.add('recording');
      statusEl.textContent = 'Recording…';
    }).catch(function (err) {
      statusEl.textContent = 'Microphone error: ' + err.message;
    });
  }

  function stopRecording() {
    if (mediaRec && isRecording) {
      mediaRec.stop();
      isRecording = false;
      recBtn.textContent = '🎤 Start Recording';
      recBtn.classList.remove('recording');
      statusEl.textContent = 'Processing…';
    }
  }

  function handleAudioBlob(stream) {
    stream.getTracks().forEach(function (t) { t.stop(); });
    var blob = new Blob(chunks, { type: 'audio/webm' });
    var lang = document.getElementById('lang').value;
    var fd = new FormData();
    fd.append('audio', blob, 'recording.webm');
    fd.append('source_language', lang);
    if (convId) fd.append('conversation_id', convId);

    fetch('/voice/audio', { method: 'POST', body: fd })
      .then(function (r) {
        var cid = r.headers.get('X-Conversation-Id');
        if (cid) convId = cid;
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.blob();
      })
      .then(function (wavBlob) {
        var url = URL.createObjectURL(wavBlob);
        audioEl.src = url;
        audioEl.hidden = false;
        audioEl.play();
        statusEl.textContent = 'Response ready. Conversation: ' + (convId || 'new');
      })
      .catch(function (err) {
        statusEl.textContent = 'Error: ' + err.message;
      });
  }

  // ---- Text input ----
  sendBtn.addEventListener('click', function () { sendText(); });
  textInput.addEventListener('keydown', function (e) { if (e.key === 'Enter') sendText(); });

  function sendText() {
    var txt = textInput.value.trim();
    if (!txt) return;
    var lang = document.getElementById('lang').value;
    var payload = { user_text: txt, language: lang };
    if (convId) payload.conversation_id = convId;

    textResp.textContent = 'Thinking…';
    fetch('/voice/text', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.conversation_id) convId = data.conversation_id;
        textResp.textContent = data.assistant_text || JSON.stringify(data);
      })
      .catch(function (err) {
        textResp.textContent = 'Error: ' + err.message;
      });
  }
})();
</script>
</body>
</html>
"""
