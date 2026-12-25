const LENGTH = 6;

const form = document.getElementById("login");
const field = document.getElementById("pin");
const row = document.getElementById("places");
const places = row.querySelectorAll("span");
const progress = document.getElementById("progress");
const keys = document.querySelectorAll("#keypad button");

let pin = "";
let sent = false;
let hideTimer;

// showLast: ultima cifra se vede putin, apoi devine stea
function draw(showLast) {
    clearTimeout(hideTimer);
    places.forEach((place, i) => {
        const shown = showLast && i === pin.length - 1;
        place.className = shown ? "shown" : i < pin.length ? "done" : "";
        place.querySelector("b").textContent = shown ? pin[i] : "";
    });
    if (showLast) {
        hideTimer = setTimeout(draw, 500);
    }
}

function changed(showLast) {
    draw(showLast);
    progress.textContent = pin.length + " of " + LENGTH + " digits";
}

function addDigit(digit) {
    if (sent || pin.length === LENGTH) {
        return;
    }
    pin += digit;
    changed(true);
    if (pin.length === LENGTH) {
        sent = true;
        field.value = pin;
        row.className = "sending";
        form.submit();
    }
}

function deleteDigit() {
    if (sent || pin === "") {
        return;
    }
    pin = pin.slice(0, -1);
    changed(false);
}

function press(key) {
    if (key.id === "delete") {
        deleteDigit();
    } else {
        addDigit(key.textContent);
    }
}

keys.forEach((key) => {
    let touched = false;

    // la atingere, nu la click, ca sa nu se piarda cifre
    key.addEventListener("pointerdown", (event) => {
        if (event.button !== 0) {
            return;
        }
        touched = true;
        key.classList.add("down");
        setTimeout(() => key.classList.remove("down"), 120);
        press(key);
    });

    // Enter, Space sau cititor de ecran: click fara atingere
    key.addEventListener("click", (event) => {
        if (event.detail === 0 || !touched) {
            press(key);
        }
        touched = false;
    });
});

document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.altKey || event.metaKey) {
        return;
    }
    if (/^[0-9]$/.test(event.key) && !event.repeat) {
        addDigit(event.key);
    } else if (event.key === "Backspace") {
        event.preventDefault();
        deleteDigit();
    }
});

document.addEventListener("contextmenu", (event) => event.preventDefault());

// ruleaza si dupa butonul Back
window.addEventListener("pageshow", (event) => {
    pin = "";
    sent = false;
    field.value = "";
    row.className = "";
    draw(false);
    progress.textContent = "";
    if (!event.persisted && document.getElementById("message").textContent.trim()) {
        row.className = "shake";
    }
});
