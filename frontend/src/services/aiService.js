import { apiFetch } from './apiClient';

// AI (Claude) through the server (releases/services/ai_assistant.py). Each call is about the selected product.

// The in-app assistant (the robot), no AI: {text, links: [{label, to}], suggestions, understood}.
export const askApp = (question) => apiFetch('/api/assistant/ask', { method: 'POST', json: { question } });

// The Release assistant: history is the earlier turns [{role: 'user'|'assistant', content}].
export const askAssistant = (question, history) =>
  apiFetch('/api/ai/chat', { method: 'POST', json: { question, history } });

// {summary, highlights} for a published version ({ releaseId }) or a draft ({ version, items }).
export const writeReleaseSummary = (body) => apiFetch('/api/admin/ai/release-summary', { method: 'POST', json: body });

// {message}: the message above the notes in the Email / download form.
export const writeEmailMessage = (releaseId, instructions = '') =>
  apiFetch('/api/admin/ai/email-message', { method: 'POST', json: { releaseId, instructions } });
