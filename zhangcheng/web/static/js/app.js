(() => {
  "use strict";

  const state = { file: null, meta: null, result: null, filter: "all", busy: false };
  const instantScroll = new URLSearchParams(window.location.search).has("instant");
  const $ = (selector) => document.querySelector(selector);
  const $$ = (selector) => Array.from(document.querySelectorAll(selector));
  const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[char]));

  const severityNames = { high: "高风险", medium: "中风险", low: "提示" };
  const sourceNames = { model: "模型", rule_prior: "领域规则", keyword_fallback: "关键词兜底" };

  async function init() {
    try {
      const response = await fetch("/api/meta");
      const data = await response.json();
      state.meta = data;
      renderDimensions(data);
      if (!data.model_loaded) {
        showToast("模型文件未加载，当前使用关键词兜底，请先运行训练脚本。");
      }
    } catch (error) {
      $("#dimension-list").innerHTML = '<p class="inline-error">审查维度加载失败，请刷新页面。</p>';
    }
  }

  function renderDimensions(meta) {
    const groups = {};
    meta.categories.forEach((category) => {
      if (!groups[category.dimension]) groups[category.dimension] = { name: category.dimension_name, items: [] };
      groups[category.dimension].items.push(category.name);
    });
    $("#dimension-list").innerHTML = Object.values(groups).map((group) => `
      <div class="dimension-group">
        <h4>${esc(group.name)}</h4>
        <div class="dimension-tags">${group.items.map((name) => `<span>${esc(name)}</span>`).join("")}</div>
      </div>`).join("");
  }

  function switchTab(tab) {
    $$(".tab").forEach((button) => {
      const active = button.dataset.tab === tab;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", String(active));
    });
    $("#pane-upload").hidden = tab !== "upload";
    $("#pane-paste").hidden = tab !== "paste";
    hideError();
  }

  function setFile(file) {
    if (!file) return;
    const allowed = [".docx", ".pdf", ".txt", ".md"];
    const suffix = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!allowed.includes(suffix)) {
      showError("仅支持 .docx、.pdf、.txt、.md 格式。");
      return;
    }
    if (file.size > 10 * 1024 * 1024) {
      showError("文件超过 10MB，请拆分后上传。");
      return;
    }
    state.file = file;
    $("#selected-name").textContent = file.name;
    $("#selected-size").textContent = `${formatSize(file.size)} · 已准备就绪`;
    $("#selected-file").hidden = false;
    $("#dropzone").hidden = true;
    $("#review-button").disabled = false;
    hideError();
  }

  function clearFile() {
    state.file = null;
    $("#file-input").value = "";
    $("#selected-file").hidden = true;
    $("#dropzone").hidden = false;
    $("#review-button").disabled = true;
  }

  function formatSize(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function showError(message) {
    $("#inline-error").textContent = message;
    $("#inline-error").hidden = false;
  }

  function hideError() {
    $("#inline-error").hidden = true;
  }

  function setBusy(busy) {
    state.busy = busy;
    $("#review-button").disabled = busy || !state.file;
    $("#paste-review-button").disabled = busy;
    $$(".sample-button").forEach((button) => { button.disabled = busy; });
  }

  function startProgress(label) {
    $("#progress-card").hidden = false;
    $("#progress-file").textContent = label;
    const steps = $$(".progress-step");
    steps.forEach((step, index) => {
      step.classList.toggle("active", index === 0);
      step.classList.remove("done");
    });
    let current = 0;
    const timer = setInterval(() => {
      if (current >= steps.length - 1) return;
      steps[current].classList.remove("active");
      steps[current].classList.add("done");
      current += 1;
      steps[current].classList.add("active");
    }, 850);
    return () => {
      clearInterval(timer);
      steps.forEach((step) => { step.classList.remove("active"); step.classList.add("done"); });
      setTimeout(() => { $("#progress-card").hidden = true; }, 450);
    };
  }

  async function runReview({ file, sampleId, text, label }) {
    if (state.busy) return;
    hideError();
    setBusy(true);
    const finishProgress = startProgress(label || "正在处理…");
    try {
      const form = new FormData();
      if (file) form.append("file", file);
      if (sampleId) form.append("sample_id", sampleId);
      if (text) form.append("text", text);
      const response = await fetch("/api/review", { method: "POST", body: form });
      const data = await response.json();
      if (!response.ok || !data.ok) throw new Error(data.error || "审查失败，请稍后重试。");
      state.result = data.review;
      renderResult(data.review);
      $("#results").hidden = false;
      if (instantScroll) {
        setTimeout(() => window.scrollTo(0, $("#results").offsetTop - 88), 80);
      } else {
        $("#results").scrollIntoView({ behavior: "smooth", block: "start" });
      }
    } catch (error) {
      showError(error.message || "网络异常，请稍后重试。");
      $("#review").scrollIntoView({ behavior: "smooth", block: "start" });
    } finally {
      finishProgress();
      setBusy(false);
    }
  }

  function renderResult(result) {
    const scoreColor = result.score >= 90 ? "#2f6f5e" : result.score >= 80 ? "#c79a3b" : "#c44536";
    const ring = $("#score-ring");
    ring.style.setProperty("--score", result.score);
    ring.style.background = `conic-gradient(${scoreColor} calc(${result.score} * 1%), #ece7dd 0)`;
    $("#score-value").textContent = result.score;
    $("#result-company").textContent = result.company_name;
    $("#grade-pill").textContent = `${result.grade} · ${result.grade_label}`;
    $("#grade-pill").style.color = scoreColor;
    $("#grade-pill").style.background = result.score >= 80 ? "#e4f0ea" : "#f8e8e3";
    $("#result-meta").textContent = `${result.filename} · ${result.company_type}${result.is_one_person ? " · 一人公司" : ""} · ${result.created_at} · ${result.narrative_source}`;
    $("#result-summary").textContent = result.summary;
    $("#download-image").href = result.image_url;
    $("#download-image").download = `章程审查报告_${result.company_name}_${result.result_id}.png`;
    $("#download-json").href = result.json_url;
    $("#download-json").download = `章程审查结果_${result.result_id}.json`;

    $("#metric-grid").innerHTML = [
      ["high", "高风险", result.counts.high],
      ["medium", "中风险", result.counts.medium],
      ["low", "提示", result.counts.low],
      ["", "识别条款", result.stats.article_count]
    ].map(([type, label, value]) => `<div class="metric ${type}"><span>${label}</span><strong>${value}</strong></div>`).join("");

    renderRadar(result.dimensions);
    renderDimensionScores(result.dimensions);
    renderCoverage(result.coverage);
    renderFilters(result);
    renderFindings(result);
    renderArticles(result.articles);
    $("#report-preview").src = result.image_url;
    $("#result-disclaimer").textContent = result.legal_notice;
  }

  function renderRadar(dimensions) {
    const cx = 170, cy = 142, radius = 88;
    const angles = dimensions.map((_, index) => -Math.PI / 2 + index * 2 * Math.PI / dimensions.length);
    const point = (ratio, angle) => [cx + Math.cos(angle) * radius * ratio, cy + Math.sin(angle) * radius * ratio];
    const polygon = (ratio) => angles.map((angle) => point(ratio, angle).join(",")).join(" ");
    const dataPoints = dimensions.map((dimension, index) => point(dimension.score / 100, angles[index]).join(",")).join(" ");
    const grid = [0.25, 0.5, 0.75, 1].map((ratio) => `<polygon points="${polygon(ratio)}" fill="none" stroke="#e4dccd" stroke-width="1"/>`).join("");
    const axes = angles.map((angle) => {
      const [x, y] = point(1, angle);
      return `<line x1="${cx}" y1="${cy}" x2="${x}" y2="${y}" stroke="#e4dccd"/>`;
    }).join("");
    const labels = dimensions.map((dimension, index) => {
      const [x, y] = point(1.28, angles[index]);
      const anchor = x < cx - 10 ? "end" : x > cx + 10 ? "start" : "middle";
      return `<text x="${x}" y="${y + 4}" text-anchor="${anchor}" fill="#6e7280" font-size="11">${esc(dimension.name)}</text>`;
    }).join("");
    const dots = dimensions.map((dimension, index) => {
      const [x, y] = point(dimension.score / 100, angles[index]);
      return `<circle cx="${x}" cy="${y}" r="3" fill="#c44536"/>`;
    }).join("");
    $("#radar-chart").innerHTML = `<svg viewBox="0 0 340 285" role="img" aria-label="五维风险画像">${grid}${axes}<polygon points="${dataPoints}" fill="rgba(196,69,54,.13)" stroke="#c44536" stroke-width="2"/>${dots}${labels}</svg>`;
  }

  function renderDimensionScores(dimensions) {
    $("#dimension-scores").innerHTML = dimensions.map((dimension) => {
      const color = dimension.score >= 85 ? "#2f6f5e" : dimension.score >= 65 ? "#c79a3b" : "#c44536";
      return `<div class="dimension-row"><span>${esc(dimension.name)}</span><div class="bar"><i style="width:${dimension.score}%;background:${color}"></i></div><strong>${dimension.score}</strong></div>`;
    }).join("");
  }

  function renderCoverage(coverage) {
    $("#coverage-grid").innerHTML = coverage.map((item) => {
      const type = item.status === "缺失" ? "missing" : item.status === "替代安排" ? "alternative" : item.status === "法定调整" ? "adjusted" : "";
      const detail = item.status === "已覆盖" ? `第 ${item.article_numbers.slice(0, 4).join("、")} 条` : item.status;
      return `<div class="coverage-item ${type}"><strong>${esc(item.name)}</strong><small>${esc(detail)}</small><span class="status">${esc(item.status)}</span></div>`;
    }).join("");
  }

  function renderFilters(result) {
    const filters = [["all", "全部", result.findings.length], ["high", "高风险", result.counts.high], ["medium", "中风险", result.counts.medium], ["low", "提示", result.counts.low]];
    $("#finding-filters").innerHTML = filters.map(([key, label, count]) => `<button class="filter-button ${state.filter === key ? "active" : ""}" data-filter="${key}">${label} ${count}</button>`).join("");
  }

  function renderFindings(result) {
    const findings = state.filter === "all" ? result.findings : result.findings.filter((item) => item.severity === state.filter);
    if (!findings.length) {
      $("#findings-list").innerHTML = '<div class="empty-state">当前筛选下没有风险项。未触发规则不代表不存在法律风险，仍请人工复核。</div>';
      return;
    }
    $("#findings-list").innerHTML = findings.map((finding) => {
      const evidence = finding.evidence && finding.evidence.length ? finding.evidence.slice(0, 2).map((item) => `第${esc(item.article_number)}条：${esc(item.text)}`).join("<br>") : "";
      return `<article class="finding">
        <div class="finding-top"><span class="severity ${finding.severity}">${severityNames[finding.severity]}</span><span class="rule-id">${esc(finding.rule_id)}</span><span class="rule-id">${esc(finding.category_name)}</span></div>
        <h4>${esc(finding.title)}</h4>
        <p>${esc(finding.description)}</p>
        <div class="legal-basis">${finding.legal_basis.map((basis) => `<span>${esc(basis)}</span>`).join("")}</div>
        ${evidence ? `<div class="evidence">${evidence}</div>` : ""}
        <p class="suggestion">整改建议：${esc(finding.suggestion)}</p>
      </article>`;
    }).join("");
  }

  function renderArticles(articles) {
    $("#article-list").innerHTML = articles.map((article) => `<details class="article-item">
      <summary><span class="article-no">第${esc(article.number)}条</span><span class="article-category">${esc(article.category_name)}<span class="article-source">${esc(sourceNames[article.classification_source] || article.classification_source)}</span></span><span class="article-confidence">置信度 ${(article.confidence * 100).toFixed(0)}%</span></summary>
      <div class="article-body">${esc(article.text)}</div>
    </details>`).join("");
  }

  function openModal() {
    if (!state.result) return;
    $("#modal-image").src = state.result.image_url;
    $("#image-modal").hidden = false;
    document.body.style.overflow = "hidden";
  }

  function closeModal() {
    $("#image-modal").hidden = true;
    document.body.style.overflow = "";
  }

  function showToast(message) {
    $("#toast").textContent = message;
    $("#toast").hidden = false;
    clearTimeout(showToast.timer);
    showToast.timer = setTimeout(() => { $("#toast").hidden = true; }, 3600);
  }

  $$(".tab").forEach((button) => button.addEventListener("click", () => switchTab(button.dataset.tab)));
  $("#dropzone").addEventListener("click", () => $("#file-input").click());
  $("#dropzone").addEventListener("keydown", (event) => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); $("#file-input").click(); }
  });
  $("#file-input").addEventListener("change", (event) => setFile(event.target.files[0]));
  $("#clear-file").addEventListener("click", clearFile);
  ["dragenter", "dragover"].forEach((name) => $("#dropzone").addEventListener(name, (event) => {
    event.preventDefault(); $("#dropzone").classList.add("dragover");
  }));
  ["dragleave", "drop"].forEach((name) => $("#dropzone").addEventListener(name, (event) => {
    event.preventDefault(); $("#dropzone").classList.remove("dragover");
  }));
  $("#dropzone").addEventListener("drop", (event) => setFile(event.dataTransfer.files[0]));
  $("#review-button").addEventListener("click", () => {
    if (state.file) runReview({ file: state.file, label: state.file.name });
  });
  $("#paste-text").addEventListener("input", (event) => { $("#paste-count").textContent = `${event.target.value.length} 字`; });
  $("#paste-review-button").addEventListener("click", () => {
    const text = $("#paste-text").value.trim();
    if (!text) { showError("请先粘贴章程正文。"); return; }
    runReview({ text, label: "粘贴章程.txt" });
  });
  $$(".sample-button").forEach((button) => button.addEventListener("click", () => {
    const sample = state.meta?.samples.find((item) => item.id === button.dataset.sample);
    runReview({ sampleId: button.dataset.sample, label: sample?.title || button.textContent });
  }));
  $("#hero-demo").addEventListener("click", () => {
    runReview({ sampleId: "compliant", label: "规范示例 · 澄明科技" });
  });
  $("#reset-button").addEventListener("click", () => {
    clearFile();
    $("#results").hidden = true;
    $("#review").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  $("#finding-filters").addEventListener("click", (event) => {
    const button = event.target.closest("[data-filter]");
    if (!button || !state.result) return;
    state.filter = button.dataset.filter;
    renderFilters(state.result);
    renderFindings(state.result);
  });
  $("#view-image").addEventListener("click", openModal);
  $("#preview-image-top").addEventListener("click", openModal);
  $("#report-preview").addEventListener("click", openModal);
  $("#modal-close").addEventListener("click", closeModal);
  $("#image-modal").addEventListener("click", (event) => { if (event.target === $("#image-modal")) closeModal(); });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeModal(); });

  init();
  const params = new URLSearchParams(window.location.search);
  const demo = params.get("demo");
  if (["compliant", "risky", "one_person"].includes(demo)) {
    setTimeout(() => runReview({ sampleId: demo, label: `演示样例 · ${demo}` }), 350);
  }
})();
