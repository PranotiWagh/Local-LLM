const TOKEN_KEY = "localchat_token";
const token = localStorage.getItem(TOKEN_KEY);
let activeConversationId = null;
let sending = false;

const elements = {};

function authHeaders(extra = {}) {
  return { ...extra, Authorization: `Bearer ${token}` };
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: authHeaders(options.headers || {}),
  });
  if (response.status === 401) {
    localStorage.removeItem(TOKEN_KEY);
    window.location.replace("/login");
    throw new Error("Your session has expired.");
  }
  return response;
}

function escapeHtml(value) {
  return value.replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function renderMarkdown(value) {
  const escaped = escapeHtml(value);
  const codeBlocks = [];
  let html = escaped.replace(/```([^\n`]*)\n?([\s\S]*?)```/g, (_match, _language, code) => {
    const placeholder = `%%CODEBLOCK${codeBlocks.length}%%`;
    codeBlocks.push(`<pre><code>${code}</code></pre>`);
    return placeholder;
  });
  html = html.replace(/`([^`\n]+)`/g, "<code>$1</code>");
  html = html.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/\n/g, "<br>");
  return html.replace(/%%CODEBLOCK(\d+)%%/g, (_match, index) => codeBlocks[Number(index)]);
}

function setConnection(online) {
  elements.connection.classList.toggle("online", online);
  elements.connection.classList.toggle("offline", !online);
  elements.connection.querySelector("span").textContent = online ? "Ollama online" : "Ollama offline";
}

async function loadModels() {
  try {
    const response = await api("/api/models");
    const result = await response.json();
    setConnection(result.ollama_online);
    elements.model.replaceChildren();
    if (!result.models.length) {
      const option = new Option(result.ollama_online ? "No models installed" : "Ollama unavailable", "");
      elements.model.add(option);
      return;
    }
    for (const model of result.models) elements.model.add(new Option(model, model));
  } catch (error) {
    if (error.message !== "Your session has expired.") setConnection(false);
  }
}

function displayWelcome(visible) {
  elements.welcome.hidden = !visible;
  elements.messages.hidden = visible;
}

function addMessage(role, content, streaming = false) {
  const row = document.createElement("article");
  row.className = `message ${role}`;
  const avatar = document.createElement("div");
  avatar.className = "message-avatar";
  avatar.textContent = role === "user" ? "Y" : "✳";
  const body = document.createElement("div");
  body.className = "message-body";
  if (role === "user") {
    body.textContent = content;
  } else {
    body.innerHTML = renderMarkdown(content);
    if (streaming) {
      const cursor = document.createElement("span");
      cursor.className = "typing-cursor";
      body.append(cursor);
    }
  }
  if (role === "user") row.append(body, avatar);
  else row.append(avatar, body);
  elements.messages.append(row);
  elements.content.scrollTop = elements.content.scrollHeight;
  return body;
}

function appendStreamText(body, fullText) {
  const cursor = body.querySelector(".typing-cursor");
  body.innerHTML = renderMarkdown(fullText);
  if (cursor) {
    cursor.className = "typing-cursor";
    body.append(cursor);
  }
  elements.content.scrollTop = elements.content.scrollHeight;
}

async function loadConversations() {
  const response = await api("/api/conversations");
  const result = await response.json();
  elements.conversations.replaceChildren();
  elements.count.textContent = String(result.conversations.length);
  if (!result.conversations.length) {
    const empty = document.createElement("div");
    empty.className = "empty-conversations";
    empty.textContent = "Your chats will show up here.";
    elements.conversations.append(empty);
    return;
  }
  for (const conversation of result.conversations) {
    const item = document.createElement("div");
    item.className = `conversation-item${conversation.id === activeConversationId ? " active" : ""}`;
    const title = document.createElement("div");
    title.className = "conversation-title";
    title.textContent = conversation.title;
    title.title = conversation.title;
    title.addEventListener("click", () => openConversation(conversation.id));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "icon-button conversation-delete";
    remove.textContent = "×";
    remove.title = "Delete conversation";
    remove.setAttribute("aria-label", `Delete ${conversation.title}`);
    remove.addEventListener("click", async (event) => {
      event.stopPropagation();
      await deleteConversation(conversation.id);
    });
    item.append(title, remove);
    elements.conversations.append(item);
  }
}

async function openConversation(id) {
  const response = await api(`/api/conversations/${id}/messages`);
  if (!response.ok) throw new Error("Could not load this conversation.");
  const result = await response.json();
  activeConversationId = id;
  elements.messages.replaceChildren();
  displayWelcome(false);
  for (const message of result.messages) addMessage(message.role, message.content);
  await loadConversations();
}

async function deleteConversation(id) {
  const response = await api(`/api/conversations/${id}`, { method: "DELETE" });
  if (!response.ok) throw new Error("Could not delete this conversation.");
  if (activeConversationId === id) newChat();
  await loadConversations();
}

function newChat() {
  activeConversationId = null;
  elements.messages.replaceChildren();
  displayWelcome(true);
  loadConversations().catch(showChatError);
  elements.input.focus();
}

function showChatError(error) {
  const message = document.createElement("p");
  message.className = "chat-error";
  message.textContent = error.message || "Something went wrong.";
  elements.messages.append(message);
  displayWelcome(false);
}

async function sendMessage(text) {
  if (sending || !text.trim()) return;
  const model = elements.model.value;
  if (!activeConversationId && !model) {
    setConnection(false);
    displayWelcome(false);
    addMessage(
      "assistant",
      "Ollama is offline or no local model is installed. Start it with `ollama serve`, then install and select a model."
    );
    return;
  }
  sending = true;
  elements.send.disabled = true;
  displayWelcome(false);
  addMessage("user", text);
  const assistantBody = addMessage("assistant", "", true);
  elements.input.value = "";
  resizeInput();

  try {
    const response = await api("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        message: text,
        model,
        ...(activeConversationId ? { conversation_id: activeConversationId } : {}),
      }),
    });
    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "The message could not be sent.");
    }
    const conversationHeader = response.headers.get("X-Conversation-Id");
    if (conversationHeader) activeConversationId = Number(conversationHeader);
    if (!response.body) throw new Error("Streaming is not supported by this browser.");
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let fullText = "";
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      fullText += decoder.decode(value, { stream: true });
      appendStreamText(assistantBody, fullText);
    }
    fullText += decoder.decode();
    appendStreamText(assistantBody, fullText);
    assistantBody.querySelector(".typing-cursor")?.remove();
    await loadConversations();
    await loadModels();
  } catch (error) {
    assistantBody.classList.add("chat-error");
    assistantBody.textContent = error.message || "Could not reach the local chatbot.";
    assistantBody.querySelector(".typing-cursor")?.remove();
  } finally {
    sending = false;
    elements.send.disabled = false;
    elements.input.focus();
  }
}

function resizeInput() {
  elements.input.style.height = "auto";
  elements.input.style.height = `${Math.min(elements.input.scrollHeight, 180)}px`;
}

async function initialize() {
  Object.assign(elements, {
    sidebar: document.getElementById("sidebar"),
    content: document.querySelector(".chat-content"),
    welcome: document.getElementById("welcome"),
    messages: document.getElementById("messages"),
    input: document.getElementById("message-input"),
    send: document.getElementById("send-button"),
    model: document.getElementById("model-select"),
    connection: document.getElementById("connection-status"),
    conversations: document.getElementById("conversation-list"),
    count: document.getElementById("chat-count"),
  });
  try {
    const response = await api("/api/me");
    const result = await response.json();
    const user = result.user;
    document.getElementById("user-name").textContent = user.full_name;
    document.getElementById("user-handle").textContent = `@${user.username}`;
    document.getElementById("user-avatar").textContent = user.full_name.trim().charAt(0).toUpperCase() || "U";
    await Promise.all([loadConversations(), loadModels()]);
  } catch (error) {
    if (error.message !== "Your session has expired.") showChatError(error);
  }

  document.getElementById("new-chat").addEventListener("click", newChat);
  document.getElementById("sidebar-collapse").addEventListener("click", () => {
    document.body.classList.toggle("sidebar-collapsed");
  });
  document.getElementById("mobile-menu").addEventListener("click", () => {
    elements.sidebar.classList.toggle("mobile-open");
  });
  document.getElementById("logout").addEventListener("click", async () => {
    try {
      await api("/api/logout", { method: "POST" });
    } finally {
      localStorage.removeItem(TOKEN_KEY);
      window.location.replace("/login");
    }
  });
  document.getElementById("chat-form").addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage(elements.input.value);
  });
  elements.input.addEventListener("input", resizeInput);
  elements.input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage(elements.input.value);
    }
  });
  document.querySelectorAll(".prompt-card").forEach((button) => {
    button.addEventListener("click", () => sendMessage(button.dataset.prompt || ""));
  });
}

document.addEventListener("DOMContentLoaded", initialize);
