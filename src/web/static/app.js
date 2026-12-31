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
    rewriteMode: false,
    contextTarget: null,
    synonymState: {
      lineNumber: null,
      charOffset: null,
      targetVerseSyllables: null,
      requireSameRhyme: false,
      data: null,
      abortController: null,
    },
    hoverRhyme: null,
    lockedRhyme: null,
    lastData: null,
    debounceTimer: null,
    abortController: null,
  };

  // DOM refs
  const titleInput = document.getElementById("poem-title");
  const editorFrame = document.getElementById("editor-frame");
  const editorScroll = document.getElementById("editor-scroll");
  const editorCenter = document.getElementById("editor-center");
  const gutterContent = document.getElementById("gutter-content");
  const backdropContent = document.getElementById("backdrop-content");
  const marginContent = document.getElementById("margin-content");
  const poemInput = document.getElementById("poem-input");
  const editorMeta = document.getElementById("editor-meta");
  const modeExplanation = document.getElementById("mode-explanation");

  const analysisView = document.getElementById("analysis-view");
  const rhymesCard = document.getElementById("rhymes-card");
  const lexicalCard = document.getElementById("lexical-card");
  const tabButtons = document.querySelectorAll("#analysis-tabs [data-tab]");

  const synonymsPanel = document.getElementById("synonyms-panel");
  const synonymsBackBtn = document.getElementById("synonyms-back-btn");
  const synVerseBadge = document.getElementById("syn-verse-badge");
  const synTitle = document.getElementById("syn-title");
  const synSubtitle = document.getElementById("syn-subtitle");
  const synSyllFilters = document.getElementById("syn-syll-filters");
  const synRhymeFilter = document.getElementById("syn-rhyme-filter");
  const synResults = document.getElementById("syn-results");
  const synEmpty = document.getElementById("syn-empty");

  const contextMenu = document.getElementById("context-menu");
  const contextMenuWord = document.getElementById("context-menu-word");
  const ctxSynonymsBtn = document.getElementById("ctx-synonyms-btn");

  const measureCanvas = document.createElement("canvas");
  const measureCtx = measureCanvas.getContext("2d");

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

  // Context menu & contextual synonyms rewriting panel
  const WORD_CHAR_RE = /[\p{L}\p{N}-]/u;

  function hideContextMenu() {
    contextMenu.classList.add("hidden");
  }

  function showContextMenu(clientX, clientY, word) {
    contextMenuWord.textContent = word;
    contextMenu.classList.remove("hidden");

    const rect = contextMenu.getBoundingClientRect();
    const maxX = Math.max(8, window.innerWidth - rect.width - 8);
    const maxY = Math.max(8, window.innerHeight - rect.height - 8);
    contextMenu.style.left = `${Math.min(Math.max(8, clientX), maxX)}px`;
    contextMenu.style.top = `${Math.min(Math.max(8, clientY), maxY)}px`;
  }

  function getWordAtClientPoint(clientX, clientY) {
    const rect = poemInput.getBoundingClientRect();
    const style = getComputedStyle(poemInput);
    const paddingTop = parseFloat(style.paddingTop) || 0;
    const paddingLeft = parseFloat(style.paddingLeft) || 0;
    const lineH =
      parseFloat(getComputedStyle(editorFrame).getPropertyValue("--line-h")) ||
      parseFloat(style.lineHeight) ||
      32;

    const relY = clientY - rect.top - paddingTop;
    const relX = clientX - rect.left - paddingLeft;
    if (relY < 0 || relX < 0) return null;

    const lines = poemInput.value.split("\n");
    const lineIndex = Math.floor(relY / lineH);
    if (lineIndex < 0 || lineIndex >= lines.length) return null;

    const lineText = lines[lineIndex];
    if (!lineText) return null;

    measureCtx.font =
      style.font ||
      `${style.fontStyle} ${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;

    const totalW = measureCtx.measureText(lineText).width;
    if (relX > totalW) return null;

    let charOffset = -1;
    let prevW = 0;
    for (let i = 0; i < lineText.length; i += 1) {
      const nextW = measureCtx.measureText(lineText.slice(0, i + 1)).width;
      if (relX >= prevW && relX < nextW) {
        charOffset = i;
        break;
      }
      prevW = nextW;
    }
    if (charOffset < 0 || !WORD_CHAR_RE.test(lineText[charOffset])) {
      return null;
    }

    let start = charOffset;
    let end = charOffset + 1;
    while (start > 0 && WORD_CHAR_RE.test(lineText[start - 1])) {
      start -= 1;
    }
    while (end < lineText.length && WORD_CHAR_RE.test(lineText[end])) {
      end += 1;
    }
    const word = lineText.slice(start, end);
    if (!word || !/[\p{L}\p{N}]/u.test(word)) return null;

    return {
      lineNumber: lineIndex + 1,
      charOffset,
      word,
    };
  }

  function closeSynonymsPanel() {
    if (state.synonymState.abortController) {
      state.synonymState.abortController.abort();
      state.synonymState.abortController = null;
    }
    state.rewriteMode = false;
    synonymsPanel.classList.add("hidden");
    analysisView.classList.remove("hidden");
  }

  function openSynonymsPanel(target) {
    state.rewriteMode = true;
    state.synonymState.lineNumber = target.lineNumber;
    state.synonymState.charOffset = target.charOffset;
    state.synonymState.targetVerseSyllables = null;
    state.synonymState.requireSameRhyme = false;
    state.synonymState.data = null;

    analysisView.classList.add("hidden");
    synonymsPanel.classList.remove("hidden");

    synVerseBadge.textContent = `l. ${target.lineNumber}`;
    synTitle.textContent = `Synonymes de « ${target.word} »`;
    synSubtitle.textContent = "Recherche en cours…";
    synSyllFilters.innerHTML = "";
    synRhymeFilter.classList.add("hidden");
    synResults.innerHTML = "";
    synEmpty.classList.add("hidden");

    fetchSynonyms();
  }

  function replaceWordInPoem(data, replacement) {
    const lines = poemInput.value.split("\n");
    const lineIdx = data.line_number - 1;
    if (lineIdx < 0 || lineIdx >= lines.length) return;

    const line = lines[lineIdx];
    lines[lineIdx] =
      line.slice(0, data.replace_start) +
      replacement +
      line.slice(data.replace_end);
    poemInput.value = lines.join("\n");

    updateLocalMeta();
    closeSynonymsPanel();
    renderEditorTracks();
    scheduleAnalyze(0);
    poemInput.focus();
  }

  function renderSynonymsPanel(data) {
    if (!data || !data.found) {
      synVerseBadge.textContent =
        state.synonymState.lineNumber != null
          ? `l. ${state.synonymState.lineNumber}`
          : "—";
      synSubtitle.textContent = "";
      synSyllFilters.innerHTML = "";
      synRhymeFilter.classList.add("hidden");
      synResults.innerHTML = "";
      synEmpty.textContent = "Aucun mot reconnu à cet emplacement.";
      synEmpty.classList.remove("hidden");
      return;
    }

    synVerseBadge.textContent = `Vers ${data.verse_index} · ${data.original_verse_syllables} syll.`;
    synTitle.textContent = `Synonymes de « ${data.original_word} »`;
    const lemmaPart =
      data.original_lemma &&
      data.original_lemma.toLowerCase() !== data.original_word.toLowerCase()
        ? ` (lemme : ${data.original_lemma})`
        : "";
    synSubtitle.textContent = `${data.pos}${lemmaPart}`;

    const counts = data.available_verse_syllables || [];
    const pills = [
      { value: null, label: "Tous" },
      ...counts.map((n) => ({
        value: n,
        label: n === data.original_verse_syllables ? `${n} (actuel)` : `${n}`,
      })),
    ];
    synSyllFilters.innerHTML = pills
      .map((p) => {
        const isActive = state.synonymState.targetVerseSyllables === p.value;
        const valAttr = p.value === null ? "" : String(p.value);
        return (
          `<button type="button" class="syn-syll-pill${isActive ? " active" : ""}"` +
          ` data-target-syll="${valAttr}">${escapeHtml(p.label)}</button>`
        );
      })
      .join("");

    synSyllFilters.querySelectorAll("[data-target-syll]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const raw = btn.dataset.targetSyll;
        state.synonymState.targetVerseSyllables = raw === "" ? null : Number(raw);
        fetchSynonyms();
      });
    });

    if (data.is_verse_end) {
      const rhymeLabel = data.original_rhyme_ipa
        ? `Conserver la rime [${data.original_rhyme_ipa}]`
        : "Conserver la rime";
      synRhymeFilter.textContent = rhymeLabel;
      synRhymeFilter.classList.remove("hidden");
      synRhymeFilter.classList.toggle("active", state.synonymState.requireSameRhyme);
      synRhymeFilter.setAttribute(
        "aria-pressed",
        String(state.synonymState.requireSameRhyme)
      );
      synRhymeFilter.disabled = !data.has_same_rhyme;
    } else {
      synRhymeFilter.classList.add("hidden");
    }

    const candidates = data.candidates || [];
    if (!candidates.length) {
      synResults.innerHTML = "";
      if (state.synonymState.targetVerseSyllables !== null || state.synonymState.requireSameRhyme) {
        synEmpty.textContent = "Aucun synonyme ne correspond à ces filtres.";
      } else {
        synEmpty.textContent = "Aucun synonyme trouvé dans le thésaurus.";
      }
      synEmpty.classList.remove("hidden");
      return;
    }

    synEmpty.classList.add("hidden");
    synResults.innerHTML = candidates
      .map((cand, idx) => {
        const deltaText =
          cand.delta_syllables === 0
            ? "="
            : cand.delta_syllables > 0
              ? `+${cand.delta_syllables}`
              : `${cand.delta_syllables}`;
        const deltaClass =
          cand.delta_syllables === 0 ? "syn-delta is-even" : "syn-delta";
        const rhymeBadge =
          cand.keeps_rhyme === true
            ? '<span class="syn-rhyme-badge" title="Conserve la rime du vers">rime</span>'
            : "";
        const agreementNote = cand.exact_agreement
          ? ""
          : '<span class="syn-item-note">accord approximatif</span>';

        return (
          `<button type="button" class="syn-item" data-cand-index="${idx}" title="Remplacer « ${escapeHtml(data.original_word)} » par « ${escapeHtml(cand.word)} »">` +
          `<div class="syn-item-main">` +
          `<div class="syn-item-word-row">` +
          `<span class="syn-item-word">${escapeHtml(cand.word)}</span>` +
          `<span class="syn-item-ipa">[${escapeHtml(cand.ipa)}]</span>` +
          `</div>` +
          `${agreementNote}` +
          `</div>` +
          `<div class="syn-item-meta">` +
          `${rhymeBadge}` +
          `<span class="syll-pill" title="Vers entier : ${cand.verse_syllables} syllabes (mot : ${cand.word_syllables})">${cand.verse_syllables}</span>` +
          `<span class="${deltaClass}" title="Variation de syllabes du vers">${escapeHtml(deltaText)}</span>` +
          `</div>` +
          `</button>`
        );
      })
      .join("");

    synResults.querySelectorAll("[data-cand-index]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cand = candidates[Number(btn.dataset.candIndex)];
        if (cand) {
          replaceWordInPoem(data, cand.word);
        }
      });
    });
  }

  async function fetchSynonyms() {
    if (state.synonymState.abortController) {
      state.synonymState.abortController.abort();
    }
    if (
      !state.rewriteMode ||
      state.synonymState.lineNumber == null ||
      state.synonymState.charOffset == null
    ) {
      return;
    }

    const controller = new AbortController();
    state.synonymState.abortController = controller;

    try {
      const response = await fetch("/api/synonyms", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          text: poemInput.value,
          line_number: state.synonymState.lineNumber,
          char_offset: state.synonymState.charOffset,
          syllable_mode: state.syllableMode,
          tolerant_rhymes: state.tolerantRhymes,
          target_verse_syllables: state.synonymState.targetVerseSyllables,
          require_same_rhyme: state.synonymState.requireSameRhyme,
          limit: 30,
        }),
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const data = await response.json();
      if (state.synonymState.abortController === controller) {
        state.synonymState.data = data;
        renderSynonymsPanel(data);
      }
    } catch (err) {
      if (err.name === "AbortError") return;
      console.error("Erreur de recherche de synonymes :", err);
      synSubtitle.textContent = "";
      synResults.innerHTML = "";
      synEmpty.textContent = "Impossible de charger les synonymes.";
      synEmpty.classList.remove("hidden");
    }
  }

  // Events
  poemInput.addEventListener("input", () => {
    hideContextMenu();
    if (state.rewriteMode) {
      closeSynonymsPanel();
    }
    updateLocalMeta();
    renderEditorTracks();
    scheduleAnalyze(350);
  });

  poemInput.addEventListener("contextmenu", (event) => {
    const target = getWordAtClientPoint(event.clientX, event.clientY);
    if (!target) {
      hideContextMenu();
      return;
    }
    event.preventDefault();
    state.contextTarget = target;
    showContextMenu(event.clientX, event.clientY, target.word);
  });

  ctxSynonymsBtn.addEventListener("click", () => {
    const target = state.contextTarget;
    hideContextMenu();
    if (target) {
      openSynonymsPanel(target);
    }
  });

  synonymsBackBtn.addEventListener("click", () => {
    closeSynonymsPanel();
  });

  synRhymeFilter.addEventListener("click", () => {
    if (synRhymeFilter.disabled) return;
    state.synonymState.requireSameRhyme = !state.synonymState.requireSameRhyme;
    fetchSynonyms();
  });

  editorScroll.addEventListener("scroll", hideContextMenu);
  editorCenter.addEventListener("scroll", hideContextMenu);

  document.addEventListener("click", (event) => {
    if (!contextMenu.classList.contains("hidden") && !contextMenu.contains(event.target)) {
      hideContextMenu();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!contextMenu.classList.contains("hidden")) {
      hideContextMenu();
    } else if (state.rewriteMode) {
      closeSynonymsPanel();
    }
  });

  window.addEventListener("resize", () => {
    hideContextMenu();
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
      if (state.rewriteMode) {
        fetchSynonyms();
      }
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
      if (state.rewriteMode) {
        fetchSynonyms();
      }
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
    hideContextMenu();
    if (state.rewriteMode) {
      closeSynonymsPanel();
    }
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
