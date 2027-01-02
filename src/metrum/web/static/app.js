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
    targetForm: "libre",
    targetMeter: "libre",
    dieresisOverrides: {},
    focusLine: null,
    focusSpan: null,
    hoverIssueSpan: null,
    focusTimer: null,
    figureCategoryFilter: "all",
    hoverFigure: null,
    lockedFigureKey: null,
    lockedFigure: null,
    rightPanelMode: "analysis",
    rewriteMode: false,
    synMode: "context",
    synRelation: "synonyms",
    freeSynState: {
      query: "",
      syllables: null,
      syllablesMin: null,
      pos: "all",
      requireSameRhyme: false,
      debounceTimer: null,
      abortController: null,
      data: null,
    },
    rhymeDictState: {
      query: "",
      quality: "all",
      syllables: null,
      syllablesMin: null,
      gender: "all",
      pos: "all",
      context: null,
      debounceTimer: null,
      abortController: null,
      data: null,
      items: [],
      offset: 0,
      hasMore: false,
      filteredTotal: 0,
      loadingMore: false,
    },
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
  const formCard = document.getElementById("form-card");
  const figuresCard = document.getElementById("figures-card");
  const lexicalCard = document.getElementById("lexical-card");
  const atmosphereCard = document.getElementById("atmosphere-card");
  const atmoDominantBadge = document.getElementById("atmo-dominant-badge");
  const atmoSummary = document.getElementById("atmo-summary");
  const atmoEmotions = document.getElementById("atmo-emotions");
  const atmoProgression = document.getElementById("atmo-progression");
  const atmoSoundSense = document.getElementById("atmo-sound-sense");
  const atmoGauges = document.getElementById("atmo-gauges");
  const atmoSoundChips = document.getElementById("atmo-sound-chips");
  const atmoSoundHighlights = document.getElementById("atmo-sound-highlights");
  const atmoEnjambments = document.getElementById("atmo-enjambments");
  const atmoVoiceChips = document.getElementById("atmo-voice-chips");
  const tabButtons = document.querySelectorAll("#analysis-tabs [data-tab]");
  const tabFormBtn = document.getElementById("tab-form-btn");

  const figuresCountBadge = document.getElementById("figures-count-badge");
  const figuresFiltersEl = document.getElementById("figures-filters");
  const figuresListEl = document.getElementById("figures-list");
  const figuresEmptyEl = document.getElementById("figures-empty");

  const formDetectedBadge = document.getElementById("form-detected-badge");
  const formDetectedSummary = document.getElementById("form-detected-summary");
  const targetFormSelect = document.getElementById("target-form-select");
  const targetMeterSelect = document.getElementById("target-meter-select");
  const formRulesHint = document.getElementById("form-rules-hint");
  const formStatusBanner = document.getElementById("form-status-banner");
  const formIssuesEl = document.getElementById("form-issues");
  const formDieresisSection = document.getElementById("form-dieresis-section");
  const formDieresisList = document.getElementById("form-dieresis-list");
  const dieresisResetBtn = document.getElementById("dieresis-reset-btn");

  const synonymsPanel = document.getElementById("synonyms-panel");
  const synonymsBackBtn = document.getElementById("synonyms-back-btn");
  const synVerseBadge = document.getElementById("syn-verse-badge");
  const synContextHeader = document.getElementById("syn-context-header");
  const synContextFilters = document.getElementById("syn-context-filters");
  const synTitle = document.getElementById("syn-title");
  const synSubtitle = document.getElementById("syn-subtitle");
  const synSyllFilters = document.getElementById("syn-syll-filters");
  const synRhymeFilter = document.getElementById("syn-rhyme-filter");
  const synSearchForm = document.getElementById("syn-search-form");
  const synSearchInput = document.getElementById("syn-search-input");
  const synFreeSubtitle = document.getElementById("syn-free-subtitle");
  const synFreeFilters = document.getElementById("syn-free-filters");
  const synFreeSyllablesEl = document.getElementById("syn-free-syllables");
  const synFreePosEl = document.getElementById("syn-free-pos");
  const synFreeRhymeFilter = document.getElementById("syn-free-rhyme-filter");
  const synResults = document.getElementById("syn-results");
  const synEmpty = document.getElementById("syn-empty");

  const contextMenu = document.getElementById("context-menu");
  const contextMenuWord = document.getElementById("context-menu-word");
  const ctxSynonymsBtn = document.getElementById("ctx-synonyms-btn");
  const ctxAntonymsBtn = document.getElementById("ctx-antonyms-btn");
  const ctxLexicalFieldBtn = document.getElementById("ctx-lexical-field-btn");
  const ctxRhymesBtn = document.getElementById("ctx-rhymes-btn");
  const ctxDieresisBtn = document.getElementById("ctx-dieresis-btn");
  const ctxDefinitionBtn = document.getElementById("ctx-definition-btn");

  const rewriteMenuBtn = document.getElementById("rewrite-menu-btn");
  const rewriteMenuLabel = document.getElementById("rewrite-menu-label");
  const rewritePopover = document.getElementById("rewrite-popover");
  const settingsBtn = document.getElementById("settings-btn");
  const settingsPopover = document.getElementById("settings-popover");

  const openSynonymsBtn = document.getElementById("open-synonyms-btn");
  const openAntonymsBtn = document.getElementById("open-antonyms-btn");
  const openLexicalFieldBtn = document.getElementById("open-lexical-field-btn");
  const openRhymeDictBtn = document.getElementById("open-rhyme-dict-btn");
  const rhymeDictPanel = document.getElementById("rhyme-dict-panel");
  const rhymeDictBackBtn = document.getElementById("rhyme-dict-back-btn");
  const rhymeDictSoundBadge = document.getElementById("rhyme-dict-sound-badge");
  const rhymeDictForm = document.getElementById("rhyme-dict-form");
  const rhymeDictInput = document.getElementById("rhyme-dict-input");
  const rhymeDictSubtitle = document.getElementById("rhyme-dict-subtitle");
  const rhymeDictQualityEl = document.getElementById("rhyme-dict-quality");
  const rhymeDictSyllablesEl = document.getElementById("rhyme-dict-syllables");
  const rhymeDictGenderEl = document.getElementById("rhyme-dict-gender");
  const rhymeDictPosEl = document.getElementById("rhyme-dict-pos");
  const rhymeDictResultsEl = document.getElementById("rhyme-dict-results");
  const rhymeDictEmptyEl = document.getElementById("rhyme-dict-empty");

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
  const lexFieldsListEl = document.getElementById("lex-fields-list");

  const toggleIpaBtn = document.getElementById("toggle-ipa");
  const clearBtn = document.getElementById("clear-btn");
  const defPopover = document.getElementById("def-popover");

  const defPopoverState = {
    cache: new Map(),
    showTimer: null,
    hideTimer: null,
    abortController: null,
    activeTarget: null,
    isOverPopover: false,
    pinned: false,
  };

  function defCacheKey(meta) {
    const base = (meta.lemma || meta.word || "").trim().toLowerCase();
    return `${base}|${meta.pos || ""}`;
  }

  function positionDefPopoverAtPoint(clientX, clientY) {
    if (defPopover.classList.contains("hidden")) return;
    const popRect = defPopover.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const gap = 12;

    let left = clientX + gap;
    if (left + popRect.width > vw - 8) {
      left = Math.max(8, clientX - popRect.width - gap);
    }
    let top = clientY + gap;
    if (top + popRect.height > vh - 8) {
      top = Math.max(8, clientY - popRect.height - gap);
    }

    defPopover.style.left = `${Math.round(left)}px`;
    defPopover.style.top = `${Math.round(top)}px`;
  }

  function bindDefPopoverClose() {
    const closeBtn = defPopover.querySelector("[data-def-close]");
    if (closeBtn) {
      closeBtn.addEventListener("click", () => {
        hideDefPopoverImmediate();
      });
    }
  }

  function positionDefPopover(anchorEl) {
    if (!anchorEl || defPopover.classList.contains("hidden")) return;
    const itemRect = anchorEl.getBoundingClientRect();
    const popRect = defPopover.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const gap = 10;

    let left;
    let top;
    if (itemRect.left >= popRect.width + 18) {
      left = itemRect.left - popRect.width - gap;
      top = Math.min(Math.max(8, itemRect.top), Math.max(8, vh - popRect.height - 8));
    } else {
      left = Math.min(Math.max(8, itemRect.left), Math.max(8, vw - popRect.width - 8));
      const spaceBelow = vh - itemRect.bottom - gap;
      if (spaceBelow >= popRect.height + 8 || itemRect.top < popRect.height + 16) {
        top = Math.min(itemRect.bottom + gap, Math.max(8, vh - popRect.height - 8));
      } else {
        top = Math.max(8, itemRect.top - popRect.height - gap);
      }
    }

    defPopover.style.left = `${Math.round(left)}px`;
    defPopover.style.top = `${Math.round(top)}px`;
  }

  function renderDefPopoverHeader(meta, data = null) {
    const ipa = meta.ipa || (data && data.ipa) || "";
    const ipaText = ipa
      ? (ipa.startsWith("[") ? ipa : `[${ipa}]`)
      : "";
    const ipaHtml = ipaText
      ? `<span class="def-popover-ipa">${escapeHtml(ipaText)}</span>`
      : "";
    const lookupTerm = data && data.lookup_term ? data.lookup_term : "";
    const lemmaHtml =
      lookupTerm && lookupTerm.toLowerCase() !== meta.word.toLowerCase()
        ? `<span class="def-popover-lemma">← ${escapeHtml(lookupTerm)}</span>`
        : "";
    const closeHtml = defPopoverState.pinned
      ? '<button type="button" class="def-popover-close" data-def-close aria-label="Fermer">×</button>'
      : "";
    const rightHtml =
      lemmaHtml || closeHtml
        ? `<div class="def-popover-head-right">${lemmaHtml}${closeHtml}</div>`
        : "";
    return (
      `<div class="def-popover-head">` +
      `<div class="def-popover-title">` +
      `<span class="def-popover-word">${escapeHtml(meta.word)}</span>` +
      `${ipaHtml}` +
      `</div>` +
      `${rightHtml}` +
      `</div>`
    );
  }

  function renderDefPopoverLoading(meta) {
    defPopover.innerHTML =
      renderDefPopoverHeader(meta) +
      '<p class="def-popover-status">Chargement de la définition…</p>';
    defPopover.classList.remove("hidden");
    defPopover.setAttribute("aria-hidden", "false");
    bindDefPopoverClose();
  }

  function renderDefPopoverData(meta, data) {
    let bodyHtml = "";
    if (!data || data.offline) {
      bodyHtml =
        '<p class="def-popover-status">' +
        "Définition indisponible (hors-ligne ou délai dépassé)." +
        "</p>";
    } else if (!data.found || !Array.isArray(data.sections) || !data.sections.length) {
      bodyHtml =
        '<p class="def-popover-status">' +
        "Aucune définition trouvée sur le Wiktionnaire." +
        "</p>";
    } else {
      bodyHtml = data.sections
        .slice(0, 2)
        .map((sec) => {
          const items = (sec.definitions || [])
            .slice(0, 3)
            .map((defText) => `<li>${escapeHtml(defText)}</li>`)
            .join("");
          return (
            `<div class="def-popover-section">` +
            `<span class="def-popover-pos">${escapeHtml(sec.pos)}</span>` +
            `<ol class="def-popover-list">${items}</ol>` +
            `</div>`
          );
        })
        .join("");
    }

    const footerHtml =
      data && data.source_url
        ? `<div class="def-popover-footer">` +
          `<a class="def-popover-link" href="${escapeHtml(data.source_url)}"` +
          ` target="_blank" rel="noopener noreferrer">Wiktionnaire ↗</a>` +
          `</div>`
        : "";

    defPopover.innerHTML = renderDefPopoverHeader(meta, data) + bodyHtml + footerHtml;
    defPopover.classList.remove("hidden");
    defPopover.setAttribute("aria-hidden", "false");
    bindDefPopoverClose();
  }

  function hideDefPopoverImmediate() {
    clearTimeout(defPopoverState.showTimer);
    clearTimeout(defPopoverState.hideTimer);
    defPopoverState.showTimer = null;
    defPopoverState.hideTimer = null;
    if (defPopoverState.abortController) {
      defPopoverState.abortController.abort();
      defPopoverState.abortController = null;
    }
    defPopoverState.activeTarget = null;
    defPopoverState.isOverPopover = false;
    defPopoverState.pinned = false;
    defPopover.classList.add("hidden");
    defPopover.setAttribute("aria-hidden", "true");
  }

  function scheduleHideDefPopover(delay = 160) {
    if (defPopoverState.pinned) return;
    clearTimeout(defPopoverState.showTimer);
    defPopoverState.showTimer = null;
    clearTimeout(defPopoverState.hideTimer);
    defPopoverState.hideTimer = setTimeout(() => {
      if (!defPopoverState.isOverPopover && !defPopoverState.pinned) {
        hideDefPopoverImmediate();
      }
    }, delay);
  }

  function scheduleShowDefPopover(anchorEl, meta) {
    clearTimeout(defPopoverState.hideTimer);
    defPopoverState.hideTimer = null;
    clearTimeout(defPopoverState.showTimer);

    const key = defCacheKey(meta);
    const hasCached = defPopoverState.cache.has(key);
    const delay = hasCached ? 180 : 300;

    defPopoverState.showTimer = setTimeout(async () => {
      defPopoverState.pinned = false;
      defPopoverState.activeTarget = anchorEl;
      if (defPopoverState.cache.has(key)) {
        renderDefPopoverData(meta, defPopoverState.cache.get(key));
        positionDefPopover(anchorEl);
        return;
      }

      if (defPopoverState.abortController) {
        defPopoverState.abortController.abort();
      }
      const controller = new AbortController();
      defPopoverState.abortController = controller;

      renderDefPopoverLoading(meta);
      positionDefPopover(anchorEl);

      const params = new URLSearchParams({ word: meta.word });
      if (meta.lemma) params.set("lemma", meta.lemma);
      if (meta.pos) params.set("pos", meta.pos);

      try {
        const response = await fetch(`/api/definitions?${params.toString()}`, {
          signal: controller.signal,
        });
        if (!response.ok) {
          throw new Error(`HTTP ${response.status}`);
        }
        const data = await response.json();
        if (defPopoverState.abortController !== controller) return;
        if (!data.offline) {
          defPopoverState.cache.set(key, data);
        }
        if (defPopoverState.activeTarget === anchorEl) {
          renderDefPopoverData(meta, data);
          positionDefPopover(anchorEl);
        }
      } catch (err) {
        if (err.name === "AbortError") return;
        if (defPopoverState.activeTarget === anchorEl) {
          renderDefPopoverData(meta, { found: false, offline: true });
          positionDefPopover(anchorEl);
        }
      }
    }, delay);
  }

  function bindDefinitionHover(el, meta) {
    if (!el || !meta || !meta.word) return;
    el.addEventListener("mouseenter", () => {
      scheduleShowDefPopover(el, meta);
    });
    el.addEventListener("mouseleave", () => {
      scheduleHideDefPopover();
    });
  }

  defPopover.addEventListener("mouseenter", () => {
    defPopoverState.isOverPopover = true;
    clearTimeout(defPopoverState.hideTimer);
    defPopoverState.hideTimer = null;
  });

  async function openEditorDefinitionPopover(target) {
    clearTimeout(defPopoverState.showTimer);
    clearTimeout(defPopoverState.hideTimer);
    defPopoverState.showTimer = null;
    defPopoverState.hideTimer = null;
    if (defPopoverState.abortController) {
      defPopoverState.abortController.abort();
    }
    const controller = new AbortController();
    defPopoverState.abortController = controller;
    defPopoverState.activeTarget = null;
    defPopoverState.pinned = true;

    const meta = { word: target.word };
    renderDefPopoverLoading(meta);
    positionDefPopoverAtPoint(target.clientX, target.clientY);

    try {
      const response = await fetch("/api/definitions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          word: target.word,
          text: poemInput.value,
          line_number: target.lineNumber,
          char_offset: target.charOffset,
        }),
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const data = await response.json();
      if (defPopoverState.abortController !== controller) return;
      renderDefPopoverData({ word: target.word, ipa: data.ipa }, data);
      positionDefPopoverAtPoint(target.clientX, target.clientY);
    } catch (err) {
      if (err.name === "AbortError") return;
      if (defPopoverState.abortController === controller) {
        renderDefPopoverData(meta, { found: false, offline: true });
        positionDefPopoverAtPoint(target.clientX, target.clientY);
      }
    }
  }

  defPopover.addEventListener("mouseleave", () => {
    defPopoverState.isOverPopover = false;
    if (!defPopoverState.pinned) {
      scheduleHideDefPopover(120);
    }
  });

  const ISSUE_CATEGORY_LABELS = {
    structure: "Structure",
    meter: "Mètre",
    rhyme: "Rime",
    gender: "Genre",
    hiatus: "Hiatus",
    caesura: "Césure",
  };

  const DEFAULT_METER_BY_FORM = {
    libre: "libre",
    haiku: "libre",
    tanka: "libre",
    sonnet: "12",
    sonnet_libre: "12",
    quatrains: "isometric",
    distiques: "12",
  };

  const FIXED_METER_LABELS = {
    haiku: "5–7–5 (fixe)",
    tanka: "5–7–5–7–7 (fixe)",
  };

  function setActiveTab(tab) {
    state.activeTab = tab;
    tabButtons.forEach((btn) => {
      const isActive = btn.dataset.tab === tab;
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-selected", String(isActive));
    });
    rhymesCard.classList.toggle("hidden", tab !== "rhymes");
    formCard.classList.toggle("hidden", tab !== "form");
    figuresCard.classList.toggle("hidden", tab !== "figures");
    lexicalCard.classList.toggle("hidden", tab !== "lexical");
    atmosphereCard.classList.toggle("hidden", tab !== "atmosphere");
  }

  function syncMeterSelectForForm() {
    const fixedLabel = FIXED_METER_LABELS[state.targetForm];
    const existingFixed = targetMeterSelect.querySelector('option[data-fixed="true"]');
    if (existingFixed) {
      existingFixed.remove();
    }
    if (fixedLabel) {
      const opt = document.createElement("option");
      opt.value = "libre";
      opt.textContent = fixedLabel;
      opt.dataset.fixed = "true";
      targetMeterSelect.prepend(opt);
      targetMeterSelect.value = "libre";
      targetMeterSelect.disabled = true;
    } else {
      targetMeterSelect.disabled = false;
      targetMeterSelect.value = state.targetMeter;
    }
  }

  function focusEditorLine(lineNumber, span = null) {
    if (!lineNumber || lineNumber < 1) return;
    const lineH =
      parseFloat(getComputedStyle(editorFrame).getPropertyValue("--line-h")) || 32;
    const targetTop = Math.max(0, (lineNumber - 1) * lineH - lineH * 1.5);
    editorScroll.scrollTo({ top: targetTop, behavior: "smooth" });

    // Place caret at start of the target line
    const lines = poemInput.value.split("\n");
    if (lineNumber <= lines.length) {
      let charPos = 0;
      for (let i = 0; i < lineNumber - 1; i += 1) {
        charPos += lines[i].length + 1;
      }
      poemInput.focus({ preventScroll: true });
      poemInput.setSelectionRange(charPos, charPos);
    }

    state.focusLine = lineNumber;
    state.focusSpan =
      span && span.start != null && span.end != null
        ? { lineNumber, start: span.start, end: span.end }
        : null;
    renderEditorTracks();
    clearTimeout(state.focusTimer);
    state.focusTimer = setTimeout(() => {
      state.focusLine = null;
      state.focusSpan = null;
      renderEditorTracks();
    }, 2200);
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

  function toggleDieresisWord(wordKey, targetMode, defaultMode) {
    const key = String(wordKey || "").toLowerCase();
    if (!key) return;
    if (targetMode === defaultMode) {
      delete state.dieresisOverrides[key];
    } else {
      state.dieresisOverrides[key] = targetMode;
    }
    scheduleAnalyze(0);
  }

  function findDieresisCandidateAt(lineNumber, charOffset) {
    if (
      state.syllableMode !== "metric" ||
      !state.lastData ||
      !state.lastData.form ||
      !Array.isArray(state.lastData.form.dieresis_candidates)
    ) {
      return null;
    }
    return (
      state.lastData.form.dieresis_candidates.find(
        (d) =>
          d.line_number === lineNumber &&
          d.start != null &&
          d.end != null &&
          charOffset >= d.start &&
          charOffset <= d.end
      ) || null
    );
  }

  function buildDieresisLineHtml(rawLine, candidates) {
    if (!candidates || !candidates.length || !rawLine) return "";
    const len = rawLine.length;
    const sorted = candidates
      .filter((d) => d.start != null && d.end != null && d.start >= 0 && d.end > d.start && d.end <= len)
      .sort((a, b) => a.start - b.start);
    if (!sorted.length) return "";
    let cursor = 0;
    let html = "";
    sorted.forEach((d) => {
      if (d.start < cursor) return;
      html += escapeHtml(rawLine.slice(cursor, d.start));
      const cls = d.is_overridden ? "dieresis-word is-overridden" : "dieresis-word";
      html += `<span class="${cls}">${escapeHtml(rawLine.slice(d.start, d.end))}</span>`;
      cursor = d.end;
    });
    html += escapeHtml(rawLine.slice(cursor));
    return html;
  }

  function buildCaesuraLineHtml(rawLine, caesura) {
    if (!caesura || !rawLine) return "";
    const len = rawLine.length;
    const cut = caesura.cut_char;
    const hasCut = cut != null && cut >= 0 && cut <= len;
    const isSpaceAtCut = hasCut && cut < len && rawLine[cut] === " ";
    const invClass = caesura.is_valid ? "" : " is-invalid";

    const renderMark = () =>
      isSpaceAtCut
        ? `<span class="caesura-space${invClass}"> </span>`
        : `<span class="caesura-zero-mark${invClass}"></span>`;

    if (
      !caesura.is_valid &&
      caesura.start != null &&
      caesura.end != null &&
      caesura.start >= 0 &&
      caesura.end > caesura.start &&
      caesura.end <= len
    ) {
      const start = caesura.start;
      const end = caesura.end;
      let html =
        escapeHtml(rawLine.slice(0, start)) +
        `<span class="caesura-fault-word">${escapeHtml(rawLine.slice(start, end))}</span>`;
      if (hasCut && cut >= end) {
        const afterEnd = isSpaceAtCut ? cut + 1 : cut;
        html +=
          escapeHtml(rawLine.slice(end, cut)) +
          renderMark() +
          escapeHtml(rawLine.slice(afterEnd));
      } else {
        html += escapeHtml(rawLine.slice(end));
      }
      return html;
    }

    if (!hasCut) return "";
    const afterCut = isSpaceAtCut ? cut + 1 : cut;
    return (
      escapeHtml(rawLine.slice(0, cut)) +
      renderMark() +
      escapeHtml(rawLine.slice(afterCut))
    );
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
    const expectedByLine =
      (state.lastData &&
        state.lastData.form &&
        state.lastData.form.expected_syllables_by_line) ||
      {};
    const caesuraByLine = new Map();
    const dieresisByLine = new Map();
    if (state.syllableMode === "metric" && state.lastData && state.lastData.form) {
      if (Array.isArray(state.lastData.form.caesuras)) {
        state.lastData.form.caesuras.forEach((c) => {
          if (c.line_number != null) {
            caesuraByLine.set(c.line_number, c);
          }
        });
      }
      if (Array.isArray(state.lastData.form.dieresis_candidates)) {
        state.lastData.form.dieresis_candidates.forEach((d) => {
          if (d.line_number != null) {
            if (!dieresisByLine.has(d.line_number)) {
              dieresisByLine.set(d.line_number, []);
            }
            dieresisByLine.get(d.line_number).push(d);
          }
        });
      }
    }

    const activeFig = state.hoverFigure || state.lockedFigure;
    const activeFigureLines = new Set(
      activeFig && Array.isArray(activeFig.lineNumbers)
        ? activeFig.lineNumbers
        : []
    );
    const activeFigureCat =
      activeFig && activeFig.category ? `cat-${activeFig.category}` : "";

    const gutterHtml = [];
    const backdropHtml = [];
    const marginHtml = [];

    for (let lineNo = 1; lineNo <= lineCount; lineNo += 1) {
      const verse = verseByLine.get(lineNo);
      const labelAttr = verse
        ? ` data-rhyme-line="${escapeHtml(verse.rhyme_label)}"`
        : "";
      const focusClasses = [
        state.focusLine === lineNo ? "is-issue-focus" : "",
        activeFigureLines.has(lineNo) ? `is-figure-focus ${activeFigureCat}` : "",
      ]
        .filter(Boolean)
        .join(" ");
      const focusAttr = focusClasses ? ` ${focusClasses}` : "";
      gutterHtml.push(
        `<div class="gutter-line${focusAttr}"${labelAttr}>${lineNo}</div>`
      );

      if (!verse) {
        backdropHtml.push(
          `<div class="backdrop-row${focusAttr}"><div class="backdrop-hl-line"></div></div>`
        );
        marginHtml.push('<div class="margin-row"></div>');
        continue;
      }

      const ipaHtml = state.showIpa
        ? `<span class="backdrop-ipa${verse.has_unknown ? " has-unknown" : ""}">${escapeHtml(verse.ipa || "")}</span>`
        : "";
      const caesura = caesuraByLine.get(lineNo);
      const caesuraHtml = caesura
        ? `<div class="backdrop-caesura-line">${buildCaesuraLineHtml(rawLines[lineNo - 1] || "", caesura)}</div>`
        : "";
      const lineDieresis = dieresisByLine.get(lineNo);
      const dieresisHtml =
        lineDieresis && lineDieresis.length
          ? `<div class="backdrop-dieresis-line">${buildDieresisLineHtml(rawLines[lineNo - 1] || "", lineDieresis)}</div>`
          : "";
      backdropHtml.push(
        `<div class="backdrop-row${focusAttr}"${labelAttr}>` +
          `<div class="backdrop-hl-line"></div>${dieresisHtml}${caesuraHtml}${ipaHtml}</div>`
      );

      const c = rhymeColor(verse.rhyme_label);
      const syllText = verse.nb_unknown ? `${verse.nb_syll}+` : `${verse.nb_syll}`;
      const expectedSyll = expectedByLine[String(lineNo)];
      const isMeterMismatch =
        expectedSyll != null &&
        !verse.nb_unknown &&
        verse.nb_syll !== expectedSyll;
      let syllClass = "syll-pill";
      let syllTitle = `${verse.nb_syll} syllabes`;
      if (verse.nb_unknown) {
        syllClass = "syll-pill is-unknown";
        syllTitle = `${verse.nb_unknown} mot(s) inconnu(s)`;
      } else if (isMeterMismatch) {
        syllClass = "syll-pill is-meter-mismatch";
        syllTitle = `${verse.nb_syll} syllabes (${expectedSyll} attendues)`;
        if (verse.nb_estimated > 0) {
          syllTitle += ` (dont ${verse.nb_estimated} mot(s) estimé(s))`;
        }
      } else if (verse.nb_estimated > 0) {
        syllClass = "syll-pill is-estimated";
        syllTitle = `${verse.nb_syll} syllabes (dont ${verse.nb_estimated} mot(s) estimé(s))`;
      }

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
    updateFigureHighlight();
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

  const RELATION_META = {
    synonyms: {
      title: "Synonymes",
      badgeUnit: "syn.",
      emptyFree: "Tapez un mot pour explorer ses synonymes.",
      emptyNoMatch: "Aucun synonyme trouvé pour",
      emptyFiltered: "Aucun synonyme ne correspond à ces filtres.",
      emptyContext: "Aucun synonyme trouvé dans le thésaurus.",
      placeholder: "Mot à explorer (ex. sombre, lumière)…",
    },
    antonyms: {
      title: "Antonymes",
      badgeUnit: "ant.",
      emptyFree: "Tapez un mot pour explorer ses antonymes.",
      emptyNoMatch: "Aucun antonyme trouvé pour",
      emptyFiltered: "Aucun antonyme ne correspond à ces filtres.",
      emptyContext: "Aucun antonyme trouvé pour ce mot.",
      placeholder: "Mot à opposer (ex. lumière, doux)…",
    },
    lexical_field: {
      title: "Champ lexical",
      badgeUnit: "mots",
      emptyFree: "Tapez un mot pour explorer son champ lexical.",
      emptyNoMatch: "Aucun mot proche trouvé pour",
      emptyFiltered: "Aucun mot ne correspond à ces filtres.",
      emptyContext: "Aucun mot du champ lexical trouvé.",
      placeholder: "Mot-pivot (ex. mer, nuit, musique)…",
    },
  };

  function currentRelationMeta() {
    return RELATION_META[state.synRelation] || RELATION_META.synonyms;
  }

  function renderLexicalFields(fields) {
    if (!lexFieldsListEl) return;
    if (!fields || !fields.length) {
      lexFieldsListEl.innerHTML =
        '<p class="empty-note">Aucun regroupement net détecté.</p>';
      return;
    }
    lexFieldsListEl.innerHTML = fields
      .map((field, idx) => {
        const key = `lexfield:${field.label}:${field.lemmas.join(",")}`;
        const isLocked = state.lockedFigureKey === key;
        const pct = Math.round((field.cohesion || 0) * 100);
        return (
          `<button type="button" class="lex-field-btn${isLocked ? " active" : ""}"` +
          ` data-lex-idx="${idx}" data-lex-key="${escapeHtml(key)}"` +
          ` title="Cohésion sémantique : ${pct} %">` +
          `<div class="lex-field-head">` +
          `<span class="lex-field-label">${escapeHtml(field.label)}</span>` +
          `<span class="lex-field-count">${field.lemmas.length} termes</span>` +
          `</div>` +
          `<div class="lex-field-words">${escapeHtml(field.words.join(", "))}</div>` +
          `</button>`
        );
      })
      .join("");

    lexFieldsListEl.querySelectorAll("[data-lex-idx]").forEach((btn) => {
      const field = fields[Number(btn.dataset.lexIdx)];
      const key = btn.dataset.lexKey;
      if (!field) return;
      btn.addEventListener("mouseenter", () => {
        state.hoverFigure = {
          lineNumbers: field.line_numbers || [],
          spans: field.spans || [],
          category: "imagery",
        };
        updateFigureHighlight();
      });
      btn.addEventListener("mouseleave", () => {
        state.hoverFigure = null;
        updateFigureHighlight();
      });
      btn.addEventListener("click", () => {
        if (state.lockedFigureKey === key) {
          state.lockedFigureKey = null;
          state.lockedFigure = null;
        } else {
          state.lockedFigureKey = key;
          state.lockedFigure = {
            lineNumbers: field.line_numbers || [],
            spans: field.spans || [],
            category: "imagery",
          };
          if (field.line_numbers && field.line_numbers.length) {
            const firstLine = Math.min(...field.line_numbers);
            const lineH =
              parseFloat(getComputedStyle(editorFrame).getPropertyValue("--line-h")) ||
              32;
            const targetTop = Math.max(0, (firstLine - 1) * lineH - lineH * 1.5);
            editorScroll.scrollTo({ top: targetTop, behavior: "smooth" });
          }
        }
        lexFieldsListEl.querySelectorAll(".lex-field-btn").forEach((el) => {
          el.classList.toggle("active", el.dataset.lexKey === state.lockedFigureKey);
        });
        updateFigureHighlight();
      });
    });
  }

  function renderLexical(lexical) {
    if (!lexical) {
      statTokens.textContent = "0";
      statWords.textContent = "0";
      statDistinct.textContent = "0";
      statPunct.textContent = "0";
      topWordsEl.innerHTML = '<p class="empty-note">aucun</p>';
      topLemmasEl.innerHTML = '<p class="empty-note">aucun</p>';
      renderLexicalFields([]);
      return;
    }
    statTokens.textContent = String(lexical.nb_tokens);
    statWords.textContent = String(lexical.nb_words);
    statDistinct.textContent = String(lexical.nb_distinct_words);
    statPunct.textContent = String(lexical.nb_punctuation);
    renderFreqBars(topWordsEl, lexical.top_words);
    renderFreqBars(topLemmasEl, lexical.top_lemmas);
    renderLexicalFields(lexical.lexical_fields || []);
  }

  function renderDieresisSection(form) {
    if (!formDieresisSection || !formDieresisList) return;
    const allCands =
      state.syllableMode === "metric" && form && Array.isArray(form.dieresis_candidates)
        ? form.dieresis_candidates
        : [];
    if (!allCands.length) {
      formDieresisSection.classList.add("hidden");
      formDieresisList.innerHTML = "";
      return;
    }

    const grouped = new Map();
    allCands.forEach((cand) => {
      const key = cand.word.toLowerCase();
      if (!grouped.has(key)) {
        grouped.set(key, {
          key,
          word: cand.word,
          cluster: cand.cluster,
          defaultMode: cand.default_mode,
          activeMode: cand.active_mode,
          isOverridden: cand.is_overridden,
          synSyll:
            cand.default_mode === "syneresis"
              ? cand.default_syllables
              : cand.alt_syllables,
          dieSyll:
            cand.default_mode === "dieresis"
              ? cand.default_syllables
              : cand.alt_syllables,
          occurrences: [],
        });
      }
      grouped.get(key).occurrences.push(cand);
    });

    const hasOverride = Array.from(grouped.values()).some((g) => g.isOverridden);
    dieresisResetBtn.classList.toggle("hidden", !hasOverride);
    formDieresisSection.classList.remove("hidden");

    formDieresisList.innerHTML = Array.from(grouped.values())
      .map((item) => {
        const synActive = item.activeMode === "syneresis";
        const dieActive = item.activeMode === "dieresis";
        const occCount = item.occurrences.length;
        const occTitle =
          occCount > 1 ? ` title="${occCount} occurrences dans le poème"` : "";
        return (
          `<div class="dieresis-row${item.isOverridden ? " is-overridden" : ""}" data-die-key="${escapeHtml(item.key)}"${occTitle}>` +
          `<div class="dieresis-word-info">` +
          `<span class="dieresis-word-label">${escapeHtml(item.word)}</span>` +
          `<span class="dieresis-cluster-tag">${escapeHtml(item.cluster)}</span>` +
          `</div>` +
          `<div class="dieresis-toggle" role="group" aria-label="Scansion de ${escapeHtml(item.word)}">` +
          `<button type="button" class="dieresis-opt${synActive ? " active" : ""}" data-die-word="${escapeHtml(item.key)}" data-die-mode="syneresis" data-die-default="${item.defaultMode}" aria-pressed="${synActive}">Syn. · ${item.synSyll}</button>` +
          `<button type="button" class="dieresis-opt${dieActive ? " active" : ""}" data-die-word="${escapeHtml(item.key)}" data-die-mode="dieresis" data-die-default="${item.defaultMode}" aria-pressed="${dieActive}">Diér. · ${item.dieSyll}</button>` +
          `</div>` +
          `</div>`
        );
      })
      .join("");

    formDieresisList.querySelectorAll(".dieresis-opt").forEach((btn) => {
      btn.addEventListener("click", () => {
        toggleDieresisWord(
          btn.dataset.dieWord,
          btn.dataset.dieMode,
          btn.dataset.dieDefault
        );
      });
    });

    formDieresisList.querySelectorAll(".dieresis-row").forEach((row) => {
      const entry = grouped.get(row.dataset.dieKey);
      if (!entry) return;
      const lineNumbers = [
        ...new Set(entry.occurrences.map((o) => o.line_number).filter(Boolean)),
      ];
      const spans = entry.occurrences
        .filter((o) => o.start != null && o.end != null)
        .map((o) => ({ line_number: o.line_number, start: o.start, end: o.end }));
      row.addEventListener("mouseenter", () => {
        state.hoverFigure = {
          lineNumbers,
          spans,
          category: "sound",
        };
        updateFigureHighlight();
      });
      row.addEventListener("mouseleave", () => {
        state.hoverFigure = null;
        updateFigureHighlight();
      });
    });
  }

  function renderForm(form) {
    if (!form || !form.total_verses) {
      tabFormBtn.textContent = "Forme";
      formDetectedBadge.textContent = "—";
      formDetectedSummary.textContent =
        "Écrivez un poème pour détecter automatiquement sa forme.";
      formRulesHint.textContent = form ? form.target_rules_summary || "" : "";
      formStatusBanner.className = "form-status-banner is-neutral";
      formStatusBanner.textContent =
        state.targetForm === "libre" && state.targetMeter === "libre"
          ? "Aucun objectif imposé : vous écrivez librement."
          : "En attente de texte pour vérifier cet objectif.";
      formIssuesEl.innerHTML = "";
      renderDieresisSection(null);
      return;
    }

    renderDieresisSection(form);

    formDetectedBadge.textContent = form.detected_form_label;
    const structStr = (form.stanza_structure || []).join("–");
    const stanzaCount = (form.stanza_structure || []).length;
    const stanzaLabel = stanzaCount <= 1 ? "strophe" : "strophes";
    formDetectedSummary.textContent =
      `Mètre détecté : ${form.detected_meter_label} · ` +
      `${stanzaCount} ${stanzaLabel} (${structStr})`;
    formRulesHint.textContent = form.target_rules_summary || "";

    const errorCount = form.error_count || 0;
    const warningCount = form.warning_count || 0;

    if (form.is_active_target && errorCount > 0) {
      tabFormBtn.textContent = `Forme (${errorCount})`;
    } else {
      tabFormBtn.textContent = "Forme";
    }

    let issues = form.issues || [];
    if (!form.is_active_target) {
      const freeHiatuses = form.hiatuses || [];
      const freeFaultyCaesuras = (form.caesuras || []).filter((c) => !c.is_valid);
      formStatusBanner.className = "form-status-banner is-neutral";
      if (freeHiatuses.length > 0 || freeFaultyCaesuras.length > 0) {
        const parts = [];
        if (freeHiatuses.length > 0) {
          parts.push(
            `${freeHiatuses.length} hiatus`
          );
        }
        if (freeFaultyCaesuras.length > 0) {
          const n = freeFaultyCaesuras.length;
          parts.push(`${n} césure${n > 1 ? "s" : ""} fautive${n > 1 ? "s" : ""}`);
        }
        formStatusBanner.textContent =
          `Forme libre · ${parts.join(" · ")} en mode métrique.`;
        issues = [
          ...freeFaultyCaesuras.map((c) => ({
            category: "caesura",
            severity: "warning",
            message:
              c.message ||
              `Vers ${c.verse_index} : coupe fautive à la ${c.cut_syllable}e syllabe.`,
            line_number: c.line_number,
            start: c.start,
            end: c.end,
          })),
          ...freeHiatuses.map((h) => ({
            category: "hiatus",
            severity: "warning",
            message: `Vers ${h.verse_index} : hiatus entre « ${h.left_word} » et « ${h.right_word} ».`,
            line_number: h.line_number,
            start: h.start,
            end: h.end,
          })),
        ];
        issues.sort(
          (a, b) => (a.line_number || 0) - (b.line_number || 0)
        );
      } else {
        formStatusBanner.textContent =
          "Aucun objectif imposé : vous écrivez librement.";
        formIssuesEl.innerHTML = "";
        return;
      }
    } else if (form.is_valid) {
      formStatusBanner.className = "form-status-banner is-valid";
      formStatusBanner.textContent =
        warningCount > 0
          ? `Conforme à l'objectif (${warningCount} conseil${warningCount > 1 ? "s" : ""})`
          : "Conforme à l'objectif choisi.";
    } else {
      const warnSuffix =
        warningCount > 0
          ? ` · ${warningCount} conseil${warningCount > 1 ? "s" : ""}`
          : "";
      formStatusBanner.className = "form-status-banner is-invalid";
      formStatusBanner.textContent =
        `${errorCount} écart${errorCount > 1 ? "s" : ""}${warnSuffix}`;
    }

    if (!issues.length) {
      formIssuesEl.innerHTML = "";
      return;
    }

    formIssuesEl.innerHTML = issues
      .map((issue, idx) => {
        const badgeClass =
          issue.severity === "error"
            ? "issue-badge is-error"
            : "issue-badge is-warning";
        const catLabel = ISSUE_CATEGORY_LABELS[issue.category] || issue.category;
        const inner =
          `<span class="${badgeClass}">${escapeHtml(catLabel)}</span>` +
          `<span>${escapeHtml(issue.message)}</span>`;
        if (issue.line_number != null) {
          const spanAttrs =
            issue.start != null && issue.end != null
              ? ` data-issue-start="${issue.start}" data-issue-end="${issue.end}"`
              : "";
          return (
            `<button type="button" class="form-issue-item form-issue-btn"` +
            ` data-issue-line="${issue.line_number}" data-issue-idx="${idx}"` +
            `${spanAttrs}` +
            ` title="Aller à la ligne ${issue.line_number}">${inner}</button>`
          );
        }
        return `<div class="form-issue-item">${inner}</div>`;
      })
      .join("");

    formIssuesEl.querySelectorAll("[data-issue-line]").forEach((btn) => {
      const lineNo = Number(btn.dataset.issueLine);
      const hasSpan =
        btn.dataset.issueStart != null && btn.dataset.issueEnd != null;
      const span = hasSpan
        ? {
            lineNumber: lineNo,
            start: Number(btn.dataset.issueStart),
            end: Number(btn.dataset.issueEnd),
          }
        : null;
      if (span) {
        btn.addEventListener("mouseenter", () => {
          state.hoverIssueSpan = span;
          updateFigureHighlight();
        });
        btn.addEventListener("mouseleave", () => {
          state.hoverIssueSpan = null;
          updateFigureHighlight();
        });
      }
      btn.addEventListener("click", () => {
        focusEditorLine(lineNo, span);
      });
    });
  }

  const FIGURE_FILTER_DEFS = [
    { key: "all", label: "Toutes" },
    { key: "sound", label: "Sonorités" },
    { key: "repetition", label: "Construction" },
    { key: "imagery", label: "Images" },
  ];

  function buildHighlightLineHtml(rawLine, spans, category) {
    if (!rawLine || !spans || !spans.length) return "";
    const len = rawLine.length;
    const clamped = spans
      .map((sp) => [
        Math.max(0, Math.min(len, sp.start)),
        Math.max(0, Math.min(len, sp.end)),
      ])
      .filter(([s, e]) => e > s)
      .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    if (!clamped.length) return "";

    const merged = [clamped[0]];
    for (let i = 1; i < clamped.length; i += 1) {
      const prev = merged[merged.length - 1];
      const cur = clamped[i];
      if (cur[0] <= prev[1]) {
        prev[1] = Math.max(prev[1], cur[1]);
      } else {
        merged.push(cur);
      }
    }

    const markClass =
      category === "issue"
        ? "issue-word-mark"
        : `figure-word-mark${category ? ` cat-${escapeHtml(category)}` : ""}`;
    let out = "";
    let cursor = 0;
    for (const [start, end] of merged) {
      if (start > cursor) {
        out += escapeHtml(rawLine.slice(cursor, start));
      }
      out += `<mark class="${markClass}">${escapeHtml(rawLine.slice(start, end))}</mark>`;
      cursor = end;
    }
    if (cursor < len) {
      out += escapeHtml(rawLine.slice(cursor));
    }
    return out;
  }

  function updateFigureHighlight() {
    const activeFig = state.hoverFigure || state.lockedFigure;
    const activeLines = new Set(
      activeFig && Array.isArray(activeFig.lineNumbers)
        ? activeFig.lineNumbers
        : []
    );
    const activeCat =
      activeFig && activeFig.category ? `cat-${activeFig.category}` : "";

    const spansByLine = new Map();
    if (activeFig && Array.isArray(activeFig.spans)) {
      activeFig.spans.forEach((sp) => {
        if (!spansByLine.has(sp.line_number)) {
          spansByLine.set(sp.line_number, []);
        }
        spansByLine.get(sp.line_number).push(sp);
      });
    }

    const rawLines = poemInput.value.split("\n");
    const gutterRows = gutterContent.querySelectorAll(".gutter-line");
    const backdropRows = backdropContent.querySelectorAll(".backdrop-row");

    gutterRows.forEach((row, idx) => {
      const lineNo = idx + 1;
      const isActive = activeLines.has(lineNo);
      row.classList.remove("cat-sound", "cat-repetition", "cat-imagery");
      row.classList.toggle("is-figure-focus", isActive);
      if (isActive && activeCat) {
        row.classList.add(activeCat);
      }
    });

    backdropRows.forEach((row, idx) => {
      const lineNo = idx + 1;
      const isActive = activeLines.has(lineNo);
      row.classList.remove("cat-sound", "cat-repetition", "cat-imagery");
      row.classList.toggle("is-figure-focus", isActive);
      if (isActive && activeCat) {
        row.classList.add(activeCat);
      }
      const hlLayer = row.querySelector(".backdrop-hl-line");
      if (hlLayer) {
        const lineSpans = spansByLine.get(lineNo);
        const activeIssue = state.hoverIssueSpan || state.focusSpan;
        if (isActive && lineSpans && lineSpans.length) {
          hlLayer.innerHTML = buildHighlightLineHtml(
            rawLines[idx] || "",
            lineSpans,
            activeFig.category
          );
        } else if (activeIssue && activeIssue.lineNumber === lineNo) {
          hlLayer.innerHTML = buildHighlightLineHtml(
            rawLines[idx] || "",
            [activeIssue],
            "issue"
          );
        } else {
          hlLayer.innerHTML = "";
        }
      }
    });
  }

  function renderFigures(figures) {
    const items = (figures && figures.items) || [];
    const total = figures ? figures.total || 0 : 0;
    const counts = (figures && figures.counts_by_category) || {};

    figuresCountBadge.textContent = String(total);

    figuresFiltersEl.innerHTML = FIGURE_FILTER_DEFS.map((def) => {
      const c = def.key === "all" ? total : counts[def.key] || 0;
      const isActive = state.figureCategoryFilter === def.key;
      return (
        `<button type="button" class="fig-filter-pill${isActive ? " active" : ""}"` +
        ` data-fig-cat="${def.key}">${escapeHtml(def.label)} (${c})</button>`
      );
    }).join("");

    figuresFiltersEl.querySelectorAll("[data-fig-cat]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.figureCategoryFilter = btn.dataset.figCat;
        state.hoverFigure = null;
        renderFigures(state.lastData && state.lastData.figures);
        updateFigureHighlight();
      });
    });

    if (!poemInput.value.trim()) {
      figuresListEl.innerHTML = "";
      figuresEmptyEl.textContent =
        "Écrivez un poème pour repérer automatiquement les figures de style.";
      figuresEmptyEl.classList.remove("hidden");
      return;
    }

    const filtered =
      state.figureCategoryFilter === "all"
        ? items
        : items.filter((fig) => fig.category === state.figureCategoryFilter);

    if (!filtered.length) {
      figuresListEl.innerHTML = "";
      figuresEmptyEl.textContent =
        state.figureCategoryFilter === "all"
          ? "Aucune figure de style détectée pour le moment."
          : "Aucune figure dans cette catégorie.";
      figuresEmptyEl.classList.remove("hidden");
      return;
    }

    figuresEmptyEl.classList.add("hidden");
    const validKeys = new Set(
      items.map((f) => `${f.figure_type}:${f.verse_indexes.join(",")}:${f.excerpt}`)
    );
    if (state.lockedFigureKey && !validKeys.has(state.lockedFigureKey)) {
      state.lockedFigureKey = null;
      state.lockedFigure = null;
    }

    figuresListEl.innerHTML = filtered
      .map((fig, idx) => {
        const key = `${fig.figure_type}:${fig.verse_indexes.join(",")}:${fig.excerpt}`;
        const isLocked = state.lockedFigureKey === key;
        const versesLabel =
          fig.verse_indexes.length === 1
            ? `v. ${fig.verse_indexes[0]}`
            : `v. ${fig.verse_indexes.join(", ")}`;
        const semanticTag =
          fig.confidence === "semantic"
            ? '<span class="figure-semantic-tag" title="Détection vectorielle et syntaxique">piste</span>'
            : "";
        return (
          `<button type="button" class="figure-item${isLocked ? " active" : ""}"` +
          ` data-fig-idx="${idx}" data-fig-key="${escapeHtml(key)}">` +
          `<div class="figure-head">` +
          `<span class="figure-head-left">` +
          `<span class="figure-badge cat-${escapeHtml(fig.category)}">${escapeHtml(fig.label)}</span>` +
          `${semanticTag}` +
          `</span>` +
          `<span class="figure-verses">${escapeHtml(versesLabel)}</span>` +
          `</div>` +
          `<div class="figure-desc">${escapeHtml(fig.description)}</div>` +
          `<div class="figure-excerpt" title="${escapeHtml(fig.excerpt)}">« ${escapeHtml(fig.excerpt)} »</div>` +
          `</button>`
        );
      })
      .join("");

    figuresListEl.querySelectorAll("[data-fig-idx]").forEach((btn) => {
      const fig = filtered[Number(btn.dataset.figIdx)];
      const key = btn.dataset.figKey;
      if (!fig) return;
      btn.addEventListener("mouseenter", () => {
        state.hoverFigure = {
          lineNumbers: fig.line_numbers || [],
          spans: fig.spans || [],
          category: fig.category,
        };
        updateFigureHighlight();
      });
      btn.addEventListener("mouseleave", () => {
        state.hoverFigure = null;
        updateFigureHighlight();
      });
      btn.addEventListener("click", () => {
        if (state.lockedFigureKey === key) {
          state.lockedFigureKey = null;
          state.lockedFigure = null;
        } else {
          state.lockedFigureKey = key;
          state.lockedFigure = {
            lineNumbers: fig.line_numbers || [],
            spans: fig.spans || [],
            category: fig.category,
          };
          if (fig.line_numbers && fig.line_numbers.length) {
            const firstLine = Math.min(...fig.line_numbers);
            const lineH =
              parseFloat(getComputedStyle(editorFrame).getPropertyValue("--line-h")) ||
              32;
            const targetTop = Math.max(0, (firstLine - 1) * lineH - lineH * 1.5);
            editorScroll.scrollTo({ top: targetTop, behavior: "smooth" });
          }
        }
        figuresListEl.querySelectorAll(".figure-item").forEach((el) => {
          el.classList.toggle("active", el.dataset.figKey === state.lockedFigureKey);
        });
        updateFigureHighlight();
      });
    });
  }

  function fluidGaugeHint(label) {
    if (label === "Fluide") return "Doux, coulant, berçant à l'oreille.";
    if (label === "Percussif") return "Sec, vif ou heurté (marque la tension ou l'élan).";
    return "Mélange équilibré de consonnes douces et sèches.";
  }

  function vowelGaugeHint(label) {
    if (label === "Clair") return "Voyelles aiguës : rendu léger, vif ou lumineux.";
    if (label === "Grave") return "Voyelles sombres : rendu ample, lent ou solennel.";
    return "Timbre nuancé entre clarté et gravité.";
  }

  function paceGaugeHint(label) {
    if (label === "Suspendu / fluide") return "Phrases qui débordent du vers : effet d'élan ou de trouble.";
    if (label === "Heurté / expressif") return "Ponctuation expressive marquée (!, ?, …).";
    return "Phrases posées au rythme régulier des fins de vers.";
  }

  function renderAtmosphere(atmo) {
    if (!atmosphereCard) return;
    if (!atmo || !atmo.summary) {
      atmoDominantBadge.textContent = "—";
      atmoSummary.textContent =
        "Écrivez quelques vers pour révéler l'atmosphère du poème.";
      atmoEmotions.innerHTML = "";
      atmoProgression.innerHTML = "";
      atmoProgression.classList.add("hidden");
      atmoSoundSense.innerHTML = "";
      atmoSoundSense.classList.add("hidden");
      atmoGauges.innerHTML = "";
      atmoSoundChips.innerHTML = "";
      atmoSoundHighlights.innerHTML = "";
      atmoEnjambments.innerHTML = "";
      atmoVoiceChips.innerHTML = "";
      return;
    }

    atmoDominantBadge.textContent = atmo.dominant_emotion || "Neutre";
    atmoSummary.textContent = atmo.summary;

    const emotions = atmo.emotions || [];
    if (!emotions.length) {
      atmoEmotions.innerHTML =
        '<p class="empty-note">Aucune coloration émotionnelle marquée.</p>';
    } else {
      atmoEmotions.innerHTML = emotions
        .map((emo, idx) => {
          const key = `emo:${emo.key}`;
          const isLocked = state.lockedFigureKey === key;
          const pct = Math.round(emo.share || 0);
          return (
            `<button type="button" class="atmo-emo-row${isLocked ? " active" : ""}"` +
            ` data-emo-idx="${idx}" data-emo-key="${escapeHtml(key)}"` +
            ` title="Mots : ${escapeHtml((emo.words || []).join(", "))}">` +
            `<span class="atmo-emo-label">${escapeHtml(emo.label)}</span>` +
            `<span class="atmo-emo-track"><span class="atmo-emo-fill" style="width:${Math.max(4, pct)}%;background:${emo.color};"></span></span>` +
            `<span class="atmo-emo-pct">${pct}%</span>` +
            `</button>`
          );
        })
        .join("");

      atmoEmotions.querySelectorAll("[data-emo-idx]").forEach((btn) => {
        const emo = emotions[Number(btn.dataset.emoIdx)];
        const key = btn.dataset.emoKey;
        if (!emo) return;
        btn.addEventListener("mouseenter", () => {
          state.hoverFigure = {
            lineNumbers: emo.line_numbers || [],
            spans: emo.spans || [],
            category: "imagery",
          };
          updateFigureHighlight();
        });
        btn.addEventListener("mouseleave", () => {
          state.hoverFigure = null;
          updateFigureHighlight();
        });
        btn.addEventListener("click", () => {
          if (state.lockedFigureKey === key) {
            state.lockedFigureKey = null;
            state.lockedFigure = null;
          } else {
            state.lockedFigureKey = key;
            state.lockedFigure = {
              lineNumbers: emo.line_numbers || [],
              spans: emo.spans || [],
              category: "imagery",
            };
          }
          atmoEmotions.querySelectorAll(".atmo-emo-row").forEach((el) => {
            el.classList.toggle("active", el.dataset.emoKey === state.lockedFigureKey);
          });
          updateFigureHighlight();
        });
      });
    }

    const progression = atmo.stanza_progression || [];
    if (progression.length >= 2) {
      atmoProgression.classList.remove("hidden");
      atmoProgression.innerHTML = progression
        .map((st, idx) => {
          const borderStyle = st.color
            ? ` style="border-left-color:${st.color};"`
            : "";
          const emoText = (st.emotions || ["Neutre"]).join(" · ");
          const wordsHtml =
            st.words && st.words.length
              ? `<span class="atmo-stanza-words">${escapeHtml(st.words.join(", "))}</span>`
              : "";
          return (
            `<button type="button" class="atmo-stanza-row" data-stanza-prog-idx="${idx}"${borderStyle}>` +
            `<div class="atmo-stanza-head">` +
            `<span class="atmo-stanza-title">Strophe ${st.stanza_index}</span>` +
            `<span class="atmo-stanza-emo">${escapeHtml(emoText)}</span>` +
            `</div>` +
            `${wordsHtml}` +
            `</button>`
          );
        })
        .join("");

      atmoProgression
        .querySelectorAll("[data-stanza-prog-idx]")
        .forEach((btn) => {
          const st = progression[Number(btn.dataset.stanzaProgIdx)];
          if (!st) return;
          btn.addEventListener("mouseenter", () => {
            state.hoverFigure = {
              lineNumbers: st.line_numbers || [],
              spans: st.spans || [],
              category: "imagery",
            };
            updateFigureHighlight();
          });
          btn.addEventListener("mouseleave", () => {
            state.hoverFigure = null;
            updateFigureHighlight();
          });
          btn.addEventListener("click", () => {
            if (st.line_numbers && st.line_numbers.length) {
              focusEditorLine(Math.min(...st.line_numbers));
            }
          });
        });
    } else {
      atmoProgression.innerHTML = "";
      atmoProgression.classList.add("hidden");
    }

    const ss = atmo.sound_sense;
    if (ss && ss.detail) {
      const statusCls =
        ss.status === "aligned"
          ? " is-aligned"
          : ss.status === "contrast"
            ? " is-contrast"
            : "";
      atmoSoundSense.className = `atmo-sound-sense${statusCls}`;
      atmoSoundSense.innerHTML =
        `<span class="atmo-ss-title">${escapeHtml(ss.title || "Son & sens")}</span>` +
        `<span class="atmo-ss-detail">${escapeHtml(ss.detail)}</span>`;
    } else {
      atmoSoundSense.innerHTML = "";
      atmoSoundSense.classList.add("hidden");
    }

    const mus = atmo.musicality || {};
    const breath = atmo.breath || {};
    const fluidPct = Math.round((mus.fluidity_balance ?? 0.5) * 100);
    const vowelPct = Math.round((mus.vowel_darkness ?? 0.5) * 100);
    const enjPct = Math.round(Math.min(1, (breath.enjambment_ratio || 0) * 1.4) * 100);
    atmoGauges.innerHTML =
      `<div class="atmo-gauge">` +
      `<div class="atmo-gauge-labels"><span>Fluide (l, m, v)</span><strong>${escapeHtml(mus.fluid_label || "—")}</strong><span>Percussif (p, t, k)</span></div>` +
      `<div class="atmo-gauge-track"><div class="atmo-gauge-center"></div><div class="atmo-gauge-dot" style="left:${fluidPct}%;"></div></div>` +
      `<span class="atmo-gauge-hint">${escapeHtml(fluidGaugeHint(mus.fluid_label))}</span>` +
      `</div>` +
      `<div class="atmo-gauge">` +
      `<div class="atmo-gauge-labels"><span>Clair (i, é, è)</span><strong>${escapeHtml(mus.vowel_label || "—")}</strong><span>Grave (o, ou, on)</span></div>` +
      `<div class="atmo-gauge-track"><div class="atmo-gauge-center"></div><div class="atmo-gauge-dot" style="left:${vowelPct}%;"></div></div>` +
      `<span class="atmo-gauge-hint">${escapeHtml(vowelGaugeHint(mus.vowel_label))}</span>` +
      `</div>` +
      `<div class="atmo-gauge">` +
      `<div class="atmo-gauge-labels"><span>Vers clos</span><strong>${escapeHtml(breath.pace_label || "—")}</strong><span>Enjambements</span></div>` +
      `<div class="atmo-gauge-track"><div class="atmo-gauge-center"></div><div class="atmo-gauge-dot" style="left:${enjPct}%;"></div></div>` +
      `<span class="atmo-gauge-hint">${escapeHtml(paceGaugeHint(breath.pace_label))}</span>` +
      `</div>`;

    const nasalPct = Math.round((mus.nasal_density || 0) * 100);
    const nasalLbl = (mus.nasal_label || "Modéré").toLowerCase();
    const echoPct = Math.round((mus.echo_density || 0) * 100);
    atmoSoundChips.innerHTML =
      `<span class="atmo-chip" title="Moyenne française courante : ~15 %">Nasales <strong>${nasalPct}%</strong> · ${escapeHtml(nasalLbl)}</span>` +
      `<span class="atmo-chip">Échos <strong>${escapeHtml(mus.echo_label || "Sobre")}</strong> (${echoPct}%)</span>`;

    const highlights = mus.highlights || [];
    if (!highlights.length) {
      atmoSoundHighlights.innerHTML = "";
    } else {
      atmoSoundHighlights.innerHTML = highlights
        .map(
          (hl, idx) =>
            `<button type="button" class="atmo-enj-btn" data-sound-hl-idx="${idx}">` +
            `<span class="atmo-hl-tag">${escapeHtml(hl.label)}</span>` +
            `<span class="atmo-enj-excerpt">${escapeHtml(hl.excerpt)}</span>` +
            `<span>v. ${hl.verse_index}</span>` +
            `</button>`
        )
        .join("");
      atmoSoundHighlights
        .querySelectorAll("[data-sound-hl-idx]")
        .forEach((btn) => {
          const hl = highlights[Number(btn.dataset.soundHlIdx)];
          if (!hl) return;
          btn.addEventListener("mouseenter", () => {
            state.hoverFigure = {
              lineNumbers: hl.line_number ? [hl.line_number] : [],
              spans: [],
              category: "sound",
            };
            updateFigureHighlight();
          });
          btn.addEventListener("mouseleave", () => {
            state.hoverFigure = null;
            updateFigureHighlight();
          });
          btn.addEventListener("click", () => {
            if (hl.line_number) focusEditorLine(hl.line_number);
          });
        });
    }

    const enjs = breath.enjambments || [];
    if (!enjs.length) {
      atmoEnjambments.innerHTML = "";
    } else {
      atmoEnjambments.innerHTML = enjs
        .slice(0, 6)
        .map(
          (enj, idx) =>
            `<button type="button" class="atmo-enj-btn" data-enj-idx="${idx}">` +
            `<span class="atmo-enj-excerpt">${escapeHtml(enj.excerpt)}</span>` +
            `<span>v. ${enj.from_verse} → ${enj.to_verse}</span>` +
            `</button>`
        )
        .join("");
      atmoEnjambments.querySelectorAll("[data-enj-idx]").forEach((btn) => {
        const enj = enjs[Number(btn.dataset.enjIdx)];
        if (!enj) return;
        const lines = [enj.from_line, enj.to_line].filter(Boolean);
        btn.addEventListener("mouseenter", () => {
          state.hoverFigure = {
            lineNumbers: lines,
            spans: enj.spans || [],
            category: "repetition",
          };
          updateFigureHighlight();
        });
        btn.addEventListener("mouseleave", () => {
          state.hoverFigure = null;
          updateFigureHighlight();
        });
        btn.addEventListener("click", () => {
          if (enj.from_line) focusEditorLine(enj.from_line);
        });
      });
    }

    const voice = atmo.voice || {};
    const voiceChips = [
      `<span class="atmo-chip">Voix <strong>${escapeHtml(voice.stance_label || "Impersonnel")}</strong></span>`,
      `<span class="atmo-chip">Style <strong>${escapeHtml(voice.style_label || "Équilibré")}</strong></span>`,
    ];
    if (Array.isArray(voice.dominant_tenses) && voice.dominant_tenses.length) {
      voiceChips.push(
        `<span class="atmo-chip">Temps <strong>${escapeHtml(voice.dominant_tenses.join(" · "))}</strong></span>`
      );
    }
    const exprParts = [];
    if (breath.exclamation_count) exprParts.push(`${breath.exclamation_count} !`);
    if (breath.question_count) exprParts.push(`${breath.question_count} ?`);
    if (breath.ellipsis_count) exprParts.push(`${breath.ellipsis_count} …`);
    if (exprParts.length) {
      voiceChips.push(
        `<span class="atmo-chip">Ponctuation <strong>${escapeHtml(exprParts.join(" · "))}</strong></span>`
      );
    }
    atmoVoiceChips.innerHTML = voiceChips.join("");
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
    renderForm(data && data.form);
    renderFigures(data && data.figures);
    renderLexical(data && data.lexical);
    renderAtmosphere(data && data.atmosphere);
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
          target_form: state.targetForm,
          target_meter:
            state.targetMeter === "libre" || state.targetMeter === "isometric"
              ? state.targetMeter
              : Number(state.targetMeter),
          dieresis_overrides: state.dieresisOverrides,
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

  function showContextMenu(clientX, clientY, word, target = null) {
    contextMenuWord.textContent = word;
    const dieCand = target
      ? findDieresisCandidateAt(target.lineNumber, target.charOffset)
      : null;
    if (dieCand) {
      const nextLabel =
        dieCand.active_mode === "syneresis" ? "diérèse" : "synérèse";
      const nextSyll =
        dieCand.active_mode === "syneresis"
          ? dieCand.default_mode === "syneresis"
            ? dieCand.alt_syllables
            : dieCand.default_syllables
          : dieCand.default_mode === "dieresis"
            ? dieCand.alt_syllables
            : dieCand.default_syllables;
      ctxDieresisBtn.textContent = `Passer en ${nextLabel} (${nextSyll} syll.)`;
      ctxDieresisBtn.classList.remove("hidden");
    } else {
      ctxDieresisBtn.classList.add("hidden");
    }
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

  function closeRewritePopover() {
    if (!rewritePopover || !rewriteMenuBtn) return;
    rewritePopover.classList.add("hidden");
    rewriteMenuBtn.setAttribute("aria-expanded", "false");
  }

  function openRewritePopover() {
    if (!rewritePopover || !rewriteMenuBtn) return;
    closeSettingsPopover();
    hideContextMenu();
    rewritePopover.classList.remove("hidden");
    rewriteMenuBtn.setAttribute("aria-expanded", "true");
  }

  function toggleRewritePopover() {
    if (!rewritePopover) return;
    if (rewritePopover.classList.contains("hidden")) {
      openRewritePopover();
    } else {
      closeRewritePopover();
    }
  }

  function closeSettingsPopover() {
    if (!settingsPopover || !settingsBtn) return;
    settingsPopover.classList.add("hidden");
    settingsBtn.setAttribute("aria-expanded", "false");
    settingsBtn.classList.remove("is-open");
  }

  function openSettingsPopover() {
    if (!settingsPopover || !settingsBtn) return;
    closeRewritePopover();
    hideContextMenu();
    settingsPopover.classList.remove("hidden");
    settingsBtn.setAttribute("aria-expanded", "true");
    settingsBtn.classList.add("is-open");
  }

  function toggleSettingsPopover() {
    if (!settingsPopover) return;
    if (settingsPopover.classList.contains("hidden")) {
      openSettingsPopover();
    } else {
      closeSettingsPopover();
    }
  }

  function closeHeaderPopovers() {
    closeRewritePopover();
    closeSettingsPopover();
  }

  function setRightPanelMode(mode) {
    state.rightPanelMode = mode;
    state.rewriteMode = mode === "synonyms" && state.synMode === "context";
    analysisView.classList.toggle("hidden", mode !== "analysis");
    synonymsPanel.classList.toggle("hidden", mode !== "synonyms");
    rhymeDictPanel.classList.toggle("hidden", mode !== "rhyme-dict");

    const synOpen = mode === "synonyms" && state.synRelation === "synonyms";
    openSynonymsBtn.classList.toggle("active", synOpen);
    openSynonymsBtn.setAttribute("aria-pressed", String(synOpen));

    const antOpen = mode === "synonyms" && state.synRelation === "antonyms";
    openAntonymsBtn.classList.toggle("active", antOpen);
    openAntonymsBtn.setAttribute("aria-pressed", String(antOpen));

    const lfOpen = mode === "synonyms" && state.synRelation === "lexical_field";
    openLexicalFieldBtn.classList.toggle("active", lfOpen);
    openLexicalFieldBtn.setAttribute("aria-pressed", String(lfOpen));

    const dictOpen = mode === "rhyme-dict";
    openRhymeDictBtn.classList.toggle("active", dictOpen);
    openRhymeDictBtn.setAttribute("aria-pressed", String(dictOpen));

    if (rewriteMenuBtn && rewriteMenuLabel) {
      let label = "Réécriture";
      if (synOpen) label = "Synonymes";
      else if (antOpen) label = "Antonymes";
      else if (lfOpen) label = "Champ lexical";
      else if (dictOpen) label = "Rimes";
      rewriteMenuLabel.textContent = label;
      rewriteMenuBtn.classList.toggle("active", mode !== "analysis");
    }
  }

  function applySynonymsPanelMode(synMode) {
    state.synMode = synMode;
    const isFree = synMode === "free";
    synContextHeader.classList.toggle("hidden", isFree);
    synContextFilters.classList.toggle("hidden", isFree);
    synSearchForm.classList.toggle("hidden", !isFree);
    synFreeSubtitle.classList.toggle("hidden", !isFree);
    synFreeFilters.classList.toggle("hidden", !isFree);
  }

  function closeSynonymsPanel() {
    hideDefPopoverImmediate();
    clearTimeout(state.freeSynState.debounceTimer);
    if (state.synonymState.abortController) {
      state.synonymState.abortController.abort();
      state.synonymState.abortController = null;
    }
    if (state.freeSynState.abortController) {
      state.freeSynState.abortController.abort();
      state.freeSynState.abortController = null;
    }
    setRightPanelMode("analysis");
  }

  function openSynonymsPanel(target, relation = "synonyms") {
    if (state.rhymeDictState.abortController) {
      state.rhymeDictState.abortController.abort();
      state.rhymeDictState.abortController = null;
    }
    if (state.freeSynState.abortController) {
      state.freeSynState.abortController.abort();
      state.freeSynState.abortController = null;
    }
    state.synRelation = relation;
    synonymsPanel.setAttribute("aria-label", currentRelationMeta().title);
    state.synonymState.lineNumber = target.lineNumber;
    state.synonymState.charOffset = target.charOffset;
    state.synonymState.targetVerseSyllables = null;
    state.synonymState.requireSameRhyme = false;
    state.synonymState.data = null;

    applySynonymsPanelMode("context");
    setRightPanelMode("synonyms");

    synVerseBadge.textContent = `l. ${target.lineNumber}`;
    synTitle.textContent = `${currentRelationMeta().title} de « ${target.word} »`;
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

    const meta = currentRelationMeta();
    synVerseBadge.textContent = `Vers ${data.verse_index} · ${data.original_verse_syllables} syll.`;
    synTitle.textContent = `${meta.title} de « ${data.original_word} »`;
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
        synEmpty.textContent = meta.emptyFiltered;
      } else {
        synEmpty.textContent = meta.emptyContext;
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
          `<button type="button" class="syn-item" data-cand-index="${idx}" aria-label="Remplacer « ${escapeHtml(data.original_word)} » par « ${escapeHtml(cand.word)} »">` +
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
      const cand = candidates[Number(btn.dataset.candIndex)];
      if (cand) {
        bindDefinitionHover(btn, {
          word: cand.word,
          lemma: cand.lemma,
          pos: data.pos,
          ipa: cand.ipa,
        });
      }
      btn.addEventListener("click", () => {
        hideDefPopoverImmediate();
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
          relation: state.synRelation,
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
      synEmpty.textContent = "Impossible de charger les résultats.";
      synEmpty.classList.remove("hidden");
    }
  }

  function renderFreeSynonymsSyllablePills() {
    const activeSyllKey =
      state.freeSynState.syllablesMin === 4
        ? "4+"
        : state.freeSynState.syllables != null
          ? String(state.freeSynState.syllables)
          : "all";
    synFreeSyllablesEl.innerHTML = RHYME_SYLL_DEFS.map((def) => {
      const isActive = activeSyllKey === def.key;
      return (
        `<button type="button" class="rdict-filter-pill${isActive ? " active" : ""}"` +
        ` data-syn-free-syll="${def.key}">${escapeHtml(def.label)}</button>`
      );
    }).join("");

    synFreeSyllablesEl.querySelectorAll("[data-syn-free-syll]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const def = RHYME_SYLL_DEFS.find((d) => d.key === btn.dataset.synFreeSyll);
        if (!def) return;
        state.freeSynState.syllables = def.syll;
        state.freeSynState.syllablesMin = def.min;
        renderFreeSynonymsSyllablePills();
        if (state.freeSynState.query.trim()) {
          fetchFreeSynonyms();
        }
      });
    });
  }

  function openFreeSynonymsPanel(relation = "synonyms") {
    if (state.rhymeDictState.abortController) {
      state.rhymeDictState.abortController.abort();
      state.rhymeDictState.abortController = null;
    }
    if (state.synonymState.abortController) {
      state.synonymState.abortController.abort();
      state.synonymState.abortController = null;
    }
    const relationChanged = state.synRelation !== relation;
    state.synRelation = relation;
    if (relationChanged) {
      state.freeSynState.requireSameRhyme = false;
      state.freeSynState.data = null;
    }
    synSearchInput.placeholder = currentRelationMeta().placeholder;
    synonymsPanel.setAttribute("aria-label", currentRelationMeta().title);
    applySynonymsPanelMode("free");
    setRightPanelMode("synonyms");
    renderFreeSynonymsSyllablePills();

    if (!synSearchInput.value.trim()) {
      synVerseBadge.textContent = "—";
      synFreeSubtitle.textContent = currentRelationMeta().emptyFree;
      synFreeRhymeFilter.classList.add("hidden");
      synResults.innerHTML = "";
      synEmpty.classList.add("hidden");
    } else if (relationChanged || !state.freeSynState.data) {
      state.freeSynState.query = synSearchInput.value;
      fetchFreeSynonyms();
    } else {
      renderFreeSynonymsResults(state.freeSynState.data);
    }
    synSearchInput.focus();
  }

  function renderFreeSynonymsResults(data) {
    state.freeSynState.data = data;
    const meta = currentRelationMeta();
    if (!data || !data.found || !data.query_rhyme_ipa) {
      synFreeRhymeFilter.classList.add("hidden");
    } else {
      synFreeRhymeFilter.textContent = `Conserver la rime [${data.query_rhyme_ipa}]`;
      synFreeRhymeFilter.classList.remove("hidden");
      synFreeRhymeFilter.classList.toggle(
        "active",
        state.freeSynState.requireSameRhyme
      );
      synFreeRhymeFilter.setAttribute(
        "aria-pressed",
        String(state.freeSynState.requireSameRhyme)
      );
      synFreeRhymeFilter.disabled = !data.has_same_rhyme;
    }

    if (!data || !data.found) {
      synVerseBadge.textContent = "—";
      synFreeSubtitle.textContent = data && data.query
        ? `${meta.emptyNoMatch} « ${data.query} ».`
        : meta.emptyFree;
      synResults.innerHTML = "";
      synEmpty.textContent = "Essayez un autre mot ou une forme au singulier/infinitif.";
      synEmpty.classList.toggle("hidden", !(data && data.query));
      return;
    }

    const total = data.total_matching || 0;
    synVerseBadge.textContent = `${total} ${meta.badgeUnit}`;
    const resolvedNote =
      data.resolved_word &&
      data.resolved_word.toLowerCase() !== data.query.toLowerCase()
        ? ` (entrée : ${data.resolved_word})`
        : "";
    synFreeSubtitle.textContent = `${meta.title} de « ${data.query} »${resolvedNote}`;

    const candidates = data.candidates || [];
    if (!candidates.length) {
      synResults.innerHTML = "";
      synEmpty.textContent = meta.emptyFiltered;
      synEmpty.classList.remove("hidden");
      return;
    }

    synEmpty.classList.add("hidden");
    synResults.innerHTML = "";
    const frag = document.createDocumentFragment();
    candidates.forEach((cand, idx) => {
      const wrapper = document.createElement("div");
      wrapper.className = "rdict-item";
      wrapper.dataset.synFreeIdx = String(idx);
      const syllText = `${cand.syllables} syll.`;
      const rhymeBadge =
        cand.keeps_rhyme === true
          ? '<span class="syn-rhyme-badge" title="Conserve la rime">rime</span>'
          : "";
      wrapper.innerHTML =
        `<button type="button" class="rdict-item-copy" data-syn-copy="${escapeHtml(cand.word)}" aria-label="Copier « ${escapeHtml(cand.word)} »">` +
        `<span class="rdict-word-row">` +
        `<span class="rdict-word">${escapeHtml(cand.word)}</span>` +
        `<span class="rdict-ipa">[${escapeHtml(cand.ipa)}]</span>` +
        `</span>` +
        `<span class="rdict-submeta">${escapeHtml(cand.pos)} · ${escapeHtml(syllText)}</span>` +
        `</button>` +
        `<div class="rdict-item-right">` +
        `${rhymeBadge}` +
        `<button type="button" class="rdict-insert-btn" data-syn-insert="${escapeHtml(cand.word)}" title="Insérer au curseur">+</button>` +
        `</div>`;

      bindDefinitionHover(wrapper, {
        word: cand.word,
        lemma: cand.lemma,
        pos: cand.pos,
        ipa: cand.ipa,
      });

      const copyBtn = wrapper.querySelector("[data-syn-copy]");
      copyBtn.addEventListener("click", async () => {
        hideDefPopoverImmediate();
        const word = copyBtn.dataset.synCopy;
        const wordEl = copyBtn.querySelector(".rdict-word");
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(word);
          }
        } catch (_err) {
          // Ignored in restricted browser contexts
        }
        if (wordEl) {
          clearTimeout(copyBtn._copyTimer);
          wordEl.textContent = `${word} (copié)`;
          copyBtn._copyTimer = setTimeout(() => {
            wordEl.textContent = word;
          }, 900);
        }
      });

      const insertBtn = wrapper.querySelector("[data-syn-insert]");
      insertBtn.addEventListener("click", () => {
        hideDefPopoverImmediate();
        insertWordAtCursor(insertBtn.dataset.synInsert);
      });

      frag.appendChild(wrapper);
    });
    synResults.appendChild(frag);
  }

  async function fetchFreeSynonyms() {
    if (state.freeSynState.abortController) {
      state.freeSynState.abortController.abort();
    }
    const query = state.freeSynState.query.trim();
    if (!query) {
      renderFreeSynonymsResults(null);
      return;
    }

    const controller = new AbortController();
    state.freeSynState.abortController = controller;
    synFreeSubtitle.textContent = "Recherche en cours…";

    try {
      const response = await fetch("/api/synonyms/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify({
          query,
          relation: state.synRelation,
          syllables: state.freeSynState.syllables,
          syllables_min: state.freeSynState.syllablesMin,
          pos: state.freeSynState.pos,
          require_same_rhyme: state.freeSynState.requireSameRhyme,
          tolerant_rhymes: state.tolerantRhymes,
          limit: 50,
        }),
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const data = await response.json();
      if (state.freeSynState.abortController === controller) {
        renderFreeSynonymsResults(data);
      }
    } catch (err) {
      if (err.name === "AbortError") return;
      console.error("Erreur de recherche de synonymes :", err);
      synFreeSubtitle.textContent = "";
      synResults.innerHTML = "";
      synEmpty.textContent = "Impossible de charger les résultats.";
      synEmpty.classList.remove("hidden");
    }
  }

  // Rhyme dictionary panel (independent rewriting tool)
  const RHYME_QUALITY_DEFS = [
    { key: "all", label: "Toutes" },
    { key: "riche", label: "Riches" },
    { key: "suffisante", label: "Suffisantes" },
    { key: "pauvre", label: "Pauvres" },
  ];

  const RHYME_SYLL_DEFS = [
    { key: "all", label: "Toutes", syll: null, min: null },
    { key: "1", label: "1", syll: 1, min: null },
    { key: "2", label: "2", syll: 2, min: null },
    { key: "3", label: "3", syll: 3, min: null },
    { key: "4+", label: "4+", syll: null, min: 4 },
  ];

  const RHYME_MODE_LABELS = {
    word: "mot",
    ipa: "API",
    suffix: "suffixe",
  };

  function closeRhymeDictPanel() {
    hideDefPopoverImmediate();
    clearTimeout(state.rhymeDictState.debounceTimer);
    if (state.rhymeDictState.abortController) {
      state.rhymeDictState.abortController.abort();
      state.rhymeDictState.abortController = null;
    }
    setRightPanelMode("analysis");
  }

  function openRhymeDictPanel(initialQuery = null, context = null) {
    if (state.synonymState.abortController) {
      state.synonymState.abortController.abort();
      state.synonymState.abortController = null;
    }
    setRightPanelMode("rhyme-dict");
    renderRhymeDictFilterPills(state.rhymeDictState.data);

    if (initialQuery !== null) {
      state.rhymeDictState.query = initialQuery;
      state.rhymeDictState.context = context;
      state.rhymeDictState.quality = "all";
      rhymeDictInput.value = initialQuery;
      fetchRhymeDict();
    } else if (!rhymeDictInput.value.trim()) {
      rhymeDictSoundBadge.textContent = "—";
      rhymeDictSubtitle.textContent =
        "Tapez un mot, un suffixe (-oir, -tion) ou une transcription API.";
      rhymeDictResultsEl.innerHTML = "";
      rhymeDictEmptyEl.classList.add("hidden");
    }
    rhymeDictInput.focus();
  }

  function renderRhymeDictFilterPills(data) {
    const counts = (data && data.counts_by_quality) || {};
    const total = data ? data.total_matching || 0 : 0;

    rhymeDictQualityEl.innerHTML = RHYME_QUALITY_DEFS.map((def) => {
      const isActive = state.rhymeDictState.quality === def.key;
      const countText = data
        ? ` (${def.key === "all" ? total : counts[def.key] || 0})`
        : "";
      return (
        `<button type="button" class="rdict-filter-pill${isActive ? " active" : ""}"` +
        ` data-rdict-quality="${def.key}">${escapeHtml(def.label + countText)}</button>`
      );
    }).join("");

    rhymeDictQualityEl.querySelectorAll("[data-rdict-quality]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.rhymeDictState.quality = btn.dataset.rdictQuality;
        if (state.rhymeDictState.query.trim()) {
          fetchRhymeDict();
        } else {
          renderRhymeDictFilterPills(state.rhymeDictState.data);
        }
      });
    });

    const activeSyllKey =
      state.rhymeDictState.syllablesMin === 4
        ? "4+"
        : state.rhymeDictState.syllables != null
          ? String(state.rhymeDictState.syllables)
          : "all";
    rhymeDictSyllablesEl.innerHTML = RHYME_SYLL_DEFS.map((def) => {
      const isActive = activeSyllKey === def.key;
      return (
        `<button type="button" class="rdict-filter-pill${isActive ? " active" : ""}"` +
        ` data-rdict-syll="${def.key}">${escapeHtml(def.label)}</button>`
      );
    }).join("");

    rhymeDictSyllablesEl.querySelectorAll("[data-rdict-syll]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const def = RHYME_SYLL_DEFS.find((d) => d.key === btn.dataset.rdictSyll);
        if (!def) return;
        state.rhymeDictState.syllables = def.syll;
        state.rhymeDictState.syllablesMin = def.min;
        if (state.rhymeDictState.query.trim()) {
          fetchRhymeDict();
        } else {
          renderRhymeDictFilterPills(state.rhymeDictState.data);
        }
      });
    });
  }

  function insertWordAtCursor(word) {
    const start = poemInput.selectionStart ?? poemInput.value.length;
    const end = poemInput.selectionEnd ?? start;
    const before = poemInput.value.slice(0, start);
    const after = poemInput.value.slice(end);
    const needSpaceBefore = before.length > 0 && /[\p{L}\p{N},;:.!?]$/u.test(before);
    const insertion = (needSpaceBefore ? " " : "") + word;
    poemInput.value = before + insertion + after;
    const nextPos = start + insertion.length;
    updateLocalMeta();
    renderEditorTracks();
    scheduleAnalyze(0);
    poemInput.focus({ preventScroll: true });
    poemInput.setSelectionRange(nextPos, nextPos);
  }

  function buildRhymeDictItemEl(cand, idx) {
    const gCode = cand.gender === "feminine" ? "F" : "M";
    const gTitle = cand.gender === "feminine" ? "Rime féminine" : "Rime masculine";
    const qLabel =
      cand.quality === "riche"
        ? "riche"
        : cand.quality === "suffisante"
          ? "suff."
          : "pauvre";
    const syllText = `${cand.syllables} syll.`;

    const wrapper = document.createElement("div");
    wrapper.className = "rdict-item";
    wrapper.dataset.rdictIdx = String(idx);
    wrapper.innerHTML =
      `<button type="button" class="rdict-item-copy" data-rdict-copy="${escapeHtml(cand.word)}" aria-label="Copier « ${escapeHtml(cand.word)} »">` +
      `<span class="rdict-word-row">` +
      `<span class="rdict-word">${escapeHtml(cand.word)}</span>` +
      `<span class="rdict-ipa">[${escapeHtml(cand.ipa)}]</span>` +
      `</span>` +
      `<span class="rdict-submeta">${escapeHtml(cand.pos)} · ${escapeHtml(syllText)}</span>` +
      `</button>` +
      `<div class="rdict-item-right">` +
      `<span class="rdict-quality-badge q-${escapeHtml(cand.quality)}" title="Rime ${escapeHtml(cand.quality)} (${cand.common_phonemes} phonème(s) commun(s))">${qLabel}</span>` +
      `<span class="rdict-gender-pill" title="${gTitle}">${gCode}</span>` +
      `<button type="button" class="rdict-insert-btn" data-rdict-insert="${escapeHtml(cand.word)}" title="Insérer au curseur">+</button>` +
      `</div>`;

    bindDefinitionHover(wrapper, {
      word: cand.word,
      lemma: cand.lemma,
      pos: cand.pos,
      ipa: cand.ipa,
    });

    const copyBtn = wrapper.querySelector("[data-rdict-copy]");
    copyBtn.addEventListener("click", async () => {
      hideDefPopoverImmediate();
      const word = copyBtn.dataset.rdictCopy;
      const wordEl = copyBtn.querySelector(".rdict-word");
      try {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          await navigator.clipboard.writeText(word);
        }
      } catch (_err) {
        // Ignored in restricted browser contexts
      }
      if (wordEl) {
        clearTimeout(copyBtn._copyTimer);
        wordEl.textContent = `${word} (copié)`;
        copyBtn._copyTimer = setTimeout(() => {
          wordEl.textContent = word;
        }, 900);
      }
    });

    const insertBtn = wrapper.querySelector("[data-rdict-insert]");
    insertBtn.addEventListener("click", () => {
      hideDefPopoverImmediate();
      insertWordAtCursor(insertBtn.dataset.rdictInsert);
    });

    return wrapper;
  }

  function updateRhymeDictFooter() {
    const existing = rhymeDictResultsEl.querySelector(".rdict-more-row");
    if (existing) existing.remove();

    const shown = state.rhymeDictState.items.length;
    const total = state.rhymeDictState.filteredTotal;
    if (!shown) return;

    const footer = document.createElement("div");
    footer.className = "rdict-more-row";

    const counter = document.createElement("span");
    counter.textContent = `Affichées : ${shown} / ${total}`;
    footer.appendChild(counter);

    if (state.rhymeDictState.hasMore) {
      const moreBtn = document.createElement("button");
      moreBtn.type = "button";
      moreBtn.className = "rdict-load-more-btn";
      moreBtn.textContent = state.rhymeDictState.loadingMore
        ? "Chargement…"
        : "Charger plus";
      moreBtn.disabled = state.rhymeDictState.loadingMore;
      moreBtn.addEventListener("click", () => fetchRhymeDict(true));
      footer.appendChild(moreBtn);
    }

    rhymeDictResultsEl.appendChild(footer);
  }

  function renderRhymeDictResults(data, append = false) {
    state.rhymeDictState.data = data;
    renderRhymeDictFilterPills(data);

    if (!data || !data.found) {
      state.rhymeDictState.items = [];
      state.rhymeDictState.offset = 0;
      state.rhymeDictState.hasMore = false;
      state.rhymeDictState.filteredTotal = 0;
      rhymeDictSoundBadge.textContent = "—";
      rhymeDictSubtitle.textContent = data && data.query
        ? `Aucun son reconnu pour « ${data.query} ».`
        : "Tapez un mot, un suffixe (-oir, -tion) ou une transcription API.";
      rhymeDictResultsEl.innerHTML = "";
      rhymeDictEmptyEl.textContent =
        "Essayez un autre mot, un suffixe (-oir, -tion) ou une notation API ([waʁ]).";
      rhymeDictEmptyEl.classList.toggle("hidden", !(data && data.query));
      return;
    }

    const total = data.total_matching || 0;
    const rhymeLabel = data.rhyme_sound_ipa ? `[${data.rhyme_sound_ipa}]` : "—";
    rhymeDictSoundBadge.textContent = `${rhymeLabel} · ${total}`;

    const modeLabel = RHYME_MODE_LABELS[data.mode] || data.mode;
    const genderPart =
      data.query_gender === "feminine"
        ? " · rime féminine"
        : data.query_gender === "masculine"
          ? " · rime masculine"
          : "";
    rhymeDictSubtitle.textContent =
      `Résolu (${modeLabel}) : [${data.resolved_ipa || data.rhyme_sound_ipa}]${genderPart}`;

    const page = data.candidates || [];
    state.rhymeDictState.filteredTotal =
      data.filtered_total != null ? data.filtered_total : page.length;
    state.rhymeDictState.hasMore = Boolean(data.has_more);

    if (!append) {
      state.rhymeDictState.items = [...page];
      state.rhymeDictState.offset = page.length;
      rhymeDictResultsEl.innerHTML = "";
      rhymeDictResultsEl.scrollTop = 0;

      if (!page.length) {
        rhymeDictEmptyEl.textContent = "Aucune rime ne correspond à ces filtres.";
        rhymeDictEmptyEl.classList.remove("hidden");
        return;
      }

      rhymeDictEmptyEl.classList.add("hidden");
      const frag = document.createDocumentFragment();
      page.forEach((cand, idx) => {
        frag.appendChild(buildRhymeDictItemEl(cand, idx));
      });
      rhymeDictResultsEl.appendChild(frag);
      updateRhymeDictFooter();
      return;
    }

    const baseIdx = state.rhymeDictState.items.length;
    state.rhymeDictState.items.push(...page);
    state.rhymeDictState.offset = state.rhymeDictState.items.length;
    const existingFooter = rhymeDictResultsEl.querySelector(".rdict-more-row");
    if (existingFooter) existingFooter.remove();

    const frag = document.createDocumentFragment();
    page.forEach((cand, i) => {
      frag.appendChild(buildRhymeDictItemEl(cand, baseIdx + i));
    });
    rhymeDictResultsEl.appendChild(frag);
    updateRhymeDictFooter();
  }

  async function fetchRhymeDict(append = false) {
    if (append) {
      if (state.rhymeDictState.loadingMore || !state.rhymeDictState.hasMore) {
        return;
      }
      state.rhymeDictState.loadingMore = true;
      updateRhymeDictFooter();
    } else {
      if (state.rhymeDictState.abortController) {
        state.rhymeDictState.abortController.abort();
      }
      state.rhymeDictState.loadingMore = false;
    }

    const query = state.rhymeDictState.query.trim();
    if (!query) {
      renderRhymeDictResults(null);
      return;
    }

    const controller = new AbortController();
    state.rhymeDictState.abortController = controller;
    if (!append) {
      rhymeDictSubtitle.textContent = "Recherche des rimes…";
    }

    const ctx = state.rhymeDictState.context;
    const payload = {
      query,
      tolerant_rhymes: state.tolerantRhymes,
      quality: state.rhymeDictState.quality,
      gender: state.rhymeDictState.gender,
      syllables: state.rhymeDictState.syllables,
      syllables_min: state.rhymeDictState.syllablesMin,
      pos: state.rhymeDictState.pos,
      offset: append ? state.rhymeDictState.offset : 0,
      limit: 80,
    };
    if (ctx) {
      payload.text = poemInput.value;
      payload.line_number = ctx.lineNumber;
      payload.char_offset = ctx.charOffset;
    }

    try {
      const response = await fetch("/api/rhymes/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        signal: controller.signal,
        body: JSON.stringify(payload),
      });
      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`);
      }
      const data = await response.json();
      if (state.rhymeDictState.abortController === controller) {
        state.rhymeDictState.loadingMore = false;
        renderRhymeDictResults(data, append);
      }
    } catch (err) {
      if (err.name === "AbortError") return;
      state.rhymeDictState.loadingMore = false;
      console.error("Erreur de recherche de rimes :", err);
      if (append) {
        updateRhymeDictFooter();
      } else {
        rhymeDictSubtitle.textContent = "";
        rhymeDictResultsEl.innerHTML = "";
        rhymeDictEmptyEl.textContent = "Impossible de charger les rimes.";
        rhymeDictEmptyEl.classList.remove("hidden");
      }
    }
  }

  // Events
  poemInput.addEventListener("input", () => {
    hideContextMenu();
    hideDefPopoverImmediate();
    if (state.rewriteMode) {
      closeSynonymsPanel();
    }
    updateLocalMeta();
    renderEditorTracks();
    scheduleAnalyze(350);
  });

  poemInput.addEventListener("contextmenu", (event) => {
    const target = getWordAtClientPoint(event.clientX, event.clientY);
    hideDefPopoverImmediate();
    if (!target) {
      hideContextMenu();
      return;
    }
    event.preventDefault();
    state.contextTarget = {
      ...target,
      clientX: event.clientX,
      clientY: event.clientY,
    };
    showContextMenu(event.clientX, event.clientY, target.word, target);
  });

  ctxSynonymsBtn.addEventListener("click", () => {
    const target = state.contextTarget;
    hideContextMenu();
    if (target) {
      openSynonymsPanel(target, "synonyms");
    }
  });

  ctxAntonymsBtn.addEventListener("click", () => {
    const target = state.contextTarget;
    hideContextMenu();
    if (target) {
      openSynonymsPanel(target, "antonyms");
    }
  });

  ctxLexicalFieldBtn.addEventListener("click", () => {
    const target = state.contextTarget;
    hideContextMenu();
    if (target) {
      openSynonymsPanel(target, "lexical_field");
    }
  });

  ctxRhymesBtn.addEventListener("click", () => {
    const target = state.contextTarget;
    hideContextMenu();
    if (target) {
      openRhymeDictPanel(target.word, {
        lineNumber: target.lineNumber,
        charOffset: target.charOffset,
      });
    }
  });

  ctxDefinitionBtn.addEventListener("click", () => {
    const target = state.contextTarget;
    hideContextMenu();
    if (target) {
      openEditorDefinitionPopover(target);
    }
  });

  ctxDieresisBtn.addEventListener("click", () => {
    const target = state.contextTarget;
    hideContextMenu();
    if (!target) return;
    const dieCand = findDieresisCandidateAt(target.lineNumber, target.charOffset);
    if (!dieCand) return;
    const nextMode =
      dieCand.active_mode === "syneresis" ? "dieresis" : "syneresis";
    toggleDieresisWord(dieCand.word, nextMode, dieCand.default_mode);
  });

  dieresisResetBtn.addEventListener("click", () => {
    state.dieresisOverrides = {};
    scheduleAnalyze(0);
  });

  function handleHeaderLexicalToolClick(relation) {
    closeRewritePopover();
    if (
      state.rightPanelMode === "synonyms" &&
      state.synMode === "free" &&
      state.synRelation === relation
    ) {
      closeSynonymsPanel();
    } else {
      openFreeSynonymsPanel(relation);
    }
  }

  rewriteMenuBtn.addEventListener("click", () => {
    toggleRewritePopover();
  });

  settingsBtn.addEventListener("click", () => {
    toggleSettingsPopover();
  });

  openSynonymsBtn.addEventListener("click", () => {
    handleHeaderLexicalToolClick("synonyms");
  });

  openAntonymsBtn.addEventListener("click", () => {
    handleHeaderLexicalToolClick("antonyms");
  });

  openLexicalFieldBtn.addEventListener("click", () => {
    handleHeaderLexicalToolClick("lexical_field");
  });

  synSearchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(state.freeSynState.debounceTimer);
    if (synSearchInput.value.trim() !== state.freeSynState.query.trim()) {
      state.freeSynState.requireSameRhyme = false;
    }
    state.freeSynState.query = synSearchInput.value;
    fetchFreeSynonyms();
  });

  synSearchInput.addEventListener("input", () => {
    if (synSearchInput.value.trim() !== state.freeSynState.query.trim()) {
      state.freeSynState.requireSameRhyme = false;
    }
    state.freeSynState.query = synSearchInput.value;
    clearTimeout(state.freeSynState.debounceTimer);
    state.freeSynState.debounceTimer = setTimeout(fetchFreeSynonyms, 280);
  });

  synFreePosEl.addEventListener("change", () => {
    state.freeSynState.pos = synFreePosEl.value;
    if (state.freeSynState.query.trim()) {
      fetchFreeSynonyms();
    }
  });

  synFreeRhymeFilter.addEventListener("click", () => {
    if (synFreeRhymeFilter.disabled) return;
    state.freeSynState.requireSameRhyme = !state.freeSynState.requireSameRhyme;
    fetchFreeSynonyms();
  });

  openRhymeDictBtn.addEventListener("click", () => {
    closeRewritePopover();
    if (state.rightPanelMode === "rhyme-dict") {
      closeRhymeDictPanel();
    } else {
      openRhymeDictPanel();
    }
  });

  rhymeDictBackBtn.addEventListener("click", () => {
    closeRhymeDictPanel();
  });

  rhymeDictForm.addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(state.rhymeDictState.debounceTimer);
    state.rhymeDictState.query = rhymeDictInput.value;
    state.rhymeDictState.context = null;
    fetchRhymeDict();
  });

  rhymeDictInput.addEventListener("input", () => {
    state.rhymeDictState.query = rhymeDictInput.value;
    state.rhymeDictState.context = null;
    clearTimeout(state.rhymeDictState.debounceTimer);
    state.rhymeDictState.debounceTimer = setTimeout(fetchRhymeDict, 280);
  });

  rhymeDictGenderEl.addEventListener("change", () => {
    state.rhymeDictState.gender = rhymeDictGenderEl.value;
    if (state.rhymeDictState.query.trim()) {
      fetchRhymeDict();
    }
  });

  rhymeDictPosEl.addEventListener("change", () => {
    state.rhymeDictState.pos = rhymeDictPosEl.value;
    if (state.rhymeDictState.query.trim()) {
      fetchRhymeDict();
    }
  });

  rhymeDictResultsEl.addEventListener("scroll", () => {
    hideDefPopoverImmediate();
    if (
      state.rhymeDictState.hasMore &&
      !state.rhymeDictState.loadingMore &&
      rhymeDictResultsEl.scrollTop + rhymeDictResultsEl.clientHeight >=
        rhymeDictResultsEl.scrollHeight - 80
    ) {
      fetchRhymeDict(true);
    }
  });

  synResults.addEventListener("scroll", () => {
    hideDefPopoverImmediate();
  });

  synonymsBackBtn.addEventListener("click", () => {
    closeSynonymsPanel();
  });

  synRhymeFilter.addEventListener("click", () => {
    if (synRhymeFilter.disabled) return;
    state.synonymState.requireSameRhyme = !state.synonymState.requireSameRhyme;
    fetchSynonyms();
  });

  editorScroll.addEventListener("scroll", () => {
    hideContextMenu();
    hideDefPopoverImmediate();
  });
  editorCenter.addEventListener("scroll", () => {
    hideContextMenu();
    hideDefPopoverImmediate();
  });

  document.addEventListener("click", (event) => {
    if (
      !rewritePopover.classList.contains("hidden") &&
      !rewritePopover.contains(event.target) &&
      !rewriteMenuBtn.contains(event.target)
    ) {
      closeRewritePopover();
    }
    if (
      !settingsPopover.classList.contains("hidden") &&
      !settingsPopover.contains(event.target) &&
      !settingsBtn.contains(event.target)
    ) {
      closeSettingsPopover();
    }
    if (!contextMenu.classList.contains("hidden") && !contextMenu.contains(event.target)) {
      hideContextMenu();
    }
    if (
      !defPopover.classList.contains("hidden") &&
      defPopoverState.pinned &&
      !defPopover.contains(event.target) &&
      !ctxDefinitionBtn.contains(event.target)
    ) {
      hideDefPopoverImmediate();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (!defPopover.classList.contains("hidden")) {
      hideDefPopoverImmediate();
    } else if (!contextMenu.classList.contains("hidden")) {
      hideContextMenu();
    } else if (!settingsPopover.classList.contains("hidden")) {
      closeSettingsPopover();
    } else if (!rewritePopover.classList.contains("hidden")) {
      closeRewritePopover();
    } else if (state.rightPanelMode === "synonyms") {
      closeSynonymsPanel();
    } else if (state.rightPanelMode === "rhyme-dict") {
      closeRhymeDictPanel();
    }
  });

  window.addEventListener("resize", () => {
    hideContextMenu();
    hideDefPopoverImmediate();
    closeHeaderPopovers();
    const lineCount = Math.max(1, poemInput.value.split("\n").length);
    updateEditorSize(lineCount);
  });

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      setActiveTab(btn.dataset.tab);
    });
  });

  targetFormSelect.addEventListener("change", () => {
    state.targetForm = targetFormSelect.value;
    state.targetMeter = DEFAULT_METER_BY_FORM[state.targetForm] || "libre";
    syncMeterSelectForForm();
    if (poemInput.value.trim()) {
      scheduleAnalyze(0);
    } else {
      renderForm(null);
    }
  });

  targetMeterSelect.addEventListener("change", () => {
    state.targetMeter = targetMeterSelect.value;
    if (poemInput.value.trim()) {
      scheduleAnalyze(0);
    } else {
      renderForm(null);
    }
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
      if (state.rightPanelMode === "synonyms") {
        if (state.synMode === "free") {
          if (state.freeSynState.query.trim()) {
            fetchFreeSynonyms();
          }
        } else {
          fetchSynonyms();
        }
      } else if (
        state.rightPanelMode === "rhyme-dict" &&
        state.rhymeDictState.query.trim()
      ) {
        fetchRhymeDict();
      }
    });
  });

  toggleIpaBtn.addEventListener("click", () => {
    state.showIpa = !state.showIpa;
    toggleIpaBtn.classList.toggle("active", state.showIpa);
    toggleIpaBtn.setAttribute("aria-pressed", String(state.showIpa));
    toggleIpaBtn.setAttribute("aria-checked", String(state.showIpa));
    editorFrame.classList.toggle("show-ipa", state.showIpa);
    renderEditorTracks();
  });

  clearBtn.addEventListener("click", () => {
    titleInput.value = "";
    poemInput.value = "";
    hideContextMenu();
    closeHeaderPopovers();
    if (state.rewriteMode) {
      closeSynonymsPanel();
    }
    state.lockedRhyme = null;
    state.hoverRhyme = null;
    state.hoverFigure = null;
    state.lockedFigureKey = null;
    state.lockedFigure = null;
    state.hoverIssueSpan = null;
    state.focusSpan = null;
    state.dieresisOverrides = {};
    updateLocalMeta();
    renderAnalysis(null);
    poemInput.focus();
  });

  // Init
  syncMeterSelectForForm();
  renderRhymeDictFilterPills(null);
  setActiveTab(state.activeTab);
  setRightPanelMode("analysis");
  updateModeExplanation();
  updateLocalMeta();
  renderEditorTracks();
})();
