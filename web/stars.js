// background stars: each one appears, drifts and fades, then returns somewhere else
// text and controls that stars stay away from
const busy = "h1, #places, #message, #keypad, #help, .side, .low, #bed .top, #bed .toggle .tile, #bed .vol, footer";
const gap = 18;         // px kept free around them, more than the drift
const apart = 34;       // px between two stars
const smallest = 6, biggest = 24;
const starShape = document.querySelector("#star path");

function random(min, max) {
    return min + Math.random() * (max - min);
}

// a free spot in the sky, or null if there is none
function findSpot(star, size, box, blocked) {
    const others = [...star.parentNode.children].filter(s => s !== star && s.dataset.size > 0);

    for (let i = 0; i < 40; i++) {
        const x = random(gap, box.width - size - gap);
        const y = random(gap, box.height - size - gap);
        const left = box.left + x, top = box.top + y;
        const free = blocked.every(r =>
            left + size + gap < r.left || left - gap > r.right || top + size + gap < r.top || top - gap > r.bottom);
        const alone = others.every(s => Math.hypot(s.dataset.x - x, s.dataset.y - y) > apart);
        if (x > 0 && y > 0 && free && alone) return { x, y };
    }
    return null;
}

// moves these stars of one sky; the page is measured once for all of them
function moveStars(sky, stars) {
    const box = sky.getBoundingClientRect();
    if (!box.width) return;
    const blocked = [...document.querySelectorAll(busy)].map(e => e.getBoundingClientRect()).filter(r => r.width && r.height);

    for (const star of stars) {
        // squared, so most stars are small and a few are big
        let size = smallest + (biggest - smallest) * Math.random() ** 2;
        const spot = findSpot(star, size, box, blocked);
        if (!spot) size = 0;
        const { x, y } = spot || { x: 0, y: 0 };
        Object.assign(star.dataset, { x, y, size });
        star.style.left = `${x}px`;
        star.style.top = `${y}px`;
        star.style.width = star.style.height = `${size}px`;
        star.style.setProperty("--dx", `${random(-14, 14)}px`);
        star.style.setProperty("--dy", `${random(-14, 14)}px`);
    }
}

function makeStar(sky) {
    const star = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const time = random(4, 9);
    star.setAttribute("class", "star");
    star.setAttribute("viewBox", "0 0 24 24");
    star.append(starShape.cloneNode());
    star.style.animationDuration = `${time}s`;
    // each one starts at another moment
    star.style.animationDelay = `${-random(0, time)}s`;
    // invisible at this moment, so the jump does not show
    star.addEventListener("animationiteration", () => moveStars(sky, [star]));
    sky.append(star);
}

// a div instead of the big svg: each star is a separate small svg,
// so the browser can move it without painting the whole sky again
const skies = [...document.querySelectorAll(".stars")].map(svg => {
    const sky = document.createElement("div");
    if (svg.id) sky.id = svg.id;
    sky.className = svg.getAttribute("class");
    sky.setAttribute("aria-hidden", "true");
    for (let i = 0; i < svg.dataset.count; i++) makeStar(sky);
    svg.replaceWith(sky);

    // all the stars start in the same frame when the sky is shown again
    let waiting = false;
    sky.addEventListener("animationstart", () => {
        if (waiting) return;
        waiting = true;
        requestAnimationFrame(() => {
            waiting = false;
            moveStars(sky, sky.children);
        });
    });
    return sky;
});

function holdStars(on) {
    skies.forEach(sky => sky.classList.toggle("still", on));
}

// used when the screen changes
function placeStars() {
    holdStars(false);
    skies.forEach(sky => moveStars(sky, sky.children));
}

// still while a finger is down, so the finger trail stays smooth
["touchstart", "touchend", "touchcancel"].forEach(type =>
    document.addEventListener(type, e => holdStars(e.touches.length > 0), { capture: true, passive: true }));
document.addEventListener("visibilitychange", () => holdStars(document.hidden));

placeStars();
