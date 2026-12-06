// Differential drive, capture/replay portal and managed BiomeRTE output stream.
#include <Arduino.h>
#include <ArduinoOTA.h>
#include <Preferences.h>
#include <DNSServer.h>
#include <WebServer.h>
#include <WiFi.h>
#include <driver/gpio.h>
#include <driver/ledc.h>
#include <esp_ota_ops.h>
#include <esp_rom_gpio.h>
#include <esp_system.h>
#include <esp_wifi.h>
#include <soc/gpio_sig_map.h>
#include <esp_timer.h>
#include <mbedtls/md.h>
#include <time.h>
#include "RoverSocket.h"
#include "DifferentialDrive.h"

#ifndef ROVER_STEP_BUILD
#define ROVER_STEP_BUILD "rover-drive.1"
#endif
constexpr char FIRMWARE_BUILD[] = ROVER_STEP_BUILD;
constexpr char AP_NAME[] = "Rover-Step";
char portalPassword[25] = {};
const IPAddress NO_IP(0, 0, 0, 0);
constexpr uint8_t AP_CHANNEL = 1;
constexpr uint32_t AP_RETRY_MS = 5000;
constexpr auto &STEP_PINS = RoverSocket::StepPins;
constexpr uint8_t STEP_COUNT = sizeof(STEP_PINS) / sizeof(STEP_PINS[0]);
constexpr uint32_t HOLD_TIMEOUT_MS = 600;
constexpr uint32_t MIN_HZ = 50;
constexpr uint32_t MAX_HZ = 5000;
constexpr uint32_t DEFAULT_HZ = 250;
constexpr uint32_t MIN_DUTY = 5;
constexpr uint32_t MAX_DUTY = 95;
constexpr uint32_t DUTY_PERIOD = 4096;
constexpr ledc_mode_t PWM_MODE = LEDC_LOW_SPEED_MODE;
static_assert(STEP_COUNT <= LEDC_TIMER_MAX && STEP_COUNT <= LEDC_CHANNEL_MAX,
              "Each STEP output needs its own PWM timer and channel");

struct Hold {
  uint32_t id = 0;
  uint32_t renewedAt = 0;
  uint32_t frequency = DEFAULT_HZ;
  uint32_t dutyPercent = 95;
};

bool expired(const Hold &command, uint32_t now);
bool startStep(uint8_t index, const Hold &command);

WebServer server(80);
DNSServer dns;
portMUX_TYPE holdLock = portMUX_INITIALIZER_UNLOCKED;
Hold holds[STEP_COUNT];
bool outputFault = false;
uint64_t motionEpoch = 0;
bool pinsChanging = false;
char driveBootId[33] = {};
bool updating = false;
struct SocketOutput {
  bool live = false;
  bool fencing = false;
  uint8_t mask = 0;
  int64_t deadlineUs = 0;
  uint64_t sequence = 0;
  uint64_t appliedSequence = 0;
  bool applied = false;
  uint8_t hardwareMask = 0;
};
SocketOutput socketOutput;
IPAddress portalIp;
bool dnsReady = false;
uint32_t lastApAttempt = 0;

struct NetworkSettings {
  uint32_t format;
  char ssid[33];
  char wifiPassword[65];
  char otaPassword[33];
};

constexpr uint32_t NETWORK_FORMAT = 0x52535431;
NetworkSettings network = {};
static_assert(sizeof(NetworkSettings) == 136, "Preserve existing USB provisioning record");
char otaHost[32] = {};
uint32_t lastStationAttempt = 0;
bool otaReady = false;
char serialLine[152] = {};
size_t serialLength = 0;
bool serialOverflow = false;

const char PORTAL[] PROGMEM = R"PORTAL(<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Rover drive control</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #101418; color: #f1f5f9; font: 16px system-ui, sans-serif; }
  main { max-width: 30rem; margin: 0 auto; padding: 2rem 1rem; }
  h1 { margin: 0 0 1.25rem; font-size: 1.65rem; }
  .grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: .75rem; }
  label { display: grid; gap: .35rem; }
  input, select, button { font: inherit; border: 1px solid #536473; border-radius: .65rem; }
  input, select { width: 100%; padding: .65rem; background: #1c252e; color: inherit; }
  button { min-height: 5.5rem; background: #233648; color: inherit; font-weight: 650;
           touch-action: none; user-select: none; -webkit-user-select: none; -webkit-touch-callout: none; }
  button:active, button[aria-pressed="true"] { background: #8be0cb; color: #102720; border-color: #8be0cb; }
  button:focus-visible { outline: 2px solid #8be0cb; outline-offset: 3px; }
  .sequences { border-top: 1px solid #536473; margin-top: 1.5rem; padding-top: 1rem; }
  .sequences h2 { font-size: 1.25rem; margin: 0 0 .85rem; }
  .sequence-actions { margin: .75rem 0; }
  .sequence-actions button { min-height: 2.85rem; }
  button:disabled { opacity: .46; }
  #sequence-stop[data-running="true"] {
    position: fixed; z-index: 2; bottom: 1rem; right: 1rem; padding: .6rem 1rem;
    background: #712b32; border-color: #e38c96;
  }
  small { display: block; margin-top: .35rem; font-weight: 400; }
  p { color: #bac8d3; }
</style>
</head>
<body><main>
<h1>Rover drive control</h1>
<div class="grid">
  <label>Frequency (Hz)<input id="hz" type="number" min="50" max="5000" value="250" required></label>
  <label>Duty cycle (%)<input id="duty" type="number" min="5" max="95" value="95" required></label>
</div>
<p>Hold a direction on either or both sides. Release to stop that side.</p>
<div class="grid">
  <button data-channel="0" type="button" aria-pressed="false">Left forward<small>GPIO0</small></button>
  <button data-channel="1" type="button" aria-pressed="false">Right forward<small>GPIO1</small></button>
  <button data-channel="2" type="button" aria-pressed="false">Left reverse<small>GPIO3</small></button>
  <button data-channel="3" type="button" aria-pressed="false">Right reverse<small>GPIO10</small></button>
</div>
<p id="status" role="status">Loading controls. If this message stays, open 192.168.4.1 in your browser.</p>
<section class="sequences" aria-labelledby="sequence-title">
<h2 id="sequence-title">Navigation sequences</h2>
<label>Sequence name <input id="sequence-name" type="text" maxlength="80" placeholder="Optional name"></label>
<div class="grid sequence-actions">
  <button id="sequence-record" type="button" disabled>Record</button>
  <button id="sequence-stop" type="button" disabled>Stop</button>
</div>
<label>Saved sequences <select id="sequence-list" disabled></select></label>
<div class="grid sequence-actions">
  <button id="sequence-replay" type="button" disabled>Replay</button>
  <button id="sequence-delete" type="button" disabled>Delete</button>
</div>
<p id="sequence-status" role="status"></p>
</section>
</main>
<script>
(function () {
  'use strict';

  var frequency = document.getElementById('hz');
  var duty = document.getElementById('duty');
  var statusLine = document.getElementById('status');
  var buttons = document.querySelectorAll('[data-channel]');
  var gestures = new Array(buttons.length);
  var lastError = '';
  var sequenceName = document.getElementById('sequence-name');
  var sequenceList = document.getElementById('sequence-list');
  var sequenceStatus = document.getElementById('sequence-status');
  var recordButton = document.getElementById('sequence-record');
  var stopButton = document.getElementById('sequence-stop');
  var replayButton = document.getElementById('sequence-replay');
  var deleteButton = document.getElementById('sequence-delete');
  var storage = null;
  var sequencePrefix = 'rover-step:sequence:v1:';
  var recording = null;
  var draft = null;
  var playback = null;
  var saved = {};
  var sequenceMessage = '';

  function now() {
    return window.performance && window.performance.now ? window.performance.now() : Date.now();
  }

  function controlsIdle() {
    for (var i = 0; i < gestures.length; i++) {
      if (gestures[i]) return false;
    }
    return true;
  }

  function validPwm(hz, percent) {
    return hz >= 50 && hz <= 5000 && hz === Math.floor(hz) &&
      percent >= 5 && percent <= 95 && percent === Math.floor(percent);
  }

  function validSequence(sequence) {
    if (!sequence || typeof sequence.name !== 'string' || !sequence.name ||
        typeof sequence.created !== 'number' || !isFinite(sequence.created) ||
        !Array.isArray(sequence.events) || !sequence.events.length) return false;
    var active = new Array(buttons.length);
    var last = 0;
    for (var i = 0; i < sequence.events.length; i++) {
      var event = sequence.events[i];
      if (!Array.isArray(event) || (event.length !== 2 && event.length !== 4)) return false;
      var time = event[0];
      var channel = event[1];
      if (typeof time !== 'number' || !isFinite(time) || time < last ||
          typeof channel !== 'number' || channel < 0 || channel >= active.length ||
          channel !== Math.floor(channel)) return false;
      if (event.length === 4) {
        if (active[channel] || !validPwm(event[2], event[3])) return false;
        active[channel] = true;
      } else {
        if (!active[channel]) return false;
        active[channel] = false;
      }
      last = time;
    }
    return !active.some(function (value) { return value; });
  }

  function showSequenceControls() {
    var selected = !!saved[sequenceList.value];
    var running = !!(recording || playback);
    recordButton.disabled = !storage || running || !controlsIdle();
    recordButton.textContent = draft ? 'Save recording' : 'Record';
    stopButton.disabled = !running || !!(recording && recording.finishing) ||
      !!(playback && playback.stopping);
    stopButton.textContent = recording ? 'Stop & save' : (playback ? 'Stop replay' : 'Stop');
    stopButton.setAttribute('data-running', running ? 'true' : 'false');
    replayButton.disabled = running || !controlsIdle() || !selected;
    deleteButton.disabled = running || !selected;
    sequenceName.disabled = running || !!draft || !storage;
    sequenceList.disabled = running || !storage;
    sequenceStatus.textContent = sequenceMessage;
  }

  function loadSequences(selectKey) {
    var entries = [];
    saved = {};
    if (storage) {
      try {
        for (var i = 0; i < storage.length; i++) {
          var key = storage.key(i);
          if (!key || key.indexOf(sequencePrefix) !== 0) continue;
          var sequence;
          try { sequence = JSON.parse(storage.getItem(key)); } catch (_) { continue; }
          if (!validSequence(sequence)) continue;
          saved[key] = sequence;
          entries.push(key);
        }
      } catch (_) {
        storage = null;
        saved = {};
        entries = [];
        sequenceMessage = 'Open this page in your regular browser to save sequences.';
      }
    }

    entries.sort(function (a, b) { return saved[b].created - saved[a].created; });
    sequenceList.textContent = '';
    entries.forEach(function (key) {
      var option = document.createElement('option');
      var sequence = saved[key];
      var duration = sequence.events[sequence.events.length - 1][0] / 1000;
      option.value = key;
      option.textContent = sequence.name + ' · ' + duration.toFixed(1) + ' s';
      sequenceList.appendChild(option);
    });
    if (!entries.length) {
      var empty = document.createElement('option');
      empty.textContent = 'No saved sequences';
      empty.value = '';
      sequenceList.appendChild(empty);
    }
    sequenceList.value = saved[selectKey] ? selectKey : (entries[0] || '');
    showSequenceControls();
  }

  function saveRecording() {
    if (!draft || !storage) return;
    var key;
    try {
      do {
        key = sequencePrefix + draft.created + '-' + Math.random().toString(36).slice(2);
      } while (storage.getItem(key) !== null);
      storage.setItem(key, JSON.stringify(draft));
    } catch (_) {
      sequenceMessage = 'Could not save locally. Free browser storage and try Save recording again.';
      showSequenceControls();
      return;
    }

    sequenceMessage = 'Saved ' + draft.name + '.';
    draft = null;
    sequenceName.value = '';
    loadSequences(key);
  }

  function startRecording() {
    if (!storage || playback || recording || !controlsIdle()) return;
    if (draft) { saveRecording(); return; }
    var date = new Date();
    recording = {
      name: sequenceName.value.trim() || 'Sequence ' + date.toLocaleString(),
      created: date.getTime(),
      started: now(),
      events: [],
      finishing: false
    };
    sequenceMessage = 'Recording';
    showSequenceControls();
  }

  function observeRecording(command, action) {
    var trace = recording;
    if (!trace || command.trace !== trace) return;
    var previous = trace.events.length ? trace.events[trace.events.length - 1][0] : 0;
    var elapsed = Math.max(previous, Math.round(now() - trace.started));
    if (action === 'start') {
      command.recorded = true;
      trace.events.push([elapsed, command.channel, command.hz, command.duty]);
    } else if (action === 'stop' && command.recorded) {
      trace.events.push([elapsed, command.channel]);
    }
  }

  function settleSequences(channel) {
    if (recording && recording.finishing && controlsIdle()) {
      var sequence = {name: recording.name, created: recording.created, events: recording.events};
      recording = null;
      if (validSequence(sequence)) {
        draft = sequence;
        saveRecording();
      } else {
        sequenceMessage = 'No movement recorded.';
      }
    }

    if (playback && playback.stopping && controlsIdle()) {
      sequenceMessage = playback.result;
      playback = null;
    } else if (playback && !playback.stopping && playback.waiting === channel) {
      playback.waiting = -1;
      replayNext(playback);
    }
    showSequenceControls();
  }

  function stopSequence() {
    if (playback) { stopPlayback('Replay stopped.'); return; }
    if (!recording || recording.finishing) return;
    recording.finishing = true;
    sequenceMessage = 'Stopping and saving…';
    releaseAll();
    settleSequences(-1);
  }

  function stopPlayback(message) {
    if (!playback) return;
    clearTimeout(playback.timer);
    playback.stopping = true;
    playback.result = message;
    sequenceMessage = 'Stopping replay…';
    releaseAll();
    settleSequences(-1);
  }

  function interruptSequence(message) {
    if (recording) {
      recording = null;
      sequenceMessage = 'Recording interrupted. Start a new recording to try again.';
      releaseAll();
    }
    if (playback) stopPlayback(message);
    showSequenceControls();
  }

  function scheduleReplay(run, delay) {
    var slice = Math.min(delay, 2147483647);
    run.timer = setTimeout(function () {
      if (playback !== run || run.stopping) return;
      if (delay > slice) scheduleReplay(run, delay - slice);
      else replayNext(run);
    }, slice);
  }

  function replayNext(run) {
    if (playback !== run || run.stopping) return;
    if (document.hidden) { stopPlayback('Replay stopped because the page was hidden.'); return; }
    var event = run.events[run.index];
    var channel = event[1];
    var isStart = event.length === 4;
    if (isStart && gestures[channel]) {
      run.waiting = channel;
      return;
    }
    run.index++;
    if (isStart) {
      press(buttons[channel], channel, 'replay', 0, event[2], event[3]);
    } else {
      release(gestures[channel]);
    }
    if (playback !== run || run.stopping) return;
    if (run.index === run.events.length) {
      run.stopping = true;
      run.result = 'Replay complete.';
      settleSequences(-1);
    } else {
      scheduleReplay(run, run.events[run.index][0] - event[0]);
    }
  }

  function startReplay() {
    var sequence = saved[sequenceList.value];
    if (!sequence || recording || playback || !controlsIdle() || document.hidden) return;
    playback = {events: sequence.events, index: 0, timer: 0, waiting: -1, stopping: false};
    sequenceMessage = 'Replaying ' + sequence.name + '…';
    scheduleReplay(playback, playback.events[0][0]);
    showSequenceControls();
  }

  function deleteSequence() {
    var key = sequenceList.value;
    if (!storage || recording || playback || !saved[key]) return;
    try {
      storage.removeItem(key);
      sequenceMessage = 'Deleted ' + saved[key].name + '.';
      loadSequences('');
    } catch (_) {
      sequenceMessage = 'Could not delete the sequence.';
      showSequenceControls();
    }
  }

  function leavePage() {
    if (recording) interruptSequence('Recording stopped because the page lost focus.');
    if (playback) stopPlayback('Replay stopped because the page lost focus.');
    releaseAll();
  }

  function setupSequences() {
    try { storage = window.localStorage; } catch (_) { storage = null; }
    sequenceMessage = storage ? 'Record a route or select a saved sequence.' :
      'Open this page in your regular browser to save sequences.';
    recordButton.addEventListener('click', startRecording);
    stopButton.addEventListener('click', stopSequence);
    replayButton.addEventListener('click', startReplay);
    deleteButton.addEventListener('click', deleteSequence);
    sequenceList.addEventListener('change', showSequenceControls);
    loadSequences('');
  }

  function showStatus() {
    var active = [];
    var stopping = false;
    for (var i = 0; i < gestures.length; i++) {
      if (!gestures[i]) continue;
      if (gestures[i].held) active.push(i + 1);
      else stopping = true;
    }
    var state = active.length ? 'Holding STEP ' + active.join(', ') + '.' :
      (stopping ? 'Stopping…' : 'Ready');
    statusLine.textContent = lastError && !active.length && !stopping ?
      lastError : state + (lastError ? ' ' + lastError : '');
    showSequenceControls();
  }

  function showPressed(command, pressed) {
    command.button.setAttribute('aria-pressed', pressed ? 'true' : 'false');
  }

  function send(command, action) {
    var xhr = new XMLHttpRequest();
    var finished = false;
    command.pending = true;

    function complete() {
      if (finished) return;
      finished = true;
      command.pending = false;
      var accepted = xhr.status === 204;
      var name = 'STEP ' + (command.channel + 1);

      if (action === 'stop') {
        gestures[command.channel] = null;
        if (accepted) {
          observeRecording(command, action);
        } else {
          if (!lastError) lastError = name + ' stop was not acknowledged. Output times out automatically.';
          interruptSequence('Replay stopped after a command failed.');
        }
        showStatus();
        settleSequences(command.channel);
        return;
      }

      if (accepted) observeRecording(command, action);
      if (!accepted) {
        lastError = xhr.status === 409 ? name + ' is already held. Release and press again.' :
          (xhr.status === 403 ? 'Join Rover-Step and open 192.168.4.1 to control the outputs.' :
          name + ' request failed. Release and press again.');
        command.held = false;
        showPressed(command, false);
        interruptSequence('Replay stopped after a command failed.');
        showStatus();
      }

      if (!command.held) {
        send(command, 'stop');
        return;
      }

      command.timer = setTimeout(function () { send(command, 'renew'); }, 120);
    }

    try {
      xhr.open('POST', '/control', true);
      xhr.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
      xhr.setRequestHeader('X-Rover-Control', '1');
      xhr.timeout = 350;
      xhr.onload = complete;
      xhr.onerror = complete;
      xhr.ontimeout = complete;
      xhr.onabort = complete;
      xhr.send('action=' + action + '&id=' + command.id + '&channel=' + command.channel +
               '&hz=' + command.hz + '&duty=' + command.duty);
    } catch (_) {
      complete();
    }
  }

  function release(command) {
    if (!command || !command.held) return;
    command.held = false;
    clearTimeout(command.timer);
    showPressed(command, false);
    showStatus();
    if (!command.pending) send(command, 'stop');
  }

  function releaseAll() {
    for (var i = 0; i < gestures.length; i++) release(gestures[i]);
  }

  function releaseInput(kind, id) {
    for (var i = 0; i < gestures.length; i++) {
      var command = gestures[i];
      if (command && command.kind === kind && command.pointer === id) release(command);
    }
  }

  function start(button, clientChannel, kind, id) {
    if (playback || (recording && recording.finishing) || document.hidden) return false;
    var hz = Number(frequency.value);
    var percent = Number(duty.value);
    if (!validPwm(hz, percent)) {
      lastError = 'Use whole numbers: 50–5000 Hz and 5–95% duty.';
      showStatus();
      return false;
    }

    return press(button, clientChannel, kind, id, hz, percent);
  }

  function press(button, clientChannel, kind, id, hz, percent) {
    if (gestures[clientChannel]) return false;
    var command = {
      trace: recording,
      button: button,
      kind: kind,
      pointer: id,
      id: Math.floor(Math.random() * 4294967295) + 1,
      channel: clientChannel,
      hz: hz,
      duty: percent,
      held: true,
      pending: false,
      timer: 0
    };
    gestures[clientChannel] = command;
    lastError = '';
    showPressed(command, true);
    showStatus();
    send(command, 'start');
    return true;
  }

  function releasePointer(event) {
    releaseInput('pointer', event.pointerId);
  }

  function releaseTouch(event) {
    for (var i = 0; i < event.changedTouches.length; i++) {
      releaseInput('touch', event.changedTouches[i].identifier);
    }
  }

  function isHoldKey(event) {
    return event.key === ' ' || event.key === 'Spacebar' || event.key === 'Enter';
  }

  function bind(button) {
    var clientChannel = Number(button.getAttribute('data-channel'));
    if (window.PointerEvent) {
      button.addEventListener('pointerdown', function (event) {
        if (event.button !== 0 && event.pointerType !== 'touch') return;
        event.preventDefault();
        if (start(button, clientChannel, 'pointer', event.pointerId) && button.setPointerCapture) {
          try { button.setPointerCapture(event.pointerId); } catch (_) {}
        }
      });
      button.addEventListener('lostpointercapture', releasePointer);
    } else {
      button.addEventListener('touchstart', function (event) {
        event.preventDefault();
        for (var i = 0; i < event.changedTouches.length; i++) {
          var finger = event.changedTouches[i];
          if (!finger.target || button.contains(finger.target)) {
            start(button, clientChannel, 'touch', finger.identifier);
            break;
          }
        }
      }, {passive: false});
      button.addEventListener('mousedown', function (event) {
        if (event.button === 0) {
          event.preventDefault();
          start(button, clientChannel, 'mouse', 0);
        }
      });
    }
    button.addEventListener('keydown', function (event) {
      if (!isHoldKey(event)) return;
      event.preventDefault();
      if (!event.repeat) start(button, clientChannel, 'key', 0);
    });
    function releaseKey() {
      var command = gestures[clientChannel];
      if (command && command.kind === 'key') release(command);
    }
    button.addEventListener('keyup', function (event) {
      if (!isHoldKey(event)) return;
      event.preventDefault();
      releaseKey();
    });
    button.addEventListener('blur', releaseKey);
    button.addEventListener('contextmenu', function (event) { event.preventDefault(); });
  }

  for (var i = 0; i < buttons.length; i++) bind(buttons[i]);
  window.addEventListener('pointerup', releasePointer, true);
  window.addEventListener('pointercancel', releasePointer, true);
  window.addEventListener('touchend', releaseTouch, true);
  window.addEventListener('touchcancel', releaseTouch, true);
  window.addEventListener('mouseup', function () { releaseInput('mouse', 0); }, true);
  window.addEventListener('blur', leavePage);
  window.addEventListener('pagehide', leavePage);
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) leavePage();
  });
  setupSequences();
  showStatus();
}());
</script>
</body></html>)PORTAL";

bool expired(const Hold &command, uint32_t now) {
  return command.id != 0 && uint32_t(now - command.renewedAt) >= HOLD_TIMEOUT_MS;
}

bool driveStepLow(int pin) {
  const auto gpio = static_cast<gpio_num_t>(pin);
  // Load the low level before enabling or remapping the GPIO output.
  if (gpio_set_level(gpio, 0) != ESP_OK) return false;
  gpio_config_t config = {};
  config.pin_bit_mask = 1ULL << pin;
  config.mode = GPIO_MODE_OUTPUT;
  config.pull_down_en = GPIO_PULLDOWN_ENABLE;
  if (gpio_config(&config) != ESP_OK) return false;
  esp_rom_gpio_connect_out_signal(pin, SIG_GPIO_OUT_IDX, false, false);
  return true;
}

bool setupPwmTimers() {
  ledc_timer_config_t timer = {};
  timer.speed_mode = PWM_MODE;
  timer.duty_resolution = LEDC_TIMER_12_BIT;
  timer.freq_hz = DEFAULT_HZ;
  timer.clk_cfg = LEDC_USE_APB_CLK;
  for (uint8_t index = 0; index < STEP_COUNT; ++index) {
    timer.timer_num = static_cast<ledc_timer_t>(index);
    if (ledc_timer_config(&timer) != ESP_OK) return false;
  }
  return true;
}

bool startStep(uint8_t index, const Hold &command) {
  const auto timer = static_cast<ledc_timer_t>(index);
  const auto output = static_cast<ledc_channel_t>(index);
  if (ledc_set_freq(PWM_MODE, timer, command.frequency) != ESP_OK) return false;

  // Only attach PWM to a STEP pin while that output is being held.
  ledc_channel_config_t channel = {};
  channel.gpio_num = STEP_PINS[index];
  channel.speed_mode = PWM_MODE;
  channel.channel = output;
  channel.timer_sel = timer;
  if (ledc_channel_config(&channel) != ESP_OK) return false;

  const uint32_t duty = (DUTY_PERIOD * command.dutyPercent + 50) / 100;
  return ledc_set_duty(PWM_MODE, output, duty) == ESP_OK &&
         ledc_update_duty(PWM_MODE, output) == ESP_OK;
}

bool stopStep(uint8_t index) {
  const auto output = static_cast<ledc_channel_t>(index);
  const bool pwmStopped = ledc_stop(PWM_MODE, output, 0) == ESP_OK;
  const bool gpioLow = driveStepLow(STEP_PINS[index]);
  return pwmStopped && gpioLow;
}

void clearHolds() {
  portENTER_CRITICAL(&holdLock);
  for (Hold &hold : holds) hold.id = 0;
  socketOutput.live = false;
  socketOutput.applied = false;
  portEXIT_CRITICAL(&holdLock);
}

void neutralSocket() {
  portENTER_CRITICAL(&holdLock);
  socketOutput.live = false;
  socketOutput.applied = false;
  portEXIT_CRITICAL(&holdLock);
}

bool fenceSocket() {
  portENTER_CRITICAL(&holdLock);
  socketOutput.fencing = true;
  for (Hold &hold : holds) hold.id = 0;
  socketOutput.live = false;
  socketOutput.applied = false;
  portEXIT_CRITICAL(&holdLock);

  bool ready = false;
  const int64_t deadline = esp_timer_get_time() + 100000;
  do {
    vTaskDelay(1);
    portENTER_CRITICAL(&holdLock);
    ready = !outputFault && socketOutput.hardwareMask == 0;
    portEXIT_CRITICAL(&holdLock);
  } while (!ready && esp_timer_get_time() < deadline);

  return ready;
}

void finishSocketFence() {
  portENTER_CRITICAL(&holdLock);
  socketOutput.fencing = false;
  portEXIT_CRITICAL(&holdLock);
}

bool commandSocket(uint8_t mask, int64_t deadlineUs, uint64_t sequence) {
  portENTER_CRITICAL(&holdLock);
  const bool allowed = DifferentialDrive::safeOutputs(mask) && !outputFault && !updating &&
                       !socketOutput.fencing && deadlineUs > esp_timer_get_time();
  if (allowed) {
    for (Hold &hold : holds) hold.id = 0;
    socketOutput.live = true;
    socketOutput.mask = mask;
    socketOutput.sequence = sequence;
    socketOutput.deadlineUs = deadlineUs;
    socketOutput.applied = false;
  }
  portEXIT_CRITICAL(&holdLock);
  return allowed;
}

uint8_t commandedSocketMask() {
  portENTER_CRITICAL(&holdLock);
  const uint8_t mask = socketOutput.hardwareMask;
  portEXIT_CRITICAL(&holdLock);
  return mask;
}

bool appliedSocket(uint64_t sequence, uint8_t mask) {
  portENTER_CRITICAL(&holdLock);
  const bool applied = socketOutput.applied && socketOutput.appliedSequence == sequence &&
                       socketOutput.hardwareMask == mask && !outputFault;
  portEXIT_CRITICAL(&holdLock);
  return applied;
}

bool outputsReady() {
  portENTER_CRITICAL(&holdLock);
  const bool ready = !outputFault;
  portEXIT_CRITICAL(&holdLock);
  return ready;
}

void notePinTransition() {
  portENTER_CRITICAL(&holdLock);
  ++motionEpoch;  // Includes captive portal, expiry, remote takeover, and reversal.
  pinsChanging = true;
  portEXIT_CRITICAL(&holdLock);
}

// The output task owns PWM and enforces each hold timeout even if HTTP stalls.
void runOutputs(void *) {
  uint32_t applied[STEP_COUNT] = {};
  bool wasSocket[STEP_COUNT] = {};
  DifferentialDrive::ReversalGuard reversal;
  for (;;) {
    Hold requested[STEP_COUNT];
    portENTER_CRITICAL(&holdLock);
    const uint32_t now = millis();
    if (socketOutput.live && esp_timer_get_time() >= socketOutput.deadlineUs) {
      socketOutput.live = false;
      socketOutput.applied = false;
    }
    const bool remote = socketOutput.live;
    const uint8_t requestedMask = socketOutput.mask;
    const uint64_t sequence = socketOutput.sequence;
    for (uint8_t index = 0; index < STEP_COUNT; ++index) {
      if (expired(holds[index], now)) holds[index].id = 0;
      if (remote) {
        if (requestedMask & (1u << index)) requested[index].id = 1;
      } else {
        requested[index] = holds[index];
      }
    }
    portEXIT_CRITICAL(&holdLock);

    // Disable every obsolete channel before starting any new channel. This
    // also covers a portal-to-socket takeover on opposite inputs.
    bool ok = true;
    for (uint8_t index = 0; index < STEP_COUNT; ++index) {
      if (applied[index] && (requested[index].id != applied[index] || remote != wasSocket[index])) {
        notePinTransition();
        if (!stopStep(index)) { ok = false; break; }
        applied[index] = 0;
        reversal.stopped(index, esp_timer_get_time());
      }
    }
    for (uint8_t index = 0; ok && index < STEP_COUNT; ++index) {
      if (applied[index] || !requested[index].id || applied[index ^ 2] ||
          !reversal.canStart(index, esp_timer_get_time())) continue;
      applied[index] = requested[index].id;
      wasSocket[index] = remote;
      notePinTransition();
      ok = startStep(index, requested[index]);
    }
    if (!ok) {
      portENTER_CRITICAL(&holdLock);
      outputFault = true;
      socketOutput.live = false;
      socketOutput.applied = false;
      for (Hold &hold : holds) hold.id = 0;
      portEXIT_CRITICAL(&holdLock);
      for (uint8_t index = 0; index < STEP_COUNT; ++index) {
        if (applied[index]) stopStep(index);
        driveStepLow(STEP_PINS[index]);
        applied[index] = 0;
      }
    }
    uint8_t mask = 0;
    for (uint8_t index = 0; index < STEP_COUNT; ++index) {
      if (applied[index]) mask |= 1u << index;
    }
    portENTER_CRITICAL(&holdLock);
    socketOutput.hardwareMask = mask;
    pinsChanging = false;
    if (!outputFault && remote && socketOutput.live && socketOutput.sequence == sequence &&
        mask == requestedMask && esp_timer_get_time() < socketOutput.deadlineUs) {
      socketOutput.applied = true;
      socketOutput.appliedSequence = sequence;
    }
    portEXIT_CRITICAL(&holdLock);
    vTaskDelay(1);
  }
}

bool readNumber(const char *name, uint32_t minValue, uint32_t maxValue, uint32_t &result) {
  const String value = server.arg(name);
  if (value.length() == 0 || value.length() > 10) return false;
  uint64_t number = 0;
  for (size_t i = 0; i < value.length(); ++i) {
    const char digit = value[i];
    if (digit < '0' || digit > '9') return false;
    number = number * 10 + (digit - '0');
  }
  if (number < minValue || number > maxValue) return false;
  result = static_cast<uint32_t>(number);
  return true;
}

void handleControl() {
  if (portalIp == NO_IP || server.client().localIP() != portalIp) {
    server.send(403, "text/plain", "Connect to Rover-Step for motor control");
    return;
  }
  if (server.header("X-Rover-Control") != "1") {
    server.send(403, "text/plain", "Control header required");
    return;
  }
  const String action = server.arg("action");
  const bool start = action == "start";
  const bool renew = action == "renew";
  const bool stop = action == "stop";
  uint32_t id, index, frequency, duty;
  if ((!start && !renew && !stop) ||
      !readNumber("id", 1, UINT32_MAX, id) ||
      !readNumber("channel", 0, STEP_COUNT - 1, index) ||
      !readNumber("hz", MIN_HZ, MAX_HZ, frequency) ||
      !readNumber("duty", MIN_DUTY, MAX_DUTY, duty)) {
    server.send(400, "text/plain", "Invalid control values");
    return;
  }

  int status = 204;
  portENTER_CRITICAL(&holdLock);
  const uint32_t now = millis();
  Hold &hold = holds[index];
  if (expired(hold, now)) hold.id = 0;
  const bool matches = hold.id == id;
  if (stop) {
    if (matches) hold.id = 0;
  } else if (outputFault || updating) {
    status = 503;
  } else if (socketOutput.live || socketOutput.fencing) {
    status = 409;
  } else if (start && hold.id == 0 && (!holds[index ^ 2].id || expired(holds[index ^ 2], now))) {
    hold.id = id;
    hold.renewedAt = now;
    hold.frequency = frequency;
    hold.dutyPercent = duty;
  } else if (renew && matches) {
    hold.renewedAt = now;
  } else {
    status = 409;
  }
  portEXIT_CRITICAL(&holdLock);

  server.send(status, "text/plain", status == 204 ? "" : "Control unavailable");
}

void showPortal() {
  server.sendHeader("Cache-Control", "no-store");
  server.send_P(200, "text/html; charset=utf-8", PORTAL);
}

void redirectToPortal() {
  if (portalIp == NO_IP) {
    server.send(503, "text/plain", "Access point starting");
    return;
  }
  server.sendHeader("Location", String("http://") + portalIp.toString() + "/", true);
  server.send(302, "text/plain", "");
}

void loadNetwork() {
  Preferences prefs;
  if (prefs.begin("rover-step", true) &&
      prefs.getBytesLength("network") == sizeof(network)) {
    prefs.getBytes("network", &network, sizeof(network));
  }
  if (network.format != NETWORK_FORMAT ||
      network.ssid[sizeof(network.ssid) - 1] ||
      network.wifiPassword[sizeof(network.wifiPassword) - 1] ||
      network.otaPassword[sizeof(network.otaPassword) - 1]) {
    network = {};
  }
}

bool provisionNetwork(char *settings) {
  char *wifiPassword = strchr(settings, '\t');
  if (!wifiPassword) return false;
  *wifiPassword++ = '\0';
  char *otaPassword = strchr(wifiPassword, '\t');
  if (!otaPassword) return false;
  *otaPassword++ = '\0';

  const size_t ssidLength = strlen(settings);
  const size_t wifiLength = strlen(wifiPassword);
  const size_t otaLength = strlen(otaPassword);
  NetworkSettings candidate = {};
  if (ssidLength == 0 || ssidLength >= sizeof(candidate.ssid) ||
      wifiLength < 8 || wifiLength >= sizeof(candidate.wifiPassword) ||
      otaLength < 24 || otaLength >= sizeof(candidate.otaPassword) ||
      strchr(otaPassword, '\t')) {
    return false;
  }

  candidate.format = NETWORK_FORMAT;
  memcpy(candidate.ssid, settings, ssidLength);
  memcpy(candidate.wifiPassword, wifiPassword, wifiLength);
  memcpy(candidate.otaPassword, otaPassword, otaLength);
  Preferences prefs;
  return prefs.begin("rover-step", false) &&
         prefs.putBytes("network", &candidate, sizeof(candidate)) == sizeof(candidate);
}

const char *runningSlot() {
  const esp_partition_t *running = esp_ota_get_running_partition();
  return running ? running->label : "unknown";
}

// Retrieve the recovery AP credential only over USB with PORTAL.
void loadPortalPassword() {
  Preferences prefs;
  if (!prefs.begin("rover-step", false)) return;
  if (prefs.getBytesLength("apKey") == sizeof(portalPassword) &&
      prefs.getBytes("apKey", portalPassword, sizeof(portalPassword)) == sizeof(portalPassword) &&
      strnlen(portalPassword, sizeof(portalPassword)) == sizeof(portalPassword) - 1) return;
  uint32_t words[3];
  esp_fill_random(words, sizeof(words));
  snprintf(portalPassword, sizeof(portalPassword), "%08lx%08lx%08lx",
           (unsigned long)words[0], (unsigned long)words[1], (unsigned long)words[2]);
  if (prefs.putBytes("apKey", portalPassword, sizeof(portalPassword)) != sizeof(portalPassword))
    portalPassword[0] = 0;
}

void showRadioStatus() {
  wifi_config_t config = {};
  uint8_t primary = 0;
  wifi_second_chan_t secondary = WIFI_SECOND_CHAN_NONE;
  int8_t power = 0;
  uint8_t mac[6] = {};
  const esp_err_t setup = esp_wifi_get_config(WIFI_IF_AP, &config);
  const esp_err_t channel = esp_wifi_get_channel(&primary, &secondary);
  const esp_err_t transmit = esp_wifi_get_max_tx_power(&power);
  const esp_err_t address = esp_wifi_get_mac(WIFI_IF_AP, mac);
  Serial.printf("STEP_RADIO config=%d channel_status=%d power_status=%d mac_status=%d "
                "channel=%u tx_quarter_dbm=%d hidden=%u beacon_ms=%u "
                "bssid=%02x:%02x:%02x:%02x:%02x:%02x stations=%u\n",
                int(setup), int(channel), int(transmit), int(address), unsigned(primary),
                int(power), unsigned(config.ap.ssid_hidden), unsigned(config.ap.beacon_interval),
                unsigned(mac[0]), unsigned(mac[1]), unsigned(mac[2]),
                unsigned(mac[3]), unsigned(mac[4]), unsigned(mac[5]),
                unsigned(WiFi.softAPgetStationNum()));
}

void handleSerial() {
  for (size_t processed = 0; processed < sizeof(serialLine) && Serial.available(); ++processed) {
    const char byte = static_cast<char>(Serial.read());
    if (byte == '\r') continue;
    if (byte == '\n') {
      serialLine[serialLength] = '\0';
      if (!serialOverflow && strcmp(serialLine, "INFO") == 0) {
        Serial.printf("STEP_INFO %s %s %s %s\n", FIRMWARE_BUILD,
                      WiFi.localIP().toString().c_str(), otaHost, runningSlot());
      } else if (!serialOverflow && strcmp(serialLine, "NET") == 0) {
        Serial.printf("STEP_NET ap=%s ip=%s dns=%u mode=%u reset=%u\n",
                      WiFi.softAPSSID().c_str(), portalIp.toString().c_str(),
                      unsigned(dnsReady), unsigned(WiFi.getMode()), unsigned(esp_reset_reason()));
      } else if (!serialOverflow && strcmp(serialLine, "SOCKET") == 0) {
        char report[185];
        RoverSocket::status(report, sizeof(report));
        Serial.printf("STEP_SOCKET %s\n", report);
      } else if (!serialOverflow && strcmp(serialLine, "PORTAL") == 0) {
        Serial.printf("STEP_PORTAL %s %s\n", AP_NAME, portalPassword);
      } else if (!serialOverflow && strcmp(serialLine, "RADIO") == 0) {
        showRadioStatus();
      } else if (!serialOverflow && strncmp(serialLine, "PROVISION\t", 10) == 0) {
        if (provisionNetwork(serialLine + 10)) {
          RoverSocket::suspend();
          clearHolds();
          Serial.println("STEP_PROVISION_OK");
          Serial.flush();
          delay(100);
          ESP.restart();
        }
        Serial.println("STEP_PROVISION_FAILED");
      }
      memset(serialLine, 0, sizeof(serialLine));
      serialLength = 0;
      serialOverflow = false;
    } else if (serialLength + 1 < sizeof(serialLine)) {
      serialLine[serialLength++] = byte;
    } else {
      serialOverflow = true;
    }
  }
}

void startOta() {
  if (!network.otaPassword[0]) return;
  if (!esp_ota_get_next_update_partition(nullptr)) {
    Serial.println("STEP_OTA_NO_SLOT");
    return;
  }

  ArduinoOTA.setHostname(otaHost);
  ArduinoOTA.setPassword(network.otaPassword);
  ArduinoOTA.setTimeout(4000);
  ArduinoOTA.onStart([] {
    portENTER_CRITICAL(&holdLock);
    updating = true;
    portEXIT_CRITICAL(&holdLock);
    RoverSocket::suspend();
    clearHolds();
    // Give the independent output task time to apply the stop before writing flash.
    delay(20);
    if (ArduinoOTA.getCommand() != U_FLASH) Update.abort();
  });
  ArduinoOTA.onError([](ota_error_t error) {
    if (Update.isRunning()) Update.abort();
    portENTER_CRITICAL(&holdLock);
    updating = false;
    portEXIT_CRITICAL(&holdLock);
    RoverSocket::resume();
    Serial.printf("STEP_OTA_ERROR %u\n", static_cast<unsigned>(error));
  });
  ArduinoOTA.begin();
  otaReady = true;
}

void startAccessPoint() {
  lastApAttempt = millis();
  if (!portalPassword[0]) {
    WiFi.mode(WIFI_STA);
    return;
  }
  if (!WiFi.mode(network.ssid[0] ? WIFI_AP_STA : WIFI_AP)) {
    Serial.println("STEP_AP_MODE_FAILED");
    return;
  }

  // Limit peak RF current on the SuperMini before configuring the AP.
  if (!WiFi.setTxPower(WIFI_POWER_8_5dBm)) Serial.println("STEP_AP_POWER_LIMIT_FAILED");
  wifi_config_t config = {};
  static_assert(sizeof(AP_NAME) <= sizeof(config.ap.ssid), "AP name is too long");
  static_assert(sizeof(portalPassword) <= sizeof(config.ap.password), "AP password is too long");
  memcpy(config.ap.ssid, AP_NAME, sizeof(AP_NAME));
  memcpy(config.ap.password, portalPassword, sizeof(portalPassword));
  config.ap.ssid_len = sizeof(AP_NAME) - 1;
  config.ap.channel = AP_CHANNEL;
  config.ap.authmode = WIFI_AUTH_WPA2_PSK;
  config.ap.pairwise_cipher = WIFI_CIPHER_TYPE_CCMP;
  config.ap.max_connection = 4;
  config.ap.beacon_interval = 100;
  const esp_err_t configured = esp_wifi_set_config(WIFI_IF_AP, &config);
  if (configured != ESP_OK) {
    Serial.printf("STEP_AP_CONFIG_FAILED %d\n", int(configured));
    return;
  }
  portalIp = WiFi.softAPIP();
  if (portalIp == NO_IP) {
    Serial.println("STEP_AP_NO_ADDRESS");
    return;
  }
  dnsReady = dns.start(53, "*", portalIp);
  Serial.printf("STEP_AP %s %s dns=%u\n", AP_NAME,
                portalIp.toString().c_str(), unsigned(dnsReady));
}

void showVersion() {
  server.sendHeader("Cache-Control", "no-store");
  portENTER_CRITICAL(&holdLock);
  const bool outputsReady = !outputFault;
  portEXIT_CRITICAL(&holdLock);
  char response[232];
  snprintf(response, sizeof(response),
           "{\"build\":\"%s\",\"host\":\"%s\",\"slot\":\"%s\","
           "\"ota_port\":%u,\"outputs_ready\":%s,\"ap_ip\":\"%s\"}", FIRMWARE_BUILD, otaHost,
           runningSlot(), otaReady ? 3232 : 0, outputsReady ? "true" : "false",
           portalIp.toString().c_str());
  server.send(200, "application/json", response);
}

// LAN challenge/response. The host keeps only the domain-separated state
// key; neither the OTA password nor a reusable bearer is sent over HTTP.
void hexBytes(const uint8_t *bytes, size_t size, char *out) {
  static const char digits[] = "0123456789abcdef";
  for (size_t i = 0; i < size; ++i) {
    *out++ = digits[bytes[i] >> 4];
    *out++ = digits[bytes[i] & 15];
  }
  *out = 0;
}

bool stateHmac(const uint8_t *key, size_t size, const char *text, uint8_t digest[32]) {
  const auto *md = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
  return md && mbedtls_md_hmac(md, key, size, reinterpret_cast<const uint8_t *>(text),
                                strlen(text), digest) == 0;
}

bool verifyStateRequest(const String &challenge, uint8_t key[32]) {
  if (!network.otaPassword[0] || challenge.length() != 43 || challenge[10] != '.') return false;
  int64_t stamp = 0;
  for (unsigned i = 0; i < 10; ++i) {
    if (challenge[i] < '0' || challenge[i] > '9') return false;
    stamp = stamp * 10 + challenge[i] - '0';
  }
  for (unsigned i = 11; i < 43; ++i) {
    const char c = challenge[i];
    if (!(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f')) return false;
  }
  const int64_t now = time(nullptr);
  if (now < 1704067200 || stamp < now - 30 || stamp > now + 30) return false;
  String auth = server.header("Authorization");
  if (!auth.startsWith("RoverState ") || auth.length() != 75) return false;
  uint8_t digest[32];
  if (!stateHmac(reinterpret_cast<const uint8_t *>(network.otaPassword), strlen(network.otaPassword),
                 "rover-drive-state-key-v1", key) ||
      !stateHmac(key, 32, (String("read:") + challenge).c_str(), digest)) return false;
  char expected[65];
  hexBytes(digest, sizeof(digest), expected);
  unsigned difference = 0;
  for (unsigned i = 0; i < 64; ++i) difference |= auth[i + 11] ^ expected[i];
  return difference == 0;
}

void showDriveState() {
  server.sendHeader("Cache-Control", "no-store");
  uint8_t key[32];
  const String challenge = server.arg("challenge");
  if (!verifyStateRequest(challenge, key)) {
    server.send(403, "text/plain", "Drive state authorization required");
    return;
  }
  portENTER_CRITICAL(&holdLock);
  const bool ready = !outputFault && !updating && !pinsChanging;
  const uint64_t epoch = motionEpoch;
  const uint8_t mask = socketOutput.hardwareMask;
  portEXIT_CRITICAL(&holdLock);
  if (!ready) { server.send(503, "text/plain", "Output state changing or unavailable"); return; }
  char text[220], proof[65], reply[260];
  uint8_t digest[32];
  snprintf(text, sizeof(text), "drive-state-v1\n%s\n%s\n%s\n%llu\n%u",
           challenge.c_str(), RoverSocket::resourceId(), driveBootId,
           static_cast<unsigned long long>(epoch), unsigned(mask));
  if (!stateHmac(key, sizeof(key), text, digest)) {
    server.send(503, "text/plain", "Drive state unavailable");
    return;
  }
  hexBytes(digest, sizeof(digest), proof);
  snprintf(reply, sizeof(reply), "{\"resource\":\"%s\",\"boot_id\":\"%s\",\"motion_epoch\":%llu,"
           "\"physical_mask\":%u,\"proof\":\"%s\"}", RoverSocket::resourceId(), driveBootId,
           static_cast<unsigned long long>(epoch), unsigned(mask), proof);
  server.send(200, "application/json", reply);
}

void showSocketStatus() {
  char status[200];
  RoverSocket::status(status, sizeof(status));
  server.sendHeader("Cache-Control", "no-store");
  server.send(200, "text/plain", status);
}

void setup() {
  for (int pin : STEP_PINS) {
    if (!driveStepLow(pin)) outputFault = true;
  }
  Serial.begin(115200);
  if (outputFault || !setupPwmTimers() || xTaskCreate(runOutputs, "step-output", 3072, nullptr, 2, nullptr) != pdPASS) {
    outputFault = true;
    Serial.println("STEP output initialization failed.");
  }

  loadNetwork();
  loadPortalPassword();
  const uint64_t chipId = ESP.getEfuseMac();
  snprintf(otaHost, sizeof(otaHost), "rover-step-%06lx",
           static_cast<unsigned long>((chipId >> 24) & 0xffffff));
  WiFi.persistent(false);
  WiFi.setHostname(otaHost);
  startAccessPoint();
  if (network.ssid[0]) {
    WiFi.setAutoReconnect(true);
    WiFi.begin(network.ssid, network.wifiPassword);
    lastStationAttempt = millis();
  }
  startOta();
  if (network.ssid[0]) {
    RoverSocket::begin({fenceSocket, finishSocketFence, commandSocket, neutralSocket, appliedSocket,
                        commandedSocketMask, outputsReady}, chipId);
  }
  uint8_t nonce[16];
  esp_fill_random(nonce, sizeof(nonce));
  hexBytes(nonce, sizeof(nonce), driveBootId);
  const char *headers[] = {"X-Rover-Control", "Authorization"};
  server.collectHeaders(headers, 2);
  server.on("/", HTTP_GET, showPortal);
  server.on("/control", HTTP_POST, handleControl);
  server.on("/version", HTTP_GET, showVersion);
  server.on("/api/drive-state", HTTP_GET, showDriveState);
  server.on("/socket-status", HTTP_GET, showSocketStatus);
  server.onNotFound(redirectToPortal);
  server.begin();

}

void loop() {
  handleSerial();
  if (otaReady) ArduinoOTA.handle();
  const uint32_t now = millis();
  if (network.ssid[0] && WiFi.status() != WL_CONNECTED &&
      uint32_t(now - lastStationAttempt) >= 30000) {
    lastStationAttempt = now;
    WiFi.reconnect();
  }
  if (portalIp == NO_IP && uint32_t(now - lastApAttempt) >= AP_RETRY_MS) {
    startAccessPoint();
  }
  if (dnsReady) dns.processNextRequest();
  server.handleClient();
  delay(1);
}
