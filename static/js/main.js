/* ============================================
   SmartBuild — Main JavaScript
   Suprith M S | SIT Tumakuru | VTU 2025-26
   ============================================ */

// ── FORMAT HELPERS ──────────────────────────
function formatINR(n) {
  n = Math.round(n);
  if (n >= 10000000) return '₹' + (n / 10000000).toFixed(1) + 'Cr';
  if (n >= 100000)   return '₹' + (n / 100000).toFixed(1) + 'L';
  return '₹' + n.toLocaleString('en-IN');
}

// ── MODAL ────────────────────────────────────
function openModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add('open');
}
function closeModal(id) {
  const el = document.getElementById(id);
  if (el) el.classList.remove('open');
}
document.addEventListener('click', e => {
  if (e.target.classList.contains('modal-overlay'))
    e.target.classList.remove('open');
});

// ── TOAST ────────────────────────────────────
function showToast(msg, type = 'success') {
  const colors = {
    success: { bg: 'rgba(34,197,94,0.15)',  border: 'rgba(34,197,94,0.35)',  txt: '#22c55e' },
    error:   { bg: 'rgba(239,68,68,0.15)',  border: 'rgba(239,68,68,0.35)',  txt: '#ef4444' },
    info:    { bg: 'rgba(59,130,246,0.15)', border: 'rgba(59,130,246,0.35)', txt: '#3b82f6' },
  };
  const c = colors[type] || colors.info;
  const t = document.createElement('div');
  t.style.cssText = [
    'position:fixed', 'bottom:24px', 'right:24px', 'z-index:9999',
    'padding:12px 20px', 'border-radius:10px', 'font-size:13px',
    'font-weight:500', 'font-family:Inter,sans-serif',
    `background:${c.bg}`, `border:1px solid ${c.border}`, `color:${c.txt}`,
    'transition:opacity .4s', 'opacity:1'
  ].join(';');
  t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => { t.style.opacity = '0'; setTimeout(() => t.remove(), 400); }, 3000);
}

// ── API HELPER ───────────────────────────────
async function apiPost(url, data) {
  const r = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  });
  return r.json();
}

// ── PROGRESS BARS ANIMATION ──────────────────
function animateBars() {
  document.querySelectorAll('.progress-fill[data-w]').forEach(el => {
    setTimeout(() => { el.style.width = el.dataset.w + '%'; }, 120);
  });
}

// ── COUNT-UP ANIMATION ───────────────────────
function countUp() {
  document.querySelectorAll('[data-count]').forEach(el => {
    const target = parseFloat(el.dataset.count);
    const t0 = performance.now();
    const dur = 1300;
    const tick = now => {
      const p = Math.min((now - t0) / dur, 1);
      const ease = 1 - Math.pow(1 - p, 3);
      el.textContent = Math.round(target * ease).toLocaleString();
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
}

// ── NAV SCROLL EFFECT ────────────────────────
function initNavScroll() {
  const nav = document.querySelector('.nav');
  if (!nav) return;
  window.addEventListener('scroll', () => {
    nav.style.background = window.scrollY > 20
      ? 'rgba(15,17,23,0.98)'
      : 'rgba(15,17,23,0.92)';
  }, { passive: true });
}

// ── MOBILE SIDEBAR TOGGLE ────────────────────
function initMobileSidebar() {
  const topbar = document.querySelector('.topbar');
  const sidebar = document.querySelector('.sidebar');
  if (topbar && sidebar) {
    if (!document.querySelector('.sidebar-toggle-btn')) {
      const toggleBtn = document.createElement('button');
      toggleBtn.className = 'sidebar-toggle-btn';
      toggleBtn.innerHTML = '☰';
      toggleBtn.title = 'Toggle Sidebar';
      toggleBtn.style.cssText = `
        display: none;
        background: none;
        border: none;
        color: var(--text);
        font-size: 22px;
        cursor: pointer;
        padding: 4px 8px;
        margin-right: 12px;
        align-items: center;
        justify-content: center;
        border-radius: 6px;
        transition: background 0.2s;
      `;
      
      toggleBtn.onmouseover = () => toggleBtn.style.background = 'var(--bg3)';
      toggleBtn.onmouseout = () => toggleBtn.style.background = 'none';

      toggleBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        sidebar.classList.toggle('open');
      });

      // Insert toggle button at the very beginning of the topbar
      topbar.insertBefore(toggleBtn, topbar.firstChild);
    }
  }
}

// Close sidebar when clicking outside on mobile
document.addEventListener('click', (e) => {
  const sidebar = document.querySelector('.sidebar');
  const toggleBtn = document.querySelector('.sidebar-toggle-btn');
  if (sidebar && sidebar.classList.contains('open')) {
    if (!sidebar.contains(e.target) && (!toggleBtn || !toggleBtn.contains(e.target))) {
      sidebar.classList.remove('open');
    }
  }
});

// ── DOM READY ────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  animateBars();
  countUp();
  initNavScroll();
  initMobileSidebar();
});

// ── AI: COST ESTIMATOR ───────────────────────
async function runCostEstimate() {
  const btn = document.getElementById('btn-estimate');
  if (!btn) return;
  btn.disabled = true; btn.textContent = 'Estimating…';

  const payload = {
    area_sqft: parseFloat(document.getElementById('c-area').value)     || 5000,
    category:  document.getElementById('c-category').value,
    location:  document.getElementById('c-location').value,
    floors:    parseInt(document.getElementById('c-floors').value)      || 3,
    quality:   document.getElementById('c-quality').value,
  };

  try {
    const res = await apiPost('/api/ai/cost-estimate', payload);

    document.getElementById('cost-result').style.display = 'block';
    document.getElementById('r-total').textContent   = formatINR(res.estimated);
    document.getElementById('r-lower').textContent   = formatINR(res.lower);
    document.getElementById('r-upper').textContent   = formatINR(res.upper);
    document.getElementById('r-sqft').textContent    = '₹' + res.per_sqft + '/sqft';
    document.getElementById('r-conf').textContent    = res.confidence + '%';

    // breakdown bars
    const colours = ['#3b82f6','#6366f1','#14b8a6','#f59e0b','#ef4444','#a855f7'];
    const barsEl  = document.getElementById('cost-bars');
    barsEl.innerHTML = '';
    Object.entries(res.breakdown).forEach(([k, v], i) => {
      const pct = Math.round(v / res.estimated * 100);
      barsEl.insertAdjacentHTML('beforeend', `
        <div class="bar-row">
          <div class="bar-lbl-row"><span>${k}</span><span>${formatINR(v)} (${pct}%)</span></div>
          <div class="bar-track-sm">
            <div class="bar-fill-sm" style="width:${pct}%;background:${colours[i % colours.length]}"></div>
          </div>
        </div>`);
    });
  } catch (e) { showToast('Estimation failed', 'error'); }

  btn.disabled = false; btn.textContent = '🤖 Get AI Estimate';
}

// ── AI: TIMELINE PREDICTOR ───────────────────
async function runTimeline() {
  const btn = document.getElementById('btn-timeline');
  if (!btn) return;
  btn.disabled = true; btn.textContent = 'Predicting…';

  const payload = {
    area_sqft: parseFloat(document.getElementById('t-area').value)    || 5000,
    category:  document.getElementById('t-category').value,
    floors:    parseInt(document.getElementById('t-floors').value)     || 3,
    workers:   parseInt(document.getElementById('t-workers').value)    || 60,
  };

  try {
    const res = await apiPost('/api/ai/timeline', payload);

    document.getElementById('timeline-result').style.display = 'block';
    document.getElementById('tl-est').textContent  = res.estimated_days   + ' days';
    document.getElementById('tl-opt').textContent  = res.optimistic_days  + ' days';
    document.getElementById('tl-pess').textContent = res.pessimistic_days + ' days';
    const tlBadge = document.getElementById('tl-model-badge');
    if (tlBadge) tlBadge.textContent = res.model_used || 'AI';

    const colours = ['#3b82f6','#22c55e','#f59e0b','#6366f1','#14b8a6','#ef4444'];
    const phEl   = document.getElementById('phase-bars');
    phEl.innerHTML = '';
    Object.entries(res.phases).forEach(([k, v], i) => {
      const pct = Math.round(v / res.estimated_days * 100);
      phEl.insertAdjacentHTML('beforeend', `
        <div class="bar-row">
          <div class="bar-lbl-row"><span>${k}</span><span>${v} days (${pct}%)</span></div>
          <div class="bar-track-sm">
            <div class="bar-fill-sm" style="width:${pct}%;background:${colours[i % colours.length]}"></div>
          </div>
        </div>`);
    });
  } catch (e) { showToast('Prediction failed', 'error'); }

  btn.disabled = false; btn.textContent = '📅 Predict Timeline';
}

// ── AI: RISK ANALYSER ────────────────────────
async function runRiskAnalysis() {
  const pid = document.getElementById('risk-pid').value;
  const btn = document.getElementById('btn-risk');
  if (!btn) return;
  btn.disabled = true; btn.textContent = 'Analysing…';
  try {
    const res  = await fetch('/api/ai/risk-analysis/' + pid);
    const data = await res.json();
    const lc   = { high:'#ef4444', medium:'#f59e0b', low:'#22c55e' };
    let wHtml  = '';
    if (data.weather) {
      const w = data.weather;
      const wc = (w.rain_mm>10||w.condition==='Thunderstorm') ? '#ef4444'
               : (w.rain_mm>3||w.wind_kmh>40||w.temp>38)     ? '#f59e0b' : '#22c55e';
      const wi = w.condition==='Clear'?'☀️':w.condition==='Cloudy'?'⛅':
                 (w.condition==='Heavy Rain'||w.condition==='Thunderstorm')?'⛈️':
                 w.condition==='Light Rain'?'🌧️':'🌡️';
      wHtml = `<div style="background:var(--bg2);border:1px solid ${wc}44;border-radius:10px;
        padding:12px 14px;margin-bottom:14px;display:flex;align-items:center;gap:12px;flex-wrap:wrap;">
        <div style="font-size:26px;">${wi}</div>
        <div>
          <div style="font-weight:600;font-size:13px;color:${wc};">
            ${w.condition}${w.source==='live'?' (live weather)':' (offline fallback)'}
          </div>
          <div style="font-size:12px;color:var(--text2);margin-top:2px;">
            🌡️ ${w.temp}°C &nbsp;·&nbsp; 💧 ${w.rain_mm}mm rain
            &nbsp;·&nbsp; 💨 ${w.wind_kmh}km/h &nbsp;·&nbsp; 💦 ${w.humidity}% humidity
          </div>
        </div>
      </div>`;
    }
    let html = `<div class="ai-card">
      <div class="ai-card-title">⚠️ AI Risk Analysis Report</div>
      <div class="result-grid" style="margin-bottom:14px;">
        <div class="result-kpi">
          <div class="result-kpi-lbl">Overall Level</div>
          <div class="result-kpi-val" style="color:${lc[data.overall_level]||'#f59e0b'}">
            ${data.overall_level.toUpperCase()}
          </div>
        </div>
        <div class="result-kpi">
          <div class="result-kpi-lbl">Risk Score</div>
          <div class="result-kpi-val">${data.overall_score}<span style="font-size:13px;color:var(--text3)">/100</span></div>
        </div>
      </div>${wHtml}`;
    if (!data.risks||data.risks.length===0) {
      html += '<p style="color:var(--text3);font-size:13px;padding:8px 0;">No significant risks detected.</p>';
    } else {
      data.risks.forEach(r => {
        html += `<div style="background:var(--bg2);border:1px solid var(--border);border-radius:10px;padding:14px;margin-bottom:10px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:7px;">
            <span style="font-weight:600;font-size:13px;">${r.title}</span>
            <span class="sev-${r.severity}">${r.severity.toUpperCase()}</span>
          </div>
          <div style="display:flex;gap:16px;font-size:11px;color:var(--text3);margin-bottom:7px;">
            <span>Probability: <strong style="color:var(--text)">${r.probability}%</strong></span>
            <span>Impact: <strong style="color:var(--text)">${r.impact}%</strong></span>
          </div>
          <p style="font-size:12px;color:var(--text2);margin-bottom:7px;">${r.description}</p>
          <div style="background:rgba(59,130,246,0.06);border:1px solid rgba(59,130,246,0.15);
               border-radius:6px;padding:8px 10px;font-size:11px;color:var(--accent);">
            ✅ ${r.mitigation}
          </div>
        </div>`;
      });
    }
    html += '</div>';
    document.getElementById('risk-result').innerHTML = html;
    document.getElementById('risk-result').style.display = 'block';
  } catch(e) { showToast('Analysis failed — check connection.','error'); }
  btn.disabled = false; btn.textContent = '⚠️ Analyse Risks';
}

function predictBudget() {
  const sqftInput = document.getElementById('p-sqft');
  const floorsInput = document.getElementById('p-floors');
  const qualityInput = document.getElementById('p-quality');
  const categoryInput = document.getElementById('p-category');
  const locationInput = document.getElementById('p-location');
  const budgetInput = document.getElementById('p-budget');
  const badge = document.getElementById('ai-predict-badge');
  
  if (!sqftInput || !budgetInput) return;
  
  const sqft = parseFloat(sqftInput.value) || 0;
  const floors = parseInt(floorsInput ? floorsInput.value : 1) || 1;
  const quality = qualityInput ? qualityInput.value : 'Standard';
  const category = categoryInput ? categoryInput.value : 'Residential';
  const location = locationInput ? (locationInput.value || '').trim().toLowerCase() : '';
  
  if (sqft <= 0) {
    if (badge) badge.style.display = 'none';
    return;
  }
  
  // Base cost per sqft
  let baseCost = 2000;
  if (quality === 'Basic') baseCost = 1500;
  else if (quality === 'Standard') baseCost = 2000;
  else if (quality === 'Premium') baseCost = 3000;
  else if (quality === 'Luxury') baseCost = 4500;
  
  // Category multiplier
  let catMult = 1.0;
  if (category === 'Commercial') catMult = 1.2;
  else if (category === 'Industrial') catMult = 1.1;
  else if (category === 'Infrastructure') catMult = 1.3;
  
  // Location multiplier
  let locMult = 1.0;
  if (location.includes('bengaluru') || location.includes('bangalore') || location.includes('mumbai') || location.includes('delhi')) {
    locMult = 1.2;
  } else if (location.includes('chennai') || location.includes('hyderabad') || location.includes('pune')) {
    locMult = 1.1;
  }
  
  // Floors multiplier
  let floorMult = 1.0;
  if (floors > 10) floorMult = 1.3;
  else if (floors > 3) floorMult = 1.15;
  else if (floors > 1) floorMult = 1.05;
  
  const predicted = Math.round(sqft * baseCost * catMult * locMult * floorMult);
  budgetInput.value = predicted;
  
  if (badge) badge.style.display = 'inline-block';
}

async function deleteProject(id, name) {
  if (!confirm(`⚠️ WARNING: Are you sure you want to delete "${name}"?\n\nThis will permanently delete all data, tasks, site reports, and expenses associated with this project. This action CANNOT be undone.`)) {
    return;
  }
  
  try {
    const res = await fetch(`/api/admin/project/${id}/delete`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      }
    });
    const data = await res.json();
    if (data.success) {
      showToast('Project deleted successfully!');
      setTimeout(() => {
        if (location.pathname.includes('/project/' + id)) {
          location.href = '/admin/projects';
        } else {
          location.reload();
        }
      }, 1200);
    } else {
      showToast(data.error || 'Failed to delete project.', 'error');
    }
  } catch (e) {
    showToast('Network error while deleting project.', 'error');
  }
}

// ── ADD PROJECT FORM ─────────────────────────
async function submitProject() {
  const data = {
    name:             document.getElementById('p-name').value,
    client_id:        document.getElementById('p-client').value,
    budget:           document.getElementById('p-budget').value,
    category:         document.getElementById('p-category').value,
    location:         document.getElementById('p-location').value,
    description:      document.getElementById('p-desc').value,
    start_date:       document.getElementById('p-start').value,
    end_date:         document.getElementById('p-end').value,
    sqft:             document.getElementById('p-sqft') ? parseFloat(document.getElementById('p-sqft').value) || 0 : 0,
    floors:           document.getElementById('p-floors') ? parseInt(document.getElementById('p-floors').value) || 1 : 1,
    quality_standard: document.getElementById('p-quality') ? document.getElementById('p-quality').value : 'Standard'
  };
  const res = await apiPost('/api/admin/project/add', data);
  if (res.success) {
    showToast('Project created successfully!');
    closeModal('modal-add-project');
    setTimeout(() => location.reload(), 1200);
  } else {
    showToast('Failed to create project', 'error');
  }
}

// ── ADD EXPENSE FORM ─────────────────────────
async function submitExpense() {
  const data = {
    project_id:  document.getElementById('e-project').value,
    category:    document.getElementById('e-category').value,
    description: document.getElementById('e-desc').value,
    amount:      document.getElementById('e-amount').value,
    date:        document.getElementById('e-date').value,
    vendor:      document.getElementById('e-vendor').value,
  };
  const res = await apiPost('/api/admin/expense/add', data);
  if (res.success) {
    showToast('Expense recorded!');
    closeModal('modal-add-expense');
    setTimeout(() => location.reload(), 1200);
  } else {
    showToast('Failed to record expense', 'error');
  }
}

// ── AI TOOL SWITCHER ─────────────────────────
function showAiTool(name) {
  ['cost', 'timeline', 'risk'].forEach(t => {
    const panel = document.getElementById('tool-' + t);
    const btn   = document.getElementById('tbtn-' + t);
    if (!panel || !btn) return;
    panel.style.display = t === name ? 'block' : 'none';
    btn.className = t === name
      ? 'btn btn-blue btn-sm'
      : 'btn btn-ghost btn-sm';
  });
}

// ── PROJECT DETAIL TABS ──────────────────────
function switchTab(name) {
  document.querySelectorAll('.tab-pane').forEach(p => p.style.display = 'none');
  document.querySelectorAll('[data-tab-btn]').forEach(b => {
    b.style.background = '';
    b.style.color = 'var(--text2)';
  });
  const pane = document.getElementById('tab-' + name);
  if (pane) pane.style.display = 'block';
  const btn = document.querySelector(`[data-tab-btn="${name}"]`);
  if (btn) { btn.style.background = 'var(--bg3)'; btn.style.color = 'var(--text)'; }
}

// ── LOAD TASKS (project detail) ──────────────
async function loadTasks(pid) {
  const el = document.getElementById('tasks-body');
  if (!el) return;
  const res   = await fetch('/api/project/' + pid + '/tasks');
  const tasks = await res.json();
  const colours = { complete:'#22c55e', in_progress:'#3b82f6', at_risk:'#ef4444', not_started:'#4a5568' };

  if (!tasks.length) { el.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text3);padding:24px">No tasks found.</td></tr>'; return; }

  el.innerHTML = tasks.map(t => {
    let materialList = [];
    try { materialList = t.materials ? JSON.parse(t.materials) : []; } catch(e) { materialList = []; }
    const materialLabel = materialList.length ? `<div style="font-size:11px;color:var(--text3);margin-top:4px;">${materialList.map(m => m.replace(/_/g,' ')).join(', ')}</div>` : '';
    const formattedCost = t.spent_cost ? '₹' + Math.round(t.spent_cost).toLocaleString('en-IN') : '₹0';
    return `
      <tr>
        <td style="font-weight:500">${t.name}${materialLabel}</td>
        <td style="color:var(--text2)">${t.trade}</td>
        <td style="min-width:130px">
          <div style="display:flex;align-items:center;gap:8px">
            <div class="progress-track" style="flex:1">
              <div class="progress-fill" style="width:${t.progress}%;background:${colours[t.status] || '#3b82f6'}"></div>
            </div>
            <span style="font-size:11px;min-width:26px">${t.progress}%</span>
          </div>
        </td>
        <td style="font-size:11px;color:var(--text3)">${t.start_date} → ${t.end_date}</td>
        <td style="font-weight:600;color:var(--text2);font-size:13px">${formattedCost}</td>
        <td><span class="pill pill-${t.status}">${t.status.replace('_',' ')}</span></td>
      </tr>`;
  }).join('');
}

// ── LOAD EXPENSES (project detail) ───────────
async function loadExpenses(pid) {
  const el = document.getElementById('expenses-body');
  if (!el) return;
  const res  = await fetch('/api/project/' + pid + '/expenses');
  const exps = await res.json();

  if (!exps.length) { el.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text3);padding:24px">No expenses recorded.</td></tr>'; return; }

  el.innerHTML = exps.map(e => `
    <tr>
      <td style="font-weight:500">${e.category}</td>
      <td style="color:var(--text2)">${e.description}</td>
      <td style="font-weight:600">₹${Math.round(e.amount).toLocaleString('en-IN')}</td>
      <td style="color:var(--text3);font-size:12px">${e.expense_date || e.date || ''}</td>
      <td style="color:var(--text2)">${e.vendor}</td>
      <td><span class="pill pill-${e.status}">${e.status}</span></td>
    </tr>`).join('');
}

// ── LOAD RISKS (project detail) ──────────────
async function loadRisks(pid) {
  const el = document.getElementById('risks-container');
  if (!el) return;
  const res   = await fetch('/api/project/' + pid + '/risks');
  const risks = await res.json();

  if (!risks.length) { el.innerHTML = '<p style="color:var(--text3);padding:20px;text-align:center">No risks logged for this project.</p>'; return; }

  el.innerHTML = risks.map(r => `
    <div style="background:var(--bg3);border:1px solid var(--border);border-radius:10px;padding:14px;margin-bottom:10px;">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
        <span style="font-weight:600;font-size:13px">${r.title}</span>
        <span class="sev-${r.severity}">${r.severity.toUpperCase()}</span>
      </div>
      <p style="font-size:12px;color:var(--text2);margin-bottom:7px">${r.description}</p>
      <div style="display:flex;gap:18px;font-size:11px;color:var(--text3);margin-bottom:8px">
        <span>Probability: <strong style="color:var(--text)">${r.probability}%</strong></span>
        <span>Impact: <strong style="color:var(--text)">${r.impact}%</strong></span>
      </div>
      <div style="background:var(--bg2);border-radius:6px;padding:8px 10px;font-size:11px;color:var(--accent)">
        ✅ ${r.mitigation}
      </div>
    </div>`).join('');
}
