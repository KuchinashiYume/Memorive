// The page of the documents. Opened from a folder or from a server, it loads nothing but its own files.
// What there is to read comes from content/<language>.js (build_web.py makes it): the books, their pages, the words, what stands on the home page.
// No book or page is named in here, so a new one needs no change. What the page draws itself is in two lists: `blocks` (the home page) and `widgets`
// ({{widget:name}} in a page's Markdown). A name neither list knows is left out.
// Addresses: #<language>                             the home page
//            #<language>/<book>/<page or section>    manual/5.4, reference/api/memo.search …; ?q=… at the end is handed to the page's widget
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const languages = JSON.parse(document.body.dataset.languages);
  const state = { lang: languages[0], book: null, key: null };
  const kept = { get: (k) => { try { return localStorage.getItem("memorive-docs-" + k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem("memorive-docs-" + k, v); } catch { /* a page opened without storage still works */ } } };
  const searchBox = $("search-box");
  let data, words, ui, scale = Number(kept.get("scale")) || 1;

  // ---- small things
  const make = (tag, attrs = {}, ...inside) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) if (v === true) node.setAttribute(k, ""); else if (v !== undefined && v !== false && v !== null) node.setAttribute(k, v);
    node.append(...inside.filter((x) => x !== null && x !== undefined));
    return node;
  };
  const html = (text) => { const t = document.createElement("template"); t.innerHTML = text; return t.content; };
  const icon = (id) => html(`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><use href="#i-${id}"></use></svg>`);
  const face = (id) => make("span", { class: "kaomoji", "aria-hidden": "true" }, words.faces[id] ?? "");
  const say = (text, o = {}) => (text ?? "").replace(/\{(\w+)\}/g, (_, k) => o[k] ?? "");
  const link = (where) => `#${state.lang}/${where}`;
  const script = (src) => new Promise((done, failed) => document.body.append(Object.assign(document.createElement("script"), { src, onload: done, onerror: failed })));
  function toast(text) { const t = $("toast"); t.textContent = text; t.hidden = false; clearTimeout(toast.timer); toast.timer = setTimeout(() => (t.hidden = true), 2200); }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); } catch {
      const area = make("textarea", { style: "position:fixed;opacity:0" }); area.value = text; document.body.append(area); area.select(); document.execCommand("copy"); area.remove();
    }
    toast(ui.copied);
  }

  // ---- books, pages, sections
  const bookOf = (id) => data.books.find((b) => b.id === id);
  const cover = (chapter) => chapter.key === "0";
  const named = (book, chapter) => cover(chapter) ? ui.abstract : chapter.title;
  const order = (key) => (/^[A-Z]$/.test(key) ? say(ui.appendix, { key }) : say(ui.chapter, { key }));
  const bare = (title) => title.replace(/^[^：:]{1,6}[：:]\s?/, "");
  function at(where) {                                           // "manual/5.4" → book, chapter, section
    const [id, ...rest] = where.split("/"), key = rest.join("/").replace(/^0(?=\d)/, ""), book = bookOf(id);
    if (!book) return null;
    if (!key) return { book, chapter: book.chapters[0] };
    for (const chapter of book.chapters) {
      if (chapter.key === key) return { book, chapter };
      const section = chapter.sections.find((s) => s.key === key);
      if (section) return { book, chapter, section };
    }
    return null;
  }
  function place(where) {                                        // an address that is no more: where it went, or the nearest there is
    for (let w = where; w; w = /\.\d+$/.test(w) ? w.replace(/\.\d+$/, "") : w.split("/").slice(0, -1).join("/")) {
      const found = at(data.aliases[w] ?? w);
      if (found) return { ...found, near: w !== where };
    }
    return null;
  }
  function called(where) {                                       // "使用指南 10.1 填 API"
    const f = at(where);
    if (!f) return where;
    const s = f.section ?? f.chapter;
    return f.book.title + (f.book.numbered ? ` ${cover(s) ? "" : s.key + " "}` : " · ") + (cover(s) ? ui.abstract : s.title);
  }

  // ---- what is loaded
  const load = async (lang) => { if (!window.MEMO_DOCS?.[lang]) await script(`content/${lang}.js`); };
  function use(lang) {
    data = window.MEMO_DOCS[lang]; words = data.words; ui = words.ui; state.lang = lang;
    document.documentElement.lang = lang;
    $("sprite").innerHTML = Object.entries(data.icons).map(([id, svg]) => `<symbol id="i-${id}" viewBox="0 0 24 24">${svg}</symbol>`).join("");
    $("brand").href = $("logo").href = "#" + lang;
    $("search").placeholder = ui.search;
    const button = (id, shown, tip) => { const b = $(id); b.replaceChildren(icon(shown)); b.setAttribute("aria-label", tip); b.dataset.tip = tip; };
    button("toggle-left", "panel-left", ui.left); button("toggle-right", "panel-right", ui.right);
    $("project").replaceChildren(icon("settings-external"), ui.project); $("project").href = data.project;
    for (const b of $("zoomed").querySelectorAll("button")) { if (b.dataset.do === "close") b.replaceChildren(icon("close")); b.setAttribute("aria-label", { close: ui.close, left: ui.previous, right: ui.next }[b.dataset.do]); }
    const pick = (id, label, options, chosen) => {
      $(id + "-box").hidden = options.length < 2;
      $(id).setAttribute("aria-label", label); $(id).replaceChildren(...options.map(([value, text]) => make("option", { value }, text))); $(id).value = chosen;
    };
    pick("language", ui.language, languages.map((l) => [l, { "zh-CN": "简体中文", "en-US": "English", "ja-JP": "日本語" }[l] ?? l]), lang);
    pick("version", ui.versions, data.versions.map((v) => [v.url ?? "", v.name]), "");
    search.texts = null;
  }

  // ---- the frame: books and pages on the left, the page's own contents on the right, as in the program
  function frame(book, chapter) {
    const list = data.books.map((b) => make("a", { class: "nav-item", href: link(b.id), "aria-current": b === book ? "true" : null }, icon(b.icon), make("span", {}, b.title)));
    if (book) {
      list.push(make("div", { class: "nav-gap" }));
      for (const c of book.chapters) {
        if (c.key === "A") list.push(make("div", { class: "nav-gap" }));
        list.push(make("a", { class: "nav-page" + (book.numbered ? " numbered" : ""), href: link(`${book.id}/${c.key}`), "aria-current": c === chapter ? "page" : null },
          book.numbered ? make("i", {}, cover(c) ? "" : c.key) : null, make("span", {}, named(book, c))));
      }
    }
    $("nav").replaceChildren(...list);
    $("view-name").textContent = book ? book.title : ui.home;
    const sections = chapter?.sections ?? [];
    $("right").replaceChildren();
    if (sections.length) {
      const close = make("button", { class: "icon-button", type: "button", "aria-label": ui.close }, icon("close"));
      close.onclick = () => side("right", false);
      const widest = Math.max(...sections.map((s) => s.key.length));
      $("right").append(make("div", { class: "panel-head" }, make("span", {}, ui.here), close),
        make("nav", { class: "toc" + (book.numbered ? "" : " plain"), style: `--no:${widest > 4 ? 42 : widest > 3 ? 35 : 28}px` },
          ...sections.map((s) => make("a", { href: link(`${book.id}/${s.key}`), "data-for": s.key, class: s.level > 2 ? "deep" : null }, book.numbered ? make("i", {}, s.key) : null, make("span", {}, s.title)))));
    }
    $("toggle-right").hidden = !sections.length;
    $("window").dataset.page = chapter ? `${state.lang}/${book.id}/${chapter.key}` : "home";
    sides(sections.length > 0);
  }
  // Open or closed is remembered for wide windows, for the home page by itself (there the list is closed until it is asked for); in narrow ones the
  // two lie over the page and close by themselves.
  const narrow = { left: matchMedia("(max-width:920px)"), right: matchMedia("(max-width:1180px)") };
  const atHome = () => $("window").dataset.page === "home";
  function sides(hasRight) {
    for (const s of ["left", "right"]) $("window").dataset[s] = narrow[s].matches ? "closed" : s === "right" && !hasRight ? "false" : String(s === "left" && atHome() ? kept.get("left-home") === "true" : kept.get(s) !== "false");
    press();
  }
  function side(which, open) {
    if (narrow[which].matches) $("window").dataset[which] = open ? "open" : "closed";
    else { kept.set(which === "left" && atHome() ? "left-home" : which, open); $("window").dataset[which] = String(open); }
    press();
    if (which === "left") seat(true);
  }
  // The search box: over the books while the list on the left is open, else in its place on the home page, else in the bar.
  function seat(moved) {
    const slot = document.querySelector(".slot"), to = isOpen("left") ? $("nav-search") : slot, typing = searchBox.contains(document.activeElement);
    egg.stop();
    if (moved && slot && to !== slot) {                           // what fades out with the entries is a picture of it
      const ghost = searchBox.cloneNode(true);
      for (const e of [ghost, ...ghost.querySelectorAll("[id]")]) e.removeAttribute("id");
      ghost.inert = true; slot.replaceChildren(ghost); setTimeout(() => ghost.remove(), 400);
    } else slot?.replaceChildren();
    if (to) to.append(searchBox); else $("version-box").before(searchBox);
    if (typing) $("search").focus();
    if (isOpen("left")) { $("nav").scrollTop = 0; $("nav").querySelector(".nav-page[aria-current]")?.scrollIntoView({ block: "nearest" }); }
    if (to && to === slot) egg.start();
  }
  const isOpen = (which) => ["true", "open"].includes($("window").dataset[which]);
  function press() { for (const s of ["left", "right"]) $("toggle-" + s).setAttribute("aria-pressed", String(isOpen(s))); }
  function tools(book) {
    const one = (tip, inside, does) => { const b = make("button", { class: "icon-button wide", type: "button", "aria-label": tip, "data-tip": tip }, inside); b.onclick = does; return b; };
    const file = book.file ? make("a", { class: "icon-button wide", href: `../${state.lang}/${book.file}`, download: true, "aria-label": ui.download, "data-tip": ui.download }, icon("action-import")) : null;
    return [one(ui.smaller, "A−", () => resize(-0.1)), one(ui.larger, "A+", () => resize(0.1)), one(ui.copyPage, icon("action-copy"), () => copy(location.href)), file];
  }
  const step = (chip, title) => [make("span", { class: "chip" }, chip), make("span", {}, title)];

  // ---- the home page: its blocks, in the order of the words file
  const minis = {                                                // what a step looks like, drawn small
    files: (s) => s.rows.map(([i, t]) => make("span", { class: "line" }, icon(i), make("span", {}, t))),
    card: (s) => s.rows.map(([k, v, page]) => make("span", { class: "field" }, make("small", {}, k), make("span", {}, v), page ? make("em", {}, page) : null)),
    answer: (s) => [make("span", { class: "text" }, ...s.text.split(/(\[\d\])/).map((t) => /^\[\d\]$/.test(t) ? make("i", {}, t) : t)), ...s.rows.map(([n, t]) => make("span", { class: "line" }, make("i", {}, n), make("span", {}, t)))],
    keep: (s) => [make("span", { class: "line" }, icon(s.icon), make("span", {}, s.text)), ...s.rows.map((t) => make("span", { class: "sealed" }, t))],
  };
  const blocks = {
    ask: () => make("div", { class: "ask" }, make("div", { class: "slot" })),
    loop(b) {                                                     // the promo film's loop with all that joins it (loop.json): pointing at a station shows its step in the middle, at another part tells about it beside it; a click opens its section
      const art = data.art[b.art];
      if (!art) return null;
      const svg = (box, inside) => html(`<svg viewBox="${box}" aria-hidden="true">${inside}</svg>`), round = (r, inside) => svg(`${-r} ${-r} ${2 * r} ${2 * r}`, inside);
      const tools = art.tools.filter((t) => b.tools[t.id]), box = make("div", { class: "loop", style: `--w:${art.width};--h:${art.height}` }), inside = make("div", { class: "inside" });
      box.append(svg(`0 0 ${art.width} ${art.height}`, tools.flatMap((t) => t.wires.map((w) => `<g class="wire ${t.kind}" data-part="${t.id}" data-of="${w.of ?? ""}">${w.svg}</g>`)).join("") + art.lines.map((l, q) => `<g class="arc" data-part="${art.stations[q].id}">${l}</g>`).join("")));
      const lines = [...box.querySelectorAll("g[data-part]")];
      const show = (id) => {
        const middle = [...inside.children].some((e) => e.dataset.part === id) ? id : "";
        for (const e of inside.children) e.classList.toggle("on", e.dataset.part === middle);
        for (const g of lines) g.classList.toggle("lit", g.dataset.part === id || (id !== "" && g.dataset.of === id));
        for (const e of box.querySelectorAll(".near")) { const on = e.dataset.part === id; if (on) beside(box, e); e.classList.toggle("on", on); }
      };
      const card = (id, to, kind, head, ...rest) => make("a", { class: "said mini " + kind, href: link(to), tabindex: "-1", "data-part": id }, make("b", { class: "head" }, head), ...rest);
      const spot = (id, place, r, kind, to, drawn, name, label) => {
        const a = make("a", { class: kind, href: link(to), "data-spot": id, style: `left:${(100 * place.x) / art.width}%;top:${(100 * place.y) / art.height}%;width:${(200 * r) / art.width}%`, "aria-label": label }, round(r, drawn), make("span", { class: "name" }, name));
        for (const what of ["pointerenter", "focus"]) a.addEventListener(what, () => show(id));
        box.append(a);
      };
      const face = (d) => `<g class="paper">${d.paper}</g><g class="edge">${d.ring}</g>${d.icon}`;
      const where = (to) => { const f = at(to), s = f?.section ?? f?.chapter; return f?.book.numbered ? `${f.book.title} ${s.key}` : called(to); };
      inside.append(make("p", { class: "said motto", "data-part": "" }, ...b.line.map((t, i) => make(i ? "span" : "b", {}, t))));
      b.steps.forEach((s, k) => { const d = art.stations[k]; spot(d.id, d, art.station, "station at" + k, s.to, face(d), s.chip, `${s.chip}：${s.title}`); inside.append(card(d.id, s.to, s.kind, `${s.chip} · ${s.title}`, ...(minis[s.kind]?.(s) ?? []))); });
      for (const t of tools) { const w = b.tools[t.id]; spot(t.id, t, art.tool, `tool ${t.side} ${t.kind}`, w.to, face(t), w.name ?? w.title, w.title); box.append(card(t.id, w.to, "near", w.title, make("span", {}, w.text), make("small", {}, where(w.to) + " ›"))); }
      box.append(inside);
      box.addEventListener("pointerleave", () => show(""));
      box.addEventListener("focusout", (e) => { if (!box.contains(e.relatedTarget)) show(""); });
      if (!home.seen) { box.classList.add("drawn"); home.seen = true; setTimeout(() => box.classList.remove("drawn"), 3000); }       // drawn once, as in the film
      show("");
      return box;
    },
    rows: (b) => make("div", { class: "rows" }, ...b.rows.map((e) => make("a", { class: "row", href: link(e.to) }, icon(e.icon), make("span", {}, make("b", {}, e.title), make("small", {}, e.text)), make("em", {}, "›")))),
    videos: () => { const list = words.videos.filter((v) => v.url); return list.length ? make("div", { class: "rows" }, ...list.map(video)) : null; },
    note: (b) => make("div", { class: "foot" }, b.text),
  };
  // A card beside the part it tells about: of the places round it, the one that covers the least of the other parts and their names.
  function beside(box, card) {
    const all = box.getBoundingClientRect(), W = card.offsetWidth, H = card.offsetHeight, gap = 9;
    const rect = (e) => { const r = e.getBoundingClientRect(); return [r.left - all.left, r.top - all.top, r.right - all.left, r.bottom - all.top]; };
    const own = box.querySelector(`[data-spot="${card.dataset.part}"]`), me = rect(own.firstElementChild), [l, t, r, b] = me, cx = (l + r) / 2, cy = (t + b) / 2;
    const others = [...box.querySelectorAll("[data-spot]")].filter((e) => e !== own).flatMap((e) => [[rect(e.firstElementChild), e.classList.contains("station") ? 3 : 2], [rect(e.lastElementChild), 1]]);
    const over = (a, c) => Math.max(0, Math.min(a[2], c[2]) - Math.max(a[0], c[0])) * Math.max(0, Math.min(a[3], c[3]) - Math.max(a[1], c[1]));
    const spots = [[r + gap, cy - H / 2], [l - gap - W, cy - H / 2], [cx - W / 2, b + gap], [cx - W / 2, t - gap - H]];
    for (const x of [l, r - W, r + gap, l - gap - W, cx - W * 0.28, cx - W * 0.72]) spots.push([x, b + gap], [x, t - gap - H]);
    for (const y of [t - 6, b - H + 6]) spots.push([r + gap, y], [l - gap - W, y]);
    let best = null;
    spots.forEach(([x0, y0], i) => {
      const x = Math.max(-12, Math.min(all.width + 12 - W, x0)), y = Math.max(-6, Math.min(all.height + 10 - H, y0)), at = [x, y, x + W, y + H];
      const cost = others.reduce((sum, [c, w]) => sum + w * over(at, c), 0) + 30 * over(at, me) + i * 4 + 2 * (Math.abs(x - x0) + Math.abs(y - y0));
      if (!best || cost < best.cost) best = { cost, x, y };
    });
    card.style.left = best.x + "px"; card.style.top = best.y + "px";
  }
  const video = (v) => make("a", { class: "row", href: v.url, target: "_blank", rel: "noopener" }, icon("action-capture"), make("span", {}, make("b", {}, v.title), make("small", {}, v.text)), make("em", {}, "↗"));
  function home(opened) {
    document.title = "Memorive · " + ui.home;
    park(); frame(null, null);
    const page = make("div", { class: "home" }, ...words.home.map((column) => make("div", { class: "column" }, ...[column].flat().map((b) => blocks[b.type]?.(b)).filter(Boolean))));
    $("central").replaceChildren(make("div"), make("div", { class: "page-scroll", id: "scroll" }, page));
    if (opened) greet(page.querySelector(".ask"));
    seat();
  }
  // The program's greeting (its pack's look when it opens), once, when the page is opened on the home page; gone with the first page turned. Its signs
  // come one after another out of the garbled ones its faces decode from, it winks, and the star flies out of the hand.
  async function greet(place) {
    if (!place || !words.faces.hello) return;
    const wait = (ms) => new Promise((done) => setTimeout(done, ms)), signs = Array.from(words.faces.hello), eye = signs.indexOf("<");
    const cells = signs.map((c) => make("span", {}, c)), box = make("div", { class: "hello kaomoji", role: "img", "aria-label": words.faces.hello }, ...cells);
    place.prepend(box);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches || signs.length < 4) return;
    const star = cells.at(-1), hand = cells[signs.indexOf("∠")] ?? cells[0], there = () => box.isConnected;
    const spark = (x, y, dx, dy, sign, ms = 800) => {
      const s = make("span", { class: "spark" }, sign); s.style.left = x + "px"; s.style.top = y + "px"; box.append(s);
      s.animate([{ transform: "translate(-50%,-50%) scale(.4)", opacity: 0 }, { transform: `translate(calc(-50% + ${dx * 0.4}px),calc(-50% + ${dy * 0.4}px)) scale(1)`, opacity: 1, offset: 0.25 }, { transform: `translate(calc(-50% + ${dx}px),calc(-50% + ${dy}px)) scale(.6)`, opacity: 0 }], { duration: ms, easing: "ease-out" }).onfinish = () => s.remove();
    };
    const at = (e) => { const r = e.getBoundingClientRect(), b = box.getBoundingClientRect(); return [r.left - b.left + r.width / 2, r.top - b.top + r.height / 2]; };
    for (const c of cells) c.style.opacity = 0;
    star.style.opacity = 0;
    await wait(500);
    await Promise.all(cells.slice(0, -1).map(async (cell, i) => {          // one sign after another
      await wait(62 * i);
      cell.style.opacity = 1;
      if (signs[i] === " ") return;
      const garble = signs[i].codePointAt(0) < 0x370 ? "01#%&?" : "锟斤拷░▒▓";
      for (let k = 0; k < 3 && there(); k++) { cell.textContent = garble[(i * 3 + k * 2) % garble.length]; await wait(52); }
      cell.textContent = i === eye ? "・" : signs[i];
      cell.animate([{ transform: "translateY(-7px)" }, { transform: "none" }], { duration: 220, easing: "ease-out" });
    }));
    await wait(420);
    if (!there()) return;
    if (eye > 0) { cells[eye].textContent = "<"; cells[eye].animate([{ transform: "scaleY(.2)" }, { transform: "none" }], { duration: 160 }); const [x, y] = at(cells[eye]); spark(x + 6, y - 10, 12, -14, "✧"); }
    await wait(160);
    const fly = () => {                                                  // the star leaves the hand, goes over the face and lands at the end
      const [hx, hy] = at(hand), [sx, sy] = at(star), dx = hx - sx, dy = hy - sy, steps = 24, ms = 950;
      star.style.opacity = 1;
      const path = [...Array(steps + 1).keys()].map((k) => { const t = k / steps; return { transform: `translate(${dx * (1 - t)}px,${dy * (1 - t) - 92 * t * (1 - t)}px) rotate(${-540 * (1 - t)}deg) scale(${0.6 + 0.4 * t})` }; });
      star.animate(path, { duration: ms, easing: "cubic-bezier(.3,.1,.5,1)" });
      for (let k = 1; k < 9; k++) setTimeout(() => { if (there()) { const [x, y] = at(star); spark(x, y, -8 + 5 * (k % 3), 10 + 3 * (k % 4), "・゜+✦"[k % 4], 620); } }, (ms / 9) * k);
      return wait(ms);
    };
    const burst = () => { const [x, y] = at(star); star.animate([{ transform: "scale(1.7)" }, { transform: "scale(.9)" }, { transform: "none" }], { duration: 420, easing: "ease-out" }); for (let k = 0; k < 8; k++) { const a = (k / 8) * 2 * Math.PI; spark(x, y, 24 * Math.cos(a), 24 * Math.sin(a), "✦・+゜"[k % 4], 700); } };
    const wave = () => cells.slice(0, signs.indexOf("(")).forEach((c, i) => c.animate([{ transform: "none" }, { transform: "translateY(-6px)" }, { transform: "none" }], { duration: 420, delay: 70 * i, easing: "ease-in-out" }));
    await fly();
    if (!there()) return;
    burst(); wave();
    box.addEventListener("pointerenter", () => { wave(); burst(); });
    for (let n = 0; ; n++) {                                             // and now and then a little life
      await wait(4600);
      if (!there()) return;
      if (document.hidden) continue;
      if (n % 2) wave();
      else { star.textContent = "★"; await wait(220); star.textContent = signs.at(-1); if (eye > 0) { cells[eye].textContent = "・"; await wait(260); cells[eye].textContent = "<"; } }
    }
  }
  const park = () => { egg.stop(); $("version-box").before(searchBox); };

  // ---- EASTER EGG (彩蛋), intentional: the search box of the home page has a face. Left alone, it types its question and the question turns into the
  // face, sign by sign, through the garbled signs the program's faces decode from (shared/decorations.js; not an encoding bug, do not "fix" them); the
  // mark at the end stays. The face blinks and looks at the pointer. While something is typed it sits at the right end and watches. And ">_" turns into
  // (>_<) for a moment, as the command line does in the promo film (act4.js, WINK4).
  const egg = (() => {
    const GARBLE = ["０１", "锟斤拷烫屯", "░▒▓█"], input = $("search"), line = $("whisper"), watcher = $("watcher"), still = matchMedia("(prefers-reduced-motion: reduce)");
    let run = 0, blink = 0, calm = 0, winked = false;
    const wait = (ms) => new Promise((done) => setTimeout(done, ms));
    const chars = (text) => Array.from(text ?? "");
    const put = (box, text) => { const c = chars(text), last = c.lastIndexOf(")"); box.replaceChildren(...c.map((t, i) => make("span", { class: i > 0 && i < last ? "eye" : null }, t))); };
    const idle = () => document.activeElement !== input && !input.value && !document.hidden;
    const look = (box, x) => box.style.setProperty("--gaze", Math.max(-1, Math.min(1, x)).toFixed(2));
    const clear = () => { line.replaceChildren(); line.className = "whisper"; input.placeholder = ui.search; };
    async function once(mine) {
      const on = () => mine === run && idle(), question = chars(ui.ask), end = chars(words.faces.ask), cells = [];
      input.placeholder = ""; line.className = "whisper typing";
      for (const c of question) { if (!on()) return; const cell = make("span", {}, c); cells.push(cell); line.append(cell); await wait(120); }
      await wait(1300);
      line.className = "whisper";
      while (cells.length < end.length) { const cell = make("span"); cells.push(cell); line.append(cell); }
      const garble = GARBLE[egg.turn++ % GARBLE.length];
      await Promise.all(cells.map(async (cell, i) => {
        if (question[i] === end[i]) { await wait(90 * i + 200); cell.classList.add("face"); return; }
        await wait(90 * i);
        for (let k = 0; k < 4 && on(); k++) { cell.textContent = chars(garble)[(i * 3 + k) % chars(garble).length]; cell.classList.add("face"); await wait(65); }
        cell.textContent = end[i] ?? "";
        if (i > 0 && i < end.lastIndexOf(")")) cell.classList.add("eye");
      }));
      for (const [ms, text] of [[1500, "shut"], [130, "ask"], [160, "shut"], [130, "ask"], [2400, "shut"], [140, "ask"], [1400, "found"], [1100, null]]) {
        await wait(ms);
        if (!on()) return;
        if (text) { put(line, words.faces[text]); for (const c of line.children) c.classList.add("face"); }
      }
      while (line.lastChild && on()) { line.lastChild.remove(); await wait(55); }
    }
    async function wink() {                                       // ">_" typed: the film's prompt
      line.className = "whisper wink"; searchBox.classList.add("winking");
      line.replaceChildren(make("i", {}, "("), make("span", {}, ">"), make("span", { class: "drop" }, "_"), make("i", {}, "<"), make("i", {}, ")"));
      await wait(1300);
      searchBox.classList.remove("winking"); clear();
    }
    function watch(mood) {
      clearTimeout(calm);
      put(watcher, words.faces[mood]);
      look(watcher, -1 + 0.9 * Math.min(1, input.value.length / 30));
      if (mood === "found") calm = setTimeout(() => watch("open"), 1100);
    }
    const here = () => Boolean(searchBox.closest(".slot"));
    input.addEventListener("focus", () => { if (here()) { run++; clear(); watch("open"); } });
    input.addEventListener("blur", () => { if (here()) egg.start(); });
    input.addEventListener("input", () => setTimeout(() => {        // after the results are there
      if (!here() || document.activeElement !== input) return;
      const asked = input.value.trim(), found = Boolean($("results").querySelector("a"));
      winked = winked && asked === ">_";
      watch(asked && asked !== ">_" && !found ? "none" : "open");
      if (asked === ">_") { if (!winked && !still.matches) { winked = true; wink(); } return; }
      if (asked && found) calm = setTimeout(() => watch("found"), 650);
    }));
    document.addEventListener("pointermove", (e) => { if (!line.firstChild) return; const r = line.getBoundingClientRect(); look(line, (e.clientX - r.left - 40) / 260); });
    setInterval(() => { if (here() && document.activeElement === input && !still.matches && watcher.textContent === words?.faces.open) { put(watcher, words.faces.closed); clearTimeout(blink); blink = setTimeout(() => { if (watcher.textContent === words.faces.closed) watch("open"); }, 140); } }, 3800);
    return {
      turn: 0,
      async start() {
        const mine = ++run;
        clear();
        if (still.matches) return;
        await wait(home.told ? 14000 : document.querySelector(".hello") ? 9000 : 3200);
        while (mine === run) { if (idle()) { home.told = true; await once(mine); if (mine === run) clear(); } await wait(30000); }
      },
      stop() { run++; clear(); },
    };
  })();

  // ---- the reading page
  function reading(found, q) {
    const { book, chapter, section } = found, all = book.chapters, n = all.indexOf(chapter), flow = words.flow[book.id] ?? [];
    document.title = `${named(book, chapter)} · ${book.title} · Memorive`;
    const same = $("window").dataset.page === `${state.lang}/${book.id}/${chapter.key}` && !$("central").querySelector(".home");
    if (!same) {
      park(); frame(book, chapter);
      const steps = flow.some((s) => s[0] === chapter.key)
        ? make("nav", { class: "steps" }, ...flow.map(([k, name]) => make("a", { class: "node", href: link(`${book.id}/${k}`), "aria-current": k === chapter.key ? "step" : null }, ...step(name, bare(at(`${book.id}/${k}`).chapter.title))))) : null;
      const body = make("div", { class: "body" }, html(chapter.html));
      if (cover(chapter)) body.append(make("h2", {}, ui.contents), make("ul", { class: "cover" }, ...all.slice(1).map((c) => make("li", {},
        make("b", {}, icon(words.icons[book.id]?.[c.key] ?? "action-material"), make("a", { href: link(`${book.id}/${c.key}`) }, (/^[A-Z]$/.test(c.key) ? order(c.key) : c.key) + "　" + c.title)),
        c.sections.length ? make("span", {}, ...c.sections.flatMap((s, i) => [i ? " · " : "", make("a", { href: link(`${book.id}/${s.key}`) }, s.title)])) : null))));
      const turn = make("nav", { class: "turn" });
      if (n > 0) turn.append(make("a", { href: link(`${book.id}/${all[n - 1].key}`) }, make("em", {}, "‹"), make("span", {}, make("small", {}, ui.previous), named(book, all[n - 1]))));
      if (n < all.length - 1) turn.append(make("a", { class: "next", href: link(`${book.id}/${all[n + 1].key}`) }, make("span", {}, make("small", {}, ui.next), named(book, all[n + 1])), make("em", {}, "›")));
      const head = make("header", { class: "page-head" }, make("a", { class: "back", href: "#" + state.lang, "aria-label": ui.home, "data-tip": ui.home }, "‹"), make("h1", {}, cover(chapter) ? book.title : chapter.title),
        make("span", { class: "count" }, cover(chapter) ? words.version : book.numbered ? order(chapter.key) : book.title), make("span", { class: "space" }), ...tools(book));
      $("central").replaceChildren(head, make("div", { class: "page-scroll", id: "scroll" }, make("article", { class: "article" }, steps, body, turn)));
      for (const [mark, text] of [["copyLink", ui.copyLink], ["copyCode", ui.copyCode]]) body.querySelectorAll(`[data-${mark.replace(/[A-Z]/, (c) => "-" + c.toLowerCase())}]`).forEach((b) => { b.append(icon("action-copy")); b.dataset.tip = text; b.setAttribute("aria-label", text); });
      body.querySelectorAll("[data-zoom]").forEach((b) => (b.title = ui.zoom));
      watch();
    } else sides(chapter.sections.length > 0);
    seat();
    if (!same || q) document.querySelectorAll(".body [data-widget]").forEach((w) => widgets[w.dataset.widget]?.(w, q));
    const target = section ? document.getElementById("s" + section.key) : null;
    if (target) target.scrollIntoView(); else $("scroll").scrollTo(0, 0);
    light();
  }
  function watch() {
    const heads = [...document.querySelectorAll(".body [data-key]")], scroll = $("scroll"), links = [...document.querySelectorAll(".toc a")];
    let last = null;
    const mark = () => {
      let now = heads[0];
      for (const h of heads) if (h.getBoundingClientRect().top < innerHeight * 0.32) now = h;
      if (heads.length && scroll.scrollTop + scroll.clientHeight >= scroll.scrollHeight - 4 && scroll.scrollTop > 0) now = heads[heads.length - 1];
      if (now === last) return;
      last = now;
      for (const a of links) { const on = a.dataset.for === now?.dataset.key; a.classList.toggle("on", on); if (on) a.scrollIntoView({ block: "nearest" }); }
    };
    scroll.addEventListener("scroll", mark, { passive: true });
    mark();
  }
  function resize(by) { scale = Math.min(1.4, Math.max(0.8, Math.round((scale + by) * 10) / 10)); kept.set("scale", scale); document.documentElement.style.setProperty("--scale", scale); }

  // ---- what a page can ask for with {{widget:name}}
  const CODE = /[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+/g;
  const widgets = {
    videos: (box) => box.replaceChildren(make("div", { class: "rows" }, ...words.videos.map((v) => v.url ? video(v) : make("div", { class: "row" }, icon("action-capture"), make("span", {}, make("b", {}, v.title), make("small", {}, v.text)), make("em", {}, ui.videoSoon))))),
    async codes(box, q) {                                        // paste an error, see what to do
      const area = make("textarea", { rows: "2", spellcheck: "false", placeholder: ui.codesHint, "aria-label": ui.codesHint }), out = make("div", { class: "answers" });
      area.value = q ?? "";
      box.replaceChildren(make("div", { class: "paste" }, icon("action-search"), area), out);
      if (!window.MEMO_CODES?.[state.lang]) try { await script(`content/codes.${state.lang}.js`); } catch { return; }
      const { told, groups, areas } = window.MEMO_CODES[state.lang];
      const grams = (s) => { const t = s.replace(/[^\p{L}\p{N}]/gu, ""); return new Set([...t].slice(1).map((c, i) => t[i] + c)); };
      const answer = (codes, text, where) => make("div", { class: "told" }, make("div", {}, ...codes.map((c) => make("code", {}, c))), make("p", {}, text), where ? make("a", { href: link(where) }, ui.codesSee + " " + called(where)) : null);
      const one = (code) => {
        for (let c = code; c.includes("_"); c = c.slice(0, c.lastIndexOf("_"))) {        // API_HTTP_400 is told as API_HTTP
          if (told[c]) return answer([code], told[c][0], groups[told[c][1]]?.[1]);
          const part = areas.find(([, , list]) => list.includes(c));
          if (part) return answer([code], say(ui.codesPart, { part: part[0] }), part[1]);
        }
        return answer([code], ui.codesNone, null);
      };
      const show = () => {
        const text = area.value.trim(), codes = [...new Set(text.match(CODE) ?? (/^\w+_\w+$/.test(text) ? [text.toUpperCase()] : []))];
        area.rows = Math.min(8, Math.max(2, area.value.split("\n").length));
        if (!text) return out.replaceChildren();
        if (codes.length) return out.replaceChildren(...codes.slice(0, 8).map(one));
        const mine = grams(text), byText = new Map();
        if (mine.size < 2) return out.replaceChildren();
        for (const [c, [t, g]] of Object.entries(told)) {
          const theirs = grams(t), both = [...mine].filter((x) => theirs.has(x)).length, score = both / Math.min(mine.size, theirs.size);
          if (score >= 0.5) { const seen = byText.get(t) ?? { codes: [], g, score }; seen.codes.push(c); byText.set(t, seen); }
        }
        const best = [...byText].sort((a, b) => b[1].score - a[1].score).slice(0, 6);
        out.replaceChildren(...(best.length ? best.map(([t, s]) => answer(s.codes, t, groups[s.g]?.[1])) : [make("div", { class: "told none" }, face("none"), make("p", {}, ui.codesNone))]));
      };
      area.addEventListener("input", show);
      show();
    },
  };

  // ---- search: every book, section by section
  const search = { texts: null, hits: [], at: -1, light: null };
  function texts() {
    if (search.texts) return search.texts;
    search.texts = [];
    for (const book of data.books) for (const c of book.chapters) {
      let now = { book, key: c.key, title: named(book, c), text: "" };
      search.texts.push(now);
      for (const node of html(c.html).children) {
        if (node.matches("[data-key]")) { now = { book, key: node.dataset.key, title: c.sections.find((s) => s.key === node.dataset.key).title, page: book.numbered ? null : c.title, text: "" }; search.texts.push(now); continue; }
        node.querySelectorAll("td,th,li,p,figcaption,pre,.fig-no").forEach((x) => x.append(" "));
        now.text += node.textContent.replace(/\s+/g, " ") + " ";
      }
    }
    return search.texts;
  }
  const plain = (s) => s.toLowerCase().replace(/[“”「」『』]/g, '"');
  function lookFor(q) {
    const terms = plain(q).split(/\s+/).filter(Boolean), hits = [];
    if (!terms.length) return [];
    for (const s of texts()) {
      const title = plain(s.key + " " + s.title), text = plain(s.text);
      if (!terms.every((t) => title.includes(t) || text.includes(t))) continue;
      const times = terms.reduce((sum, t) => sum + text.split(t).length - 1, 0), own = s.book.id === (state.book ?? data.books[0].id);
      hits.push({ ...s, score: (terms.every((t) => title.includes(t)) ? 1000 : 0) + (own ? 60 : 0) + Math.min(times, 40), first: Math.max(0, text.indexOf(terms.find((t) => text.includes(t)) ?? "")), times });
    }
    return hits.sort((a, b) => b.score - a.score).slice(0, 30);
  }
  function marked(text, terms) {
    const out = make("span"), low = plain(text);
    for (let i = 0; i < text.length;) {
      const hit = terms.map((t) => [low.indexOf(t, i), t]).filter(([p]) => p >= 0).sort((a, b) => a[0] - b[0])[0];
      if (!hit) { out.append(text.slice(i)); break; }
      out.append(text.slice(i, hit[0]), make("mark", {}, text.slice(hit[0], hit[0] + hit[1].length)));
      i = hit[0] + hit[1].length;
    }
    return out;
  }
  const codesAt = () => { for (const b of data.books) for (const c of b.chapters) if (c.html.includes('data-widget="codes"')) return `${b.id}/${c.key}`; return null; };
  function showResults() {
    const q = $("search").value.trim(), box = $("results");
    if (!q) { box.hidden = true; return; }
    const terms = plain(q).split(/\s+/).filter(Boolean);
    search.hits = lookFor(q); search.at = 0;
    const rows = search.hits.map((h) => {
      const from = Math.max(0, h.first - 26), piece = (from ? "…" : "") + h.text.slice(from, from + 96) + "…";
      const a = make("a", { href: link(`${h.book.id}/${h.key}`) }, make("small", {}, (h.page ?? h.book.title) + (h.times > 1 ? " · " + say(ui.found, { n: h.times }) : "")), make("b", {}, h.book.numbered && h.key !== "0" ? make("i", {}, h.key) : null, h.title), marked(piece, terms));
      a.onclick = () => choose(q);
      return a;
    });
    const code = q.match(CODE)?.[0] ?? (/^[a-z]\w*_\w+$/i.test(q) ? q.toUpperCase() : null), codesPage = codesAt();
    if (code && codesPage) { const a = make("a", { href: link(`${codesPage}?q=${code}`) }, make("b", {}, say(ui.askCode, { code }))); a.onclick = () => { box.hidden = true; $("search").blur(); }; rows.unshift(a); }
    rows[0]?.classList.add("on");
    box.replaceChildren(...(rows.length ? rows : [make("p", { class: "none" }, face("none"), ui.none)]));
    box.hidden = false;
  }
  function choose(q) { search.light = plain(q).split(/\s+/).filter(Boolean); $("results").hidden = true; $("search").blur(); setTimeout(() => { if (search.light) light(); }, 30); }
  function light() {                                            // mark what was searched for, and go to the first place in that section
    document.querySelectorAll("mark.found").forEach((m) => m.replaceWith(...m.childNodes));
    if (!search.light || !document.querySelector(".body")) return;
    const terms = search.light; search.light = null;
    const body = document.querySelector(".body"), walk = document.createTreeWalker(body, NodeFilter.SHOW_TEXT), nodes = [];
    while (walk.nextNode()) nodes.push(walk.currentNode);
    for (const node of nodes) {
      const low = plain(node.data);
      if (!terms.some((t) => low.includes(t))) continue;
      const span = marked(node.data, terms); span.querySelectorAll("mark").forEach((m) => m.classList.add("found"));
      node.replaceWith(...span.childNodes);
    }
    const head = state.key && document.getElementById("s" + state.key);
    const first = [...document.querySelectorAll("mark.found")].find((m) => !head || head.compareDocumentPosition(m) & Node.DOCUMENT_POSITION_FOLLOWING);
    first?.scrollIntoView({ block: "center" });
  }

  // ---- a figure, larger
  const large = { list: [], at: 0 };
  function zoomTo(i) {
    large.at = (i + large.list.length) % large.list.length;
    const img = large.list[large.at].querySelector("img"), box = $("zoomed");
    box.querySelector("img").src = img.src; box.querySelector("img").alt = img.alt;
    const cap = large.list[large.at].closest("figure")?.querySelector("figcaption");
    box.querySelector("figcaption").innerHTML = cap ? cap.innerHTML : "";
    const ratio = img.width / img.height, room = [innerWidth - 130, (innerHeight - 130) * ratio, img.getAttribute("width") * 2];
    box.querySelector("img").style.width = Math.round(Math.min(...room)) + "px";
    box.hidden = false;
  }

  // ---- where to go
  async function go() {
    let hash = location.hash.slice(1);
    try { hash = decodeURIComponent(hash); } catch { /* an address cut in the middle of a sign */ }
    const [path, q] = hash.split("?q="), [lang, ...rest] = path.split("/"), where = rest.filter(Boolean).join("/");
    let wanted = languages.includes(lang) ? lang : languages.includes(kept.get("lang")) ? kept.get("lang") : languages[0];
    try { await load(wanted); } catch { wanted = languages[0]; await load(wanted); }
    use(wanted);
    $("tip").hidden = true; $("zoomed").hidden = true;
    const found = where ? place(where) : null;
    state.book = found?.book.id ?? null; state.key = found ? found.section?.key ?? found.chapter.key : null;
    const opened = !go.done; go.done = true;
    if (found) reading(found, q); else home(opened);
    if (where && (!found || found.near)) toast(ui.moved);
  }
  addEventListener("hashchange", go);
  $("language").addEventListener("change", (e) => { kept.set("lang", e.target.value); location.hash = "#" + [e.target.value, state.book, state.key].filter(Boolean).join("/"); });
  $("version").addEventListener("change", (e) => { if (e.target.value) location.href = e.target.value; });
  for (const s of ["left", "right"]) $("toggle-" + s).addEventListener("click", () => side(s, !isOpen(s)));
  document.addEventListener("pointerover", (e) => {               // the program's small dark tips
    const on = e.target.closest?.("[data-tip]"), tip = $("tip");
    if (!on) { tip.hidden = true; return; }
    tip.textContent = on.dataset.tip; tip.hidden = false;
    const r = on.getBoundingClientRect();
    tip.style.left = Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, r.left + r.width / 2 - tip.offsetWidth / 2)) + "px";
    tip.style.top = (r.bottom + tip.offsetHeight + 12 > innerHeight ? r.top - tip.offsetHeight - 7 : r.bottom + 7) + "px";
  });
  document.addEventListener("keydown", (e) => { if (e.ctrlKey && !e.altKey && e.key.toLowerCase() === "b") { e.preventDefault(); side("left", !isOpen("left")); } });
  $("search").addEventListener("input", showResults);
  $("search").addEventListener("focus", showResults);
  $("search").addEventListener("keydown", (e) => {
    const links = [...$("results").querySelectorAll("a")];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      search.at = Math.max(0, Math.min(links.length - 1, search.at + (e.key === "ArrowDown" ? 1 : -1)));
      links.forEach((a, i) => a.classList.toggle("on", i === search.at)); links[search.at]?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter" && links[search.at]) links[search.at].click();
    else if (e.key === "Escape") { $("results").hidden = true; $("search").blur(); }
  });
  document.addEventListener("pointerdown", (e) => { if (!e.target.closest("#search-box")) $("results").hidden = true; });
  document.addEventListener("click", (e) => {
    const b = e.target.closest("button,a");
    if (b?.dataset.copyLink !== undefined) copy(location.href.split("#")[0] + link(`${state.book}/${b.dataset.copyLink}`));
    else if (b?.dataset.copyCode !== undefined) copy(b.parentNode.querySelector("code").textContent);
    else if (b?.dataset.zoom !== undefined) { large.list = [...document.querySelectorAll(".body [data-zoom]")]; zoomTo(large.list.indexOf(b)); }
    else if (b?.dataset.do === "left") zoomTo(large.at - 1);
    else if (b?.dataset.do === "right") zoomTo(large.at + 1);
    else if (!$("zoomed").hidden && e.target.closest("#zoomed")) $("zoomed").hidden = true;
  });
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); $("search").focus(); $("search").select(); }
    else if (!$("zoomed").hidden) { if (e.key === "Escape") $("zoomed").hidden = true; else if (e.key === "ArrowLeft") zoomTo(large.at - 1); else if (e.key === "ArrowRight") zoomTo(large.at + 1); }
  });
  document.documentElement.style.setProperty("--scale", scale);
  go();
})();
