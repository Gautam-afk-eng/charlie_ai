/* CHARLIE · User Dashboard, Document Intelligence, Adaptive Interview, Speech & YOLO Proctoring UI */
(function () {
  'use strict';

  const ROLE_GROUPS = [
    {
      label: 'Software & AI',
      roles: [
        'AI / ML Engineer',
        'Software Developer / Backend Engineer',
        'Data Analyst / Data Scientist',
      ],
    },
    {
      label: 'Cybersecurity',
      roles: [
        'Cybersecurity Analyst (SOC / Blue Team)',
        'Ethical Hacker / Penetration Tester (Red Team)',
        'Network & Cloud Security Engineer',
      ],
    },
    {
      label: 'Electronics & Hardware',
      roles: [
        'Electronics & Communication Engineer (ECE)',
        'Embedded Systems Engineer',
        'VLSI / Digital Design Engineer',
        'Hardware Engineer / PCB Design',
        'IoT Engineer',
      ],
    },
  ];
  const ROLE_PRESETS = ROLE_GROUPS.flatMap(g => g.roles);

  function renderRoleOptgroups(selectedRole) {
    return ROLE_GROUPS.map(
      g =>
        `<optgroup label="${escHtml(g.label)}">${g.roles
          .map(rp => `<option value="${escHtml(rp)}" ${selectedRole === rp ? 'selected' : ''}>${escHtml(rp)}</option>`)
          .join('')}</optgroup>`
    ).join('');
  }

  function computeGradeInfo(score) {
    const s = Number(score || 0);
    if (s >= 90) return { grade: 'A+', verdict: 'Outstanding · Interview-Ready', color: '#34d399' };
    if (s >= 82) return { grade: 'A', verdict: 'Excellent · Strong Hire Signal', color: '#34d399' };
    if (s >= 75) return { grade: 'B+', verdict: 'Very Good · Above Bar', color: '#60a5fa' };
    if (s >= 65) return { grade: 'B', verdict: 'Good · Solid Foundation', color: '#60a5fa' };
    if (s >= 50) return { grade: 'C', verdict: 'Fair · Developing', color: '#f59e0b' };
    return { grade: 'D', verdict: 'Needs Practice', color: '#ef4444' };
  }

  const v3 = {
    view: 'dashboard',
    capabilities: null,
    user: null,
    interviews: [],
    resumeData: null,
    resumeMeta: null,
    jdData: null,
    jdList: [],
    jdTexts: ['', '', ''],
    jdSlotFiles: [null, null, null],
    jdSlotVisibleCount: 1,
    activeJdTab: 0,
    jdMeta: null,
    matchData: null,
    selectedReport: null,
    // Live interview state
    live: {
      active: false,
      sessionId: null,
      state: 'STANDBY', // GREETING | MAIN_QUESTION | LISTENING | TRANSCRIBING | EVALUATING | FOLLOW_UP | HINT | SCENARIO | REASSESSMENT | COMPLETED | SKIPPED
      role: 'AI / ML Engineer',
      difficulty: 'Adaptive',
      interviewFocus: 'resume_jd',
      maxQuestions: 6,
      questionsPerRound: 2,
      warmupCount: 3,
      currentRound: 0,
      roundLabel: 'Warm-Up',
      warmupStep: 0,
      warmupTotal: 3,
      maxRecoveryAttempts: 4,
      silenceThresholdMs: 2000,
      autoSubmitOnSilence: true,
      yoloConf: 0.35,
      allowPrimaryLaptop: true,
      monitoringConsent: false,
      questionIndex: 0,
      currentQuestion: null,
      lastEvaluation: null,
      charlieMessage: '',
      conversationLog: [],
      // Audio / STT
      micStream: null,
      audioCtx: null,
      audioSrc: null,
      analyser: null,
      procNode: null,
      timeBuf: null,
      micMuted: false,
      charlieMuted: false,
      pcmAllChunks: [],
      pcmPendingChunks: [],
      speechActive: false,
      lastSpeechTs: 0,
      speechStartedTs: 0,
      charlieSpokeStartTs: 0,
      bargeInFrames: 0,
      partialBusy: false,
      partialTimer: null,
      sttSource: 'faster-whisper (active)',
      whisperAvailable: true,
      whisperError: '',
      whisperLiveText: '',
      liveTranscriptText: '',
      noiseFloorRms: 0.004,
      ttsKeepAlive: null,
      srObj: null,
      srInterim: '',
      srFinal: '',
      // Vision / YOLO
      camStream: null,
      visionTimer: null,
      visionBusy: false,
      visionAvailable: false,
      personState: { personCount: 0, confirmedState: 'IDLE', trackingIds: [], boxes: [], statusMessage: 'Camera inactive' },
      objectState: { objects: [], newAlerts: [] },
      anomalyState: { anomalyLevel: 'Normal', warnings: [], events: [] },
      // Latencies & statuses
      aiThinking: false,
      charlieSpeaking: false,
      transcribing: false,
      evaluating: false,
      camActive: false,
      devMonitorOpen: false,
      latencies: { captureMs: 0, vadMs: 0, vadEngine: '—', sttMs: 0, sttDevice: '—', llmMs: 0, visionMs: 0, totalMs: 0 },
      lastBench: null,
      startedAtMs: 0,
      timerHandle: null,
      orbPhase: 0,
      orbEnv: 0,
      waveHist: Array(84).fill(0.05),
      animHandle: null,
    },
  };

  function byId(id) {
    return document.getElementById(id);
  }

  function splitCsv(val) {
    return String(val || '')
      .split(',')
      .map(s => s.trim())
      .filter(Boolean);
  }

  function splitLines(val) {
    return String(val || '')
      .split(/\r?\n/)
      .map(s => s.trim())
      .filter(Boolean);
  }

  function fileToBase64(file) {
    return new Promise((resolve, reject) => {
      const fr = new FileReader();
      fr.onload = () => resolve(String(fr.result || ''));
      fr.onerror = () => reject(new Error('Failed to read file'));
      fr.readAsDataURL(file);
    });
  }

  function computePortfolioCompletion(u, resData) {
    const checks = [
      Boolean((u?.name || '').trim()),
      Boolean((u?.email || '').trim()),
      Boolean((u?.phone || '').trim()),
      Boolean((u?.education || '').trim()),
      Boolean((u?.careerInterests || '').trim()),
      Boolean((u?.portfolioUrl || '').trim()),
      Boolean((u?.resumeUrl || '').trim() || (u?.resumeText || '').trim()),
      Boolean((resData?.projects || u?.analysis?.projects || []).length),
      Boolean((resData?.technicalSkills || u?.analysis?.technicalSkills || []).length),
    ];
    return Math.round((checks.filter(Boolean).length / checks.length) * 100);
  }

  function hydrateFromProfile() {
    const u = window.activeCandidateProfile || {};
    v3.user = u;
    const a = u.analysis || {};
    v3.resumeData = a.resumeData || (u.resumeText ? {
      candidateInfo: { name: u.name || '', email: u.email || '', phone: u.phone || '' },
      education: u.education ? [u.education] : [],
      technicalSkills: a.technicalSkills || [],
      programmingLanguages: a.programmingLanguages || [],
      frameworks: a.frameworks || [],
      softSkills: a.softSkills || [],
      projects: a.projects || [],
      internships: a.internships || [],
      experience: a.experience || [],
      certifications: a.certifications || [],
      achievements: a.achievements || [],
    } : null);
    v3.jdData = a.jdData || null;
    v3.jdList = Array.isArray(a.jdList) && a.jdList.length ? a.jdList.slice(0, 3) : (v3.jdData ? [v3.jdData] : []);
    if (Array.isArray(a.jdTexts) && a.jdTexts.length) {
      v3.jdTexts = [a.jdTexts[0] || '', a.jdTexts[1] || '', a.jdTexts[2] || ''];
    } else if (u.jdText) {
      v3.jdTexts = [u.jdText, '', ''];
    }
    v3.jdSlotVisibleCount = Math.max(1, Math.min(3, v3.jdList.length || 1));
    v3.matchData = a.matchData || null;
    updateSidebarBadges();
  }

  function updateSidebarBadges() {
    const pct = computePortfolioCompletion(v3.user, v3.resumeData);
    const pb = byId('v3PortBadge');
    if (pb) pb.textContent = pct + '%';
    const rb = byId('v3ResBadge');
    if (rb) rb.classList.toggle('hidden', !v3.resumeData);
    const jb = byId('v3JdBadge');
    if (jb) {
      jb.classList.toggle('hidden', !v3.matchData);
      if (v3.matchData) {
        const cnt = v3.jdList.length || 1;
        jb.textContent = cnt > 1 ? `${cnt} JDs · ${v3.matchData.overallRelevanceScore ?? 0}%` : `${v3.matchData.overallRelevanceScore ?? 0}%`;
      }
    }
    const completed = (v3.interviews || []).filter(i => i.status === 'Completed' || (i.overallScore || 0) > 0);
    if (byId('ns')) byId('ns').textContent = completed.length;
    const best = completed.length ? Math.max(...completed.map(i => i.overallScore || 0)) : 0;
    if (byId('best')) byId('best').textContent = 'Best score: ' + (best || '-');
  }

  async function refreshUserData() {
    if (!window.currentAuth?.id) return;
    const [cap, userRes] = await Promise.all([
      apiJson('/api/system/capabilities'),
      apiJson(`/api/users/${encodeURIComponent(window.currentAuth.id)}`),
    ]);
    if (cap) {
      v3.capabilities = cap;
      v3.live.whisperAvailable = Boolean(cap.speech?.available);
      v3.live.whisperError = cap.speech?.available ? '' : (cap.speech?.error || 'faster-whisper unavailable');
      v3.live.sttSource = cap.speech?.available
        ? `faster-whisper (${cap.speech.model} · ${cap.speech.device})`
        : 'faster-whisper fallback (Web Speech)';
      const eng = byId('eng');
      if (eng) {
        const parts = [];
        parts.push(cap.speech?.available ? `faster-whisper:${cap.speech.model}` : 'Whisper:Fallback');
        parts.push(cap.vision?.available ? `YOLO:${cap.vision.device}` : 'YOLO:Pending');
        eng.textContent = '● ' + parts.join(' · ');
        eng.style.color = cap.speech?.available ? 'var(--g)' : 'var(--w)';
      }
      const lb = byId('v3LlamaBadge');
      if (lb) {
        lb.textContent = cap.ollama?.available ? `🧠 ${cap.ollama.model} Ready` : '🧠 llama3.2 Offline';
        lb.className = 'v3-pill ' + (cap.ollama?.available ? 'on' : 'warn');
      }
    }
    if (userRes?.user) {
      window.activeCandidateProfile = userRes.user;
      v3.user = userRes.user;
      v3.interviews = userRes.interviews || [];
    } else {
      v3.interviews = (getLocalInterviewsList() || []).filter(x => x.userId === window.currentAuth.id);
    }
    hydrateFromProfile();
  }

  function setActiveNav(view) {
    v3.view = view;
    $$('#uSidebar .nav[data-uview]').forEach(btn => {
      btn.classList.toggle('on', btn.dataset.uview === view);
    });
    renderCurrentView();
    if (view === 'history' || view === 'dashboard') {
      refreshUserData().then(() => {
        if (v3.view === view) renderCurrentView();
      });
    }
  }

  function renderCurrentView() {
    const main = byId('uMain');
    if (!main) return;
    if (v3.view === 'dashboard') renderDashboard(main);
    else if (v3.view === 'portfolio') renderPortfolio(main);
    else if (v3.view === 'resume') renderResumeScanner(main);
    else if (v3.view === 'jd') renderJdAnalyzer(main);
    else if (v3.view === 'interview') renderInterviewView(main);
    else if (v3.view === 'history') renderHistoryView(main);
    else if (v3.view === 'reports') renderReportView(main);
  }

  /* ---------------- 1. MAIN DASHBOARD ---------------- */
  function renderDashboard(main) {
    const u = v3.user || {};
    const res = v3.resumeData || {};
    const match = v3.matchData || {};
    const prep = match.prepSummary || {};
    const skills = [...new Set([
      ...(res.technicalSkills || []),
      ...(res.programmingLanguages || []),
      ...(res.frameworks || []),
      ...(u.analysis?.technicalSkills || []),
    ])];
    const portPct = computePortfolioCompletion(u, res);
    const ivs = v3.interviews || [];
    const latest = ivs[0] || null;
    const completed = ivs.filter(x => x.status === 'Completed');
    const avgScore = completed.length
      ? Math.round(completed.reduce((a, b) => a + (b.overallScore || 0), 0) / completed.length)
      : 0;
    const recSkills = match.missingSkills?.length ? match.missingSkills : (match.skillGaps || []);
    const prepTips = match.recommendedTopics?.length
      ? match.recommendedTopics
      : [
          'Upload your Resume (PDF/DOCX/Image) to extract skills & project highlights.',
          'Scan a Target Job Description to generate a personalized skill-gap plan.',
          'Practice explaining project trade-offs and production failure recovery.',
        ];
    const cap = v3.capabilities || {};

    // Interactive SVG sparkline for interview progress
    const chartPts = ivs.slice(0, 8).reverse();
    const chartHtml = chartPts.length
      ? (() => {
          const W = 420, H = 120, pad = 22;
          const step = chartPts.length > 1 ? (W - pad * 2) / (chartPts.length - 1) : 0;
          const coords = chartPts.map((it, idx) => {
            const x = chartPts.length > 1 ? pad + idx * step : W / 2;
            const y = H - pad - ((it.overallScore || 0) / 100) * (H - pad * 2);
            return { x, y, sc: it.overallScore || 0, role: it.role };
          });
          const poly = coords.map(c => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
          return `
            <svg viewBox="0 0 ${W} ${H}" style="width:100%;height:130px;display:block;background:#071026;border:1px solid var(--b);border-radius:12px">
              <line x1="16" y1="${H - pad}" x2="${W - 16}" y2="${H - pad}" stroke="#1d3566" stroke-width="1"/>
              <line x1="16" y1="${pad}" x2="${W - 16}" y2="${pad}" stroke="#1d356655" stroke-dasharray="4 4"/>
              ${coords.length > 1 ? `<polyline fill="none" stroke="#3b82f6" stroke-width="2.5" points="${poly}"/>` : ''}
              ${coords.map(c => `
                <circle cx="${c.x}" cy="${c.y}" r="4.5" fill="#38bdf8" stroke="#fff" stroke-width="1.2">
                  <title>${escHtml(c.role)}: ${c.sc}/100</title>
                </circle>
                <text x="${c.x}" y="${c.y - 9}" text-anchor="middle" fill="#93c5fd" font-size="10" font-family="Share Tech Mono">${c.sc}</text>
              `).join('')}
            </svg>`;
        })()
      : '<div style="padding:26px;text-align:center;color:var(--m);background:#071026;border:1px solid var(--b);border-radius:12px">No interviews completed yet. Start your first adaptive session to track progress.</div>';

    main.innerHTML = `
      <section class="panel v3-card" style="display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap">
        <div>
          <div class="v3-sec-title" style="margin-bottom:4px">WELCOME BACK TO CHARLIE</div>
          <h2 style="margin:0;font-size:26px">Hello, ${escHtml(u.name || window.currentAuth?.name || 'Candidate')}</h2>
          <div style="color:var(--m);font-size:13px;margin-top:3px">
            ${escHtml(u.email || '')}${u.education ? ' · ' + escHtml(u.education) : ''}${u.careerInterests ? ' · Target: ' + escHtml(u.careerInterests) : ''}
          </div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap">
          <button class="btn" id="dashGoResume">📄 Scan Resume</button>
          <button class="btn" id="dashGoJd">🎯 Analyze JD</button>
          <button class="btn pri" id="dashGoInt">▶ Start Adaptive Interview</button>
        </div>
      </section>

      <div class="v3-kpis">
        <div class="v3-kpi"><small>ACQUIRED SKILLS</small><b>${skills.length}</b><em>${v3.resumeData ? 'Extracted from Resume' : 'Upload resume to extract'}</em></div>
        <div class="v3-kpi"><small>RESUME STATUS</small><b style="font-size:22px;color:${v3.resumeData ? 'var(--g)' : 'var(--w)'}">${v3.resumeData ? 'Parsed' : 'Pending'}</b><em>${u.resumeText ? u.resumeText.length + ' chars indexed' : 'PDF / DOCX / Image OCR'}</em></div>
        <div class="v3-kpi"><small>PORTFOLIO COMPLETION</small><b style="color:var(--a2)">${portPct}%</b><em>${portPct >= 80 ? 'Ready for tailored interviews' : 'Add projects & links'}</em></div>
        <div class="v3-kpi"><small>LATEST INTERVIEW</small><b style="color:${latest ? rate(latest.overallScore || 0)[1] : 'var(--m)'}">${latest ? (latest.overallScore || 0) + '/100' : '—'}</b><em>${latest ? escHtml(latest.role) + ' · ' + escHtml(latest.status) : 'No sessions recorded'}</em></div>
      </div>

      <div class="v3-grid-2">
        <section class="panel v3-card">
          <div class="v3-sec-title">INTERVIEW PROGRESS (${completed.length} COMPLETED · AVG ${avgScore}/100)</div>
          ${chartHtml}
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:12px;flex-wrap:wrap;gap:8px">
            <span style="font-size:12px;color:var(--m)">${latest ? `Latest: <b>${escHtml(latest.role)}</b> (${fmtDateTime(latest.startedAt)})` : 'Complete an interview to unlock replay reports.'}</span>
            ${latest ? `<button class="btn" id="dashOpenLatest" style="padding:6px 12px;font-size:12px">Open Latest Report ➜</button>` : ''}
          </div>
        </section>

        <section class="panel v3-card">
          <div class="v3-sec-title">ACQUIRED &amp; RECOMMENDED SKILLS</div>
          <div style="margin-bottom:10px">
            <small style="color:var(--m);display:block;margin-bottom:4px">YOUR EXTRACTED SKILLS</small>
            ${skills.length ? skills.slice(0, 14).map(s => `<span class="chip-s ok">${escHtml(s)}</span>`).join('') : '<small style="color:var(--m)">No skills extracted yet.</small>'}
          </div>
          <div style="margin-bottom:10px">
            <small style="color:var(--w);display:block;margin-bottom:4px">RECOMMENDED / JD GAP SKILLS</small>
            ${recSkills.length ? recSkills.slice(0, 8).map(s => `<span class="chip-s miss">${escHtml(s)}</span>`).join('') : '<small style="color:var(--m)">Analyze a Job Description to identify targeted gaps.</small>'}
          </div>
          <div>
            <small style="color:var(--a2);display:block;margin-bottom:4px">PERSONALIZED PREPARATION SUGGESTIONS</small>
            <ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.45;color:var(--t)">
              ${prepTips.slice(0, 4).map(t => `<li>${escHtml(t)}</li>`).join('')}
            </ul>
            ${prep.selectedRole ? `<div style="margin-top:8px;font:11px var(--mono);color:var(--a2)">Target Prep: ${escHtml(prep.selectedRole)} · Difficulty: ${escHtml(prep.difficulty || 'Adaptive')}</div>` : ''}
          </div>
        </section>
      </div>

      <section class="panel v3-card">
        <div class="v3-sec-title">LOCAL AI, SPEECH &amp; VISION BACKEND TELEMETRY</div>
        <div class="v3-status-bar">
          <span class="v3-pill ${cap.ollama?.available ? 'on' : 'warn'}">🧠 Ollama: ${cap.ollama?.available ? escHtml(cap.ollama.model) : 'Offline'}</span>
          <span class="v3-pill ${cap.speech?.available ? 'on' : 'warn'}">🎙 faster-whisper: ${cap.speech?.available ? escHtml(`${cap.speech.model} (${cap.speech.device}/${cap.speech.computeType})`) : 'Not installed'}</span>
          <span class="v3-pill ${cap.vision?.available ? 'on' : 'warn'}">👁 YOLO Proctoring: ${cap.vision?.available ? escHtml(`${cap.vision.weights} (${cap.vision.device})`) : 'Not installed'}</span>
          <span class="v3-pill ${cap.packages?.silero_vad || cap.packages?.webrtcvad ? 'on' : 'warn'}">🔊 VAD: ${cap.packages?.silero_vad ? 'Silero VAD' : cap.packages?.webrtcvad ? 'WebRTC VAD' : 'RMS Energy'}</span>
          <span class="v3-pill ${cap.packages?.rapidocr || cap.packages?.rapidocr_onnxruntime || cap.packages?.easyocr || cap.packages?.pytesseract ? 'on' : 'warn'}">📄 OCR: ${cap.packages?.rapidocr || cap.packages?.rapidocr_onnxruntime ? 'RapidOCR' : cap.packages?.easyocr ? 'EasyOCR' : cap.packages?.pytesseract ? 'PyTesseract' : 'Unavailable'}</span>
        </div>
      </section>
    `;

    byId('dashGoResume').onclick = () => setActiveNav('resume');
    byId('dashGoJd').onclick = () => setActiveNav('jd');
    byId('dashGoInt').onclick = () => setActiveNav('interview');
    if (byId('dashOpenLatest') && latest) {
      byId('dashOpenLatest').onclick = () => openReportById(latest.id);
    }
  }

  /* ---------------- 2. MY PORTFOLIO ---------------- */
  function renderPortfolio(main) {
    const u = v3.user || {};
    const res = v3.resumeData || {};
    const a = u.analysis || {};
    const pct = computePortfolioCompletion(u, res);
    const projects = res.projects || a.projects || [];
    const strengths = v3.matchData?.portfolioStrengths || a.portfolioStrengths || [];
    const suggestions = v3.matchData?.portfolioSuggestions || a.portfolioSuggestions || [];

    main.innerHTML = `
      <section class="panel v3-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap">
          <div>
            <div class="v3-sec-title" style="margin-bottom:2px">MY PORTFOLIO &amp; CANDIDATE PROFILE</div>
            <small style="color:var(--m)">Your profile, links, projects, and credentials synchronize directly with your candidate record.</small>
          </div>
          <span class="v3-pill ${pct >= 75 ? 'on' : 'warn'}">Completion: ${pct}%</span>
        </div>
        <div class="bar" style="margin:12px 0 16px"><i style="width:${pct}%"></i></div>

        <div class="v3-grid-2">
          <div style="display:grid;gap:10px">
            <div><label class="v3-sec-title" style="font-size:11px">PHONE / CONTACT</label><input id="pPhone" class="inp" value="${escHtml(u.phone || '')}" placeholder="+91 / Phone number"></div>
            <div><label class="v3-sec-title" style="font-size:11px">EDUCATION</label><input id="pEdu" class="inp" value="${escHtml(u.education || (res.education || [])[0] || '')}" placeholder="e.g. B.Tech CSE, 2026"></div>
            <div><label class="v3-sec-title" style="font-size:11px">CAREER INTERESTS / TARGET ROLES</label><input id="pInt" class="inp" value="${escHtml(u.careerInterests || '')}" placeholder="e.g. AI/ML Engineer, Computer Vision, NLP"></div>
          </div>
          <div style="display:grid;gap:10px">
            <div><label class="v3-sec-title" style="font-size:11px">PORTFOLIO / GITHUB URL</label><input id="pPortUrl" class="inp" value="${escHtml(u.portfolioUrl || '')}" placeholder="https://github.com/username"></div>
            <div><label class="v3-sec-title" style="font-size:11px">EXTERNAL RESUME LINK</label><input id="pResUrl" class="inp" value="${escHtml(u.resumeUrl || '')}" placeholder="https://drive.google.com/..."></div>
            <div><label class="v3-sec-title" style="font-size:11px">PROFILE AVATAR URL</label><input id="pAvatar" class="inp" value="${escHtml(u.avatarUrl || '')}" placeholder="https://..."></div>
          </div>
        </div>

        <div class="v3-grid-2" style="margin-top:14px">
          <div>
            <label class="v3-sec-title" style="font-size:11px">CERTIFICATIONS (ONE PER LINE)</label>
            <textarea id="pCerts" class="inp" style="height:82px">${escHtml((res.certifications || []).join('\n'))}</textarea>
          </div>
          <div>
            <label class="v3-sec-title" style="font-size:11px">ACHIEVEMENTS (ONE PER LINE)</label>
            <textarea id="pAch" class="inp" style="height:82px">${escHtml((res.achievements || []).join('\n'))}</textarea>
          </div>
        </div>

        <div style="margin-top:14px">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px">
            <span class="v3-sec-title" style="margin:0">PORTFOLIO PROJECTS (${projects.length})</span>
            <button class="btn" id="pAddProjBtn" style="padding:5px 12px;font-size:12px">+ Add Project</button>
          </div>
          <div id="pProjList" style="display:grid;gap:8px">
            ${projects.map((p, i) => `
              <div class="gap-card" data-pidx="${i}" style="display:grid;grid-template-columns:1fr 2fr auto;gap:8px;align-items:center">
                <input class="inp p-title" value="${escHtml(p.title || '')}" placeholder="Project Title">
                <input class="inp p-desc" value="${escHtml(p.description || '')}" placeholder="Architecture, tech stack & measurable outcome">
                <button class="btn danger p-del" style="padding:6px 10px;font-size:12px">✕</button>
              </div>
            `).join('') || '<small style="color:var(--m)">No projects yet. Add one or upload your resume.</small>'}
          </div>
        </div>

        <div style="display:flex;justify-content:flex-end;margin-top:14px">
          <button class="btn pri" id="pSaveBtn">✓ Save Portfolio to Profile</button>
        </div>
      </section>

      <div class="v3-grid-2">
        <section class="panel v3-card">
          <div class="v3-sec-title" style="color:var(--g)">PORTFOLIO STRENGTHS</div>
          <ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.5">
            ${strengths.length ? strengths.map(s => `<li>${escHtml(s)}</li>`).join('') : '<li style="color:var(--m)">Upload Resume &amp; JD to analyze portfolio strengths.</li>'}
          </ul>
        </section>
        <section class="panel v3-card">
          <div class="v3-sec-title" style="color:var(--w)">IMPROVEMENT SUGGESTIONS</div>
          <ul style="margin:0;padding-left:18px;font-size:13px;line-height:1.5">
            ${suggestions.length ? suggestions.map(s => `<li>${escHtml(s)}</li>`).join('') : '<li style="color:var(--m)">Add quantifiable latency, accuracy, or throughput outcomes to your projects.</li>'}
          </ul>
        </section>
      </div>
    `;

    const bindDel = () => {
      $$('#pProjList .p-del').forEach(btn => {
        btn.onclick = () => btn.closest('.gap-card')?.remove();
      });
    };
    bindDel();

    byId('pAddProjBtn').onclick = () => {
      const wrap = byId('pProjList');
      if (wrap.querySelector('small')) wrap.innerHTML = '';
      const row = document.createElement('div');
      row.className = 'gap-card';
      row.style.cssText = 'display:grid;grid-template-columns:1fr 2fr auto;gap:8px;align-items:center';
      row.innerHTML = `
        <input class="inp p-title" placeholder="Project Title">
        <input class="inp p-desc" placeholder="Architecture, tech stack & measurable outcome">
        <button class="btn danger p-del" style="padding:6px 10px;font-size:12px">✕</button>
      `;
      wrap.appendChild(row);
      bindDel();
    };

    byId('pSaveBtn').onclick = async () => {
      const projOut = [...$$('#pProjList .gap-card')]
        .map(row => ({
          title: row.querySelector('.p-title')?.value.trim() || '',
          description: row.querySelector('.p-desc')?.value.trim() || '',
        }))
        .filter(p => p.title || p.description);

      const certs = splitLines(byId('pCerts').value);
      const achs = splitLines(byId('pAch').value);
      const nextRes = { ...(v3.resumeData || {}), projects: projOut, certifications: certs, achievements: achs };
      v3.resumeData = nextRes;

      const mergedAnalysis = {
        ...(u.analysis || {}),
        resumeData: nextRes,
        projects: projOut,
        certifications: certs,
        achievements: achs,
      };
      const payload = {
        id: window.currentAuth.id,
        name: window.currentAuth.name,
        email: window.currentAuth.email,
        phone: byId('pPhone').value.trim(),
        education: byId('pEdu').value.trim(),
        careerInterests: byId('pInt').value.trim(),
        portfolioUrl: byId('pPortUrl').value.trim(),
        resumeUrl: byId('pResUrl').value.trim(),
        avatarUrl: byId('pAvatar').value.trim(),
        portfolioStatus: u.portfolioStatus && u.portfolioStatus !== 'Not Provided' ? u.portfolioStatus : 'Link Provided',
        analysis: mergedAnalysis,
      };
      const saved = await syncUserToDb(payload);
      window.activeCandidateProfile = saved;
      v3.user = saved;
      updateSidebarBadges();
      toast('✓ Portfolio saved to candidate profile');
      renderPortfolio(main);
    };
  }

  /* ---------------- 3. RESUME & SKILLS SCANNER ---------------- */
  function renderScanProgress(containerId, steps, activeIdx) {
    const el = byId(containerId);
    if (!el) return;
    el.innerHTML = `
      <div class="v3-scan-box">
        <div class="v3-scan-beam"></div>
        <div class="v3-sec-title" style="margin-bottom:6px">DOCUMENT INTELLIGENCE PIPELINE RUNNING…</div>
        ${steps
          .map((label, idx) => {
            const cls = idx < activeIdx ? 'done' : idx === activeIdx ? 'active' : '';
            const icon = idx < activeIdx ? '✓' : idx === activeIdx ? '◈' : '•';
            return `<div class="v3-scan-step ${cls}"><span>${icon}</span><span>${escHtml(label)}</span></div>`;
          })
          .join('')}
      </div>
    `;
  }

  function renderResumeScanner(main) {
    const r = v3.resumeData || {};
    const ci = r.candidateInfo || {};
    const projs = r.projects || [];
    main.innerHTML = `
      <section class="panel v3-card">
        <div class="v3-sec-title">INTELLIGENT RESUME SCANNER (PDF · DOCX · SCANNED IMAGE OCR)</div>
        <p style="color:var(--m);font-size:13px;margin:0 0 12px">Upload a PDF, DOCX, or scanned resume image (.png/.jpg), or paste resume text. Charlie extracts structured skills, projects, internships, certifications, and achievements.</p>
        <div class="v3-grid-2">
          <div>
            <label class="btn" style="display:inline-flex;align-items:center;gap:8px;margin-bottom:10px">
              📄 Choose Resume File (PDF / DOCX / PNG / JPG)
              <input type="file" id="v3ResFile" accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp" hidden>
            </label>
            <div id="v3ResFileName" style="font:12px var(--mono);color:var(--a2);margin-bottom:8px">${v3.resumeMeta ? `Last parsed via ${escHtml(v3.resumeMeta.extractionMethod)}` : 'No file selected yet'}</div>
            <textarea id="v3ResRaw" class="inp" style="height:145px" placeholder="Or paste resume text here…">${escHtml(v3.user?.resumeText || '')}</textarea>
            <div style="display:flex;gap:8px;margin-top:10px">
              <button class="btn pri" id="v3ScanResBtn">🔍 Scan &amp; Extract Resume</button>
            </div>
          </div>
          <div id="v3ResScanStatus">
            <div class="gap-card" style="height:100%;display:grid;place-items:center;text-align:center;color:var(--m)">
              <div>
                <div style="font-size:28px;margin-bottom:6px">📑</div>
                <div>Document scanning stages appear here in real time while the backend extracts text, runs OCR if needed, and identifies skills.</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      ${v3.resumeData ? `
      <section class="panel v3-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">
          <div class="v3-sec-title" style="margin:0">EXTRACTED RESUME INTELLIGENCE (EDITABLE)</div>
          <button class="btn ok" id="v3SaveEditedRes">✓ Save Edited Resume Fields</button>
        </div>
        <div class="v3-grid-3" style="margin-bottom:10px">
          <div><label class="v3-sec-title" style="font-size:11px">CANDIDATE NAME</label><input id="erName" class="inp" value="${escHtml(ci.name || v3.user?.name || '')}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">EMAIL</label><input id="erEmail" class="inp" value="${escHtml(ci.email || v3.user?.email || '')}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">PHONE</label><input id="erPhone" class="inp" value="${escHtml(ci.phone || v3.user?.phone || '')}"></div>
        </div>
        <div class="v3-grid-2" style="gap:10px">
          <div><label class="v3-sec-title" style="font-size:11px">TECHNICAL SKILLS (COMMA SEPARATED)</label><input id="erTech" class="inp" value="${escHtml((r.technicalSkills || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">PROGRAMMING LANGUAGES</label><input id="erLangs" class="inp" value="${escHtml((r.programmingLanguages || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">FRAMEWORKS &amp; TOOLS</label><input id="erFws" class="inp" value="${escHtml((r.frameworks || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">SOFT SKILLS</label><input id="erSoft" class="inp" value="${escHtml((r.softSkills || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">EDUCATION (ONE PER LINE)</label><textarea id="erEdu" class="inp" style="height:76px">${escHtml((r.education || []).join('\n'))}</textarea></div>
          <div><label class="v3-sec-title" style="font-size:11px">INTERNSHIPS (ONE PER LINE)</label><textarea id="erIntern" class="inp" style="height:76px">${escHtml((r.internships || []).join('\n'))}</textarea></div>
          <div><label class="v3-sec-title" style="font-size:11px">EXPERIENCE (ONE PER LINE)</label><textarea id="erExp" class="inp" style="height:76px">${escHtml((r.experience || []).join('\n'))}</textarea></div>
          <div><label class="v3-sec-title" style="font-size:11px">CERTIFICATIONS (ONE PER LINE)</label><textarea id="erCerts" class="inp" style="height:76px">${escHtml((r.certifications || []).join('\n'))}</textarea></div>
        </div>
        <div style="margin-top:10px">
          <label class="v3-sec-title" style="font-size:11px">ACHIEVEMENTS (ONE PER LINE)</label>
          <textarea id="erAch" class="inp" style="height:68px">${escHtml((r.achievements || []).join('\n'))}</textarea>
        </div>
        <div style="margin-top:10px">
          <label class="v3-sec-title" style="font-size:11px">PROJECTS (TITLE :: DESCRIPTION, ONE PER LINE)</label>
          <textarea id="erProjs" class="inp" style="height:95px">${escHtml(projs.map(p => `${p.title || 'Project'} :: ${p.description || ''}`).join('\n'))}</textarea>
        </div>
      </section>

      <section class="panel v3-card" style="border-color:#2563eb">
        <div class="v3-sec-title">START RESUME &amp; JD TAILORED INTERVIEW</div>
        <p style="color:var(--m);font-size:13px;margin:0 0 12px">Launch an interview grounded in your parsed resume skills/projects${v3.jdData ? ` and target JD (<b>${escHtml(v3.jdData.jobTitle || 'Target Role')}</b>)` : ' (optionally scan a JD first for JD-aligned questions)'}.</p>
        <div class="v3-grid-3" style="align-items:end">
          <div>
            <label class="v3-sec-title" style="font-size:11px">ROLE PRESET</label>
            <select id="resRoleSel">
              ${renderRoleOptgroups(v3.live.role)}
              ${v3.jdData?.jobTitle && !ROLE_PRESETS.includes(v3.jdData.jobTitle) ? `<option value="${escHtml(v3.jdData.jobTitle)}">From JD: ${escHtml(v3.jdData.jobTitle)}</option>` : ''}
            </select>
          </div>
          <div>
            <label class="v3-sec-title" style="font-size:11px">INTERVIEW BASIS</label>
            <select id="resFocusSel">
              <option value="resume_jd" ${v3.jdData ? 'selected' : ''}>Resume + JD Tailored${v3.jdData ? ' ✓' : ' (add JD in JD Analyzer)'}</option>
              <option value="resume" ${!v3.jdData ? 'selected' : ''}>Resume Skills &amp; Projects Only</option>
            </select>
          </div>
          <div style="display:flex;gap:8px">
            <button type="button" class="btn" id="resGoJdBtn">${v3.jdData ? '✓ JD Loaded' : '🎯 Add JD'}</button>
            <button type="button" class="btn pri" id="resStartIntBtn" style="flex:1">▶ Start Resume Interview</button>
          </div>
        </div>
      </section>` : ''}
    `;

    let pendingFile = null;
    byId('v3ResFile').onchange = e => {
      pendingFile = e.target.files?.[0] || null;
      if (pendingFile) byId('v3ResFileName').textContent = `Selected: ${pendingFile.name} (${Math.round(pendingFile.size / 1024)} KB)`;
    };

    byId('v3ScanResBtn').onclick = async () => {
      const steps = [
        'Reading uploaded document / text payload',
        'Running PDF / DOCX extraction or OCR on scanned pages',
        'Identifying skills, languages, frameworks & projects via Ollama',
        'Saving extracted intelligence to your profile',
      ];
      const rawTxt = byId('v3ResRaw').value.trim();
      if (!pendingFile && !rawTxt) {
        toast('Select a resume file or paste resume text first');
        return;
      }

      const btn = byId('v3ScanResBtn');
      btn.disabled = true;
      renderScanProgress('v3ResScanStatus', steps, 0);

      let payload = { userId: window.currentAuth?.id, rawText: rawTxt };
      if (pendingFile) {
        const b64 = await fileToBase64(pendingFile);
        payload = { userId: window.currentAuth?.id, fileName: pendingFile.name, fileBase64: b64 };
      }

      renderScanProgress('v3ResScanStatus', steps, 1);
      const res = await apiJson('/api/documents/parse-resume', {
        method: 'POST',
        body: JSON.stringify(payload),
      });

      if (!res?.ok) {
        btn.disabled = false;
        byId('v3ResScanStatus').innerHTML = `<div class="gap-card" style="border-color:var(--r);color:#fca5a5">✗ ${escHtml(res?.error || 'Could not parse resume. Ensure backend is running and OCR/PDF dependencies are installed.')}</div>`;
        return;
      }

      renderScanProgress('v3ResScanStatus', steps, 2);
      v3.resumeData = res.parsed;
      v3.resumeMeta = res;
      if (v3.user) {
        v3.user.resumeText = res.rawText;
        v3.user.analysis = { ...(v3.user.analysis || {}), resumeData: res.parsed };
      }

      // If JD(s) already exist, refresh multi-JD match automatically
      const activeJds = v3.jdList.length ? v3.jdList : (v3.jdData ? [v3.jdData] : []);
      if (activeJds.length) {
        await apiJson('/api/documents/match', {
          method: 'POST',
          body: JSON.stringify({
            userId: window.currentAuth?.id,
            resumeData: v3.resumeData,
            jdData: activeJds[0],
            jdList: activeJds,
            resumeText: res.rawText,
          }),
        }).then(mRes => {
          if (mRes?.ok) v3.matchData = mRes.match;
        });
      }

      renderScanProgress('v3ResScanStatus', steps, 4);
      await refreshUserData();
      toast(`✓ Resume scanned (${res.extractionMethod})`);
      renderResumeScanner(main);
    };

    if (byId('v3SaveEditedRes')) {
      byId('v3SaveEditedRes').onclick = async () => {
        const edited = {
          candidateInfo: {
            name: byId('erName').value.trim(),
            email: byId('erEmail').value.trim(),
            phone: byId('erPhone').value.trim(),
          },
          technicalSkills: splitCsv(byId('erTech').value),
          programmingLanguages: splitCsv(byId('erLangs').value),
          frameworks: splitCsv(byId('erFws').value),
          softSkills: splitCsv(byId('erSoft').value),
          education: splitLines(byId('erEdu').value),
          internships: splitLines(byId('erIntern').value),
          experience: splitLines(byId('erExp').value),
          certifications: splitLines(byId('erCerts').value),
          achievements: splitLines(byId('erAch').value),
          projects: splitLines(byId('erProjs').value).map(line => {
            const parts = line.split('::');
            return { title: (parts[0] || '').trim(), description: (parts.slice(1).join('::') || '').trim() };
          }),
        };
        v3.resumeData = edited;
        const merged = {
          ...(v3.user?.analysis || {}),
          resumeData: edited,
          technicalSkills: edited.technicalSkills,
          programmingLanguages: edited.programmingLanguages,
          frameworks: edited.frameworks,
          softSkills: edited.softSkills,
          projects: edited.projects,
        };
        await syncUserToDb({
          id: window.currentAuth.id,
          name: window.currentAuth.name,
          email: window.currentAuth.email,
          phone: edited.candidateInfo.phone || v3.user?.phone || '',
          education: edited.education[0] || v3.user?.education || '',
          analysis: merged,
        });
        const activeJds = v3.jdList.length ? v3.jdList : (v3.jdData ? [v3.jdData] : []);
        if (activeJds.length) {
          const mRes = await apiJson('/api/documents/match', {
            method: 'POST',
            body: JSON.stringify({ userId: window.currentAuth.id, resumeData: edited, jdData: activeJds[0], jdList: activeJds }),
          });
          if (mRes?.ok) v3.matchData = mRes.match;
        }
        await refreshUserData();
        toast('✓ Resume intelligence updated');
        renderResumeScanner(main);
      };
    }

    if (byId('resGoJdBtn')) {
      byId('resGoJdBtn').onclick = () => setActiveNav('jd');
    }
    if (byId('resStartIntBtn')) {
      byId('resStartIntBtn').onclick = () => {
        v3.live.role = byId('resRoleSel').value || 'AI / ML Engineer';
        v3.live.interviewFocus = byId('resFocusSel').value || 'resume_jd';
        if (v3.live.interviewFocus === 'resume_jd' && !v3.jdData) {
          toast('No JD scanned yet — using Resume Skills & Projects (or scan a JD in JD Analyzer)');
          v3.live.interviewFocus = 'resume';
        }
        setActiveNav('interview');
      };
    }
  }

  /* ---------------- 4. JOB DESCRIPTION ANALYZER (1 TO 3 JDs) & RESUME-TO-JD MATCH ---------------- */
  function renderJdAnalyzer(main) {
    const jdList = v3.jdList || [];
    const activeTab = Math.min(v3.activeJdTab || 0, Math.max(0, jdList.length - 1));
    v3.activeJdTab = activeTab;
    const jd = jdList[activeTab] || v3.jdData || {};
    const m = v3.matchData || null;
    const prep = m?.prepSummary || {};
    const visibleSlots = Math.max(1, Math.min(3, v3.jdSlotVisibleCount || 1));

    main.innerHTML = `
      <section class="panel v3-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:8px">
          <div>
            <div class="v3-sec-title" style="margin-bottom:2px">MULTI-JD ANALYZER (1 RESUME + UP TO 3 JOB DESCRIPTIONS)</div>
            <small style="color:var(--m)">Upload or paste 1, 2, or 3 target Job Descriptions (PDF · DOCX · JPG · PNG · Text). CHARLIE compares your resume across all of them and conducts a unified interview.</small>
          </div>
          ${visibleSlots < 3 ? `<button type="button" class="btn" id="v3AddJdSlotBtn">+ Add JD #${visibleSlots + 1} (Up to 3)</button>` : ''}
        </div>

        <div class="v3-grid-${visibleSlots === 1 ? '2' : visibleSlots}" style="gap:12px">
          ${Array.from({ length: visibleSlots }, (_, idx) => `
            <div class="gap-card" style="border-color:${idx === 0 ? '#2563eb' : 'var(--b)'}">
              <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px">
                <small style="font:11px var(--mono);color:var(--a2)">JD #${idx + 1} ${idx === 0 ? '(PRIMARY)' : '(OPTIONAL)'}</small>
                ${idx > 0 ? `<button type="button" class="btn danger v3RemJdSlot" data-slot="${idx}" style="padding:2px 8px;font-size:11px">✕ Remove</button>` : ''}
              </div>
              <label class="btn" style="display:inline-flex;align-items:center;gap:6px;margin-bottom:6px;padding:5px 10px;font-size:12px">
                📋 Upload JD #${idx + 1}
                <input type="file" class="v3JdFileInp" data-slot="${idx}" accept=".pdf,.docx,.txt,.md,.png,.jpg,.jpeg,.webp" hidden>
              </label>
              <div class="v3JdFileLbl" data-slot="${idx}" style="font:11px var(--mono);color:var(--m);margin-bottom:6px">${jdList[idx]?.jobTitle ? `Loaded: ${escHtml(jdList[idx].jobTitle)}` : 'PDF, DOCX, Image, or paste text'}</div>
              <textarea class="inp v3JdRawInp" data-slot="${idx}" style="height:125px" placeholder="Paste Job Description #${idx + 1} here…">${escHtml(v3.jdTexts[idx] || '')}</textarea>
            </div>
          `).join('')}

          ${visibleSlots === 1 ? `
          <div id="v3JdScanStatus">
            <div class="gap-card" style="height:100%;display:grid;place-items:center;text-align:center;color:var(--m)">
              <div>
                <div style="font-size:28px;margin-bottom:6px">🔎</div>
                <div>Upload or paste 1–3 Job Descriptions, then click <b>Scan All JDs &amp; Match Resume</b>.</div>
              </div>
            </div>
          </div>` : ''}
        </div>

        ${visibleSlots > 1 ? `<div id="v3JdScanStatus" style="margin-top:12px"></div>` : ''}

        <div style="display:flex;gap:10px;margin-top:12px;flex-wrap:wrap;align-items:center">
          <button class="btn pri" id="v3ScanJdBtn">🎯 Scan ${visibleSlots > 1 ? `All ${visibleSlots} JDs` : 'JD'} &amp; Match Resume</button>
          <span style="font:12px var(--mono);color:var(--a2)">${jdList.length} JD(s) currently analyzed &amp; active for interview</span>
        </div>
      </section>

      ${jdList.length ? `
      <section class="panel v3-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">
          <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
            <div class="v3-sec-title" style="margin:0 8px 0 0">EXTRACTED JD REQUIREMENTS (EDITABLE)</div>
            ${jdList.map((item, i) => `
              <button type="button" class="btn ${i === activeTab ? 'pri' : ''} v3JdEditTab" data-tab="${i}" style="padding:4px 10px;font-size:12px">JD #${i + 1}: ${escHtml((item.jobTitle || 'Role').slice(0, 20))}</button>
            `).join('')}
          </div>
          <button class="btn ok" id="v3RematchBtn">↻ Save Edits &amp; Recalculate Multi-JD Match</button>
        </div>
        <div class="v3-grid-2" style="gap:10px">
          <div><label class="v3-sec-title" style="font-size:11px">JOB TITLE</label><input id="ejTitle" class="inp" value="${escHtml(jd.jobTitle || '')}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">REQUIRED SKILLS (COMMA SEPARATED)</label><input id="ejReq" class="inp" value="${escHtml((jd.requiredSkills || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">PREFERRED SKILLS</label><input id="ejPref" class="inp" value="${escHtml((jd.preferredSkills || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">TECHNICAL COMPETENCIES</label><input id="ejComp" class="inp" value="${escHtml((jd.technicalCompetencies || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">PROGRAMMING LANGUAGES</label><input id="ejLangs" class="inp" value="${escHtml((jd.programmingLanguages || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">FRAMEWORKS</label><input id="ejFws" class="inp" value="${escHtml((jd.frameworks || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">TOOLS &amp; PLATFORMS</label><input id="ejTools" class="inp" value="${escHtml((jd.tools || []).join(', '))}"></div>
          <div><label class="v3-sec-title" style="font-size:11px">RESPONSIBILITIES (ONE PER LINE)</label><textarea id="ejResp" class="inp" style="height:82px">${escHtml((jd.responsibilities || []).join('\n'))}</textarea></div>
          <div><label class="v3-sec-title" style="font-size:11px">EXPERIENCE REQUIREMENTS (ONE PER LINE)</label><textarea id="ejExp" class="inp" style="height:82px">${escHtml((jd.experienceRequirements || []).join('\n'))}</textarea></div>
        </div>
        <div style="margin-top:10px">
          <label class="v3-sec-title" style="font-size:11px">SOFT SKILLS (COMMA SEPARATED)</label>
          <input id="ejSoft" class="inp" value="${escHtml((jd.softSkills || []).join(', '))}">
        </div>
      </section>` : ''}

      ${m ? `
      <div class="v3-grid-2">
        <section class="panel v3-card">
          <div style="display:flex;align-items:center;gap:14px;margin-bottom:10px">
            <div class="ring" style="--rc:${rate(m.overallRelevanceScore || 0)[1]}">
              <svg width="108" height="108" viewBox="0 0 108 108"><circle class="bgc" cx="54" cy="54" r="44"/><circle class="fg" cx="54" cy="54" r="44" style="stroke-dashoffset:${276.5 * (1 - (m.overallRelevanceScore || 0) / 100)}"/></svg>
              <b>${m.overallRelevanceScore || 0}%</b>
            </div>
            <div>
              <div class="v3-sec-title" style="margin-bottom:4px">RESUME-TO-${m.jdCount > 1 ? `${m.jdCount} JDs` : 'JD'} SKILL RELEVANCE</div>
              <div style="font-size:13px;color:var(--t);line-height:1.45">${escHtml(m.scoreExplanation || '')}</div>
              <div style="font-size:11px;color:var(--w);margin-top:4px">⚠ Keyword overlap only measures document alignment — Charlie verifies real proficiency through live adaptive questions.</div>
            </div>
          </div>

          ${(m.perJdMatches && m.perJdMatches.length > 1) ? `
          <div class="v3-grid-${m.perJdMatches.length}" style="gap:8px;margin-bottom:10px">
            ${m.perJdMatches.map(pj => `
              <div class="gap-card" style="border-color:#2563eb">
                <small style="font:11px var(--mono);color:var(--a2)">JD #${pj.index + 1} · ${escHtml(pj.jobTitle)}</small>
                <div style="font-size:20px;font-weight:700;color:${rate(pj.relevanceScore)[1]}">${pj.relevanceScore}%</div>
                <small style="color:var(--m)">Matched: ${pj.matchingSkills.length} · Gaps: ${pj.missingSkills.length}</small>
              </div>
            `).join('')}
          </div>
          ${(() => {
            const matrixSkills = [...new Set([...(m.coreSharedRequirements || []), ...(m.matchingSkills || []), ...(m.missingSkills || [])])].slice(0, 12);
            if (!matrixSkills.length) return '';
            return `
              <div style="overflow:auto;margin-bottom:10px;border:1px solid var(--b);border-radius:10px;background:#060d20">
                <table class="tbl" style="margin:0;font-size:12px">
                  <thead>
                    <tr>
                      <th>Skill Overlap / Gap Matrix</th>
                      ${m.perJdMatches.map(pj => `<th>JD #${pj.index + 1}</th>`).join('')}
                    </tr>
                  </thead>
                  <tbody>
                    ${matrixSkills.map(sk => {
                      const skLow = sk.toLowerCase();
                      return `<tr>
                        <td><b>${escHtml(sk)}</b></td>
                        ${m.perJdMatches.map(pj => {
                          const hasMatch = (pj.matchingSkills || []).some(x => x.toLowerCase() === skLow);
                          const hasMiss = (pj.missingSkills || []).some(x => x.toLowerCase() === skLow);
                          return hasMatch
                            ? '<td style="color:var(--g);font-family:var(--mono)">✓ Match</td>'
                            : hasMiss
                            ? '<td style="color:var(--w);font-family:var(--mono)">✗ Gap</td>'
                            : '<td style="color:var(--m);font-family:var(--mono)">—</td>';
                        }).join('')}
                      </tr>`;
                    }).join('')}
                  </tbody>
                </table>
              </div>`;
          })()}` : ''}

          <div class="gap-grid">
            <div class="gap-card"><small style="color:var(--g);font:11px var(--mono)">MATCHING SKILLS</small><div>${(m.matchingSkills || []).map(s => `<span class="chip-s ok">${escHtml(s)}</span>`).join('') || '<small style="color:var(--m)">None</small>'}</div></div>
            <div class="gap-card"><small style="color:var(--w);font:11px var(--mono)">MISSING SKILLS / GAPS</small><div>${(m.missingSkills || []).map(s => `<span class="chip-s miss">${escHtml(s)}</span>`).join('') || '<small style="color:var(--g)">No major gaps</small>'}</div></div>
            <div class="gap-card"><small style="color:var(--a2);font:11px var(--mono)">${m.jdCount > 1 ? 'SHARED ACROSS JDs' : 'ADDITIONAL CANDIDATE SKILLS'}</small><div>${((m.jdCount > 1 ? m.coreSharedRequirements : m.additionalSkills) || []).map(s => `<span class="chip-s red">${escHtml(s)}</span>`).join('') || '<small style="color:var(--m)">—</small>'}</div></div>
            <div class="gap-card"><small style="color:var(--g);font:11px var(--mono)">STRONG COMPETENCIES</small><div>${(m.strongCompetencies || []).map(s => `<span class="chip-s ok">${escHtml(s)}</span>`).join('') || '<small style="color:var(--m)">—</small>'}</div></div>
          </div>
          <div style="margin-top:10px">
            <small style="color:var(--a2);font:11px var(--mono)">RELEVANT PROJECTS</small>
            ${(m.relevantProjects || []).map(p => `<div class="gap-card" style="margin-top:6px"><b>${escHtml(p.title)}</b><div style="font-size:12px;color:var(--m)">${escHtml(p.description)}</div></div>`).join('') || '<small style="color:var(--m)">Upload resume with projects to map relevance.</small>'}
          </div>
        </section>

        <section class="panel v3-card">
          <div class="v3-sec-title">PERSONALIZED INTERVIEW PREPARATION SUMMARY</div>
          <div style="display:grid;gap:8px;font-size:13px">
            <div class="gap-card"><small style="color:var(--m)">TARGET ROLE(S) (${prep.jdCount || 1} JD)</small><div style="font-size:17px;font-weight:700;color:var(--a2)">${escHtml(prep.selectedRole || jd.jobTitle || 'Target Role')}</div></div>
            <div class="gap-card"><small style="color:var(--m)">RECOMMENDED DIFFICULTY &amp; QUESTIONS</small><div><b>${escHtml(prep.difficulty || 'Adaptive')}</b> · Suggested <b>${prep.suggestedQuestions || 6}</b> adaptive questions</div></div>
            <div class="gap-card"><small style="color:var(--m)">MAIN INTERVIEW TOPICS</small><div>${(prep.mainTopics || []).map(t => `<span class="chip-s red">${escHtml(t)}</span>`).join('')}</div></div>
            <div class="gap-card"><small style="color:var(--m)">RECOMMENDED LEARNING TOPICS</small><ul style="margin:4px 0 0;padding-left:18px">${(m.recommendedTopics || []).map(t => `<li>${escHtml(t)}</li>`).join('')}</ul></div>
          </div>
          <button class="btn pri" id="v3StartPrepBtn" style="width:100%;margin-top:14px;padding:12px">🚀 Start Personalized Multi-JD Interview</button>
        </section>
      </div>` : ''}
    `;

    const slotFiles = v3.jdSlotFiles || (v3.jdSlotFiles = [null, null, null]);
    const saveDraftTexts = () => {
      $$('.v3JdRawInp').forEach(ta => {
        const s = +ta.dataset.slot;
        v3.jdTexts[s] = ta.value;
      });
    };

    if (byId('v3AddJdSlotBtn')) {
      byId('v3AddJdSlotBtn').onclick = () => {
        saveDraftTexts();
        v3.jdSlotVisibleCount = Math.min(3, (v3.jdSlotVisibleCount || 1) + 1);
        renderJdAnalyzer(main);
      };
    }

    $$('.v3RemJdSlot').forEach(btn => {
      btn.onclick = () => {
        saveDraftTexts();
        const s = +btn.dataset.slot;
        v3.jdTexts.splice(s, 1);
        v3.jdTexts.push('');
        slotFiles.splice(s, 1);
        slotFiles.push(null);
        v3.jdList.splice(s, 1);
        v3.jdSlotVisibleCount = Math.max(1, (v3.jdSlotVisibleCount || 2) - 1);
        renderJdAnalyzer(main);
      };
    });

    $$('.v3JdFileInp').forEach(inp => {
      inp.onchange = e => {
        const s = +inp.dataset.slot;
        const f = e.target.files?.[0] || null;
        slotFiles[s] = f;
        const lbl = document.querySelector(`.v3JdFileLbl[data-slot="${s}"]`);
        if (f && lbl) lbl.textContent = `Selected: ${f.name} (${Math.round(f.size / 1024)} KB)`;
      };
    });

    $$('.v3JdEditTab').forEach(btn => {
      btn.onclick = () => {
        saveDraftTexts();
        v3.activeJdTab = +btn.dataset.tab;
        renderJdAnalyzer(main);
      };
    });

    byId('v3ScanJdBtn').onclick = async () => {
      saveDraftTexts();
      const jobs = [];
      for (let i = 0; i < visibleSlots; i++) {
        const raw = (v3.jdTexts[i] || '').trim();
        if (slotFiles[i] || raw) jobs.push({ slot: i, file: slotFiles[i], raw });
        else if (v3.jdList[i]) jobs.push({ slot: i, existing: v3.jdList[i], raw: v3.jdTexts[i] || '' });
      }
      if (!jobs.length) {
        toast('Select a JD file or paste at least 1 Job Description first');
        return;
      }

      const steps = [
        `Decoding ${jobs.length} Job Description document(s)`,
        'Running PDF / DOCX extraction or OCR on scanned pages',
        'Extracting role requirements, tools & competencies',
        `Comparing your Resume against all ${jobs.length} JD(s)`,
        'Generating Multi-JD Interview Preparation Plan',
      ];

      const btn = byId('v3ScanJdBtn');
      btn.disabled = true;
      renderScanProgress('v3JdScanStatus', steps, 0);

      const scannedList = [];
      const scannedTexts = ['', '', ''];
      for (let k = 0; k < jobs.length; k++) {
        const job = jobs[k];
        if (job.existing && !job.file && !job.raw) {
          scannedList.push(job.existing);
          scannedTexts[job.slot] = job.raw;
          continue;
        }
        renderScanProgress('v3JdScanStatus', steps, k === 0 ? 1 : 2);
        let payload = { rawText: job.raw };
        if (job.file) {
          payload = { fileName: job.file.name, fileBase64: await fileToBase64(job.file) };
        }
        const scanRes = await apiJson('/api/documents/scan-jd', {
          method: 'POST',
          timeoutMs: 45000,
          body: JSON.stringify(payload),
        });
        if (!scanRes?.ok) {
          btn.disabled = false;
          byId('v3JdScanStatus').innerHTML = `<div class="gap-card" style="border-color:var(--r);color:#fca5a5">✗ JD #${job.slot + 1}: ${escHtml(scanRes?.error || 'Could not scan JD.')}</div>`;
          return;
        }
        scannedList.push(scanRes.parsed);
        scannedTexts[job.slot] = scanRes.rawText || job.raw;
        v3.jdMeta = scanRes;
      }

      renderScanProgress('v3JdScanStatus', steps, 3);
      v3.jdSlotFiles = [null, null, null];
      v3.jdList = scannedList;
      v3.jdData = scannedList[0] || null;
      v3.jdTexts = scannedTexts;
      v3.activeJdTab = 0;

      const matchRes = await apiJson('/api/documents/match', {
        method: 'POST',
        timeoutMs: 45000,
        body: JSON.stringify({
          userId: window.currentAuth?.id,
          resumeData: v3.resumeData || {},
          jdData: v3.jdData,
          jdList: v3.jdList,
          jdTexts: v3.jdTexts,
          jdText: v3.jdTexts.filter(Boolean).join('\n\n--- NEXT JD ---\n\n'),
        }),
      });
      if (matchRes?.ok) v3.matchData = matchRes.match;

      renderScanProgress('v3JdScanStatus', steps, 5);
      await refreshUserData();
      toast(`✓ ${scannedList.length} JD(s) analyzed & matched against your resume`);
      renderJdAnalyzer(main);
    };

    if (byId('v3RematchBtn')) {
      byId('v3RematchBtn').onclick = async () => {
        const editedJd = {
          jobTitle: byId('ejTitle').value.trim(),
          requiredSkills: splitCsv(byId('ejReq').value),
          preferredSkills: splitCsv(byId('ejPref').value),
          technicalCompetencies: splitCsv(byId('ejComp').value),
          programmingLanguages: splitCsv(byId('ejLangs').value),
          frameworks: splitCsv(byId('ejFws').value),
          tools: splitCsv(byId('ejTools').value),
          responsibilities: splitLines(byId('ejResp').value),
          experienceRequirements: splitLines(byId('ejExp').value),
          softSkills: splitCsv(byId('ejSoft').value),
        };
        v3.jdList[activeTab] = editedJd;
        v3.jdData = v3.jdList[0] || editedJd;
        const mRes = await apiJson('/api/documents/match', {
          method: 'POST',
          timeoutMs: 45000,
          body: JSON.stringify({
            userId: window.currentAuth?.id,
            resumeData: v3.resumeData || {},
            jdData: v3.jdData,
            jdList: v3.jdList,
            jdTexts: v3.jdTexts,
          }),
        });
        if (mRes?.ok) v3.matchData = mRes.match;
        await refreshUserData();
        toast(`✓ JD #${activeTab + 1} edits saved & multi-JD match recalculated`);
        renderJdAnalyzer(main);
      };
    }

    if (byId('v3StartPrepBtn')) {
      byId('v3StartPrepBtn').onclick = () => {
        if (prep.selectedRole) v3.live.role = prep.selectedRole;
        if (prep.difficulty) v3.live.difficulty = prep.difficulty;
        if (prep.suggestedQuestions) v3.live.maxQuestions = prep.suggestedQuestions;
        v3.live.interviewFocus = 'resume_jd';
        setActiveNav('interview');
      };
    }
  }

  /* ---------------- 5. ADAPTIVE LIVE INTERVIEW + REAL-TIME SPEECH + YOLO ---------------- */
  function encodeWavBase64(float32Samples, sampleRate = 16000) {
    const len = float32Samples.length;
    const buffer = new ArrayBuffer(44 + len * 2);
    const view = new DataView(buffer);
    const writeStr = (off, str) => {
      for (let i = 0; i < str.length; i++) view.setUint8(off + i, str.charCodeAt(i));
    };
    writeStr(0, 'RIFF');
    view.setUint32(4, 36 + len * 2, true);
    writeStr(8, 'WAVE');
    writeStr(12, 'fmt ');
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, sampleRate, true);
    view.setUint32(28, sampleRate * 2, true);
    view.setUint16(32, 2, true);
    view.setUint16(34, 16, true);
    writeStr(36, 'data');
    view.setUint32(40, len * 2, true);
    let offset = 44;
    for (let i = 0; i < len; i++, offset += 2) {
      const s = Math.max(-1, Math.min(1, float32Samples[i]));
      view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
    }
    const bytes = new Uint8Array(buffer);
    let binary = '';
    const chunk = 0x8000;
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(binary);
  }

  function mergeFloat32(chunks) {
    const total = chunks.reduce((a, b) => a + b.length, 0);
    const out = new Float32Array(total);
    let off = 0;
    for (const c of chunks) {
      out.set(c, off);
      off += c.length;
    }
    return out;
  }

  function renderInterviewView(main) {
    if (!v3.live.active) {
      renderPreInterviewSetup(main);
    } else {
      renderLiveInterviewWorkspace(main);
    }
  }

  function renderPreInterviewSetup(main) {
    const activeJds = v3.jdList.length ? v3.jdList : (v3.jdData ? [v3.jdData] : []);
    const jdTitle = v3.matchData?.prepSummary?.selectedRole || activeJds.map(j => j.jobTitle).filter(Boolean).join(' / ') || '';
    const defaultRole = v3.live.role || jdTitle || 'AI / ML Engineer';
    const isPreset = ROLE_PRESETS.includes(defaultRole);
    const prep = v3.matchData?.prepSummary || {};
    const skills = v3.resumeData?.technicalSkills || v3.matchData?.matchingSkills || [];

    main.innerHTML = `
      <div class="v3-grid-2">
        <section class="panel v3-card">
          <div class="v3-sec-title">ADAPTIVE INTERVIEW CONFIGURATION</div>
          <div style="display:grid;gap:10px">
            <div class="v3-grid-2" style="gap:10px">
              <div>
                <label class="v3-sec-title" style="font-size:11px">TARGET ROLE PRESET</label>
                <select id="ivRoleSel">
                  ${renderRoleOptgroups(defaultRole)}
                  <option value="__custom__" ${!isPreset ? 'selected' : ''}>Custom Role / From JD${jdTitle ? ' (' + escHtml(jdTitle) + ')' : ''}</option>
                </select>
              </div>
              <div>
                <label class="v3-sec-title" style="font-size:11px">INTERVIEW BASIS</label>
                <select id="ivFocusSel">
                  <option value="resume_jd" ${v3.live.interviewFocus === 'resume_jd' ? 'selected' : ''}>Resume + ${activeJds.length > 1 ? activeJds.length + ' JDs' : 'JD'} Tailored${activeJds.length ? ' ✓' : ''}</option>
                  <option value="resume" ${v3.live.interviewFocus === 'resume' ? 'selected' : ''}>Resume Skills &amp; Projects</option>
                  <option value="role" ${v3.live.interviewFocus === 'role' ? 'selected' : ''}>Role &amp; Behavioral Standard</option>
                </select>
              </div>
            </div>
            <div id="ivCustomRoleWrap" class="${isPreset ? 'hidden' : ''}">
              <label class="v3-sec-title" style="font-size:11px">CUSTOM / JD ROLE TITLE</label>
              <input id="ivRoleInp" class="inp" value="${escHtml(isPreset ? (jdTitle || defaultRole) : defaultRole)}" placeholder="Enter custom job role…">
            </div>
            <div class="v3-grid-3">
              <div>
                <label class="v3-sec-title" style="font-size:11px">DIFFICULTY</label>
                <select id="ivDiffSel">
                  ${['Adaptive', 'Foundational', 'Medium', 'Hard'].map(d => `<option ${v3.live.difficulty === d ? 'selected' : ''}>${d}</option>`).join('')}
                </select>
              </div>
              <div>
                <label class="v3-sec-title" style="font-size:11px">3-ROUND LENGTH</label>
                <select id="ivQCount">
                  ${[1, 2, 3].map(n => `<option value="${n}" ${(v3.live.questionsPerRound || 2) === n ? 'selected' : ''}>${n} / round (${n * 3} total)</option>`).join('')}
                </select>
              </div>
              <div>
                <label class="v3-sec-title" style="font-size:11px">WARM-UP &amp; RECOVERY</label>
                <select id="ivRecCount">
                  ${[2, 3, 4, 5].map(n => `<option value="${n}" ${v3.live.maxRecoveryAttempts === n ? 'selected' : ''}>${n} Recovery Steps</option>`).join('')}
                </select>
              </div>
            </div>

            <div>
              <label class="v3-sec-title" style="font-size:11px">CHARLIE VOICE PERSONA</label>
              <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
                ${VOICE_MODS.map(m => `
                  <div class="gap-card" style="display:flex;justify-content:space-between;align-items:center;border-color:${curMod.id === m.id ? '#3b82f6' : 'var(--b)'}">
                    <div><b>${m.name}</b><br><small style="color:var(--m)">${m.tone} (${m.gender})</small></div>
                    <div style="display:flex;gap:6px">
                      <button type="button" class="btn v3PrevVoice" data-vid="${m.id}" style="padding:4px 9px;font-size:11px">🔊</button>
                      <button type="button" class="btn ${curMod.id === m.id ? 'pri' : ''} v3SelVoice" data-vid="${m.id}" style="padding:4px 10px;font-size:11px">${curMod.id === m.id ? 'Active' : 'Use'}</button>
                    </div>
                  </div>
                `).join('')}
              </div>
            </div>

            <div class="gap-card">
              <div style="display:flex;justify-content:space-between;align-items:center">
                <small style="font:11px var(--mono);color:var(--a2)">HANDS-FREE SILENCE PAUSE: <b id="silValLbl">${v3.live.silenceThresholdMs} ms</b></small>
                <span class="v3-pill on" style="font-size:10px">🎙 Auto-Submit Active</span>
              </div>
              <input type="range" id="ivSilSlider" min="1500" max="4500" step="250" value="${v3.live.silenceThresholdMs}" style="width:100%;margin-top:6px;accent-color:#3b82f6">
              <small style="color:var(--m)">CHARLIE streams live words as you speak (32ms VAD frames) and automatically sends your answer to <b>llama3.2</b> after <b>${(v3.live.silenceThresholdMs / 1000).toFixed(1)}s</b> of silence.</small>
            </div>
          </div>
        </section>

        <section class="panel v3-card" style="display:flex;flex-direction:column;gap:12px">
          <div class="v3-sec-title">PERSONALIZATION &amp; PROCTORING CONSENT</div>
          <div class="gap-card">
            <small style="color:var(--a2);font:11px var(--mono)">ACTIVE CONTEXT FOR QUESTION GENERATION</small>
            <div style="margin-top:6px;font-size:13px">
              ${activeJds.length ? `<div style="margin-bottom:6px"><b>Target JDs (${activeJds.length}/3):</b> ${activeJds.map(j => `<span class="chip-s blue">${escHtml(j.jobTitle || 'Target JD')}</span>`).join('')}</div>` : ''}
              <div><b>Skills:</b> ${skills.length ? skills.slice(0, 8).map(s => `<span class="chip-s ok">${escHtml(s)}</span>`).join('') : '<span style="color:var(--m)">Role-based + live answer adaptive</span>'}</div>
              <div style="margin-top:6px"><b>Main Topics:</b> ${(prep.mainTopics || ['Core Fundamentals', 'Project Deep-Dive', 'Production Scenarios']).map(t => `<span class="chip-s red">${escHtml(t)}</span>`).join('')}</div>
            </div>
          </div>

          <div class="gap-card" style="border-color:#2563eb">
            <small style="color:#93c5fd;font:11px var(--mono)">YOLO MONITORING &amp; PRIVACY NOTICE</small>
            <p style="font-size:13px;color:var(--m);margin:6px 0 10px;line-height:1.45">
              During the interview, your webcam runs local YOLO person-tracking and prohibited secondary-device checks.
              <b style="color:var(--t)">Raw camera video is never recorded or saved</b> — only timestamped detection metadata is logged, and monitoring anomalies never reduce your technical score.
            </p>
            <div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:10px;font-size:12px">
              <label style="display:flex;align-items:center;gap:6px;cursor:pointer">
                <input type="checkbox" id="ivAllowLaptop" ${v3.live.allowPrimaryLaptop ? 'checked' : ''}> Allow primary interview computer
              </label>
              <label style="display:flex;align-items:center;gap:6px">
                YOLO Conf: <input id="ivYoloConf" type="number" min="0.2" max="0.8" step="0.05" value="${v3.live.yoloConf}" class="inp" style="width:74px;padding:4px 8px">
              </label>
            </div>
            <label style="display:flex;align-items:center;gap:8px;font-size:14px;cursor:pointer;color:var(--t)">
              <input type="checkbox" id="ivConsentChk" ${v3.live.monitoringConsent ? 'checked' : ''}>
              <b>I consent to live webcam monitoring and microphone transcription for this session.</b>
            </label>
          </div>

          <button class="btn pri" id="v3BeginLiveBtn" style="margin-top:auto;padding:13px;font-size:16px">▶ Begin Adaptive Interview</button>
        </section>
      </div>
    `;

    $$('.v3PrevVoice').forEach(b => {
      b.onclick = () => {
        const mod = VOICE_MODS.find(x => x.id === b.dataset.vid) || VOICE_MODS[0];
        speakWithModulation(mod.sample, mod);
      };
    });
    $$('.v3SelVoice').forEach(b => {
      b.onclick = () => {
        curMod = VOICE_MODS.find(x => x.id === b.dataset.vid) || VOICE_MODS[0];
        renderPreInterviewSetup(main);
      };
    });
    byId('ivRoleSel').onchange = e => {
      const custom = e.target.value === '__custom__';
      byId('ivCustomRoleWrap').classList.toggle('hidden', !custom);
    };
    byId('ivSilSlider').oninput = e => {
      v3.live.silenceThresholdMs = +e.target.value;
      byId('silValLbl').textContent = v3.live.silenceThresholdMs + ' ms';
    };
    byId('v3BeginLiveBtn').onclick = () => {
      if (!byId('ivConsentChk').checked) {
        toast('Please confirm monitoring & microphone consent before starting');
        return;
      }
      const selRole = byId('ivRoleSel').value;
      v3.live.role = selRole === '__custom__' ? (byId('ivRoleInp').value.trim() || 'AI / ML Engineer') : selRole;
      v3.live.interviewFocus = byId('ivFocusSel').value || 'resume_jd';
      v3.live.difficulty = byId('ivDiffSel').value;
      v3.live.questionsPerRound = Math.max(1, Math.min(4, +byId('ivQCount').value || 2));
      v3.live.maxQuestions = v3.live.questionsPerRound * 3;
      v3.live.warmupCount = 3;
      v3.live.maxRecoveryAttempts = +byId('ivRecCount').value;
      v3.live.autoSubmitOnSilence = true;
      v3.live.allowPrimaryLaptop = byId('ivAllowLaptop').checked;
      v3.live.yoloConf = Math.max(0.2, Math.min(0.85, parseFloat(byId('ivYoloConf').value) || 0.35));
      v3.live.monitoringConsent = true;
      startLiveAdaptiveSession();
    };
  }

  function renderLiveInterviewWorkspace(main) {
    const L = v3.live;
    const cq = L.currentQuestion;
    const pSt = L.personState;
    const anSt = L.anomalyState;

    main.innerHTML = `
      <section class="panel v3-card" style="padding:10px 14px">
        <div class="v3-status-bar">
          <span class="v3-pill ${L.aiThinking ? 'warn' : ''}" id="stAiThink">🧠 AI Thinking: ${L.aiThinking ? 'Active' : 'Idle'}</span>
          <span class="v3-pill ${L.charlieSpeaking ? 'on' : ''}" id="stSpk">🔊 Charlie Speaking: ${L.charlieSpeaking ? 'Yes' : 'No'}</span>
          <span class="v3-pill ${L.speechActive ? 'on' : ''}" id="stUsrSpk">🎙 User Speaking: ${L.speechActive ? 'Detected' : 'Quiet'}</span>
          <span class="v3-pill ${L.transcribing ? 'warn' : ''}" id="stTrans">⚡ Transcription: ${L.transcribing ? 'Processing' : 'Ready'}</span>
          <span class="v3-pill ${L.evaluating ? 'warn' : ''}" id="stEval">📐 Evaluation: ${L.evaluating ? 'Scoring' : 'Ready'}</span>
          <span class="v3-pill ${L.camActive ? 'on' : 'red'}" id="stCam">📷 Camera: ${L.camActive ? 'Active' : 'Inactive'}</span>
          <span class="v3-pill ${pSt.confirmedState === 'ONE_PERSON' ? 'on' : 'red'}" id="stPers">👤 Person: ${pSt.personCount}</span>
          <span class="v3-pill ${anSt.anomalyLevel === 'Normal' ? 'on' : 'warn'}" id="stWarn">🛡 Monitoring: ${escHtml(anSt.anomalyLevel)}</span>
        </div>
      </section>

      <div class="v3-live-grid">
        <!-- LEFT PANEL: Charlie Avatar, Conversation, Question, Hints, Stage -->
        <section class="panel v3-card" style="display:flex;flex-direction:column;gap:12px">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap" id="v3StageWrap">
              <span class="v3-pill blue" id="v3RoundBadge">${escHtml(L.roundLabel || 'Warm-Up')}</span>
              <span class="v3-pill" id="v3StagePill">${escHtml(L.state)}</span>
              ${cq ? `<span class="v3-pill on">Q ${L.questionIndex}/${L.maxQuestions} · ${escHtml(cq.difficulty)}</span>` : `<span class="v3-pill">Icebreaker ${L.warmupStep || 1}/${L.warmupTotal || 3}</span>`}
              ${cq && cq.recoveryStep > 0 ? `<span class="v3-pill warn">Recovery ${cq.recoveryStep}/${cq.maxRecoveryAttempts}</span>` : ''}
            </div>
            <span style="font:12px var(--mono);color:var(--a2)" id="v3LiveClock">⏱ 00:00</span>
          </div>

          <div class="v3-orb-wrap">
            <canvas id="v3Orb"></canvas>
            <button type="button" class="btn" id="v3SpkMuteBtn" style="position:absolute;right:12px;bottom:12px;z-index:3;padding:6px 12px;font-size:12px">${L.charlieMuted ? '🔇 Voice Off' : '🔊 Voice On'}</button>
          </div>

          <div class="gap-card" style="border-color:#2563eb">
            <div style="display:flex;justify-content:space-between;align-items:center" id="v3PromptHeader">
              <small style="color:var(--a2);font:11px var(--mono)">CURRENT PROMPT ${cq ? '· ' + escHtml(cq.topic.toUpperCase()) : ''}</small>
              ${cq ? `<small style="color:var(--m);font:11px var(--mono)">Skill: ${escHtml(cq.skillTarget)}</small>` : ''}
            </div>
            <div id="v3PromptBox" style="font-size:18px;line-height:1.35;margin-top:6px;color:#fff">${escHtml(L.charlieMessage || 'Connecting to Charlie…')}</div>
          </div>

          <div id="v3HintsWrap">${cq && (cq.hintsGiven?.length || cq.scenariosAsked?.length) ? `
          <div class="gap-card" style="border-color:#92400e">
            <small style="color:var(--w);font:11px var(--mono)">ADAPTIVE HINTS &amp; SCENARIOS TRAIL</small>
            ${(cq.hintsGiven || []).map((h, i) => `<div style="font-size:12px;margin-top:4px;color:#fde68a">💡 Hint ${i + 1}: ${escHtml(h)}</div>`).join('')}
            ${(cq.scenariosAsked || []).map((s, i) => `<div style="font-size:12px;margin-top:4px;color:#93c5fd">🧪 Scenario ${i + 1}: ${escHtml(s)}</div>`).join('')}
          </div>` : ''}</div>

          <div>
            <small class="v3-sec-title" style="font-size:11px;margin-bottom:6px">CONVERSATION FEED</small>
            <div class="v3-chat" id="v3ChatFeed">
              ${L.conversationLog.map(m => `
                <div class="v3-msg ${m.speaker === 'CHARLIE' ? 'charlie' : 'user'}">
                  <div style="font:10px var(--mono);color:${m.speaker === 'CHARLIE' ? '#60a5fa' : '#34d399'};margin-bottom:2px">${escHtml(m.speaker)} · ${escHtml(m.state || '')}</div>
                  <div>${escHtml(m.text)}</div>
                </div>
              `).join('')}
            </div>
          </div>
        </section>

        <!-- RIGHT PANEL: Webcam + YOLO Tracking + Objects + Live Transcript -->
        <section class="panel v3-card" style="display:flex;flex-direction:column;gap:12px">
          <div class="v3-cam-wrap">
            <video id="v3Vid" muted playsinline autoplay></video>
            <canvas id="v3YoloBox" class="v3-yolo-ov"></canvas>
            <span class="tag">${escHtml(v3.user?.name || 'Candidate')}</span>
            <span id="v3YoloBadge" style="position:absolute;right:10px;top:10px;z-index:3;font:11px var(--mono);padding:3px 9px;border-radius:8px;background:#0a1530dd;border:1px solid #2563eb;color:${pSt.confirmedState === 'ONE_PERSON' ? 'var(--g)' : 'var(--w)'}">
              ${pSt.confirmedState === 'ONE_PERSON' ? '✓ 1 Person' : pSt.confirmedState === 'MULTIPLE_PEOPLE' ? '⚠ Multiple People' : pSt.confirmedState === 'ZERO_PEOPLE' ? '⚠ No Person' : 'Checking…'}
            </span>
          </div>

          <div class="v3-grid-2" style="gap:8px">
            <div class="gap-card">
              <small style="color:var(--a2);font:11px var(--mono)">YOLO PERSON TRACKING</small>
              <div style="font-size:13px;margin-top:4px" id="v3PersonMsg">${escHtml(pSt.statusMessage)}</div>
              <div style="font:11px var(--mono);color:var(--m);margin-top:3px" id="v3TrackIds">Count: ${pSt.personCount} · Track IDs: ${pSt.trackingIds?.length ? pSt.trackingIds.join(', ') : '—'}</div>
            </div>
            <div class="gap-card">
              <small style="color:var(--w);font:11px var(--mono)">PROHIBITED OBJECTS</small>
              <div style="font-size:13px;margin-top:4px" id="v3ObjMsg">${L.objectState.objects?.length ? L.objectState.objects.map(o => `${escHtml(o.category)} (${Math.round(o.confidence * 100)}%)`).join(', ') : 'No secondary devices detected'}</div>
              <div style="font:11px var(--mono);color:var(--m);margin-top:3px" id="v3AnomMsg">Anomaly Level: ${escHtml(anSt.anomalyLevel)} · Events: ${(anSt.events || []).length}</div>
            </div>
          </div>

          <div>
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;gap:8px;flex-wrap:wrap">
              <small class="v3-sec-title" style="font-size:11px;margin:0">LIVE TRANSCRIPT</small>
              <div style="display:flex;gap:6px;align-items:center;flex-wrap:wrap">
                <span class="v3-pill ${L.whisperAvailable ? 'on' : 'warn'}" style="font-size:10px" id="v3SttSrc">${L.whisperAvailable ? '🎙 faster-whisper (active)' : '⚠ faster-whisper fallback'}</span>
                <span class="v3-pill ${v3.capabilities?.ollama?.available ? 'on' : 'warn'}" style="font-size:10px" id="v3LlamaLiveBadge">🧠 ${escHtml(v3.capabilities?.ollama?.model || 'llama3.2')}</span>
              </div>
            </div>
            <div id="v3TranscriptBox" class="inp" aria-live="polite" style="height:110px;overflow:auto;font:500 14px var(--mono);line-height:1.5;color:${L.liveTranscriptText ? 'var(--t)' : 'var(--m)'};user-select:text">${escHtml(L.liveTranscriptText || (L.micMuted ? 'Microphone muted — click Unmute to continue speaking.' : 'Listening continuously — speak naturally and pause when finished…'))}</div>
          </div>

          <div id="v3LastEvalWrap">${L.lastEvaluation ? `
          <div class="gap-card" style="border-color:#1f5c49">
            <small style="color:var(--g);font:11px var(--mono)">LAST TURN EVALUATION · ${L.lastEvaluation.overallTurnScore}/100</small>
            <div style="font-size:12px;margin-top:4px;color:var(--t)"><b>Tip:</b> ${escHtml(L.lastEvaluation.tip || '')}</div>
          </div>` : ''}</div>

          <details ${L.devMonitorOpen ? 'open' : ''} id="v3DevDet">
            <summary style="cursor:pointer;font:11px var(--mono);color:var(--m)">⚙ Dev Performance Monitor (Latencies &amp; Hardware Benchmark)</summary>
            <div class="gap-card" style="margin-top:6px;font:11px var(--mono);display:grid;gap:6px">
              <div id="v3DevLat1">Capture: ${L.latencies.captureMs}ms · VAD (${escHtml(L.latencies.vadEngine)}): ${L.latencies.vadMs}ms · STT (${escHtml(L.latencies.sttDevice)}): ${L.latencies.sttMs}ms</div>
              <div id="v3DevLat2">LLM Eval: ${L.latencies.llmMs}ms · YOLO Vision: ${L.latencies.visionMs}ms · Total Turn: ${L.latencies.totalMs}ms</div>
              ${L.whisperError ? `<div id="v3DevSpeechStatus" style="color:var(--w)">Speech Status: ${escHtml(L.whisperError)}</div>` : `<div id="v3DevSpeechStatus" style="color:var(--g)">Speech Status: faster-whisper active (${escHtml(v3.capabilities?.speech?.model || 'base')})</div>`}
              <div style="display:flex;gap:8px;align-items:center">
                <button type="button" class="btn" id="v3BenchBtn" style="padding:4px 10px;font-size:11px">Benchmark Whisper</button>
                <span id="v3BenchOut" style="color:var(--a2)">${L.lastBench ? `Warm 1s: ${L.lastBench.warm1sMs}ms (${L.lastBench.device}/${L.lastBench.computeType})` : ''}</span>
              </div>
            </div>
          </details>
        </section>
      </div>

      <!-- BOTTOM PANEL: Waveform + Mute/Unmute & Session Controls -->
      <section class="panel v3-card" style="padding:12px 16px">
        <canvas id="v3Wave"></canvas>
        <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-top:10px">
          <button type="button" class="btn ${L.micMuted ? 'danger' : 'ok'}" id="v3MicMuteBtn" style="min-width:175px;font-size:15px">${L.micMuted ? '🔇 Muted (Unmute)' : '🎙 Mic On (Mute)'}</button>
          <button type="button" class="btn" id="v3HintBtn">💡 Request Hint</button>
          <button type="button" class="btn" id="v3ExplainBtn">📖 Explain</button>
          <button type="button" class="btn" id="v3RepeatBtn">🔊 Repeat</button>
          <button type="button" class="btn" id="v3SkipBtn">⏭ Skip</button>
          <div style="flex:1"></div>
          <button type="button" class="btn danger" id="v3EndBtn">■ End Interview</button>
        </div>
      </section>
    `;

    // Re-attach live video stream if active
    const vid = byId('v3Vid');
    if (vid && L.camStream) {
      vid.srcObject = new MediaStream(L.camStream.getVideoTracks());
      vid.play().catch(() => {});
    }

    const chatFeed = byId('v3ChatFeed');
    if (chatFeed) chatFeed.scrollTop = chatFeed.scrollHeight;

    byId('v3SpkMuteBtn').onclick = () => {
      L.charlieMuted = !L.charlieMuted;
      if (L.charlieMuted) {
        if (L.ttsKeepAlive) {
          clearInterval(L.ttsKeepAlive);
          L.ttsKeepAlive = null;
        }
        if (typeof window.stopCharlieTts === 'function') window.stopCharlieTts();
        else if (window.speechSynthesis) speechSynthesis.cancel();
        L.charlieSpeaking = false;
        updateStatusPillsOnly();
      }
      byId('v3SpkMuteBtn').textContent = L.charlieMuted ? '🔇 Voice Off' : '🔊 Voice On';
    };
    byId('v3MicMuteBtn').onclick = () => {
      L.micMuted = !L.micMuted;
      if (L.micStream) L.micStream.getAudioTracks().forEach(t => (t.enabled = !L.micMuted));
      if (L.micMuted) {
        L.speechActive = false;
        L.speechStartedTs = 0;
        L.bargeInFrames = 0;
        L.pcmPendingChunks = [];
        document.body.dataset.s = L.charlieSpeaking ? 'SPEAKING' : 'STANDBY';
        if (!L.liveTranscriptText) setTranscriptDisplay('');
      } else {
        setTranscriptDisplay(L.liveTranscriptText);
      }
      byId('v3MicMuteBtn').textContent = L.micMuted ? '🔇 Muted (Unmute)' : '🎙 Mic On (Mute)';
      byId('v3MicMuteBtn').className = 'btn ' + (L.micMuted ? 'danger' : 'ok');
      updateStatusPillsOnly();
      toast(L.micMuted ? '🔇 Microphone muted' : '🎙 Microphone live — listening hands-free');
    };

    byId('v3HintBtn').onclick = () => submitLiveTurn('hint');
    byId('v3ExplainBtn').onclick = () => submitLiveTurn('explain');
    byId('v3SkipBtn').onclick = () => submitLiveTurn('skip');
    byId('v3RepeatBtn').onclick = () => speakCharlieV3(L.charlieMessage);
    byId('v3EndBtn').onclick = () => finishLiveInterview(true);
    byId('v3DevDet').ontoggle = e => {
      L.devMonitorOpen = e.target.open;
    };
    byId('v3BenchBtn').onclick = async () => {
      byId('v3BenchOut').textContent = 'Running benchmark…';
      const b = await apiJson('/api/speech/benchmark');
      if (b?.ok) {
        L.lastBench = b;
        byId('v3BenchOut').textContent = `Load: ${b.loadMs}ms · Warm 1s: ${b.warm1sMs}ms (${b.device}/${b.computeType})`;
      } else {
        byId('v3BenchOut').textContent = b?.error || 'Unavailable';
      }
    };
  }

  function updateStatusPillsOnly() {
    const L = v3.live;
    const setPill = (id, text, cls) => {
      const el = byId(id);
      if (!el) return;
      el.textContent = text;
      el.className = 'v3-pill ' + (cls || '');
    };
    setPill('stAiThink', `🧠 AI Thinking: ${L.aiThinking ? 'Active' : 'Idle'}`, L.aiThinking ? 'warn' : '');
    setPill('stSpk', `🔊 Charlie Speaking: ${L.charlieSpeaking ? 'Yes' : 'No'}`, L.charlieSpeaking ? 'on' : '');
    setPill('stUsrSpk', `🎙 User Speaking: ${L.speechActive ? 'Detected' : 'Quiet'}`, L.speechActive ? 'on' : '');
    setPill('stTrans', `⚡ Transcription: ${L.transcribing ? 'Processing' : 'Ready'}`, L.transcribing ? 'warn' : '');
    setPill('stEval', `📐 Evaluation: ${L.evaluating ? 'Scoring' : 'Ready'}`, L.evaluating ? 'warn' : '');
    setPill('stCam', `📷 Camera: ${L.camActive ? 'Active' : 'Inactive'}`, L.camActive ? 'on' : 'red');
    setPill('stPers', `👤 Person: ${L.personState.personCount}`, L.personState.confirmedState === 'ONE_PERSON' ? 'on' : 'red');
    setPill('stWarn', `🛡 Monitoring: ${L.anomalyState.anomalyLevel}`, L.anomalyState.anomalyLevel === 'Normal' ? 'on' : 'warn');
  }

  function setTranscriptDisplay(text) {
    const L = v3.live;
    L.liveTranscriptText = text || '';
    const box = byId('v3TranscriptBox');
    if (!box) return;
    if (L.liveTranscriptText) {
      box.textContent = L.liveTranscriptText;
      box.style.color = 'var(--t)';
      box.scrollTop = box.scrollHeight;
    } else {
      box.textContent = L.micMuted
        ? 'Microphone muted — click Unmute to continue speaking.'
        : 'Listening continuously — speak naturally and pause when finished…';
      box.style.color = 'var(--m)';
    }
  }

  function updateLiveInterviewDom() {
    const L = v3.live;
    const cq = L.currentQuestion;
    const stageWrap = byId('v3StageWrap');
    if (!stageWrap) {
      renderLiveInterviewWorkspace(byId('uMain'));
      return;
    }
    stageWrap.innerHTML = `
      <span class="v3-pill blue" id="v3RoundBadge">${escHtml(L.roundLabel || cq?.roundLabel || 'Warm-Up')}</span>
      <span class="v3-pill" id="v3StagePill">${escHtml(L.state)}</span>
      ${cq ? `<span class="v3-pill on">Q ${L.questionIndex}/${L.maxQuestions} · ${escHtml(cq.difficulty)}</span>` : `<span class="v3-pill">Icebreaker ${L.warmupStep || 1}/${L.warmupTotal || 3}</span>`}
      ${cq && cq.recoveryStep > 0 ? `<span class="v3-pill warn">Recovery ${cq.recoveryStep}/${cq.maxRecoveryAttempts}</span>` : ''}
    `;
    const ph = byId('v3PromptHeader');
    if (ph) {
      ph.innerHTML = `
        <small style="color:var(--a2);font:11px var(--mono)">CURRENT PROMPT ${cq ? '· ' + escHtml(cq.topic.toUpperCase()) : ''}</small>
        ${cq ? `<small style="color:var(--m);font:11px var(--mono)">Skill: ${escHtml(cq.skillTarget)}</small>` : ''}
      `;
    }
    if (byId('v3PromptBox')) byId('v3PromptBox').textContent = L.charlieMessage || 'Connecting to Charlie…';
    const hw = byId('v3HintsWrap');
    if (hw) {
      hw.innerHTML = cq && (cq.hintsGiven?.length || cq.scenariosAsked?.length) ? `
        <div class="gap-card" style="border-color:#92400e">
          <small style="color:var(--w);font:11px var(--mono)">ADAPTIVE HINTS &amp; SCENARIOS TRAIL</small>
          ${(cq.hintsGiven || []).map((h, i) => `<div style="font-size:12px;margin-top:4px;color:#fde68a">💡 Hint ${i + 1}: ${escHtml(h)}</div>`).join('')}
          ${(cq.scenariosAsked || []).map((s, i) => `<div style="font-size:12px;margin-top:4px;color:#93c5fd">🧪 Scenario ${i + 1}: ${escHtml(s)}</div>`).join('')}
        </div>` : '';
    }
    const cf = byId('v3ChatFeed');
    if (cf) {
      cf.innerHTML = L.conversationLog.map(m => `
        <div class="v3-msg ${m.speaker === 'CHARLIE' ? 'charlie' : 'user'}">
          <div style="font:10px var(--mono);color:${m.speaker === 'CHARLIE' ? '#60a5fa' : '#34d399'};margin-bottom:2px">${escHtml(m.speaker)} · ${escHtml(m.state || '')}</div>
          <div>${escHtml(m.text)}</div>
        </div>
      `).join('');
      cf.scrollTop = cf.scrollHeight;
    }
    const le = byId('v3LastEvalWrap');
    if (le) {
      le.innerHTML = L.lastEvaluation ? `
        <div class="gap-card" style="border-color:#1f5c49">
          <small style="color:var(--g);font:11px var(--mono)">LAST TURN EVALUATION · ${L.lastEvaluation.overallTurnScore}/100</small>
          <div style="font-size:12px;margin-top:4px;color:var(--t)"><b>Tip:</b> ${escHtml(L.lastEvaluation.tip || '')}</div>
        </div>` : '';
    }
    if (byId('v3DevLat1')) byId('v3DevLat1').textContent = `Capture: ${L.latencies.captureMs}ms · VAD (${L.latencies.vadEngine}): ${L.latencies.vadMs}ms · STT (${L.latencies.sttDevice}): ${L.latencies.sttMs}ms`;
    if (byId('v3DevLat2')) byId('v3DevLat2').textContent = `LLM Eval: ${L.latencies.llmMs}ms · YOLO Vision: ${L.latencies.visionMs}ms · Total Turn: ${L.latencies.totalMs}ms`;
    updateStatusPillsOnly();
  }

  function speakCharlieV3(text) {
    if (!text) return;
    if (v3.live.charlieMuted || !window.speechSynthesis) return;
    if (v3.live.ttsKeepAlive) {
      clearInterval(v3.live.ttsKeepAlive);
      v3.live.ttsKeepAlive = null;
    }
    v3.live.charlieSpeaking = true;
    v3.live.charlieSpokeStartTs = performance.now();
    v3.live.bargeInFrames = 0;
    document.body.dataset.s = 'SPEAKING';
    updateStatusPillsOnly();
    v3.live.ttsKeepAlive = setInterval(() => {
      if (!v3.live.charlieSpeaking) {
        clearInterval(v3.live.ttsKeepAlive);
        v3.live.ttsKeepAlive = null;
        return;
      }
      try {
        if (window.speechSynthesis && speechSynthesis.paused) speechSynthesis.resume();
      } catch (_) {}
    }, 4000);
    speakWithModulation(text, curMod, () => {
      if (v3.live.ttsKeepAlive) {
        clearInterval(v3.live.ttsKeepAlive);
        v3.live.ttsKeepAlive = null;
      }
      v3.live.charlieSpeaking = false;
      v3.live.bargeInFrames = 0;
      document.body.dataset.s = v3.live.speechActive ? 'LISTENING' : 'STANDBY';
      updateStatusPillsOnly();
    });
  }

  function interruptCharlieForUserSpeech(now) {
    const L = v3.live;
    if (!L.charlieSpeaking) return;
    if (L.ttsKeepAlive) {
      clearInterval(L.ttsKeepAlive);
      L.ttsKeepAlive = null;
    }
    if (typeof window.stopCharlieTts === 'function') window.stopCharlieTts();
    else if (window.speechSynthesis) speechSynthesis.cancel();
    L.charlieSpeaking = false;
    L.bargeInFrames = 0;
    L.speechActive = true;
    if (!L.speechStartedTs) L.speechStartedTs = now;
    L.lastSpeechTs = now;
    document.body.dataset.s = 'LISTENING';
    updateStatusPillsOnly();
  }

  async function startLiveAdaptiveSession() {
    if (typeof window.warmupTtsEngine === 'function') window.warmupTtsEngine();
    const L = v3.live;
    L.active = true;
    L.sessionId = 'int_' + Date.now() + '_' + Math.random().toString(36).slice(2, 6);
    L.startedAtMs = Date.now();
    L.micMuted = false;
    L.pcmAllChunks = [];
    L.pcmPendingChunks = [];
    L.srFinal = '';
    L.srInterim = '';
    L.whisperLiveText = '';
    L.liveTranscriptText = '';
    L.noiseFloorRms = 0.004;
    L.bargeInFrames = 0;
    L.speechStartedTs = 0;
    L.lastEvaluation = null;
    L.personState = { personCount: 0, confirmedState: 'IDLE', trackingIds: [], boxes: [], statusMessage: 'Initializing camera…' };
    L.objectState = { objects: [], newAlerts: [] };
    L.anomalyState = { anomalyLevel: 'Normal', warnings: [], events: [] };

    renderLiveInterviewWorkspace(byId('uMain'));
    startV3CanvasAnimation();

    L.aiThinking = true;
    updateStatusPillsOnly();

    const startRes = await apiJson('/api/adaptive/start', {
      method: 'POST',
      timeoutMs: 30000,
      body: JSON.stringify({
        sessionId: L.sessionId,
        userId: window.currentAuth?.id || 'usr_candidate',
        candidateName: window.currentAuth?.name || 'Candidate',
        candidateEmail: window.currentAuth?.email || 'candidate@charlie.local',
        role: L.role,
        difficulty: L.difficulty,
        interviewFocus: L.interviewFocus,
        maxQuestions: L.maxQuestions,
        questionsPerRound: L.questionsPerRound,
        warmupCount: L.warmupCount,
        maxRecoveryAttempts: L.maxRecoveryAttempts,
        silenceThresholdMs: L.silenceThresholdMs,
        monitoringConsent: L.monitoringConsent,
        modulation: `${curMod.name} (${curMod.gender})`,
        resumeData: v3.resumeData || {},
        jdData: v3.jdData || {},
        jdList: v3.jdList || [],
        matchData: v3.matchData || {},
        portfolioData: v3.user || {},
      }),
    });

    L.aiThinking = false;
    if (!startRes?.ok) {
      toast(startRes?.error || 'Failed to start adaptive interview backend — ensure python server.py is running');
      await cleanupLiveDevices();
      L.active = false;
      renderInterviewView(byId('uMain'));
      return;
    }

    L.state = startRes.state;
    L.currentRound = startRes.currentRound ?? 0;
    L.roundLabel = startRes.roundLabel || 'Warm-Up';
    L.warmupStep = startRes.warmupStep || 1;
    L.warmupTotal = startRes.warmupTotal || L.warmupCount || 3;
    L.questionIndex = startRes.questionIndex || 0;
    L.currentQuestion = startRes.currentQuestion || null;
    L.charlieMessage = startRes.charlieMessage || '';
    L.conversationLog = startRes.conversationLog || [];

    if (byId('end')) byId('end').classList.remove('hidden');
    if (byId('dot')) byId('dot').className = 'on';
    updateLiveInterviewDom();
    speakCharlieV3(L.charlieMessage);

    L.timerHandle = setInterval(() => {
      const clk = byId('v3LiveClock');
      if (clk) clk.textContent = '⏱ ' + formatDuration((Date.now() - L.startedAtMs) / 1000);
    }, 500);

    await startAudioCapturePipeline();
    await startCameraAndYoloLoop();
  }

  async function startAudioCapturePipeline() {
    const L = v3.live;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
      L.micStream = stream;
      L.audioCtx = new (window.AudioContext || window.webkitAudioContext)();
      L.audioSrc = L.audioCtx.createMediaStreamSource(stream);
      L.analyser = L.audioCtx.createAnalyser();
      L.analyser.fftSize = 512;
      L.timeBuf = new Uint8Array(L.analyser.fftSize);
      L.audioSrc.connect(L.analyser);

      L.procNode = L.audioCtx.createScriptProcessor(4096, 1, 1);
      const zeroGain = L.audioCtx.createGain();
      zeroGain.gain.value = 0;

      const inRate = L.audioCtx.sampleRate || 48000;
      // 31-32ms sub-frame VAD energy analysis (512 samples @ 16kHz = 32ms) + instant live word display
      const getWhisperPrompt = () => {
        const sk = (v3.resumeData?.technicalSkills || v3.matchData?.matchingSkills || []).slice(0, 10).join(', ');
        const topic = L.currentQuestion?.topic || L.role;
        return `Technical interview for ${L.role} on ${topic}. Terms: ${sk}`;
      };

      L.procNode.onaudioprocess = e => {
        if (!L.active || L.micMuted) return;
        const tCap = performance.now();
        const ch = e.inputBuffer.getChannelData(0);
        const s16 = downsampleTo16k(new Float32Array(ch), inRate);

        const now = performance.now();
        // Process in 512-sample (~32ms) windows with adaptive noise floor for reliable 2.0s silence detection
        let frameVoiced = false;
        let maxWinRms = 0;
        const win = 512;
        const voiceThresh = Math.max(0.0075, (L.noiseFloorRms || 0.004) * 2.4);
        for (let off = 0; off < s16.length; off += win) {
          const end = Math.min(s16.length, off + win);
          let sumSq = 0;
          for (let i = off; i < end; i++) sumSq += s16[i] * s16[i];
          const wRms = Math.sqrt(sumSq / Math.max(1, end - off));
          if (wRms > maxWinRms) maxWinRms = wRms;
          if (wRms > voiceThresh) frameVoiced = true;
          else if (!L.charlieSpeaking) L.noiseFloorRms = 0.96 * (L.noiseFloorRms || 0.004) + 0.04 * Math.min(wRms, 0.02);
        }

        // Barge-in ONLY on sustained loud user voice over CHARLIE's TTS
        if (L.charlieSpeaking) {
          if ((now - L.charlieSpokeStartTs) > 550 && maxWinRms > Math.max(0.045, voiceThresh * 3.5)) {
            L.bargeInFrames += 1;
            if (L.bargeInFrames >= 3) {
              interruptCharlieForUserSpeech(now);
            }
          } else {
            L.bargeInFrames = 0;
            return;
          }
          if (L.charlieSpeaking) return;
        }

        if (frameVoiced) {
          if (!L.speechActive) {
            L.speechActive = true;
            if (!L.speechStartedTs) L.speechStartedTs = now;
            document.body.dataset.s = 'LISTENING';
            updateStatusPillsOnly();
          }
          L.lastSpeechTs = now;
        } else if (L.speechActive && (now - L.lastSpeechTs) > 900) {
          L.speechActive = false;
          document.body.dataset.s = L.charlieSpeaking ? 'SPEAKING' : 'STANDBY';
          updateStatusPillsOnly();
        }

        L.pcmAllChunks.push(s16);
        L.pcmPendingChunks.push(s16);
        L.latencies.captureMs = Math.max(1, Math.round(performance.now() - tCap));

        // Automatic 2.0-second silence processing after speech ends
        if (
          L.autoSubmitOnSilence &&
          L.speechStartedTs > 0 &&
          (now - L.speechStartedTs) > 700 &&
          (now - L.lastSpeechTs) >= L.silenceThresholdMs &&
          !L.aiThinking &&
          !L.evaluating
        ) {
          L.speechStartedTs = 0;
          L.speechActive = false;
          submitLiveTurn('answer');
        }
      };

      L.audioSrc.connect(L.procNode);
      L.procNode.connect(zeroGain);
      zeroGain.connect(L.audioCtx.destination);

      // Fast non-blocking sliding-window faster-whisper streaming (every 1.2s)
      L.partialTimer = setInterval(async () => {
        if (!L.active || !L.whisperAvailable || L.partialBusy || L.micMuted || L.evaluating || L.aiThinking || L.charlieSpeaking) return;
        if (!L.pcmPendingChunks.length) return;
        const samples = mergeFloat32(L.pcmPendingChunks);
        if (samples.length < 6400) return; // < 0.4s
        L.pcmPendingChunks = [];

        L.partialBusy = true;
        L.transcribing = true;
        updateStatusPillsOnly();

        const wavB64 = encodeWavBase64(samples, 16000);
        const sttRes = await apiJson('/api/speech/transcribe', {
          method: 'POST',
          body: JSON.stringify({
            sessionId: L.sessionId,
            audioBase64: wavB64,
            isPartial: true,
            appendToBuffer: true,
            initialPrompt: getWhisperPrompt(),
          }),
        });

        L.transcribing = false;
        L.partialBusy = false;
        updateStatusPillsOnly();

        if (sttRes?.ok) {
          L.whisperAvailable = true;
          L.whisperError = '';
          L.latencies.vadMs = sttRes.vadMs ?? L.latencies.vadMs;
          L.latencies.vadEngine = sttRes.vadEngine || L.latencies.vadEngine;
          L.latencies.sttMs = sttRes.sttMs ?? L.latencies.sttMs;
          L.latencies.sttDevice = `${sttRes.device || 'cpu'}/${sttRes.computeType || 'int8'}`;
          L.sttSource = `faster-whisper (${sttRes.model || 'base.en'} · ${sttRes.device})`;
          const badge = byId('v3SttSrc');
          if (badge) {
            badge.textContent = `🎙 faster-whisper (active · ${sttRes.device})`;
            badge.className = 'v3-pill on';
          }
          if (sttRes.text) {
            L.whisperLiveText = sttRes.text.trim();
            setTranscriptDisplay(L.whisperLiveText);
          }
        } else if (sttRes && sttRes.ok === false) {
          L.whisperAvailable = false;
          L.whisperError = sttRes.error || 'faster-whisper failed to load';
          L.sttSource = 'Web Speech fallback';
          const badge = byId('v3SttSrc');
          if (badge) {
            badge.textContent = '⚠ faster-whisper fallback';
            badge.className = 'v3-pill warn';
          }
          const devSt = byId('v3DevSpeechStatus');
          if (devSt) {
            devSt.textContent = `Speech Status: ${L.whisperError} (using browser fallback)`;
            devSt.style.color = 'var(--w)';
          }
        }
      }, 1200);

      // Parallel Web Speech API for instant word-by-word display before Whisper emits + fallback
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (SR) {
        const spawnSR = () => {
          if (!L.active) return;
          const r = new SR();
          L.srObj = r;
          r.lang = 'en-US';
          r.continuous = true;
          r.interimResults = true;
          r.onresult = ev => {
            if (L.micMuted || L.charlieSpeaking) return;
            let interim = '';
            let fin = '';
            for (let i = ev.resultIndex; i < ev.results.length; i++) {
              const txt = (ev.results[i][0]?.transcript || '').trim();
              if (ev.results[i].isFinal) fin += (fin ? ' ' : '') + txt;
              else interim += (interim ? ' ' : '') + txt;
            }
            if (fin || interim) {
              L.lastSpeechTs = performance.now();
              if (!L.speechStartedTs) L.speechStartedTs = L.lastSpeechTs;
            }
            if (fin) L.srFinal = (L.srFinal + ' ' + fin).trim();
            L.srInterim = interim;
            const srCombined = (L.srFinal + ' ' + L.srInterim).trim();
            if (srCombined && (!L.whisperAvailable || !L.whisperLiveText)) {
              setTranscriptDisplay(srCombined);
            }
          };
          r.onend = () => {
            if (L.active) setTimeout(spawnSR, 120);
          };
          try {
            r.start();
          } catch (_) {}
        };
        spawnSR();
      }
    } catch (err) {
      toast('Microphone permission required for hands-free interview speech.');
    }
  }

  async function submitLiveTurn(action) {
    const L = v3.live;
    if (!L.active || L.aiThinking || L.evaluating) return;
    if (typeof window.stopCharlieTts === 'function') window.stopCharlieTts();
    else if (window.speechSynthesis) speechSynthesis.cancel();
    L.charlieSpeaking = false;

    const tTurnStart = performance.now();
    let finalText = (L.liveTranscriptText || '').trim();
    const rawSttText = (L.srFinal + ' ' + L.srInterim).trim() || finalText;

    // Finalize captured audio with high-accuracy faster-whisper before sending to llama3.2
    if (action === 'answer' && L.whisperAvailable && (L.pcmAllChunks.length || L.pcmPendingChunks.length)) {
      const fullSamples = L.pcmPendingChunks.length ? mergeFloat32(L.pcmPendingChunks) : mergeFloat32(L.pcmAllChunks);
      const useAppend = Boolean(L.pcmPendingChunks.length);
      L.pcmPendingChunks = [];
      if (fullSamples.length >= 2400) {
        L.transcribing = true;
        updateStatusPillsOnly();
        const sk = (v3.resumeData?.technicalSkills || v3.matchData?.matchingSkills || []).slice(0, 10).join(', ');
        const sttRes = await apiJson('/api/speech/transcribe', {
          method: 'POST',
          body: JSON.stringify({
            sessionId: L.sessionId,
            audioBase64: encodeWavBase64(fullSamples, 16000),
            isPartial: false,
            appendToBuffer: useAppend,
            initialPrompt: `Technical interview for ${L.role}. Terms: ${sk}`,
          }),
        });
        L.transcribing = false;
        if (sttRes?.ok && sttRes.text) {
          finalText = sttRes.text.trim();
          setTranscriptDisplay(finalText);
          L.latencies.vadMs = sttRes.vadMs ?? L.latencies.vadMs;
          L.latencies.vadEngine = sttRes.vadEngine || L.latencies.vadEngine;
          L.latencies.sttMs = sttRes.sttMs ?? L.latencies.sttMs;
        } else if (sttRes && sttRes.ok === false) {
          L.whisperAvailable = false;
          L.whisperError = sttRes.error || 'faster-whisper unavailable';
        }
      }
    }

    if (action === 'answer' && !finalText) {
      finalText = (L.srFinal + ' ' + L.srInterim).trim();
    }

    // Ignore spurious silence/noise triggers with zero transcribed words
    if (action === 'answer' && !finalText) {
      L.pcmAllChunks = [];
      L.pcmPendingChunks = [];
      L.srFinal = '';
      L.srInterim = '';
      apiJson('/api/speech/clear', { method: 'POST', body: JSON.stringify({ sessionId: L.sessionId }) });
      document.body.dataset.s = 'STANDBY';
      updateStatusPillsOnly();
      return;
    }

    L.aiThinking = true;
    L.evaluating = action === 'answer';
    document.body.dataset.s = 'THINKING';
    updateStatusPillsOnly();

    const elapsedSec = L.startedAtMs ? Math.max(1, Math.round((Date.now() - L.startedAtMs) / 1000)) : 1;
    const turnRes = await apiJson('/api/adaptive/turn', {
      method: 'POST',
      timeoutMs: 90000,
      body: JSON.stringify({
        sessionId: L.sessionId,
        action,
        transcript: finalText,
        rawSttTranscript: rawSttText,
        vadMs: L.latencies.vadMs,
        sttMs: L.latencies.sttMs,
        durationSec: elapsedSec,
        interviewFocus: L.interviewFocus,
        modulation: `${curMod.name} (${curMod.gender})`,
      }),
    });

    L.aiThinking = false;
    L.evaluating = false;

    if (!turnRes?.ok) {
      document.body.dataset.s = 'STANDBY';
      updateStatusPillsOnly();
      toast(turnRes?.error || 'Could not process turn');
      return;
    }

    L.latencies.llmMs = turnRes.llmLatencyMs || 0;
    L.latencies.totalMs = Math.round(performance.now() - tTurnStart);

    L.pcmAllChunks = [];
    L.pcmPendingChunks = [];
    L.srFinal = '';
    L.srInterim = '';
    L.whisperLiveText = '';
    L.liveTranscriptText = '';
    L.speechStartedTs = 0;
    apiJson('/api/speech/clear', { method: 'POST', body: JSON.stringify({ sessionId: L.sessionId }) });
    setTranscriptDisplay('');

    L.state = turnRes.state;
    L.currentRound = turnRes.currentRound ?? L.currentRound;
    L.roundLabel = turnRes.roundLabel || L.roundLabel;
    L.warmupStep = turnRes.warmupStep ?? L.warmupStep;
    L.warmupTotal = turnRes.warmupTotal ?? L.warmupTotal;
    L.questionIndex = turnRes.questionIndex ?? L.questionIndex;
    L.currentQuestion = turnRes.currentQuestion || null;
    L.lastEvaluation = turnRes.lastEvaluation || L.lastEvaluation;
    L.charlieMessage = turnRes.charlieMessage || '';
    L.conversationLog = turnRes.conversationLog || L.conversationLog;

    if (turnRes.state === 'COMPLETED' && turnRes.finalReport) {
      const fr = turnRes.finalReport;
      upsertLocalInterviewRecord({
        id: fr.sessionId || L.sessionId,
        userId: window.currentAuth?.id || fr.userId,
        role: fr.role,
        status: fr.status,
        startedAt: fr.startedAt || new Date(L.startedAtMs).toISOString(),
        endedAt: fr.endedAt || new Date().toISOString(),
        durationSec: fr.durationSec || elapsedSec,
        questionsAsked: fr.questionsAsked || 0,
        overallScore: fr.overallScore || 0,
        rounds: fr.rounds || {},
        evaluation: fr.evaluation || {},
        transcripts: fr.transcripts || [],
      });
      speakCharlieV3(L.charlieMessage);
      await cleanupLiveDevices(true);
      L.active = false;
      v3.selectedReport = fr;
      await refreshUserData();
      const g = computeGradeInfo(fr.overallScore || 0);
      toast(`✓ Interview Complete — Grade ${g.grade} (${fr.overallScore}/100)`);
      setActiveNav('reports');
      return;
    }

    updateLiveInterviewDom();
    speakCharlieV3(L.charlieMessage);
  }

  async function startCameraAndYoloLoop() {
    const L = v3.live;
    if (!L.monitoringConsent) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ video: { width: { ideal: 640 }, height: { ideal: 480 } }, audio: false });
      L.camStream = stream;
      L.camActive = true;

      const vTrack = stream.getVideoTracks()[0];
      if (vTrack) {
        vTrack.onended = () => {
          L.camActive = false;
          updateStatusPillsOnly();
          apiJson('/api/vision/event', {
            method: 'POST',
            body: JSON.stringify({
              sessionId: L.sessionId,
              eventType: 'camera_disconnected',
              message: 'Webcam track ended or disconnected during interview.',
            }),
          });
        };
      }

      const vid = byId('v3Vid');
      if (vid) {
        vid.srcObject = stream;
        vid.play().catch(() => {});
      }
      updateStatusPillsOnly();

      const snapCanvas = document.createElement('canvas');
      snapCanvas.width = 480;
      snapCanvas.height = 360;
      const snapCtx = snapCanvas.getContext('2d');

      L.visionTimer = setInterval(async () => {
        if (!L.active || L.visionBusy || !L.camActive) return;
        const vEl = byId('v3Vid');
        if (!vEl || vEl.readyState < 2) return;

        L.visionBusy = true;
        snapCtx.drawImage(vEl, 0, 0, 480, 360);
        const frameB64 = snapCanvas.toDataURL('image/jpeg', 0.65);
        const res = await apiJson('/api/vision/analyze-frame', {
          method: 'POST',
          body: JSON.stringify({
            sessionId: L.sessionId,
            frameBase64: frameB64,
            conf: L.yoloConf,
            allowPrimaryLaptop: L.allowPrimaryLaptop,
          }),
        });
        L.visionBusy = false;

        if (!L.active) return;
        if (!res?.ok) {
          L.visionAvailable = false;
          if (byId('v3PersonMsg')) byId('v3PersonMsg').textContent = res?.error || 'YOLO backend unavailable — webcam preview active.';
          if (res && res.available === false && L.visionTimer) {
            clearInterval(L.visionTimer);
            L.visionTimer = null;
          }
          return;
        }

        L.visionAvailable = true;
        L.latencies.visionMs = res.visionMs || 0;
        L.personState = res.person || L.personState;
        L.objectState = res.objects || L.objectState;
        L.anomalyState = res.anomaly || L.anomalyState;

        drawYoloOverlay();
        updateStatusPillsOnly();

        if (byId('v3PersonMsg')) byId('v3PersonMsg').textContent = L.personState.statusMessage;
        if (byId('v3TrackIds')) {
          byId('v3TrackIds').textContent = `Count: ${L.personState.personCount} · Track IDs: ${L.personState.trackingIds?.length ? L.personState.trackingIds.join(', ') : '—'}`;
        }
        if (byId('v3ObjMsg')) {
          byId('v3ObjMsg').textContent = L.objectState.objects?.length
            ? L.objectState.objects.map(o => `${o.category} (${Math.round(o.confidence * 100)}%)`).join(', ')
            : 'No secondary devices detected';
        }
        if (byId('v3AnomMsg')) {
          byId('v3AnomMsg').textContent = `Anomaly Level: ${L.anomalyState.anomalyLevel} · Events: ${(L.anomalyState.events || []).length}`;
        }
        const yb = byId('v3YoloBadge');
        if (yb) {
          const st = L.personState.confirmedState;
          yb.textContent = st === 'ONE_PERSON' ? '✓ 1 Person' : st === 'MULTIPLE_PEOPLE' ? '⚠ Multiple People' : '⚠ No Person';
          yb.style.color = st === 'ONE_PERSON' ? 'var(--g)' : 'var(--w)';
        }
      }, 950);
    } catch (_) {
      L.camActive = false;
      updateStatusPillsOnly();
      apiJson('/api/vision/event', {
        method: 'POST',
        body: JSON.stringify({
          sessionId: L.sessionId,
          eventType: 'monitoring_interruption',
          message: 'Candidate denied or lacked webcam access.',
        }),
      });
    }
  }

  function drawYoloOverlay() {
    const c = byId('v3YoloBox');
    if (!c) return;
    const W = c.clientWidth || 400;
    const H = c.clientHeight || 250;
    if (c.width !== W || c.height !== H) {
      c.width = W;
      c.height = H;
    }
    const ctx = c.getContext('2d');
    ctx.clearRect(0, 0, W, H);

    // Mirror X coordinates to match scaleX(-1) webcam preview
    const drawBox = (bbox, label, color) => {
      if (!bbox || bbox.length !== 4) return;
      const [nx1, ny1, nx2, ny2] = bbox;
      const x1 = (1 - nx2) * W;
      const x2 = (1 - nx1) * W;
      const y1 = ny1 * H;
      const y2 = ny2 * H;
      ctx.strokeStyle = color;
      ctx.lineWidth = 2;
      ctx.strokeRect(x1, y1, Math.max(4, x2 - x1), Math.max(4, y2 - y1));
      ctx.fillStyle = color;
      ctx.font = '11px "Share Tech Mono"';
      ctx.fillText(label, x1 + 4, Math.max(14, y1 - 4));
    };

    (v3.live.personState.boxes || []).forEach(b => {
      const lbl = `${b.label}${b.trackId >= 0 ? ' #' + b.trackId : ''} ${Math.round((b.confidence || 0) * 100)}%`;
      const col = v3.live.personState.confirmedState === 'MULTIPLE_PEOPLE' ? '#f59e0b' : '#34d399';
      drawBox(b.bboxNorm, lbl, col);
    });

    (v3.live.objectState.objects || []).forEach(o => {
      drawBox(o.bboxNorm, `⚠ ${o.category} ${Math.round((o.confidence || 0) * 100)}%`, '#ef4444');
    });
  }

  function startV3CanvasAnimation() {
    if (v3.live.animHandle) cancelAnimationFrame(v3.live.animHandle);
    const tick = () => {
      if (!v3.live.active) return;
      const L = v3.live;
      L.orbPhase += 0.035;

      // Measure mic amplitude
      let ampNow = 0;
      if (L.analyser && L.timeBuf && !L.micMuted) {
        L.analyser.getByteTimeDomainData(L.timeBuf);
        let s = 0;
        for (const v of L.timeBuf) s += ((v - 128) / 128) ** 2;
        ampNow = Math.min(1, Math.sqrt(s / L.timeBuf.length) * 3.5);
      }

      const modeColor = L.charlieSpeaking ? '#38bdf8' : L.speechActive ? '#34d399' : L.aiThinking ? '#a78bfa' : '#60a5fa';
      const targetEnv = L.charlieSpeaking
        ? 0.4 + 0.55 * Math.abs(Math.sin(L.orbPhase * 3.2))
        : L.speechActive
        ? 0.15 + ampNow * 0.85
        : L.aiThinking
        ? 0.28
        : 0.08;
      L.orbEnv += (targetEnv - L.orbEnv) * 0.22;

      // Draw circular animated avatar
      const oc = byId('v3Orb');
      if (oc) {
        const W = (oc.width = oc.clientWidth || 420);
        const H = (oc.height = oc.clientHeight || 210);
        const ctx = oc.getContext('2d');
        const cx = W / 2;
        const cy = H / 2;
        const R = Math.min(W, H) * 0.23;
        ctx.clearRect(0, 0, W, H);
        [1.45, 1.85, 2.25].forEach(m => {
          ctx.strokeStyle = modeColor + '28';
          ctx.lineWidth = 1;
          ctx.beginPath();
          ctx.arc(cx, cy, R * m, 0, Math.PI * 2);
          ctx.stroke();
        });
        ctx.beginPath();
        for (let i = 0; i <= 72; i++) {
          const t = (Math.PI * 2 * i) / 72;
          const wob = Math.sin(t * 3 + L.orbPhase * 2) * 0.5 + Math.cos(t * 5 - L.orbPhase * 2.6) * 0.35;
          const rad = R * (1 + L.orbEnv * 0.24 * wob);
          const x = cx + rad * Math.cos(t);
          const y = cy + rad * Math.sin(t);
          i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
        }
        ctx.closePath();
        ctx.fillStyle = modeColor + '2e';
        ctx.fill();
        ctx.strokeStyle = modeColor;
        ctx.lineWidth = 2.8;
        ctx.shadowColor = modeColor;
        ctx.shadowBlur = 16;
        ctx.stroke();
        ctx.shadowBlur = 0;

        if (L.aiThinking) {
          ctx.strokeStyle = '#f59e0b';
          ctx.lineWidth = 3;
          for (let i = 0; i < 3; i++) {
            const a = ((L.orbPhase * 120 + i * 120) % 360) * (Math.PI / 180);
            ctx.beginPath();
            ctx.arc(cx, cy, R * 1.48, a, a + 1.05);
            ctx.stroke();
          }
        }

        ctx.textAlign = 'center';
        ctx.fillStyle = '#fff';
        ctx.font = '700 16px Rajdhani';
        ctx.fillText('CHARLIE', cx, cy - 2);
        ctx.fillStyle = modeColor;
        ctx.font = '10px "Share Tech Mono"';
        const sub = L.charlieSpeaking ? 'SPEAKING' : L.speechActive ? 'LISTENING' : L.aiThinking ? 'THINKING' : 'STANDBY';
        ctx.fillText(sub, cx, cy + 13);
      }

      // Draw live waveform
      const wc = byId('v3Wave');
      if (wc) {
        const wv = L.speechActive ? Math.max(0.08, ampNow) : L.charlieSpeaking ? 0.2 + 0.45 * Math.abs(Math.sin(L.orbPhase * 3)) : 0.04;
        L.waveHist.push(Math.min(1, wv));
        L.waveHist.shift();
        const W = (wc.width = wc.clientWidth || 700);
        const H = (wc.height = wc.clientHeight || 54);
        const ctx = wc.getContext('2d');
        ctx.clearRect(0, 0, W, H);
        ctx.fillStyle = modeColor;
        const step = W / L.waveHist.length;
        L.waveHist.forEach((v, i) => {
          const bh = Math.max(2, v * (H / 2 - 4));
          ctx.beginPath();
          ctx.roundRect(i * step + step * 0.2, H / 2 - bh, step * 0.55, bh * 2, 3);
          ctx.fill();
        });
      }

      v3.live.animHandle = requestAnimationFrame(tick);
    };
    v3.live.animHandle = requestAnimationFrame(tick);
  }

  async function cleanupLiveDevices(keepSpeech = false) {
    const L = v3.live;
    if (L.ttsKeepAlive) {
      clearInterval(L.ttsKeepAlive);
      L.ttsKeepAlive = null;
    }
    if (L.animHandle) {
      cancelAnimationFrame(L.animHandle);
      L.animHandle = null;
    }
    if (L.timerHandle) {
      clearInterval(L.timerHandle);
      L.timerHandle = null;
    }
    if (L.partialTimer) {
      clearInterval(L.partialTimer);
      L.partialTimer = null;
    }
    if (L.visionTimer) {
      clearInterval(L.visionTimer);
      L.visionTimer = null;
    }
    if (L.srObj) {
      try {
        L.srObj.onend = null;
        L.srObj.stop();
      } catch (_) {}
      L.srObj = null;
    }
    if (L.procNode) {
      try {
        L.procNode.disconnect();
      } catch (_) {}
      L.procNode = null;
    }
    if (L.audioSrc) {
      try {
        L.audioSrc.disconnect();
      } catch (_) {}
      L.audioSrc = null;
    }
    if (L.audioCtx) {
      L.audioCtx.close().catch(() => {});
      L.audioCtx = null;
    }
    if (L.micStream) {
      L.micStream.getTracks().forEach(t => t.stop());
      L.micStream = null;
    }
    if (L.camStream) {
      L.camStream.getTracks().forEach(t => t.stop());
      L.camStream = null;
    }
    if (!keepSpeech && window.speechSynthesis) speechSynthesis.cancel();
    L.camActive = false;
    L.speechActive = false;
    if (!keepSpeech) L.charlieSpeaking = false;
    document.body.dataset.s = 'STANDBY';
    if (byId('dot')) byId('dot').className = '';
    if (byId('end')) byId('end').classList.add('hidden');
  }

  async function finishLiveInterview(endedEarly) {
    const L = v3.live;
    if (!L.active || !L.sessionId) return;
    const sid = L.sessionId;
    const elapsedSec = L.startedAtMs ? Math.max(1, Math.round((Date.now() - L.startedAtMs) / 1000)) : 1;

    if (byId('v3PromptBox')) {
      byId('v3PromptBox').textContent = '⏳ Finalizing your session and generating Performance Breakdown…';
    }

    // Flush any pending spoken answer so it gets evaluated before generating the final breakdown
    const pendingSampleCount = L.pcmPendingChunks.reduce((a, c) => a + c.length, 0);
    const hasPendingSpeech = Boolean((L.liveTranscriptText || L.srFinal || '').trim() || pendingSampleCount >= 2400);
    if (endedEarly && hasPendingSpeech && !L.aiThinking && !L.evaluating) {
      toast('Evaluating your response before generating performance breakdown…');
      await submitLiveTurn('answer');
      if (!L.active) return; // already completed on final question!
    }

    await cleanupLiveDevices();
    L.active = false;
    const fin = await apiJson('/api/adaptive/finish', {
      method: 'POST',
      timeoutMs: 90000,
      body: JSON.stringify({
        sessionId: sid,
        endedEarly: Boolean(endedEarly),
        durationSec: elapsedSec,
        interviewFocus: L.interviewFocus,
        modulation: `${curMod.name} (${curMod.gender})`,
      }),
    });
    if (fin?.ok && fin.report) {
      const fr = fin.report;
      upsertLocalInterviewRecord({
        id: fr.sessionId || sid,
        userId: window.currentAuth?.id || fr.userId,
        role: fr.role,
        status: fr.status,
        startedAt: fr.startedAt || new Date(L.startedAtMs).toISOString(),
        endedAt: fr.endedAt || new Date().toISOString(),
        durationSec: fr.durationSec || elapsedSec,
        questionsAsked: fr.questionsAsked || 0,
        overallScore: fr.overallScore || 0,
        rounds: fr.rounds || {},
        evaluation: fr.evaluation || {},
        transcripts: fr.transcripts || [],
      });
      v3.selectedReport = fr;
      await refreshUserData();
      const g = computeGradeInfo(fr.overallScore || 0);
      toast(`✓ Session saved to History — Grade ${g.grade} (${fr.overallScore || 0}/100)`);
      setActiveNav('reports');
    } else {
      await refreshUserData();
      let latest = (v3.interviews || []).find(x => x.id === sid);
      if (!latest) {
        const candTurns = (L.conversationLog || []).filter(m => m.speaker === 'CANDIDATE');
        const estScore = L.lastEvaluation?.overallTurnScore || (candTurns.length ? 65 : 0);
        const g = computeGradeInfo(estScore);
        latest = {
          id: sid,
          sessionId: sid,
          userId: window.currentAuth?.id || 'usr_candidate',
          role: L.role,
          status: 'Incomplete',
          startedAt: new Date(L.startedAtMs).toISOString(),
          endedAt: new Date().toISOString(),
          durationSec: elapsedSec,
          questionsAsked: L.questionIndex || candTurns.length,
          overallScore: estScore,
          grade: g.grade,
          verdict: g.verdict,
          evaluation: {
            technicalKnowledge: L.lastEvaluation?.technicalCorrectness || estScore,
            communication: L.lastEvaluation?.communication || estScore,
            answerRelevance: L.lastEvaluation?.answerRelevance || estScore,
            problemSolving: L.lastEvaluation?.problemSolving || estScore,
            conceptualUnderstanding: L.lastEvaluation?.conceptualUnderstanding || estScore,
            depthOfKnowledge: L.lastEvaluation?.depthOfKnowledge || estScore,
            practicalApplication: L.lastEvaluation?.practicalApplication || estScore,
            overall: estScore,
            grade: g.grade,
            verdict: g.verdict,
            strengths: L.lastEvaluation?.strengths || ['Completed session turns.'],
            weaknesses: L.lastEvaluation?.weaknesses || ['Continue answering additional questions for fuller evaluation.'],
            monitoringEvents: L.anomalyState?.events || [],
          },
          transcripts: candTurns.map((m, idx) => ({
            round: m.state || `Turn ${idx + 1}`,
            charlieQuestion: L.currentQuestion?.originalQuestion || 'Interview prompt',
            userAnswer: m.text,
            rawSttTranscript: m.rawStt || m.text,
            score: estScore,
          })),
        };
        upsertLocalInterviewRecord(latest);
      }
      v3.selectedReport = latest;
      setActiveNav('reports');
    }
  }

  /* ---------------- 6. INTERVIEW HISTORY ---------------- */
  function renderHistoryView(main) {
    const ivs = v3.interviews || [];
    main.innerHTML = `
      <section class="panel v3-card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;flex-wrap:wrap;gap:8px">
          <div>
            <div class="v3-sec-title" style="margin-bottom:2px">MY INTERVIEW HISTORY (${ivs.length})</div>
            <small style="color:var(--m)">Recorded durations, grades, and transcripts saved under your account.</small>
          </div>
          <div style="display:flex;gap:8px">
            <button class="btn" id="histRefreshBtn" style="padding:7px 12px;font-size:12px">↻ Refresh</button>
            <button class="btn pri" id="histStartNewBtn" style="padding:7px 14px;font-size:12px">+ New Interview</button>
          </div>
        </div>
        ${ivs.length ? `
        <div style="overflow:auto">
          <table class="tbl">
            <thead><tr><th>Role</th><th>Status</th><th>Questions</th><th>Duration</th><th>Grade &amp; Score</th><th>Started / Ended</th><th></th></tr></thead>
            <tbody>
              ${ivs.map(iv => {
                const sc = iv.overallScore || 0;
                const gInfo = computeGradeInfo(sc);
                const hasEval = (iv.questionsAsked || 0) > 0 || sc > 0;
                return `
                <tr>
                  <td><b>${escHtml(iv.role)}</b><br><small style="color:var(--m)">${escHtml(iv.modulation || 'CHARLIE')}</small></td>
                  <td><span class="v3-pill ${iv.status === 'Completed' ? 'on' : 'warn'}">${escHtml(iv.status)}</span></td>
                  <td>${iv.questionsAsked || 0}</td>
                  <td style="font-family:var(--mono);color:var(--a2)">⏱ ${formatDuration(iv.durationSec || 0)}</td>
                  <td>${hasEval ? `<span class="v3-pill" style="border-color:${gInfo.color};color:${gInfo.color};margin-right:6px">Grade ${gInfo.grade}</span><b style="color:${gInfo.color}">${sc}/100</b>` : '<span style="color:var(--m)">—</span>'}</td>
                  <td style="font-size:12px;color:var(--m)">${fmtDateTime(iv.startedAt)}${iv.endedAt ? '<br><small>Ended: ' + fmtDateTime(iv.endedAt) + '</small>' : ''}</td>
                  <td><button class="btn pri histRepBtn" data-sid="${escHtml(iv.id)}" style="padding:5px 12px;font-size:12px">View Breakdown ➜</button></td>
                </tr>`;
              }).join('')}
            </tbody>
          </table>
        </div>` : '<p style="color:var(--m)">No interview sessions recorded yet.</p>'}
      </section>
    `;
    byId('histRefreshBtn').onclick = async () => {
      await refreshUserData();
      renderHistoryView(main);
      toast('✓ Interview history refreshed');
    };
    byId('histStartNewBtn').onclick = () => setActiveNav('interview');
    $$('.histRepBtn').forEach(b => {
      b.onclick = () => openReportById(b.dataset.sid);
    });
  }

  async function openReportById(sessionId) {
    const res = await apiJson(`/api/interviews/${encodeURIComponent(sessionId)}`);
    if (res?.interview) {
      v3.selectedReport = res.interview;
    } else {
      v3.selectedReport = (v3.interviews || []).find(x => x.id === sessionId) || null;
    }
    setActiveNav('reports');
  }

  /* ---------------- 7. PERFORMANCE REPORTS & REPLAY ---------------- */
  function renderReportView(main) {
    const rep = v3.selectedReport || (v3.interviews || [])[0] || null;
    if (!rep) {
      main.innerHTML = `
        <section class="panel v3-card">
          <div class="v3-sec-title">PERFORMANCE REPORTS &amp; REPLAY</div>
          <p style="color:var(--m)">Complete an adaptive interview to view detailed technical scoring, question progression, and transcript replay.</p>
          <button class="btn pri" id="repGoIntBtn">▶ Start Interview</button>
        </section>
      `;
      byId('repGoIntBtn').onclick = () => setActiveNav('interview');
      return;
    }

    const ev = rep.evaluation || {};
    const transcripts = rep.transcripts || [];
    const prog = ev.questionProgression || [];
    const monEvents = ev.monitoringEvents || rep.monitoringEvents || [];
    const ov = ev.overall ?? rep.overallScore ?? 0;
    const gInfo = computeGradeInfo(ov);
    const grade = ev.grade || rep.grade || (transcripts.length || ov > 0 ? gInfo.grade : 'N/A');
    const verdict = ev.verdict || rep.verdict || (transcripts.length || ov > 0 ? gInfo.verdict : 'No Evaluated Answers Yet');
    const tech = ev.technicalKnowledge ?? rep.rounds?.technical ?? 0;
    const comm = ev.communication ?? rep.rounds?.nonTechnical ?? 0;
    const rel = ev.answerRelevance ?? rep.rounds?.numerical ?? 0;
    const ps = ev.problemSolving ?? rep.rounds?.coding ?? 0;
    const conc = ev.conceptualUnderstanding ?? ev.confidence ?? 0;
    const depth = ev.depthOfKnowledge ?? tech;
    const pract = ev.practicalApplication ?? ps;

    main.innerHTML = `
      <section class="panel v3-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:14px;flex-wrap:wrap">
          <div style="display:flex;align-items:center;gap:16px;flex-wrap:wrap">
            <div class="ring" style="--rc:${gInfo.color}">
              <svg width="108" height="108" viewBox="0 0 108 108"><circle class="bgc" cx="54" cy="54" r="44"/><circle class="fg" cx="54" cy="54" r="44" style="stroke-dashoffset:${276.5 * (1 - ov / 100)}"/></svg>
              <b>${ov}</b>
            </div>
            <div>
              <div class="v3-sec-title" style="margin-bottom:2px">PERFORMANCE GRADE &amp; INTERVIEW REPLAY</div>
              <h2 style="margin:0;font-size:24px">${escHtml(rep.role)} · <span style="color:${gInfo.color}">Grade ${escHtml(grade)} (${ov}/100)</span></h2>
              <div style="font-size:14px;color:${gInfo.color};font-weight:700;margin-top:2px">${escHtml(verdict)}</div>
              <div style="color:var(--m);font-size:13px;margin-top:3px">
                Status: <b>${escHtml(rep.status)}</b> · Duration: <span style="font-family:var(--mono);color:var(--a2)">⏱ ${formatDuration(rep.durationSec || 0)}</span> · Questions: <b>${rep.questionsAsked || transcripts.length}</b>
              </div>
            </div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="btn" id="repJsonBtn">⬇ Export JSON</button>
            <button class="btn" onclick="window.print()">🖨 Print Report</button>
          </div>
        </div>
      </section>

      <div class="v3-grid-2">
        <section class="panel v3-card">
          <div class="v3-sec-title">INTERVIEW PERFORMANCE BREAKDOWN</div>
          ${bar('Technical Knowledge', tech)}
          ${bar('Communication', comm)}
          ${bar('Answer Relevance', rel)}
          ${bar('Problem Solving', ps)}
          ${bar('Conceptual Understanding', conc)}
          ${bar('Depth of Knowledge', depth)}
          ${bar('Practical Application', pract)}
        </section>

        <section class="panel v3-card" style="display:grid;gap:10px">
          <div class="v3-sec-title">STRENGTHS, GAPS &amp; LEARNING PLAN</div>
          <div><small style="color:var(--g);font:11px var(--mono)">STRONG AREAS</small><ul style="margin:4px 0 0;padding-left:18px;font-size:13px">${(ev.strengths || []).map(s => `<li>${escHtml(s)}</li>`).join('') || '<li style="color:var(--m)">—</li>'}</ul></div>
          <div><small style="color:var(--w);font:11px var(--mono)">WEAK AREAS</small><ul style="margin:4px 0 0;padding-left:18px;font-size:13px">${(ev.weaknesses || []).map(s => `<li>${escHtml(s)}</li>`).join('') || '<li style="color:var(--m)">—</li>'}</ul></div>
          <div><small style="color:var(--a2);font:11px var(--mono)">SKILL GAPS</small><div>${(ev.skillGaps || []).map(s => `<span class="chip-s miss">${escHtml(s)}</span>`).join('') || '<small style="color:var(--g)">None flagged</small>'}</div></div>
          <div><small style="color:var(--a2);font:11px var(--mono)">RECOMMENDED LEARNING &amp; PRACTICE QUESTIONS</small><ul style="margin:4px 0 0;padding-left:18px;font-size:13px">${[...(ev.recommendedLearning || []), ...(ev.suggestedPracticeQuestions || [])].slice(0, 6).map(s => `<li>${escHtml(s)}</li>`).join('')}</ul></div>
        </section>
      </div>

      <section class="panel v3-card">
        <div class="v3-sec-title">QUESTION PROGRESSION &amp; COMPLETE TRANSCRIPT REPLAY (${transcripts.length})</div>
        ${transcripts.length ? transcripts.map((t, i) => {
          const qp = prog[i] || {};
          return `
            <details class="rw-box" style="border-color:var(--b);margin-bottom:8px" ${i === 0 ? 'open' : ''}>
              <summary style="color:var(--a2)">#${i + 1} · ${escHtml(t.round || 'Question')} · Score: ${t.score ?? 0}/100 ${qp.recoverySteps ? `· Recovery Steps: ${qp.recoverySteps}` : ''} ${qp.skipped ? '· [Skipped]' : ''}</summary>
              <div style="margin-top:8px;font-size:13px;display:grid;gap:6px">
                <div><b style="color:var(--a2)">Main Question:</b> ${escHtml(t.charlieQuestion)}</div>
                ${(t.hintsProvided || []).length ? `<div style="color:#fde68a"><b>Hints Provided:</b> ${t.hintsProvided.map(h => escHtml(h)).join(' | ')}</div>` : ''}
                ${(t.scenariosAsked || []).length ? `<div style="color:#93c5fd"><b>Scenarios Asked:</b> ${t.scenariosAsked.map(s => escHtml(s)).join(' | ')}</div>` : ''}
                <div><b>Final Transcript:</b> ${escHtml(t.userAnswer || '[No response]')}</div>
                <div style="color:var(--m);font-size:12px"><b>Raw STT:</b> ${escHtml(t.rawSttTranscript || '—')}</div>
                ${t.tip ? `<div style="color:var(--g);font-size:12px"><b>Coach Feedback:</b> ${escHtml(t.tip)}</div>` : ''}
              </div>
            </details>`;
        }).join('') : '<p style="color:var(--m)">No question transcripts available in this session.</p>'}
      </section>

      <section class="panel v3-card" style="border-color:#2563eb">
        <div class="v3-sec-title">MONITORING EVENTS LOG (SEPARATE FROM TECHNICAL EVALUATION)</div>
        <p style="font-size:12px;color:var(--m);margin:0 0 10px">Webcam anomalies and prohibited-object events are recorded strictly for proctoring transparency and never penalize technical knowledge scores.</p>
        ${monEvents.length ? monEvents.map(evItem => `
          <div class="gap-card" style="margin-bottom:6px;display:flex;justify-content:space-between;align-items:center;gap:10px">
            <div><span class="v3-pill ${evItem.severity === 'Confirmed Event' ? 'red' : 'warn'}">${escHtml(evItem.severity)}</span> <b style="margin-left:6px">${escHtml(evItem.type)}</b> — ${escHtml(evItem.message)}</div>
            <small style="font-family:var(--mono);color:var(--m)">${fmtDateTime(evItem.timestamp)}</small>
          </div>
        `).join('') : '<span class="v3-pill on">✓ Normal · Zero monitoring anomalies recorded</span>'}
      </section>
    `;

    setTimeout(() => $$('#uMain i[data-w]').forEach(i => (i.style.width = i.dataset.w + '%')), 50);
    byId('repJsonBtn').onclick = () => downloadReportJson({
      ...rep,
      id: rep.id || rep.sessionId || 'session',
      candidate: v3.user?.name || 'Candidate',
    });
  }

  /* ---------------- INITIALIZATION & LIFECYCLE ---------------- */
  window.enterCharlieUserV3 = async function () {
    window.v3UserMode = true;
    if (typeof window.warmupTtsEngine === 'function') window.warmupTtsEngine();
    $$('#uSidebar .nav[data-uview]').forEach(btn => {
      btn.onclick = () => {
        if (v3.live.active && btn.dataset.uview !== 'interview') {
          toast('Finish or end the active interview before switching sections');
          return;
        }
        setActiveNav(btn.dataset.uview);
      };
    });
    if (byId('end')) {
      byId('end').onclick = () => finishLiveInterview(true);
    }
    await refreshUserData();
    setActiveNav(v3.view || 'dashboard');
  };

  window.cleanupCharlieUserV3 = async function () {
    await cleanupLiveDevices();
    v3.live.active = false;
    v3.view = 'dashboard';
    window.v3UserMode = false;
  };
})();
