const $ = id => document.getElementById(id);
const all = query => Array.from(document.querySelectorAll(query));
const sleep = ms => new Promise(done => setTimeout(done, ms));

const app = $("app");
const screens = all("section");
let screen = "main", offline = false;

function draw() {
    const name = offline ? "offline" : screen;
    screens.forEach(s => s.hidden = s.id !== name);
    if (app.dataset.screen !== name) {
        app.dataset.screen = name;
        placeStars();
    }
}

function show(name) {
    screen = name;
    if (name !== "main") text.blur();
    endTouch();
    stopPointer();
    draw();
}

function setText(element, value) {
    if (element.textContent !== value) element.textContent = value;
}

// commands use POST, so the browser does not repeat them when the network drops
// every request has a time limit; without a valid login the server answers 401
async function call(url, ms = 4000) {
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), ms);
    try {
        const res = await fetch(url, {
            method: url === "/state" ? "GET" : "POST",
            signal: stop.signal,
            cache: "no-store"
        });
        if (res.status === 401) location.replace("/login");
        if (!res.ok) throw new Error(`${url.split("?")[0]}: ${res.status}`);
        return res.status === 204 ? null : await res.json();
    } finally {
        clearTimeout(timer);
    }
}

// when the last command finished; a state requested before that is already old
let changed = 0;
// between /grab and /drop, SUPER is pressed on the laptop
let held = false;

// each command gets a number, to know which one came first
let count = 0;

// a queue of commands: sent one at a time, in order
function makeLine(onFail, before) {
    const jobs = [];
    const line = { busy: false, now: null, add, has };

    function add(url, more = {}) {
        const last = jobs[jobs.length - 1];
        if (last && last.url === url && "dx" in more) {
            last.dx += more.dx;
            last.dy += more.dy;
        } else if (last && last.volume && more.volume) {
            last.url = url;
        } else if (last && last.n === count && last.text && more.text && last.size + more.size <= 50) {
            // waiting letters are sent together
            last.text += more.text;
            last.size += more.size;
        } else {
            jobs.push({ url, n: ++count, ...more });
        }
        run();
    }

    // does it hold a command of this kind, given before command n?
    function has(kind, n) {
        return [line.now, ...jobs].some(job => job && job[kind] && job.n < n);
    }

    async function run() {
        if (line.busy) return;
        line.busy = true;
        while (jobs.length) {
            const job = jobs[0];
            if (before) await before(job);
            jobs.shift();
            const isMove = "dx" in job;
            if (isMove && !job.dx && !job.dy && !job.keep) continue;
            let url = job.url;
            if (isMove) url += `?dx=${job.dx}&dy=${job.dy}`;
            if (job.text) url += `?${encodeURIComponent(job.text)}`;
            line.now = job;
            try {
                await call(url, job.ms);
                if (job.url === "/drop") held = jobs.some(j => j.url === "/grab");
                if (!isMove) changed = Date.now();
            } catch (error) {
                console.error(error);
                onFail([job, ...jobs.splice(0)]);
                poll();
            }
            line.now = null;
        }
        line.busy = false;
    }

    return line;
}

// keys wait for /drop; if it never arrives, the server releases the window after 5 seconds
async function waitDrop(job) {
    for (let i = 0; grabbed || (held && i < 120); i++) await sleep(50);
    // an earlier click may change the window that gets the text
    while (mouse.has("press", job.n)) await sleep(10);
}

// a click does not overtake letters already typed
async function waitKeys(job) {
    while (job.press && keys.has("key", job.n)) await sleep(10);
}

const mouse = makeLine(() => endTouch(), waitKeys);
const keys = makeLine(typeFailed, waitDrop);
const other = makeLine(() => {});

// laptop state
let state = { window: "", windows: [], volume: 0, muted: false, playing: false, title: "", left: null, sleep: 0 };
let polling = false, fails = 0, timer = 0, shownAt = 0;
// after 20 seconds without a touch the page asks less often
const idleAfter = 20000;
let touchedAt = Date.now();

function idle() {
    return Date.now() - touchedAt > idleAfter;
}

function wake() {
    const slept = idle();
    touchedAt = Date.now();
    if (slept) poll();
}

["touchstart", "pointerdown", "input"].forEach(type => document.addEventListener(type, wake, { capture: true, passive: true }));
let endAt = null, secondsLeft = 0;

async function poll() {
    if (polling || document.hidden) return;
    polling = true;
    clearTimeout(timer);
    const start = Date.now();
    let wait = idle() ? 6000 : 2000;
    try {
        const now = await call("/state", 2500);
        fails = 0;
        setOffline(false);
        if (held && !grabbed && !mouse.busy) mouse.add("/drop");
        if (start >= changed && !other.busy && !keys.busy) {
            if (volDrag) {
                now.volume = state.volume;
                now.muted = state.muted;
            }
            state = now;
            drawState();
        }
    } catch (error) {
        console.error(error);
        // the first error may just be the wifi waking up, try once more
        if (document.hidden || start < shownAt) {
            wait = 0;
        } else {
            fails++;
            if (fails === 1) wait = 0;
            else setOffline(true);
        }
    } finally {
        polling = false;
        clearTimeout(timer);
        if (!document.hidden) timer = setTimeout(poll, wait);
    }
}

// ask for the state as soon as the command took effect
function pollSoon() {
    clearTimeout(timer);
    timer = setTimeout(poll, 400);
}

function setOffline(value) {
    if (offline === value) return;
    offline = value;
    if (value) {
        endTouch();
        stopPointer();
        text.blur();
    }
    draw();
}

let activeId = null;

function drawState() {
    const active = state.windows.find(w => w.active);
    const id = active ? active.id : "";
    if (id !== activeId) {
        activeId = id;
        fresh();
    }
    setText($("window"), state.window || "Windows");
    app.classList.toggle("playing", state.playing);
    all(".toggle").forEach(b => b.setAttribute("aria-label", state.playing ? "Pause" : "Play"));
    setText($("title"), state.title || "Nothing playing");
    setText($("sleep-text"), state.sleep ? `Sleeps in ${state.sleep} min` : "Sleep timer off");

    // correct the end time only if it differs, so the seconds do not jump
    if (state.left === null || !state.title) {
        endAt = null;
    } else {
        const end = Date.now() + state.left * 1000;
        if (endAt === null || !state.playing || Math.abs(end - endAt) > 1500) endAt = end;
    }
    drawVolume();
    drawWindows();
    tick();
}

let listed = "";

function drawWindows() {
    const now = JSON.stringify(state.windows);
    if (now === listed) return;
    listed = now;
    $("windows").replaceChildren(...state.windows.map(w => {
        const button = document.createElement("button");
        const name = document.createElement("span");
        name.textContent = w.name;
        button.append(name);
        button.setAttribute("aria-current", w.active);
        button.addEventListener("click", () => {
            state.windows.forEach(one => one.active = one.id === w.id);
            state.window = w.name;
            keys.add(`/window?${w.id}`, { key: true });
            drawState();
            show("main");
            pollSoon();
        });
        return button;
    }));
}

function time(sec) {
    const h = Math.floor(sec / 3600), m = Math.floor(sec / 60) % 60;
    const s = String(sec % 60).padStart(2, "0");
    return h ? `${h}:${String(m).padStart(2, "0")}:${s}` : `${m}:${s}`;
}

// simple buttons
all("[data-show]").forEach(b => b.addEventListener("click", () => {
    show(b.dataset.show);
    // a stopped timer starts from zero next time
    if (b.dataset.show === "slides" && !runFrom) saved = 0;
    tick();
}));

all("[data-send]").forEach(b => b.addEventListener("click", () => {
    other.add(b.dataset.send);
    pollSoon();
}));

all(".toggle").forEach(b => b.addEventListener("click", () => {
    if (state.title) {
        if (state.left !== null) state.left = secondsLeft;
        state.playing = !state.playing;
    }
    other.add("/play-pause");
    drawState();
    pollSoon();
}));

$("mute").addEventListener("click", () => {
    state.muted = !state.muted;
    other.add("/mute");
    drawState();
    pollSoon();
});

$("lock").addEventListener("click", () => {
    other.add("/lock");
    note("Locking laptop");
});

let noteTimer = 0;

function note(message) {
    setText($("note"), message);
    clearTimeout(noteTimer);
    noteTimer = setTimeout(() => setText($("note"), ""), 2500);
}

$("sleep").addEventListener("click", () => {
    const steps = [0, 15, 30, 60, 0];
    state.sleep = steps[steps.findIndex(n => n >= state.sleep) + 1];
    other.add(`/sleep?${state.sleep}`);
    drawState();
    pollSoon();
});

$("retry").addEventListener("click", () => {
    setText($("retry"), "Looking for laptop");
    setTimeout(() => setText($("retry"), "Try again"), 1600);
    poll();
});

// volume
let volDrag = false, volTimer = 0;

function drawVolume() {
    all(".fill").forEach(f => f.style.transform = `translateY(${100 - state.volume}%)`);
    app.classList.toggle("muted", state.muted);
    $("mute").setAttribute("aria-label", state.muted ? "Unmute" : "Mute");
    all(".vol input").forEach(i => i.value = state.volume);
    setText($("number"), String(state.volume));
}

function setVolume(value) {
    value = Math.max(0, Math.min(100, Math.round(value)));
    if (value === state.volume) return;
    state.volume = value;
    state.muted = false;
    other.add(`/volume?${value}`, { volume: true });
    drawVolume();
    $("number").hidden = false;
    clearTimeout(volTimer);
    volTimer = setTimeout(() => $("number").hidden = true, 900);
}

all(".vol").forEach(vol => {
    let startY = 0, startVolume = 0;
    vol.addEventListener("pointerdown", e => {
        if (volDrag) return;
        volDrag = true;
        startY = e.clientY;
        startVolume = state.volume;
        vol.setPointerCapture(e.pointerId);
    });
    vol.addEventListener("pointermove", e => {
        if (volDrag) setVolume(startVolume + (startY - e.clientY) / vol.clientHeight * 100);
    });
    ["pointerup", "pointercancel"].forEach(name => vol.addEventListener(name, () => volDrag = false));
    vol.querySelector("input").addEventListener("input", e => setVolume(+e.target.value));
});

// touchpad
const pad = $("pad");
const speed = 1.5;
const scrollStep = 20;
const swipeMin = 60;
const holdTime = 350;
let x = 0, y = 0;
let sumX = 0, sumY = 0, sumScroll = 0;
let totalX = 0, totalY = 0, axis = "";
let fingers = 0, distance = 0, startTime = 0;
let holdTimer = 0, keepTimer = 0, ready = false, grabbed = false;

// send only whole pixels, the rest is kept for the next move
function move(dx, dy) {
    sumX += dx * speed;
    sumY += dy * speed;
    const px = Math.trunc(sumX), py = Math.trunc(sumY);
    sumX -= px;
    sumY -= py;
    if (px || py) mouse.add("/move", { dx: px, dy: py });
}

function scroll(dy) {
    sumScroll += dy / scrollStep;
    const steps = Math.trunc(sumScroll);
    sumScroll -= steps;
    if (steps) mouse.add("/scroll", { dx: 0, dy: steps });
}

// anything except moving: never with SUPER pressed
function press(url) {
    if (grabbed) return;
    if (held) mouse.add("/drop");
    mouse.add(url, { press: true });
    fresh();
    pollSoon();
}

function grab() {
    grabbed = true;
    held = true;
    mouse.add("/grab");
    app.classList.add("drag");
    // the server releases the window after 5 seconds without moving
    keepTimer = setInterval(() => mouse.add("/move", { dx: 0, dy: 0, keep: true }), 2000);
}

function savePosition(touch) {
    x = touch.clientX;
    y = touch.clientY;
}

function click(url, ...buttons) {
    if (grabbed) return;
    press(url);
    buttons.forEach(b => b.classList.add("hit"));
    setTimeout(() => buttons.forEach(b => b.classList.remove("hit")), 140);
}

const left = $("left"), right = $("right");
left.addEventListener("click", () => click("/click", left));
right.addEventListener("click", () => click("/right", right));

// end the current gesture; a grabbed window is always released
function endTouch() {
    clearTimeout(holdTimer);
    clearInterval(keepTimer);
    if (grabbed) mouse.add("/drop");
    grabbed = false;
    ready = false;
    fingers = 0;
    axis = "";
    app.classList.remove("hold", "drag");
    trail.end();
}

pad.addEventListener("touchstart", e => {
    e.preventDefault();
    const touches = e.targetTouches;
    trail.move(touches);
    if (fingers === 0) {
        distance = 0;
        sumScroll = 0;
        startTime = Date.now();
        clearTimeout(holdTimer);
        holdTimer = setTimeout(() => {
            // text still being typed must not meet a pressed SUPER
            if (distance >= 10 || keys.busy) return;
            ready = true;
            distance = 0;
            const box = pad.getBoundingClientRect();
            $("ring").style.left = `${x - box.left}px`;
            $("ring").style.top = `${y - box.top}px`;
            app.classList.add("hold");
        }, holdTime);
    }
    // while holding the window, other fingers do not change the gesture
    if (!grabbed && touches.length > fingers) {
        fingers = touches.length;
        totalX = 0;
        totalY = 0;
        axis = "";
        if (fingers > 1) {
            clearTimeout(holdTimer);
            ready = false;
            app.classList.remove("hold");
        }
    }
    savePosition(touches[0]);
});

pad.addEventListener("touchmove", e => {
    e.preventDefault();
    if (fingers === 0) return;
    const touches = e.targetTouches;
    const dx = touches[0].clientX - x;
    const dy = touches[0].clientY - y;
    savePosition(touches[0]);
    distance += Math.abs(dx) + Math.abs(dy);
    trail.move(touches);

    if (ready && !grabbed && distance > 6) grab();

    if (fingers === 1) {
        if (!ready || grabbed) move(dx, dy);
    } else if (touches.length === fingers) {
        totalX += dx;
        totalY += dy;
        // the direction is chosen once, at the start of the gesture
        if (!axis && Math.max(Math.abs(totalX), Math.abs(totalY)) > 10) {
            axis = Math.abs(totalX) > Math.abs(totalY) ? "x" : "y";
        }
        if (fingers === 2 && axis === "y") scroll(dy);
    }
});

pad.addEventListener("touchend", e => {
    e.preventDefault();
    if (e.targetTouches.length > 0) {
        trail.move(e.targetTouches);
        savePosition(e.targetTouches[0]);
        return;
    }

    // 1 finger = left, 2 = right, 3 = middle
    if (distance < 10 && Date.now() - startTime < 300) {
        if (fingers === 1) click("/click", left);
        if (fingers === 2) click("/right", right);
        if (fingers === 3) click("/middle", left, right);
    }
    if (axis === "x" && Math.abs(totalX) > swipeMin) {
        if (fingers === 2) press(totalX > 0 ? "/back" : "/forward");
        if (fingers === 3) press(totalX > 0 ? "/workspace?prev" : "/workspace?next");
    }
    endTouch();
});

pad.addEventListener("touchcancel", endTouch);
pad.addEventListener("gesturestart", e => e.preventDefault());

// typing: each letter goes to the laptop right away
const text = $("text");
const keyboard = $("keyboard");
// an invisible character in the field, so delete works even when nothing is typed
const mark = "\u200B";
let old = [], frozen = 0, composing = false, closedAt = 0;

function setField(chars) {
    text.value = mark + chars.join("");
    if (document.activeElement === text) text.setSelectionRange(text.value.length, text.value.length);
}

// forget the typed text; during a composition the field is only frozen, not changed
function fresh() {
    hideLetters();
    if (composing) {
        frozen = old.length;
        return;
    }
    frozen = 0;
    from = 0;
    old = [];
    setField(old);
}

// send the difference between the old and the new field text
function readField() {
    const hasMark = text.value.startsWith(mark);
    const now = Array.from(text.value.replaceAll(mark, ""));
    let same = 0;
    while (same < old.length && same < now.length && old[same] === now[same]) same++;
    same = Math.max(same, frozen);
    let gone = Math.max(0, old.length - same);
    if (!old.length && !now.length && !hasMark) gone = 1;
    old = now;
    frozen = Math.min(frozen, now.length);

    for (; gone > 0; gone -= 200) keys.add(`/backspace?${Math.min(gone, 200)}`, { key: true });
    const lines = now.slice(same).join("").split("\n");
    lines.forEach((part, i) => {
        if (i) keys.add("/enter", { key: true });
        sendText(Array.from(part));
    });

    if (lines.length > 1) return fresh();
    if (!hasMark && !composing) setField(now);
    drawLetters();
}

function sendText(chars) {
    for (let i = 0; i < chars.length; i += 50) {
        const part = chars.slice(i, i + 50);
        keys.add("/type", { key: true, text: part.join(""), size: part.length, ms: 10000 });
    }
}

// not sent again, otherwise the text could appear twice
function typeFailed(jobs) {
    if (jobs.some(job => job.text || job.url !== "/window")) note("Some typing may be missing");
    fresh();
}

text.addEventListener("input", readField);
text.addEventListener("compositionstart", () => composing = true);
text.addEventListener("compositionend", () => {
    composing = false;
    readField();
    if (frozen) fresh();
});

text.addEventListener("keydown", e => {
    // 229 = the key belongs to a composition
    if (e.isComposing || composing || e.keyCode === 229) return;
    if (e.key === "Enter") {
        e.preventDefault();
        keys.add("/enter", { key: true });
        fresh();
    }
    if (e.key === "Backspace" && text.selectionEnd === 0) setField(old);
});

keyboard.addEventListener("click", () => {
    if (document.activeElement === text) return text.blur();
    // this same touch has just closed the keyboard
    if (Date.now() - closedAt < 400) return;
    fresh();
    text.focus({ preventScroll: true });
});

// buttons do not close the phone keyboard
document.querySelector(".low").addEventListener("mousedown", e => e.preventDefault());

function setTyping(on) {
    app.classList.toggle("typing", on);
    keyboard.setAttribute("aria-label", on ? "Close keyboard" : "Open keyboard");
    fit();
}

text.addEventListener("focus", () => setTyping(true));
text.addEventListener("blur", () => {
    closedAt = Date.now();
    composing = false;
    fresh();
    setTyping(false);
});

// the big letters above the keyboard
const line = $("line");
const parts = window.Intl && Intl.Segmenter ? new Intl.Segmenter() : null;
let drawn = [], from = 0, letterTimer = 0;

// an emoji can have several characters, but it is one letter
function split(value) {
    return parts ? Array.from(parts.segment(value), p => p.segment) : Array.from(value);
}

function addLetter(char, pop) {
    const span = document.createElement("span");
    span.textContent = char;
    if (pop) span.className = "new";
    line.append(span);
    drawn.push({ char, span });
}

function dropLetter(span) {
    span.style.left = `${span.offsetLeft}px`;
    span.className = "gone";
    setTimeout(() => span.remove(), 150);
}

function drawLetters() {
    clearTimeout(letterTimer);
    if (line.classList.contains("old")) clearLetters();
    from = Math.min(from, old.length);

    let chars = split(old.slice(from).join(""));
    const jump = chars.length > 90;
    if (jump) {
        // only the last letters stay
        from = old.length - 50;
        chars = split(old.slice(from).join(""));
        clearLetters();
    }
    let same = 0;
    while (same < drawn.length && same < chars.length && drawn[same].char === chars[same]) same++;
    drawn.splice(same).reverse().forEach(d => dropLetter(d.span));
    chars.slice(same).forEach(char => addLetter(char, !jump));

    // a full line moves to the left
    const last = drawn.length ? drawn[drawn.length - 1].span : null;
    const extra = last ? last.offsetLeft + last.offsetWidth - $("letters").clientWidth + 56 : 0;
    line.classList.toggle("jump", jump);
    line.style.transform = extra > 0 ? `translateX(${-extra}px)` : "";
    $("letters").classList.toggle("full", extra > 0);
    letterTimer = setTimeout(hideLetters, 2500);
}

// old letters fade out and the next ones start a new line
function hideLetters() {
    clearTimeout(letterTimer);
    from = old.length;
    line.classList.add("old");
    letterTimer = setTimeout(clearLetters, 400);
}

function clearLetters() {
    drawn = [];
    line.replaceChildren();
    line.classList.remove("old");
    line.style.transform = "";
    $("letters").classList.remove("full");
}

// the screen shrinks to fit above the keyboard
const view = window.visualViewport;

function fit() {
    if (!view) return;
    const open = document.activeElement === text && view.height < document.documentElement.clientHeight - 100;
    app.classList.toggle("short", open);
    app.style.height = open ? `${view.height}px` : "";
    app.style.top = open ? `${view.offsetTop}px` : "";
}

if (view) {
    view.addEventListener("resize", fit);
    view.addEventListener("scroll", fit);
}

// slides: timer
const total = 600;
let saved = 0, runFrom = 0;

$("clock").addEventListener("click", () => {
    if (runFrom) {
        saved += Date.now() - runFrom;
        runFrom = 0;
    } else {
        runFrom = Date.now();
    }
    tick();
});

function tick() {
    const sec = Math.floor((saved + (runFrom ? Date.now() - runFrom : 0)) / 1000);
    const clock = $("clock");
    setText(clock, time(sec));
    clock.classList.toggle("run", runFrom > 0);
    clock.classList.toggle("long", sec >= 3600);
    clock.setAttribute("aria-label", `${runFrom ? "Stop" : "Start"} stopwatch, ${time(sec)}`);
    let rest = saved ? "Tap to continue" : "Tap to start";
    if (runFrom) rest = sec <= total ? `${time(total - sec)} left` : `${time(sec - total)} over`;
    setText($("rest"), rest);

    if (endAt !== null) {
        secondsLeft = state.playing ? Math.max(0, Math.round((endAt - Date.now()) / 1000)) : state.left;
    }
    setText($("time"), endAt === null ? "" : `${time(secondsLeft)} left`);
}

// slides: short press = next slide, long press = move the cursor
const after = $("after");
let pointer = null, pointerOn = false, pointerTimer = 0, pointerEnd = 0;

function stopPointer() {
    clearTimeout(pointerTimer);
    pointer = null;
    pointerOn = false;
    setText($("hint"), "Hold for pointer");
}

after.addEventListener("pointerdown", e => {
    if (pointer !== null) return;
    pointer = e.pointerId;
    after.setPointerCapture(pointer);
    savePosition(e);
    pointerTimer = setTimeout(() => {
        pointerOn = true;
        setText($("hint"), "Pointer on");
    }, holdTime);
});

after.addEventListener("pointermove", e => {
    if (e.pointerId !== pointer) return;
    if (pointerOn) move(e.clientX - x, e.clientY - y);
    savePosition(e);
});

after.addEventListener("pointerup", e => {
    if (e.pointerId !== pointer) return;
    const box = after.getBoundingClientRect();
    const inside = e.clientX >= box.left && e.clientX <= box.right && e.clientY >= box.top && e.clientY <= box.bottom;
    if (!pointerOn && inside) press("/slide-next");
    pointerEnd = Date.now();
    stopPointer();
});

after.addEventListener("pointercancel", e => {
    if (e.pointerId === pointer) stopPointer();
});

// click without a finger: keyboard or VoiceOver
after.addEventListener("click", () => {
    if (Date.now() - pointerEnd > 500) press("/slide-next");
});

$("before").addEventListener("click", () => press("/slide-prev"));

// when the page is hidden, release the window and stop the requests
function leave() {
    clearTimeout(timer);
    stopPointer();
    if (held) fetch("/drop", { keepalive: true }).catch(() => {});
    endTouch();
    volDrag = false;
    text.blur();
}

document.addEventListener("visibilitychange", () => {
    if (document.hidden) return leave();
    shownAt = Date.now();
    touchedAt = shownAt;
    poll();
});
window.addEventListener("pagehide", leave);

// Safari shows :active only if the page listens for touches
document.addEventListener("touchstart", () => {}, { passive: true });

fresh();
draw();
tick();
setInterval(tick, 500);
poll();
