// finger trail, on canvas
const trail = (() => {
    const canvas = document.getElementById("trail");
    const ctx = canvas.getContext("2d");
    const calm = matchMedia("(prefers-reduced-motion: reduce)");

    const life = 240;       // ms a point stays in the trail
    const fade = 260;       // ms the head takes to disappear after lifting
    const radius = 12;
    const maxFingers = 3;
    const maxStars = 6;
    const starLife = 620;
    const steps = 48;       // steps of width and colour in the trail
    const maxDots = 1600;

    let fingers = [];
    let stars = [];
    let left = 0, top = 0, width = 0, height = 0, scale = 1;
    let stale = true;
    let running = false;
    let lastStar = 0;
    // area drawn in the last frame, the only one that gets cleared
    let x1 = 0, y1 = 0, x2 = 0, y2 = 0;

    // curve points in this frame: x, y and distance from the tail
    const dots = new Float32Array(maxDots * 3);
    let count = 0;

    // from transparent, through blue-grey, to tan
    const colors = [];
    for (let i = 0; i < steps; i++) {
        const t = (i + 1) / steps;
        const k = Math.max(0, (t - 0.45) / 0.55);
        const mix = (a, b) => Math.round(a + (b - a) * k);
        const alpha = Math.min(1, t / 0.45);
        colors.push(`rgba(${mix(67, 188)}, ${mix(78, 152)}, ${mix(96, 118)}, ${alpha.toFixed(3)})`);
    }

    function measure() {
        const box = canvas.getBoundingClientRect();
        left = box.left;
        top = box.top;
        width = box.width;
        height = box.height;
        scale = Math.min(window.devicePixelRatio || 1, 2);
        const w = Math.round(width * scale), h = Math.round(height * scale);
        if (canvas.width !== w) canvas.width = w;
        if (canvas.height !== h) canvas.height = h;
        // the position changed, so clear everything
        x1 = left;
        y1 = top;
        x2 = left + width;
        y2 = top + height;
        // a hidden screen has size 0, so measure again
        stale = !w || !h;
    }

    function start() {
        if (running) return;
        running = true;
        requestAnimationFrame(frame);
    }

    function lift(finger, now) {
        if (!finger.up) finger.up = now;
    }

    function move(touches) {
        const now = performance.now();
        if (!fingers.some(f => !f.up)) stale = true;

        for (const f of fingers) {
            let here = false;
            for (const t of touches) if (t.identifier === f.id) here = true;
            if (!here) lift(f, now);
        }

        for (const t of touches) {
            const x = t.clientX, y = t.clientY;
            const f = fingers.find(f => f.id === t.identifier && !f.up);
            if (!f) {
                if (fingers.filter(f => !f.up).length >= maxFingers) continue;
                fingers.push({ id: t.identifier, x, y, time: now, up: 0, points: [{ x, y, time: now }] });
                // with very frequent touches only the last trails stay
                if (fingers.length > maxFingers * 2) fingers.shift();
                continue;
            }
            // after a pause the trail starts again from where the finger was
            if (now - f.time > 60) f.points.push({ x: f.x, y: f.y, time: now - 16 });
            const last = f.points[f.points.length - 1];
            const far = Math.hypot(x - last.x, y - last.y);
            f.x = x;
            f.y = y;
            f.time = now;
            if (far < 2) continue;
            const speed = far / Math.max(8, now - last.time);
            f.points.push({ x, y, time: now });
            if (f.points.length > 64) f.points.shift();
            if (speed > 0.9) addStar(last, x - last.x, y - last.y, far, now);
        }
        start();
    }

    function end() {
        const now = performance.now();
        fingers.forEach(f => lift(f, now));
        if (fingers.length) start();
    }

    // a small star, slightly to the side of the path
    function addStar(from, dx, dy, far, now) {
        if (calm.matches || stars.length >= maxStars || now - lastStar < 110) return;
        if (Math.random() > 0.5) return;
        lastStar = now;
        const side = (Math.random() < 0.5 ? -1 : 1) * (17 + Math.random() * 12);
        stars.push({
            x: from.x - dy / far * side,
            y: from.y + dx / far * side,
            size: 4 + Math.random() * 2.5,
            time: now
        });
    }

    function mark(x, y, r) {
        x1 = Math.min(x1, x - r);
        y1 = Math.min(y1, y - r);
        x2 = Math.max(x2, x + r);
        y2 = Math.max(y2, y + r);
    }

    function addDot(x, y) {
        if (count >= maxDots) return;
        const i = count * 3;
        dots[i] = x;
        dots[i + 1] = y;
        dots[i + 2] = count ? dots[i - 1] + Math.hypot(x - dots[i - 3], y - dots[i - 2]) : 0;
        count++;
        mark(x, y, radius + 2);
    }

    // a piece of curve from a to b, pulled towards c; anything older than cut is dropped
    function addCurve(ax, ay, at, cx, cy, bx, by, bt, cut) {
        if (bt <= cut) return;
        const n = Math.min(24, Math.ceil(Math.hypot(bx - ax, by - ay) / 2)) || 1;
        const from = at < cut ? (cut - at) / (bt - at) : 0;
        for (let i = count ? 1 : 0; i <= n; i++) {
            const t = from + (1 - from) * i / n, u = 1 - t;
            addDot(u * u * ax + 2 * u * t * cx + t * t * bx, u * u * ay + 2 * u * t * cy + t * t * by);
        }
    }

    // the curve passes through the segment midpoints and ends exactly at the finger
    function buildCurve(f, cut) {
        count = 0;
        const p = f.points;
        while (p.length > 3 && p[3].time < cut) p.shift();
        let x = p[0].x, y = p[0].y, time = p[0].time;
        for (let i = 1; i < p.length; i++) {
            const a = p[i], b = p[i + 1];
            const mx = b ? (a.x + b.x) / 2 : a.x;
            const my = b ? (a.y + b.y) / 2 : a.y;
            const mt = b ? (a.time + b.time) / 2 : a.time;
            addCurve(x, y, time, a.x, a.y, mx, my, mt, cut);
            x = mx;
            y = my;
            time = mt;
        }
        if (count) addDot(f.x, f.y);
    }

    function drawTail(size) {
        const total = dots[(count - 1) * 3 + 2];
        if (total < 1) return;
        let i = 0;
        while (i < count - 1) {
            const step = Math.min(steps - 1, Math.floor(dots[i * 3 + 2] / total * steps));
            ctx.beginPath();
            ctx.moveTo(dots[i * 3], dots[i * 3 + 1]);
            do {
                i++;
                ctx.lineTo(dots[i * 3], dots[i * 3 + 1]);
            } while (i < count - 1 && dots[i * 3 + 2] / total * steps < step + 1);
            // round ends only where the colour is solid, otherwise the overlap would show
            ctx.lineCap = (step + 1) / steps >= 0.45 ? "round" : "butt";
            ctx.lineWidth = Math.max(0.5, 2 * size * (step + 1) / steps);
            ctx.strokeStyle = colors[step];
            ctx.stroke();
        }
    }

    function drawStar(star, now) {
        const age = (now - star.time) / starLife;
        const r = star.size * (1 - 0.4 * age);
        const c = r * 0.38;
        mark(star.x, star.y, r + 2);
        ctx.globalAlpha = Math.min(1, age * 8) * (1 - age) * 0.85;
        ctx.beginPath();
        ctx.moveTo(star.x, star.y - r);
        ctx.quadraticCurveTo(star.x + c, star.y - c, star.x + r, star.y);
        ctx.quadraticCurveTo(star.x + c, star.y + c, star.x, star.y + r);
        ctx.quadraticCurveTo(star.x - c, star.y + c, star.x - r, star.y);
        ctx.quadraticCurveTo(star.x - c, star.y - c, star.x, star.y - r);
        ctx.fill();
        ctx.globalAlpha = 1;
    }

    function frame() {
        running = false;
        if (stale) measure();
        if (stale) return reset();

        const now = performance.now();
        fingers = fingers.filter(f => !f.up || now - f.up < fade);
        stars = stars.filter(s => now - s.time < starLife);

        ctx.setTransform(scale, 0, 0, scale, 0, 0);
        ctx.translate(-left, -top);
        if (x2 > x1) ctx.clearRect(x1, y1, x2 - x1, y2 - y1);
        x1 = y1 = Infinity;
        x2 = y2 = -Infinity;
        ctx.lineJoin = "round";

        const head = colors[steps - 1];
        let busy = stars.length > 0;
        ctx.fillStyle = head;
        for (const s of stars) drawStar(s, now);

        for (const f of fingers) {
            const gone = f.up ? (now - f.up) / fade : 0;
            const size = radius * (1 - gone * gone);
            if (!calm.matches) {
                buildCurve(f, now - life);
                if (count > 1) {
                    drawTail(size);
                    busy = true;
                }
            }
            ctx.fillStyle = head;
            ctx.beginPath();
            ctx.arc(f.x, f.y, size, 0, 2 * Math.PI);
            ctx.fill();
            mark(f.x, f.y, radius + 2);
            if (f.up) busy = true;
        }
        // a finger that stands still stays drawn, without asking for more frames
        if (busy) start();
    }

    function reset() {
        fingers = [];
        stars = [];
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.clearRect(0, 0, canvas.width, canvas.height);
    }

    // the position is read again in the next frame
    function refresh() {
        stale = true;
        if (fingers.length) start();
    }

    window.addEventListener("resize", refresh);
    window.addEventListener("orientationchange", refresh);
    if (window.visualViewport) {
        visualViewport.addEventListener("resize", refresh);
        visualViewport.addEventListener("scroll", refresh);
    }
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) reset();
    });

    return { move, end };
})();
