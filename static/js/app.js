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
const lookupDialog = document.getElementById('lookupDialog');
const lookupShortcut = document.getElementById('openLookup');
const verseForm = document.getElementById('verseForm');
const sidebarFormParent = verseForm.parentElement;
const verseScripture = document.getElementById('verseScripture');
const liveStatus = document.getElementById('liveStatus');
const undoNotice = document.getElementById('undoNotice');
const mobile = window.matchMedia('(max-width: 768px)');
const welcomeCard = document.querySelector('.welcome-card');
const starterQuestions = {
  gita: ['Explain Gita 2.47', 'What does Gita 2.20 say about the soul?', 'Read Gita 3.19'],
  ramayana: ['Who is Hanuman?', 'Explain Sundara Kanda 36.3', 'Who is Sita in the Ramayana?'],
  mahabharata: ['Who is Bhishma?', 'Who is Arjuna in the Mahabharata?', 'Who are the Pandavas?'],
};
let activeFilter = '';
let previousQuestion = null;
let activeRequest = null;
let verseRequest = null;
let previousFocus = null;
let sourceCounter = 0;
let clearedChat = null;
let undoTimer = null;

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
  messagesEl.querySelectorAll('.recovery-actions button').forEach(button => { button.disabled = value; });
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

function showStarterQuestions() {
  const questions = starterQuestions[activeFilter] || Object.values(starterQuestions).map(group => group[0]);
  const group = welcomeCard.querySelector('.welcome-questions');
  group.replaceChildren(...questions.map(question => {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = question;
    button.addEventListener('click', () => sendQuestion(question));
    return button;
  }));
}

function appendUserMsg(text) {
  welcomeCard.remove();
  const element = document.createElement('div');
  element.className = 'message user-message';
  element.innerHTML = '<div class="user-avatar" aria-hidden="true">You</div><div class="msg-bubble">' + escHtml(text) + '</div>';
  messagesEl.appendChild(element);
  scrollToBottom();
}

function addVerseLinks(section, part) {
  // A passage preview quotes only the first retrieved source.
  const sources = part.status === 'passage_preview' ? part.sources?.slice(0, 1) : part.sources?.filter(s => s.cited);
  const verses = (sources || []).filter(source => {
    const scripture = settings.sources[source.source]?.scripture;
    return (scripture === 'gita' || scripture === 'ramayana') && source.chapter && source.verse &&
      source.reference && (source.translation || source.sanskrit);
  });
  if (!verses.length) return;
  const links = document.createElement('div');
  links.className = 'verse-links';
  for (const source of verses) {
    const link = document.createElement('button');
    link.type = 'button';
    link.setAttribute('aria-haspopup', 'dialog');
    const multipleEditions = verses.some(other => other !== source && other.reference === source.reference);
    link.textContent = multipleEditions && source.edition ? source.reference + ' · ' + source.edition : source.reference;
    link.addEventListener('click', () => {
      resetVerseRequest();
      openVerseReader(source, link);
    });
    links.appendChild(link);
    if (source.reference_status === 'requires_review') {
      const note = document.createElement('span');
      note.className = 'inline-status';
      note.textContent = 'Source numbering requires review.';
      links.appendChild(note);
    }
  }
  section.appendChild(links);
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
  element.innerHTML = '<div class="bot-avatar" aria-hidden="true">&#2384;</div><div class="msg-bubble"></div>';
  const bubble = element.querySelector('.msg-bubble');
  for (const part of parts) {
    const section = document.createElement('div');
    section.innerHTML = (part.question ? '<h3>' + escHtml(part.number + '. ' + part.question) + '</h3>' : '') +
      formatAnswer(part.display_answer ?? part.answer);
    addVerseLinks(section, part);
    section.insertAdjacentHTML('beforeend', buildSourcesHtml(part.sources, part.status));
    bubble.appendChild(section);
  }
  element.querySelectorAll('.sources-toggle').forEach(toggle => {
    toggle.addEventListener('click', () => {
      const open = toggle.getAttribute('aria-expanded') !== 'true';
      toggle.setAttribute('aria-expanded', String(open));
      toggle.nextElementSibling.classList.toggle('open', open);
    });
  });
  if (request && parts.some(part => part.retryable || part.status?.endsWith('unavailable'))) {
    const actions = document.createElement('div');
    actions.className = 'recovery-actions';
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn-outline';
    retry.textContent = data.recovery === 'failed' || data.status?.endsWith('unavailable') ? 'Try again' : 'Retry answer';
    retry.addEventListener('click', () => sendQuestion(request.question, request, element));
    actions.appendChild(retry);
    bubble.appendChild(actions);
  }
  if (request && data.recovery === 'cancelled') {
    const actions = document.createElement('div');
    actions.className = 'recovery-actions';
    const edit = document.createElement('button');
    edit.type = 'button';
    edit.className = 'btn-outline';
    edit.textContent = 'Edit question';
    edit.addEventListener('click', () => {
      if (activeRequest) return;
      document.querySelector('.nav-item[data-val="' + (request.source_filter || '') + '"]').click();
      previousQuestion = request.previous_question;
      chatInput.value = request.question;
      autoResize();
      chatInput.focus();
    });
    actions.appendChild(edit);
    bubble.appendChild(actions);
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
  const request = originalRequest || { question: text, source_filter: activeFilter || null, previous_question: previousQuestion };
  const turn = {controller, request, replace};
  activeRequest = turn;
  const timer = setTimeout(() => controller.abort('timeout'), settings.request_timeout_ms);
  dismissUndo();
  if (!replace) appendUserMsg(text);
  setLoading(true);
  try {
    const data = await fetchJson('/api/search', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
      signal: controller.signal,
    });
    if (activeRequest === turn) {
      if (request.source_filter === (activeFilter || null) && (!replace || replace === messagesEl.lastElementChild)) {
        previousQuestion = data.context_question || null;
      }
      appendBotMsg(data, request, replace);
    }
  } catch (error) {
    if (activeRequest === turn) {
      const cancelled = controller.signal.reason === 'cancelled';
      const message = controller.signal.aborted ? 'The answer took too long. Try again.' :
        error instanceof TypeError || error instanceof SyntaxError ? 'The connection failed. Try again.' : error.message;
      appendBotMsg({
        answer: cancelled ? 'Question cancelled. You can edit it and send it again.' : message,
        recovery: cancelled ? 'cancelled' : 'failed',
        retryable: !cancelled,
      }, request, replace);
    }
  } finally {
    clearTimeout(timer);
    if (activeRequest === turn) {
      activeRequest = null;
      setLoading(false);
      if (!mainContent.inert && !lookupDialog.open) chatInput.focus();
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
  if (previousFocus?.isConnected && previousFocus.getClientRects().length && !previousFocus.closest('[inert]')) previousFocus.focus({preventScroll: true});
  else if (mainContent.inert) sidebarClose.focus();
  else sidebarToggle.focus();
  previousFocus = null;
}

function openVerseReader(data, opener) {
  document.getElementById('modalRef').textContent = data.reference || 'Chapter ' + data.chapter + ', verse ' + data.verse;
  const body = document.getElementById('modalBody');
  body.replaceChildren();
  const numbering = data.reference_status || data.metadata?.reference_status;
  const fields = [
    ['Source note', [data.review_note, numbering === 'requires_review' && 'Source numbering requires review.'].filter(Boolean).join(' ')],
    ['Edition', data.edition || data.metadata?.edition],
    ['Sanskrit', data.sanskrit, 'sa'], ['Translation', data.translation], ['Commentary', data.explanation],
    ...(data.variants || []).map(variant => [variant.edition || variant.source, variant.translation]),
  ];
  for (const [label, value, language] of fields) {
    if (!value) continue;
    const field = document.createElement('div');
    field.className = 'verse-field';
    const heading = document.createElement('h3');
    heading.className = 'vf-label';
    heading.textContent = label;
    const paragraph = document.createElement('p');
    paragraph.className = 'vf-val';
    paragraph.textContent = value;
    if (language) paragraph.lang = language;
    field.append(heading, paragraph);
    body.appendChild(field);
  }
  previousFocus = opener;
  verseModal.inert = false;
  verseModal.setAttribute('aria-hidden', 'false');
  verseModal.classList.add('open');
  setSidebar(!sidebar.classList.contains('collapsed'));
  body.scrollTop = 0;
  modalClose.focus();
}

function resetVerseRequest() {
  verseRequest?.abort();
  verseRequest = null;
  document.getElementById('verseStatus').textContent = '';
}

function updateVerseFields() {
  const ramayana = verseScripture.value === 'ramayana';
  document.getElementById('kandaField').hidden = !ramayana;
  document.getElementById('chapterLabel').textContent = ramayana ? 'Sarga' : 'Chapter';
  document.getElementById('verseLabel').textContent = ramayana ? 'Shloka' : 'Verse';
  document.getElementById('verseChapter').placeholder = ramayana ? '1' : '2';
  document.getElementById('verseVerse').placeholder = ramayana ? '1' : '47';
}

function closeLookup() {
  resetVerseRequest();
  lookupDialog.close();
  sidebarFormParent.appendChild(verseForm);
}

async function lookupVerse() {
  const opener = lookupDialog.open ? lookupShortcut : document.activeElement;
  const status = document.getElementById('verseStatus');
  const chapter = document.getElementById('verseChapter').value;
  const verse = document.getElementById('verseVerse').value;
  const scripture = verseScripture.value;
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
      status.textContent = data.review_note || data.error || 'This verse is outside the available coverage.';
      return;
    }
    status.textContent = '';
    if (lookupDialog.open) closeLookup();
    openVerseReader({chapter, verse, ...data}, opener);
  } catch (error) {
    if (verseRequest === controller) status.textContent = controller.signal.aborted ? 'Verse lookup reached its time limit. Try again.' : error.message;
  } finally {
    clearTimeout(timer);
    if (verseRequest === controller) verseRequest = null;
  }
}

sendBtn.addEventListener('click', submitQuestion);
chatInput.addEventListener('input', autoResize);
chatInput.addEventListener('keydown', event => {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); submitQuestion(); }
});
cancelBtn.addEventListener('click', () => activeRequest?.controller.abort('cancelled'));
sidebarToggle.addEventListener('click', () => {
  const open = sidebar.classList.contains('collapsed');
  setSidebar(open);
  if (open && mobile.matches) sidebarClose.focus();
});
sidebarClose.addEventListener('click', closeSidebar);
sidebarBackdrop.addEventListener('click', closeSidebar);
mobile.addEventListener('change', () => {
  if (lookupDialog.open) closeLookup();
  setSidebar(!mobile.matches);
});
document.getElementById('statsToggle').addEventListener('click', event => {
  const drawer = document.getElementById('statsDrawer');
  const open = drawer.classList.toggle('open');
  drawer.inert = !open;
  event.currentTarget.setAttribute('aria-expanded', String(open));
  if (open) loadStats();
});
function dismissUndo() {
  clearTimeout(undoTimer);
  undoTimer = null;
  clearedChat = null;
  if (undoNotice.contains(document.activeElement)) chatInput.focus();
  undoNotice.hidden = true;
}

document.getElementById('clearChat').addEventListener('click', () => {
  if (!messagesEl.querySelector('.message')) return;
  dismissUndo();
  if (activeRequest) {
    const {controller, request, replace} = activeRequest;
    controller.abort('cleared');
    appendBotMsg({
      answer: 'Question cancelled when the chat was cleared. You can edit it and send it again.',
      recovery: 'cancelled',
    }, request, replace);
  }
  activeRequest = null;
  setLoading(false);
  clearedChat = {
    messages: [...messagesEl.childNodes], previousQuestion, filter: activeFilter, scroll: messagesEl.scrollTop,
  };
  previousQuestion = null;
  messagesEl.replaceChildren(welcomeCard);
  undoNotice.hidden = false;
  undoTimer = setTimeout(dismissUndo, 10000);
  chatInput.focus();
});

document.getElementById('undoClear').addEventListener('click', () => {
  if (!clearedChat) return;
  const saved = clearedChat;
  dismissUndo();
  document.querySelector('.nav-item[data-val="' + saved.filter + '"]').click();
  previousQuestion = saved.previousQuestion;
  messagesEl.replaceChildren(...saved.messages);
  messagesEl.scrollTo({top: saved.scroll, behavior: 'instant'});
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
    showStarterQuestions();
    document.getElementById('breadcrumbFilter').textContent = button.textContent.trim();
    if (mobile.matches) closeSidebar();
  });
});
lookupShortcut.addEventListener('click', () => {
  resetVerseRequest();
  const hasVerseFilter = activeFilter === 'gita' || activeFilter === 'ramayana';
  if (hasVerseFilter) verseScripture.value = activeFilter;
  updateVerseFields();
  lookupDialog.appendChild(verseForm);
  lookupDialog.showModal();
  const firstField = activeFilter === 'ramayana' ? 'verseKanda' : 'verseChapter';
  (hasVerseFilter ? document.getElementById(firstField) : verseScripture).focus();
});
document.getElementById('closeLookup').addEventListener('click', closeLookup);
lookupDialog.addEventListener('cancel', event => {
  event.preventDefault();
  closeLookup();
});
verseScripture.addEventListener('change', updateVerseFields);
verseForm.addEventListener('input', resetVerseRequest);
verseForm.addEventListener('submit', event => { event.preventDefault(); lookupVerse(); });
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
showStarterQuestions();
setSidebar(!mobile.matches);
loadStats();
