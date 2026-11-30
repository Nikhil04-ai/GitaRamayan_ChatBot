'use strict';

const settings = JSON.parse(document.getElementById('sourceSettings').textContent);
const messagesEl = document.getElementById('messages');
const chatInput = document.getElementById('chatInput');
const sendBtn = document.getElementById('sendBtn');
const cancelBtn = document.getElementById('cancelRequest');
const sidebar = document.getElementById('sidebar');
const sidebarToggle = document.getElementById('sidebarToggle');
const sidebarBackdrop = document.getElementById('sidebarBackdrop');
const sidebarClose = document.getElementById('sidebarClose');
const mainContent = document.getElementById('mainContent');
const verseModal = document.getElementById('verseModal');
const modalClose = document.getElementById('modalClose');
const liveStatus = document.getElementById('liveStatus');
const mobile = window.matchMedia('(max-width: 768px)');
const welcomeTemplate = document.querySelector('.welcome-card').cloneNode(true);
let activeFilter = '';
let previousQuestion = null;
let activeRequest = null;
let verseRequest = null;
let previousFocus = null;
let sourceCounter = 0;

function escHtml(value) {
  return String(value).replace(/&/g, '&amp;').replace(/</g, '&lt;')
    .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

function formatAnswer(text) {
  text = escHtml(text ?? '');
  text = text.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
  text = text.replace(/\*(.*?)\*/g, '<em>$1</em>');
  return text.split(/\n{2,}/).map(p => '<p>' + p.replace(/\n/g, '<br/>') + '</p>').join('');
}

function scrollToBottom() {
  messagesEl.scrollTo({ top: messagesEl.scrollHeight, behavior: 'smooth' });
}

function setLoading(value) {
  sendBtn.disabled = value;
  cancelBtn.hidden = !value;
  liveStatus.textContent = value ? 'Searching the texts...' : '';
  messagesEl.setAttribute('aria-busy', String(value));
}

function setSidebar(open) {
  const mobilePanelOpen = open && mobile.matches;
  const modalOpen = verseModal.classList.contains('open');
  const restoreFocus = !open && sidebar.contains(document.activeElement);
  sidebar.classList.toggle('collapsed', !open);
  sidebar.inert = !open || modalOpen;
  sidebarToggle.setAttribute('aria-expanded', String(open));
  sidebarBackdrop.hidden = !mobilePanelOpen;
  sidebarBackdrop.inert = modalOpen;
  mainContent.inert = mobilePanelOpen || modalOpen;
  if (restoreFocus) sidebarToggle.focus();
}

function closeSidebar() {
  setSidebar(false);
  sidebarToggle.focus();
}

function appendUserMsg(text) {
  const element = document.createElement('div');
  element.className = 'message user-message';
  element.innerHTML = '<div class="user-avatar" aria-hidden="true">You</div><div class="msg-bubble">' + escHtml(text) + '</div>';
  messagesEl.appendChild(element);
  scrollToBottom();
}

function buildSourcesHtml(sources, status) {
  if (status === 'ok') sources = sources?.filter(source => source.cited);
  if (!sources?.length) return '';
  const uid = 'sources-' + (++sourceCounter);
  const cards = sources.map(source => {
    const label = settings.sources[source.source]?.label || source.source;
    const reference = source.reference || source.chapter + '.' + source.verse;
    const excerpt = source.text || source.translation || '';
    return [
      '<article class="src-card">',
      '<div class="src-card-head"><div class="src-card-meta">',
      '<span class="src-tag">' + escHtml(label) + '</span>',
      '<span class="src-ref">' + escHtml(reference) + '</span></div></div>',
      source.edition ? '<p class="source-edition">Edition ' + escHtml(source.edition) + '</p>' : '',
      source.reference_status === 'requires_review' ? '<p class="inline-status">Source numbering requires review.</p>' : '',
      source.url && /^https:\/\//i.test(source.url) ? '<a href="' + escHtml(source.url) + '" target="_blank" rel="noopener noreferrer">Open edition</a>' : '',
      '<p class="src-snip">' + escHtml(excerpt) + '</p></article>',
    ].join('');
  }).join('');
  return '<div class="sources-section"><button class="sources-toggle" aria-expanded="false" aria-controls="' +
    uid + '">' + (status === 'ok' ? 'Sources' : 'Retrieved passages') + ' (' + sources.length + ')</button><div class="sources-list" id="' +
    uid + '">' + cards + '</div></div>';
}

function appendBotMsg(data, request, replace) {
  const element = document.createElement('div');
  element.className = 'message bot-message';
  const parts = data.sections || [data];
  element.innerHTML = '<div class="bot-avatar" aria-hidden="true">&#2384;</div><div class="msg-bubble">' +
    parts.map(part => (part.question ? '<h3>' + escHtml(part.number + '. ' + part.question) + '</h3>' : '') +
      formatAnswer(part.display_answer ?? part.answer) + buildSourcesHtml(part.sources, part.status)).join('') + '</div>';
  element.querySelectorAll('.sources-toggle').forEach(toggle => {
    toggle.addEventListener('click', () => {
      const open = toggle.getAttribute('aria-expanded') !== 'true';
      toggle.setAttribute('aria-expanded', String(open));
      toggle.nextElementSibling.classList.toggle('open', open);
    });
  });
  if (request && parts.some(part => part.retryable)) {
    const retry = document.createElement('button');
    retry.className = 'sources-toggle';
    retry.textContent = 'Retry answer';
    retry.addEventListener('click', () => sendQuestion(request.question, request, element));
    element.querySelector('.msg-bubble').appendChild(retry);
  }
  if (replace) replace.replaceWith(element);
  else messagesEl.appendChild(element);
  scrollToBottom();
}

async function fetchJson(url, options = {}) {
  const response = await fetch(url, { ...options, signal: options.signal || AbortSignal.timeout(settings.request_timeout_ms) });
  const data = await response.json();
  if (!response.ok && !data.answer) throw new Error(data.error || 'The request could not be completed.');
  return data;
}

async function sendQuestion(question, originalRequest, replace) {
  const text = question.trim();
  if (!text || activeRequest || text.length > settings.max_question_length) return;
  const controller = new AbortController();
  activeRequest = controller;
  const timer = setTimeout(() => controller.abort(), settings.request_timeout_ms);
  const request = originalRequest || { question: text, source_filter: activeFilter || null, previous_question: previousQuestion };
  if (!replace) appendUserMsg(text);
  setLoading(true);
  try {
    const data = await fetchJson('/api/search', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
      signal: controller.signal,
    });
    if (activeRequest === controller) {
      if (!replace && request.source_filter === (activeFilter || null)) previousQuestion = data.context_question || null;
      appendBotMsg(data, request, replace);
    }
  } catch (error) {
    if (activeRequest === controller) {
      const message = controller.signal.aborted ? 'The request was cancelled or reached its time limit. You can try again.' : error.message;
      if (!replace) appendBotMsg({answer: message});
      else {
        const status = replace.querySelector('.retry-status') || document.createElement('p');
        status.className = 'retry-status';
        status.setAttribute('role', 'status');
        status.textContent = message;
        replace.querySelector('.msg-bubble').appendChild(status);
      }
    }
  } finally {
    clearTimeout(timer);
    if (activeRequest === controller) {
      activeRequest = null;
      setLoading(false);
      chatInput.focus();
    }
  }
}

function submitQuestion() {
  if (activeRequest) return;
  const question = chatInput.value;
  if (!question.trim()) return;
  chatInput.value = '';
  autoResize();
  sendQuestion(question);
}

function autoResize() {
  chatInput.style.height = 'auto';
  chatInput.style.height = Math.min(chatInput.scrollHeight, 140) + 'px';
  document.getElementById('charCount').textContent = chatInput.value.length + ' / ' + settings.max_question_length;
}

async function loadStats() {
  const dot = document.getElementById('statusDot');
  const status = document.getElementById('statusText');
  try {
    const data = await fetchJson('/api/stats');
    const ready = data.status === 'available' && data.total_documents > 0;
    document.getElementById('statDocs').textContent = (data.total_documents || 0).toLocaleString();
    document.getElementById('statIndexed').textContent = (data.indexed_documents || 0).toLocaleString();
    document.getElementById('statStatus').textContent = data.status || 'unavailable';
    dot.className = 'status-dot ' + (ready ? 'online' : 'offline');
    status.textContent = ready ? (data.embeddings_configured ? 'Index ready' : 'Verse lookup ready') : 'Index unavailable';
    const chip = document.getElementById('docCountChip');
    if (chip) chip.textContent = ready ? data.total_documents.toLocaleString() + ' passage chunks' : 'Index unavailable';
  } catch {
    dot.className = 'status-dot offline';
    status.textContent = 'Server unavailable';
  }
}

function closeModal() {
  verseModal.classList.remove('open');
  verseModal.inert = true;
  verseModal.setAttribute('aria-hidden', 'true');
  setSidebar(!sidebar.classList.contains('collapsed'));
  if (previousFocus && !previousFocus.closest('[inert]')) previousFocus.focus();
  else if (mainContent.inert) sidebarClose.focus();
  else sidebarToggle.focus();
  previousFocus = null;
}

async function lookupVerse() {
  const status = document.getElementById('verseStatus');
  const chapter = document.getElementById('verseChapter').value;
  const verse = document.getElementById('verseVerse').value;
  const scripture = document.getElementById('verseScripture').value;
  const query = new URLSearchParams({ scripture });
  if (scripture === 'ramayana') query.set('kanda', document.getElementById('verseKanda').value);
  verseRequest?.abort();
  const controller = new AbortController();
  verseRequest = controller;
  const timer = setTimeout(() => controller.abort(), settings.request_timeout_ms);
  status.textContent = 'Looking up the verse...';
  try {
    const data = await fetchJson('/api/verse/' + encodeURIComponent(chapter) + '/' + encodeURIComponent(verse) + '?' + query, { signal: controller.signal });
    if (verseRequest !== controller) return;
    if (!data.found) {
      status.textContent = data.error || 'This verse is outside the available coverage.';
      return;
    }
    status.textContent = '';
    document.getElementById('modalRef').textContent = data.reference || 'Chapter ' + chapter + ', verse ' + verse;
    const body = document.getElementById('modalBody');
    body.replaceChildren();
    const fields = [
      ['Edition', data.metadata?.edition],
      ['Sanskrit', data.sanskrit], ['Translation', data.translation], ['Commentary', data.explanation],
      ...(data.variants || []).map(variant => [variant.edition || variant.source, variant.translation]),
    ];
    for (const [label, value] of fields) {
      if (!value) continue;
      const field = document.createElement('div');
      field.className = 'verse-field';
      field.innerHTML = '<h3 class="vf-label">' + escHtml(label) + '</h3><p class="vf-val">' + escHtml(value) + '</p>';
      body.appendChild(field);
    }
    previousFocus = document.activeElement;
    verseModal.inert = false;
    verseModal.setAttribute('aria-hidden', 'false');
    verseModal.classList.add('open');
    setSidebar(!sidebar.classList.contains('collapsed'));
    body.scrollTop = 0;
    modalClose.focus();
  } catch (error) {
    if (verseRequest === controller) status.textContent = controller.signal.aborted ? 'Verse lookup reached its time limit. Try again.' : error.message;
  } finally {
    clearTimeout(timer);
  }
}

sendBtn.addEventListener('click', submitQuestion);
chatInput.addEventListener('input', autoResize);
chatInput.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); submitQuestion(); }
});
cancelBtn.addEventListener('click', () => activeRequest?.abort());
sidebarToggle.addEventListener('click', () => {
  const open = sidebar.classList.contains('collapsed');
  setSidebar(open);
  if (open && mobile.matches) sidebarClose.focus();
});
sidebarClose.addEventListener('click', closeSidebar);
sidebarBackdrop.addEventListener('click', closeSidebar);
mobile.addEventListener('change', () => setSidebar(!mobile.matches));
document.getElementById('statsToggle').addEventListener('click', event => {
  const drawer = document.getElementById('statsDrawer');
  const open = drawer.classList.toggle('open');
  drawer.inert = !open;
  event.currentTarget.setAttribute('aria-expanded', String(open));
  if (open) loadStats();
});
document.getElementById('clearChat').addEventListener('click', () => {
  activeRequest?.abort();
  previousQuestion = null;
  activeRequest = null;
  setLoading(false);
  messagesEl.replaceChildren(welcomeTemplate.cloneNode(true));
  loadStats();
  chatInput.focus();
});
document.querySelectorAll('.nav-item').forEach(button => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.nav-item').forEach(item => {
      item.classList.toggle('active', item === button);
      item.setAttribute('aria-pressed', String(item === button));
    });
    if (activeFilter !== button.dataset.val) previousQuestion = null;
    activeFilter = button.dataset.val;
    document.getElementById('breadcrumbFilter').textContent = button.textContent.trim();
    if (mobile.matches) closeSidebar();
  });
});
document.querySelectorAll('.prompt-item').forEach(button => {
  button.addEventListener('click', () => {
    if (mobile.matches) {
      setSidebar(false);
      chatInput.focus();
    }
    sendQuestion(button.dataset.q);
  });
});
document.getElementById('verseScripture').addEventListener('change', event => {
  document.getElementById('kandaField').hidden = event.target.value !== 'ramayana';
});
document.getElementById('verseForm').addEventListener('submit', event => { event.preventDefault(); lookupVerse(); });
modalClose.addEventListener('click', closeModal);
verseModal.addEventListener('click', event => { if (event.target === verseModal) closeModal(); });
document.addEventListener('keydown', event => {
  const modalOpen = verseModal.classList.contains('open');
  const mobilePanelOpen = mobile.matches && !sidebar.classList.contains('collapsed');
  if (event.key === 'Escape') {
    if (modalOpen) closeModal();
    else if (mobilePanelOpen) closeSidebar();
  } else if (event.key === 'Tab' && (modalOpen || mobilePanelOpen)) {
    const panel = modalOpen ? verseModal : sidebar;
    const focusable = [...panel.querySelectorAll('button, a[href], input, select, textarea, [tabindex="0"]')]
      .filter(element => !element.disabled && element.getClientRects().length);
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
  }
});
setSidebar(!mobile.matches);
loadStats();
