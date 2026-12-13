import { useEffect, useRef, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { startChat, sendChatMessage } from '../api';
import { useAuth } from '../contexts/auth';
import { IconX } from './ui/Icons';

const mdComponents = {
  p: ({ children }) => <p style={{ marginBottom: '0.6rem', lineHeight: 1.65 }}>{children}</p>,
  strong: ({ children }) => <strong style={{ color: 'var(--text)', fontWeight: 600 }}>{children}</strong>,
  em: ({ children }) => <em style={{ color: 'var(--cyan)' }}>{children}</em>,
  code: ({ inline, children }) =>
    inline ? (
      <code className="rr-inline-code">{children}</code>
    ) : (
      <pre className="rr-code-pre">
        <code>{children}</code>
      </pre>
    ),
  ol: ({ children }) => <ol style={{ paddingLeft: '1.35rem', marginBottom: '0.6rem', display: 'grid', gap: '0.3rem' }}>{children}</ol>,
  ul: ({ children }) => <ul style={{ paddingLeft: '1.35rem', marginBottom: '0.6rem', display: 'grid', gap: '0.3rem' }}>{children}</ul>,
  li: ({ children }) => <li style={{ lineHeight: 1.6 }}>{children}</li>,
  blockquote: ({ children }) => (
    <blockquote style={{ borderLeft: '3px solid var(--accent)', paddingLeft: '0.75rem', color: 'var(--muted)', marginBottom: '0.6rem' }}>
      {children}
    </blockquote>
  ),
  a: ({ href, children }) => (
    <a href={href} target="_blank" rel="noopener noreferrer" style={{ color: 'var(--cyan)', textDecoration: 'underline' }}>
      {children}
    </a>
  ),
};

export default function ChatDrawer({ issue, onClose }) {
  const { user } = useAuth();
  const [messages, setMessages] = useState([]);
  const [sessionId, setSessionId] = useState(null);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const messagesEndRef = useRef(null);

  useEffect(() => {
    if (!issue) return undefined;
    setMessages([]);
    setSessionId(null);
    setLoading(true);
    startChat(issue.id)
      .then((res) => {
        setSessionId(res.session_id);
        setMessages([{ role: 'assistant', content: res.message }]);
      })
      .catch((e) => setMessages([{ role: 'assistant', content: `Error: ${e.message}` }]))
      .finally(() => setLoading(false));
  }, [issue]);

  useEffect(() => {
    if (!issue) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [issue, onClose]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, loading]);

  const send = async () => {
    if (!input.trim() || !sessionId || loading) return;
    const text = input.trim();
    setInput('');
    setMessages((m) => [...m, { role: 'user', content: text }]);
    setLoading(true);
    try {
      const res = await sendChatMessage(sessionId, text);
      setMessages((m) => [...m, { role: 'assistant', content: res.message }]);
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', content: `Error: ${e.message}` }]);
    } finally {
      setLoading(false);
    }
  };

  if (!issue) return null;

  return (
    <div className="rr-drawer-backdrop" onClick={(e) => e.target === e.currentTarget && onClose()}>
      <aside className="rr-chat-drawer" role="dialog" aria-modal="true" aria-label="AI Mentor Chat">
        <div className="rr-chat-head">
          <div>
            <h3>AI Contributor Mentor</h3>
            <p className="rr-muted-copy">
              #{issue.github_issue_number} · {user?.email}
            </p>
          </div>
          <button type="button" className="rr-icon-btn" onClick={onClose} aria-label="Close AI mentor">
            <IconX size={16} />
          </button>
        </div>

        <div className="rr-chat-messages">
          {messages.map((m, i) => (
            <div key={i} className={`rr-chat-msg ${m.role}`}>
              {m.role === 'assistant' ? (
                <ReactMarkdown remarkPlugins={[remarkGfm]} components={mdComponents}>
                  {m.content}
                </ReactMarkdown>
              ) : (
                m.content
              )}
            </div>
          ))}
          {loading && <div className="rr-chat-msg assistant rr-muted-copy">Thinking…</div>}
          <div ref={messagesEndRef} />
        </div>

        <div className="rr-chat-input-row">
          <input
            placeholder="Ask about reproduction, architecture, or next steps…"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && send()}
          />
          <button type="button" className="rr-btn rr-btn-primary rr-btn-sm" onClick={send} disabled={loading}>
            Send
          </button>
        </div>
      </aside>
    </div>
  );
}
