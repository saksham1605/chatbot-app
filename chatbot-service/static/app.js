const API = "/api";

const state = {
  conversations: [],
  activeId: null,
  messages: [],
  streaming: false,
  abortController: null,
};

const root = document.getElementById("root");

function render() {
  const active = state.conversations.find((c) => c.id === state.activeId);
  root.innerHTML = `
    <div class="app">
      <aside class="sidebar">
        <h1>Conversations</h1>
        <button id="new-chat">New Chat</button>
        <div id="conversation-list">
          ${state.conversations
            .map(
              (c) => `
            <div class="conversation-item ${c.id === state.activeId ? "active" : ""}" data-id="${c.id}">
              <div class="title">${escapeHtml(c.title || "Untitled")}</div>
              <div class="meta">${new Date(c.created_at).toLocaleString()}
                <span class="status-badge ${c.status === "cancelled" ? "cancelled" : ""}">${c.status}</span>
              </div>
            </div>`
            )
            .join("")}
        </div>
      </aside>
      <main class="chat">
        <div class="messages" id="messages">
          ${
            state.activeId
              ? state.messages
                  .map(
                    (m) => `
              <div class="message ${m.role}">${escapeHtml(m.content)}</div>`
                  )
                  .join("")
              : `<div class="empty-state">Select or start a conversation.</div>`
          }
        </div>
        <div class="input-area">
          <textarea id="prompt" placeholder="Type a message..." ${!state.activeId || active?.status === "cancelled" ? "disabled" : ""}></textarea>
          <button id="send" ${state.streaming || !state.activeId || active?.status === "cancelled" ? "disabled" : ""}>Send</button>
          ${state.streaming ? `<button class="cancel" id="cancel">Cancel</button>` : ""}
        </div>
      </main>
    </div>
  `;

  document.getElementById("new-chat")?.addEventListener("click", createConversation);
  document.getElementById("send")?.addEventListener("click", sendMessage);
  document.getElementById("cancel")?.addEventListener("click", cancelStream);
  document.querySelectorAll(".conversation-item").forEach((el) => {
    el.addEventListener("click", () => loadConversation(el.dataset.id));
  });

  const messagesEl = document.getElementById("messages");
  if (messagesEl) messagesEl.scrollTop = messagesEl.scrollHeight;
}

function escapeHtml(text) {
  return text
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
}

async function fetchJson(url, options) {
  const res = await fetch(url, options);
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

async function loadConversations() {
  state.conversations = await fetchJson(`${API}/conversations`);
  render();
}

async function createConversation() {
  const conv = await fetchJson(`${API}/conversations`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title: "New conversation" }),
  });
  state.activeId = conv.id;
  state.messages = [];
  await loadConversations();
  await loadConversation(conv.id);
}

async function loadConversation(id) {
  state.activeId = id;
  const detail = await fetchJson(`${API}/conversations/${id}`);
  state.messages = detail.messages;
  render();
}

async function sendMessage() {
  const textarea = document.getElementById("prompt");
  const message = textarea.value.trim();
  if (!message || !state.activeId) return;

  textarea.value = "";
  state.messages.push({ role: "user", content: message });
  state.streaming = true;
  state.abortController = new AbortController();
  render();

  const assistant = { role: "assistant", content: "" };
  state.messages.push(assistant);
  render();

  try {
    const res = await fetch(`${API}/conversations/${state.activeId}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, stream: true }),
      signal: state.abortController.signal,
    });

    if (!res.ok) throw new Error(await res.text());

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";

      for (const part of parts) {
        if (!part.startsWith("data: ")) continue;
        const payload = JSON.parse(part.slice(6));
        if (payload.error) throw new Error(payload.error);
        if (payload.text) assistant.content += payload.text;
        if (payload.done) {
          state.streaming = false;
          await loadConversations();
          await loadConversation(state.activeId);
          return;
        }
      }
      render();
    }
  } catch (err) {
    if (err.name !== "AbortError") {
      assistant.content += `\n[Error: ${err.message}]`;
    }
  } finally {
    state.streaming = false;
    state.abortController = null;
    render();
  }
}

async function cancelStream() {
  if (state.abortController) state.abortController.abort();
  if (state.activeId) {
    await fetchJson(`${API}/conversations/${state.activeId}/cancel`, { method: "POST" });
    await loadConversations();
    await loadConversation(state.activeId);
  }
  state.streaming = false;
  render();
}

loadConversations();
