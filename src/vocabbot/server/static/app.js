/* VocabBot's session page: the day's cards, progress and the plan, in a browser.
 *
 * Every step calls /api/<name>, which runs a command of the engine on the
 * learner's account: a question comes without its answer, the engine grades a
 * typed answer, and a change of the plan is a preview saved only after "Zapisz".
 * Every number shown comes from a result of the engine; every text comes from
 * data/i18n through the labels in the page, in the learner's base language. The look follows Vercel's
 * Geist: neutral surfaces, one dark primary action, colour only for meaning.
 */
(function () {
  "use strict";

  var L = JSON.parse(document.getElementById("labels").textContent || "{}");
  var CSRF = meta("vocabbot-csrf");
  var LOGIN = meta("vocabbot-login");
  var VERSION = meta("vocabbot-version");
  var BASE = document.documentElement.lang || "pl";  // the learner's base language
  var NS = "http://www.w3.org/2000/svg";
  var VOICES = { en: "en-GB", de: "de-DE", es: "es-ES", fr: "fr-FR", it: "it-IT", pt: "pt-PT", nb: "nb-NO", el: "el-GR", uk: "uk-UA" };
  var LANG_DOTS = { en: "var(--blue-solid)", de: "var(--amber-solid)", es: "var(--red-solid)", fr: "var(--purple-solid)", it: "var(--green-solid)", pt: "var(--teal-solid)", nb: "var(--pink-solid)", el: "var(--cyan-solid)", uk: "var(--lime-solid)" };
  var GRADE_TONE = { know: "green", known: "green", almost: "amber", dont_know: "red" };
  var GRADE_ICON = { know: "check", known: "check", almost: "approx", dont_know: "x" };
  var PHASE_TONE = { "new": "blue", review: "purple", drill: "amber" };
  var PHASE_ICON = { "new": "sparkles", review: "repeat", drill: "target" };
  var KEYS = { know: "1", known: "1", almost: "2", dont_know: "3" };
  var ALL_GRADES = ["know", "almost", "dont_know"];
  var YOUNG_DAYS = 21;   // `typed_until` of the choice "new and young words are typed"
  // how a noun of one's own is written, where the general hint does not fit
  var OWN_HINTS = { nb: "own_word_hint_nb", el: "own_word_hint_el", uk: "own_word_hint_uk" };
  var OWN_SHOWN = 10;    // own words listed before "Pokaż wszystkie"
  var SETTLE = 450;      // a card that has just come up takes no tap and no Enter this long (ms)
  var BUSY_AFTER = 300;  // a slower call shows its work on the pressed button
  var TIMEOUT = 15000;   // ... and a call ends here
  var LONGEST = 180000;  // a longer answer means a page left open, so its time is not sent
  var WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
  var ICONS = {
    check: ["M20 6 9 17l-5-5"],
    x: ["M18 6 6 18", "m6 6 12 12"],
    approx: ["M4 9.5c1.6-1.3 3.2-1.3 4.8 0s3.2 1.3 4.8 0 3.2-1.3 4.8 0", "M4 14.5c1.6-1.3 3.2-1.3 4.8 0s3.2 1.3 4.8 0 3.2-1.3 4.8 0"],
    eye: ["M2.06 12.35a1 1 0 0 1 0-.7 10.75 10.75 0 0 1 19.88 0 1 1 0 0 1 0 .7 10.75 10.75 0 0 1-19.88 0", "M15 12a3 3 0 1 1-6 0 3 3 0 0 1 6 0"],
    play: ["M7 4.5v15l12-7.5z"],
    arrow: ["M5 12h14", "m12 5 7 7-7 7"],
    rotate: ["M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8", "M3 3v5h5"],
    pencil: ["M12 20h9", "M16.38 3.62a1 1 0 0 1 3 3L7.37 18.63a2 2 0 0 1-.86.5l-2.87.84a.5.5 0 0 1-.62-.62l.84-2.87a2 2 0 0 1 .5-.86z"],
    archive: ["M3 4h18v4H3z", "M5 8v11a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8", "M10 12h4"],
    languages: ["m5 8 6 6", "m4 14 6-6 2-3", "M2 5h12", "M7 2h1", "m22 22-5-10-5 10", "M14 18h6"],
    calendar: ["M8 2v4", "M16 2v4", "M3 10h18", "M5 4h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z"],
    flame: ["M8.5 14.5A2.5 2.5 0 0 0 11 12c0-1.38-.5-2-1-3-1.07-2.14-.22-4.05 2-6 .5 2.5 2 4.9 4 6.5 2 1.6 3 3.5 3 5.5a7 7 0 1 1-14 0c0-1.15.43-2.29 1-3a2.5 2.5 0 0 0 2.5 2.5z"],
    plus: ["M5 12h14", "M12 5v14"],
    minus: ["M5 12h14"],
    book: ["M12 7v14", "M3 18a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h5a4 4 0 0 1 4 4 4 4 0 0 1 4-4h5a1 1 0 0 1 1 1v13a1 1 0 0 1-1 1h-6a3 3 0 0 0-3 3 3 3 0 0 0-3-3z"],
    target: ["M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0", "M18 12a6 6 0 1 1-12 0 6 6 0 0 1 12 0", "M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0"],
    repeat: ["m17 2 4 4-4 4", "M3 11v-1a4 4 0 0 1 4-4h14", "m7 22-4-4 4-4", "M21 13v1a4 4 0 0 1-4 4H3"],
    sparkles: ["M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z", "M19 15v4", "M21 17h-4"],
    activity: ["M22 12h-4l-3 9L9 3l-3 9H2"],
    alert: ["M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0", "M12 8v4", "M12 16h.01"],
    info: ["M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0", "M12 16v-4", "M12 8h.01"],
    wifiOff: ["M12 20h.01", "M8.5 16.43a5 5 0 0 1 7 0", "M2 8.82a15 15 0 0 1 4.17-2.65", "M10.66 5c4.01-.36 8.14.9 11.34 3.76", "M16.85 11.25a10 10 0 0 1 2.22 1.68", "M5 13a10 10 0 0 1 5.24-2.76", "m2 2 20 20"],
    moon: ["M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z"],
    chevron: ["m6 9 6 6 6-6"],
    layers: ["M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z", "m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65", "m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"],
    chart: ["M3 3v16a2 2 0 0 0 2 2h16", "M18 17V9", "M13 17V5", "M8 17v-3"],
    sliders: ["M21 4h-7", "M10 4H3", "M21 12h-9", "M8 12H3", "M21 20h-5", "M12 20H3", "M14 2v4", "M8 10v4", "M16 18v4"],
    user: ["M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2", "M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0"]
  };
  var root = document.getElementById("view");
  var S = {
    tab: "session", phase: "loading", data: null, item: null, result: null, revealed: null,
    stage: null, view: {}, given: "", busy: false, notice: "",
    today: null,     // the summary of the day: its notes and tomorrow
    answered: 0,     // the answers given since the page was opened
    previous: null,  // the result before the question on screen, whose grade can still change
    looking: false,  // that result is on screen again
    again: null,     // another right word was typed, so the question stays
    draft: "",       // the text typed for the question on screen
    typing: false,   // the learner chose to type the word instead of seeing the answer
    asked: "",       // the card and the number of the question on screen
    ms: undefined,   // the time of the recall, taken when the answer is revealed
    resent: false,   // the answer went out again after a lost connection
    pressed: null,   // the button pressed last
    go: null         // what the plan opens with: a new level or the test of a language
  };
  var current = null;
  var settled = 0;
  var clock = { from: 0, spent: 0, off: true };

  // ---------------------------------------------------------------- small helpers

  function meta(name) {
    var node = document.querySelector('meta[name="' + name + '"]');
    return node ? node.getAttribute("content") || "" : "";
  }
  function fill(value, params) {
    value = String(value);
    Object.keys(params || {}).forEach(function (name) {
      value = value.split("{" + name + "}").join(String(params[name]));
    });
    return value;
  }
  function t(key, params) { return fill((L.app && L.app[key]) || key, params); }
  function c(key, params) { return fill((L.card && L.card[key]) || key, params); }
  function label(group, code) { return (L[group] && L[group][code]) || code || ""; }
  function langName(code) { return (L.languages && L.languages[code]) || String(code || "").toUpperCase(); }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }
  function add(parent) {
    for (var i = 1; i < arguments.length; i++) if (arguments[i]) parent.appendChild(arguments[i]);
    return parent;
  }
  function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
  function percent(value) { return Math.round(Number(value || 0) * 100) + "%"; }
  // a number of the engine as the base language writes it (a decimal comma in Polish)
  function number(value) { return typeof value === "number" ? value.toLocaleString(BASE === "en" ? "en-GB" : BASE) : String(value); }
  function errorText(data) {
    var error = data && data.error;
    if (!error) return t("error_generic", { message: "?" });
    return error.message || t("error_generic", { message: error.code || "?" });
  }
  // a call that got no answer of the engine: what the learner did can be sent again
  function lost(data) {
    return !data || data.offline || data.timeout || data.status === 429 || data.status >= 500;
  }
  // the language of a word or a sentence, so a screen reader reads it with the right voice
  function foreign(node, lang) { if (lang) node.lang = lang; return node; }
  // what a screen reader says at once: a list of texts, some of them in another language
  function say(parts) {
    var box = document.getElementById("say");
    clear(box);
    parts.forEach(function (part) {
      if (part && part.text) add(box, foreign(el("span", null, part.text), part.lang), document.createTextNode(". "));
    });
  }
  function kept(name, value) {
    // the tab's own memory: a typed text survives a new sign-in; it may be switched off
    try {
      if (value === undefined) return window.sessionStorage.getItem(name) || "";
      if (value) window.sessionStorage.setItem(name, value); else window.sessionStorage.removeItem(name);
    } catch (error) { /* no storage: nothing is kept */ }
    return "";
  }

  // the time of an answer without the time the page was out of sight
  function startClock() { clock.spent = 0; clock.off = false; clock.from = document.hidden ? 0 : Date.now(); }
  function elapsed() {
    var ms = clock.spent + (clock.from ? Date.now() - clock.from : 0);
    return !clock.off && ms > 0 && ms < LONGEST ? Math.round(ms) : undefined;
  }
  // a second tap, or an Enter held down, never acts on the card that has just come up
  function tooSoon() { return Date.now() < settled; }

  function icon(name, filled) {
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", "icon" + (filled ? " filled" : ""));
    svg.setAttribute("aria-hidden", "true");
    (ICONS[name] || []).forEach(function (d) {
      var path = document.createElementNS(NS, "path");
      path.setAttribute("d", d);
      svg.appendChild(path);
    });
    return svg;
  }
  function kbd(text) { return el("kbd", null, text); }
  function badge(text, tone, opts) {
    opts = opts || {};
    var node = el("span", "badge" + (tone ? " tone-" + tone : "") + (opts.outline ? " outline" : ""));
    if (opts.dot) {
      var dot = el("span", "dot");
      dot.style.setProperty("--dot", opts.dot);
      node.appendChild(dot);
    }
    if (opts.icon) node.appendChild(icon(opts.icon));
    node.appendChild(document.createTextNode(text));
    return node;
  }
  function btn(text, opts) {
    opts = opts || {};
    var node = el("button", "btn " + (opts.variant || "secondary") + (opts.size ? " " + opts.size : "") +
      (opts.block ? " block" : "") + (opts.grow ? " grow" : "") + (opts.cls ? " " + opts.cls : ""));
    node.type = opts.type || "button";
    if (opts.icon) node.appendChild(icon(opts.icon, opts.filled));
    node.appendChild(document.createTextNode(text));
    if (opts.kbd) node.appendChild(kbd(opts.kbd));
    if (opts.onClick) node.addEventListener("click", function (event) {
      event.preventDefault();
      if (!S.busy) opts.onClick();
    });
    return node;
  }
  function iconButton(name, text, onClick, extra) {
    var node = el("button", "icon-btn" + (extra ? " " + extra : ""));
    node.type = "button";
    node.setAttribute("aria-label", text);
    node.title = text;
    node.appendChild(icon(name, name === "play"));
    node.addEventListener("click", onClick);
    return node;
  }
  function segmented(options, value, onChange, cls) {
    var box = el("div", "segmented" + (cls ? " " + cls : ""));
    box.setAttribute("role", "group");
    options.forEach(function (option) {
      var item = el("button");
      item.type = "button";
      item.setAttribute("aria-pressed", option.value === value ? "true" : "false");
      if (option.data) item.setAttribute("data-stage", option.data);
      if (option.icon) item.appendChild(icon(option.icon));
      item.appendChild(document.createTextNode(option.label));
      if (option.count !== undefined) item.appendChild(el("span", "count", option.count));
      item.addEventListener("click", function () {
        if (S.busy) return;
        Array.prototype.forEach.call(box.children, function (other) { other.setAttribute("aria-pressed", "false"); });
        item.setAttribute("aria-pressed", "true");
        box.value = option.value;
        if (onChange) onChange(option.value);
      });
      box.appendChild(item);
    });
    box.value = value;
    return box;
  }
  // the base languages, each written in itself
  function baseChoice(value, onChange) {
    var bases = L.bases || {};
    return segmented(Object.keys(bases).map(function (code) { return { value: code, label: bases[code] }; }), value, onChange);
  }
  function chips(options, selected) {
    var box = el("div", "chips");
    options.forEach(function (option) {
      var item = el("button", "chip", option.label);
      item.type = "button";
      item.value = option.value;
      item.setAttribute("aria-pressed", selected.indexOf(option.value) >= 0 ? "true" : "false");
      item.addEventListener("click", function () {
        item.setAttribute("aria-pressed", item.getAttribute("aria-pressed") === "true" ? "false" : "true");
      });
      box.appendChild(item);
    });
    box.selected = function () {
      return Array.prototype.filter.call(box.children, function (n) { return n.getAttribute("aria-pressed") === "true"; })
        .map(function (n) { return n.value; });
    };
    return box;
  }
  function stepper(value, low, high, id, onChange) {
    var box = el("div", "stepper");
    var input = el("input");
    input.type = "number";
    input.inputMode = "numeric";
    input.min = String(low);
    input.max = String(high);
    input.value = String(value);
    if (id) input.id = id;
    function step(by) {
      var next = Math.min(high, Math.max(low, (parseInt(input.value, 10) || 0) + by));
      input.value = String(next);
      if (onChange) onChange();
    }
    if (onChange) input.addEventListener("input", onChange);
    var less = el("button");
    less.type = "button";
    less.setAttribute("aria-label", "−");
    less.appendChild(icon("minus"));
    less.addEventListener("click", function () { step(-1); });
    var more = el("button");
    more.type = "button";
    more.setAttribute("aria-label", "+");
    more.appendChild(icon("plus"));
    more.addEventListener("click", function () { step(1); });
    add(box, less, input, more);
    box.input = input;
    return box;
  }
  function gauge(fraction, size, stroke, text, tone, target) {
    var box = el("div", "gauge" + (size >= 80 ? " big" : "") + (tone ? " tone-" + tone : ""));
    var radius = (size - stroke) / 2;
    var length = 2 * Math.PI * radius;
    var svg = document.createElementNS(NS, "svg");
    svg.setAttribute("width", size);
    svg.setAttribute("height", size);
    svg.setAttribute("viewBox", "0 0 " + size + " " + size);
    svg.setAttribute("aria-hidden", "true");
    function circle(cls, dash, offset) {
      var node = document.createElementNS(NS, "circle");
      node.setAttribute("class", cls);
      node.setAttribute("cx", size / 2);
      node.setAttribute("cy", size / 2);
      node.setAttribute("r", radius);
      node.setAttribute("fill", "none");
      node.setAttribute("stroke-width", stroke);
      if (dash) node.setAttribute("stroke-dasharray", dash);
      if (offset !== undefined) node.setAttribute("stroke-dashoffset", offset);
      node.setAttribute("stroke-linecap", "round");
      return node;
    }
    svg.appendChild(circle("track"));
    var value = Math.max(0, Math.min(1, fraction || 0));
    if (value > 0) svg.appendChild(circle("value", length + " " + length, length * (1 - value)));
    if (target !== undefined && target !== null) {
      var mark = circle("target", "1.5 " + length, -length * target + 0.75);
      mark.setAttribute("stroke-linecap", "butt");
      mark.setAttribute("stroke-width", stroke + 4);
      svg.appendChild(mark);
    }
    box.appendChild(svg);
    box.appendChild(el("span", "label", text));
    return box;
  }
  function skeleton(heights) {
    var box = el("div", "stack");
    heights.forEach(function (height) {
      var bar = el("div", "skeleton");
      bar.style.height = height + "px";
      box.appendChild(bar);
    });
    return box;
  }
  function note(tone, iconName, text) {
    var box = el("div", "note" + (tone ? " tone-" + tone : ""));
    box.appendChild(icon(iconName));
    var body = el("div");
    if (typeof text === "string") body.textContent = text; else body.appendChild(text);
    box.appendChild(body);
    return box;
  }
  function toast(text, error, action) {
    var area = document.getElementById("toasts");
    while (area.children.length > 2) area.removeChild(area.firstChild);
    var item = el("div", "toast" + (error ? " error" : ""));
    if (error) item.setAttribute("role", "alert");
    item.appendChild(icon(error ? "alert" : "check"));
    item.appendChild(el("span", "text", text));
    if (action) {
      var button = el("button", "undo", action.label);
      button.type = "button";
      button.addEventListener("click", function () { item.remove(); action.run(); });
      item.appendChild(button);
    }
    area.appendChild(item);
    setTimeout(function () { item.remove(); }, action ? 9000 : 4200);
  }
  function offline(on) {
    var box = document.getElementById("offline");
    if (!box.firstChild) {
      box.appendChild(icon("wifiOff"));
      box.appendChild(el("span", null, t("offline")));
    }
    box.hidden = !on;
  }

  var busyTimer = null;
  function working(on) {
    S.busy = on;
    clearTimeout(busyTimer);
    if (on) busyTimer = setTimeout(function () {
      if (!S.pressed || !document.contains(S.pressed)) return;
      S.pressed.classList.add("working");
      S.pressed.setAttribute("aria-busy", "true");
      say([{ text: t("working") }]);
    }, BUSY_AFTER);
    else Array.prototype.forEach.call(document.querySelectorAll(".working"), function (node) {
      node.classList.remove("working");
      node.removeAttribute("aria-busy");
    });
  }
  function keepDraft() {
    var input = document.getElementById("answer");
    if (input && input.value && S.asked) kept("vocabbot-draft", JSON.stringify([S.asked, input.value]));
  }
  // `quiet` is a call beside the learner's work: it holds no button and shows no sign
  function api(method, name, body, quiet) {
    var url = "/api/" + name;
    var options = { method: method, credentials: "same-origin", headers: { Accept: "application/json" } };
    if (method === "GET" && body) {
      var query = new URLSearchParams();
      Object.keys(body).forEach(function (key) {
        if (body[key] !== null && body[key] !== undefined && body[key] !== "") query.set(key, body[key]);
      });
      if (query.toString()) url += "?" + query.toString();
    }
    if (method === "POST") {
      options.headers["Content-Type"] = "application/json";
      options.headers["X-CSRF-Token"] = CSRF;
      options.body = JSON.stringify(body || {});
    }
    var late = false;
    var stop = typeof AbortController === "function" ? new AbortController() : null;
    if (stop) options.signal = stop.signal;
    var timer = setTimeout(function () { late = true; if (stop) stop.abort(); }, TIMEOUT);
    if (!quiet) working(true);
    function finish(data) {
      clearTimeout(timer);
      if (!quiet) working(false);
      return data;
    }
    function none() {
      if (late) return { ok: false, timeout: true, error: { code: "timeout", message: t("timeout") } };
      offline(true);
      return { ok: false, offline: true, error: { code: "offline", message: t("offline") } };
    }
    return fetch(url, options).then(function (response) {
      offline(false);
      if (response.status === 401) {
        keepDraft();
        location.href = "/app/login?expired=1&next=" + encodeURIComponent("/app/");
        return new Promise(function () {});
      }
      if (response.status === 403) {
        // the session changed elsewhere (signed in again): the page takes its new form token
        keepDraft();
        location.reload();
        return new Promise(function () {});
      }
      return response.json().then(function (data) {
        if (response.status >= 400 && data) data.status = response.status;
        return data;
      }, function () {
        if (late) return none();
        return { ok: false, status: response.status, error: { code: String(response.status), message: t("error_generic", { message: response.status }) } };
      });
    }, none).then(finish);
  }
  // a step of the session: when it does not get through, the card stays with its text
  function send(name, body, done) {
    api("POST", name, body).then(function (data) {
      // the question's number (`turn`) goes with it again, so nothing is saved twice
      if (lost(data)) { notSent(data, function () { S.resent = true; send(name, body, done); }); return; }
      done(data);
    });
  }
  function notSent(data, again) {
    var card = root.querySelector(".study");
    if (!card) { toast(errorText(data), true); return; }
    var old = card.querySelector(".lost");
    if (old) old.remove();
    var body = el("div");
    body.appendChild(el("div", null, t("not_sent", { reason: errorText(data) })));
    var button = btn(t("send_again"), { size: "sm", icon: "rotate", onClick: again });
    body.appendChild(button);
    var box = note("amber", "wifiOff", body);
    box.className += " lost";
    box.setAttribute("role", "alert");
    card.appendChild(box);
    box.scrollIntoView({ block: "nearest" });
  }

  // ---------------------------------------------------------------- sound

  function speechAvailable() {
    return typeof window.speechSynthesis !== "undefined" && typeof window.SpeechSynthesisUtterance !== "undefined";
  }
  function speak(words, lang) {
    if (!speechAvailable() || !words) return;
    var synth = window.speechSynthesis;
    synth.cancel();
    var utterance = new window.SpeechSynthesisUtterance(words);
    utterance.lang = VOICES[lang] || lang || "";
    var wanted = utterance.lang.toLowerCase();
    var voice = synth.getVoices().filter(function (v) { return (v.lang || "").toLowerCase().replace("_", "-") === wanted; })[0];
    if (voice) utterance.voice = voice;
    synth.speak(utterance);
  }
  function play(url, words, lang) {
    if (current) { current.pause(); current = null; }
    if (speechAvailable()) window.speechSynthesis.cancel();
    if (!url) { speak(words, lang); return; }
    var audio = new Audio(url);
    current = audio;
    var fallen = false;
    function fallback() { if (fallen || current !== audio) return; fallen = true; speak(words, lang); }
    audio.onerror = fallback;
    var started = audio.play();
    if (started && started.catch) started.catch(function (error) { if (!error || error.name !== "AbortError") fallback(); });
  }
  function playButton(url, words, lang, sentence) {
    if (!url && !speechAvailable()) return null;
    var text = (sentence ? c("play_sentence") : c("play")) + " · " + (url ? c("recording") : c("synthesis"));
    return iconButton("play", text, function () { play(url, words, lang); }, url ? "" : "synth");
  }

  // ---------------------------------------------------------------- pieces of a card

  function langBadge(code) { return badge(langName(code), null, { dot: LANG_DOTS[code] || "var(--subtle)" }); }
  function phaseBadge(phase) {
    if (!phase) return null;
    var text = phase === "new" ? c("new_word") : label("phases", phase);
    return badge(text, PHASE_TONE[phase] || null, { icon: PHASE_ICON[phase] });
  }
  function head(lang, phase) {
    return add(el("div", "study-head"), langBadge(lang), phaseBadge(phase));
  }
  function formsLine(word, lang) {
    var parts = [];
    if (word.gender) parts.push([label("genders", word.gender)]);
    Object.keys(word.forms || {}).forEach(function (key) { parts.push([label("forms", key) + " ", word.forms[key]]); });
    if (word.also && word.also.length) parts.push([c("also", { words: "" }), word.also.join(", ")]);
    if (!parts.length) return null;
    var line = el("div", "forms");
    parts.forEach(function (part, index) {
      line.appendChild(document.createTextNode((index ? " · " : "") + part[0]));
      if (part[1]) line.appendChild(foreign(el("span", null, part[1]), lang));
    });
    return line;
  }
  function wordRow(word, lang) {
    var row = el("div", "word-row");
    row.appendChild(foreign(el("h1", "word", word.word), lang));
    // a word in another alphabet: its stress and its Latin letters
    var read = [word.stressed, word.latin].filter(Boolean).join(" · ");
    if (read) {
      var latin = el("span", "read", read);
      latin.setAttribute("aria-hidden", "true");
      row.appendChild(latin);
    }
    if (word.ipa) {
      var ipa = el("span", "ipa", word.ipa);
      ipa.setAttribute("aria-hidden", "true");
      row.appendChild(ipa);
    }
    var sound = playButton(word.audio, word.word, lang, false);
    if (sound) row.appendChild(sound);
    return row;
  }
  function gapped(text, lang) {
    var line = foreign(el("p", "text"), lang);
    var parts = String(text).split("___");
    parts.forEach(function (part, index) {
      line.appendChild(document.createTextNode(part));
      if (index < parts.length - 1) {
        var gap = el("span", "gap");
        gap.setAttribute("role", "img");
        gap.setAttribute("aria-label", t("gap"));
        gap.lang = BASE;
        line.appendChild(gap);
      }
    });
    return line;
  }
  function sentence(text, polish, lang, speakable) {
    if (!text) return null;
    var box = el("div", "sentence");
    if (speakable) {
      var sound = playButton(null, text, lang, true);
      if (sound) box.appendChild(sound);
    }
    var body = el("div");
    body.appendChild(gapped(text, lang));
    if (polish) {
      var translated = el("p", "pl", polish);
      if (S.view.sentence_translation === "hidden") {
        translated.hidden = true;
        var show = el("button", "linkish");
        show.type = "button";
        show.setAttribute("aria-expanded", "false");
        show.appendChild(icon("languages"));
        show.appendChild(document.createTextNode(c("translation")));
        show.addEventListener("click", function () {
          translated.hidden = !translated.hidden;
          show.setAttribute("aria-expanded", translated.hidden ? "false" : "true");
        });
        body.appendChild(show);
      }
      body.appendChild(translated);
    }
    box.appendChild(body);
    return box;
  }
  function noteBox(word) {
    if (!word || !word.note) return null;
    var text = el("span");
    text.appendChild(el("b", null, c("note") + ": "));
    text.appendChild(document.createTextNode(word.note));
    var box = note(null, "pencil", text);
    box.className += " note-line";
    return box;
  }
  // everything about a word: at its first showing, after the reveal and in a result
  function wordBlock(card, word, lang) {
    card.appendChild(wordRow(word, lang));
    add(card, formsLine(word, lang));
    card.appendChild(el("p", "meaning", word.meaning));
    add(card, sentence(word.example, word.example_pl, lang, true));
  }
  function questionBadge(q) {
    var asks = q.base_form ? (q.with_article ? "base_form_article" : "base_form") : q.with_article ? "with_article" : "";
    return asks ? badge(c(asks), null, { outline: true }) : null;
  }

  // ---------------------------------------------------------------- the session

  function startSession(stage) {
    S.stage = stage || null;
    S.phase = "loading";
    render();
    if (!S.today) readToday();
    return api("GET", "next", { stage: S.stage }).then(onNext);
  }
  // the notes of the day and tomorrow's load, beside the cards
  function readToday() {
    return api("GET", "today", null, true).then(function (today) {
      if (!today || today.ok === false) return null;
      S.today = today;
      var place = document.getElementById("day-notes");
      if (place && !S.answered) fillNotes(place);
      return today;
    });
  }
  function fillNotes(place) {
    clear(place);
    ((S.today && S.today.notes) || []).forEach(function (item) { place.appendChild(note(null, "info", item.text)); });
  }
  function onNext(data) {
    if (data && data.error && data.error.code === "no_account_plan") { showTab("plan"); return; }
    if (!data || data.ok === false) {
      S.phase = "failed";
      S.notice = errorText(data);
      render();
      return;
    }
    S.data = data;
    S.view = data.view || S.view;
    S.item = (data.items || [])[0] || null;
    S.result = null;
    S.revealed = null;
    S.looking = false;
    S.given = "";
    var asked = S.item ? S.item.card + "/" + (S.item.turn || 0) : "";
    if (asked !== S.asked) {
      S.asked = asked;
      S.draft = takeDraft();
      S.typing = Boolean(S.draft);
      S.again = null;
      startClock();
    }
    if (!S.item) S.phase = "done";
    else if (S.item.phase === "new" && S.item.word) S.phase = "intro";
    else S.phase = "question";
    render();
  }

  function overview(data) {
    var done = data.done || {}, left = data.left || {};
    // the cards left to consolidate count too, so the ring closes when the day is done
    var finished = (done.reviews || 0) + (done["new"] || 0);
    var total = finished + (left.reviews || 0) + (left["new"] || 0) + (left.drill || 0);
    var fraction = total ? finished / total : 0;
    var box = el("div", "overview");
    box.appendChild(gauge(fraction, 46, 5, total ? Math.floor(100 * fraction) + "%" : "–", fraction >= 1 ? "green" : null));
    var text = el("div");
    text.appendChild(el("div", "title", t("today_title")));
    var sub = data.counter || "";
    if (data.minutes > 0) sub += " · " + c("minutes", { minutes: data.minutes });
    text.appendChild(el("div", "sub", sub));
    box.appendChild(text);
    var wrap = el("div", "day");
    wrap.appendChild(box);
    var stages = segmented(["reviews", "new", "drill"].map(function (stage) {
      return { value: stage, label: c("stage_" + stage), count: left[stage] || 0, data: stage };
    }), data.stage, function (stage) { startSession(stage); }, "stages");
    stages.setAttribute("aria-label", t("stages_label"));
    wrap.appendChild(stages);
    return wrap;
  }

  function questionCard(item) {
    var q = item.question || {};
    var card = el("article", "card study raised");
    card.appendChild(head(item.lang, item.phase));
    if (q.ask === "meaning") {
      var word = foreign(el("h1", "prompt", q.word), item.lang);
      word.id = "prompt";
      card.appendChild(word);
      add(card, sentence(q.sentence, null, item.lang, false));
      if (item.remark) card.appendChild(note(null, "info", item.remark));
      var actions = el("div", "answer");
      var show = btn(t("show_meaning"), { variant: "primary", size: "lg", block: true, icon: "eye", kbd: "↵", onClick: function () { reveal(item); } });
      show.setAttribute("aria-describedby", "prompt");
      actions.appendChild(show);
      card.appendChild(actions);
      add(card, previousRow());
      return card;
    }
    var prompt = el("h1", "prompt", q.meaning);
    prompt.id = "prompt";
    card.appendChild(prompt);
    var about = el("div", "meta");
    about.id = "about";
    if (q.pos) about.appendChild(el("span", null, label("pos", q.pos)));
    add(about, questionBadge(q));
    if (q.hint) about.appendChild(el("span", null, q.hint));
    card.appendChild(about);
    var gap = sentence(q.sentence, q.sentence_pl, item.lang, false);
    if (gap) { gap.id = "context"; card.appendChild(gap); }
    if (item.remark) {
      var remark = note(null, "info", item.remark);
      remark.className += " apart";
      card.appendChild(remark);
    }
    var own = item.reveal === true;
    if (showsFirst(item)) {
      // as in SuperMemo: the answer, then "wiem", "prawie" or "nie wiem"; typing is the other way
      var ways = el("div", "answer");
      var answerButton = btn(t("show_answer"), { variant: "primary", size: "lg", block: true, icon: "eye", kbd: "↵", onClick: function () { reveal(item); } });
      answerButton.setAttribute("aria-describedby", "prompt about context");
      ways.appendChild(answerButton);
      ways.appendChild(btn(t("type_word"), { variant: "ghost", block: true, icon: "pencil", onClick: function () { S.typing = true; render(); } }));
      card.appendChild(ways);
      add(card, previousRow());
      return card;
    }
    var form = el("form", "answer");
    form.autocomplete = "off";
    if (S.again) form.appendChild(note("blue", "info", S.again.message));
    var field = el("div", "answer-field");
    var input = el("input", "input");
    input.type = "text";
    input.id = "answer";
    input.lang = item.lang;
    input.setAttribute("autocapitalize", "none");
    input.setAttribute("autocorrect", "off");
    input.setAttribute("enterkeyhint", "done");
    input.spellcheck = false;
    input.maxLength = 200;
    input.placeholder = t("answer_placeholder");
    input.setAttribute("aria-label", t("answer_label"));
    input.setAttribute("aria-describedby", "prompt about context");
    input.value = S.draft;
    add(field, input, kbd("↵"));
    form.appendChild(field);
    var row = el("div", "actions");
    row.appendChild(btn(t("check"), { variant: "primary", type: "submit", grow: true }));
    if (own) row.appendChild(btn(t("show"), { icon: "eye", grow: true, onClick: function () { reveal(item); } }));
    row.appendChild(btn(t("dont_know"), { variant: "ghost", grow: true, onClick: function () { answer(item, ""); } }));
    form.appendChild(row);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      if (S.busy) return;
      if (input.value.trim()) { answer(item, input.value); return; }
      if (tooSoon()) return;
      // an empty answer is no answer: it shows the word, as in the terminal, or asks for one
      if (own) { reveal(item); return; }
      // beside the field: a message at the bottom would cover the button it names
      if (!form.querySelector(".ask")) {
        var ask = note("blue", "info", t("empty_answer"));
        ask.className += " ask";
        ask.setAttribute("role", "alert");
        form.insertBefore(ask, field);
      }
      input.focus();
    });
    card.appendChild(form);
    add(card, previousRow());
    return card;
  }
  // the item says when the answer of a card may be shown; otherwise the plan asks to type it
  function showsFirst(item) {
    return item.reveal === true && !S.typing && !S.again && (item.question || {}).ask !== "meaning";
  }
  function takeDraft() {
    var found = kept("vocabbot-draft");
    if (!found) return "";
    kept("vocabbot-draft", "");
    try {
      var pair = JSON.parse(found);
      return pair[0] === S.asked ? String(pair[1]) : "";
    } catch (error) { return ""; }
  }
  // the way back to the last grade, for as long as its word is not what the card asks
  function previousRow() {
    if (!S.previous || (S.item && S.previous.card === S.item.card)) return null;
    var row = el("div", "toolrow previous");
    // what was saved, without the word: it may be the answer of this card too
    var last = el("span", "last tone-" + (GRADE_TONE[S.previous.grade] || "blue"));
    add(last, icon(GRADE_ICON[S.previous.grade] || "info"), document.createTextNode(
      [S.previous.grade_pl || label("grades", S.previous.grade)].concat(S.previous.back || []).join(" · ")));
    row.appendChild(last);
    row.appendChild(btn(t("previous"), { variant: "ghost", size: "sm", icon: "rotate", onClick: function () {
      var input = document.getElementById("answer");
      S.draft = input ? input.value : "";
      S.result = S.previous;
      S.given = S.previous.given || "";
      S.looking = true;
      clock.off = true;
      S.phase = "result";
      render();
    } }));
    return row;
  }

  function introCard(item) {
    var card = el("article", "card study raised");
    card.appendChild(head(item.lang, "new"));
    wordBlock(card, item.word, item.lang);
    var actions = el("div", "answer go");
    actions.appendChild(btn(t("learn_button"), { variant: "primary", size: "lg", block: true, kbd: "↵", onClick: learnIt }));
    actions.appendChild(btn(t("known_button"), { block: true, icon: "check", onClick: function () { grade(item.card, "known", item.turn, elapsed()); } }));
    card.appendChild(actions);
    return card;
  }
  function learnIt() { S.phase = "question"; startClock(); render(); }

  function gradeTiles(data) {
    var box = el("div", "grades");
    var grades = gradesOf(data);
    box.style.setProperty("--count", String(grades.length));
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", t("grade_label"));
    box.tabIndex = -1;
    grades.forEach(function (code) {
      var tile = el("button", "grade-tile tone-" + GRADE_TONE[code]);
      tile.type = "button";
      var disc = el("span", "disc");
      disc.appendChild(icon(GRADE_ICON[code]));
      // "wiem" at the first question of a word says that it was known before the course
      add(tile, disc, el("span", "name", label("grades", code === "known" ? "know" : code)),
        code === "known" ? el("span", "sub", label("grades", code)) : null, kbd(KEYS[code]));
      tile.addEventListener("click", function () { if (!S.busy) grade(data.card, code, data.turn, S.ms); });
      box.appendChild(tile);
    });
    return box;
  }
  function gradesOf(data) { return data && data.grades && data.grades.length ? data.grades : ALL_GRADES; }

  function revealCard(data) {
    var card = el("article", "card study raised");
    card.appendChild(head(data.lang || String(data.card).slice(0, 2), data.phase));
    wordBlock(card, data.word, data.lang);
    add(card, familyBox(data.family));
    add(card, noteBox(data.word));
    if (S.given) card.appendChild(givenLine(S.given, data.word, data.lang, false));
    card.appendChild(gradeTiles(data));
    return card;
  }
  // the typed text beside the right word
  function givenLine(typed, word, lang, wrong) {
    var line = el("div", "given");
    line.appendChild(el("span", null, t("you_typed")));
    line.appendChild(foreign(el(wrong ? "del" : "b", null, typed), lang));
    if (wrong && word) {
      line.appendChild(icon("arrow"));
      line.appendChild(foreign(el("ins", null, word.word), lang));
    }
    return line;
  }

  function verdict(result) {
    var tone = GRADE_TONE[result.grade] || "blue";
    var box = el("div", "verdict tone-" + tone);
    var disc = el("span", "disc");
    disc.appendChild(icon(GRADE_ICON[result.grade] || "info"));
    var text = el("div");
    text.appendChild(el("span", "what", result.grade_pl || label("grades", result.grade)));
    if (result.errors_pl && result.errors_pl.length) text.appendChild(el("span", "why", " · " + result.errors_pl.join(", ")));
    add(box, disc, text);
    if (result.back) {
      var back = el("span", "back");
      back.appendChild(icon("calendar"));
      back.appendChild(document.createTextNode(result.back));
      box.appendChild(back);
    }
    return box;
  }

  function resultCard(result) {
    var card = el("article", "card study raised");
    card.appendChild(verdict(result));
    // an answer saved earlier, on another device or by a call sent twice
    if (result.repeated && !S.looking && !S.resent) card.appendChild(note(null, "info", result.message));
    if (result.word) wordBlock(card, result.word, result.lang);
    if (S.given && result.grade !== "know" && result.grade !== "known") card.appendChild(givenLine(S.given, result.word, result.lang, true));
    if (result.other_lang) {
      // "almost": the spelling of another language being learned; otherwise its word
      var otherKey = result.grade === "almost" ? "other_lang_near" : "other_lang";
      card.appendChild(note("blue", "info", t(otherKey, { lang: langName(result.other_lang) })));
    }
    add(card, familyBox(result.family));
    add(card, noteBox(result.word));
    if (result.level_hint) card.appendChild(levelHint(result.level_hint));
    // a word forgotten many times: the text asks for a note, whose button stands below
    if (result.hard) {
      var tip = note("amber", "sparkles", result.hard.text);
      tip.className += " apart";
      card.appendChild(tip);
    }
    var actions = el("div", "answer go");
    actions.appendChild(btn(t(S.looking ? "back_to_question" : "next"), { variant: "primary", size: "lg", block: true, kbd: "↵", onClick: nextCard }));
    card.appendChild(actions);
    var tools = el("div", "toolrow");
    var menu = el("div", "menu");
    menu.hidden = true;
    menu.setAttribute("role", "group");
    menu.setAttribute("aria-label", t("regrade_choose"));
    gradeChoices(menu, result, false);
    if (result.first) {
      // the drill answer has its own grade; the day's first one set the date of the card
      menu.appendChild(el("div", "menu-line", t("regrade_first", { grade: result.first.grade_pl })));
      gradeChoices(menu, result, true);
    }
    var change = btn(t("regrade"), { variant: "ghost", size: "sm", icon: "rotate", onClick: function () {
      menu.hidden = !menu.hidden;
      change.setAttribute("aria-expanded", menu.hidden ? "false" : "true");
      if (!menu.hidden) menu.scrollIntoView({ block: "nearest" });
    } });
    change.setAttribute("aria-expanded", "false");
    tools.appendChild(change);
    tools.appendChild(btn(result.word && result.word.note ? t("note_edit") : t("note_add"), { variant: "ghost", size: "sm", icon: "pencil", onClick: function () { noteForm(card, result); } }));
    tools.appendChild(btn(t("skip"), { variant: "ghost", size: "sm", icon: "archive", onClick: function () { skip(result.card); } }));
    // an own word belongs to no course: its author corrects it as an own word
    if (!/^[a-z]{2}-u/.test(result.card)) tools.appendChild(btn(t("report"), { variant: "ghost", size: "sm", icon: "alert", onClick: function () { reportForm(card, result); } }));
    card.appendChild(tools);
    card.appendChild(menu);
    return card;
  }
  // the grades a saved answer can change to: a drill answer has two, and a word that was
  // known before the course can only turn out to be less known
  function gradeChoices(menu, result, first) {
    var kind = first ? result.first.kind : result.kind, now = first ? result.first.grade : result.grade;
    var choices = kind === "drill" ? ["know", "dont_know"] : now === "known" ? ["almost", "dont_know"] : ALL_GRADES;
    choices.filter(function (code) { return code !== now; }).forEach(function (code) {
      var choice = btn(label("grades", code), { size: "sm", icon: GRADE_ICON[code], onClick: function () { regrade(result, code, first); } });
      choice.classList.add("tone-" + GRADE_TONE[code]);
      menu.appendChild(choice);
    });
  }
  function levelHint(hint) {
    var body = el("div");
    body.appendChild(el("div", null, t("level_hint", hint)));
    var row = el("div", "actions");
    row.appendChild(btn(t("raise_level"), { size: "sm", icon: "chart", onClick: function () { S.go = { setting: hint.setting }; showTab("plan"); } }));
    row.appendChild(btn(t("take_test"), { size: "sm", icon: "target", onClick: function () { S.go = { test: hint.lang }; showTab("plan"); } }));
    body.appendChild(row);
    var box = note("blue", "sparkles", body);
    box.className += " apart";
    return box;
  }

  // one form at a time below the result: the note or the report
  function smallForm(card, name) {
    var open = card.querySelector("form.small-form");
    if (open) {
      if (open.classList.contains(name)) { open.querySelector("textarea").focus(); return null; }
      open.remove();
    }
    return el("form", "answer small-form " + name);
  }
  function noteForm(card, result) {
    var form = smallForm(card, "note-form");
    if (!form) return;
    var area = el("textarea", "input");
    area.maxLength = 500;
    area.placeholder = t("note_placeholder");
    area.value = (result.word && result.word.note) || "";
    form.appendChild(area);
    var row = el("div", "actions");
    row.appendChild(btn(t("note_save"), { variant: "primary", type: "submit", grow: true }));
    if (result.word && result.word.note) row.appendChild(btn(t("note_remove"), { variant: "ghost", onClick: function () { saveNote(result, null); } }));
    form.appendChild(row);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      if (area.value.trim()) saveNote(result, area.value.trim());
    });
    card.appendChild(form);
    area.focus();
  }
  // a mistake in the entry goes to the author of the courses, without the account
  function reportForm(card, result) {
    var form = smallForm(card, "report-form");
    if (!form) return;
    var area = el("textarea", "input");
    area.maxLength = 500;
    area.placeholder = t("report_placeholder");
    area.setAttribute("aria-label", t("report"));
    form.appendChild(area);
    form.appendChild(el("p", "muted small", t("report_hint")));
    var row = el("div", "actions");
    row.appendChild(btn(t("report_send"), { variant: "primary", type: "submit", grow: true }));
    form.appendChild(row);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      putAside(result.card, { card: result.card, report: true, note: area.value.trim() }, "reported");
    });
    card.appendChild(form);
    area.focus();
  }

  function doneCards(data) {
    var box = el("div", "stack");
    var left = data.left || {};
    var nothing = !left.reviews && !left["new"] && !left.drill;
    var free = Boolean(data.off && nothing);
    var card = el("article", "card empty raised tone-" + (free ? "blue" : "green"));
    var disc = el("div", "disc");
    disc.appendChild(icon(free ? "moon" : "check"));
    card.appendChild(disc);
    card.appendChild(el("h2", null, free ? c("off") : c("done")));
    var finished = (data.done || {}).reviews || (data.done || {})["new"];
    var lead = data.stage_empty && !nothing ? t("stage_empty", { stage: c("stage_" + data.stage_empty) })
      : free && !finished ? "" : (data.counter || "");
    if (lead) card.appendChild(el("p", "muted", lead));
    var coming = el("div", "coming");
    card.appendChild(coming);
    var more = data.more || {};
    var actions = el("div", "actions");
    var reviews = (more.reviews_due || 0) + (more.reviews_ahead || 0);
    // reviews come before new words, and on a day off nothing is pressed on the learner
    if (reviews > 0) {
      var round = Math.min(10, reviews);
      actions.appendChild(btn(t("more_reviews", { count: round }), { icon: "repeat", onClick: function () { addMore(0, round); } }));
    }
    if (more["new"] > 0) {
      var count = Math.min(5, more["new"]);
      actions.appendChild(btn(t("more_new", { count: count }), { icon: "sparkles", onClick: function () { addMore(count, 0); } }));
    }
    if (actions.firstChild) card.appendChild(actions);
    add(card, previousRow());
    box.appendChild(card);
    var list = el("div");
    box.appendChild(list);
    readToday().then(function (today) {
      if (!today) return;
      learnedToday(list, today);
      if (free) today.notes.forEach(function (item) { coming.appendChild(el("p", null, item.text)); });
      var next = today.tomorrow;
      if (next && nothing) {
        coming.appendChild(el("p", null, next.off ? t("tomorrow_off")
          : t("tomorrow", { reviews: next.reviews, "new": next["new"], minutes: next.minutes })));
      }
    });
    return box;
  }

  function learnedToday(box, data) {
    var words = (data && data.learned_today) || [];
    if (!words.length) return;
    var card = el("section", "card");
    var title = el("div", "card-title");
    title.appendChild(el("h3", null, c("learned_today", { count: words.length })));
    card.appendChild(title);
    var list = el("ul", "rows");
    words.forEach(function (item) {
      var row = el("li");
      row.appendChild(langBadge(item.lang));
      var main = el("div", "main");
      main.appendChild(foreign(el("b", null, item.word), item.lang));
      main.appendChild(el("span", null, item.meaning + (item.known ? " · " + c("known") : "")));
      row.appendChild(main);
      var sound = playButton(item.audio, item.word, item.lang, false);
      if (sound) row.appendChild(sound);
      list.appendChild(row);
    });
    card.appendChild(list);
    box.appendChild(card);
  }

  function failedCard() {
    var card = el("article", "card empty tone-red");
    var disc = el("div", "disc");
    disc.appendChild(icon("alert"));
    card.appendChild(disc);
    card.appendChild(el("h2", null, t("failed_title")));
    card.appendChild(el("p", "muted", S.notice || t("offline")));
    card.appendChild(add(el("div", "actions"), btn(t("retry"), { variant: "primary", icon: "rotate", onClick: function () { startSession(S.stage); } })));
    return card;
  }

  // ---------------------------------------------------------------- steps of the session

  function afterGraded(data, typed, seen) {
    var result = Array.isArray(data.results) ? data.results[0] : data;
    if (!result || result.error || (data.ok === false && !result.grade && !result.again)) {
      toast(errorText(result && result.error ? result : data), true);
      startSession(S.stage);
      return;
    }
    if (result.again) {
      // another right word for this meaning: nothing was saved, so the same card asks once more
      S.again = result;
      S.draft = typed || "";
      S.phase = "question";
      render();
      say([{ text: result.message }]);
      return;
    }
    S.result = result;
    S.given = typed || "";
    S.again = null;
    S.draft = "";
    S.answered += 1;
    S.previous = null;
    if (seen && data.next && !result.level_hint && !result.hard && !(result.repeated && !S.resent)) {
      // as in SuperMemo: the learner saw the word and graded it, so the next card follows;
      // the way back to this one (its grade, a note, a report) stands under it
      result.given = S.given;
      S.previous = result;
      onNext(data.next);
      say([{ text: [result.grade_pl].concat(result.back || []).join(", ") }]);
      return;
    }
    if (data.next) S.data = data.next;
    S.phase = "result";
    render();
    var word = result.word || {};
    say([{ text: [result.grade_pl].concat(result.errors_pl || []).join(", ") }, { text: word.word, lang: result.lang }, { text: word.meaning }]);
  }
  function answer(item, given) {
    S.resent = false;
    send("answer", { card: item.card, answer: given, turn: item.turn, ms: elapsed() }, function (data) { afterGraded(data, given); });
  }
  function grade(card, code, turn, ms) {
    S.resent = false;
    send("grade", { card: card, grade: code, turn: turn, ms: ms }, function (data) { afterGraded(data, S.given, true); });
  }
  function reveal(item) {
    var input = document.getElementById("answer");
    var typed = input ? input.value.trim() : "";
    S.draft = typed;
    // the time of the recall ends here: reading the answer is not a part of it
    S.ms = elapsed();
    send("reveal", { card: item.card }, function (data) {
      if (data.ok === false || !data.word) { toast(errorText(data), true); startSession(S.stage); return; }
      S.revealed = data;
      S.given = typed;
      S.view = data.view || S.view;
      S.phase = "reveal";
      render();
      say([{ text: data.word.word, lang: data.lang }, { text: data.word.meaning }]);
    });
  }
  function regrade(result, code, first) {
    api("POST", "regrade", { card: result.card, grade: code, first: first }).then(function (data) {
      if (!data || data.ok === false) { toast(errorText(data), true); return; }
      if (first) {
        result.first = { kind: result.first.kind, grade: code, grade_pl: label("grades", code) };
      } else {
        result.grade = code;
        result.grade_pl = label("grades", code);
        result.errors_pl = [];
      }
      if (data.back) result.back = data.back; else delete result.back;
      toast(t("regraded", { grade: label("grades", code) }));
      api("GET", "next", { stage: S.stage }).then(function (fresh) {
        if (fresh && fresh.ok !== false) S.data = fresh;
        render();
      });
    });
  }
  function saveNote(result, text) {
    var body = text === null ? { card: result.card, clear: true } : { card: result.card, note: text };
    api("POST", "note", body).then(function (data) {
      if (!data || data.ok === false) { toast(errorText(data), true); return; }
      result.word = result.word || {};
      if (text === null) delete result.word.note; else result.word.note = data.note;
      toast(t(text === null ? "note_removed" : "note_saved"));
      render();
    });
  }
  function skip(card) { putAside(card, { card: card, skip: true }, "skipped"); }
  function putAside(card, body, said) {
    api("POST", "flag", body).then(function (data) {
      if (!data || data.ok === false) { toast(errorText(data), true); return; }
      S.previous = null;
      toast(t(said), false, { label: t("undo"), run: function () { restore(card, function () { startSession(S.stage); }); } });
      startSession(S.stage);
    });
  }
  // a word put aside, or reported, comes back with the date it had
  function restore(card, done) {
    var input = document.getElementById("answer");
    if (input) S.draft = input.value;
    api("POST", "flag", { card: card, clear: true }).then(function (data) {
      if (!data || data.ok === false) { toast(errorText(data), true); return; }
      toast(t("restored"));
      done();
    });
  }
  function addMore(count, reviews) {
    api("POST", "more", { count: count, reviews: reviews }).then(function (data) {
      if (!data || data.ok === false || !data.next) { toast(errorText(data), true); return; }
      S.stage = reviews ? "reviews" : "new";
      onNext(data.next);
    });
  }
  function nextCard() {
    if (!S.looking && S.result) S.previous = S.result;
    onNext(S.data);
  }

  // the family of the answered word in the other languages learned together (plan
  // `together`); a card still waiting today, or one whose word answers a waiting card,
  // shows no word, as the engine leaves it out
  function marked(parts, lang) {
    var span = foreign(el("span"), lang);
    (parts || []).forEach(function (part) {
      span.appendChild(part[1] ? document.createTextNode(String(part[0])) : el("mark", null, String(part[0])));
    });
    return span;
  }
  function familyBox(family) {
    if (!family || !family.rows || !family.rows.length) return null;
    var box = el("div", "family");
    box.appendChild(el("div", "title", t("family_title")));
    var grid = el("div", "grid");
    family.rows.forEach(function (row) {
      grid.appendChild(el("span", "lang", langName(row.lang)));
      grid.appendChild(row.waiting ? el("span", "waiting", t("family_waiting"))
        : row.hidden ? el("span", "waiting", t("family_hidden")) : marked(row.parts, row.lang));
    });
    box.appendChild(grid);
    if (family.rule) {
      var endings = Object.keys(family.rule).map(function (code) { return "-" + family.rule[code]; }).join(" · ");
      box.appendChild(el("div", "rule", t("family_rule", { endings: endings })));
    }
    return box;
  }
  // a measurement of the families: a dash while there is nothing to measure
  function measured(value, format) { return value === null || value === undefined ? "–" : format(value); }
  function familiesCard(families) {
    if (!families || !families.together || families.together.length < 2) return null;
    var card = el("section", "card");
    card.appendChild(add(el("div", "card-title"), icon("languages"), el("h3", null, t("families_title")),
      el("span", "spacer"), el("span", "subtle tiny", families.together.map(langName).join(", "))));
    var kpis = el("div", "kpis");
    add(kpis,
      kpi("repeat", t("families_blocks"), families.blocks_30 || 0),
      kpi("check", t("families_first"), measured(families.first_recall_30, percent)),
      kpi("check", t("families_following"), measured(families.following_recall_30, percent)),
      kpi("alert", t("families_mixups"), measured(families.mixups_per_100, number)));
    card.appendChild(kpis);
    return card;
  }

  // ---------------------------------------------------------------- progress

  function kpi(iconName, title, value, sub) {
    var card = el("div", "card kpi");
    var k = el("div", "k");
    add(k, icon(iconName), document.createTextNode(title));
    add(card, k, el("div", "v", value), sub ? el("div", "s", sub) : null);
    return card;
  }
  function day(iso) { return iso.slice(8, 10) + "." + iso.slice(5, 7); }
  // a chart whose bars tell their numbers in a line below: at a touch, under the pointer and
  // with the arrow keys; the chart itself is one stop of the Tab key
  function readable(chart, bars, caption, name) {
    var at = -1;
    chart.setAttribute("role", "group");
    chart.setAttribute("aria-label", name);
    chart.tabIndex = 0;
    caption.setAttribute("aria-live", "polite");
    function pick(index) {
      if (index < 0 || index >= bars.length) return;
      if (at >= 0) bars[at].node.classList.remove("on");
      at = index;
      bars[at].node.classList.add("on");
      caption.textContent = bars[at].text;
    }
    bars.forEach(function (bar, index) {
      bar.node.addEventListener("click", function () { pick(index); });
      bar.node.addEventListener("pointerenter", function (event) { if (event.pointerType === "mouse") pick(index); });
    });
    chart.addEventListener("keydown", function (event) {
      var by = { ArrowRight: 1, ArrowLeft: -1, ArrowDown: 1, ArrowUp: -1 }[event.key];
      if (!by) return;
      event.preventDefault();
      pick(at < 0 ? bars.length - 1 : Math.min(bars.length - 1, Math.max(0, at + by)));
    });
  }

  function heatmap(activity) {
    var card = el("section", "card");
    var title = el("div", "card-title");
    add(title, icon("activity"), el("h3", null, t("activity_title")), el("span", "spacer"), el("span", "subtle tiny", t("activity_sub")));
    card.appendChild(title);
    var grid = el("div", "heat");
    var days = activity || [];
    var counts = days.map(function (d) { return d.answers || 0; }).filter(function (n) { return n > 0; }).sort(function (a, b) { return a - b; });
    function level(n) {
      if (!n) return 0;
      var rank = counts.indexOf(n) / Math.max(1, counts.length - 1);
      return rank < 0.25 ? 1 : rank < 0.5 ? 2 : rank < 0.8 ? 3 : 4;
    }
    if (days.length) {
      var first = new Date(days[0].day + "T12:00:00");
      var pad = (first.getDay() + 6) % 7;
      for (var i = 0; i < pad; i++) grid.appendChild(el("i", "pad"));
    }
    var total = 0;
    var cells = days.map(function (item) {
      var cell = el("i");
      cell.setAttribute("data-l", String(level(item.answers)));
      grid.appendChild(cell);
      total += item.answers || 0;
      return { node: cell, text: t("answers_on", { day: day(item.day), count: item.answers }) };
    });
    card.appendChild(grid);
    var caption = el("p", "caption", t("activity_total", { count: number(total) }));
    readable(grid, cells, caption, t("activity_title"));
    card.appendChild(caption);
    var legend = el("div", "legend");
    legend.appendChild(el("span", null, t("less")));
    ["--heat-0", "--heat-1", "--heat-2", "--heat-3", "--heat-4"].forEach(function (name) {
      var swatch = el("i");
      swatch.style.background = "var(" + name + ")";
      legend.appendChild(swatch);
    });
    legend.appendChild(el("span", null, t("more")));
    card.appendChild(legend);
    return card;
  }

  function languageCard(code, info, target) {
    var card = el("section", "card");
    var title = el("div", "card-title");
    var dot = el("span", "badge");
    dot.style.padding = "0";
    dot.style.background = "transparent";
    var d = el("span", "dot");
    d.style.setProperty("--dot", LANG_DOTS[code] || "var(--subtle)");
    dot.appendChild(d);
    add(title, dot, el("h3", null, langName(code)));
    var levels = Object.keys(info.levels || {}).filter(function (level) { return level !== "own"; });
    if (levels.length) title.appendChild(badge(levels.map(function (l) { return l.toUpperCase(); }).join("–").replace(/–.*–/, "–"), null, { outline: true }));
    if (info.paused) title.appendChild(badge(t("paused"), "amber"));
    card.appendChild(title);
    var top = el("div", "lang-top");
    var measured = info.retention_30;
    var hasValue = measured !== null && measured !== undefined;
    var tone = !hasValue ? null : measured >= target - 0.02 ? "green" : measured >= target - 0.1 ? "amber" : "red";
    var ring = gauge(hasValue ? measured : 0, 84, 8, hasValue ? percent(measured) : "–", tone, target);
    ring.title = t("retention_title", { target: percent(target) });
    top.appendChild(ring);
    var facts = el("div", "facts");
    [["facts_words", info.cards], ["facts_recalled", info.recalled_today], ["facts_settled", info.settled],
      ["facts_known", info.known_before], ["facts_week", info.due_week], ["facts_reviews", info.reviews_30]].forEach(function (pair) {
      var line = el("div");
      add(line, document.createTextNode(t(pair[0]) + ": "), el("b", null, pair[1]));
      facts.appendChild(line);
    });
    facts.appendChild(el("div", "subtle tiny", t("retention_title", { target: percent(target) })));
    top.appendChild(facts);
    card.appendChild(top);
    Object.keys(info.levels || {}).forEach(function (level) {
      var counts = info.levels[level];
      var row = el("div", "level");
      row.appendChild(el("span", "name", level === "own" ? t("own_words") : level.toUpperCase()));
      var meter = el("div", "meter");
      var bar = el("div");
      bar.style.width = counts.total ? Math.max(counts.learned ? 2 : 0, Math.round(100 * counts.learned / counts.total)) + "%" : "0";
      meter.style.setProperty("--meter", LANG_DOTS[code] || "var(--fg)");
      meter.appendChild(bar);
      row.appendChild(meter);
      row.appendChild(el("span", "num", counts.learned + " / " + counts.total));
      card.appendChild(row);
    });
    var errors = info.errors_30_pl || {};
    var names = Object.keys(errors);
    if (names.length) {
      card.appendChild(el("hr", "divider"));
      card.appendChild(add(el("div", "card-title"), el("h3", null, t("errors_title"))));
      var most = Math.max.apply(null, names.map(function (n) { return errors[n]; }));
      var bars = el("div", "bars");
      names.slice(0, 5).forEach(function (name) {
        var row = el("div", "bar-row");
        row.appendChild(el("span", "muted", name));
        var meter = el("div", "meter");
        meter.style.setProperty("--meter", "var(--red-solid)");
        var bar = el("div");
        bar.style.width = Math.round(100 * errors[name] / most) + "%";
        meter.appendChild(bar);
        add(row, meter, el("span", "num", errors[name]));
        bars.appendChild(row);
      });
      card.appendChild(bars);
    }
    // a hard word waiting in today's session keeps its answer back until its question
    var leeches = (info.leeches || []).filter(function (leech) { return !leech.waiting_today; });
    if (leeches.length) {
      card.appendChild(el("hr", "divider"));
      card.appendChild(add(el("div", "card-title"), el("h3", null, t("leeches"))));
      var list = el("ul", "rows");
      leeches.slice(0, 5).forEach(function (leech) {
        var row = el("li");
        var main = el("div", "main");
        add(main, foreign(el("b", null, leech.word), code), el("span", null, leech.meaning));
        add(row, main, badge(t("lapses", { count: leech.lapses }), "red"));
        list.appendChild(row);
      });
      card.appendChild(list);
    }
    return card;
  }

  function forecastCard(forecast) {
    var card = el("section", "card");
    var title = el("div", "card-title");
    add(title, icon("calendar"), el("h3", null, t("forecast_title")));
    card.appendChild(title);
    card.appendChild(el("p", "muted small", t("forecast_avg", { reviews: number(forecast.average_reviews), minutes: number(forecast.average_minutes), peak: number(forecast.peak_reviews) })));
    var days = forecast.days || [];
    var peak = Math.max.apply(null, days.map(function (day) { return (day.reviews || 0) + (day["new"] || 0); }).concat([1]));
    var chart = el("div", "chart");
    chart.style.setProperty("--n", String(days.length || 1));
    var bars = days.map(function (item, index) {
      var col = el("div", "col" + (index === 0 ? " today" : ""));
      var stack = el("div", "stackbar" + (item.off ? " off" : ""));
      if (!item.off) {
        var reviews = el("div", "r");
        reviews.style.height = (100 * (item.reviews || 0) / peak) + "%";
        var fresh = el("div", "n");
        fresh.style.height = (100 * (item["new"] || 0) / peak) + "%";
        add(stack, reviews, fresh);
      }
      var weekday = label("weekdays_short", WEEKDAYS[(new Date(item.day + "T12:00:00").getDay() + 6) % 7]);
      col.appendChild(stack);
      col.appendChild(el("span", "day", weekday));
      chart.appendChild(col);
      return { node: col, text: weekday + " " + day(item.day) + ": " + (item.off ? t("day_off_short")
        : t("forecast_row", { reviews: item.reviews, "new": item["new"], minutes: item.minutes })) };
    });
    card.appendChild(chart);
    var caption = el("p", "caption", t("forecast_tap"));
    readable(chart, bars, caption, t("forecast_title"));
    card.appendChild(caption);
    var legend = el("div", "chart-legend");
    [["var(--purple-solid)", t("legend_reviews")], ["var(--blue-solid)", t("legend_new")]].forEach(function (pair) {
      var item = el("span");
      var swatch = el("i");
      swatch.style.background = pair[0];
      add(item, swatch, document.createTextNode(pair[1]));
      legend.appendChild(item);
    });
    card.appendChild(legend);
    var complete = forecast.levels_complete || {};
    var lines = [];
    Object.keys(complete).forEach(function (code) {
      Object.keys(complete[code]).forEach(function (level) { lines.push([code, level, complete[code][level]]); });
    });
    if (lines.length) {
      card.appendChild(el("hr", "divider"));
      var list = el("ul", "rows");
      lines.forEach(function (line) {
        var row = el("li");
        row.appendChild(langBadge(line[0]));
        var main = el("div", "main");
        add(main, el("b", null, t("level_complete_short", { level: line[1].toUpperCase() })), el("span", null, line[2].split("-").reverse().join(".")));
        row.appendChild(main);
        list.appendChild(row);
      });
      card.appendChild(list);
    }
    return card;
  }

  function showProgress() {
    clear(root);
    root.appendChild(skeleton([92, 140, 260]));
    Promise.all([api("GET", "status"), api("GET", "forecast", { days: 14 })]).then(function (both) {
      var status = both[0], forecast = both[1];
      if (S.tab !== "progress") return;
      clear(root);
      if (!status || status.ok === false) {
        if (status && status.error && status.error.code === "no_account_plan") { showTab("plan"); return; }
        root.appendChild(note("red", "alert", errorText(status)));
        return;
      }
      var box = el("div", "stack");
      var codes = Object.keys(status.languages || {});
      function sum(key) { return codes.reduce(function (total, code) { return total + (status.languages[code][key] || 0); }, 0); }
      var kpis = el("div", "kpis");
      add(kpis,
        kpi("book", t("kpi_recalled"), number(sum("recalled_today")), t("kpi_recalled_sub", { count: number(sum("cards")) })),
        kpi("target", t("kpi_settled"), number(sum("settled")), t("kpi_settled_sub")),
        kpi("flame", t("kpi_streak"), status.streak_days || 0, t("kpi_streak_sub")),
        kpi("repeat", t("kpi_week"), number(sum("due_week")), t("kpi_week_sub")));
      box.appendChild(kpis);
      box.appendChild(heatmap(status.activity));
      codes.forEach(function (code) { box.appendChild(languageCard(code, status.languages[code], Number(status.target_retention || 0.9))); });
      add(box, familiesCard(status.families));
      if (forecast && forecast.ok !== false) box.appendChild(forecastCard(forecast));
      var aside = (status.skipped || []).concat(status.reported || []);
      if (aside.length) {
        var card = el("section", "card");
        card.appendChild(add(el("div", "card-title"), icon("archive"), el("h3", null, t("skipped_title"))));
        var list = el("ul", "rows");
        aside.slice(0, 30).forEach(function (word) {
          var row = el("li");
          row.appendChild(langBadge(word.lang || String(word.card).slice(0, 2)));
          var main = el("div", "main");
          add(main, foreign(el("b", null, word.word), word.lang), el("span", null, word.meaning || ""));
          row.appendChild(main);
          row.appendChild(btn(t("restore"), { size: "sm", onClick: function () { restore(word.card, showProgress); } }));
          list.appendChild(row);
        });
        card.appendChild(list);
        box.appendChild(card);
      }
      root.appendChild(box);
    });
  }

  // ---------------------------------------------------------------- the plan and the setup

  // a change of the plan waits for "Zapisz"; a first plan comes in a few lines with the full
  // list under "Szczegóły"
  function previewCard(data, onSaved) {
    var card = el("section", "card raised");
    if (!data || data.ok === false) {
      card.appendChild(note("red", "alert", errorText(data)));
      return card;
    }
    var first = data.overview && data.overview.length;
    card.appendChild(add(el("div", "card-title"), icon("eye"), el("h3", null, t(first ? "first_plan_title" : "preview_title"))));
    function lines(texts) {
      var list = el("ul", "preview-list");
      (texts || []).forEach(function (line) { list.appendChild(el("li", null, line)); });
      return list;
    }
    if (first) {
      card.appendChild(lines(data.overview));
      card.appendChild(folded(t("details"), lines(data.preview)));
    } else {
      card.appendChild(lines(data.preview));
    }
    var actions = el("div", "actions");
    actions.style.marginTop = "16px";
    actions.appendChild(btn(t(first ? "save_start" : "save"), { variant: "primary", grow: true, icon: "check", onClick: function () {
      api("POST", "commit", { token: data.token }).then(function (done) {
        if (!done || done.ok === false) { toast(errorText(done), true); return; }
        S.today = null;
        toast(t("saved", { summary: done.applied || "" }));
        onSaved();
      });
    } }));
    actions.appendChild(btn(t("cancel"), { variant: "ghost", onClick: function () { card.remove(); } }));
    card.appendChild(actions);
    setTimeout(function () { card.scrollIntoView({ behavior: "smooth", block: "nearest" }); }, 0);
    return card;
  }
  function folded(title, content) {
    var box = el("details", "folded");
    var name = el("summary", null, title);
    name.appendChild(icon("chevron"));
    return add(box, name, content);
  }

  function field(text, control, hint) {
    var box = el("div", "field");
    var name = el(control && control.id ? "label" : "div", "label", text);
    if (control && control.id) name.htmlFor = control.id;
    add(box, name, control, hint ? el("div", "hint", hint) : null);
    return box;
  }
  function dayChips(selected) {
    return chips(WEEKDAYS.map(function (day) { return { value: day, label: label("weekdays_short", day) }; }), selected || []);
  }

  function showPlan() {
    clear(root);
    root.appendChild(skeleton([420, 180]));
    var go = S.go || {};
    S.go = null;
    Promise.all([api("GET", "plan"), api("GET", "courses")]).then(function (both) {
      var data = both[0], installed = (both[1] && both[1].languages) || {};
      if (S.tab !== "plan") return;
      clear(root);
      if (data && data.error && data.error.code === "no_account_plan") { showSetup(); return; }
      if (!data || data.ok === false) { root.appendChild(note("red", "alert", errorText(data))); return; }
      var plan = data.plan || {};
      var box = el("div", "stack");
      var form = el("form", "card");
      form.appendChild(add(el("div", "card-title"), icon("book"), el("h3", null, t("plan_change"))));
      var parts = el("div", "stack");
      var testBox = el("div");
      var chosen = [];  // the languages of the plan and those added now, in their order
      function levelsOf(code, own) { return Object.keys((installed[code] || {}).levels || {}).concat(own || []).filter(function (level, n, all) { return all.indexOf(level) === n; }); }
      function addPart(item, fresh) {
        var state = { code: item.code, levels: levelsText(item.levels), weight: item.weight || 1, paused: Boolean(item.paused), fresh: fresh, off: false };
        var pause = btn(t(state.paused ? "resume" : "pause"), { size: "sm", variant: "ghost", onClick: function () {
          state.paused = !state.paused;
          pause.lastChild.textContent = t(state.paused ? "resume" : "pause");
          mark();
        } });
        var leave = btn(t("remove_language"), { size: "sm", variant: "ghost", onClick: function () {
          if (fresh) { chosen.splice(chosen.indexOf(state), 1); part.remove(); choices(); return; }
          state.off = !state.off;
          mark();
        } });
        var hint = el("p", "hint");
        var paused = badge(t("paused"), "amber");
        var part = languageSetting(item.code, langName(item.code), levelsOf(item.code, item.levels), state, testBox, [paused, el("span", "spacer")].concat(fresh ? [leave] : [pause, leave]), true);
        part.appendChild(hint);
        function mark() {
          paused.hidden = !state.paused;
          part.classList.toggle("leaving", state.off);
          leave.lastChild.textContent = t(state.off ? "keep_language" : "remove_language");
          hint.textContent = state.off ? t("language_leaves") : "";
          hint.hidden = !state.off;
          choices();
        }
        state.was = { levels: state.levels, weight: state.weight, paused: state.paused };
        state.part = part;
        chosen.push(state);
        parts.appendChild(part);
        mark();
        return part;
      }
      // the languages that stay in the plan; with `active` those not paused
      function staying(active) {
        return chosen.filter(function (state) { return !state.off && !(active && state.paused); }).map(function (state) { return state.code; });
      }
      // the languages the plan can still take
      var adding = el("div", "row apart");
      function choices() {
        clear(adding);
        if (words) words.languages(staying(true), staying(false));
        var stay = staying(false).length;
        var free = Object.keys(installed).filter(function (code) { return !chosen.some(function (state) { return state.code === code; }); });
        if (!free.length) return;
        if (stay >= plan.max_languages) { adding.appendChild(el("span", "hint", t("max_languages", { count: plan.max_languages }))); return; }
        adding.appendChild(el("span", "label", t("add_language")));
        free.forEach(function (code) {
          adding.appendChild(btn(langName(code), { size: "sm", icon: "plus", onClick: function () {
            var levels = levelsOf(code);
            addPart({ code: code, levels: levels.slice(0, 2), weight: 1 }, true).scrollIntoView({ block: "nearest" });
          } }));
        });
      }
      (plan.languages || []).forEach(function (item) { addPart(item, false); });
      form.appendChild(parts);
      form.appendChild(testBox);
      form.appendChild(adding);
      var words = wordsChoice(plan, form, function () { return perDay.input.value; }, function (code) {
        return chosen.filter(function (state) { return state.code === code; })[0].levels;
      });
      form.appendChild(words.box);
      var perDay = stepper(plan.new_per_day, 0, 100, "new-per-day", words.count);
      var gapBox = add(field(t("new_per_day"), perDay), words.line);
      choices();
      gapBox.className += " apart";
      form.appendChild(gapBox);
      var off = dayChips(plan.days_off);
      form.appendChild(field(t("days_off"), off));
      function limit(id, value, low, high, unit) {
        var input = el("input", "input");
        input.id = id;
        input.type = "number";
        input.inputMode = "numeric";
        input.min = String(low);
        input.max = String(high);
        input.value = value === null || value === undefined ? "" : String(value);
        input.placeholder = "–";
        input.setAttribute("aria-label", t("limits") + ": " + unit);
        return { input: input, was: input.value, box: add(el("label", "limit"), input, el("span", null, unit)) };
      }
      var minutes = limit("day-minutes", plan.day_minutes, 5, 240, t("limit_minutes"));
      var reviews = limit("review-limit", plan.review_limit, 10, 1000, t("limit_reviews"));
      form.appendChild(field(t("limits"), add(el("div", "row"), minutes.box, reviews.box), t("limits_hint")));
      // one choice for two settings: who may show the answer, and until when a word is typed
      var modeWas = plan.answer_mode === "type" ? "type" : plan.typed_until ? "young" : "self";
      var mode = segmented([
        { value: "self", label: t("answer_mode_self") },
        { value: "young", label: t("answer_mode_young") },
        { value: "type", label: t("answer_mode_type") }
      ], modeWas, null, "wide");
      form.appendChild(field(t("answer_mode"), mode, t("answer_mode_hint", { days: plan.typed_until || YOUNG_DAYS })));
      var waysWas = ["produce", "recognize"].filter(function (way) { return (plan.directions || []).indexOf(way) >= 0; }).join(",");
      var ways = segmented([
        { value: "produce", label: t("directions_produce") },
        { value: "produce,recognize", label: t("directions_both") },
        { value: "recognize", label: t("directions_recognize") }
      ], waysWas);
      form.appendChild(field(t("directions"), ways, t("directions_hint")));
      var translation = segmented([{ value: "hidden", label: t("translation_hidden") }, { value: "shown", label: t("translation_shown") }], plan.sentence_translation);
      form.appendChild(field(t("translation"), translation));
      var baseWas = plan.base || BASE;
      var base = baseChoice(baseWas);
      form.appendChild(field(t("base"), base, t("base_hint")));
      var planCodes = (plan.languages || []).map(function (item) { return item.code; });
      var advanced = el("input", "input");
      advanced.id = "advanced";
      advanced.placeholder = "retention=0.85";
      advanced.setAttribute("autocapitalize", "none");
      advanced.spellcheck = false;
      form.appendChild(field(t("advanced"), advanced, t("advanced_hint")));
      form.appendChild(btn(t("preview"), { variant: "primary", type: "submit", block: true, icon: "eye" }));
      var holder = el("div");
      function preview(settings) {
        clear(holder);
        api("POST", "plan", { settings: settings }).then(function (answer) {
          holder.appendChild(previewCard(answer, function () {
            // another base language: every text of the page comes anew from the server
            if (settings.some(function (part) { return part.indexOf("base=") === 0; })) location.reload();
            else showPlan();
          }));
        });
      }
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        if (S.busy) return;
        if (!words.ready(staying(false))) { toast(t("words_hint_some"), true); return; }
        var settings = [];
        chosen.forEach(function (state) {
          var name = "lang." + state.code;
          if (state.off) { settings.push(name + "=off"); return; }
          if (state.fresh) { settings.push(name + "=" + state.levels + ":" + state.weight); return; }
          if (state.levels !== state.was.levels) settings.push(name + ".levels=" + state.levels);
          if (state.weight !== state.was.weight) settings.push(name + ".weight=" + state.weight);
          if (state.paused !== state.was.paused) settings.push(name + "=" + (state.paused ? "paused" : "active"));
        });
        var value = perDay.input.value;
        if (value && String(plan.new_per_day) !== value) settings.push("new_per_day=" + value);
        var days = off.selected();
        if (days.join(",") !== (plan.days_off || []).join(",")) settings.push("days_off=" + (days.join(",") || "none"));
        [["day_minutes", minutes], ["review_limit", reviews]].forEach(function (pair) {
          if (pair[1].input.value !== pair[1].was) settings.push(pair[0] + "=" + (pair[1].input.value || "none"));
        });
        if (mode.value !== modeWas) {
          var answers = mode.value === "type" ? "type" : "self";
          if (answers !== plan.answer_mode) settings.push("answer_mode=" + answers);
          var until = mode.value === "young" ? plan.typed_until || YOUNG_DAYS : 0;
          if (mode.value !== "type" && until !== plan.typed_until) settings.push("typed_until=" + until);
        }
        if (ways.value !== waysWas) settings.push("directions=" + ways.value);
        if (translation.value !== plan.sentence_translation) settings.push("sentence_translation=" + translation.value);
        if (base.value !== baseWas) settings.push("base=" + base.value);
        var shared = words.setting(staying(false));
        if (shared) settings.push(shared);
        var written = advanced.value.split(/;+/).map(function (part) {
          var at = part.indexOf("=");
          return at < 0 ? part.trim() : part.slice(0, at).trim().toLowerCase() + "=" + part.slice(at + 1).trim();
        }).filter(Boolean);
        if (!written.every(function (part) { return /^[a-z][a-z0-9_.]*=./.test(part); })) {
          toast(t("advanced_hint"), true);
          advanced.focus();
          return;
        }
        settings = settings.concat(written);
        if (!settings.length) { clear(holder); toast(t("no_change")); return; }
        preview(settings);
      });
      box.appendChild(form);
      box.appendChild(holder);
      box.appendChild(ownWords(planCodes));
      var list = el("dl", "dl");
      (data.lines || []).forEach(function (line) {
        var at = line.indexOf(": ");
        var row = el("div");
        add(row, el("dt", null, at > 0 ? line.slice(0, at) : line), el("dd", null, at > 0 ? line.slice(at + 2) : ""));
        list.appendChild(row);
      });
      box.appendChild(add(el("section", "card"), folded(t("plan_title"), list)));
      root.appendChild(box);
      // the hint of a card leads here: straight to the change it named, or to the test
      if (go.setting) preview([go.setting]);
      var tested = go.test && chosen.filter(function (state) { return state.code === go.test; })[0];
      if (tested) { tested.part.test(); testBox.scrollIntoView({ block: "start" }); }
    });
  }

  // the learner's own words: added and corrected through the same preview as the plan
  function ownWords(codes) {
    var card = el("section", "card own-words");
    var count = badge("");
    count.hidden = true;
    card.appendChild(add(el("div", "card-title"), icon("pencil"), el("h3", null, t("own_title")), count));
    card.appendChild(el("p", "hint", t("own_lead")));
    var place = el("div");
    var adding = btn(t("own_add"), { icon: "plus", onClick: function () { open(null); } });
    var listing = el("div");
    add(card, place, add(el("div", "actions"), adding), listing);

    function open(word) {
      clear(place);
      adding.hidden = true;
      place.appendChild(ownForm(codes, word, function (saved) {
        clear(place);
        adding.hidden = false;
        if (saved) load();
      }));
      place.scrollIntoView({ block: "nearest" });
    }
    function load(all) {
      api("GET", "words", null, true).then(function (data) {
        clear(listing);
        if (!data || data.ok === false) { listing.appendChild(note("red", "alert", errorText(data))); return; }
        var found = data.words || [];
        count.hidden = !found.length;
        count.textContent = String(found.length);
        var list = el("ul", "rows");
        found.slice(0, all ? found.length : OWN_SHOWN).forEach(function (word) { list.appendChild(line(word)); });
        if (found.length) listing.appendChild(list);
        if (!all && found.length > OWN_SHOWN) {
          listing.appendChild(btn(t("own_all", { count: found.length }), { variant: "ghost", block: true, onClick: function () { load(true); } }));
        }
      });
    }
    function line(word) {
      var row = el("li");
      var main = el("div", "main");
      // a word the session still asks for keeps its spelling back
      if (word.waiting_today) main.appendChild(el("b", "muted", t("own_waiting")));
      else main.appendChild(foreign(el("b", null, word.word), word.lang));
      main.appendChild(el("span", null, word.meaning + (word.put_aside ? " · " + t("own_aside") : "")));
      add(row, langBadge(word.lang), main);
      if (word.put_aside) {
        row.appendChild(btn(t("restore"), { size: "sm", onClick: function () { restore(word.card, load); } }));
        return row;
      }
      row.appendChild(btn(t("own_edit"), { size: "sm", onClick: function () { open(word); } }));
      row.appendChild(iconButton("archive", t("skip"), function () {
        api("POST", "flag", { card: word.card, skip: true }).then(function (data) {
          if (!data || data.ok === false) { toast(errorText(data), true); return; }
          load();
        });
      }));
      return row;
    }
    load();
    return card;
  }
  // the form of one own word; `word` is the one it corrects, and `done` says whether it was saved
  function ownForm(codes, word, done) {
    var form = el("form", "own-form");
    form.autocomplete = "off";
    if (word) form.appendChild(note("blue", "pencil", add(el("div"),
      el("div", null, word.word ? t("own_editing", { word: word.word }) : t("own_editing_waiting", { meaning: word.meaning })),
      el("div", null, t("own_editing_hint")))));
    function input(id, value) {
      var node = el("input", "input");
      node.id = id;
      node.maxLength = 200;
      node.value = value || "";
      return node;
    }
    var lang = word ? word.lang : codes[0];
    var written = input("own-word", word && word.word);
    var sentence = input("own-sentence");
    [written, sentence].forEach(function (node) { node.setAttribute("autocapitalize", "none"); node.spellcheck = false; });
    var wordField = field(t("own_word"), written, " ");
    function speak() {
      written.lang = lang;
      sentence.lang = lang;
      // how a noun is written depends on the language: with its article, or without one
      wordField.lastChild.textContent = t(OWN_HINTS[lang] || "own_word_hint");
    }
    speak();
    if (!word && codes.length > 1) {
      form.appendChild(field(t("own_language"), segmented(codes.map(function (code) { return { value: code, label: langName(code) }; }), lang, function (code) { lang = code; speak(); })));
    }
    var meaning = input("own-meaning", word && word.meaning);
    form.appendChild(wordField);
    form.appendChild(field(t("own_meaning"), meaning));
    var pos = select("own-pos", [["", t("own_pos_auto")]].concat(["noun", "verb", "adj", "adv", "phrase", "other"].map(function (key) { return [key, label("pos", key)]; })), "");
    var gender = select("own-gender", [["", t("own_gender_auto")], ["m", t("own_gender_m")], ["f", t("own_gender_f")], ["n", t("own_gender_n")], ["pl", t("own_gender_pl")]], "");
    var translation = input("own-translation");
    var hint = input("own-hint", word && word.hint);
    form.appendChild(folded(t("own_more"), add(el("div"),
      field(t("own_sentence"), sentence, t("own_sentence_hint")),
      field(t("own_translation"), translation),
      field(t("own_hint"), hint, t("own_hint_hint")),
      field(t("own_pos"), pos),
      field(t("own_gender"), gender))));
    var holder = el("div");
    var actions = el("div", "actions");
    actions.appendChild(btn(t("preview"), { variant: "primary", type: "submit", grow: true, icon: "eye" }));
    actions.appendChild(btn(t("cancel"), { variant: "ghost", onClick: function () { done(false); } }));
    add(form, actions, holder);
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      if (S.busy) return;
      clear(holder);
      // a correction leaves out what stays as it was
      if (!word && (!written.value.trim() || !meaning.value.trim())) {
        var needed = note("red", "alert", t("own_needed"));
        needed.setAttribute("role", "alert");
        holder.appendChild(needed);
        (written.value.trim() ? meaning : written).focus();
        return;
      }
      api("POST", "words", {
        lang: lang, word: written.value, meaning: meaning.value, gender: gender.value, pos: pos.value,
        hint: hint.value, sentence: sentence.value, translation: translation.value, replaces: word ? word.card : ""
      }).then(function (data) { holder.appendChild(previewCard(data, function () { done(true); })); });
    });
    setTimeout(function () { written.focus({ preventScroll: true }); }, 0);
    return form;
  }

  function levelOptions(levels, chosen) {
    var out = [];
    var has = function (level) { return levels.indexOf(level) >= 0; };
    if (has("a1") && has("a2")) out.push(["a1-a2", t("levels_beginner")]);
    if (has("b1") && has("b2")) out.push(["b1-b2", t("levels_intermediate")]);
    if (levels.length > 1) out.push([levels[0] + "-" + levels[levels.length - 1], t("levels_all")]);
    levels.forEach(function (level) { out.push([level, level.toUpperCase()]); });
    if (chosen && !out.some(function (option) { return option[0] === chosen; })) out.push([chosen, levelName(chosen)]);
    return out;
  }
  function levelName(levels) { return levels.toUpperCase().replace("-", "–").replace(/,/g, ", "); }
  // the levels of a plan as a setting writes them: neighbours as a range
  function levelsText(levels) {
    var all = ["a1", "a2", "b1", "b2"];
    var at = levels.map(function (level) { return all.indexOf(level); });
    var row = at.every(function (index, n) { return index === at[0] + n; });
    return levels.length > 1 && row ? levels[0] + "-" + levels[levels.length - 1] : levels.join(",");
  }
  function chooseLevel(select, levels) {
    if (!Array.prototype.some.call(select.options, function (option) { return option.value === levels; })) {
      var option = el("option", null, levelName(levels));
      option.value = levels;
      select.appendChild(option);
    }
    select.value = levels;
  }
  // "a1-b1" or "a1,b1" as a list of levels
  function levelList(text) {
    var all = ["a1", "a2", "b1", "b2"];
    return all.filter(function (level) {
      return String(text || "").split(",").some(function (part) {
        var ends = part.split("-");
        return all.indexOf(level) >= all.indexOf(ends[0]) && all.indexOf(level) <= all.indexOf(ends[ends.length - 1]);
      });
    });
  }
  function dotOf(code) {
    var dot = el("span", "dot");
    dot.style.setProperty("--dot", LANG_DOTS[code] || "var(--subtle)");
    return dot;
  }
  // one language of a plan, new or saved: its level, its share of the new words and the test;
  // `value` holds what is chosen now, and `extra` adds buttons to its head
  function languageSetting(code, name, levels, value, testBox, extra, inPlan) {
    var part = el("div", "lang-setting");
    var top = add(el("div", "head"), dotOf(code), el("span", "name", name));
    (extra || []).forEach(function (button) { top.appendChild(button); });
    part.appendChild(top);
    var level = select("levels-" + code, levelOptions(levels, value.levels), value.levels);
    value.levels = level.value;
    level.addEventListener("change", function () { value.levels = level.value; });
    part.appendChild(field(t("level_label"), level));
    var weight = field(t("weight_label"), segmented([1, 2, 3].concat(value.weight > 3 ? [value.weight] : []).map(function (n) {
      return { value: n, label: "×" + n };
    }), value.weight, function (n) { value.weight = n; }));
    weight.className += " weight";  // languages with the same words get as many of them each
    part.appendChild(weight);
    var test = el("button", "linkish");
    test.type = "button";
    add(test, icon("target"), document.createTextNode(t("test")));
    test.addEventListener("click", function () {
      levelTest(code, levels, testBox, function (chosen) {
        chooseLevel(level, chosen);
        value.levels = chosen;
        level.dispatchEvent(new Event("change", { bubbles: true }));
        toast(t(inPlan ? "level_set_plan" : "level_set", { levels: levelName(chosen) }));
        part.scrollIntoView({ block: "nearest" });
      });
    });
    part.appendChild(test);
    part.test = function () { test.click(); };
    return part;
  }
  // the same words in every language of the plan, or other words in each (plan `together`);
  // a plan of three languages or more may also share them between some of its languages
  // (`number` gives the cards a day of the form, `levels` the levels chosen for a language)
  function wordsChoice(plan, form, number, levels) {
    var was = plan.together || [];
    var wasCodes = (plan.languages || []).map(function (item) { return item.code; });
    var fresh = wasCodes.length < 2;  // there was nothing to choose yet: the same words
    var all = !fresh && wasCodes.every(function (code) { return was.indexOf(code) >= 0; });
    var value = fresh || all ? "same" : was.length >= 2 ? "some" : "other";
    var box = el("div", "words-choice");
    var picked = null, codes = [], active = [];
    var line = el("p", "hint count-line");
    function draw() {
      clear(box);
      box.hidden = codes.length < 2;
      form.classList.toggle("same-words", !box.hidden && value === "same");
      if (value === "some" && codes.length < 3) value = "same";
      var options = [{ value: "same", label: t("words_same") }, { value: "other", label: t("words_other") }];
      if (codes.length >= 3 && !fresh) options.push({ value: "some", label: t("words_some") });
      var choice = segmented(options, value, function (chosen) { value = chosen; draw(); }, "wide");
      choice.setAttribute("aria-label", t("words"));
      var content = add(el("div", "stack tight"), choice);
      if (value === "some") {
        var kept = (picked ? picked.selected() : was).filter(function (code) { return codes.indexOf(code) >= 0; });
        picked = chips(codes.map(function (code) { return { value: code, label: langName(code) }; }), kept);
        content.appendChild(picked);
      }
      var hints = { same: t("words_hint_same"), other: t("words_hint_other"), some: t("words_hint_some") };
      box.appendChild(field(t("words"), content, hints[value]));
      count();
    }
    // how many words a day the number of cards makes when every language gets each of them;
    // languages with other levels share only a part of the words, or none
    function count() {
      var cards = parseInt(number(), 10) || 0;
      var chosen = active.map(function (code) { return levelList(levels(code)); });
      var alike = chosen.every(function (list) { return list.join() === chosen[0].join(); });
      var common = chosen.some(function (list, at) {
        return chosen.slice(at + 1).some(function (other) { return other.some(function (level) { return list.indexOf(level) >= 0; }); });
      });
      line.hidden = box.hidden || value !== "same" || active.length < 2 || !(alike ? cards > 0 : !common);
      if (line.hidden) return;
      line.textContent = alike
        ? t("words_count", { words: Math.max(1, Math.floor(cards / active.length)), languages: active.length })
        : t("words_apart");
    }
    form.addEventListener("change", count);
    return {
      box: box,
      line: line,
      count: count,
      languages: function (learned, planned) { active = learned; codes = planned; draw(); },
      ready: function (now) { return now.length < 2 || value !== "some" || picked.selected().length >= 2; },
      setting: function (now) {
        if (now.length < 2) return "";
        var set = value === "same" ? now : value === "other" ? [] : now.filter(function (code) { return picked.selected().indexOf(code) >= 0; });
        var joined = now.some(function (code) { return wasCodes.indexOf(code) < 0; });
        var before = was.filter(function (code) { return now.indexOf(code) >= 0; });
        if (!joined && set.join(",") === (before.length >= 2 ? before : []).join(",")) return "";
        return "together=" + (set.length === now.length ? "all" : set.join(",") || "none");
      }
    };
  }
  function select(id, options, value) {
    var node = el("select", "input");
    node.id = id;
    options.forEach(function (option) {
      var item = el("option", null, option[1]);
      item.value = option[0];
      if (option[0] === value) item.selected = true;
      node.appendChild(item);
    });
    return node;
  }

  function showSetup() {
    clear(root);
    root.appendChild(skeleton([420]));
    api("GET", "courses").then(function (courses) {
      if (S.tab !== "plan") return;
      clear(root);
      if (!courses || courses.ok === false) { root.appendChild(note("red", "alert", errorText(courses))); return; }
      var installed = courses.languages || {};
      var chosen = [];
      var settings = {};
      var parts = {};
      var box = el("div", "stack");
      var form = el("form", "card raised");
      form.appendChild(el("h2", null, t("setup_title")));
      form.appendChild(el("p", "muted small lead", t("setup_lead")));
      form.appendChild(field(t("base"), baseChoice(BASE, function (code) {
        if (code !== BASE) api("POST", "base", { base: code }).then(function (answer) {
          if (answer && answer.ok) location.reload(); else toast(errorText(answer), true);
        });
      }), t("base_hint")));
      var picks = el("div", "choices");
      var details = el("div", "stack");
      var testBox = el("div");
      function refresh() {
        clear(details);
        chosen.forEach(function (code) {
          var info = installed[code];
          settings[code] = settings[code] || { levels: "", weight: 1 };
          parts[code] = parts[code] || languageSetting(code, info.name, Object.keys(info.levels || {}), settings[code], testBox);
          details.appendChild(parts[code]);
        });
        words.languages(chosen, chosen);
      }
      Object.keys(installed).forEach(function (code) {
        var info = installed[code];
        var choice = el("button", "choice");
        choice.type = "button";
        choice.setAttribute("aria-pressed", "false");
        var name = add(el("span", "name"), dotOf(code), document.createTextNode(info.name));
        var counts = Object.keys(info.levels || {}).map(function (level) { return level.toUpperCase() + " " + info.levels[level]; }).join(" · ");
        var tick = el("span", "tick");
        tick.appendChild(icon("check"));
        add(choice, name, el("span", "info", counts), tick);
        choice.addEventListener("click", function () {
          var at = chosen.indexOf(code);
          if (at >= 0) {
            chosen.splice(at, 1);
            choice.setAttribute("aria-pressed", "false");
          } else if (chosen.length >= 3) {
            toast(t("max_languages", { count: 3 }), true);
            return;
          } else {
            chosen.push(code);
            choice.setAttribute("aria-pressed", "true");
          }
          refresh();
        });
        picks.appendChild(choice);
      });
      form.appendChild(field(t("languages_label"), picks));
      form.appendChild(details);
      form.appendChild(testBox);
      var words = wordsChoice({}, form, function () { return perDay.input.value; }, function (code) { return settings[code].levels; });
      words.box.className += " apart";
      words.box.hidden = true;
      form.appendChild(words.box);
      var perDay = stepper(15, 0, 100, "setup-new", words.count);
      var count = add(field(t("new_per_day"), perDay), words.line);
      words.count();
      count.className += " apart";
      form.appendChild(count);
      var off = dayChips([]);
      form.appendChild(field(t("days_off"), off));
      form.appendChild(btn(t("create"), { variant: "primary", type: "submit", block: true, size: "lg", icon: "eye" }));
      var holder = el("div");
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        if (S.busy) return;
        if (!chosen.length) { toast(t("choose_language"), true); return; }
        var same = form.classList.contains("same-words");
        var languages = chosen.map(function (code) { return code + ":" + settings[code].levels + ":" + (same ? 1 : settings[code].weight); });
        var days = off.selected();
        var wanted = ["days_off=" + (days.join(",") || "none")].concat(words.setting(chosen) || []);
        clear(holder);
        api("POST", "setup", {
          languages: languages,
          new_per_day: Number(perDay.input.value || 15),
          settings: wanted
        }).then(function (preview) {
          holder.appendChild(previewCard(preview, function () { showTab("session"); }));
        });
      });
      box.appendChild(form);
      box.appendChild(holder);
      root.appendChild(box);
    });
  }

  // the placement test: a few words of a level at a time, until the answers decide the level;
  // the engine says after every step what to ask next
  function levelTest(lang, levels, box, onLevel) {
    clear(box);
    var card = el("section", "card test");
    card.appendChild(add(el("div", "card-title"), icon("target"), el("h3", null, t("test_title", { name: langName(lang) }))));
    card.appendChild(el("p", "muted small", t("test_lead")));
    var body = el("div");
    card.appendChild(body);
    box.appendChild(card);
    var given = [];  // every answer of the test: the engine weighs them together
    var from = segmented(levels.map(function (level) { return { value: level, label: level.toUpperCase() }; }), levels[0]);
    body.appendChild(field(t("test_from"), from));
    body.appendChild(btn(t("test_start"), { variant: "primary", block: true, onClick: function () { ask({ level: from.value, skip: 0 }); } }));
    card.scrollIntoView({ block: "nearest" });

    function ask(step) {
      api("GET", "quiz", { lang: lang, levels: step.level, count: step.count, skip: step.skip }).then(function (data) {
        if (!data || data.ok === false) { toast(errorText(data), true); return; }
        clear(body);
        var items = data.items || [];
        body.appendChild(el("h4", "step", t("test_step", { level: step.level.toUpperCase(), from: step.skip + 1, to: step.skip + items.length })));
        var rows = items.map(question);
        var foot = el("div", "stack foot");
        var button = btn(t("test_check"), { variant: "primary", block: true, onClick: function () { check(rows, foot); } });
        foot.appendChild(button);
        body.appendChild(foot);
        rows.forEach(function (row, index) {
          row.input.addEventListener("keydown", function (event) {
            // Enter goes to the next word; it never sends the form of the plan around the test
            if (event.key !== "Enter") return;
            event.preventDefault();
            if (rows[index + 1]) rows[index + 1].input.focus(); else button.focus();
          });
        });
        if (rows[0]) rows[0].input.focus({ preventScroll: true });
        card.scrollIntoView({ block: "start" });
      });
    }
    function question(item) {
      var q = item.question || {};
      var row = el("div", "quiz-item");
      var title = el("div", "ask", q.meaning);
      title.id = "ask-" + item.card;
      if (q.pos) title.appendChild(el("span", "muted", " · " + label("pos", q.pos)));
      if (q.base_form || q.with_article) title.appendChild(el("span", "muted", " · " + c(q.base_form ? (q.with_article ? "base_form_article" : "base_form") : "with_article")));
      row.appendChild(title);
      if (q.sentence) row.appendChild(add(el("div", "muted small"), gapped(q.sentence, lang)));
      var input = el("input", "input");
      input.lang = lang;
      input.setAttribute("aria-labelledby", title.id);
      input.setAttribute("autocapitalize", "none");
      input.setAttribute("autocorrect", "off");
      input.setAttribute("autocomplete", "off");
      input.setAttribute("enterkeyhint", "next");
      input.spellcheck = false;
      input.maxLength = 200;
      row.appendChild(input);
      body.appendChild(row);
      return { card: item.card, row: row, input: input };
    }
    function check(rows, foot) {
      var answers = given.concat(rows.map(function (row) { return { card: row.card, answer: row.input.value }; }));
      api("POST", "quiz", { answers: answers }).then(function (checked) {
        if (!checked || checked.ok === false) { toast(errorText(checked), true); return; }
        given = answers;
        var results = {};
        (checked.results || []).forEach(function (result) { results[result.card] = result; });
        rows.forEach(function (row) { mark(row, results[row.card] || {}); });
        clear(foot);
        Object.keys(checked.levels || {}).forEach(function (code) {
          var info = checked.levels[code];
          var line = el("div", "level");
          line.appendChild(el("span", "name", code.toUpperCase()));
          var meter = el("div", "meter");
          var bar = el("div");
          bar.style.width = percent(info.share);
          meter.style.setProperty("--meter", info.known ? "var(--green-solid)" : "var(--subtle)");
          meter.appendChild(bar);
          add(line, meter, el("span", "num", percent(info.share) + (info.decided ? " · " + t(info.known ? "test_known" : "test_unknown") : "")));
          foot.appendChild(line);
        });
        var next = checked.next;
        if (next) {
          foot.appendChild(btn(t("test_more", { level: next.level.toUpperCase() }), { variant: "primary", block: true, icon: "arrow", onClick: function () { ask(next); } }));
        } else if (checked.suggested_levels) {
          foot.appendChild(note("green", "check", t("test_result", { levels: levelName(checked.suggested_levels) })));
          foot.appendChild(btn(t("use_level"), { variant: "primary", block: true, onClick: function () { clear(box); onLevel(checked.suggested_levels); } }));
        }
        foot.lastChild.scrollIntoView({ block: "nearest" });
      });
    }
    function mark(row, result) {
      row.input.disabled = true;
      var line = el("div", "outcome tone-" + (GRADE_TONE[result.grade] || "red"));
      line.appendChild(icon(GRADE_ICON[result.grade] || "x"));
      if (result.word) line.appendChild(foreign(el("b", null, result.word.word), lang));
      else line.appendChild(el("span", null, t("test_waiting")));
      if (result.errors_pl && result.errors_pl.length && row.input.value.trim()) line.appendChild(el("span", "muted", result.errors_pl.join(", ")));
      row.row.appendChild(line);
    }
  }

  // ---------------------------------------------------------------- the frame

  function render() {
    if (S.tab !== "session") return;
    clear(root);
    settled = Date.now() + SETTLE;
    if (S.phase === "loading") { root.appendChild(skeleton([46, 40, 320])); return; }
    if (S.phase === "failed") { root.appendChild(failedCard()); return; }
    var data = S.data || {};
    var some = data.done || {}, rest = data.left || {};
    // a day off with nothing done has no progress to show
    if (S.phase !== "done" || some.reviews || some["new"] || rest.reviews || rest["new"] || rest.drill) root.appendChild(overview(data));
    if (S.phase === "question" || S.phase === "intro") {
      // why the day is as it is: read before its first card
      var notes = el("div", "stack");
      notes.id = "day-notes";
      root.appendChild(notes);
      if (S.today && !S.answered) fillNotes(notes);
    }
    if (S.phase === "question") root.appendChild(questionCard(S.item));
    else if (S.phase === "intro") root.appendChild(introCard(S.item));
    else if (S.phase === "reveal") root.appendChild(revealCard(S.revealed));
    else if (S.phase === "result") root.appendChild(resultCard(S.result));
    else root.appendChild(doneCards(data));
    var helper = el("p", "helper");
    if (S.phase === "question") {
      var typed = S.item.question && S.item.question.ask !== "meaning";
      var first = showsFirst(S.item);
      add(helper, kbd("↵"), document.createTextNode(t(first ? "keys_answer" : typed ? "keys_check" : "keys_meaning") +
        (typed && !first && S.item.reveal ? " · " + t("keys_show") : "")));
      root.appendChild(helper);
    } else if (S.phase === "reveal") {
      gradesOf(S.revealed).forEach(function (code) { helper.appendChild(kbd(KEYS[code])); });
      helper.appendChild(document.createTextNode(t("keys_grades")));
      root.appendChild(helper);
    }
    // Enter goes on only where going on is safe: never on a grade or on adding words
    var input = document.getElementById("answer");
    if (input) {
      input.focus({ preventScroll: true });
      if (S.again) input.select(); else input.setSelectionRange(input.value.length, input.value.length);
      showInput();
    } else if (S.phase === "result" || S.phase === "intro" || S.phase === "question") {
      var main = root.querySelector(".study .btn.primary");
      if (main) main.focus({ preventScroll: true });
    } else if (S.phase === "reveal") {
      root.querySelector(".grades").focus({ preventScroll: true });
    } else if (document.activeElement && document.activeElement.blur) {
      document.activeElement.blur();
    }
  }
  // on a low screen, or over an open keyboard, the frame shrinks and the answer stays in sight
  function fit() {
    var view = window.visualViewport;
    document.body.classList.toggle("low", (view ? view.height * view.scale : window.innerHeight) < 560);
    showInput();
  }
  function showInput() {
    var input = document.getElementById("answer");
    if (!input || document.activeElement !== input || !document.body.classList.contains("low")) return;
    var field = root.querySelector(".study");
    if (field) input.closest(".answer").scrollIntoView({ block: "nearest" });
  }

  function showTab(tab) {
    S.tab = tab;
    Array.prototype.forEach.call(document.querySelectorAll("#tabs [data-tab]"), function (node) {
      if (node.getAttribute("data-tab") === tab) node.setAttribute("aria-current", "page");
      else node.removeAttribute("aria-current");
    });
    window.scrollTo(0, 0);
    // an error of the screen just left says nothing on this one
    Array.prototype.forEach.call(document.querySelectorAll(".toast.error"), function (node) { node.remove(); });
    if (tab === "session") startSession(S.stage);
    else if (tab === "progress") showProgress();
    else showPlan();
  }

  function frame() {
    var tabs = document.getElementById("tabs");
    tabs.setAttribute("aria-label", t("tabs_label"));
    [["session", t("tab_session"), "layers"], ["progress", t("tab_progress"), "chart"], ["plan", t("tab_plan"), "sliders"]].forEach(function (entry) {
      var node = el("button");
      node.type = "button";
      node.setAttribute("data-tab", entry[0]);
      add(node, icon(entry[2]), el("span", null, entry[1]));
      node.addEventListener("click", function () { if (S.tab !== entry[0] || entry[0] === "session") showTab(entry[0]); });
      tabs.appendChild(node);
    });
    var accountTab = el("a");
    accountTab.href = "/account";
    add(accountTab, icon("user"), el("span", null, t("tab_account")));
    tabs.appendChild(accountTab);
    document.getElementById("who").textContent = LOGIN;
    var avatar = document.getElementById("avatar");
    avatar.textContent = (LOGIN || "?").slice(0, 1).toUpperCase();
    avatar.title = t("tab_account");
    avatar.setAttribute("aria-label", t("tab_account"));
    var foot = document.getElementById("foot");
    foot.appendChild(document.createTextNode("VocabBot " + VERSION + " · "));
    var account = el("a", null, t("tab_account"));
    account.href = "/account";
    foot.appendChild(account);
    foot.appendChild(document.createTextNode(" · "));
    var privacy = el("a", null, t("privacy"));
    privacy.href = "/privacy";
    foot.appendChild(privacy);
  }

  document.addEventListener("click", function (event) {
    var button = event.target && event.target.closest ? event.target.closest("button, a") : null;
    if (!button || button.closest("#toasts")) return;
    // also a link of the footer: on a phone it may come up where the main button was
    if (S.tab === "session" && tooSoon()) { event.preventDefault(); event.stopPropagation(); return; }
    if (root.contains(button) && button.tagName === "BUTTON") S.pressed = button;
  }, true);
  document.addEventListener("keydown", function (event) {
    // a key held down answers once
    if (event.key === "Enter" && event.repeat && !(event.target && event.target.tagName === "TEXTAREA")) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);
  document.addEventListener("keydown", function (event) {
    if (S.tab !== "session" || S.busy || event.repeat || event.ctrlKey || event.metaKey || event.altKey) return;
    var typing = event.target && /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName);
    if (typing) return;
    if (S.phase === "reveal") {
      var grades = gradesOf(S.revealed);
      var code = grades.filter(function (grade) { return KEYS[grade] === event.key; })[0];
      if (code) {
        event.preventDefault();
        grade(S.revealed.card, code, S.revealed.turn, S.ms);
      }
    } else if (event.key === "Enter" && !tooSoon() && !(event.target && event.target.tagName === "BUTTON")) {
      var next = { result: nextCard, intro: learnIt }[S.phase];
      if (S.phase === "question" && (S.item.question.ask === "meaning" || showsFirst(S.item))) next = function () { reveal(S.item); };
      if (next) { event.preventDefault(); next(); }
    }
  });
  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) clock.from = clock.from || Date.now();
    else if (clock.from) { clock.spent += Date.now() - clock.from; clock.from = 0; }
  });
  (window.visualViewport || window).addEventListener("resize", fit);
  window.addEventListener("offline", function () { offline(true); });
  window.addEventListener("online", function () { offline(false); });
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/app/sw.js", { scope: "/app/" }).catch(function () {});
  }
  if (speechAvailable()) window.speechSynthesis.getVoices();
  frame();
  fit();
  showTab("session");
})();
