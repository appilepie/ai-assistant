const sessionIdKey = 'live_ai_session_id';
const themeKey = 'live_ai_theme';
let sessionId = localStorage.getItem(sessionIdKey) || crypto.randomUUID();
localStorage.setItem(sessionIdKey, sessionId);

const messagesEl = document.getElementById('messages');
const inputEl = document.getElementById('messageInput');
const sendBtn = document.getElementById('sendBtn');
const composerForm = document.getElementById('composerForm');
const clearChatBtn = document.getElementById('clearChatBtn');
const newSessionBtn = document.getElementById('newSessionBtn');
const themeToggle = document.getElementById('themeToggle');
const themeLabel = document.getElementById('themeLabel');
const statusEl = document.querySelector('.status');
const memoryListEl = document.getElementById('memoryList');
const memoryCountEl = document.getElementById('memoryCount');
const quickActionButtons = document.querySelectorAll('[data-prompt]');

let sending = false;

function applyTheme(theme) {
  const nextTheme = theme === 'dark' ? 'dark' : 'light';
  document.documentElement.dataset.theme = nextTheme;
  localStorage.setItem(themeKey, nextTheme);
  if (themeLabel) {
    themeLabel.textContent = nextTheme === 'dark' ? 'Light mode' : 'Dark mode';
  }
  if (themeToggle) {
    themeToggle.setAttribute('aria-pressed', String(nextTheme === 'dark'));
  }
}

function formatTime() {
  return new Intl.DateTimeFormat([], { hour: '2-digit', minute: '2-digit' }).format(new Date());
}

function clearEmptyState() {
  const emptyState = messagesEl.querySelector('.empty-state');
  if (emptyState) emptyState.remove();
}

function showEmptyState() {
  messagesEl.innerHTML = '';

  const wrap = document.createElement('div');
  wrap.className = 'empty-state';

  const content = document.createElement('div');
  content.className = 'empty-state-content';

  const title = document.createElement('h3');
  title.textContent = 'Ask anything';

  const copy = document.createElement('p');
  copy.textContent = 'Type a normal question and the assistant will search the web for a source-backed answer. It can also calculate, save memory, and inspect URLs.';

  content.append(title, copy);
  wrap.appendChild(content);
  messagesEl.appendChild(wrap);
}

function addMessage(role, text) {
  clearEmptyState();

  const messageEl = document.createElement('article');
  messageEl.className = `message ${role}`;

  if (role === 'meta') {
    messageEl.textContent = text;
    messagesEl.appendChild(messageEl);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return messageEl;
  }

  const avatar = document.createElement('div');
  avatar.className = 'message-avatar';
  avatar.textContent = role === 'user' ? 'YOU' : 'AI';

  const bubble = document.createElement('div');
  bubble.className = 'message-bubble';

  const metaRow = document.createElement('div');
  metaRow.className = 'message-topline';

  const meta = document.createElement('div');
  meta.className = 'message-meta';
  meta.textContent = `${role === 'user' ? 'You' : 'Assistant'} - ${formatTime()}`;
  metaRow.appendChild(meta);

  if (role === 'assistant') {
    const copyBtn = document.createElement('button');
    copyBtn.className = 'copy-btn';
    copyBtn.type = 'button';
    copyBtn.textContent = 'Copy';
    copyBtn.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(messageText.textContent);
        copyBtn.textContent = 'Copied';
        setTimeout(() => {
          copyBtn.textContent = 'Copy';
        }, 1200);
      } catch {
        copyBtn.textContent = 'Failed';
        setTimeout(() => {
          copyBtn.textContent = 'Copy';
        }, 1200);
      }
    });
    metaRow.appendChild(copyBtn);
  }

  const messageText = document.createElement('div');
  messageText.className = 'message-text';
  renderMessageText(messageText, text);

  bubble.append(metaRow, messageText);
  messageEl.append(avatar, bubble);
  messagesEl.appendChild(messageEl);
  messagesEl.scrollTop = messagesEl.scrollHeight;
  return messageEl;
}

function renderMessageText(container, text) {
  container.innerHTML = '';
  const urlPattern = /(https?:\/\/[^\s]+)/g;
  let lastIndex = 0;
  for (const match of text.matchAll(urlPattern)) {
    container.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
    const rawUrl = match[0];
    const cleanUrl = rawUrl.replace(/[),.]+$/, '');
    const trailing = rawUrl.slice(cleanUrl.length);
    const link = document.createElement('a');
    link.href = cleanUrl;
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    link.textContent = cleanUrl;
    container.appendChild(link);
    if (trailing) container.appendChild(document.createTextNode(trailing));
    lastIndex = match.index + rawUrl.length;
  }
  container.appendChild(document.createTextNode(text.slice(lastIndex)));
}

function updateMessage(messageEl, text) {
  const textEl = messageEl.querySelector('.message-text') || messageEl;
  renderMessageText(textEl, text);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function setBusy(isBusy) {
  sending = isBusy;
  sendBtn.disabled = isBusy;
  inputEl.disabled = isBusy;
  clearChatBtn.disabled = isBusy;
  newSessionBtn.disabled = isBusy;
  quickActionButtons.forEach((btn) => {
    btn.disabled = isBusy;
  });
  sendBtn.textContent = isBusy ? 'Searching...' : 'Send';
}

async function loadMemories() {
  if (!memoryListEl || !memoryCountEl) return;

  try {
    const res = await fetch(`/api/memory?session_id=${encodeURIComponent(sessionId)}`);
    const data = await res.json();
    const memories = Array.isArray(data.memories) ? data.memories : [];

    memoryListEl.innerHTML = '';
    memoryCountEl.textContent = String(memories.length);

    if (memories.length === 0) {
      const item = document.createElement('li');
      item.textContent = 'No memory saved yet.';
      memoryListEl.appendChild(item);
      return;
    }

    for (const memory of memories) {
      const item = document.createElement('li');
      item.textContent = memory;
      memoryListEl.appendChild(item);
    }
  } catch (err) {
    memoryListEl.innerHTML = '';
    const item = document.createElement('li');
    item.textContent = `Could not load memory: ${err.message}`;
    memoryListEl.appendChild(item);
  }
}

async function loadHistory() {
  try {
    const res = await fetch(`/api/history?session_id=${encodeURIComponent(sessionId)}`);
    const data = await res.json();
    messagesEl.innerHTML = '';
    if (!data.messages || data.messages.length === 0) {
      showEmptyState();
      return;
    }
    for (const msg of data.messages) {
      addMessage(msg.role, msg.content);
    }
  } catch (err) {
    messagesEl.innerHTML = '';
    addMessage('meta', `Could not load history: ${err.message}`);
  }
}

async function clearChat() {
  if (sending) return;
  setBusy(true);
  try {
    await fetch(`/api/history?session_id=${encodeURIComponent(sessionId)}`, {
      method: 'DELETE'
    });
    showEmptyState();
  } catch (err) {
    messagesEl.innerHTML = '';
    addMessage('meta', `Could not clear chat: ${err.message}`);
  } finally {
    setBusy(false);
    inputEl.focus({ preventScroll: true });
  }
}

async function startNewSession() {
  if (sending) return;
  const previousSessionId = sessionId;
  sessionId = crypto.randomUUID();
  localStorage.setItem(sessionIdKey, sessionId);
  showEmptyState();
  await loadMemories();

  fetch(`/api/session?session_id=${encodeURIComponent(previousSessionId)}`, {
    method: 'DELETE'
  }).catch(() => {});

  inputEl.focus({ preventScroll: true });
}

async function sendMessage(text) {
  if (!text.trim() || sending) return;
  addMessage('user', text);
  inputEl.value = '';
  const thinking = addMessage('assistant', 'Searching for the best answer...');
  setBusy(true);

  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 18000);
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ session_id: sessionId, message: text }),
      signal: controller.signal
    });
    clearTimeout(timeoutId);

    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const detail = data?.detail || `HTTP ${res.status}`;
      throw new Error(detail);
    }

    updateMessage(thinking, data?.reply || 'No response');
    if (statusEl && data?.mode) {
      statusEl.textContent = data.mode === 'verified' ? 'Search answer mode' : 'Hybrid search mode';
    }
    loadMemories();
  } catch (err) {
    thinking.classList.add('error');
    const message = err.name === 'AbortError'
      ? 'This search took too long. Please check your internet connection and try again.'
      : `Error: ${err.message}`;
    updateMessage(thinking, message);
  } finally {
    setBusy(false);
    inputEl.focus({ preventScroll: true });
  }
}

composerForm.addEventListener('submit', (e) => {
  e.preventDefault();
  sendMessage(inputEl.value);
});

clearChatBtn.addEventListener('click', clearChat);
newSessionBtn.addEventListener('click', startNewSession);
themeToggle.addEventListener('click', () => {
  const currentTheme = document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
  applyTheme(currentTheme === 'dark' ? 'light' : 'dark');
});

inputEl.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') sendMessage(inputEl.value);
});

quickActionButtons.forEach((btn) => {
  btn.addEventListener('click', () => sendMessage(btn.getAttribute('data-prompt')));
});

loadHistory();
loadMemories();
applyTheme(localStorage.getItem(themeKey) || document.documentElement.dataset.theme);
