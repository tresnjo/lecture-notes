/* Anki deck builder for the front page of a lecture-notes book.
   Reads anki-cards.json (written by _anki.py at build time), lets the reader pick
   which kinds of items and which lectures to include, and assembles an .apkg file
   in the browser. Card identities match _anki.py, so re-downloading updates cards
   in Anki instead of duplicating them. */
(function () {
  var root = document.getElementById("anki-builder");
  if (!root) return;

  var LIBS = [
    "https://cdn.jsdelivr.net/npm/jszip@3.10.1/dist/jszip.min.js",
    "https://cdn.jsdelivr.net/npm/sql.js@1.8.0/dist/sql-asm.js"
  ];
  var KIND_LABELS = [
    ["definition", "Definitions"], ["theorem", "Theorems"], ["proposition", "Propositions"],
    ["lemma", "Lemmas"], ["corollary", "Corollaries"], ["example", "Examples"], ["remark", "Remarks"]
  ];

  var SCHEMA = [
    "CREATE TABLE col (id integer primary key, crt integer not null, mod integer not null, scm integer not null, ver integer not null, dty integer not null, usn integer not null, ls integer not null, conf text not null, models text not null, decks text not null, dconf text not null, tags text not null);",
    "CREATE TABLE notes (id integer primary key, guid text not null, mid integer not null, mod integer not null, usn integer not null, tags text not null, flds text not null, sfld integer not null, csum integer not null, flags integer not null, data text not null);",
    "CREATE TABLE cards (id integer primary key, nid integer not null, did integer not null, ord integer not null, mod integer not null, usn integer not null, type integer not null, queue integer not null, due integer not null, ivl integer not null, factor integer not null, reps integer not null, lapses integer not null, left integer not null, odue integer not null, odid integer not null, flags integer not null, data text not null);",
    "CREATE TABLE revlog (id integer primary key, cid integer not null, usn integer not null, ease integer not null, ivl integer not null, lastIvl integer not null, factor integer not null, time integer not null, type integer not null);",
    "CREATE TABLE graves (usn integer not null, oid integer not null, type integer not null);",
    "CREATE INDEX ix_notes_usn on notes (usn);", "CREATE INDEX ix_cards_usn on cards (usn);",
    "CREATE INDEX ix_revlog_usn on revlog (usn);", "CREATE INDEX ix_cards_nid on cards (nid);",
    "CREATE INDEX ix_cards_sched on cards (did, queue, due);", "CREATE INDEX ix_revlog_cid on revlog (cid);",
    "CREATE INDEX ix_notes_csum on notes (csum);"
  ].join("\n");
  var CONF = {activeDecks: [1], addToCur: true, collapseTime: 1200, curDeck: 1, curModel: "1425279151691",
    dueCounts: true, estTimes: true, newBury: true, newSpread: 0, nextPos: 1, sortBackwards: false,
    sortType: "noteFld", timeLim: 0};
  function deckJson(id, name) {
    return {collapsed: false, conf: 1, desc: "", dyn: 0, extendNew: 0, extendRev: 50, id: id,
      lrnToday: [0, 0], mod: 1425278051, name: name, newToday: [0, 0], revToday: [0, 0],
      timeToday: [0, 0], usn: -1};
  }
  var DCONF = {"1": {autoplay: true, id: 1, lapse: {delays: [10], leechAction: 0, leechFails: 8, minInt: 1, mult: 0},
    maxTaken: 60, mod: 0, name: "Default", new: {bury: true, delays: [1, 10], initialFactor: 2500, ints: [1, 4, 7],
    order: 1, perDay: 20, separate: true}, replayq: true, rev: {bury: true, ease4: 1.3, fuzz: 0.05, ivlFct: 1,
    maxIvl: 36500, minSpace: 1, perDay: 100}, timer: 0, usn: 0}};

  function loadScript(src) {
    return new Promise(function (ok, fail) {
      var s = document.createElement("script");
      s.src = src; s.onload = ok; s.onerror = function () { fail(new Error("Could not load " + src)); };
      document.head.appendChild(s);
    });
  }
  function loadLibs() {
    if (window.JSZip && window.initSqlJs) return Promise.resolve();
    return LIBS.reduce(function (p, src) { return p.then(function () { return loadScript(src); }); }, Promise.resolve());
  }

  function el(tag, attrs, children) {
    var e = document.createElement(tag);
    Object.keys(attrs || {}).forEach(function (k) {
      if (k === "text") e.textContent = attrs[k]; else if (k === "html") e.innerHTML = attrs[k]; else e.setAttribute(k, attrs[k]);
    });
    (children || []).forEach(function (c) { e.appendChild(c); });
    return e;
  }

  fetch("anki-cards.json").then(function (r) { return r.json(); }).then(function (data) {
    var kinds = {}, lectures = {}, proofs = true;
    var counts = {};
    data.cards.forEach(function (c) { if (!c.proof) counts[c.kind] = (counts[c.kind] || 0) + 1; });
    KIND_LABELS.forEach(function (k) { kinds[k[0]] = !!counts[k[0]]; });
    data.lectures.forEach(function (l) { lectures[l.num] = true; });

    function selected() {
      return data.cards.filter(function (c) {
        return kinds[c.kind] && lectures[c.lecture] && (proofs || !c.proof);
      });
    }

    var status = el("div", {"class": "anki-status"});
    var button = el("button", {"class": "btn anki-download", type: "button", text: "Download Anki deck"});
    function refresh() {
      var n = selected().length;
      status.textContent = n + (n === 1 ? " card" : " cards") + " selected";
      button.disabled = n === 0;
    }
    function box(label, checked, onchange, extra) {
      var input = el("input", {type: "checkbox"});
      input.checked = checked;
      input.addEventListener("change", function () { onchange(input.checked); refresh(); });
      var lab = el("label", {"class": "anki-check"}, [input, document.createTextNode(" " + label)]);
      if (extra) lab.appendChild(el("span", {"class": "anki-count", text: extra}));
      return {label: lab, input: input};
    }

    var kindRow = el("div", {"class": "anki-row"});
    KIND_LABELS.forEach(function (k) {
      if (!counts[k[0]]) return;
      kindRow.appendChild(box(k[1], true, function (v) { kinds[k[0]] = v; }, " " + counts[k[0]]).label);
    });
    var proofRow = el("div", {"class": "anki-row"}, [
      box("“Prove …” cards for results with a proof", true, function (v) { proofs = v; }).label]);

    var lectureInputs = [];
    var lectureRow = el("div", {"class": "anki-lectures"});
    data.lectures.forEach(function (l) {
      var b = box(l.num + ". " + l.title, true, function (v) { lectures[l.num] = v; });
      lectureInputs.push([l.num, b.input]);
      lectureRow.appendChild(b.label);
    });
    function setAll(v) {
      lectureInputs.forEach(function (p) { p[1].checked = v; lectures[p[0]] = v; });
      refresh();
    }
    var allBtn = el("button", {"class": "btn anki-small", type: "button", text: "All"});
    var noneBtn = el("button", {"class": "btn anki-small", type: "button", text: "None"});
    allBtn.addEventListener("click", function () { setAll(true); });
    noneBtn.addEventListener("click", function () { setAll(false); });

    button.addEventListener("click", function () {
      var cards = selected();
      button.disabled = true;
      button.textContent = "Building deck…";
      build(data, cards).then(function (blob) {
        var a = el("a", {href: URL.createObjectURL(blob), download: data.book + ".apkg"});
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(a.href); }, 10000);
      }).catch(function (e) {
        status.textContent = "Could not build the deck: " + e.message;
      }).then(function () {
        button.textContent = "Download Anki deck";
        button.disabled = false;
      });
    });

    root.appendChild(el("div", {"class": "anki-head", text: "Include"}));
    root.appendChild(kindRow);
    root.appendChild(proofRow);
    root.appendChild(el("div", {"class": "anki-head"}, [document.createTextNode("Lectures "), allBtn, noneBtn]));
    root.appendChild(lectureRow);
    root.appendChild(el("div", {"class": "anki-foot"}, [button, status]));
    refresh();
  }).catch(function () {
    root.textContent = "The flashcard data could not be loaded.";
  });

  function build(data, cards) {
    return loadLibs().then(function () { return window.initSqlJs(); }).then(function (SQL) {
      var db = new SQL.Database();
      db.run(SCHEMA);
      var now = Date.now(), sec = Math.floor(now / 1000), nextId = now;
      var used = {};
      cards.forEach(function (c) { used[c.lecture] = true; });
      var decks = {"1": deckJson(1, "Default")};
      var deckOf = {};
      data.lectures.forEach(function (l) {
        deckOf[l.num] = l.deck_id;
        if (used[l.num]) decks[String(l.deck_id)] = deckJson(l.deck_id, l.deck_name);
      });
      var model = JSON.parse(JSON.stringify(data.model));
      model.mod = sec;
      model.did = data.lectures[0].deck_id;
      var models = {}; models[model.id] = model;
      db.run("INSERT INTO col VALUES(null,?,?,?,11,0,0,0,?,?,?,?,?)",
        [1411124400, now, now, JSON.stringify(CONF), JSON.stringify(models), JSON.stringify(decks),
         JSON.stringify(DCONF), "{}"]);
      var insNote = db.prepare("INSERT INTO notes VALUES(?,?,?,?,?,?,?,?,?,?,?)");
      var insCard = db.prepare("INSERT INTO cards VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)");
      var media = [];
      cards.forEach(function (c, i) {
        var nid = nextId++;
        insNote.run([nid, c.guid, Number(model.id), sec, -1, " " + c.tags.join(" ") + " ",
          c.fields.join("\x1f"), c.sfld, c.csum, 0, ""]);
        insCard.run([nextId++, nid, deckOf[c.lecture], 0, sec, -1, 0, 0, i, 0, 0, 0, 0, 0, 0, 0, 0, ""]);
        c.media.forEach(function (m) { if (media.indexOf(m) < 0) media.push(m); });
      });
      insNote.free(); insCard.free();
      var bytes = db.export();
      db.close();
      var zip = new window.JSZip();
      zip.file("collection.anki2", bytes);
      var index = {};
      return Promise.all(media.map(function (name, i) {
        index[String(i)] = name;
        return fetch("images/" + name).then(function (r) { return r.arrayBuffer(); })
          .then(function (buf) { zip.file(String(i), buf); });
      })).then(function () {
        zip.file("media", JSON.stringify(index));
        return zip.generateAsync({type: "blob"});
      });
    });
  }
})();
