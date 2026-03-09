/*
 * MindCraft — Pomodoro Timer
 * Pure vanilla JS, no frameworks.
 *
 * Phase sequence:
 *   Work (25 min) → Short Break (5 min) → Work → … →
 *   every 4th work session → Long Break (15 min)
 *
 * All UI strings are read from `timerStrings` which is injected
 * by the timer.html template (supports EN / KK switching).
 */

// ─── Durations (seconds) ────────────────────────────────────────────────────
var WORK_SECS        = 25 * 60;
var SHORT_BREAK_SECS =  5 * 60;
var LONG_BREAK_SECS  = 15 * 60;
var SESSIONS_BEFORE_LONG = 4;

// ─── State ──────────────────────────────────────────────────────────────────
var timer = {
    mode:          'work',   // 'work' | 'short' | 'long'
    totalSecs:     WORK_SECS,
    remainingSecs: WORK_SECS,
    running:       false,
    interval:      null,
    startedAt:     null,     // Date when current work phase began

    workDone:   0,           // work sessions finished this page load
    sessionIdx: 0,           // index into scheduledSessions[] for the next session
};

// Injected by the template before this file is loaded:
// var scheduledSessions = [{pk, completed}, ...]
// var completeUrl       = '/timer/complete/'
// var csrfToken         = '...'
// var selectedTaskPk    = null
// var timerStrings      = { phaseWork, phaseShort, phaseLong, ... }

// ─── DOM helpers ────────────────────────────────────────────────────────────
function el(id) { return document.getElementById(id); }

function pad(n) { return n < 10 ? '0' + n : String(n); }

function fmtHM(dt) { return pad(dt.getHours()) + ':' + pad(dt.getMinutes()); }

function fmtSecs(secs) {
    var m = Math.floor(secs / 60);
    var s = secs % 60;
    return pad(m) + ':' + pad(s);
}

// ─── Display updates ────────────────────────────────────────────────────────
function renderDisplay() {
    el('timerDisplay').textContent = fmtSecs(timer.remainingSecs);
}

function renderPhase() {
    var labels = {
        work:  timerStrings.phaseWork,
        short: timerStrings.phaseShort,
        long:  timerStrings.phaseLong,
    };
    el('phaseLabel').textContent = labels[timer.mode];
    el('timerDisplay').className = 'timer-display timer-color-' + timer.mode;
}

function renderProgress() {
    var total = scheduledSessions.length;
    if (total > 0) {
        var current = Math.min(timer.sessionIdx + 1, total);
        el('sessionProgress').textContent = timerStrings.sessionLbl + ' ' + current + ' / ' + total;
    } else {
        el('sessionProgress').textContent = timerStrings.sessionLbl + ' ' + (timer.workDone + 1);
    }
}

function renderStartBtn(label) {
    el('startBtn').innerHTML = '<i class="bi bi-play-fill"></i> ' + label;
}

function showBreakNotice(type) {
    var msg = type === 'long' ? timerStrings.breakLongMsg : timerStrings.breakShortMsg;
    var notice = el('breakNotice');
    notice.textContent = msg;
    notice.style.display = '';
}

function hideBreakNotice() {
    el('breakNotice').style.display = 'none';
}

// ─── Timer controls (called by HTML onclick) ────────────────────────────────
function startTimer() {
    if (timer.running) return;
    if (timer.mode === 'work' && !timer.startedAt) {
        timer.startedAt = new Date();
    }
    timer.running = true;
    renderStartBtn(timer.mode === 'work' ? timerStrings.btnRunning : timerStrings.btnOnBreak);
    timer.interval = setInterval(tick, 1000);
}

function pauseTimer() {
    if (!timer.running) return;
    clearInterval(timer.interval);
    timer.interval = null;
    timer.running  = false;
    renderStartBtn(timerStrings.btnResume);
}

function resetTimer() {
    clearInterval(timer.interval);
    timer.interval      = null;
    timer.running       = false;
    timer.startedAt     = null;
    timer.remainingSecs = timer.totalSecs;
    renderDisplay();
    renderStartBtn(timerStrings.btnStart);
    hideBreakNotice();
}

function completeEarly() {
    if (timer.mode !== 'work') return;
    clearInterval(timer.interval);
    timer.interval = null;
    timer.running  = false;
    onWorkDone();
}

// ─── Tick ────────────────────────────────────────────────────────────────────
function tick() {
    if (timer.remainingSecs > 0) {
        timer.remainingSecs--;
        renderDisplay();
    } else {
        clearInterval(timer.interval);
        timer.interval = null;
        timer.running  = false;

        if (timer.mode === 'work') {
            onWorkDone();
        } else {
            onBreakDone();
        }
    }
}

// ─── Phase transitions ───────────────────────────────────────────────────────
function onWorkDone() {
    var endedAt   = new Date();
    var startedAt = timer.startedAt || new Date(endedAt - WORK_SECS * 1000);

    // Find the pk of the session we just finished
    var sessionPk = null;
    while (timer.sessionIdx < scheduledSessions.length) {
        if (!scheduledSessions[timer.sessionIdx].completed) {
            sessionPk = scheduledSessions[timer.sessionIdx].pk;
            break;
        }
        timer.sessionIdx++;
    }

    sendComplete(sessionPk, fmtHM(startedAt), fmtHM(endedAt));

    timer.workDone++;
    timer.sessionIdx++;
    timer.startedAt = null;

    var breakType = (timer.workDone % SESSIONS_BEFORE_LONG === 0) ? 'long' : 'short';
    addToLog(sessionPk, startedAt, endedAt);
    enterBreak(breakType);
    renderProgress();
}

function onBreakDone() {
    enterWork();
}

function enterWork() {
    timer.mode          = 'work';
    timer.totalSecs     = WORK_SECS;
    timer.remainingSecs = WORK_SECS;
    hideBreakNotice();
    if (typeof ttt_hide === 'function') ttt_hide();
    renderPhase();
    renderDisplay();
    renderStartBtn(timerStrings.btnStart);
}

function enterBreak(type) {
    timer.mode          = type;
    timer.totalSecs     = (type === 'long') ? LONG_BREAK_SECS : SHORT_BREAK_SECS;
    timer.remainingSecs = timer.totalSecs;
    renderPhase();
    renderDisplay();
    renderStartBtn(timerStrings.btnStartBreak);
    showBreakNotice(type);
    if (typeof ttt_show === 'function') ttt_show();
    // Auto-start the break
    startTimer();
}

// ─── Backend call ────────────────────────────────────────────────────────────
function sendComplete(sessionPk, startTime, endTime) {
    fetch(completeUrl, {
        method:  'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken':  csrfToken,
        },
        body: JSON.stringify({
            session_pk:    sessionPk,
            task_pk:       selectedTaskPk,
            start_time:    startTime,
            end_time:      endTime,
            session_index: timer.workDone,
        }),
    })
    .then(function(res) { return res.json(); })
    .then(function(data) {
        if (data.ok) {
            el('xpDisplay').textContent      = data.xp;
            el('levelDisplay').textContent   = data.level;
            el('minutesDisplay').textContent = data.total_minutes;
        }
    })
    .catch(function(err) {
        console.error('Session save failed:', err);
    });
}

// ─── Session log (in-page update) ────────────────────────────────────────────
function addToLog(pk, startDt, endDt) {
    var log = el('sessionLog');

    var placeholder = log.querySelector('[data-placeholder]');
    if (placeholder) placeholder.remove();

    var mins = Math.round((endDt - startDt) / 60000);
    var li   = document.createElement('li');
    li.className = 'list-group-item';
    li.style.fontSize = '0.9rem';
    li.innerHTML =
        '<i class="bi bi-check-circle text-success"></i> ' +
        timerStrings.workSession + ' ' + timer.workDone +
        ' <span class="text-muted">(' + mins + ' ' + timerStrings.min + ', ' +
        timerStrings.completedAt + ' ' + fmtHM(endDt) + ')</span>';

    log.insertBefore(li, log.firstChild);
    el('doneCount').textContent = timer.workDone;
}

// ─── Init ────────────────────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', function () {
    // Skip already-completed sessions at start
    while (
        timer.sessionIdx < scheduledSessions.length &&
        scheduledSessions[timer.sessionIdx].completed
    ) {
        timer.sessionIdx++;
        timer.workDone++;
    }

    renderDisplay();
    renderPhase();
    renderProgress();
    hideBreakNotice();
});
