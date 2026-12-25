// fără login valid, serverul răspunde cu 401
async function call(url) {
    const res = await fetch(url);
    if (res.status === 401) location.href = "/login";
    return res;
}

document.querySelectorAll("a").forEach(function (button) {
    button.addEventListener("click", function (event) {
        event.preventDefault();
        call(button.getAttribute("href"));
    });
});

const pad = document.getElementById("pad");
const speed = 1.5;
const scrollStep = 20;
const swipeMin = 60;
let x = 0, y = 0;
let sumX = 0, sumY = 0, sumScroll = 0;
let totalX = 0, totalY = 0, axis = "";
let fingers = 0, distance = 0, startTime = 0;
let sending = false;

// adună mișcările și trimite o singură cerere odată
async function send() {
    if (sending) return;
    sending = true;
    try {
        while (Math.trunc(sumX) || Math.trunc(sumY) || Math.trunc(sumScroll)) {
            const dx = Math.trunc(sumX);
            const dy = Math.trunc(sumY);
            const scroll = Math.trunc(sumScroll);
            sumX -= dx;
            sumY -= dy;
            sumScroll -= scroll;
            if (dx || dy) await call(`/move?dx=${dx}&dy=${dy}`);
            if (scroll) await call(`/scroll?dx=0&dy=${scroll}`);
        }
    } catch (error) {
        console.error(error);
    } finally {
        sending = false;
    }
}

function savePosition(touch) {
    x = touch.clientX;
    y = touch.clientY;
}

pad.addEventListener("touchstart", e => {
    e.preventDefault();
    const touches = e.targetTouches;
    if (fingers === 0) {
        distance = 0;
        sumScroll = 0;
        totalX = 0;
        totalY = 0;
        axis = "";
        startTime = Date.now();
    }
    fingers = Math.max(fingers, touches.length);
    savePosition(touches[0]);
});

pad.addEventListener("touchmove", e => {
    e.preventDefault();
    const touches = e.targetTouches;
    const dx = touches[0].clientX - x;
    const dy = touches[0].clientY - y;
    savePosition(touches[0]);
    distance += Math.abs(dx) + Math.abs(dy);

    if (fingers === 1) {
        sumX += dx * speed;
        sumY += dy * speed;
    } else if (fingers === 2 && touches.length === 2) {
        totalX += dx;
        totalY += dy;
        // direcția se alege o singură dată, la începutul gestului
        if (!axis && Math.max(Math.abs(totalX), Math.abs(totalY)) > 10) {
            axis = Math.abs(totalX) > Math.abs(totalY) ? "x" : "y";
        }
        if (axis === "y") sumScroll += dy / scrollStep;
    }
    send();
});

pad.addEventListener("touchend", e => {
    e.preventDefault();
    if (e.targetTouches.length > 0) {
        savePosition(e.targetTouches[0]);
        return;
    }

    // 1 deget = stânga, 2 = dreapta, 3 = mijloc
    if (distance < 10 && Date.now() - startTime < 300) {
        clearText();
        if (fingers === 1) call("/click");
        if (fingers === 2) call("/right");
        if (fingers === 3) call("/middle");
    }
    if (axis === "x" && totalX > swipeMin) call("/back");
    if (axis === "x" && totalX < -swipeMin) call("/forward");
    fingers = 0;
});

pad.addEventListener("touchcancel", () => {
    fingers = 0;
});

const keyboard = document.getElementById("keyboard");
const text = document.getElementById("text");
let typed = [];
let queue = Promise.resolve();

// trimite tastele pe rând, ca să nu se amestece literele
function sendKey(url) {
    queue = queue.then(() => call(url)).catch(console.error);
}

function clearText() {
    text.value = "";
    typed = [];
}

text.addEventListener("input", () => {
    const now = Array.from(text.value);
    let same = 0;
    while (same < typed.length && same < now.length && typed[same] === now[same]) same++;

    // șterge ce s-a schimbat, apoi scrie partea nouă
    const removed = typed.length - same;
    if (removed > 0) sendKey(`/backspace?${removed}`);
    for (let i = same; i < now.length; i += 50) {
        sendKey(`/type?${encodeURIComponent(now.slice(i, i + 50).join(""))}`);
    }
    typed = now;
});

text.addEventListener("keydown", e => {
    if (e.key === "Backspace" && text.value === "") sendKey("/backspace?1");
});

keyboard.addEventListener("submit", e => {
    e.preventDefault();
    sendKey("/enter");
    clearText();
});

text.addEventListener("blur", clearText);
