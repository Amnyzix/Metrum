(() => {
  // Encres sourdes pour les rimes (base Verso claire)
  const RHYME_PALETTE = [
    { fg: "#3B5B7C", bg: "#EDF2F7", bd: "#CBD8E6" }, // A - Ardoise
    { fg: "#9B4A3C", bg: "#F8EEEC", bd: "#E5CBC6" }, // B - Brique douce
    { fg: "#3B6B56", bg: "#ECF4F0", bd: "#C6DFD3" }, // C - Sauge
    { fg: "#8C6A2E", bg: "#F7F2E7", bd: "#E2D4B7" }, // D - Ocre doux
    { fg: "#6B4C6E", bg: "#F4EEF5", bd: "#DBC9DD" }, // E - Prune grise
    { fg: "#3A6B78", bg: "#ECF3F5", bd: "#C4DAE0" }, // F - Pétrole sourd
    { fg: "#7D5A44", bg: "#F5F0EC", bd: "#DECFC5" }, // G - Terre d'ombre
  ];

  const ORPHAN_STYLE = { fg: "#888888", bg: "#EFEFEF", bd: "#E5E4E2" };
  const UNKNOWN_STYLE = { fg: "#9A5B13", bg: "#FDF5E6", bd: "#E8D0A7" };

  function rhymeColor(label) {
    if (!label || label === "-") return ORPHAN_STYLE;
    if (label === "?") return UNKNOWN_STYLE;
    const code = label.charCodeAt(0) - 65;
    if (code >= 0) return RHYME_PALETTE[code % RHYME_PALETTE.length];
    return ORPHAN_STYLE;
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  const state = {
    syllableMode: "metric",
    tolerantRhymes: true,
    showIpa: true,
    activeTab: "rhymes",
    hoverRhyme: null,
    lockedRhyme: null,
    lastData: null,
    debounceTimer: null,
    abortController: null,
  };

  // DOM refs
  const titleInput = document.getElementById("poem-title");
  const editorFrame = document.getElementById("editor-frame");
  const editorCenter = document.getElementById("editor-center");
  const gutterContent = document.getElementById("gutter-content");
  const backdropContent = document.getElementById("backdrop-content");
  const marginContent = document.getElementById("margin-content");
  const poemInput = document.getElementById("poem-input");
  const editorMeta = document.getElementById("editor-meta");
  const modeExplanation = document.getElementById("mode-explanation");

  const rhymesCard = document.getElementById("rhymes-card");
  const lexicalCard = document.getElementById("lexical-card");
  const tabButtons = document.querySelectorAll("#analysis-tabs [data-tab]");

  const schemeStrip = document.getElementById("scheme-strip");
  const stanzaPatternsEl = document.getElementById("stanza-patterns");
  const rhymePatternsSummary = document.getElementById("rhyme-patterns-summary");
  const rhymeGroupsEl = document.getElementById("rhyme-groups");
  const rhymeHintEl = document.getElementById("rhyme-hint");

  const statTokens = document.getElementById("stat-tokens");
  const statWords = document.getElementById("stat-words");
  const statDistinct = document.getElementById("stat-distinct");
  const statPunct = document.getElementById("stat-punct");
  const topWordsEl = document.getElementById("top-words");
  const topLemmasEl = document.getElementById("top-lemmas");

  const toggleIpaBtn = document.getElementById("toggle-ipa");
  const clearBtn = document.getElementById("clear-btn");

  function setActiveTab(tab) {
    state.activeTab = tab;
    tabButtons.forEach((btn) => {
      const isActive = btn.dataset.tab === tab;
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-selected", String(isActive));
    });
    rhymesCard.classList.toggle("hidden", tab !== "rhymes");
    lexicalCard.classList.toggle("hidden", tab !== "lexical");
  }

  function updateModeExplanation() {
    const syllText =
      state.syllableMode === "metric"
        ? "règles poétiques (« e » muet devant consonne)"
        : "prononciation parlée courante";
    const rhymeText = state.tolerantRhymes
      ? "sons proches acceptés (é/è, o/ô, in/un)"
      : "même son phonétique exact";
    modeExplanation.textContent = `Syllabes : ${syllText} · Rimes : ${rhymeText}`;
  }

  function updateEditorSize(lineCount) {
    const lineH =
      parseFloat(getComputedStyle(editorFrame).getPropertyValue("--line-h")) || 32;
    const minHeight = lineCount * lineH + 28;
    editorCenter.style.setProperty("--content-h", `${minHeight}px`);

    // Measure required horizontal width so textarea and backdrop scroll together
    poemInput.style.width = "100%";
    const neededW = Math.max(editorCenter.clientWidth, poemInput.scrollWidth);
    poemInput.style.width = "";
    editorCenter.style.setProperty("--content-w", `${neededW}px`);
  }

  function renderEditorTracks() {
    const rawLines = poemInput.value.split("\n");
    const lineCount = Math.max(1, rawLines.length);

    const verseByLine = new Map();
    if (state.lastData && Array.isArray(state.lastData.stanzas)) {
      state.lastData.stanzas.forEach((stanza) => {
        stanza.verses.forEach((verse) => {
          if (verse.line_number != null) {
            verseByLine.set(verse.line_number, verse);
          }
        });
      });
    }

    const gutterHtml = [];
    const backdropHtml = [];
    const marginHtml = [];

    for (let lineNo = 1; lineNo <= lineCount; lineNo += 1) {
      const verse = verseByLine.get(lineNo);
      const labelAttr = verse
        ? ` data-rhyme-line="${escapeHtml(verse.rhyme_label)}"`
        : "";
      gutterHtml.push(`<div class="gutter-line"${labelAttr}>${lineNo}</div>`);

      if (!verse) {
        backdropHtml.push('<div class="backdrop-row"></div>');
        marginHtml.push('<div class="margin-row"></div>');
        continue;
      }

      const ipaHtml = state.showIpa
        ? `<span class="backdrop-ipa${verse.has_unknown ? " has-unknown" : ""}">${escapeHtml(verse.ipa || "")}</span>`
        : "";
      backdropHtml.push(`<div class="backdrop-row"${labelAttr}>${ipaHtml}</div>`);

      const c = rhymeColor(verse.rhyme_label);
      const syllText = verse.nb_unknown ? `${verse.nb_syll}+` : `${verse.nb_syll}`;
      const syllClass = verse.nb_unknown ? "syll-pill is-unknown" : "syll-pill";
      const syllTitle = verse.nb_unknown
        ? `${verse.nb_unknown} mot(s) inconnu(s)`
        : `${verse.nb_syll} syllabes`;

      marginHtml.push(
        `<div class="margin-row"${labelAttr}>` +
          `<span class="${syllClass}" title="${escapeHtml(syllTitle)}">${escapeHtml(syllText)}</span>` +
          `<span class="rhyme-badge" style="color:${c.fg};background:${c.bg};border-color:${c.bd};">${escapeHtml(verse.rhyme_label)}</span>` +
        `</div>`
      );
    }

    gutterContent.innerHTML = gutterHtml.join("");
    backdropContent.innerHTML = backdropHtml.join("");
    marginContent.innerHTML = marginHtml.join("");
    updateEditorSize(lineCount);
    updateRhymeHighlight();
  }

  function updateLocalMeta() {
    const trimmed = poemInput.value.trim();
    if (!trimmed) {
      editorMeta.textContent = "0 vers · 0 mot";
      return;
    }
    const verses = trimmed
      .split("\n")
      .filter((line) => line.trim().length > 0).length;
    const words = trimmed.split(/\s+/).filter(Boolean).length;
    const wordLabel = words <= 1 ? "mot" : "mots";
    editorMeta.textContent = `${verses} vers · ${words} ${wordLabel}`;
  }

  function updateRhymeHighlight() {
    const active = state.hoverRhyme || state.lockedRhyme;

    document.querySelectorAll("[data-rhyme-line]").forEach((el) => {
      const label = el.dataset.rhymeLine;
      const c = rhymeColor(label);
      const isMatch = Boolean(active && label === active);
      const isDim = Boolean(active && !isMatch);
      el.classList.toggle("is-highlighted", isMatch);
      el.classList.toggle("is-dimmed", isDim && el.classList.contains("margin-row"));
      if (isMatch) {
        el.style.setProperty("--hl-fg", c.fg);
        el.style.setProperty("--hl-bg", c.bg);
        el.style.setProperty("--hl-bd", c.bd);
      } else {
        el.style.removeProperty("--hl-fg");
        el.style.removeProperty("--hl-bg");
        el.style.removeProperty("--hl-bd");
      }
    });

    schemeStrip.querySelectorAll(".scheme-chip").forEach((chip) => {
      const label = chip.dataset.rhyme || chip.textContent.trim();
      const c = rhymeColor(label);
      const isActive = Boolean(active && label === active);
      chip.style.borderColor = isActive ? c.fg : c.bd;
      chip.style.opacity = active && !isActive ? "0.35" : "1";
    });

    rhymeGroupsEl.querySelectorAll(".rhyme-group-btn").forEach((btn) => {
      const isActive = Boolean(active && btn.dataset.rhyme === active);
      btn.classList.toggle("active", isActive);
    });
  }

  function bindRhymeEvents(root) {
    root.querySelectorAll("[data-rhyme]").forEach((el) => {
      el.addEventListener("mouseenter", () => {
        state.hoverRhyme = el.dataset.rhyme;
        updateRhymeHighlight();
      });
      el.addEventListener("mouseleave", () => {
        state.hoverRhyme = null;
        updateRhymeHighlight();
      });
      el.addEventListener("click", () => {
        const label = el.dataset.rhyme;
        state.lockedRhyme = state.lockedRhyme === label ? null : label;
        updateRhymeHighlight();
      });
    });
  }

  function renderRhymes(rhymes, stanzas) {
    const allVerses = stanzas.flatMap((s) => s.verses);
    if (!rhymes || !allVerses.length) {
      rhymePatternsSummary.textContent = "—";
      schemeStrip.innerHTML = "";
      stanzaPatternsEl.innerHTML = "";
      rhymeGroupsEl.innerHTML = "";
      rhymeHintEl.textContent =
        "Écrivez au moins deux vers pour voir apparaître les rimes.";
      return;
    }

    const patterns = rhymes.stanza_patterns || [];
    rhymePatternsSummary.textContent =
      patterns.length === 1 ? patterns[0] : `${patterns.length} strophes`;

    schemeStrip.innerHTML = allVerses
      .map((verse) => {
        const c = rhymeColor(verse.rhyme_label);
        const clickable = verse.rhyme_label !== "-" && verse.rhyme_label !== "?";
        return (
          `<button type="button" class="rhyme-badge scheme-chip"` +
          `${clickable ? ` data-rhyme="${escapeHtml(verse.rhyme_label)}"` : " disabled"}` +
          ` title="Vers ${verse.index}"` +
          ` style="color:${c.fg};background:${c.bg};border-color:${c.bd};">` +
          `${escapeHtml(verse.rhyme_label)}</button>`
        );
      })
      .join("");

    stanzaPatternsEl.innerHTML = (rhymes.stanza_schemes || [])
      .map((scheme, idx) => {
        const pattern = patterns[idx] || "libre";
        return (
          `<div class="stanza-pattern-row">` +
          `<span>Strophe ${idx + 1} · ${escapeHtml(pattern)}</span>` +
          `<code>${escapeHtml(scheme)}</code>` +
          `</div>`
        );
      })
      .join("");

    const groups = rhymes.groups || [];
    if (!groups.length) {
      rhymeGroupsEl.innerHTML = "";
      rhymeHintEl.textContent = "Aucune rime détectée pour le moment.";
    } else {
      rhymeGroupsEl.innerHTML = groups
        .map((group) => {
          const c = rhymeColor(group.label);
          const identical = group.has_identical_words ? " · identique" : "";
          return (
            `<button type="button" class="rhyme-group-btn"` +
            ` data-rhyme="${escapeHtml(group.label)}"` +
            ` style="--grp-bg:${c.bg};--grp-bd:${c.bd};">` +
            `<div>` +
            `<div class="rhyme-group-head">` +
            `<span class="rhyme-badge" style="color:${c.fg};background:${c.bg};border-color:${c.bd};">${escapeHtml(group.label)}</span>` +
            `<span class="rhyme-group-sound">[${escapeHtml(group.sound_ipa)}]</span>` +
            `<span class="rhyme-group-verses">v. ${escapeHtml(group.verse_indexes.join(", "))}</span>` +
            `</div>` +
            `<div class="rhyme-group-words">${escapeHtml(group.words.join(", "))}</div>` +
            `</div>` +
            `<span class="rhyme-group-meta">${escapeHtml(group.quality)} · ${escapeHtml(group.gender_label)}${identical}</span>` +
            `</button>`
          );
        })
        .join("");
      rhymeHintEl.textContent =
        "Survolez ou cliquez un groupe pour surligner ses vers.";
    }

    bindRhymeEvents(schemeStrip);
    bindRhymeEvents(rhymeGroupsEl);
  }

  function renderFreqBars(container, items) {
    if (!items || !items.length) {
      container.innerHTML = '<p class="empty-note">aucun</p>';
      return;
    }
    const maxCount = Math.max(...items.map((item) => item.count));
    container.innerHTML = items
      .slice(0, 6)
      .map((item) => {
        const pct = maxCount ? Math.round((item.count / maxCount) * 100) : 0;
        return (
          `<div class="freq-row">` +
          `<span class="freq-word" title="${escapeHtml(item.word)}">${escapeHtml(item.word)}</span>` +
          `<div class="freq-track"><div class="freq-fill" style="width:${pct}%;"></div></div>` +
          `<span class="freq-count">${item.count}</span>` +
          `</div>`
        );
      })
      .join("");
  }

  function renderLexical(lexical) {
    if (!lexical) {
      statTokens.textContent = "0";
      statWords.textContent = "0";
      statDistinct.textContent = "0";
      statPunct.textContent = "0";
      topWordsEl.innerHTML = '<p class="empty-note">aucun</p>';
      topLemmasEl.innerHTML = '<p class="empty-note">aucun</p>';
      return;
    }
    statTokens.textContent = String(lexical.nb_tokens);
    statWords.textContent = String(lexical.nb_words);
    statDistinct.textContent = String(lexical.nb_distinct_words);
    statPunct.textContent = String(lexical.nb_punctuation);
    renderFreqBars(topWordsEl, lexical.top_words);
    renderFreqBars(topLemmasEl, lexical.top_lemmas);
  }

  function renderAnalysis(data) {
    state.lastData = data;
    const validLabels = new Set(
      (data && data.rhymes && data.rhymes.groups ? data.rhymes.groups : []).map(
        (g) => g.label
      )
    );
    if (state.lockedRhyme && !validLabels.has(state.lockedRhyme)) {
      state.lockedRhyme = null;
    }
    const stanzas = (data && data.stanzas) || [];
    renderRhymes(data && data.rhymes, stanzas);
    renderLexical(data && data.lexical);
    renderEditorTracks();
  }

  async function runAnalyze() {
    if (state.abortController) {
      state.abortController.abort();
    }
    const text = poemInput.value;
    if (!text.trim()) {
      renderAnalysis(null);
      return;
    }

    const controller = new AbortController();
    state.abortController = controller;

    try {
      const response = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          text,
          title: titleInput.value,
          syllable_mode: state.syllableMode,
          tolerant_rhymes: state.tolerantRhymes,
        }),
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const data = await response.json();
      if (state.abortController === controller) {
        renderAnalysis(data);
      }
    } catch (err) {
      if (err.name === "AbortError") return;
      console.error("Erreur d'analyse :", err);
    }
  }

  function scheduleAnalyze(delay = 350) {
    clearTimeout(state.debounceTimer);
    state.debounceTimer = setTimeout(runAnalyze, delay);
  }

  // Events
  poemInput.addEventListener("input", () => {
    updateLocalMeta();
    renderEditorTracks();
    scheduleAnalyze(350);
  });

  window.addEventListener("resize", () => {
    const lineCount = Math.max(1, poemInput.value.split("\n").length);
    updateEditorSize(lineCount);
  });

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      setActiveTab(btn.dataset.tab);
    });
  });

  document.querySelectorAll("[data-syll-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.syllableMode = btn.dataset.syllMode;
      document.querySelectorAll("[data-syll-mode]").forEach((b) => {
        const isActive = b === btn;
        b.classList.toggle("active", isActive);
        b.setAttribute("aria-pressed", String(isActive));
      });
      updateModeExplanation();
      scheduleAnalyze(0);
    });
  });

  document.querySelectorAll("[data-tolerant]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.tolerantRhymes = btn.dataset.tolerant === "true";
      document.querySelectorAll("[data-tolerant]").forEach((b) => {
        const isActive = b === btn;
        b.classList.toggle("active", isActive);
        b.setAttribute("aria-pressed", String(isActive));
      });
      updateModeExplanation();
      scheduleAnalyze(0);
    });
  });

  toggleIpaBtn.addEventListener("click", () => {
    state.showIpa = !state.showIpa;
    toggleIpaBtn.classList.toggle("active", state.showIpa);
    toggleIpaBtn.setAttribute("aria-pressed", String(state.showIpa));
    editorFrame.classList.toggle("show-ipa", state.showIpa);
    renderEditorTracks();
  });

  clearBtn.addEventListener("click", () => {
    titleInput.value = "";
    poemInput.value = "";
    state.lockedRhyme = null;
    state.hoverRhyme = null;
    updateLocalMeta();
    renderAnalysis(null);
    poemInput.focus();
  });

  // Init
  setActiveTab(state.activeTab);
  updateModeExplanation();
  updateLocalMeta();
  renderEditorTracks();
})();
